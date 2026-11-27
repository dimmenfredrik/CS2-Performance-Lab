"""How much evidence exists for each configuration.

This is deliberately conservative. Meeting the minimums only means a config is
*eligible* for comparison — it never means it is better. Choosing winners
requires the confidence-interval comparisons implemented in Milestone 5, and the
app never labels a configuration "best" before that exists.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.settings import app_settings
from database.database import Database

UNTESTED = "untested"
INSUFFICIENT = "insufficient"
ELIGIBLE = "eligible"  # minimum sample met; still needs statistical comparison


@dataclass(frozen=True)
class Evidence:
    config_id: int
    n_trials: int
    n_sessions: int
    n_days: int
    level: str

    @property
    def message(self) -> str:
        m = app_settings()["evidence"]
        if self.level == UNTESTED:
            return "Not tested yet"
        if self.level == INSUFFICIENT:
            return (f"Insufficient evidence: {self.n_trials}/{m['min_trials_tested']} trials, "
                    f"{self.n_sessions}/{m['min_sessions_tested']} sessions, {self.n_days}/{m['min_days_tested']} days")
        return f"Minimum sample met ({self.n_trials} trials, {self.n_sessions} sessions, {self.n_days} days)"


def evidence_for(db: Database, config_id: int, test_type_prefix: str = "") -> Evidence:
    row = db.query_one(
        """SELECT COUNT(*) AS n_trials,
                  COUNT(DISTINCT t.session_id) AS n_sessions,
                  COUNT(DISTINCT substr(s.started_at, 1, 10)) AS n_days
           FROM trials t JOIN sessions s ON s.id = t.session_id
           WHERE t.config_id = ? AND t.flagged_invalid = 0 AND s.flagged_invalid = 0
             AND t.is_warmup = 0 AND t.test_type LIKE ?""",
        (config_id, test_type_prefix + "%"),
    )
    n_trials, n_sessions, n_days = row["n_trials"], row["n_sessions"], row["n_days"]
    m = app_settings()["evidence"]
    if n_trials == 0:
        level = UNTESTED
    elif n_trials >= m["min_trials_tested"] and n_sessions >= m["min_sessions_tested"] and n_days >= m["min_days_tested"]:
        level = ELIGIBLE
    else:
        level = INSUFFICIENT
    return Evidence(config_id, n_trials, n_sessions, n_days, level)
