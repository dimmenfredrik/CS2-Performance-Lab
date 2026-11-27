"""Aim Lab trend windows (v1.07): your last N Leetify matches against the N before them. Display only.

Leetify's API has no per-match aim rating (only a profile average), so the per-match headline number is
the Leetify rating, shown the way Leetify shows it (×100, signed). The detail metrics are the ones the API
does give per match. Window averages are plain means; they describe, they don't test significance (the
Warmup Routine's own trend check in services/warmup_routine.py does that).
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field
from typing import Optional

from database.database import Database

WINDOW = 15
HEADLINE = "leetify_rating"
DETAIL = ("counter_strafing_shots_good_ratio", "reaction_time", "accuracy_enemy_spotted")


@dataclass
class AimWindows:
    n_window: int
    matches: list = field(default_factory=list)      # oldest → newest, the last 2N with the headline metric
    split: int = 0                                   # index where the last window starts
    last: dict = field(default_factory=dict)         # metric -> mean over the last window
    prev: dict = field(default_factory=dict)         # metric -> mean over the window before
    last_dates: str = ""
    prev_dates: str = ""

    @property
    def ready(self) -> bool:
        return HEADLINE in self.last and HEADLINE in self.prev


def _span(ms: list) -> str:
    if not ms:
        return ""
    a = dt.datetime.fromtimestamp(ms[0]["played_at"])
    b = dt.datetime.fromtimestamp(ms[-1]["played_at"])
    if a.date() == b.date():
        return f"{a:%d %b}"
    if (a.year, a.month) == (b.year, b.month):
        return f"{a:%d} – {b:%d %b}"
    return f"{a:%d %b} – {b:%d %b}"


def _mean(ms: list, key: str) -> Optional[float]:
    vals = [m["metrics"][key] for m in ms if key in (m.get("metrics") or {})]
    return sum(vals) / len(vals) if vals else None


def windows(db: Database, steam_id: Optional[str], n: int = WINDOW) -> AimWindows:
    from services.leetify_service import recent_matches
    out = AimWindows(n)
    if not steam_id:
        return out
    rows = [m for m in recent_matches(db, limit=200, steam_id=steam_id) if HEADLINE in (m.get("metrics") or {})]
    rows = list(reversed(rows[: 2 * n]))       # oldest → newest
    out.matches = rows
    if len(rows) <= n:
        out.split = 0
        last = rows
        prev: list = []
    else:
        out.split = len(rows) - n
        last, prev = rows[out.split:], rows[:out.split]
    for key in (HEADLINE, *DETAIL):
        a, b = _mean(last, key), _mean(prev, key)
        if a is not None:
            out.last[key] = a
        if b is not None and len(prev) >= n:
            out.prev[key] = b
    out.last_dates, out.prev_dates = _span(last), _span(prev)
    return out
