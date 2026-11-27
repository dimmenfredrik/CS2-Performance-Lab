"""Per-setup timing summaries for the Analytics profile cards (v1.07). Display only.

Uses every recorded strafe on a configuration (sessions you flagged are left out), classified with the
current classifier — the same numbers the Movement Lab shows. This is a description of what was recorded,
not a comparison verdict: whether a configuration may be compared at all is decided by services/evidence.py
(drill trials), and no configuration is ever called better here.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from typing import Optional

from database.database import Database
from monitoring.classify import ClassifierConfig, summarize_by_direction


@dataclass(frozen=True)
class SetupTiming:
    config_id: int
    n_strafes: int
    n_sessions: int
    n_days: int
    first: Optional[str]          # ISO time of the first strafe
    last: Optional[str]           # ISO time of the last strafe
    pct_within: Optional[float]   # share inside the perfect tolerance, %
    median_ad_ms: Optional[float]
    median_da_ms: Optional[float]


def _strafes(db: Database, config_id: Optional[int] = None):
    where, args = ("AND s.config_id = ?", (config_id,)) if config_id is not None else ("", ())
    return db.query(
        f"""SELECT e.offset_us, e.direction, e.occurred_ms, s.id AS sid, s.started_at, s.config_id
            FROM strafe_events e JOIN sessions s ON s.id = e.session_id
            WHERE s.flagged_invalid = 0 {where}""", args)


def setup_timing(db: Database, config_id: int, classifier: ClassifierConfig) -> SetupTiming:
    rows = _strafes(db, config_id)
    offsets = [r["offset_us"] for r in rows]
    dirs = [r["direction"] for r in rows]
    from services.warmup_gate import gaming_day
    times = sorted(r["occurred_ms"] for r in rows)
    starts = [dt.datetime.fromtimestamp(ms / 1000, dt.timezone.utc).isoformat() for ms in (times[:1] + times[-1:])]
    days = {gaming_day(r["occurred_ms"]) for r in rows}   # gaming days (06:00–06:00), as everywhere else
    if offsets:
        g = summarize_by_direction(offsets, dirs, classifier)
        within, ad, da = g["all"].pct_perfect, g["AD"].median_offset_ms, g["DA"].median_offset_ms
        n = g["all"].n
    else:
        within = ad = da = None
        n = 0
    return SetupTiming(config_id, n, len({r["sid"] for r in rows}), len(days),
                       starts[0] if starts else None, starts[-1] if starts else None, within, ad, da)


def configs_with_strafes(db: Database) -> list[int]:
    """Configurations that have at least one strafe, newest first."""
    return [r["config_id"] for r in db.query(
        """SELECT s.config_id, MAX(s.started_at) AS last FROM sessions s
           WHERE EXISTS (SELECT 1 FROM strafe_events e WHERE e.session_id = s.id)
           GROUP BY s.config_id ORDER BY last DESC""")]


def weekly_within(db: Database, classifier: ClassifierConfig, max_weeks: int = 12) -> list[dict]:
    """Share of strafes inside the tolerance per ISO week (local time), oldest first:
    [{week: 'w46', pct, n, config_ids}]."""
    weeks: dict[tuple, dict] = {}
    for r in _strafes(db):
        d = dt.datetime.fromtimestamp(r["occurred_ms"] / 1000).isocalendar()
        w = weeks.setdefault((d[0], d[1]), {"offsets": [], "dirs": [], "configs": set()})
        w["offsets"].append(r["offset_us"])
        w["dirs"].append(r["direction"])
        w["configs"].add(r["config_id"])
    out = []
    for (year, week) in sorted(weeks)[-max_weeks:]:
        w = weeks[(year, week)]
        g = summarize_by_direction(w["offsets"], w["dirs"], classifier)["all"]
        if g.pct_perfect is None:
            continue
        out.append({"week": f"w{week}", "pct": g.pct_perfect, "n": g.n, "config_ids": w["configs"]})
    return out
