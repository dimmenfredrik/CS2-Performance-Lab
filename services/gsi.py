"""Valve Game State Integration (GSI): what CS2 itself reports about the current game.

How it works: CS2 reads `gamestate_integration_*.cfg` files from its `game/csgo/cfg`
folder at start-up and then POSTs JSON game state to the address in that file. This
module writes our file (with the user's permission, 16 Nov 2026), listens on
127.0.0.1 only, and turns each POST into a GameState.

Anti-cheat guardrail (non-negotiable):
  * Strictly passive. Data arrives only through Valve's official GSI feature.
    Nothing is sent to CS2, nothing is read from its memory, no console commands.
  * The only file written in CS2's folders is our own GSI cfg. No other game file
    is ever created, changed or deleted.
  * The listener accepts connections from this computer only and ignores any POST
    without our random token.
"""
from __future__ import annotations

import hmac
import json
import logging
import re
import secrets
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Iterable, Optional

from PySide6.QtCore import QObject, Signal

log = logging.getLogger(__name__)

CFG_FILENAME = "gamestate_integration_cs2performancelab.cfg"
SETTINGS_KEY = "gsi"
DEFAULT_PORT = 31982
PORT_ATTEMPTS = 5
MAX_BODY_BYTES = 1_000_000
STALE_AFTER_S = 30.0           # CS2 sends a heartbeat every 10 s; three missed = not receiving
CS2_SUBPATH = Path("steamapps") / "common" / "Counter-Strike Global Offensive" / "game" / "csgo" / "cfg"

# GSI map.mode values that are real matches. Stored raw as well, so an unknown mode is never lost.
MATCH_MODES = {"competitive", "premier", "scrimcomp2v2"}


# ── the cfg file ──────────────────────────────────────────────────────────────

def cfg_text(port: int, token: str) -> str:
    return (
        '"CS2 Performance Lab"\n'
        "{\n"
        f'    "uri"       "http://127.0.0.1:{port}"\n'
        '    "timeout"   "1.0"\n'
        '    "buffer"    "0.0"\n'
        '    "throttle"  "0.1"\n'
        '    "heartbeat" "10.0"\n'
        '    "auth"\n'
        "    {\n"
        f'        "token" "{token}"\n'
        "    }\n"
        '    "data"\n'
        "    {\n"
        '        "provider"     "1"\n'
        '        "map"          "1"\n'
        '        "round"        "1"\n'
        '        "player_id"    "1"\n'
        '        "player_state" "1"\n'
        "    }\n"
        "}\n"
    )


def library_roots(steam_roots: Iterable[Path]) -> list[Path]:
    """Steam library folders: each Steam root plus the paths in steamapps/libraryfolders.vdf."""
    out: list[Path] = []
    for root in steam_roots:
        out.append(Path(root))
        vdf = Path(root) / "steamapps" / "libraryfolders.vdf"
        try:
            text = vdf.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in re.finditer(r'"path"\s+"([^"]+)"', text):
            out.append(Path(m.group(1).replace("\\\\", "\\")))
    seen, unique = set(), []
    for p in out:
        key = str(p).lower()
        if key not in seen:
            seen.add(key)
            unique.append(p)
    return unique


def find_cfg_dir(steam_roots: Optional[Iterable[Path]] = None) -> Optional[Path]:
    if steam_roots is None:
        from cs2.config_manager import steam_roots as _roots
        steam_roots = _roots()
    for lib in library_roots(steam_roots):
        d = lib / CS2_SUBPATH
        if d.is_dir():
            return d
    return None


def install_cfg(cfg_dir: Path, port: int, token: str) -> tuple[Path, bool]:
    """Write our cfg into CS2's cfg folder. Returns (path, changed). Only ever touches CFG_FILENAME."""
    path = Path(cfg_dir) / CFG_FILENAME
    text = cfg_text(port, token)
    try:
        if path.read_text(encoding="utf-8") == text:
            return path, False
    except OSError:
        pass
    path.write_text(text, encoding="utf-8")
    log.info("Wrote GSI config %s (port %d)", path, port)
    return path, True


# ── game state ────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class GameState:
    received_at: float                 # time.monotonic()
    provider_steamid: Optional[str]
    mode: Optional[str]                # map.mode, e.g. "deathmatch", "competitive"
    map_name: Optional[str]            # e.g. "de_mirage"
    map_phase: Optional[str]           # warmup | live | intermission | gameover
    round_phase: Optional[str]         # freezetime | live | over
    player_steamid: Optional[str]
    activity: Optional[str]            # playing | menu | textinput
    health: Optional[int]

    @property
    def in_game(self) -> bool:
        return self.map_name is not None

    @property
    def is_self(self) -> bool:
        """False while spectating someone else (the player block is then the spectated player)."""
        return self.player_steamid is not None and self.player_steamid == self.provider_steamid

    @property
    def alive_and_playing(self) -> bool:
        """You are on a map, controlling your own living player, not typing, not in buy time."""
        return (self.in_game and self.is_self and self.activity == "playing"
                and (self.health or 0) > 0 and self.round_phase != "freezetime")

    @property
    def session_context(self) -> Optional[str]:
        """Session context for strafes recorded in this state (None when not on a map)."""
        if not self.in_game:
            return None
        if self.map_phase == "warmup":
            return "warmup"
        if self.mode == "deathmatch":
            return "deathmatch"
        if self.mode in MATCH_MODES:
            return "match"
        return "free_play"


