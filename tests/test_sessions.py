import json

import pytest

from database.database import Database
from services import dashboard
from services.evidence import ELIGIBLE, INSUFFICIENT, UNTESTED, evidence_for
from services.export_service import export_all
from services.session_service import Measurement, SessionError, SessionManager


def test_session_lifecycle(ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    sid = ctx.sessions.start(cid, stage="baseline")
    with pytest.raises(SessionError):
        ctx.sessions.start(cid)
    ctx.sessions.end(sid, self_rating=4, notes="good")
    s = ctx.sessions.list_sessions()[0]
    assert s["status"] == "completed" and s["self_rating"] == 4 and s["ended_at"]
    with pytest.raises(SessionError):
        ctx.sessions.record_trial(sid, "flick", "v1", [])


def test_interrupted_sessions_are_recovered_not_lost(ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    sid = ctx.sessions.start(cid)
    ctx.sessions.record_trial(sid, "flick", "v1", [Measurement("accuracy", 0.7, "ratio", "hardware")])
    path = ctx.db.path
    ctx.close()  # simulate crash: session never ended
    db = Database(path)
    sm = SessionManager(db)
    assert sm.recover_interrupted() == 1
    s = sm.list_sessions()[0]
    assert s["status"] == "interrupted" and s["n_trials"] == 1
    db.close()


def test_trial_inherits_session_config(ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    sid = ctx.sessions.start(cid)
    tid = ctx.sessions.record_trial(sid, "flick", "v1", [Measurement("accuracy", 0.7, "ratio", "hardware")])
    assert ctx.db.query_one("SELECT config_id FROM trials WHERE id=?", (tid,))["config_id"] == cid


def test_evidence_levels(ctx, baseline_config, monkeypatch):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    assert evidence_for(ctx.db, cid).level == UNTESTED
    sid = ctx.sessions.start(cid)
    ctx.sessions.record_trial(sid, "flick", "v1", [Measurement("a", 1, "", "hardware")], is_warmup=True)
    assert evidence_for(ctx.db, cid).level == UNTESTED  # warm-up doesn't count
    ctx.sessions.record_trial(sid, "flick", "v1", [Measurement("a", 1, "", "hardware")])
    assert evidence_for(ctx.db, cid).level == INSUFFICIENT
    # lower thresholds to check the eligible path
    from core import settings
    monkeypatch.setitem(settings.app_settings()["evidence"], "min_trials_tested", 1)
    monkeypatch.setitem(settings.app_settings()["evidence"], "min_sessions_tested", 1)
    monkeypatch.setitem(settings.app_settings()["evidence"], "min_days_tested", 1)
    assert evidence_for(ctx.db, cid).level == ELIGIBLE
    ctx.sessions.flag_session(sid, "test")
    assert evidence_for(ctx.db, cid).level == UNTESTED  # flagged sessions are excluded


def test_dashboard_never_names_a_winner_without_analysis(ctx, baseline_config):
    d = dashboard.load(ctx)
    assert d.current is None and d.n_trials == 0 and d.score_series == []
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    d = dashboard.load(ctx)
    assert d.current.name == "Baseline"
    assert d.best_keyboard == dashboard.NOT_DETERMINABLE
    assert d.best_sensitivity == dashboard.NOT_DETERMINABLE


def test_export_csv_and_json(ctx, baseline_config, tmp_path):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    sid = ctx.sessions.start(cid)
    ctx.sessions.record_trial(sid, "flick", "v1", [Measurement("accuracy", 0.7, "ratio", "hardware")])
    csvs = export_all(ctx.db, "csv", tmp_path)
    assert {p.name for p in csvs} == {"configurations.csv", "config_history.csv", "sessions.csv", "trials.csv",
                                      "measurements.csv", "strafe_events.csv", "capture_selftests.csv"}
    assert "hardware" in (csvs[0].parent / "measurements.csv").read_text()
    (js,) = export_all(ctx.db, "json", tmp_path)
    data = json.loads(js.read_text())
    assert data["configurations"][0]["config"]["cs2"]["sensitivity"] == 1.4
    assert data["measurements"][0]["source"] == "hardware"
