"""Warmup Gate: gaming days, measures, verdicts, storage, and the migration-5 tables."""
import datetime as dt
import sqlite3

import pytest

from services import warmup_gate as G

OSLO = dt.timezone(dt.timedelta(hours=1))   # fixed offset keeps the tests independent of the machine's zone


def _ms(y, m, d, hh, mm=0, tz=OSLO) -> int:
    return int(dt.datetime(y, m, d, hh, mm, tzinfo=tz).timestamp() * 1000)


@pytest.fixture
def session_id(ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, name="Base")
    return ctx.sessions.start(cid)


def _add_strafes(ctx, sid, start_ms, offsets_us, step_ms=1000):
    for i, off in enumerate(offsets_us):
        ctx.db.execute("INSERT INTO strafe_events(session_id, occurred_ms, direction, offset_us, prev_hold_us) "
                       "VALUES (?,?,?,?,?)", (sid, start_ms + i * step_ms, "AD" if i % 2 else "DA", off, 150_000))


def _day_offsets(center_us, n=100):
    # deterministic spread of +-3 ms around the centre
    return [center_us + ((i % 7) - 3) * 1000 for i in range(n)]


def test_late_night_counts_as_the_evening_before():
    assert G.gaming_day(_ms(2026, 11, 16, 3, 53), OSLO) == "2026-11-15"
    assert G.gaming_day(_ms(2026, 11, 16, 6, 0), OSLO) == "2026-11-16"
    lo, hi = G.day_bounds_ms("2026-11-15", OSLO)
    assert lo == _ms(2026, 11, 15, 6) and hi == _ms(2026, 11, 16, 6)


def test_measures_ignore_slow_switches_and_count_overlaps():
    m = G.compute_measures([-2000, -1000, 1000, 3000, 900_000])   # 900 ms is not a strafe
    assert m.n == 4
    assert m.median_us == 0 and m.abs_median_us == 0
    assert m.overlap_rate == pytest.approx(0.5)
    assert G.compute_measures([]).n == 0


def test_too_few_strafes_gives_no_verdict(ctx, session_id):
    _add_strafes(ctx, session_id, _ms(2026, 11, 10, 18), _day_offsets(0, n=G.MIN_STRAFES - 1))
    r = G.check_day(ctx.db, "2026-11-10", OSLO)
    assert r.verdict == "too_few"
    assert "need" in G.describe(r)[0]


def test_window_is_only_the_first_minutes(ctx, session_id):
    start = _ms(2026, 11, 10, 18)
    _add_strafes(ctx, session_id, start, _day_offsets(0, n=100))                    # inside the window
    _add_strafes(ctx, session_id, start + (G.WINDOW_S + 60) * 1000, [50_000] * 100)  # later play, ignored
    r = G.check_day(ctx.db, "2026-11-10", OSLO)
    assert r.measures.n == 100 and r.measures.abs_median_us == 0


def test_numbers_only_until_enough_baseline_days(ctx, session_id):
    for d in range(1, G.MIN_BASELINE_DAYS):          # one day short
        _add_strafes(ctx, session_id, _ms(2026, 11, d, 18), _day_offsets(2000))
        G.record_due_check(ctx.db, _ms(2026, 11, d, 23), OSLO)
    r = G.check_day(ctx.db, f"2026-11-{G.MIN_BASELINE_DAYS:02d}", OSLO) or None
    assert r is None  # no strafes on that day yet
    _add_strafes(ctx, session_id, _ms(2026, 11, G.MIN_BASELINE_DAYS, 18), _day_offsets(2000))
    r = G.check_day(ctx.db, f"2026-11-{G.MIN_BASELINE_DAYS:02d}", OSLO)
    assert r.verdict == "no_baseline"


def _build_baseline(ctx, sid, days=10):
    # days with release timing between 1 and 5.5 ms from perfect
    for d in range(1, days + 1):
        _add_strafes(ctx, sid, _ms(2026, 11, d, 18), _day_offsets(500 * d))
        assert G.record_due_check(ctx.db, _ms(2026, 11, d, 23), OSLO) is not None