def parse(payload: dict, received_at: Optional[float] = None) -> GameState:
    def sub(*keys):
        d = payload
        for k in keys:
            if not isinstance(d, dict):
                return None
            d = d.get(k)
        return d

    health = sub("player", "state", "health")
    try:
        health = int(health) if health is not None else None
    except (TypeError, ValueError):
        health = None
    as_str = lambda v: str(v) if v is not None else None  # noqa: E731
    return GameState(
        received_at=time.monotonic() if received_at is None else received_at,
        provider_steamid=as_str(sub("provider", "steamid")),
        mode=sub("map", "mode"), map_name=sub("map", "name"), map_phase=sub("map", "phase"),
        round_phase=sub("round", "phase"),
        player_steamid=as_str(sub("player", "steamid")), activity=sub("player", "activity"),
        health=health,
    )


def token_ok(payload: dict, token: str) -> bool:
    got = payload.get("auth", {}).get("token") if isinstance(payload.get("auth"), dict) else None
    return isinstance(got, str) and hmac.compare_digest(got, token)


# ── listener ──────────────────────────────────────────────────────────────────

class GsiServer:
    """HTTP listener on 127.0.0.1. Calls on_state(payload) for each POST carrying our token."""

    def __init__(self, token: str, on_state: Callable[[dict], None]):
        self.token = token
        self.on_state = on_state
        self.port: Optional[int] = None
        self._httpd: Optional[ThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self, preferred_port: int = DEFAULT_PORT) -> int:
        server = self
        last_error: Optional[OSError] = None

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                try:
                    n = int(self.headers.get("Content-Length") or 0)
                    if 0 < n <= MAX_BODY_BYTES:
                        payload = json.loads(self.rfile.read(n).decode("utf-8", errors="replace"))
                        if isinstance(payload, dict) and token_ok(payload, server.token):
                            server.on_state(payload)
                except Exception:
                    log.debug("Ignored a malformed GSI post", exc_info=True)
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_args):  # keep the log clean
                pass

        for port in range(preferred_port, preferred_port + PORT_ATTEMPTS):
            try:
                self._httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
                break
            except OSError as e:
                last_error = e
        if self._httpd is None:
            raise OSError(f"No free port for the game state listener: {last_error}")
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, name="gsi-listener", daemon=True)
        self._thread.start()
        log.info("Game state listener on 127.0.0.1:%d", self.port)
        return self.port

    def stop(self) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
            self._httpd = None


class GsiService(QObject):
    """Owns the listener and the latest GameState, and installs the cfg file."""

    state_changed = Signal(object)     # GameState, on the Qt thread
    _incoming = Signal(object)         # listener thread -> Qt thread

    def __init__(self, db, steam_roots: Optional[Iterable[Path]] = None, parent=None):
        super().__init__(parent)
        self.db = db
        self._steam_roots = steam_roots
        self.latest: Optional[GameState] = None
        self.cfg_path: Optional[Path] = None
        self.status = "Not started"
        self._server: Optional[GsiServer] = None
        self._incoming.connect(self._on_payload)

    def _settings(self) -> dict:
        row = self.db.query_one("SELECT value FROM user_settings WHERE key = ?", (SETTINGS_KEY,))
        try:
            d = json.loads(row["value"]) if row else {}
        except json.JSONDecodeError:
            d = {}
        if not d.get("token"):
            d["token"] = secrets.token_hex(16)
        d.setdefault("port", DEFAULT_PORT)
        return d

    def _save_settings(self, d: dict) -> None:
        self.db.execute("INSERT INTO user_settings(key, value) VALUES(?, ?) "
                        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (SETTINGS_KEY, json.dumps(d)))

    def start(self) -> None:
        d = self._settings()
        self._server = GsiServer(d["token"], self._incoming.emit)
        try:
            port = self._server.start(int(d["port"]))
        except OSError as e:
            self.status = str(e)
            log.error("Game state listener failed: %s", e)
            return
        port_changed = port != d["port"]
        d["port"] = port
        self._save_settings(d)
        cfg_dir = find_cfg_dir(self._steam_roots)
        if cfg_dir is None:
            self.status = "CS2's cfg folder was not found, so game state is off."
            log.warning(self.status)
            return
        try:
            self.cfg_path, changed = install_cfg(cfg_dir, port, d["token"])
        except OSError as e:
            self.status = f"Could not write the game state config: {e}"
            log.error(self.status)
            return
        self.status = ("Installed; restart CS2 once to start receiving." if changed or port_changed
                       else "Installed.")

    def stop(self) -> None:
        if self._server is not None:
            self._server.stop()
            self._server = None

    def _on_payload(self, payload: dict) -> None:
        self.latest = parse(payload)
        self.state_changed.emit(self.latest)

    @property
    def receiving(self) -> bool:
        return self.latest is not None and time.monotonic() - self.latest.received_at < STALE_AFTER_S

    def recording_allowed(self) -> Optional[bool]:
        """True / False when CS2 is reporting, None when there is no fresh game state."""
        return self.latest.alive_and_playing if self.receiving else None
