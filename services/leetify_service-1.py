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
  GET /v3/profile/matches?steam64_id={id} → match list (primary)
  GET /v2/matches/{game_id}               → per-match stats (fallback, 5s timeout)
Auth: _leetify_key header (NOT Authorization: Bearer)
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

def sync(db: Database, cfg: LeetifyConfig, limit: int = 20) -> dict:
    """Fetch recent matches for the configured player and upsert into the DB.

    Returns a summary dict: {"fetched": N, "new": N, "linked": N, "error": str|None}

    Strategy:
      1. Fetch the match list from /v3/profile/matches — this often includes
         aim ratings directly in each entry, avoiding per-match calls entirely.
      2. For any match where aim rating is missing from the list response,
         attempt a per-match call to /v2/matches/{game_id} with a short 5s timeout.
         Per-match failures are non-fatal: the match is still stored with whatever
         data the list entry contains.
    """
    summary = {"fetched": 0, "new": 0, "linked": 0, "error": None}
    log.info("Leetify sync started for steam_id=%s", cfg.steam_id)
    try:
        games = _get(
            f"{API_BASE}/v3/profile/matches?steam64_id={cfg.steam_id}",
            cfg.api_key,
        )
    except LeetifyAPIError as exc:
        log.error("Leetify sync failed on match list: %s", exc)
        summary["error"] = str(exc)
        return summary

    if not isinstance(games, list):
        log.error("Leetify /v3/profile/matches returned non-list: %r", type(games))
        summary["error"] = f"Unexpected response from /v3/profile/matches (got {type(games).__name__})"
        return summary

    log.info("Leetify sync: received %d matches from API", len(games))

    for game in games[:limit]:
        game_id = game.get("gameId") or game.get("id") or game.get("matchId")
        if not game_id:
            continue
        summary["fetched"] += 1

        # skip if already stored
        existing = db.query_one("SELECT id FROM leetify_matches WHERE match_id = ?", (str(game_id),))
        if existing:
            continue

        # Try to parse directly from the match list entry first
        source_data = dict(game)  # keep reference to store as JSON
        row = _parse_match(game_id, game, cfg.steam_id)

        # If the list entry lacks aim rating, try a per-match detail call (short timeout)
        if row is None or row.get("aim_rating") is None:
            try:
                match_data = _get(f"{API_BASE}/v2/matches/{game_id}", cfg.api_key, timeout=5)
                source_data = match_data  # store the richer payload
                detail_row = _parse_match(game_id, match_data, cfg.steam_id)
                if detail_row is not None:
                    if row is not None:
                        # Merge: prefer detail data for non-None fields
                        for k, v in detail_row.items():
                            if v is not None:
                                row[k] = v
                    else:
                        row = detail_row
            except LeetifyAPIError as exc:
                log.debug("Per-match fetch skipped for %s: %s", game_id, exc)

        if row is None:
            log.debug("No parseable data for match %s, skipping", game_id)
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
                json.dumps(source_data),
                session_id,
                config_id,
                now,
            ),
        )
        summary["new"] += 1
        if session_id is not None:
            summary["linked"] += 1
        log.info("Leetify sync: stored match %s (aim=%.1f)",
                 game_id, row.get("aim_rating") or 0)

    log.info("Leetify sync done: fetched=%d new=%d linked=%d error=%s",
             summary["fetched"], summary["new"], summary["linked"], summary["error"])
    return summary


def _parse_match(game_id, data: dict, steam_id: str) -> Optional[dict]:
    """Extract the fields we care about from a Leetify match entry.

    Works with both the compact match-list entries from /v3/profile/matches
    and the fuller objects returned by /v2/matches/{game_id}.
    """
    player_stats: Optional[dict] = None

    # Pattern 1: direct player stats at top level (compact list entry or /v2 direct)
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

    # Convert ISO string to unix timestamp if needed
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