def test_normal_and_outside(ctx, session_id):
    _build_baseline(ctx, session_id)
    _add_strafes(ctx, session_id, _ms(2026, 11, 11, 18), _day_offsets(3000))
    assert G.check_day(ctx.db, "2026-11-11", OSLO).verdict == "normal"

    _add_strafes(ctx, session_id, _ms(2026, 11, 12, 18), _day_offsets(15_000))
    r = G.check_day(ctx.db, "2026-11-12", OSLO)
    assert r.verdict == "outside" and "abs_median_us" in r.outside
    assert any("above your normal range" in line for line in G.describe(r, user_rule="5 more minutes of DM"))
    assert G.describe(r, user_rule="5 more minutes of DM")[-1] == "Your rule: 5 more minutes of DM"


def test_an_unusually_good_day_is_not_a_warning(ctx, session_id):
    _build_baseline(ctx, session_id)
    _add_strafes(ctx, session_id, _ms(2026, 11, 11, 18), [0] * 100)   # perfect, no spread
    assert G.check_day(ctx.db, "2026-11-11", OSLO).verdict == "normal"


def test_record_waits_for_window_then_stores_once_and_is_immutable(ctx, session_id):
    start = _ms(2026, 11, 10, 18)
    _add_strafes(ctx, session_id, start, _day_offsets(0))
    assert G.record_due_check(ctx.db, start + 60_000, OSLO) is None            # window still open
    assert G.record_due_check(ctx.db, start + G.WINDOW_S * 1000, OSLO) is not None
    assert G.record_due_check(ctx.db, start + G.WINDOW_S * 1000 + 1, OSLO) is None   # already stored
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE warmup_checks SET verdict = 'normal'")
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("DELETE FROM warmup_checks")


def test_flagged_sessions_are_left_out(ctx, session_id):
    _add_strafes(ctx, session_id, _ms(2026, 11, 10, 18), _day_offsets(0))
    ctx.db.execute("UPDATE sessions SET flagged_invalid = 1, flag_reason = 'test' WHERE id = ?", (session_id,))
    assert G.check_day(ctx.db, "2026-11-10", OSLO) is None


def test_gate_vs_matches_reports_counts_until_enough_days(ctx):
    out = G.gate_vs_matches(ctx.db, "76561190000000000", tz=OSLO)
    assert out == {"metric": "counter_strafing_shots_good_ratio", "normal_days": 0, "outside_days": 0,
                   "enough": False}


def test_fast_loop_tables_guard_their_history(ctx, baseline_config):
    a = ctx.configs.save_and_set_current(baseline_config, name="A")
    with pytest.raises(sqlite3.DatabaseError):   # A and B must differ
        ctx.db.execute("INSERT INTO fast_loop_tests(created_at, setting, config_a_id, config_b_id) "
                       "VALUES ('x', 'rapid_trigger', ?, ?)", (a, a))
    import dataclasses
    b_cfg = dataclasses.replace(baseline_config, cs2=dataclasses.replace(baseline_config.cs2, sensitivity=1.2))
    b = ctx.configs.save_and_set_current(b_cfg, name="B")
    ctx.db.execute("INSERT INTO fast_loop_tests(created_at, setting, config_a_id, config_b_id) "
                   "VALUES ('x', 'sensitivity', ?, ?)", (a, b))
    ctx.db.execute("INSERT INTO fast_loop_blocks(test_id, gate_day, sitting_index, block_index, arm, config_id, "
                   "started_at) VALUES (1, '2026-11-16', 0, 0, 'A', ?, 'x')", (a,))
    ctx.db.execute("UPDATE fast_loop_blocks SET status = 'done', ended_at = 'y'")   # finishing a block is fine
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("UPDATE fast_loop_blocks SET arm = 'B'")
    with pytest.raises(sqlite3.DatabaseError):
        ctx.db.execute("DELETE FROM fast_loop_tests")
