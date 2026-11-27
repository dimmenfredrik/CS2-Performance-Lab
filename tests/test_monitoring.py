import sqlite3

import numpy as np
import pytest

from monitoring import selftest
from monitoring.classify import (EARLY, IGNORED, LATE, PERFECT, PRESET_REFERENCE, ClassifierConfig, classify,
                                 summarize, summarize_by_direction)
from monitoring.detector import TransitionDetector
from monitoring.store import StrafeStore

from database.schema import MIGRATIONS

LATEST_SCHEMA = max(v for v, _ in MIGRATIONS)

MS = 1000


def run(events):
    """events: [(key, down, t_ms)] → list of transitions"""
    d = TransitionDetector()
    out = []
    for key, down, t in events:
        tr = d.feed(key, down, int(t * MS))
        if tr:
            out.append(tr)
    return out


# ---- detector ------------------------------------------------------------
def test_gap_is_positive_offset_with_direction():
    (tr,) = run([("A", True, 0), ("A", False, 300), ("D", True, 304)])
    assert (tr.direction, tr.offset_us, tr.prev_hold_us) == ("AD", 4 * MS, 300 * MS)


def test_overlap_is_negative_offset():
    (tr,) = run([("D", True, 0), ("A", True, 250), ("D", False, 257)])
    assert (tr.direction, tr.offset_us, tr.prev_hold_us) == ("DA", -7 * MS, 250 * MS)
    assert tr.t_us == 250 * MS  # the moment the incoming key registered


def test_continuous_adad_gives_one_transition_per_switch():
    trs = run([("A", True, 0), ("A", False, 200), ("D", True, 201), ("A", True, 400), ("D", False, 403),
               ("A", False, 600), ("D", True, 600.5)])
    assert [(t.direction, t.offset_us) for t in trs] == [("AD", 1 * MS), ("DA", -3 * MS), ("AD", 500)]


def test_auto_repeat_and_unmatched_events_are_ignored():
    trs = run([("A", True, 0), ("A", True, 30), ("A", True, 60), ("D", False, 70), ("W", True, 80),
               ("A", False, 100), ("D", True, 102)])
    assert [(t.direction, t.offset_us, t.prev_hold_us) for t in trs] == [("AD", 2 * MS, 100 * MS)]


def test_retapping_the_same_key_is_not_a_switch():
    # A released, A pressed again, then D pressed while A is held and A released: the only
    # switch is the overlap; the stale A release must not produce an "early" result.
    trs = run([("A", True, 0), ("A", False, 100), ("A", True, 150), ("D", True, 300), ("A", False, 306)])
    assert [(t.direction, t.offset_us) for t in trs] == [("AD", -6 * MS)]


def test_tapping_second_key_while_holding_first_is_not_a_switch():
    trs = run([("A", True, 0), ("D", True, 100), ("D", False, 140), ("A", False, 500), ("D", True, 503)])
    assert [(t.direction, t.offset_us) for t in trs] == [("AD", 3 * MS)]


def test_slow_changes_beyond_cap_are_not_recorded():
    assert run([("A", True, 0), ("A", False, 100), ("D", True, 700)]) == []
    assert run([("A", True, 0), ("D", True, 100), ("A", False, 700)]) == []


# ---- classification ------------------------------------------------------
def test_symmetric_classification_and_cutoff():
    cfg = ClassifierConfig(tolerance_us=2000, cutoff_us=200_000)
    assert classify(2000, cfg) == PERFECT and classify(-2000, cfg) == PERFECT
    assert classify(2001, cfg) == EARLY and classify(-2001, cfg) == LATE
    assert classify(250_000, cfg) == IGNORED


def test_reference_preset_rules():
    cfg = ClassifierConfig(preset=PRESET_REFERENCE)
    assert classify(1500, cfg) == PERFECT and classify(1600, cfg) == EARLY
    assert classify(-1, cfg) == LATE


def test_changing_tolerance_reinterprets_the_same_measurements():
    offsets = [-5000, -1500, 0, 1000, 3000, 9000]
    tight, loose = summarize(offsets, ClassifierConfig(tolerance_us=1000)), summarize(offsets, ClassifierConfig(tolerance_us=5000))
    assert tight.pct_perfect == pytest.approx(100 * 2 / 6) and loose.pct_perfect == pytest.approx(100 * 5 / 6)
    # measured values do not depend on the tolerance
    assert tight.mean_overlap_ms == loose.mean_overlap_ms == pytest.approx(3.25)
    assert tight.mean_gap_ms == loose.mean_gap_ms == pytest.approx(13 / 3)
    assert tight.median_offset_ms == loose.median_offset_ms


def test_summary_by_direction_and_empty():
    s = summarize_by_direction([-4000, 1000, 300_000], ["AD", "DA", "AD"], ClassifierConfig())
    assert (s["all"].n, s["AD"].n, s["DA"].n) == (2, 1, 1)
    assert s["all"].n_ignored == 1 and s["AD"].pct_late == 100 and s["DA"].pct_perfect == 100
    empty = summarize([], ClassifierConfig())
    assert empty.n == 0 and empty.pct_perfect is None


