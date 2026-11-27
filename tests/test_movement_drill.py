"""Recommended movement drill: the user's four rules, their order, and the 300-strafe gate."""
import os

import pytest

from services.movement_drill import TEXT, choose_drill


def pick(n=500, overlap=30.0, spread=30.0, median=0.0, ad=0.0, da=0.0):
    return choose_drill(n, overlap, spread, median, ad, da)


def test_needs_300_strafes():
    assert pick(n=299) is None
    assert pick(n=300).kind == "dialed"


@pytest.mark.parametrize("kwargs, why", [
    ({"overlap": 41.0}, "overlap rate 41 %"),
    ({"da": -8.5}, "D → A 8.5 ms late"),
    ({"ad": -12.0, "overlap": 20.0}, "A → D 12.0 ms late"),
])
def test_high_overlap(kwargs, why):
    d = pick(**kwargs)
    assert d.kind == "overlap" and d.text == TEXT["overlap"] and why in d.reason


def test_overlap_wins_over_gap():
    assert pick(overlap=45.0, ad=16.9, da=-7.0, median=6.0).kind == "overlap"   # 'Today' on 19 Nov


def test_large_early_gap_with_normal_overlap():
    d = pick(ad=12.5, overlap=40.0)
    assert d.kind == "gap" and d.text == TEXT["gap"] and d.reason == "A → D 12.5 ms early"


def test_exact_thresholds_do_not_trigger():
    assert pick(overlap=40.0, da=-8.0, ad=10.0, spread=40.0, median=10.0).kind == "dialed"


def test_wide_spread_with_centred_median():
    d = pick(spread=44.6, median=3.0, ad=9.0, da=-6.0)
    assert d.kind == "spread" and d.text == TEXT["spread"]


def test_wide_spread_but_off_centre_is_not_the_spread_rule():
    assert pick(spread=44.6, median=11.0, ad=11.0, da=5.0).kind == "mixed"


def test_dialed_in():
    d = pick(spread=25.0, overlap=20.0, median=1.0, ad=4.0, da=-3.0)
    assert d.kind == "dialed" and d.text == "Counter-strafing is dialed in—no extra movement drill needed."


def test_gaps_in_the_rules_are_said_plainly():
    # a direction 11 ms early: outside ±10 (not dialed in) but under the 12 ms gap rule
    d = pick(ad=11.0, median=5.0)
    assert d.kind == "mixed" and d.text.startswith("No single drill rule fits")


def test_missing_numbers_give_nothing():
    assert choose_drill(500, None, 30.0, 0.0, 0.0, 0.0) is None
    assert pick(ad=None, da=None).kind == "dialed"     # direction medians are optional


def test_line_sits_in_the_per_key_card(ctx, baseline_config):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from interface.movement_lab import MovementLabPage
    from monitoring.service import MonitorService
    from tests.test_monitor_service import FakeCapture
    from tests.test_wooting_suggest import add_play
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    page = MovementLabPage(ctx, MonitorService(ctx, capture_factory=FakeCapture))
    assert not page.drill.isVisibleTo(page)                         # nothing recorded yet
    add_play(ctx, cid, 10, "de_mirage", 15_000, -12_000, n=200)     # 400 strafes, D → A 12 ms late
    page.refresh()
    # v1.07: the drills sit in the timing verdict (approved layout), no longer in the per-key card
    assert page.drill.isVisibleTo(page) and page.drill.parent() is page.drills_box
    assert "FOR THE SELECTED SESSION" in page.drill.text() and "Refrag REPEEK" in page.drill.text()
    add_play(ctx, cid, 11, "de_nuke", 1_000, -1_000, n=100)         # newest block: 200 strafes
    page.refresh()                                                   # keeps the Mirage block selected
    i = next(i for i in range(page.session_pick.count()) if "de_nuke" in page.session_pick.itemText(i))
    page.session_pick.setCurrentIndex(i)
    assert not page.drill.isVisibleTo(page)                         # under 300: no line
