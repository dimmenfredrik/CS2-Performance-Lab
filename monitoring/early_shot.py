"""Estimated "early shot" detector — pure logic, no Windows, no Qt, no database.

An "early shot" here is an ESTIMATE, not a reconstruction of CS2's own accuracy model: it flags
a Mouse1 press that lands shortly after a counter-strafe key (the key pressed to stop or reverse
a strafe) goes down — roughly the window in which movement speed has not yet had time to settle,
so a shot is more likely to be inaccurate. The window is a configurable guess, isolated in this
one small file so it can be tuned — or the whole signal ignored — without touching the strafe-
transition detector (monitoring/detector.py), the classifier, or anything that stores data.

This is deliberately independent of TransitionDetector: a counter-strafe key press is recognised
here directly from key state (the opposite key is still down, or was just released) rather than
by waiting for a Transition result. A Transition for an "overlap" style switch is only known once
the outgoing key is released (monitoring/detector.py's docstring), which can be after the shot
already happened — too late to flag it in time.
"""
from __future__ import annotations

from typing import Optional

LEFT, RIGHT = "A", "D"
OPPOSITE = {LEFT: RIGHT, RIGHT: LEFT}
MOUSE1 = "MOUSE1"

# How soon after a counter-strafe key press a shot counts as "early". Generous and deliberately
# loose: this is a coarse timing signal, not a claim of frame-accurate engine timing.
DEFAULT_WINDOW_US = 150_000  # 150 ms

# How long a release of the opposite key stays eligible to be "countered" by this press, for the
# gap-style switch (release one key, then press the other). Mirrors detector.py's generous
# CAPTURE_CAP_US so a gap this wide is still recognised as a direction change, not an unrelated
# later tap.
PENDING_CAP_US = 500_000


class EarlyShotDetector:
    """Feed it every A/D key event with `on_key` and every Mouse1-down with `on_shot`, using the
    same monotonic microsecond clock as monitoring/detector.py."""

    def __init__(self, window_us: int = DEFAULT_WINDOW_US, pending_cap_us: int = PENDING_CAP_US):
        self.window_us = window_us
        self.pending_cap_us = pending_cap_us
        self.reset()

    def reset(self) -> None:
        self._down: dict[str, bool] = {LEFT: False, RIGHT: False}
        self._pending_release: Optional[tuple[str, int]] = None  # (key, t_up)
        self._last_counter_t_us: Optional[int] = None

    def on_key(self, key: str, down: bool, t_us: int) -> None:
        """Feed every A/D key event (press and release)."""
        if key not in OPPOSITE:
            return
        if down:
            if not self._down[key]:
                other = OPPOSITE[key]
                is_counter = self._down[other]
                if not is_counter and self._pending_release is not None:
                    rel_key, t_up = self._pending_release
                    is_counter = rel_key == other and 0 <= t_us - t_up <= self.pending_cap_us
                if is_counter:
                    self._last_counter_t_us = t_us
            self._pending_release = None
            self._down[key] = True
        elif self._down[key]:
            self._down[key] = False
            self._pending_release = (key, t_us)

    def on_shot(self, t_us: int) -> Optional[int]:
        """Feed every Mouse1-down. Returns the offset in microseconds from the most recent
        counter-strafe key press to this shot if it counts as an estimated early shot, else None.
        Each counter-strafe press is consumed by at most the first shot that follows it, so a
        burst of shots after one key press only ever flags the first of them."""
        if self._last_counter_t_us is None:
            return None
        offset_us = t_us - self._last_counter_t_us
        self._last_counter_t_us = None
        if 0 <= offset_us <= self.window_us:
            return offset_us
        return None
