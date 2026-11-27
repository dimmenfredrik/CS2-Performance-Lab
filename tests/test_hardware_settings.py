"""Hardware & Settings usability upgrades: the wheel-scroll guard, the paired sliders, DPI presets, and
the editable mouse model. Does not touch layout/colour/spacing — only behavior of the new widgets."""
import os
from types import SimpleNamespace

import pytest


@pytest.fixture
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _wheel_event():
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    return QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, 120),
                       Qt.NoButton, Qt.NoModifier, Qt.ScrollUpdate, False)


# ── the wheel guard itself, in isolation ────────────────────────────────────

def test_wheel_guard_lets_focused_widgets_handle_their_own_wheel_event(qapp):
    from interface.hardware_settings import _WheelGuard
    guard = _WheelGuard()
    focused = SimpleNamespace(hasFocus=lambda: True)
    assert guard.eventFilter(focused, _wheel_event()) is False


def test_wheel_guard_blocks_and_forwards_when_unfocused(qapp, monkeypatch):
    from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QScrollArea, QWidget
    from interface.hardware_settings import _WheelGuard
    guard = _WheelGuard()
    area = QScrollArea()
    inner = QWidget()
    area.setWidget(inner)
    spin = QDoubleSpinBox(inner)

    sent_to = []
    original = QApplication.sendEvent

    def spy(obj, ev):
        sent_to.append(obj)
        return original(obj, ev)

    monkeypatch.setattr(QApplication, "sendEvent", staticmethod(spy))
    consumed = guard.eventFilter(spin, _wheel_event())
    assert consumed is True              # the spinbox itself never sees/handles this event
    assert area in sent_to               # ...because it was handed straight to the enclosing scroll area


# ── the guard wired into the real page ──────────────────────────────────────

def test_unfocused_wheel_never_mutates_editor_values(ctx, qapp):
    from PySide6.QtWidgets import QApplication
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    key_row = page.key_rows["A"]
    targets = [page.sens, page.zoom, page.dpi, page.polling, page.mouse_model,
              key_row.actuation, key_row.press, key_row.release]
    for w in targets:
        w.clearFocus()
        assert not w.hasFocus()
        before = w.value() if hasattr(w, "value") else w.currentIndex()
        QApplication.sendEvent(w, _wheel_event())
        after = w.value() if hasattr(w, "value") else w.currentIndex()
        assert after == before, f"{w!r} changed value from an unfocused wheel scroll"


def test_new_sliders_are_also_guarded(ctx, qapp):
    from PySide6.QtWidgets import QApplication
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    key_row = page.key_rows["A"]
    for host in (key_row.actuation_row, key_row.press_row, key_row.release_row):
        slider = host.slider
        slider.clearFocus()
        before = slider.value()
        QApplication.sendEvent(slider, _wheel_event())
        assert slider.value() == before


# ── paired slider <-> spinbox two-way sync ──────────────────────────────────

def test_paired_slider_syncs_both_ways(qapp):
    from PySide6.QtWidgets import QDoubleSpinBox
    from interface.hardware_settings import paired_slider
    spin = QDoubleSpinBox()
    spin.setRange(0.20, 3.00)
    spin.setDecimals(2)
    spin.setValue(0.75)
    host = paired_slider(spin, 0.20, 3.00, 0.01)
    assert host.slider.value() == 75          # starts in step with the spinbox

    spin.setValue(1.50)
    assert host.slider.value() == 150         # typing a number moves the slider

    host.slider.setValue(220)
    assert spin.value() == pytest.approx(2.20)  # dragging the slider moves the spinbox


def test_sensitivity_slider_live_updates_derived_readout(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.dpi.setValue(800)
    before = page.derived.text()
    page.sens_slider.setValue(250)   # 2.50 sensitivity -> different eDPI / cm-per-360 than the default
    assert page.sens.value() == pytest.approx(2.50)
    assert page.derived.text() != before


# ── DPI quick-preset pills ──────────────────────────────────────────────────

def test_dpi_preset_pills_set_the_dpi_field(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.dpi.setValue(123)
    assert page.dpi_presets[1600].text() == "1600"
    page.dpi_presets[1600].click()
    assert page.dpi.value() == 1600


# ── editable mouse model ────────────────────────────────────────────────────

def test_mouse_model_round_trips_through_save_and_load(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.mouse_model.setCurrentText("Logitech G Pro X Superlight 2")
    cfg = page.editor_config()
    assert cfg.mouse.model == "Logitech G Pro X Superlight 2"

    page.mouse_model.setCurrentText("something else entirely")
    page.load_into_editor(cfg)
    assert page.mouse_model.currentText() == "Logitech G Pro X Superlight 2"


def test_mouse_model_defaults_when_left_blank(ctx, qapp):
    from domain.models import MouseConfig
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.mouse_model.setCurrentText("   ")
    cfg = page.editor_config()
    assert cfg.mouse.model == MouseConfig().model
