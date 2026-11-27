"""Habit & rhythm diagnosis + recommended movement drill: the user's rules, their order, the 300-strafe
gate, and the plain-English diagnosis line (27 Nov 2026 rewrite)."""
import os

import pytest

from services.movement_drill import TEXT, choose_drill, diagnosis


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
def test_high_overlap_is_a_bias_drill(kwargs, why):
    d = pick(**kwargs)
    assert d.kind == "bias" and why in d.reason
    assert "Overlap" in d.title


def test_overlap_and_gap_combine_into_one_bias_drill():
    # 'Today' on 19 Nov: both sides of the asymmetry land in a single drill, not two
    d = pick(overlap=45.0, ad=16.9, da=-7.0, median=6.0)
    assert d.kind == "bias"
    assert "D → A Overlap" in d.title and "A → D Gap" in d.title
    assert "lifting D cleanly before tapping A" in d.text
    assert "snapping D with zero pause" in d.text


def test_large_early_gap_with_normal_overlap():
    d = pick(ad=12.5, overlap=40.0)
    assert d.kind == "bias" and d.title == "Fix A → D Gap"
    assert "30 reps A → D snapping D with zero pause" in d.text
    assert d.reason == "A → D 12.5 ms early"


def test_exact_thresholds_do_not_trigger():
    assert pick(overlap=40.0, da=-8.0, ad=10.0, spread=40.0, median=10.0).kind == "dialed"


def test_wide_spread_with_centred_median():
    d = pick(spread=44.6, median=3.0, ad=9.0, da=-6.0)
    assert d.kind == "spread" and d.title == "Tighten 45 ms Rhythm Spread"
    assert "Refrag REPEEK" in d.text and "15–20 controlled" in d.text


def test_wide_spread_but_off_centre_is_not_the_spread_rule():
    assert pick(spread=44.6, median=11.0, ad=11.0, da=5.0).kind == "mixed"


def test_bias_and_spread_both_trigger_as_two_drills():
    from services.movement_drill import matching_drills
    drills = matching_drills(861, 44.0, 54.0, 4.0, 13.0, -5.1)
    assert [d.kind for d in drills] == ["bias", "spread"]
    assert len(drills) == 2   # never more than the two named rules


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


# ── diagnosis: plain-English bias vs spread, built from the same numbers ───────────────

def test_diagnosis_names_the_key_and_direction_for_overlap():
    text = diagnosis(30.0, 33.0, -5.0, -1.9, -5.0, 92.0)
    assert "D → A -5.0 ms overlap = lifting D late" in text
    assert "a steady, repeatable cadence" in text


def test_diagnosis_names_the_key_and_direction_for_gap():
    text = diagnosis(30.0, 20.0, 6.0, 6.0, 1.0, 85.0)
    assert "A → D +6.0 ms gap = pressing D late" in text


def test_diagnosis_calls_out_spread_as_rhythm_not_a_fixed_delay():
    text = diagnosis(44.0, 53.0, 4.0, 13.0, -5.1, 8.0)
    assert "53 ms" in text and "8%" in text
    assert "inconsistent cadence between peeks, not just a single fixed delay" in text


def test_diagnosis_does_not_call_a_low_within_tolerance_share_steady():
    # Real session data: spread (35 ms) sits just under the 40 ms "steady" cutoff, but only 8% of
    # switches land within +/-2 ms — the sentence must not call that "a steady, repeatable cadence".
    text = diagnosis(54.0, 35.0, -4.5, -0.9, -4.5, 8.0)
    assert "35 ms" in text and "8%" in text
    assert "inconsistent cadence between peeks, not just a single fixed delay" in text
    assert "steady" not in text


def test_diagnosis_says_no_bias_when_both_directions_are_centred():
    text = diagnosis(20.0, 25.0, 0.5, 1.0, -1.5, 70.0)
    assert text.startswith("No single direction shows a persistent median bias.")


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
    # A → D 15 ms early (gap: D pressed late), D → A 12 ms late (overlap: D lifted late) — same key, both ways
    add_play(ctx, cid, 10, "de_mirage", 15_000, -12_000, n=200)     # 400 strafes
    page.refresh()
    # v1.07: the drills sit in the timing verdict (approved layout), no longer in the per-key card
    assert page.drill.isVisibleTo(page) and page.drill.parent() is page.drills_box
    text = page.drill.text()
    assert "FOR THE SELECTED SESSION" in text
    assert "Median bias" in text and "lifting D late" in text and "pressing D late" in text
    assert "Refrag Angle Trainer or aim_botz" in text
    add_play(ctx, cid, 11, "de_nuke", 1_000, -1_000, n=100)         # newest block: 200 strafes
    page.refresh()                                                   # keeps the Mirage block selected
    i = next(i for i in range(page.session_pick.count()) if "de_nuke" in page.session_pick.itemText(i))
    page.session_pick.setCurrentIndex(i)
    assert not page.drill.isVisibleTo(page)                         # under 300: no line
