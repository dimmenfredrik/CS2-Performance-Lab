"""Database access for strafe measurements, classifier settings and self-test results."""
from __future__ import annotations

from typing import Iterable, Optional, Sequence

from database.database import Database, utc_now
from monitoring.classify import ClassifierConfig

SOURCE_RAW_INPUT = 1

_KEYS = {"tolerance_us": "strafe.tolerance_us", "cutoff_us": "strafe.cutoff_us", "preset": "strafe.preset"}


class StrafeStore:
    def __init__(self, db: Database):
        self.db = db

    # ---- classifier settings -------------------------------------------
    def classifier(self) -> ClassifierConfig:
        rows = {r["key"]: r["value"] for r in self.db.query("SELECT key, value FROM user_settings")}
        d = ClassifierConfig()
        try:
            return ClassifierConfig(
                tolerance_us=int(rows.get(_KEYS["tolerance_us"], d.tolerance_us)),
                cutoff_us=int(rows.get(_KEYS["cutoff_us"], d.cutoff_us)),
                preset=rows.get(_KEYS["preset"], d.preset),
            )
        except ValueError:
            return d

    def save_classifier(self, cfg: ClassifierConfig) -> None:
        cfg.validate()
        with self.db.transaction() as conn:
            for field, key in _KEYS.items():
                conn.execute(
                    "INSERT INTO user_settings(key, value) VALUES (?, ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                    (key, str(getattr(cfg, field))),
                )

    # ---- measurements ---------------------------------------------------
    def insert_batch(self, rows: Sequence[tuple[int, int, str, int, Optional[int]]]) -> None:
        """rows: (session_id, occurred_ms, direction, offset_us, prev_hold_us)"""
        if not rows:
            return
        with self.db.transaction() as conn:
            conn.executemany(
                "INSERT INTO strafe_events(session_id, occurred_ms, direction, offset_us, prev_hold_us, source) "
                f"VALUES (?,?,?,?,?,{SOURCE_RAW_INPUT})",
                rows,
            )

    def for_session(self, session_id: int) -> tuple[list[int], list[str]]:
        rows = self.db.query(
            "SELECT offset_us, direction FROM strafe_events WHERE session_id = ? ORDER BY id", (session_id,))
        return [r["offset_us"] for r in rows], [r["direction"] for r in rows]

    def for_config(self, config_id: int, context: Optional[str] = None) -> tuple[list[int], list[str]]:
        sql = ("SELECT e.offset_us, e.direction FROM strafe_events e JOIN sessions s ON s.id = e.session_id "
               "WHERE s.config_id = ? AND s.flagged_invalid = 0")
        params: list = [config_id]
        if context:
            sql += " AND s.context = ?"
            params.append(context)
        rows = self.db.query(sql + " ORDER BY e.id", params)
        return [r["offset_us"] for r in rows], [r["direction"] for r in rows]

    def recent(self, session_id: int, limit: int = 200) -> list[dict]:
        rows = self.db.query(
            "SELECT occurred_ms, direction, offset_us FROM strafe_events WHERE session_id = ? "
            "ORDER BY id DESC LIMIT ?", (session_id, limit))
        return [dict(r) for r in reversed(rows)]

    def total(self) -> int:
        return self.db.query_one("SELECT COUNT(*) AS n FROM strafe_events")["n"]

    # ---- estimated early shots -------------------------------------------
    def insert_early_shot_batch(self, rows: Sequence[tuple[int, int, int, int]]) -> None:
        """rows: (session_id, occurred_ms, offset_us, window_us)"""
        if not rows:
            return
        with self.db.transaction() as conn:
            conn.executemany(
                "INSERT INTO early_shot_events(session_id, occurred_ms, offset_us, window_us, source) "
                f"VALUES (?,?,?,?,{SOURCE_RAW_INPUT})",
                rows,
            )

    def early_shot_count(self, session_id: int) -> int:
        return self.db.query_one(
            "SELECT COUNT(*) AS n FROM early_shot_events WHERE session_id = ?", (session_id,))["n"]

    # ---- self-test results ----------------------------------------------
    def save_selftest(self, result: dict) -> None:
        self.db.execute(
            """INSERT INTO capture_selftests(ran_at, n_sent, n_matched, mean_error_us, sd_error_us,
                                             p95_abs_error_us, max_abs_error_us, mean_latency_us, note)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (utc_now(), result["n_sent"], result["n_matched"], result.get("mean_error_us"),
             result.get("sd_error_us"), result.get("p95_abs_error_us"), result.get("max_abs_error_us"),
             result.get("mean_latency_us"), result.get("note", "")),
        )

    def last_selftest(self) -> Optional[dict]:
        row = self.db.query_one("SELECT * FROM capture_selftests ORDER BY id DESC LIMIT 1")
        return dict(row) if row else None

    # ---- physical input check results ------------------------------------
    def save_validation(self, result: dict) -> None:
        self.db.execute(
            """INSERT INTO input_validations(ran_at, n_events, n_intervals, interval_us, jitter_sd_us,
                                             p95_residual_us, note) VALUES (?,?,?,?,?,?,?)""",
            (utc_now(), result["n_events"], result["n_intervals"], result.get("interval_us"),
             result.get("jitter_sd_us"), result.get("p95_residual_us"), result.get("note", "")),
        )

    def last_validation(self) -> Optional[dict]:
        row = self.db.query_one("SELECT * FROM input_validations ORDER BY id DESC LIMIT 1")
        return dict(row) if row else None
