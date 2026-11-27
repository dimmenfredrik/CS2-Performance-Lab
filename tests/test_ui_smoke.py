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
    assert window.stack.count() == 6   # v1.07: the Optimizer page is built (per-key gates, evidence, tests run)
    assert "optimizer" in window.pages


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


def test_movement_lab_shows_live_and_session_telemetry(window, ctx, monkeypatch, app):
    from monitoring.classify import ClassifierConfig
    from monitoring.service import MonitorService
    from tests.test_monitor_service import strafe
    monkeypatch.setattr(MonitorService, "available", staticmethod(lambda: True))
    window.pages["hardware"].save_current()
    page = window.pages["movement"]
    window.monitor.start()
    app.processEvents()
    strafe(window.monitor, 0, overlap_ms=6)
    assert page.latest.text() == "LATE RELEASE" and "6.0 ms overlap" in page.latest_detail.text()
    strafe(window.monitor, 1000, gap_ms=1, first="D")
    assert page.latest.text() == "PERFECT"
    window.monitor.flush()
    # 3 pinned rollups + separator + 1 block; the live block is selected
    assert page.session_pick.count() == 5 and "live" in page.session_pick.currentText()
    assert page.card_n.value.text() == "2" and page.card_perfect.value.text() == "50 %"
    assert page.card_overlap.value.text() == "50 %"
    assert page.dir_table.item(0, 0).text() == "A → D" and page.dir_table.item(0, 1).text() == "1"
    # medians in words: -6 ms overlap = late, +1 ms gap inside the 2 ms tolerance = on target
    assert page.dir_table.item(0, 5).text() == "6.0 ms late" and page.dir_table.item(1, 5).text() == "on target"
    assert page.card_median.value.text() == "2.5 ms late"
    assert page.summary.text() == ("Overall you are <b>2.5 ms late</b> (slight overlap): <b>A → D</b> is typically "
                                   "<b>6.0 ms late</b>, while <b>D → A</b> is typically <b>on target</b>.")
    # widening the tolerance re-labels the stored measurements; nothing is re-recorded
    window.monitor.set_classifier(ClassifierConfig(tolerance_us=10_000))
    assert page.card_perfect.value.text() == "100 %"
    assert window.monitor.store.total() == 2
    window.monitor.stop()
    assert not window.monitor.monitoring and ctx.sessions.active_session() is None


def test_config_labels_replace_hex_names(window, ctx):
    hw = window.pages["hardware"]
    hw.sens.setValue(1.5)
    hw.dpi.setValue(400)
    for r in hw.key_rows.values():
        r.actuation.setValue(0.35)
    hw.save_current()
    label = ctx.configs.current().config.label
    assert label.startswith("0.35mm") and label.endswith("600 eDPI")
    assert hw.lib_table.item(0, 0).text() == label
    assert hw.lib_table.item(0, 2).text() == ""          # auto-generated 'Config xxxxxx' name is hidden
    window._start_session()
    window.refresh_all()
    # v1.07.1: the Dashboard's session table was removed (approved); the session log in Analytics lists it
    assert window.pages["analytics"].table.item(0, 4).text() == label
    assert label in window.session_label.text()


def test_warmup_rule_collapses_after_saving(window, ctx):
    card = window.pages["dashboard"].warmup_card
    assert card.rule_edit.isVisibleTo(card) and not card.rule_view.isVisibleTo(card)
    card.rule.setText("5 more minutes of DM")
    card._save_rule()
    assert not card.rule_edit.isVisibleTo(card) and card.rule_view.isVisibleTo(card)
    assert card.rule_text.text() == "Your rule: 5 more minutes of DM"
    card.edit_btn.click()
    assert card.rule_edit.isVisibleTo(card) and card.rule.text() == "5 more minutes of DM"


def test_leetify_connection_lives_in_hardware_settings(window, ctx):
    from services import leetify_service
    aim = window.pages["aim"]
    assert aim._connect_card.isVisibleTo(aim) and not aim._sync_btn.isVisibleTo(aim)
    card = window.pages["hardware"].leetify_card
    card.steam_id.setText("76561190000000000")
    card.api_key.setText("key")
    card.save()
    assert leetify_service.load_config(ctx.db).steam_id == "76561190000000000"
    aim.refresh()
    assert not aim._connect_card.isVisibleTo(aim) and aim._sync_btn.isVisibleTo(aim)


