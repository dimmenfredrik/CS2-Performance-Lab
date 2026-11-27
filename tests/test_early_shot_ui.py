"""Movement Lab's compact 'Est. early shots' line: dynamic text, and hidden/clean when there's
nothing to show. Does not touch layout/colour/spacing — the label lives in the existing
'All switches' tile, not a new card."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from domain.models import CS2Config, HardwareConfig, KeyConfig, MouseConfig, WootingConfig  # noqa: E402
from interface.movement_lab import MovementLabPage  # noqa: E402
from monitoring.service import MonitorService  # noqa: E402
from tests.test_monitor_service import FakeCapture  # noqa: E402


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def hw():
    key = KeyConfig(actuation_mm=0.35, rapid_trigger=True, rt_press_mm=0.70, rt_release_mm=0.40)
    return HardwareConfig(keyboard=WootingConfig(keys={k: key for k in "WASD"}),
                          mouse=MouseConfig(dpi=400, polling_hz=2000), cs2=CS2Config(sensitivity=1.5))


def _session_with(ctx, cid, strafe_offsets, n_early_shots):
    sid = ctx.sessions.start(cid, context="free_play", auto_created=True)
    for i, o in enumerate(strafe_offsets):
        ctx.db.execute("INSERT INTO strafe_events(session_id, occurred_ms, direction, offset_us) VALUES (?,?,?,?)",
                       (sid, 1_700_000_000_000 + i * 100, "AD" if i % 2 == 0 else "DA", o))
    for i in range(n_early_shots):
        ctx.db.execute(
            "INSERT INTO early_shot_events(session_id, occurred_ms, offset_us, window_us) VALUES (?,?,?,?)",
            (sid, 1_700_000_000_000 + i * 100, 50_000, 150_000))
    ctx.sessions.end(sid)
    return sid


def _page(ctx):
    page = MovementLabPage(ctx, MonitorService(ctx, capture_factory=FakeCapture))
    page.refresh()
    page.dist_disc.set_open(True, animate=False)  # the tile lives in a closed-by-default disclosure
    return page


def test_shows_compact_early_shot_line_with_count_and_percentage(ctx, qapp):
    cid = ctx.configs.save_and_set_current(hw(), "Setup")
    _session_with(ctx, cid, [1000, -2000, 3000, -4000], n_early_shots=1)
    page = _page(ctx)
    assert page.early_shot_label.isVisibleTo(page)
    text = page.early_shot_label.text()
    assert "1" in text and "4" in text and "strafes" in text.lower()
    assert "25%" in text


def test_shows_zero_cleanly_when_there_are_strafes_but_no_early_shots(ctx, qapp):
    cid = ctx.configs.save_and_set_current(hw(), "Setup")
    _session_with(ctx, cid, [1000, -2000], n_early_shots=0)
    page = _page(ctx)
    assert page.early_shot_label.isVisibleTo(page)
    text = page.early_shot_label.text()
    assert "0" in text and "0%" in text


def test_hidden_when_there_is_no_session_data_at_all(ctx, qapp):
    ctx.configs.save_and_set_current(hw(), "Setup")  # no sessions recorded yet
    page = _page(ctx)
    assert not page.early_shot_label.isVisibleTo(page)
