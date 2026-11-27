"""Configuration management: immutable snapshots + an event log of what was current.

Nothing here touches hardware. "Setting current" records that YOU have applied
these settings (in Wootility, the Endgame Gear tool and CS2); Milestone 6 adds
guided application and verification steps.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Optional

from database.database import Database, utc_now
from domain.models import HardwareConfig

log = logging.getLogger(__name__)


@dataclass
class StoredConfig:
    id: int
    name: str
    notes: str
    content_hash: str
    created_at: str
    config: HardwareConfig


class ConfigManager:
    def __init__(self, db: Database):
        self.db = db

    def _row_to_stored(self, row) -> StoredConfig:
        return StoredConfig(
            id=row["id"], name=row["name"], notes=row["notes"], content_hash=row["content_hash"],
            created_at=row["created_at"], config=HardwareConfig.from_json(row["config_json"]),
        )

    def save(self, config: HardwareConfig, name: str, notes: str = "") -> tuple[int, bool]:
        """Store a snapshot. Returns (config_id, created). Identical settings reuse the existing record."""
        config.validate()
        h = config.content_hash
        existing = self.db.query_one("SELECT id FROM hardware_configs WHERE content_hash = ?", (h,))
        if existing:
            return existing["id"], False
        name = name.strip() or f"Config {h[:6]}"
        cur = self.db.execute(
            "INSERT INTO hardware_configs(content_hash, name, notes, config_json, created_at) VALUES (?,?,?,?,?)",
            (h, name, notes, config.canonical_json(), utc_now()),
        )
        log.info("Saved configuration %s (%s)", cur.lastrowid, name)
        return cur.lastrowid, True

    def rename(self, config_id: int, name: str, notes: Optional[str] = None) -> None:
        if not name.strip():
            raise ValueError("Name cannot be empty")
        if notes is None:
            self.db.execute("UPDATE hardware_configs SET name=? WHERE id=?", (name.strip(), config_id))
        else:
            self.db.execute("UPDATE hardware_configs SET name=?, notes=? WHERE id=?", (name.strip(), notes, config_id))

    def get(self, config_id: int) -> StoredConfig:
        row = self.db.query_one("SELECT * FROM hardware_configs WHERE id = ?", (config_id,))
        if row is None:
            raise KeyError(f"No configuration with id {config_id}")
        return self._row_to_stored(row)

    def set_current(self, config_id: int, note: str = "", event_type: str = "set_current") -> None:
        self.get(config_id)  # existence check
        if self.current_id() == config_id:
            return
        self.db.execute(
            "INSERT INTO config_events(config_id, event_type, note, created_at) VALUES (?,?,?,?)",
            (config_id, event_type, note, utc_now()),
        )
        log.info("Configuration %s is now current (%s)", config_id, event_type)

    def save_and_set_current(self, config: HardwareConfig, name: str, notes: str = "") -> int:
        cid, _ = self.save(config, name, notes)
        self.set_current(cid, note="saved from Hardware & Settings")
        return cid

    def current_id(self) -> Optional[int]:
        row = self.db.query_one("SELECT config_id FROM config_events ORDER BY id DESC LIMIT 1")
        return row["config_id"] if row else None

    def current(self) -> Optional[StoredConfig]:
        cid = self.current_id()
        return self.get(cid) if cid is not None else None

    def previous_id(self) -> Optional[int]:
        """The configuration that was current before the present one (the restore target)."""
        current = self.current_id()
        row = self.db.query_one(
            "SELECT config_id FROM config_events WHERE config_id != ? ORDER BY id DESC LIMIT 1", (current or -1,)
        )
        return row["config_id"] if row else None

    def restore(self, config_id: int) -> None:
        self.set_current(config_id, note="restored", event_type="restored")

    def list_configs(self) -> list[dict]:
        rows = self.db.query(
            """
            SELECT c.*,
                   (SELECT COUNT(*) FROM trials t WHERE t.config_id = c.id AND t.flagged_invalid = 0) AS n_trials,
                   (SELECT COUNT(DISTINCT t.session_id) FROM trials t WHERE t.config_id = c.id AND t.flagged_invalid = 0) AS n_sessions,
                   (SELECT MAX(e.created_at) FROM config_events e WHERE e.config_id = c.id) AS last_activated,
                   (SELECT COUNT(*) FROM sessions s WHERE s.config_id = c.id) AS n_all_sessions
            FROM hardware_configs c ORDER BY c.id DESC
            """
        )
        out = []
        for r in rows:
            d = dict(r)
            d["config"] = HardwareConfig.from_json(r["config_json"])
            out.append(d)
        labels = self._labels_for(out)
        for d in out:
            d["label"] = labels[d["id"]]
        return out

    @staticmethod
    def _labels_for(items: list[dict]) -> dict[int, str]:
        """id -> readable label. Two configs with the same key values get told apart by polling rate, then by id."""
        base = {d["id"]: d["config"].label for d in items}
        counts: dict[str, int] = {}
        for lb in base.values():
            counts[lb] = counts.get(lb, 0) + 1
        out = {}
        for d in items:
            lb = base[d["id"]]
            if counts[lb] > 1:
                lb += f" · {d['config'].mouse.polling_hz} Hz"
            out[d["id"]] = lb
        seen: dict[str, int] = {}
        for lb in out.values():
            seen[lb] = seen.get(lb, 0) + 1
        return {cid: (lb if seen[lb] == 1 else f"{lb} (#{cid})") for cid, lb in out.items()}

    def labels(self) -> dict[int, str]:
        """Readable label for every configuration (internal ids stay in the database)."""
        rows = self.db.query("SELECT id, config_json FROM hardware_configs")
        return self._labels_for([{"id": r["id"], "config": HardwareConfig.from_json(r["config_json"])} for r in rows])

    def label(self, config_id: Optional[int]) -> str:
        return self.labels().get(config_id, "—") if config_id is not None else "—"

    def history(self, limit: int = 200) -> list[dict]:
        rows = self.db.query(
            """SELECT e.id, e.created_at, e.event_type, e.note, c.id AS config_id, c.name
               FROM config_events e JOIN hardware_configs c ON c.id = e.config_id
               ORDER BY e.id DESC LIMIT ?""",
            (limit,),
        )
        return [dict(r) for r in rows]
