"""SQLite connection management, migrations and backups."""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional

from core.paths import backup_dir, database_path
from database.schema import MIGRATIONS

log = logging.getLogger(__name__)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Database:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else database_path()
        self.conn = sqlite3.connect(self.path, isolation_level=None)  # autocommit; explicit transactions below
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.execute("PRAGMA synchronous = FULL")
        self.migrate()

    # ---- schema ---------------------------------------------------------
    def schema_version(self) -> int:
        self.conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        row = self.conn.execute("SELECT MAX(version) AS v FROM schema_version").fetchone()
        return row["v"] or 0

    def migrate(self) -> None:
        current = self.schema_version()
        newest = max(v for v, _ in MIGRATIONS)
        if current > newest:
            raise RuntimeError(
                f"This database was upgraded by a newer version of CS2 Performance Lab (data format {current}; "
                f"this version understands up to {newest}). Start the newer version instead. Nothing was changed.")
        for version, sql in MIGRATIONS:
            if version <= current:
                continue
            log.info("Applying database migration %d", version)
            if self.path.exists() and current > 0:
                self.backup(reason=f"pre-migration-{version}")
            with self.transaction():
                for statement in _split_sql(sql):
                    self.conn.execute(statement)
                self.conn.execute("INSERT INTO schema_version(version) VALUES (?)", (version,))

    # ---- helpers --------------------------------------------------------
    def transaction(self):
        return _Transaction(self.conn)

    def execute(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Cursor:
        return self.conn.execute(sql, tuple(params))

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[sqlite3.Row]:
        return self.conn.execute(sql, tuple(params)).fetchall()

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> sqlite3.Row | None:
        return self.conn.execute(sql, tuple(params)).fetchone()

    # ---- backups --------------------------------------------------------
    def backup(self, reason: str = "manual", keep_last: int = 20) -> Path:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        target = backup_dir() / f"performance_lab_{stamp}_{reason}.sqlite3"
        dest = sqlite3.connect(target)
        try:
            self.conn.backup(dest)
        finally:
            dest.close()
        log.info("Database backed up to %s", target)
        self._prune_backups(keep_last)
        return target

    def backup_if_due(self, min_hours: float, keep_last: int = 7) -> Optional[Path]:
        """Automatic backup, at most once per `min_hours`. Each backup is a full copy, so this
        keeps the disk use of backups at roughly (keep_last + 1) × the database size."""
        files = sorted(backup_dir().glob("performance_lab_*_startup.sqlite3"), key=lambda p: p.stat().st_mtime)
        if files and (datetime.now().timestamp() - files[-1].stat().st_mtime) < min_hours * 3600:
            return None
        return self.backup(reason="startup", keep_last=keep_last)

    def size_bytes(self) -> dict[str, int]:
        """Disk use: database (including its write-ahead log) and backups."""
        db = sum(p.stat().st_size for p in (self.path, Path(str(self.path) + "-wal")) if p.exists())
        backups = sum(p.stat().st_size for p in backup_dir().glob("performance_lab_*.sqlite3"))
        return {"database": db, "backups": backups}

    @staticmethod
    def _prune_backups(keep_last: int) -> None:
        files = sorted(backup_dir().glob("performance_lab_*.sqlite3"))
        for old in files[:-keep_last] if keep_last > 0 else []:
            try:
                old.unlink()
            except OSError:
                log.warning("Could not remove old backup %s", old)

    def close(self) -> None:
        self.conn.close()


class _Transaction:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        self.conn.execute("ROLLBACK" if exc_type else "COMMIT")
        return False


def _split_sql(script: str) -> list[str]:
    """Split a script into statements, keeping trigger bodies (BEGIN ... END;) intact."""
    statements, buf = [], []
    for line in script.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("--"):
            continue
        buf.append(line)
        joined = "\n".join(buf)
        if stripped.endswith(";") and sqlite3.complete_statement(joined):
            statements.append(joined)
            buf = []
    if buf:
        statements.append("\n".join(buf))
    return statements
