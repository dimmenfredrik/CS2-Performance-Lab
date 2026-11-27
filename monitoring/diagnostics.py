"""Keeps the raw data behind every accuracy check, so a questionable result can be investigated.

One small JSON file per run in <data folder>/diagnostics/. A 30-second physical
input check is a few hundred timestamps (roughly 10 KB).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Optional

from core.paths import data_dir
from core.version import VERSION

log = logging.getLogger(__name__)


def diagnostics_dir() -> Path:
    p = data_dir() / "diagnostics"
    p.mkdir(parents=True, exist_ok=True)
    return p


def save(kind: str, raw: dict, result: dict) -> Optional[Path]:
    """Write raw data + result. Returns the file path, or None if it could not be written."""
    try:
        now = datetime.now()
        path = diagnostics_dir() / f"{kind}_{now:%Y%m%d-%H%M%S}.json"
        payload = {"kind": kind, "app_version": VERSION, "recorded_at": now.isoformat(timespec="seconds"),
                   "units": "timestamps are microseconds on Windows' QueryPerformanceCounter clock",
                   "result": result, "raw": raw}
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path
    except OSError:
        log.exception("Could not save raw %s data", kind)
        return None
