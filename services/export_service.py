"""Export all recorded data to CSV and JSON. Exports are read-only copies."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from core.paths import export_dir
from database.database import Database

TABLES = {
    "configurations": "SELECT id, content_hash, name, notes, created_at, config_json FROM hardware_configs ORDER BY id",
    "config_history": "SELECT id, config_id, event_type, note, created_at FROM config_events ORDER BY id",
    "sessions": "SELECT * FROM sessions ORDER BY id",
    "trials": "SELECT * FROM trials ORDER BY id",
    "measurements": """SELECT m.id, m.trial_id, t.session_id, t.config_id, t.test_type, m.metric, m.value, m.unit, m.source
                       FROM measurements m JOIN trials t ON t.id = m.trial_id ORDER BY m.id""",
    "strafe_events": """SELECT e.id, e.session_id, s.config_id, e.occurred_ms, e.direction, e.offset_us,
                               e.prev_hold_us, e.source
                        FROM strafe_events e JOIN sessions s ON s.id = e.session_id ORDER BY e.id""",
    "capture_selftests": "SELECT * FROM capture_selftests ORDER BY id",
}


def export_all(db: Database, fmt: str, target_dir: Path | None = None) -> list[Path]:
    if fmt not in ("csv", "json"):
        raise ValueError("Format must be 'csv' or 'json'")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = (target_dir or export_dir()) / f"export_{stamp}"
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    if fmt == "json":
        payload = {name: [dict(r) for r in db.query(sql)] for name, sql in TABLES.items()}
        for row in payload["configurations"]:
            row["config"] = json.loads(row.pop("config_json"))
        path = out_dir / "cs2_performance_lab.json"
        path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        written.append(path)
    else:
        for name, sql in TABLES.items():
            cur = db.execute(sql)
            cols = [d[0] for d in cur.description]
            path = out_dir / f"{name}.csv"
            with open(path, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(cols)
                w.writerows(tuple(r) for r in cur.fetchall())
            written.append(path)
    return written
