"""Per-key Wooting test suggestion, play-session grouping, and the game-state debounce."""
import datetime as dt
import os

import pytest

from domain.models import HardwareConfig, KeyConfig, MouseConfig, WootingConfig, CS2Config
from monitoring.classify import ClassifierConfig
from services import wooting_suggest as W

CFG = ClassifierConfig()


def hw(actuation=0.35, release=0.40, rt=True):
    key = KeyConfig(actuation_mm=actuation, rapid_trigger=rt, rt_press_mm=0.70 if rt else None,
                    rt_release_mm=release if rt else None)
    return HardwareConfig(keyboard=WootingConfig(keys={k: key for k in "WASD"}),
                          mouse=MouseConfig(dpi=400, polling_hz=2000), cs2=CS2Config(sensitivity=1.5))


def _ms(day, hour=18):
    return int(dt.datetime(2026, 11, day, hour, tzinfo=dt.timezone.utc).timestamp() * 1000)


def add_play(ctx, cid, day, map_name, ad_us, da_us, n=200, rows=1):
    """n strafes per direction on one day+map, spread over `rows` session rows (as fragmentation would)."""
    per = n // rows
    for r in range(rows):
        sid = ctx.sessions.start(cid, context="deathmatch", auto_created=True, map_name=map_name)
        for i in range(per):
            t = _ms(day) + r * 60_000 + i * 100
            spread = (i % 5 - 2) * 500
            ctx.db.execute("INSERT INTO strafe_events(session_id, occurred_ms, direction, offset_us) VALUES (?,?,?,?)",
                           (sid, t, "AD", ad_us + spread))
            ctx.db.execute("INSERT INTO strafe_events(session_id, occurred_ms, direction, offset_us) VALUES (?,?,?,?)",
                           (sid, t + 50, "DA", da_us + spread))
        ctx.sessions.end(sid)


@pytest.fixture
def cid(ctx):
    return ctx.configs.save_and_set_current(hw(), "Test")


def test_needs_three_play_sessions_and_1000_strafes(ctx, cid):
    add_play(ctx, cid, 10, "de_mirage", 15_000, -12_000, n=300)
    add_play(ctx, cid, 11, "de_mirage", 15_000, -12_000, n=300)
    a = W.analyse(ctx.db, cid, CFG, hw())
    assert a.status == "not_enough" and a.n_sessions == 2 and a.n_strafes == 1200
    assert "now 2, 1,200 strafes" in a.headline()


def test_fragmented_rows_on_one_day_and_map_count_once(ctx, cid):
    add_play(ctx, cid, 10, "5e_aimhub", 15_000, -12_000, n=600, rows=30)
    assert W.analyse(ctx.db, cid, CFG, hw()).n_sessions == 1


def test_persistent_asymmetry_gives_two_per_key_tests(ctx, cid):
    for day, m in ((10, "de_mirage"), (11, "de_inferno"), (12, "de_nuke")):
        add_play(ctx, cid, day, m, 15_000, -12_000)
    a = W.analyse(ctx.db, cid, CFG, hw())
    assert a.status == "asymmetry" and a.agreeing_sessions == a.voting_sessions == 3
    late, gap = a.experiments
    assert late.title == "D → A is 12.0 ms late (overlap)"
    assert late.test == "Try D with RT release 0.20 mm (now 0.40 mm), A unchanged, for 3 sessions."
    assert gap.title == "A → D is 15.0 ms early (gap)"
    assert gap.test == "Try D with actuation 0.25 mm (now 0.35 mm), A unchanged, for 3 sessions."
    assert gap.alternative.startswith("Alternative: A with RT release 0.50 mm (now 0.40 mm)")


def test_mirror_case_targets_the_other_keys(ctx, cid):
    for day in (10, 11, 12):
        add_play(ctx, cid, day, "de_mirage", -12_000, 15_000)
    late, gap = W.analyse(ctx.db, cid, CFG, hw()).experiments
    assert late.title.startswith("A → D") and late.test.startswith("Try A with RT release")
    assert gap.title.startswith("D → A") and gap.test.startswith("Try A with actuation")


def test_one_sided_or_small_differences_are_not_flagged(ctx, cid):
    for day in (10, 11, 12):
        add_play(ctx, cid, day, "de_mirage", 16_000, -1_000)   # your real current pattern
    a = W.analyse(ctx.db, cid, CFG, hw())
    assert a.status == "no_asymmetry" and a.experiments == []


