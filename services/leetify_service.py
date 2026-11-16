"""Leetify API integration.

Fetches recent match data for a player by Steam64 ID and stores it in the
local database. Requires a Leetify API key obtained from leetify.com/app/developer.

Data flow
---------
1.  User provides Steam64 ID and API key in the Aim Lab settings page.
2.  On app start (and on demand), LeetifyService.sync() fetches the latest
    matches from the Leetify public API.
3.  Each match is stored in `leetify_matches`. If the played_at timestamp
    falls within ±90 minutes of a lab session, it is linked (session_id).
4.  The Aim Lab page reads from the local table — no live API calls during
    navigation.

API base: https://api-public.cs-prod.leetify.com
Endpoints used:
  GET /v3/profile?steam64_id={id}      → player overview
  GET /v3/profile/matches?steam64_id={id} → match list
  GET /v2/matches/{game_id}            → per-match stats
Auth: Authorization: Bearer <api_key>
"""
from __future__ import annotations

import json
import logging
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


def _get(url: str, api_key: str) -> dict:
    req = Request(url, headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"})
    try:
        with urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except HTTPError as exc:
        raise LeetifyAPIError(f"HTTP {exc.code} from {url}") from exc
    except URLError as exc:
        raise LeetifyAPIError(f"Network error reaching {url}: {exc.reason}") from exc


# ── sync logic ────────────────────────────────────────────────────────────────

def sync(db: Database, cfg: LeetifyConfig, limit: int = 20) -> dict:
    """Fetch recent matches for the configured player and upsert into the DB.

    Returns a summary dict: {"fetched": N, "new": N, "linked": N, "error": str|None}
    """
    summary = {"fetched": 0, "new": 0, "linked": 0, "error": None}
    try:
        games = _get(
            f"{API_BASE}/v3/profile/matches?steam64_id={cfg.steam_id}",
            cfg.api_key,
        )
    except LeetifyAPIError as exc:
        summary["error"] = str(exc)
        return summary

    if not isinstance(games, list):
        summary["error"] = "Unexpected response from /v3/profile/matches"
        return summary

    for game in games[:limit]:
        game_id = game.get("gameId") or game.get("id") or game.get("matchId")
        if not game_id:
            continue
        summary["fetched"] += 1

        # skip if already stored
        existing = db.query_one("SELECT id FROM leetify_matches WHERE match_id = ?", (str(game_id),))
        if existing:
            continue

        try:
            match_data = _get(f"{API_BASE}/v2/matches/{game_id}", cfg.api_key)
        except LeetifyAPIError as exc:
            log.warning("Could not fetch match %s: %s", game_id, exc)
            continue

        row = _parse_match(game_id, match_data, cfg.steam_id)
        if row is None:
            continue

        session_id, config_id = _find_matching_session(db, row["played_at"])
        now = int(time.time())

        db.execute(
            """INSERT OR IGNORE INTO leetify_matches
               (match_id, played_at, map_name, aim_rating, leetify_rating,
                ct_aim_rating, t_aim_rating, match_data_json,
                session_id, hardware_config_id, fetched_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                str(game_id),
                row["played_at"],
                row.get("map_name"),
                row.get("aim_rating"),
                row.get("leetify_rating"),
                row.get("ct_aim_rating"),
                row.get("t_aim_rating"),
                json.dumps(match_data),
                session_id,
                config_id,
                now,
            ),
        )
        summary["new"] += 1
        if session_id is not None:
            summary["linked"] += 1

    return summary


def _parse_match(game_id, data: dict, steam_id: str) -> Optional[dict]:
    """Extract the fields we care about from a Leetify game response."""
    # Try to find this player's stats in the response
    # The API may return player stats at the top level or inside a 'playerStats' list
    player_stats: Optional[dict] = None

    # Pattern 1: direct player stats at top level
    if "aimRating" in data or "leetifyRating" in data:
        player_stats = data

    # Pattern 2: playerStats list keyed by steam id
    if player_stats is None:
        for ps in data.get("playerStats", []) or []:
            if str(ps.get("steamId64", "")) == str(steam_id):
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
        data.get("gameFinishedAt")
        or data.get("played_at")
        or data.get("createdAt")
        or player_stats.get("gameFinishedAt")
    )
    if played_at is None:
        log.debug("No timestamp for match %s, skipping", game_id)
        return None

    # Convert ISO string to unix if needed
    if isinstance(played_at, str):
        try:
            import datetime
            played_at = int(datetime.datetime.fromisoformat(played_at.replace("Z", "+00:00")).timestamp())
        except ValueError:
            log.debug("Could not parse timestamp '%s' for match %s", played_at, game_id)
            return None

    return {
        "played_at": int(played_at),
        "map_name": data.get("mapName") or data.get("map"),
        "aim_rating": _coerce_float(player_stats.get("aimRating") or player_stats.get("aim_rating")),
        "leetify_rating": _coerce_float(player_stats.get("leetifyRating") or player_stats.get("leetify_rating")),
        "ct_aim_rating": _coerce_float(player_stats.get("ctAimRating")),
        "t_aim_rating": _coerce_float(player_stats.get("tAimRating")),
    }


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

def recent_matches(db: Database, limit: int = 30) -> list[dict]:
    """Return the most recent stored matches, newest first."""
    return [dict(r) for r in db.query(
        """SELECT m.*, s.context as session_context
           FROM leetify_matches m
           LEFT JOIN sessions s ON s.id = m.session_id
           ORDER BY m.played_at DESC LIMIT ?""",
        (limit,),
    )]


def aim_rating_series(db: Database) -> list[tuple[int, float]]:
    """Return (played_at, aim_rating) pairs for sparkline / trend charts."""
    rows = db.query(
        "SELECT played_at, aim_rating FROM leetify_matches WHERE aim_rating IS NOT NULL ORDER BY played_at ASC"
    )
    return [(r["played_at"], r["aim_rating"]) for r in rows]
