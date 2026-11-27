"""Aggregates shown on the dashboard. Only real, recorded data is returned."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from services.context import AppContext
from services.config_service import StoredConfig
from services.evidence import Evidence, evidence_for
from services.session_service import STAGES

# Metric names that later milestones will write. Until then these queries return nothing.
OVERALL_SCORE = "overall_score"

NOT_DETERMINABLE = ("Not determinable yet — requires scored trials (Milestone 2) and statistical "
                    "comparison across sessions (Milestone 5).")


@dataclass
class DashboardData:
    current: Optional[StoredConfig]
    current_evidence: Optional[Evidence]
    n_configs: int
    n_sessions: int
    n_trials: int
    active_session: Optional[dict]
    recent_sessions: list[dict]
    score_series: list[tuple[str, float]]  # (day, mean overall score)
    activity_series: list[tuple[str, int]]  # (day, trial count)
    stage_counts: dict[str, int]
    config_rows: list[dict] = field(default_factory=list)
    best_keyboard: str = NOT_DETERMINABLE
    best_sensitivity: str = NOT_DETERMINABLE
    recommendation: str = NOT_DETERMINABLE


def load(ctx: AppContext) -> DashboardData:
    db = ctx.db
    current = ctx.configs.current()
    counts = db.query_one(
        """SELECT (SELECT COUNT(*) FROM hardware_configs) AS c,
                  (SELECT COUNT(*) FROM sessions) AS s,
                  (SELECT COUNT(*) FROM trials WHERE flagged_invalid=0) AS t"""
    )
    score_rows = db.query(
        """SELECT substr(s.started_at,1,10) AS day, AVG(m.value) AS v
           FROM measurements m JOIN trials t ON t.id=m.trial_id JOIN sessions s ON s.id=t.session_id
           WHERE m.metric=? AND t.flagged_invalid=0 AND s.flagged_invalid=0
           GROUP BY day ORDER BY day""",
        (OVERALL_SCORE,),
    )
    activity_rows = db.query(
        """SELECT substr(started_at,1,10) AS day, COUNT(*) AS n FROM trials GROUP BY day ORDER BY day"""
    )
    stage_rows = db.query("SELECT stage, COUNT(*) AS n FROM sessions GROUP BY stage")
    stage_counts = {s: 0 for s in STAGES}
    stage_counts.update({r["stage"]: r["n"] for r in stage_rows})

    current_id = current.id if current else None
    config_rows = []
    for c in ctx.configs.list_configs():
        ev = evidence_for(db, c["id"])
        config_rows.append({
            "id": c["id"], "name": c["name"], "summary": _summary(c["config"]),
            "is_current": c["id"] == current_id, "evidence": ev,
        })

    return DashboardData(
        current=current,
        current_evidence=evidence_for(db, current.id) if current else None,
        n_configs=counts["c"], n_sessions=counts["s"], n_trials=counts["t"],
        active_session=ctx.sessions.active_session(),
        recent_sessions=ctx.sessions.list_sessions(limit=8),
        score_series=[(r["day"], r["v"]) for r in score_rows],
        activity_series=[(r["day"], r["n"]) for r in activity_rows],
        stage_counts=stage_counts,
        config_rows=config_rows,
    )


def _summary(cfg) -> str:
    return f"sens {cfg.cs2.sensitivity:g} @ {cfg.mouse.dpi} DPI · {cfg.keyboard.summary()}"