def test_one_odd_map_is_not_enough(ctx, cid):
    add_play(ctx, cid, 10, "de_inferno", 15_000, -12_000, n=900)   # big one-map effect
    add_play(ctx, cid, 11, "de_mirage", -12_000, 15_000)
    add_play(ctx, cid, 12, "de_nuke", -12_000, 15_000)
    add_play(ctx, cid, 13, "de_ancient", 2_000, 1_000)
    a = W.analyse(ctx.db, cid, CFG, hw())
    assert a.status in ("inconsistent", "no_asymmetry")


def test_suggestions_respect_the_wooting_minimum():
    late, gap = W.experiments("DA", "AD", -12.0, 15.0, hw(actuation=0.10, release=0.10))
    assert "already at the minimum" in late.test and "already at the minimum" in gap.test


def test_rapid_trigger_off_is_explained():
    late, _gap = W.experiments("DA", "AD", -12.0, 15.0, hw(rt=False))
    assert late.test.startswith("Rapid Trigger is off on D")


# ── preview: candidate values from the medians alone, before the agreement gate ────

def test_preview_uses_the_same_split_as_the_gate_cells():
    # A → D +8.0 ms (gap, borderline), D → A −9.0 ms (overlap, passed) — the Optimizer screenshot case
    late, gap = W.preview_experiments(8.0, -9.0, hw())
    assert late.title == "D → A is 9.0 ms late (overlap)"
    assert gap.title == "A → D is 8.0 ms early (gap)"


def test_preview_needs_both_medians_and_hardware():
    assert W.preview_experiments(None, -9.0, hw()) == []
    assert W.preview_experiments(8.0, None, hw()) == []
    assert W.preview_experiments(8.0, -9.0, None) == []


def test_preview_available_before_three_sessions_agree(ctx, cid):
    add_play(ctx, cid, 10, "de_mirage", 15_000, -12_000, n=50)   # one session only: 'inconsistent', not 'asymmetry'
    a = W.analyse(ctx.db, cid, CFG, hw())
    assert a.status != "asymmetry" and a.experiments == []
    p = W.pooled_medians(ctx.db, cid, CFG)
    preview = W.preview_experiments(p["median_ad_ms"], p["median_da_ms"], hw())
    assert len(preview) == 2


def test_pooled_medians_include_spread_and_within_tolerance(ctx, cid):
    add_play(ctx, cid, 10, "de_mirage", 15_000, -12_000, n=50)
    p = W.pooled_medians(ctx.db, cid, CFG)
    assert p["spread_ms"] is not None and p["spread_ms"] >= 0
    assert p["pct_within_tol"] is not None and 0.0 <= p["pct_within_tol"] <= 100.0
    assert W.pooled_medians(ctx.db, cid + 999, CFG)["spread_ms"] is None   # no strafes: no spread


# ── game-state debounce ───────────────────────────────────────────────────────

class _Mon:
    def __init__(self):
        self.calls = []

    def set_game_context(self, *ctx):
        self.calls.append(ctx)


def test_flickering_game_mode_does_not_split_sessions(ctx):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from services.automation import CONTEXT_STABLE_S, Automation
    mon = _Mon()
    auto = Automation(ctx, mon, watcher=object.__new__(type("W", (), {})), gsi=object.__new__(type("G", (), {})))
    clock = {"t": 0.0}
    auto._clock = lambda: clock["t"]
    custom, dm = ("free_play", "custom", "5e_aimhub"), ("deathmatch", "deathmatch", "5e_aimhub")
    auto._consider_context(custom)                       # first state applies at once
    for i in range(50):                                  # flips 4x a second for 12.5 s
        clock["t"] += 0.25
        auto._consider_context(dm if i % 2 == 0 else custom)
    assert mon.calls == [custom]
    for _ in range(int(CONTEXT_STABLE_S / 0.25) + 1):     # a real change holds
        clock["t"] += 0.25
        auto._consider_context(("match", "competitive", "de_nuke"))
    assert mon.calls[-1] == ("match", "competitive", "de_nuke") and len(mon.calls) == 2
    auto._consider_context((None, None, None))           # main menu changes nothing
    assert len(mon.calls) == 2
