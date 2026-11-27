"""Physical input check: what do REAL key presses from your keyboard look like to the capture?

A USB keyboard does not report a key the instant it changes; it reports at fixed
intervals (for example every 1 ms at 1000 Hz). So genuine key events should
arrive on a regular time grid. This check takes real key presses, looks at the
time between neighbouring events, and asks:

  * Is there a grid, and what is its interval?  → the keyboard's real reporting interval
  * How far do events stray from the grid?      → timing jitter of the whole chain
                                                  (keyboard, USB, Windows, this app)

What it tells you: the PRECISION of timestamps for real physical input.
What it cannot tell you: any constant delay between the switch moving and the
timestamp (that would need external hardware such as a high-speed camera), or
how long the keyboard itself takes to scan and decide a key has actuated.
A constant delay that is the same for A and D cancels out of a strafe offset,
because the offset is a difference between two timestamps.
"""
from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np

CANDIDATE_INTERVALS_US = (8000, 4000, 2000, 1000, 500, 250, 125)
MAX_NEIGHBOUR_GAP_US = 300_000   # only compare events close in time, so clock drift cannot matter
MIN_INTERVALS = 150
GRID_STRENGTH_LIMIT = 0.2        # below this the rhythm is too weak to call (jitter over ~20% of the interval)


def analyse(times_us: Sequence[int]) -> dict:
    t = np.sort(np.asarray(times_us, dtype=np.int64))
    d = np.diff(t)
    d = d[(d > 0) & (d <= MAX_NEIGHBOUR_GAP_US)]
    result: dict = {"n_events": int(t.size), "n_intervals": int(d.size), "interval_us": None,
                    "jitter_sd_us": None, "p95_residual_us": None, "note": ""}
    if d.size < MIN_INTERVALS:
        result["note"] = (f"Only {d.size} usable key events close together (need {MIN_INTERVALS}). "
                          "Tap W, A, S and D faster and for the whole time, then run it again.")
        return result
    # Strength of a grid with a given interval: treat each time difference as an angle on a circle
    # whose circumference is the interval. On-grid differences all point the same way (R near 1);
    # without a grid they point everywhere (R near 0). Jitter follows from R.
    # The true interval gives the strongest rhythm: shorter candidates are blurred more by the same
    # jitter, and longer ones are broken up by events that fall between their grid lines.
    strengths = {i: float(np.abs(np.exp(2j * np.pi * d / i).mean())) for i in CANDIDATE_INTERVALS_US}
    interval = max(strengths, key=strengths.get)
    strength = strengths[interval]
    if strength > max(GRID_STRENGTH_LIMIT, 4.0 / math.sqrt(d.size)):
        spread = interval / (2 * math.pi) * math.sqrt(-2.0 * math.log(min(strength, 0.999999)))  # SD of a difference
        residual = d - np.round(d / interval) * interval
        result.update(
            interval_us=interval,
            jitter_sd_us=spread / math.sqrt(2),  # a difference involves two events
            p95_residual_us=float(np.percentile(np.abs(residual), 95)),
        )
        return result
    result["note"] = ("No regular reporting interval was found in the key events. Either the timing jitter is larger "
                      "than about a fifth of the keyboard's reporting interval, or the keyboard does not report on a "
                      "fixed rhythm. This check cannot tell which, so it gives no accuracy figure.")
    return result


def describe(result: Optional[dict]) -> str:
    if not result:
        return "Not checked yet with your keyboard."
    if result.get("interval_us") is None:
        return result.get("note") or "The check did not produce a result."
    interval_ms = result["interval_us"] / 1000
    return (f"{result['n_events']} real key events. Your keyboard's events arrive every {interval_ms:g} ms "
            f"({1000 / interval_ms:g} Hz). Timing jitter around that rhythm: {result['jitter_sd_us'] / 1000:.3f} ms (SD) "
            f"per event; 95% of intervals within ±{result['p95_residual_us'] / 1000:.3f} ms. "
            f"Meaning for one strafe: its overlap or gap is uncertain by up to about ±{interval_ms:g} ms from the "
            "reporting interval alone, plus the jitter. Averages over many strafes are far more precise than any "
            "single one.")
