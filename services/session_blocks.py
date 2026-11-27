"""Display-layer session blocks and time-range rollups for the Movement Lab.

Nothing here writes to the database. Raw `sessions` and `strafe_events` rows stay exactly as
recorded; blocks and rollups are computed each time they're shown.

Block: session rows that belong to one stream (same configuration, map, session type and game
mode, same flag state) where each row starts within MERGE_GAP_S of the previous row OF THAT
STREAM ending. Rows of another stream in between don't break a block: on some community
servers game state flickered between modes several times a second (before the 16-19 Nov
debounce fix), interleaving 'free play' and 'deathmatch' fragments of one sitting.

Rollups: every strafe on the current configuration in a time range (today's gaming day, the
last 7 days, all time), excluding sessions flagged as invalid.
"""
from __future__ import annotations

import datetime as dt
import time
from dataclasses import dataclass, field
from typing import Optional

from database.database import Database

MERGE_GAP_S = 10 * 60


def _ts(iso: Optional[str]) -> Optional[float]:
    if not iso:
        return None
    return dt.datetime.fromisoformat(iso).timestamp()


@dataclass
class Block:
    session_ids: list = field(default_factory=list)
    started_at: str = ""
    ended_ts: float = 0.0
    config_id: Optional[int] = None
    map_name: Optional[str] = None
    context: Optional[str] = None
    game_mode: Optional[str] = None
    flagged: bool = False
    n_strafes: int = 0

    @property
    def merged(self) -> int:
        return len(self.session_ids)

    def key(self) -> tuple:
        return (self.config_id, self.map_name, self.context, self.game_mode, self.flagged)


def build_blocks(sessions: list[dict], gap_s: float = MERGE_GAP_S) -> list[Block]:
    """sessions: rows from SessionManager.list_sessions (any order). Returns blocks, newest first."""
    rows = sorted(sessions, key=lambda s: (s["started_at"], s["id"]))
    open_blocks: dict[tuple, Block] = {}
    done: list[Block] = []
    for s in rows:
        start = _ts(s["started_at"])
        end = _ts(s.get("ended_at")) or start
        key = (s["config_id"], s.get("map_name"), s.get("context"), s.get("game_mode"), bool(s.get("flagged_invalid")))
        b = open_blocks.get(key)
        if b is not None and start - b.ended_ts < gap_s:
            b.session_ids.append(s["id"])
            b.ended_ts = max(b.ended_ts, end)
            b.n_strafes += s["n_strafes"]
            continue
        if b is not None:
            done.append(b)
        open_blocks[key] = Block(session_ids=[s["id"]], started_at=s["started_at"], ended_ts=end,
                                 config_id=s["config_id"], map_name=s.get("map_name"), context=s.get("context"),
                                 game_mode=s.get("game_mode"), flagged=bool(s.get("flagged_invalid")),
                                 n_strafes=s["n_strafes"])
    done.extend(open_blocks.values())
    return sorted(done, key=lambda b: b.started_at, reverse=True)


# ── strafes for a block or a range ───────────────────────────────────────────

def strafes_for_sessions(db: Database, session_ids: list[int]) -> tuple[list[int], list[str]]:
    if not session_ids:
        return [], []
    marks = ",".join("?" * len(session_ids))
    rows = db.query(f"SELECT offset_us, direction FROM strafe_events WHERE session_id IN ({marks}) ORDER BY id",
                    tuple(session_ids))
    return [r["offset_us"] for r in rows], [r["direction"] for r in rows]


def early_shots_for_sessions(db: Database, session_ids: list[int]) -> int:
    """Count of estimated early shots (monitoring/early_shot.py) across these sessions. Older
    sessions simply have no rows, so this is 0 for them — no backward-compatibility handling
    needed beyond that."""
    if not session_ids:
        return 0
    marks = ",".join("?" * len(session_ids))
    row = db.query_one(f"SELECT COUNT(*) AS n FROM early_shot_events WHERE session_id IN ({marks})",
                       tuple(session_ids))
    return row["n"] if row else 0


ROLLUPS = {
    "today": "Today (all sessions on current config)",
    "week": "Last 7 days (current config)",
    "all": "All sessions on current config",
}


def rollup_range(kind: str, now_ms: Optional[int] = None) -> tuple[int, int]:
    """[start, end) in ms since 1970. 'today' = the current gaming day (06:00-06:00, as the Warmup Gate)."""
    from services.warmup_gate import day_bounds_ms, gaming_day
    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    if kind == "today":
        return day_bounds_ms(gaming_day(now_ms))
    if kind == "week":
        return now_ms - 7 * 86_400_000, now_ms + 1
    return 0, now_ms + 1


def strafes_for_rollup(db: Database, config_id: int, kind: str,
                       now_ms: Optional[int] = None) -> tuple[list[int], list[str]]:
    lo, hi = rollup_range(kind, now_ms)
    rows = db.query(
        """SELECT e.offset_us, e.direction FROM strafe_events e JOIN sessions s ON s.id = e.session_id
           WHERE s.config_id = ? AND s.flagged_invalid = 0 AND e.occurred_ms >= ? AND e.occurred_ms < ?
           ORDER BY e.id""",
        (config_id, lo, hi),
    )
    return [r["offset_us"] for r in rows], [r["direction"] for r in rows]


def early_shots_for_rollup(db: Database, config_id: int, kind: str, now_ms: Optional[int] = None) -> int:
    lo, hi = rollup_range(kind, now_ms)
    row = db.query_one(
        """SELECT COUNT(*) AS n FROM early_shot_events e JOIN sessions s ON s.id = e.session_id
           WHERE s.config_id = ? AND s.flagged_invalid = 0 AND e.occurred_ms >= ? AND e.occurred_ms < ?""",
        (config_id, lo, hi),
    )
    return row["n"] if row else 0
