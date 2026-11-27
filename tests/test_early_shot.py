"""Pure-logic tests for the estimated early-shot detector (monitoring/early_shot.py)."""
from monitoring.early_shot import EarlyShotDetector

MS = 1000


def test_overlap_counter_shortly_before_shot_is_early():
    d = EarlyShotDetector(window_us=150 * MS)
    d.on_key("A", True, 0)                 # holding A
    d.on_key("D", True, 250 * MS)          # counter-strafe: D pressed while A still down
    offset = d.on_shot(300 * MS)           # fired 50 ms after the counter press
    assert offset == 50 * MS


def test_gap_counter_shortly_before_shot_is_early():
    d = EarlyShotDetector(window_us=150 * MS)
    d.on_key("A", True, 0)
    d.on_key("A", False, 300 * MS)         # released A
    d.on_key("D", True, 304 * MS)          # D pressed shortly after (a gap-style switch)
    offset = d.on_shot(360 * MS)
    assert offset == 56 * MS


def test_shot_right_at_the_window_edge_still_counts():
    d = EarlyShotDetector(window_us=150 * MS)
    d.on_key("A", True, 0)
    d.on_key("D", True, 250 * MS)
    assert d.on_shot(250 * MS + 150 * MS) == 150 * MS       # exactly the window: inclusive


def test_shot_just_past_the_window_is_not_early():
    d = EarlyShotDetector(window_us=150 * MS)
    d.on_key("A", True, 0)
    d.on_key("D", True, 250 * MS)
    assert d.on_shot(250 * MS + 151 * MS) is None


def test_shot_with_no_preceding_counter_strafe_is_not_early():
    d = EarlyShotDetector()
    assert d.on_shot(500 * MS) is None


def test_a_counter_press_is_consumed_by_only_the_first_shot_after_it():
    d = EarlyShotDetector(window_us=150 * MS)
    d.on_key("A", True, 0)
    d.on_key("D", True, 250 * MS)
    assert d.on_shot(260 * MS) == 10 * MS     # first shot: early, and consumes the counter press
    assert d.on_shot(270 * MS) is None        # second shot in the same burst: nothing left to match


def test_pressing_the_same_key_again_is_not_a_counter_strafe():
    d = EarlyShotDetector(window_us=150 * MS)
    d.on_key("A", True, 0)
    d.on_key("A", False, 100 * MS)
    d.on_key("A", True, 110 * MS)          # re-tapping A, not switching to D
    assert d.on_shot(120 * MS) is None


def test_gap_longer_than_pending_cap_is_not_a_counter_strafe():
    d = EarlyShotDetector(window_us=150 * MS, pending_cap_us=500 * MS)
    d.on_key("A", True, 0)
    d.on_key("A", False, 100 * MS)
    d.on_key("D", True, 100 * MS + 501 * MS)  # released A long enough ago that this isn't a switch
    assert d.on_shot(100 * MS + 501 * MS + 5 * MS) is None


def test_non_movement_keys_are_ignored():
    d = EarlyShotDetector()
    d.on_key("W", True, 0)
    d.on_key("S", True, 10 * MS)
    assert d.on_shot(20 * MS) is None


def test_reset_clears_pending_state():
    d = EarlyShotDetector(window_us=150 * MS)
    d.on_key("A", True, 0)
    d.on_key("D", True, 250 * MS)
    d.reset()
    assert d.on_shot(260 * MS) is None
