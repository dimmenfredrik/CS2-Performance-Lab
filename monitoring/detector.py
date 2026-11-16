"""A/D transition detector — pure logic, no Windows, no Qt, no database.

Feed it key events (key, down/up, monotonic timestamp in microseconds) and it
emits one Transition per strafe switch:

    offset_us < 0   overlap: both keys were registered down for |offset| µs
    offset_us > 0   gap: neither key was registered down for offset µs

The offset is a MEASUREMENT. Whether it counts as "perfect", "early" or "late"
is an INTERPRETATION made later (monitoring/classify.py) and never stored.

Independent implementation. The idea of timing overlap/gap between strafe keys
is shared with patrikzudel/strafe-evaluation, which inspired this feature; no
code from that project is used.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

LEFT, RIGHT = "A", "D"
OPPOSITE = {LEFT: RIGHT, RIGHT: LEFT}

# Anything slower than this is not a strafe switch and is not recorded at all.
# It is deliberately much wider than the analysis cut-off (default 200 ms), so
# the cut-off can be changed later and history re-evaluated.
CAPTURE_CAP_US = 500_000


@dataclass(frozen=True)
class Transition:
    t_us: int            # monotonic time the incoming key registered down
    direction: str       # "AD" (A → D) or "DA" (D → A)
    offset_us: int       # signed: negative = overlap, positive = gap
    prev_hold_us: int    # how long the outgoing key had been held before the switch began


class TransitionDetector:
    def __init__(self, cap_us: int = CAPTURE_CAP_US):
        self.cap_us = cap_us
        self.reset()

    def reset(self) -> None:
        self._down: dict[str, bool] = {LEFT: False, RIGHT: False}
        self._t_down: dict[str, int] = {LEFT: 0, RIGHT: 0}
        # (key, t_up, hold): a lone key was released and the opposite key has not been pressed yet
        self._pending_release: Optional[tuple[str, int, int]] = None
        # (outgoing, incoming, t_start, hold_of_outgoing): both keys are down
        self._overlap: Optional[tuple[str, str, int, int]] = None

    def is_down(self, key: str) -> bool:
        return self._down.get(key, False)

    def feed(self, key: str, down: bool, t_us: int) -> Optional[Transition]:
        if key not in OPPOSITE:
            return None
        return self._on_down(key, t_us) if down else self._on_up(key, t_us)

    # ------------------------------------------------------------------
    def _on_down(self, key: str, t: int) -> Optional[Transition]:
        if self._down[key]:
            return None  # keyboard auto-repeat while held
        other = OPPOSITE[key]
        result = None
        if self._down[other]:
            # Incoming key registered while the outgoing key is still down → overlap begins.
            self._overlap = (other, key, t, t - self._t_down[other])
        elif self._pending_release is not None:
            rel_key, t_up, hold = self._pending_release
            if rel_key == other:
                gap = t - t_up
                if 0 <= gap <= self.cap_us:
                    result = Transition(t, other + key, gap, hold)
            # rel_key == key: the same key was tapped again; that is not a switch.
        self._pending_release = None
        self._down[key] = True
        self._t_down[key] = t
        return result

    def _on_up(self, key: str, t: int) -> Optional[Transition]:
        if not self._down[key]:
            return None
        self._down[key] = False
        result = None
        if self._overlap is not None:
            outgoing, incoming, t_start, hold = self._overlap
            self._overlap = None
            if key == outgoing:
                duration = t - t_start
                if 0 <= duration <= self.cap_us:
                    result = Transition(t_start, outgoing + incoming, -duration, hold)
            # key == incoming: the second key was tapped and released while the first is
            # still held. The player is still moving the original way; not a switch.
            self._pending_release = None
        else:
            self._pending_release = (key, t, t - self._t_down[key])
        return result