# ---- storage --------------------------------------------------------------
def _session(ctx, cfg):
    cid = ctx.configs.save_and_set_current(cfg, "Baseline")
    return cid, ctx.sessions.start(cid)


def test_store_round_trip_and_protection(ctx, baseline_config):
    cid, sid = _session(ctx, baseline_config)
    store = StrafeStore(ctx.db)
    store.insert_batch([(sid, 1_700_000_000_000, "AD", -4200, 250_000), (sid, 1_700_000_000_400, "DA", 900, None)])
    assert store.for_session(sid) == ([-4200, 900], ["AD", "DA"])
    assert store.for_config(cid) == ([-4200, 900], ["AD", "DA"])
    assert store.total() == 2
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("DELETE FROM strafe_events")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("UPDATE strafe_events SET offset_us = 0")
    ctx.sessions.flag_session(sid, "test")
    assert store.for_config(cid) == ([], [])  # flagged sessions are left out of comparisons


def test_early_shot_store_round_trip_and_protection(ctx, baseline_config):
    cid, sid = _session(ctx, baseline_config)
    store = StrafeStore(ctx.db)
    store.insert_early_shot_batch([(sid, 1_700_000_000_000, 50_000, 150_000),
                                   (sid, 1_700_000_000_400, 10_000, 150_000)])
    assert store.early_shot_count(sid) == 2
    store.insert_early_shot_batch([])  # no-op, like insert_batch([])
    assert store.early_shot_count(sid) == 2
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("DELETE FROM early_shot_events")
    with pytest.raises(sqlite3.IntegrityError):
        ctx.db.execute("UPDATE early_shot_events SET offset_us = 0")


def test_a_session_with_no_early_shots_is_zero_not_an_error(ctx, baseline_config):
    """Backward compatibility: a session recorded before this feature existed has no rows at
    all in early_shot_events, and must read back as a clean 0 rather than failing."""
    cid, sid = _session(ctx, baseline_config)
    store = StrafeStore(ctx.db)
    store.insert_batch([(sid, 1_700_000_000_000, "AD", -4200, 250_000)])  # old-style strafe data only
    assert store.early_shot_count(sid) == 0


def test_classifier_settings_persist(ctx):
    store = StrafeStore(ctx.db)
    assert store.classifier() == ClassifierConfig()
    store.save_classifier(ClassifierConfig(tolerance_us=3500, cutoff_us=150_000))
    assert StrafeStore(ctx.db).classifier() == ClassifierConfig(tolerance_us=3500, cutoff_us=150_000)
    with pytest.raises(ValueError):
        store.save_classifier(ClassifierConfig(tolerance_us=-1))


def test_migration_from_version_1_keeps_data(isolated_data_dir, baseline_config):
    """A Milestone 1 database must upgrade in place without losing anything."""
    from core.paths import database_path
    from database import schema
    from database.database import Database, _split_sql
    conn = sqlite3.connect(database_path())
    conn.execute("CREATE TABLE schema_version (version INTEGER NOT NULL)")
    for stmt in _split_sql(schema.MIGRATIONS[0][1]):
        conn.execute(stmt)
    conn.execute("INSERT INTO schema_version VALUES (1)")
    conn.execute("INSERT INTO hardware_configs(content_hash, name, config_json, created_at) VALUES ('h','Old',?, 'x')",
                 (baseline_config.canonical_json(),))
    conn.execute("INSERT INTO sessions(uuid, started_at, status, config_id) VALUES ('u','2026-11-14','completed',1)")
    conn.commit()
    conn.close()
    db = Database()
    assert db.schema_version() == LATEST_SCHEMA
    row = db.query_one("SELECT context, auto_created FROM sessions")
    assert (row["context"], row["auto_created"]) == ("unspecified", 0)
    assert db.query_one("SELECT name FROM hardware_configs")["name"] == "Old"
    db.close()


# ---- self-test analysis ---------------------------------------------------
def test_selftest_analysis_reports_interval_error_and_latency():
    sent = [(0, 5000), (20_000, 22_000), (40_000, 41_000)]
    received = [(True, 300), (False, 5400), (True, 20_250), (False, 22_250), (True, 40_500), (False, 41_300)]
    r = selftest.analyse(sent, received)
    assert r["n_matched"] == 3
    assert r["mean_error_us"] == pytest.approx((100 + 0 - 200) / 3)
    assert r["max_abs_error_us"] == 200
    assert r["mean_latency_us"] == pytest.approx(np.mean([300, 400, 250, 250, 500, 300]))
    assert "Software-only interval error" in selftest.describe(r)


def test_selftest_refuses_to_report_when_events_are_missing():
    r = selftest.analyse([(0, 1000), (5000, 6000)], [(True, 10), (False, 1010)])
    assert r["n_matched"] == 1 and "mean_error_us" not in r
    assert "can't be matched" in selftest.describe(r)
