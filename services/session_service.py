"""Session lifecycle and trial recording.

A session is one sitting of testing under one configuration snapshot. If the
app closes unexpectedly, an open session is marked 'interrupted' on next start
— its trials are kept, and analysis can decide whether to use them.
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Iterable, Optional

from database.database import Database, utc_now
from database.schema import MEASUREMENT_SOURCES

log = logging.getLogger(__name__)

# Session contexts. baseline = reference pool for config comparisons; deathmatch / warmup = tracked but
# excluded from baseline stats. drill = standardized routine; free_play = ordinary play (legacy).
# match = competitive / Premier / Wingman, set automatically from CS2's game state.
CONTEXTS = ("unspecified", "drill", "free_play", "baseline", "deathmatch", "warmup", "match")

# Human-readable labels and descriptions for the UI session type picker
CONTEXT_META = {
    "baseline": {
        "label": "Baseline",
        "description": "Reference data at your current settings. Builds the comparison pool.",
    },
    "deathmatch": {
        "label": "Deathmatch",
        "description": "Live play — tracked but kept separate from your baseline stats.",
    },
    "warmup": {
        "label": "Warmup",
        "description": "Pre-game warmup. Logged for reference, not counted in statistics.",
    },
}
STAGES = ("unassigned", "baseline", "keyboard", "sensitivity", "combined", "long_term")


@dataclass(frozen=True)
class Measurement:
    metric: str
    value: float
    unit: str
    source: str  # one of MEASUREMENT_SOURCES

    def __post_init__(self):
        if self.source not in MEASUREMENT_SOURCES:
            raise ValueError(f"Unknown measurement source '{self.source}'")
        if self.value != self.value:  # NaN
            raise ValueError(f"Measurement {self.metric} is NaN")


class SessionError(RuntimeError):
    pass


class SessionManager:
    def __init__(self, db: Database):
        self.db = db

    # ---- lifecycle ------------------------------------------------------
    def recover_interrupted(self) -> int:
        cur = self.db.execute(
            "UPDATE sessions SET status='interrupted', ended_at=? WHERE status='active'", (utc_now(),)
        )
        if cur.rowcount:
            log.warning("Marked %d unfinished session(s) as interrupted", cur.rowcount)
        return cur.rowcount

    def active_session(self) -> Optional[dict]:
        row = self.db.query_one("SELECT * FROM sessions WHERE status='active' ORDER BY id DESC LIMIT 1")
        return dict(row) if row else None

    def start(self, config_id: int, stage: str = "unassigned", notes: str = "", *,
              context: str = "unspecified", auto_created: bool = False,
              game_mode: Optional[str] = None, map_name: Optional[str] = None) -> int:
        if stage not in STAGES:
            raise ValueError(f"Unknown stage '{stage}'")
        if context not in CONTEXTS:
            raise ValueError(f"Unknown context '{context}'")
        if self.active_session():
            raise SessionError("A session is already active — end it first")
        cur = self.db.execute(
            """INSERT INTO sessions(uuid, started_at, status, stage, config_id, notes, context, auto_created,
                                    game_mode, map_name)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (str(uuid.uuid4()), utc_now(), "active", stage, config_id, notes, context, int(auto_created),
             game_mode, map_name),
        )
        log.info("Started session %s (config %s, stage %s)", cur.lastrowid, config_id, stage)
        return cur.lastrowid

    def end(self, session_id: int, self_rating: Optional[int] = None, notes: Optional[str] = None) -> None:
        row = self.db.query_one("SELECT status, notes FROM sessions WHERE id=?", (session_id,))
        if row is None:
            raise SessionError(f"No session {session_id}")
        if row["status"] != "active":
            raise SessionError(f"Session {session_id} is not active")
        if self_rating is not None and not 1 <= self_rating <= 5:
            raise ValueError("Self-rating must be 1–5")
        self.db.execute(
            "UPDATE sessions SET status='completed', ended_at=?, self_rating=?, notes=? WHERE id=?",
            (utc_now(), self_rating, notes if notes is not None else row["notes"], session_id),
        )
        log.info("Ended session %s", session_id)

    def flag_session(self, session_id: int, reason: str) -> None:
        if not reason.strip():
            raise ValueError("A reason is required when flagging a session")
        self.db.execute("UPDATE sessions SET flagged_invalid=1, flag_reason=? WHERE id=?", (reason, session_id))

    def unflag_session(self, session_id: int) -> None:
        self.db.execute("UPDATE sessions SET flagged_invalid=0, flag_reason='' WHERE id=?", (session_id,))

    # ---- trials ---------------------------------------------------------
    def record_trial(
        self,
        session_id: int,
        test_type: str,
        protocol_version: str,
        measurements: Iterable[Measurement],
        *,
        block_index: int = 0,
        attempt_index: int = 0,
        duration_ms: Optional[float] = None,
        is_warmup: bool = False,
        raw_data_path: Optional[str] = None,
    ) -> int:
        session = self.db.query_one("SELECT status, config_id FROM sessions WHERE id=?", (session_id,))
        if session is None or session["status"] != "active":
            raise SessionError("Trials can only be recorded into an active session")
        measurements = list(measurements)
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO trials(session_id, config_id, test_type, protocol_version, block_index, attempt_index,
                                      started_at, duration_ms, is_warmup, raw_data_path)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (session_id, session["config_id"], test_type, protocol_version, block_index, attempt_index,
                 utc_now(), duration_ms, int(is_warmup), raw_data_path),
            )
            trial_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO measurements(trial_id, metric, value, unit, source) VALUES (?,?,?,?,?)",
                [(trial_id, m.metric, float(m.value), m.unit, m.source) for m in measurements],
            )
        return trial_id

    def flag_trial(self, trial_id: int, reason: str) -> None:
        if not reason.strip():
            raise ValueError("A reason is required when flagging a trial")
        self.db.execute("UPDATE trials SET flagged_invalid=1, flag_reason=? WHERE id=?", (reason, trial_id))

    # ---- queries --------------------------------------------------------
    def list_sessions(self, limit: int = 500) -> list[dict]:
        rows = self.db.query(
            """SELECT s.*, c.name AS config_name,
                      (SELECT COUNT(*) FROM trials t WHERE t.session_id = s.id) AS n_trials,
                      (SELECT COUNT(*) FROM strafe_events e WHERE e.session_id = s.id) AS n_strafes
               FROM sessions s JOIN hardware_configs c ON c.id = s.config_id
               ORDER BY s.id DESC LIMIT ?""",
            (limit,),
        )
        from services.config_service import ConfigManager
        labels = ConfigManager(self.db).labels()
        out = []
        for r in rows:
            d = dict(r)
            d["config_label"] = labels.get(d["config_id"], d["config_name"])
            out.append(d)
        return out
