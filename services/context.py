"""Application context: one database connection and the services that use it."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from database.database import Database
from services.config_service import ConfigManager
from services.session_service import SessionManager


@dataclass
class AppContext:
    db: Database
    configs: ConfigManager
    sessions: SessionManager

    @staticmethod
    def open(db_path: Optional[Path] = None) -> "AppContext":
        db = Database(db_path)
        return AppContext(db=db, configs=ConfigManager(db), sessions=SessionManager(db))

    def close(self) -> None:
        self.db.close()