def test_advanced_mouse_details_are_collapsed(window):
    hw = window.pages["hardware"]
    assert not hw.mouse_advanced.content.isVisibleTo(hw.mouse_advanced)
    hw.mouse_advanced.toggle.click()
    assert hw.mouse_advanced.content.isVisibleTo(hw.mouse_advanced)


def test_timing_words_and_summary():
    from monitoring.classify import ClassifierConfig
    from interface.movement_lab import _summary_html, _timing
    cfg = ClassifierConfig(tolerance_us=2000)
    assert _timing(15.0, cfg) == "15.0 ms early" and _timing(-12.5, cfg) == "12.5 ms late"
    assert _timing(1.9, cfg) == "on target" and _timing(None, cfg) == "—"
    assert _summary_html(3.0, 15.0, -12.5, cfg) == (
        "Overall you are <b>3.0 ms early</b> (slight gap): <b>A → D</b> is typically <b>15.0 ms early</b>, "
        "while <b>D → A</b> is typically <b>12.5 ms late</b>.")
    assert _summary_html(8.0, None, None, cfg) == "Overall you are <b>8.0 ms early</b> (gap)."


def test_movement_lab_per_key_card_and_picker_filter(window, ctx):
    from tests.test_wooting_suggest import add_play
    window.pages["hardware"].save_current()
    cid = ctx.configs.current_id()
    add_play(ctx, cid, 10, "5e_aimhub", 15_000, -12_000, n=5)           # a short 10-strafe sitting
    for day, m in ((11, "de_mirage"), (12, "de_inferno"), (13, "de_nuke")):
        add_play(ctx, cid, day, m, 15_000, -12_000)
    page = window.pages["movement"]
    page.refresh()
    # nothing is hidden: 3 rollups + separator + 4 blocks (the 10-strafe sitting included)
    assert page.session_pick.count() == 8
    assert any("5e_aimhub · 10 strafes" in page.session_pick.itemText(i) for i in range(8))
    # the 10-strafe sitting counts as a play session but is too small to vote
    assert page.perkey_head.text() == ("Persistent asymmetry in 3 of 3 play sessions: "
                                       "A → D 15.0 ms early, D → A 12.0 ms late.")
    assert "Rapid Trigger is off on D" in page.perkey_body.text()   # the editor default has RT off


def test_picker_and_dashboard_count_strafes_the_same_way(window, ctx, baseline_config):
    """v1.07.1: the session picker, the verdict and the Dashboard's last session all leave out switches slower
    than the cut-off, so one session never shows two different strafe counts."""
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    sid = ctx.sessions.start(cid, context="match", auto_created=True, map_name="de_anubis")
    for i in range(120):   # 100 counted + 20 slower than 200 ms
        off = 250_000 if i < 20 else (i % 7 - 3) * 1000
        ctx.db.execute("INSERT INTO strafe_events(session_id, occurred_ms, direction, offset_us) VALUES (?,?,?,?)",
                       (sid, 1_790_000_000_000 + i * 100, "AD" if i % 2 else "DA", off))
    ctx.sessions.end(sid)
    window.refresh_all()
    ml = window.pages["movement"]
    ml.select_session(sid)
    assert ml.session_pick.currentText().endswith("de_anubis · 100 strafes")
    assert ml.card_n.value.text() == "100"
    assert window.pages["dashboard"].last_n.text() == "100"


def test_dashboard_is_one_screen_without_footer(window):
    dash = window.pages["dashboard"]
    assert not hasattr(dash, "hist_table")
    assert window.findChild(type(window.centralWidget()), "Footer") is None
    assert window.session_label.text()            # the open-session line now sits in the session menu


def test_movement_lab_folds_secondary_parts(window):
    ml = window.pages["movement"]
    assert not ml.dist_disc.is_open() and not ml.gates_disc.is_open()
    assert ml.dist_disc.body_host.isAncestorOf(ml.plot) and ml.dist_disc.body_host.isAncestorOf(ml.all_tile)
    assert ml.gates_disc.body_host.isAncestorOf(ml.perkey) and ml.gates_disc.body_host.isAncestorOf(ml.tool_check)
    assert ml.session_card.isAncestorOf(ml.ruler) and ml.session_card.isAncestorOf(ml.drill)   # always in front
    ml.gates_disc.set_open(True, animate=False)
    assert ml.gates_disc.body_host.isVisibleTo(ml) and ml.tool_check.isVisibleTo(ml)
