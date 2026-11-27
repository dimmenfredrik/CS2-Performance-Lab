"""Session clumping and time-range rollups: display-layer only, raw rows untouched."""
import datetime as dt
import os

import pytest

from services import session_blocks as B

UTC = dt.timezone.utc


def iso(day, h, m=0, s=0):
    return dt.datetime(2026, 11, day, h, m, s, tzinfo=UTC).isoformat(timespec="milliseconds")


def row(id_, start, end, n=5, cfg=1, map_name="5e_aimhub", context="free_play", mode="custom", flagged=0):
    return {"id": id_, "started_at": start, "ended_at": end, "config_id": cfg, "map_name": map_name,
            "context": context, "game_mode": mode, "flagged_invalid": flagged, "n_strafes": n}


# ── clumping rules ────────────────────────────────────────────────────────────

def test_contiguous_fragments_of_one_stream_merge():
    rows = [row(i, iso(17, 1, 0, 2 * i), iso(17, 1, 0, 2 * i + 1), n=3) for i in range(28)]
    blocks = B.build_blocks(rows)
    assert len(blocks) == 1
    b = blocks[0]
    assert b.merged == 28 and b.n_strafes == 84 and b.started_at == iso(17, 1, 0, 0)
    assert b.session_ids == list(range(28))


def test_interleaved_flicker_of_another_mode_does_not_break_a_block():
    rows = []
    for i in range(10):   # free play, deathmatch, free play, ... (GSI flicker on a community server)
        ctx, mode = ("deathmatch", "deathmatch") if i % 2 else ("free_play", "custom")
        rows.append(row(i, iso(17, 1, 0, i), iso(17, 1, 0, i), n=2, context=ctx, mode=mode))
    blocks = B.build_blocks(rows)
    assert sorted((b.context, b.merged) for b in blocks) == [("deathmatch", 5), ("free_play", 5)]


def test_gap_of_ten_minutes_or_more_splits():
    rows = [row(1, iso(17, 1, 0), iso(17, 1, 5)),
            row(2, iso(17, 1, 14, 59), iso(17, 1, 20)),      # 9 min 59 s after row 1 ended: merges
            row(3, iso(17, 1, 30), iso(17, 1, 35))]          # exactly 10 min: new block
    blocks = B.build_blocks(rows)
    assert [b.session_ids for b in blocks] == [[3], [1, 2]]  # newest first


@pytest.mark.parametrize("change", [{"cfg": 2}, {"map_name": "de_mirage"}, {"context": "deathmatch"},
                                    {"mode": "gungameprogressive"}, {"flagged": 1}])
def test_different_config_map_mode_or_flag_never_merge(change):
    rows = [row(1, iso(17, 1, 0), iso(17, 1, 1)), row(2, iso(17, 1, 2), iso(17, 1, 3), **change)]
    assert len(B.build_blocks(rows)) == 2


def test_open_session_without_end_uses_its_start():
    rows = [row(1, iso(17, 1, 0), None), row(2, iso(17, 1, 5), None)]
    assert len(B.build_blocks(rows)) == 1


# ── against the database ──────────────────────────────────────────────────────

def _ms(day, h, m=0):
    return int(dt.datetime(2026, 11, day, h, m, tzinfo=UTC).timestamp() * 1000)


def _add(ctx, cid, when_ms, offsets, map_name="5e_aimhub", flag=False):
    sid = ctx.sessions.start(cid, context="free_play", auto_created=True, game_mode="custom", map_name=map_name)
    for i, o in enumerate(offsets):
        ctx.db.execute("INSERT INTO strafe_events(session_id, occurred_ms, direction, offset_us) VALUES (?,?,?,?)",
                       (sid, when_ms + i * 100, "AD" if i % 2 == 0 else "DA", o))
    ctx.sessions.end(sid)
    if flag:
        ctx.sessions.flag_session(sid, "test")
    return sid


