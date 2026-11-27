"""Leetify API integration.

Fetches recent match data for a player by Steam64 ID and stores it in the
local database. Requires a Leetify API key obtained from leetify.com/app/developer.

Data flow
---------
1.  User provides Steam64 ID and API key in the Aim Lab settings page.
2.  On app start (and on demand), LeetifyService.sync() fetches the latest
    matches from the Leetify public API.
3.  Each match is stored in `leetify_matches`, tagged with the configuration
    that was current in the app when it finished (config_at), and linked to a
    lab session if one started within ±90 minutes (session_id).
4.  The Aim Lab page reads from the local table — no live API calls during
    navigation.

API base: https://api-public.cs-prod.leetify.com
Endpoints used:
  GET /v3/profile/matches?steam64_id={id} → match list (primary)
  GET /v2/matches/{game_id}               → per-match stats (fallback, 5s timeout)
Auth: _leetify_key header (NOT Authorization: Bearer)
"""
from __future__ import annotations

import datetime
import json
import logging
import math
import time
from dataclasses import dataclass
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from database.database import Database

log = logging.getLogger(__name__)

API_BASE = "https://api-public.cs-prod.leetify.com"
LINK_WINDOW_S = 90 * 60   # ±90 min to link a Leetify match to a lab session


# ── stored config ────────────────────────────────────────────────────────────

@dataclass
class LeetifyConfig:
    steam_id: str   # Steam64 ID, e.g. "76561198xxxxxxxxx"
    api_key: str    # from leetify.com/app/developer


def load_config(db: Database) -> Optional[LeetifyConfig]:
    row = db.query_one("SELECT value FROM user_settings WHERE key = 'leetify_config'")
    if row is None:
        return None
    try:
        d = json.loads(row["value"])
        if d.get("steam_id") and d.get("api_key"):
            return LeetifyConfig(steam_id=d["steam_id"], api_key=d["api_key"])
    except (json.JSONDecodeError, KeyError):
        log.warning("Malformed leetify_config in user_settings")
    return None


def save_config(db: Database, cfg: LeetifyConfig) -> None:
    payload = json.dumps({"steam_id": cfg.steam_id, "api_key": cfg.api_key})
    db.execute(
        "INSERT INTO user_settings(key, value) VALUES('leetify_config', ?)"
        " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (payload,),
    )


# ── HTTP helpers ──────────────────────────────────────────────────────────────

class LeetifyAPIError(Exception):
    """Raised when the Leetify API returns an error or cannot be reached."""


def _get(url: str, api_key: str, timeout: int = 15) -> dict:
    # Leetify public API authenticates via _leetify_key header
    req = Request(url, headers={"_leetify_key": api_key, "Accept": "application/json"})
    try:
        with urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as exc:
        raise LeetifyAPIError(f"HTTP {exc.code} from {url}") from exc
    except URLError as exc:
        raise LeetifyAPIError(f"Network error reaching {url}: {exc.reason}") from exc


# ── sync logic ────────────────────────────────────────────────────────────────

