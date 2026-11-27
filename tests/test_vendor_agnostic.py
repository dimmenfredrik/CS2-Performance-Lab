"""Vendor-agnostic keyboard support: editable keyboard model + magnetic/mechanical switch type, neutral
Optimizer Section 1 copy, and the standard-mechanical fallback (Movement Lab drills instead of a hardware
tweak). Does not touch layout/colour/spacing anywhere — only data, gating logic, and copy."""
import os

import pytest

from domain.models import (CS2Config, HardwareConfig, KeyConfig, MouseConfig, ValidationError, WootingConfig)


@pytest.fixture
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def hw_with(switch_type="magnetic", model="Wooting 60HE+", actuation=0.35, release=0.40, rt=True):
    key = KeyConfig(actuation_mm=actuation, rapid_trigger=rt, rt_press_mm=0.70 if rt else None,
                    rt_release_mm=release if rt else None)
    return HardwareConfig(
        keyboard=WootingConfig(keys={k: key for k in "WASD"}, model=model, switch_type=switch_type),
        mouse=MouseConfig(dpi=400, polling_hz=2000), cs2=CS2Config(sensitivity=1.5))


# ── domain model: defaults, validation, summary, serialization round-trip ──

def test_wooting_config_defaults_to_wooting_magnetic():
    kb = WootingConfig()
    assert kb.model == "Wooting 60HE+"
    assert kb.switch_type == "magnetic"
    assert kb.is_magnetic()


def test_mechanical_switch_type_skips_travel_validation():
    # an actuation value far outside the hall-effect 0.1-4.0 mm range would normally raise...
    bad_key = KeyConfig(actuation_mm=99.0, rapid_trigger=False)
    magnetic = WootingConfig(keys={k: bad_key for k in "WASD"}, switch_type="magnetic")
    with pytest.raises(ValidationError):
        magnetic.validate()
    # ...but is never checked for a standard mechanical board, since the field is meaningless there.
    mechanical = WootingConfig(keys={k: bad_key for k in "WASD"}, switch_type="mechanical")
    mechanical.validate()   # does not raise


def test_summary_is_vendor_neutral_for_mechanical():
    kb = WootingConfig(switch_type="mechanical", model="Razer Huntsman V3 Pro")
    assert kb.summary() == "Razer Huntsman V3 Pro · fixed actuation"
    assert "mm" not in kb.summary()


def test_hardware_config_round_trips_model_and_switch_type():
    cfg = hw_with(switch_type="mechanical", model="DrunkDeer")
    restored = HardwareConfig.from_dict(cfg.to_dict())
    assert restored.keyboard.model == "DrunkDeer"
    assert restored.keyboard.switch_type == "mechanical"
    assert not restored.keyboard.is_magnetic()


def test_hardware_config_from_dict_defaults_for_old_saved_configs():
    # an old v1.08-and-earlier saved config has no "model"/"switch_type" keys at all
    cfg = hw_with()
    d = cfg.to_dict()
    del d["keyboard"]["model"]
    del d["keyboard"]["switch_type"]
    restored = HardwareConfig.from_dict(d)
    assert restored.keyboard.model == "Wooting 60HE+"
    assert restored.keyboard.switch_type == "magnetic"


# ── services.wooting_suggest: no hardware-tweak experiments for mechanical boards ──

def test_experiments_empty_for_mechanical_keyboard():
    from services import wooting_suggest as W
    mechanical = hw_with(switch_type="mechanical")
    assert W.experiments("AD", "DA", -9.0, 8.0, mechanical) == []


def test_preview_experiments_empty_for_mechanical_keyboard():
    from services import wooting_suggest as W
    mechanical = hw_with(switch_type="mechanical")
    assert W.preview_experiments(8.0, -9.0, mechanical) == []


def test_experiments_unaffected_for_magnetic_keyboard():
    from services import wooting_suggest as W
    magnetic = hw_with(switch_type="magnetic")
    assert W.experiments("AD", "DA", -9.0, 8.0, magnetic) != []


# ── Optimizer Section 1: neutral copy + mechanical fallback ─────────────────

def test_optimizer_section_one_copy_is_vendor_neutral(ctx, qapp):
    from interface.optimizer import OptimizerPage
    opt = OptimizerPage(ctx)
    assert "wooti" not in opt.perkey_card.right.text().lower()
    assert "apply manually in your keyboard software" in opt.perkey_card.right.text()


