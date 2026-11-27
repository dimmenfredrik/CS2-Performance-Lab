"""The monitoring engine end to end, with a stand-in for the Windows capture process."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from monitoring.service import MonitorService  # noqa: E402

MS = 1000


class FakeCapture:
    def __init__(self, on_message):
        self.on_message = on_message
        self.running = False

    def start(self):
        self.running = True
        self.on_message(("ready", 1234, 10_000_000, 0))

    def stop(self):
        self.running = False


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def monitor(app, ctx):
    m = MonitorService(ctx, capture_factory=FakeCapture)
    yield m
    m.stop()


def strafe(m, t0_ms, gap_ms=None, overlap_ms=None, first="A"):
    second = "D" if first == "A" else "A"
    m.feed_event(first, True, t0_ms * MS)
    if overlap_ms is not None:
        m.feed_event(second, True, (t0_ms + 200) * MS)
        m.feed_event(first, False, (t0_ms + 200 + overlap_ms) * MS)
    else:
        m.feed_event(first, False, (t0_ms + 200) * MS)
        m.feed_event(second, True, (t0_ms + 200 + gap_ms) * MS)
    m.feed_event(second, False, (t0_ms + 400) * MS)


def test_cannot_start_without_a_configuration(monitor):
    with pytest.raises(RuntimeError):
        monitor.start()
    assert not monitor.monitoring


def test_free_monitoring_opens_and_closes_its_own_session(monitor, ctx, baseline_config, app):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    seen = []
    monitor.transition.connect(lambda tr, sid: seen.append((tr.direction, tr.offset_us, sid)))
    monitor.start()
    app.processEvents()
    assert monitor.capture_ready
    assert ctx.sessions.active_session() is None  # idle monitoring creates no empty session

    strafe(monitor, 0, gap_ms=3)
    strafe(monitor, 1000, overlap_ms=6, first="D")
    session = ctx.sessions.active_session()
    assert session["auto_created"] == 1 and session["context"] == "free_play" and session["config_id"] == cid
    assert seen == [("AD", 3 * MS, session["id"]), ("DA", -6 * MS, session["id"])]

    monitor.stop()
    assert monitor.store.for_session(session["id"]) == ([3 * MS, -6 * MS], ["AD", "DA"])
    assert ctx.sessions.active_session() is None
    assert ctx.sessions.list_sessions()[0]["status"] == "completed"
    assert ctx.sessions.list_sessions()[0]["n_strafes"] == 2


def test_strafes_go_into_a_session_the_user_started(monitor, ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    sid = ctx.sessions.start(cid, stage="baseline")
    monitor.start()
    strafe(monitor, 0, gap_ms=1)
    monitor.stop()
    assert monitor.store.for_session(sid) == ([1 * MS], ["AD"])
    assert ctx.sessions.active_session()["id"] == sid  # the user's session is left running


def test_ending_a_session_mid_monitoring_starts_a_new_one(monitor, ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    first = ctx.sessions.start(cid)
    monitor.start()
    strafe(monitor, 0, gap_ms=2)
    monitor.session_changed()
    ctx.sessions.end(first)
    strafe(monitor, 1000, gap_ms=5)
    second = ctx.sessions.active_session()["id"]
    monitor.flush()
    assert second != first
    assert monitor.store.for_session(first) == ([2 * MS], ["AD"])
    assert monitor.store.for_session(second) == ([5 * MS], ["AD"])


def test_events_are_ignored_when_monitoring_is_off(monitor, ctx, baseline_config):
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    strafe(monitor, 0, gap_ms=2)
    monitor.flush()
    assert monitor.store.total() == 0


def test_capture_failure_is_reported_and_data_kept(monitor, ctx, baseline_config, app):
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    monitor.start()
    strafe(monitor, 0, gap_ms=2)
    monitor._on_message(("error", "boom"))
    monitor._on_message(("stopped",))
    assert not monitor.monitoring and monitor.last_error == "boom"
    assert monitor.store.total() == 1
    assert ctx.sessions.active_session() is None


# ---- estimated early shots (Mouse1 shortly after a counter-strafe key press) ----------------

def test_mouse1_shortly_after_counter_strafe_is_recorded_as_an_early_shot(monitor, ctx, baseline_config):
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    monitor.start()
    monitor.feed_event("A", True, 0)
    monitor.feed_event("D", True, 250 * MS)          # counter-strafe: D pressed while A still held
    monitor.feed_event("MOUSE1", True, 300 * MS)     # fired 50 ms after the counter press
    monitor.feed_event("A", False, 310 * MS)
    monitor.flush()
    session = ctx.sessions.active_session()
    assert monitor.store.early_shot_count(session["id"]) == 1


def test_mouse1_well_after_counter_strafe_is_not_an_early_shot(monitor, ctx, baseline_config):
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    monitor.start()
    monitor.feed_event("A", True, 0)
    monitor.feed_event("D", True, 250 * MS)
    monitor.feed_event("MOUSE1", True, 250 * MS + 1_000 * MS)   # a full second later: not "shortly after"
    monitor.flush()
    # Nothing qualified, so no session was even opened — nothing at all was recorded.
    assert ctx.sessions.active_session() is None
    assert monitor.store.total() == 0


def test_mouse1_with_no_preceding_counter_strafe_is_not_an_early_shot(monitor, ctx, baseline_config):
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    monitor.start()
    monitor.feed_event("MOUSE1", True, 0)
    monitor.flush()
    assert monitor.store.total() == 0  # no session opened either: nothing was recorded at all


def test_mouse1_is_ignored_when_monitoring_is_off(monitor, ctx, baseline_config):
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    monitor.feed_event("A", True, 0)
    monitor.feed_event("D", True, 250 * MS)
    monitor.feed_event("MOUSE1", True, 260 * MS)
    monitor.flush()
    assert ctx.sessions.active_session() is None


def test_mouse1_release_is_harmless(monitor, ctx, baseline_config):
    """Only the down edge is used for shot timing; an up event must not raise or get stored."""
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    monitor.start()
    monitor.feed_event("A", True, 0)
    monitor.feed_event("D", True, 250 * MS)
    monitor.feed_event("MOUSE1", False, 260 * MS)
    monitor.flush()
    assert monitor.store.total() == 0
