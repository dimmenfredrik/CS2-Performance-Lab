import sqlite3

import pytest

from database.database import Database
from services.session_service import Measurement

from database.schema import MIGRATIONS

LATEST_SCHEMA = max(v for v, _ in MIGRATIONS)


def _seed(ctx, cfg):
    cid = ctx.configs.save_and_set_current(cfg, "Baseline")
    sid = ctx.sessions.start(cid, stage="baseline")
    tid = ctx.sessions.record_trial(sid, "flick", "v1", [Measurement("accuracy", 0.8, "ratio", "hardware")])
    return cid, sid, tid


def test_schema_created_and_versioned(ctx):
    assert ctx.db.schema_version() == LATEST_SCHEMA
    tables = {r["name"] for r in ctx.db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"hardware_configs", "config_events", "sessions", "trials", "measurements", "strafe_events",
            "user_settings", "capture_selftests"} <= tables


def test_reopen_does_not_reapply_migrations(ctx):
    path = ctx.db.path
    ctx.close()
    db = Database(path)
    assert db.schema_version() == LATEST_SCHEMA
    db.close()


@pytest.mark.parametrize("table", ["hardware_configs", "config_events", "sessions", "trials", "measurements"])
def test_deletes_are_blocked(ctx, baseline_config, table):
    _seed(ctx, baseline_config)
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute(f"DELETE FROM {table}")
    assert ctx.db.query_one(f"SELECT COUNT(*) AS n FROM {table}")["n"] >= 1


def test_recorded_values_are_immutable(ctx, baseline_config):
    cid, sid, tid = _seed(ctx, baseline_config)
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("UPDATE measurements SET value = 0.99")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("UPDATE hardware_configs SET config_json = '{}'")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("UPDATE trials SET config_id = 99 WHERE id = ?", (tid,))
    # flagging is allowed
    ctx.sessions.flag_trial(tid, "distracted")
    assert ctx.db.query_one("SELECT flagged_invalid FROM trials WHERE id=?", (tid,))["flagged_invalid"] == 1


def test_measurement_source_is_enforced(ctx, baseline_config):
    with pytest.raises(ValueError):
        Measurement("x", 1.0, "", "guess")
    _, _, tid = _seed(ctx, baseline_config)
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("INSERT INTO measurements(trial_id, metric, value, source) VALUES (?, 'x', 1, 'guess')", (tid,))


def test_backup_is_a_complete_copy(ctx, baseline_config):
    _seed(ctx, baseline_config)
    path = ctx.db.backup(reason="test")
    copy = sqlite3.connect(path)
    assert copy.execute("SELECT COUNT(*) FROM measurements").fetchone()[0] == 1
    copy.close()


def test_backup_rotation(ctx):
    for _ in range(5):
        ctx.db.backup(reason="rot", keep_last=3)
    from core.paths import backup_dir
    assert len(list(backup_dir().glob("performance_lab_*.sqlite3"))) == 3


def test_startup_backup_is_at_most_daily(ctx):
    assert ctx.db.backup_if_due(20) is not None
    assert ctx.db.backup_if_due(20) is None
    assert ctx.db.size_bytes()["backups"] > 0


def test_older_app_refuses_a_newer_database(ctx):
    path = ctx.db.path
    ctx.db.execute("INSERT INTO schema_version(version) VALUES (999)")
    ctx.close()
    with pytest.raises(RuntimeError, match="newer version"):
        Database(path)
