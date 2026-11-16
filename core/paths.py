"""Filesystem locations used by the application.

User data (database, backups, logs, exports) lives outside the program folder so
that updating or replacing the code never touches recorded results.

  Windows: %APPDATA%\\CS2PerformanceLab
  Other:   ~/.local/share/CS2PerformanceLab

Set the environment variable CS2LAB_DATA_DIR to override (used by tests).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_DIR_NAME = "CS2PerformanceLab"
PROGRAM_ROOT = Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    override = os.environ.get("CS2LAB_DATA_DIR")
    if override:
        base = Path(override)
    elif sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / APP_DIR_NAME
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / APP_DIR_NAME
    base.mkdir(parents=True, exist_ok=True)
    return base


def database_path() -> Path:
    return data_dir() / "performance_lab.sqlite3"


def backup_dir() -> Path:
    p = data_dir() / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def log_dir() -> Path:
    p = data_dir() / "logs"
    p.mkdir(parents=True, exist_ok=True)
    return p


def export_dir() -> Path:
    p = data_dir() / "exports"
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_dir() -> Path:
    """Bundled, version-controlled configuration (read-only defaults)."""
    return PROGRAM_ROOT / "config"