def test_block_strafes_are_pooled_and_raw_rows_untouched(ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    a = _add(ctx, cid, _ms(17, 1), [1000, -2000])
    b = _add(ctx, cid, _ms(17, 1, 1), [3000])
    before = [tuple(r) for r in ctx.db.query("SELECT * FROM sessions ORDER BY id")]
    blocks = B.build_blocks(ctx.sessions.list_sessions())
    assert len(blocks) == 1 and blocks[0].session_ids == [a, b] and blocks[0].n_strafes == 3
    offsets, dirs = B.strafes_for_sessions(ctx.db, blocks[0].session_ids)
    assert sorted(offsets) == [-2000, 1000, 3000] and sorted(dirs) == ["AD", "AD", "DA"]
    assert [tuple(r) for r in ctx.db.query("SELECT * FROM sessions ORDER BY id")] == before


def test_rollups_cover_today_week_and_all_on_the_current_config_only(ctx, baseline_config):
    import dataclasses
    other = ctx.configs.save_and_set_current(
        dataclasses.replace(baseline_config, cs2=dataclasses.replace(baseline_config.cs2, sensitivity=2.0)), "Other")
    _add(ctx, other, _ms(18, 20), [9000] * 4)                      # other config: never counted
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    _add(ctx, cid, _ms(1, 20), [1000] * 5)                         # 18 days before 'now'
    _add(ctx, cid, _ms(15, 20), [1000] * 3)                        # 4 days before
    _add(ctx, cid, _ms(19, 7), [1000] * 2)                         # today (gaming day starts 06:00)
    _add(ctx, cid, _ms(19, 8), [1000] * 7, flag=True)              # flagged: excluded
    now = _ms(19, 12)
    count = {k: len(B.strafes_for_rollup(ctx.db, cid, k, now_ms=now)[0]) for k in B.ROLLUPS}
    assert count == {"today": 2, "week": 5, "all": 10}


def test_today_follows_the_gaming_day():
    lo, hi = B.rollup_range("today", now_ms=_ms(19, 3))   # 03:00 belongs to the evening before
    assert hi - lo == 86_400_000 and lo < _ms(18, 23) < hi


# ── estimated early shots ─────────────────────────────────────────────────────

def _add_early_shot(ctx, sid, when_ms, offset_us=50_000, window_us=150_000):
    ctx.db.execute(
        "INSERT INTO early_shot_events(session_id, occurred_ms, offset_us, window_us) VALUES (?,?,?,?)",
        (sid, when_ms, offset_us, window_us))


def test_early_shots_for_sessions_counts_across_a_block(ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    a = _add(ctx, cid, _ms(17, 1), [1000, -2000])
    b = _add(ctx, cid, _ms(17, 1, 1), [3000])
    _add_early_shot(ctx, a, _ms(17, 1) + 50)
    _add_early_shot(ctx, a, _ms(17, 1) + 150)
    _add_early_shot(ctx, b, _ms(17, 1, 1) + 50)
    assert B.early_shots_for_sessions(ctx.db, [a, b]) == 3
    assert B.early_shots_for_sessions(ctx.db, []) == 0


def test_a_session_with_no_early_shots_counts_zero(ctx, baseline_config):
    """Older sessions, recorded before this feature existed, simply have no rows here."""
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    a = _add(ctx, cid, _ms(17, 1), [1000])
    assert B.early_shots_for_sessions(ctx.db, [a]) == 0


def test_early_shots_for_rollup_matches_the_same_config_and_time_window(ctx, baseline_config):
    import dataclasses
    other = ctx.configs.save_and_set_current(
        dataclasses.replace(baseline_config, cs2=dataclasses.replace(baseline_config.cs2, sensitivity=2.0)), "Other")
    other_sid = _add(ctx, other, _ms(19, 7), [9000])
    _add_early_shot(ctx, other_sid, _ms(19, 7) + 50)     # other config: never counted

    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    old = _add(ctx, cid, _ms(1, 20), [1000])
    _add_early_shot(ctx, old, _ms(1, 20) + 50)           # 18 days before 'now': not in "today"
    today_sid = _add(ctx, cid, _ms(19, 7), [1000])
    _add_early_shot(ctx, today_sid, _ms(19, 7) + 50)
    _add_early_shot(ctx, today_sid, _ms(19, 7) + 60)
    flagged = _add(ctx, cid, _ms(19, 8), [1000], flag=True)
    _add_early_shot(ctx, flagged, _ms(19, 8) + 50)       # flagged: excluded

    now = _ms(19, 12)
    assert B.early_shots_for_rollup(ctx.db, cid, "today", now_ms=now) == 2
    assert B.early_shots_for_rollup(ctx.db, cid, "all", now_ms=now) == 3


# ── picker ────────────────────────────────────────────────────────────────────

def test_picker_shows_rollups_then_merged_blocks(ctx, baseline_config):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from interface.movement_lab import MovementLabPage
    from monitoring.service import MonitorService
    from tests.test_monitor_service import FakeCapture
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    now = dt.datetime.now(UTC)
    t0 = int((now - dt.timedelta(minutes=30)).timestamp() * 1000)
    for i in range(28):   # 28 fragments, 5 strafes each, a few seconds apart
        _add(ctx, cid, t0 + i * 3000, [2000, -1000, 15000, -12000, 500])
    page = MovementLabPage(ctx, MonitorService(ctx, capture_factory=FakeCapture))
    texts = [page.session_pick.itemText(i) for i in range(page.session_pick.count())]
    assert texts[0].startswith("Today (all sessions on current config)")
    assert texts[1].startswith("Last 7 days (current config)") and texts[2].startswith("All sessions on current config")
    assert texts[4].endswith("5e_aimhub · 140 strafes (28 merged)")
    assert page.session_pick.currentIndex() == 4               # newest block selected by default
    assert page.card_n.value.text() == "140"                     # all fragments pooled
    page.session_pick.setCurrentIndex(2)                         # all sessions on current config
    assert page.card_n.value.text() == "140"
