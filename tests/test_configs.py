import pytest

from domain.models import CS2Config, HardwareConfig, KeyConfig, MouseConfig, ValidationError, WootingConfig


def test_hash_is_stable_and_content_based(baseline_config):
    again = HardwareConfig.from_json(baseline_config.canonical_json())
    assert again == baseline_config
    assert again.content_hash == baseline_config.content_hash
    changed = baseline_config.with_changes(cs2=CS2Config(sensitivity=1.41))
    assert changed.content_hash != baseline_config.content_hash


def test_cm_per_360_matches_cs2_formula(baseline_config):
    # 360 / (1.4 * 0.022) counts = 11688.3 counts; / 800 CPI = 14.61 in = 37.11 cm
    assert baseline_config.cm_per_360 == pytest.approx(37.11, abs=0.01)
    assert baseline_config.edpi == pytest.approx(1120)


@pytest.mark.parametrize("bad", [
    lambda c: c.with_changes(cs2=CS2Config(sensitivity=0)),
    lambda c: c.with_changes(mouse=MouseConfig(polling_hz=3000)),
    lambda c: c.with_changes(keyboard=WootingConfig(keys={k: KeyConfig(actuation_mm=0.02) for k in "WASD"})),
    lambda c: c.with_changes(keyboard=WootingConfig(keys={k: KeyConfig(rapid_trigger=True) for k in "WASD"})),
    lambda c: c.with_changes(keyboard=WootingConfig(keys={"W": KeyConfig()})),
])
def test_validation_rejects_bad_values(baseline_config, bad):
    with pytest.raises(ValidationError):
        bad(baseline_config).validate()


def test_per_key_summary():
    kb = WootingConfig(keys={"W": KeyConfig(1.0), "A": KeyConfig(0.4), "S": KeyConfig(1.0), "D": KeyConfig(0.4)})
    assert not kb.is_uniform()
    assert "A 0.40 mm" in kb.summary()


def test_diff_lists_changes(baseline_config):
    other = baseline_config.with_changes(cs2=CS2Config(sensitivity=1.3))
    assert other.diff(baseline_config) == ["cs2.sensitivity: 1.4 → 1.3"]


def test_save_dedupes_identical_settings(ctx, baseline_config):
    a, created_a = ctx.configs.save(baseline_config, "A")
    b, created_b = ctx.configs.save(baseline_config, "B")
    assert a == b and created_a and not created_b


def test_current_history_and_restore(ctx, baseline_config):
    first = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    second = ctx.configs.save_and_set_current(baseline_config.with_changes(cs2=CS2Config(sensitivity=1.2)), "Test")
    assert ctx.configs.current_id() == second
    assert ctx.configs.previous_id() == first
    ctx.configs.restore(first)
    assert ctx.configs.current_id() == first
    assert ctx.configs.previous_id() == second
    events = ctx.configs.history()
    assert [e["event_type"] for e in events] == ["restored", "set_current", "set_current"]


def test_set_current_same_config_is_noop(ctx, baseline_config):
    cid = ctx.configs.save_and_set_current(baseline_config, "Baseline")
    ctx.configs.set_current(cid)
    assert len(ctx.configs.history()) == 1


def test_rename_keeps_content(ctx, baseline_config):
    cid, _ = ctx.configs.save(baseline_config, "Old")
    ctx.configs.rename(cid, "New name", "note")
    s = ctx.configs.get(cid)
    assert s.name == "New name" and s.config == baseline_config