def sync(db: Database, cfg: LeetifyConfig, limit: Optional[int] = None) -> dict:
    """Fetch the player's recent matches and store the ones we don't have yet.

    /v3/profile/matches returns full match objects (incl. every player's stats),
    so normally no per-match call is needed. /v2/matches/{id} is only tried, with
    a short timeout, when a list entry can't be parsed.
    Each stored match is tagged with the configuration that was current in the
    app when the match finished (see config_at).
    """
    summary = {"fetched": 0, "new": 0, "linked": 0, "error": None}
    log.info("Leetify sync started for steam_id=%s", cfg.steam_id)
    try:
        games = _get(f"{API_BASE}/v3/profile/matches?steam64_id={cfg.steam_id}", cfg.api_key)
    except LeetifyAPIError as exc:
        log.error("Leetify sync failed on match list: %s", exc)
        summary["error"] = str(exc)
        _record_sync(db, summary)
        return summary

    if not isinstance(games, list):
        log.error("Leetify /v3/profile/matches returned non-list: %r", type(games))
        summary["error"] = f"Unexpected response from /v3/profile/matches (got {type(games).__name__})"
        _record_sync(db, summary)
        return summary

    log.info("Leetify sync: received %d matches from API", len(games))

    for game in (games if limit is None else games[:limit]):
        if not isinstance(game, dict):
            continue
        game_id = game.get("id") or game.get("gameId") or game.get("matchId")
        if not game_id:
            continue
        summary["fetched"] += 1

        if db.query_one("SELECT id FROM leetify_matches WHERE match_id = ?", (str(game_id),)):
            continue

        source_data = game
        row = _parse_match(game_id, game, cfg.steam_id)
        if row is None:
            try:
                detail = _get(f"{API_BASE}/v2/matches/{game_id}", cfg.api_key, timeout=5)
                row = _parse_match(game_id, detail, cfg.steam_id)
                if row is not None:
                    source_data = detail
            except LeetifyAPIError as exc:
                log.debug("Per-match fetch skipped for %s: %s", game_id, exc)
        if row is None:
            log.debug("No parseable data for match %s, skipping", game_id)
            continue

        session_id, _session_config = _find_matching_session(db, row["played_at"])
        config_id = config_at(db, row["played_at"])
        db.execute(
            """INSERT OR IGNORE INTO leetify_matches
               (match_id, played_at, map_name, aim_rating, leetify_rating,
                ct_aim_rating, t_aim_rating, match_data_json,
                session_id, hardware_config_id, fetched_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                str(game_id), row["played_at"], row.get("map_name"),
                row.get("aim_rating"), row.get("leetify_rating"),
                row.get("ct_aim_rating"), row.get("t_aim_rating"),
                json.dumps(source_data), session_id, config_id, int(time.time()),
            ),
        )
        summary["new"] += 1
        if session_id is not None:
            summary["linked"] += 1
        log.info("Leetify sync: stored match %s (map=%s, leetify_rating=%s, config=%s)",
                 game_id, row.get("map_name"), row.get("leetify_rating"), config_id)

    log.info("Leetify sync done: fetched=%d new=%d linked=%d error=%s",
             summary["fetched"], summary["new"], summary["linked"], summary["error"])
    _record_sync(db, summary)
    return summary


def _record_sync(db: Database, summary: dict) -> None:
    payload = json.dumps({"at": int(time.time()), "ok": summary["error"] is None,
                          "new": summary["new"], "error": summary["error"]})
    db.execute(
        "INSERT INTO user_settings(key, value) VALUES('leetify_last_sync', ?)"
        " ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (payload,),
    )


def last_sync(db: Database) -> Optional[dict]:
    """{'at': unix ts, 'ok': bool, 'new': int, 'error': str|None} of the last sync attempt."""
    row = db.query_one("SELECT value FROM user_settings WHERE key = 'leetify_last_sync'")
    if row is None:
        return None
    try:
        return json.loads(row["value"])
    except json.JSONDecodeError:
        return None


def config_at(db: Database, played_at: int) -> Optional[int]:
    """Configuration that was current in the app when a match finished.

    Based on config_events (each 'set_current'/'restored' marks the moment a
    config became current). Returns None for matches played before any
    configuration was recorded. This reflects what was saved in the app; it
    cannot prove the hardware was actually set that way.
    """
    iso = datetime.datetime.fromtimestamp(int(played_at), datetime.timezone.utc).isoformat(timespec="milliseconds")
    row = db.query_one(
        "SELECT config_id FROM config_events WHERE created_at <= ? ORDER BY created_at DESC, id DESC LIMIT 1",
        (iso,),
    )
    return row["config_id"] if row else None


def _parse_match(game_id, data: dict, steam_id: str) -> Optional[dict]:
    """Extract the fields we care about from a Leetify match entry.

    Works with both the compact match-list entries from /v3/profile/matches
    and the fuller objects returned by /v2/matches/{game_id}.
    """
    player_stats: Optional[dict] = None

    # Pattern 1: direct player stats at top level (compact list entry or /v2 direct)
    if "aimRating" in data or "leetifyRating" in data or "leetify_rating" in data:
        player_stats = data

    # Pattern 2: playerStats list keyed by steam id
    if player_stats is None:
        # Leetify public API: "stats" list with snake_case "steam64_id"
        for ps in (data.get("stats") or data.get("playerStats") or []):
            if not isinstance(ps, dict):
                continue
            if str(ps.get("steam64_id") or ps.get("steamId64") or "") == str(steam_id):
                player_stats = ps
                break

    # Pattern 3: stats nested under the steam id key
    if player_stats is None and str(steam_id) in data:
        player_stats = data[str(steam_id)]

    if player_stats is None:
        log.debug("Could not find player stats for %s in match %s", steam_id, game_id)
        player_stats = {}

    # Timestamps: try several field name conventions
    played_at = (
        data.get("finished_at")
        or data.get("gameFinishedAt")
        or data.get("played_at")
        or data.get("createdAt")
        or player_stats.get("gameFinishedAt")
    )
    if played_at is None:
        log.debug("No timestamp for match %s, skipping", game_id)
        return None

    # Convert ISO string to unix timestamp if needed
    if isinstance(played_at, str):
        try:
            played_at = int(datetime.datetime.fromisoformat(played_at.replace("Z", "+00:00")).timestamp())
        except ValueError:
            log.debug("Could not parse timestamp '%s' for match %s", played_at, game_id)
            return None

    return {
        "played_at": int(played_at),
        "map_name": data.get("map_name") or data.get("mapName") or data.get("map"),
        "aim_rating": _coerce_float(_first(player_stats, "aim_rating", "aimRating")),
        # Note: the public API has no per-match aim rating; aim_rating stays None unless present.
        "leetify_rating": _coerce_float(_first(player_stats, "leetify_rating", "leetifyRating")),
        "ct_aim_rating": _coerce_float(player_stats.get("ctAimRating")),
        "t_aim_rating": _coerce_float(player_stats.get("tAimRating")),
    }


def _first(d: dict, *keys):
    """Return the first present (non-None) value; unlike `or`, keeps 0 / 0.0."""
    for k in keys:
        if d.get(k) is not None:
            return d[k]
    return None


def _coerce_float(v) -> Optional[float]:
    if v is None:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _find_matching_session(db: Database, played_at: int) -> tuple[Optional[int], Optional[int]]:
    """Find a lab session whose time window overlaps the match timestamp."""
    row = db.query_one(
        """SELECT s.id, s.config_id FROM sessions s
           WHERE s.status IN ('completed', 'interrupted')
             AND s.started_at IS NOT NULL
             AND ABS(CAST(strftime('%s', s.started_at) AS INTEGER) - ?) < ?
           ORDER BY ABS(CAST(strftime('%s', s.started_at) AS INTEGER) - ?) ASC
           LIMIT 1""",
        (played_at, LINK_WINDOW_S, played_at),
    )
    if row:
        return row["id"], row["config_id"]
    return None, None


# ── read helpers for the UI ───────────────────────────────────────────────────

# Per-player numbers Leetify's API provides for each match. (Aim rating is NOT
# among them: Leetify only exposes it as a profile-level average.)
#   key: (label, unit, scale applied to the API value, decimals, better)
METRICS: dict[str, tuple[str, str, float, int, str]] = {
    "counter_strafing_shots_good_ratio": ("Counter-strafing", "%", 100.0, 1, "higher"),
    "preaim":                            ("Preaim", "°", 1.0, 1, "lower"),
    "reaction_time":                     ("Reaction time", " ms", 1000.0, 0, "lower"),
    "accuracy_enemy_spotted":            ("Accuracy (enemy spotted)", "%", 100.0, 1, "higher"),
    "accuracy_head":                     ("Head accuracy", "%", 100.0, 1, "higher"),
    "spray_accuracy":                    ("Spray accuracy", "%", 100.0, 1, "higher"),
    "leetify_rating":                    ("Leetify rating", "", 100.0, 2, "higher"),
}

# Matches needed before a per-configuration average is shown. A rule of thumb,
# not a significance test: single matches swing a lot (opponents, map, role),
# so fewer than this tells you very little about a settings change.
MIN_MATCHES_PER_CONFIG = 15


def player_metrics(match_data_json: Optional[str], steam_id: str) -> dict[str, float]:
    """The player's METRICS for one stored match, already scaled for display."""
    if not match_data_json:
        return {}
    try:
        data = json.loads(match_data_json)
    except json.JSONDecodeError:
        return {}
    me = None
    for ps in (data.get("stats") or []):
        if isinstance(ps, dict) and str(ps.get("steam64_id")) == str(steam_id):
            me = ps
            break
    if me is None:
        return {}
    out = {}
    for key, (_label, _unit, scale, _dec, _better) in METRICS.items():
        v = _coerce_float(me.get(key))
        if v is not None:
            out[key] = v * scale
    return out


def recent_matches(db: Database, limit: int = 30, steam_id: Optional[str] = None) -> list[dict]:
    """Most recent stored matches, newest first, with config and player metrics attached."""
    rows = [dict(r) for r in db.query(
        """SELECT m.*, s.context as session_context
           FROM leetify_matches m
           LEFT JOIN sessions s ON s.id = m.session_id
           ORDER BY m.played_at DESC LIMIT ?""",
        (limit,),
    )]
    names = _config_names(db)
    for r in rows:
        cid = config_at(db, r["played_at"])
        r["config_id"] = cid
        r["config_name"] = names.get(cid) if cid is not None else None
        r["metrics"] = player_metrics(r.get("match_data_json"), steam_id) if steam_id else {}
    return rows


def stats_by_config(db: Database, steam_id: str) -> list[dict]:
    """Per-configuration summary of METRICS over all stored matches.

    Returns one dict per config (plus config_id None = before any config was
    recorded), newest config first:
      {config_id, name, n, enough, metrics: {key: {mean, ci95, n}}}
    mean/ci95 are only filled in when enough=True (n >= MIN_MATCHES_PER_CONFIG).
    ci95 is a normal-approximation 95% interval half-width of the mean.
    """
    names = _config_names(db)
    groups: dict[Optional[int], list[dict[str, float]]] = {}
    for r in db.query("SELECT played_at, match_data_json FROM leetify_matches"):
        groups.setdefault(config_at(db, r["played_at"]), []).append(
            player_metrics(r["match_data_json"], steam_id))

    order = sorted(groups, key=lambda c: (c is not None, c or 0), reverse=True)
    out = []
    for cid in order:
        per_match = groups[cid]
        enough = len(per_match) >= MIN_MATCHES_PER_CONFIG
        metrics = {}
        for key in METRICS:
            vals = [m[key] for m in per_match if key in m]
            entry = {"n": len(vals), "mean": None, "ci95": None}
            if enough and len(vals) >= MIN_MATCHES_PER_CONFIG:
                mean = sum(vals) / len(vals)
                sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / (len(vals) - 1))
                entry.update(mean=mean, ci95=1.96 * sd / math.sqrt(len(vals)))
            metrics[key] = entry
        out.append({"config_id": cid, "name": names.get(cid) if cid is not None else None,
                    "n": len(per_match), "enough": enough, "metrics": metrics})
    return out


def _config_names(db: Database) -> dict[int, str]:
    """Readable configuration labels (e.g. '0.35mm · RT 0.70/0.40 · 600 eDPI')."""
    from services.config_service import ConfigManager
    return ConfigManager(db).labels()
