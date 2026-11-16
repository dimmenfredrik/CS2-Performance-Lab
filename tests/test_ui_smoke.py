"""Builds the real UI offscreen and drives the main flows."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    from interface.theme import STYLESHEET
    a.setStyleSheet(STYLESHEET)
    return a


@pytest.fixture
def window(app, ctx, monkeypatch):
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.Yes))
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: QMessageBox.Ok))
    monkeypatch.setattr(QMessageBox, "warning", staticmethod(lambda *a, **k: QMessageBox.Ok))
    from interface.main_window import MainWindow
    from monitoring.service import MonitorService
    from tests.test_monitor_service import FakeCapture
    w = MainWindow(ctx, MonitorService(ctx, capture_factory=FakeCapture))
    yield w
    w.monitor.stop()
    w.close()


def test_all_pages_render(window):
    for i in range(window.stack.count()):
        window._go(i)
    assert window.stack.count() == 6


def test_save_config_from_editor_then_session(window, ctx):
    hw = window.pages["hardware"]
    hw.sens.setValue(1.4)
    hw.dpi.setValue(800)
    hw.key_rows["W"].actuation.setValue(0.4)
    hw.key_rows["W"].rt.setChecked(True)
    hw.cfg_name.setText("Baseline")
    hw.save_current()
    cur = ctx.configs.current()
    assert cur is not None and cur.name == "Baseline"
    assert cur.config.keyboard.is_uniform() and cur.config.keyboard.keys["D"].actuation_mm == 0.4
    window._start_session()
    assert ctx.sessions.active_session() is not None
    assert not window.start_btn.isEnabled()
    window.refresh_all()
    dash = window.pages["dashboard"]
    assert dash.card_sens.value.text() == "1.4"


def test_restore_previous(window, ctx):
    hw = window.pages["hardware"]
    hw.sens.setValue(1.4)
    hw.save_current()
    first = ctx.configs.current_id()
    hw.sens.setValue(1.2)
    hw.save_current()
    hw._restore_previous()
    assert ctx.configs.current_id() == first
    assert hw.sens.value() == pytest.approx(1.4)


def test_live_monitoring_view_updates(window, ctx, monkeypatch):
    from monitoring.service import MonitorService
    from tests.test_monitor_service import strafe
    monkeypatch.setattr(MonitorService, "available", staticmethod(lambda: True))
    window.pages["hardware"].save_current()
    page = window.pages["movement"]
    page._toggle()
    assert window.monitor.monitoring and page.toggle_btn.text() == "Stop monitoring"
    strafe(window.monitor, 0, overlap_ms=6)
    assert page.latest.text() == "LATE RELEASE" and "6.0 ms overlap" in page.latest_detail.text()
    strafe(window.monitor, 1000, gap_ms=1, first="D")
    assert page.latest.text() == "PERFECT"
    window.monitor.flush()
    assert page.stats_table.item(0, 1).text() == "2"
    assert page.stats_table.item(0, 2).text() == "50.0 %"
    # widening the tolerance re-labels the stored measurement; nothing is re-recorded
    page.tol.setValue(10)
    page._apply_interpretation()
    assert page.stats_table.item(0, 2).text() == "100.0 %" and page.latest.text() == "PERFECT"
    assert window.monitor.store.total() == 2
    page._toggle()
    assert not window.monitor.monitoring and ctx.sessions.active_session() is None
