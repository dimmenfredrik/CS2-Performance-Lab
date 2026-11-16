"""Physical input check, overlay geometry and rendering, hotkey parsing, sound files, controller wiring."""
import os
import wave

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from feedback import settings as fs  # noqa: E402
from feedback.hotkeys import MOD_ALT, MOD_CONTROL, HotkeyError, parse  # noqa: E402
from feedback.overlay import BASE_H_EXP, BASE_H_MIN, BASE_W, overlay_geometry  # noqa: E402
from feedback.settings import FeedbackSettings  # noqa: E402
from feedback.sound import SoundFeedback, write_tone  # noqa: E402
from monitoring import validation  # noqa: E402
from monitoring.classify import ClassifierConfig  # noqa: E402
from tests.test_monitor_service import FakeCapture, strafe  # noqa: E402


# ---- physical input check: the analysis maths (synthetic data tests the SOFTWARE only) ----
def synthetic_events(interval_us, jitter_sd_us, n=800, seed=1):
    rng = np.random.default_rng(seed)
    t, out = 0, []
    for _ in range(n):
        t += int(rng.integers(20_000 // interval_us, 120_000 // interval_us)) * interval_us  # every 20–120 ms
        out.append(t + rng.normal(0, jitter_sd_us))
    return out


@pytest.mark.parametrize("interval,jitter", [(1000, 60), (1000, 150), (125, 12), (8000, 300), (2000, 250)])
def test_validation_recovers_interval_and_jitter(interval, jitter):
    r = validation.analyse(synthetic_events(interval, jitter))
    assert r["interval_us"] == interval
    assert r["jitter_sd_us"] == pytest.approx(jitter, rel=0.2)
    assert "Hz" in validation.describe(r)


def test_validation_reports_when_there_is_no_grid_or_too_little_data():
    rng = np.random.default_rng(2)
    r = validation.analyse(np.cumsum(rng.uniform(20_000, 120_000, 800)))
    assert r["interval_us"] is None and "No regular reporting interval" in r["note"]
    r = validation.analyse(synthetic_events(1000, 50, n=40))
    assert r["interval_us"] is None and "Only" in r["note"]


# ---- overlay placement ------------------------------------------------------------------
@pytest.mark.parametrize("screen", [(0, 0, 1280, 960), (0, 0, 1024, 768), (0, 0, 1920, 1080)])
def test_overlay_stays_proportional_and_on_screen(screen):
    s = FeedbackSettings(x=0.5, y=0.14, scale=1.0)
    x, y, w, h, unit = overlay_geometry(screen, s)
    sw, sh = screen[2], screen[3]
    assert unit == pytest.approx(sh / 1080)
    assert (x + w / 2) / sw == pytest.approx(0.5, abs=0.002)   # same relative position at every resolution
    assert (y + h / 2) / sh == pytest.approx(0.14, abs=0.002)
    assert h / sh == pytest.approx(BASE_H_MIN / 1080, abs=0.002)  # same relative size
    for corner in (FeedbackSettings(x=0, y=0, scale=3), FeedbackSettings(x=1, y=1, scale=3, mode="expanded")):
        x, y, w, h, _ = overlay_geometry(screen, corner)
        assert x >= 0 and y >= 0 and x + w <= sw and y + h <= sh  # never off-screen


def test_stretch_compensation_and_expanded_mode():
    normal = overlay_geometry((0, 0, 1280, 960), FeedbackSettings())
    narrow = overlay_geometry((0, 0, 1280, 960), FeedbackSettings(compensate_stretch=True))
    tall = overlay_geometry((0, 0, 1280, 960), FeedbackSettings(mode="expanded"))
    assert narrow[2] == pytest.approx(normal[2] * 0.75, abs=1) and narrow[3] == normal[3]
    assert tall[3] == pytest.approx(BASE_H_EXP * 960 / 1080, abs=1) and normal[2] == pytest.approx(BASE_W * 960 / 1080, abs=1)


# ---- hotkeys ----------------------------------------------------------------------------
def test_hotkey_parsing():
    assert parse("Ctrl+Alt+F9") == (MOD_CONTROL | MOD_ALT, 0x78)
    assert parse("Ctrl+Alt+O") == (MOD_CONTROL | MOD_ALT, ord("O"))
    assert parse("F13") == (0, 0x7C)
    for bad in ("", "O", "Shift+O", "Ctrl+Space", "Hyper+F1"):
        with pytest.raises(HotkeyError):
            parse(bad)


# ---- sound ------------------------------------------------------------------------------
def test_tone_files_are_small_valid_wavs(tmp_path):
    path = tmp_path / "t.wav"
    write_tone(path, 880, 0.075, 35)
    with wave.open(str(path)) as w:
        assert (w.getnchannels(), w.getframerate()) == (1, 44100)
        samples = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    assert path.stat().st_size < 10_000
    assert samples[0] == 0 and abs(int(samples[-1])) < 200          # fades in and out: no clicks
    assert 0 < np.abs(samples).max() < 0.1 * 32767                   # subtle at 35 %
    quiet = tmp_path / "q.wav"
    write_tone(quiet, 880, 0.075, 0)
    with wave.open(str(quiet)) as w:
        assert not np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").any()


def test_sound_is_off_by_default_and_optional(isolated_data_dir):
    snd = SoundFeedback()
    snd.play("late")  # disabled: must do nothing and not fail
    assert snd.enabled is False and not (isolated_data_dir / "sounds").exists()
    snd.configure(True, 40, False)
    assert {p.name for p in (isolated_data_dir / "sounds").iterdir()} == {"late.wav", "early.wav", "perfect.wav"}


# ---- settings + controller --------------------------------------------------------------
@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def rig(app, ctx, baseline_config):
    from feedback.controller import FeedbackController
    from monitoring.service import MonitorService
    ctx.configs.save_and_set_current(baseline_config, "Baseline")
    monitor = MonitorService(ctx, capture_factory=FakeCapture)
    fb = FeedbackController(ctx, monitor)
    yield monitor, fb
    monitor.stop()
    fb.shutdown()


def test_settings_defaults_persist_and_clamp(ctx):
    assert fs.load(ctx.db) == FeedbackSettings()
    assert FeedbackSettings().overlay_enabled is False and FeedbackSettings().sound_enabled is False
    fs.save(ctx.db, FeedbackSettings(x=5, scale=99, opacity=0, sound_volume=400, mode="weird"))
    s = fs.load(ctx.db)
    assert (s.x, s.scale, s.opacity, s.sound_volume, s.mode) == (1.0, 3.0, 0.15, 100, "minimal")


def test_overlay_follows_the_engine(rig, ctx):
    monitor, fb = rig
    fb.update(overlay_enabled=True, mode="expanded")
    assert fb.overlay.isVisible() and fs.load(ctx.db).overlay_enabled
    monitor.start()
    assert fb.overlay.monitoring
    monitor.feed_event("A", True, 0)
    assert fb.overlay.keys["A"] is True
    monitor.feed_event("A", False, 1000)
    strafe(monitor, 1000, overlap_ms=6)
    assert fb.overlay.latest == ("late", "AD", -6000)
    monitor.flush()
    assert fb.overlay.stats["all"].n == 1 and fb.overlay.stats["AD"].pct_late == 100
    monitor.set_classifier(ClassifierConfig(tolerance_us=10_000))   # re-labelled, not re-measured
    assert fb.overlay.latest == ("perfect", "AD", -6000) and fb.overlay.stats["all"].pct_perfect == 100
    fb.overlay.grab()  # paints every element without error
    fb.toggle_overlay()
    assert not fb.overlay.isVisible()
    monitor.stop()
    assert fb.overlay.monitoring is False


def test_physical_check_ignores_auto_repeat_and_saves_result(rig):
    monitor, _fb = rig
    results = []
    monitor.validation_finished.connect(results.append)
    monitor.start_validation(seconds=3600)
    for i, t in enumerate(synthetic_events(1000, 50, n=400)):
        key = "WASD"[i % 4]
        monitor.feed_event(key, True, int(t))
        monitor.feed_event(key, True, int(t) + 137)      # auto-repeat: must be ignored
        monitor.feed_event(key, False, int(t) + 9000)
    monitor.finish_validation()
    assert results[0]["n_events"] == 800 and results[0]["interval_us"] == 1000
    assert monitor.store.last_validation()["interval_us"] == 1000
    assert monitor.store.total() == 0  # the check records no strafes
    import json
    from pathlib import Path
    saved = json.loads(Path(results[0]["raw_path"]).read_text())
    assert saved["kind"] == "physical_input_check" and len(saved["raw"]["key_event_times_us"]) == 800
    assert saved["result"]["interval_us"] == 1000