def test_optimizer_recommends_movement_lab_for_mechanical_once_gates_pass(ctx, qapp):
    from interface.optimizer import OptimizerPage
    from tests.test_wooting_suggest import add_play
    cid = ctx.configs.save_and_set_current(hw_with(switch_type="mechanical", actuation=0.40, release=0.40), "Mech")
    for day, m in ((10, "de_mirage"), (11, "de_inferno"), (12, "de_nuke")):
        add_play(ctx, cid, day, m, 15_000, -12_000, n=200)
    opt = OptimizerPage(ctx)
    assert "4 OF 4 GATES" in opt.perkey_card.title.text()
    assert not opt.tweaks_header.isVisibleTo(opt)
    assert not opt.tweak_rows[0].left.isVisibleTo(opt)
    assert "Movement Lab" in opt.where_next.text()
    assert "wooti" not in opt.where_next.text().lower()


def test_optimizer_recommends_movement_lab_for_mechanical_before_gates_pass(ctx, qapp):
    from interface.optimizer import OptimizerPage
    from tests.test_wooting_suggest import add_play
    cid = ctx.configs.save_and_set_current(hw_with(switch_type="mechanical", actuation=0.80, rt=False), "Mech")
    for day, m in ((10, "de_mirage"), (11, "de_inferno"), (12, "de_nuke")):
        add_play(ctx, cid, day, m, 8_000, -9_000, n=400)
    opt = OptimizerPage(ctx)
    assert not opt.tweaks_header.isVisibleTo(opt)
    assert "Movement Lab" in opt.where_next.text()


# ── Hardware & Settings: model combobox, switch-type toggle, dynamic labels ──

def test_hardware_settings_defaults_to_magnetic(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.set_editing(True)
    assert page.kb_switch.currentData() == "magnetic"
    assert page.kb_grid_host.isVisibleTo(page)
    assert not page.kb_mechanical_note.isVisibleTo(page)


def test_selecting_standard_mechanical_hides_travel_grid(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.set_editing(True)
    idx = page.kb_switch.findData("mechanical")
    page.kb_switch.setCurrentIndex(idx)
    assert not page.kb_grid_host.isVisibleTo(page)
    assert page.kb_mechanical_note.isVisibleTo(page)


def test_keyboard_header_tracks_the_model_field(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.kb_model.setCurrentText("SteelSeries Apex Pro")
    assert page.kb_header_label.text() == "STEELSERIES APEX PRO · MOVEMENT KEYS"


def test_keyboard_model_and_switch_type_round_trip(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    page = HardwareSettingsPage(ctx)
    page.set_editing(True)
    page.kb_model.setCurrentText("DrunkDeer")
    idx = page.kb_switch.findData("mechanical")
    page.kb_switch.setCurrentIndex(idx)
    cfg = page.editor_config()
    assert cfg.keyboard.model == "DrunkDeer"
    assert cfg.keyboard.switch_type == "mechanical"

    page.kb_model.setCurrentText("something else")
    page.kb_switch.setCurrentIndex(page.kb_switch.findData("magnetic"))
    page.load_into_editor(cfg)
    assert page.kb_model.currentText() == "DrunkDeer"
    assert page.kb_switch.currentData() == "mechanical"
    assert not page.kb_grid_host.isVisibleTo(page)


def test_locked_card_shows_neutral_text_for_mechanical_setup(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    ctx.configs.save_and_set_current(hw_with(switch_type="mechanical", model="Razer Huntsman V3 Pro"), "Mech")
    page = HardwareSettingsPage(ctx)
    assert page.kb_big.text() == "Razer Huntsman V3 Pro"
    assert "no per-key travel" in page.kb_line.text()
    assert page.caps["A"].sub == ""
    assert page.travel["A"].act is None
    assert "RAZER HUNTSMAN V3 PRO" in page.kb_spec_label.text()


def test_locked_card_still_shows_mm_values_for_magnetic_setup(ctx, qapp):
    from interface.hardware_settings import HardwareSettingsPage
    ctx.configs.save_and_set_current(hw_with(switch_type="magnetic", actuation=0.35), "Normal")
    page = HardwareSettingsPage(ctx)
    assert "mm" in page.kb_big.text()
    assert page.travel["A"].act == pytest.approx(0.35)
