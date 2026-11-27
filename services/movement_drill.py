"""Habit & rhythm diagnosis + recommended movement drills for the selected Movement Lab session/block
(the user's rules, 19 Nov 2026; rewritten 27 Nov 2026 to name the habit and the key behind it).

Inputs are the numbers already on screen: overlap rate, spread (SD of the offset), the signed medians
(positive = early/gap, negative = late/overlap) and, for the diagnosis line, the share of switches within
the perfect tolerance. Two things are kept separate throughout:

  * Median bias   a direction's median sits past ±8/12 ms. This is a single, fixed-delay habit: a specific
                   key is being lifted late (overlap) or pressed late (gap), the same way strafe after strafe.
  * Spread        the SD of the offset is wide (> 40 ms) while the overall median stays centred. This is
                   rhythm variance: the timing isn't fixed late or early, it swings peek to peek.

Rules in priority order; choose_drill() returns the first match, matching_drills() every match:

  1. Median bias   overlap rate > 40 %, or either direction more than 8 ms late (overlap) or more than
                   12 ms early (gap) — one combined "bias" drill naming every key involved
  2. Wide spread   spread > 40 ms while the overall median is within ±10 ms — a separate "spread" drill
  3. Dialed in     spread <= 40 ms, overlap rate <= 40 %, all medians within ±10 ms
  otherwise        no single rule applies (said plainly; nothing is forced)

A session can match both 1 and 2 at once (late/early one way, inconsistent the other), giving exactly the
two drills shown for the selected session — never more. Shown only with at least MIN_STRAFES strafes.
Display only: nothing is stored or sent anywhere, and nothing here changes Wootility or the keyboard.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

MIN_STRAFES = 300
OVERLAP_RATE_MAX = 40.0     # %
LATE_MS = 8.0
EARLY_MS = 12.0
SPREAD_MAX_MS = 40.0
CENTER_MS = 10.0
PCT_WITHIN_TOL_LOW = 15.0   # % — below this, "only N% within ±2 ms" can't be called a steady cadence

# drill parameters (fixed coaching cues, not derived from the metrics)
BIAS_MINUTES = 4
BIAS_REPS = 30
SPREAD_MINUTES = 5
SPREAD_REPS_LOW, SPREAD_REPS_HIGH = 15, 20
SPREAD_SLOWDOWN_PCT = 15

NAMES = {"A → D": ("A", "D"), "D → A": ("D", "A")}   # direction -> (outgoing key, incoming key)

TEXT = {
    "dialed": "Counter-strafing is dialed in—no extra movement drill needed.",
    "mixed": "No single drill rule fits this mix—see the numbers above.",
}


@dataclass(frozen=True)
class Drill:
    kind: str     # bias | spread | dialed | mixed
    title: str    # e.g. "Fix D → A Overlap / A → D Gap" — empty for dialed/mixed
    text: str     # the cue, with exact reps/minutes
    reason: str   # the numbers that decided it


def diagnosis(overlap_rate_pct: Optional[float], spread_ms: Optional[float], median_ms: Optional[float],
             median_ad_ms: Optional[float], median_da_ms: Optional[float],
             pct_within_tol: Optional[float] = None, tol_ms: float = 2.0) -> str:
    """Plain-English read of the session: median bias (which key, which direction, how late) kept
    separate from spread/rhythm variance (a swinging cadence, not a fixed delay). Built only from the
    numbers already on screen: the two direction medians, the spread and the share within the perfect
    tolerance (the same ±tol_ms 'on target' cutoff shown on the direction readouts above — not the larger
    8/12 ms thresholds that decide whether a drill gets prescribed, so a direction can show a bias here
    without yet earning its own drill)."""
    dirs = {name: m for name, m in (("A → D", median_ad_ms), ("D → A", median_da_ms)) if m is not None}
    bits = []
    for k, m in dirs.items():
        out_key, in_key = NAMES[k]
        if abs(m) <= tol_ms:
            continue
        if m < 0:
            bits.append(f"{k} {m:+.1f} ms overlap = lifting {out_key} late")
        else:
            bits.append(f"{k} {m:+.1f} ms gap = pressing {in_key} late")
    bias_line = ("Median bias: " + "; ".join(bits) + ".") if bits else \
        "No single direction shows a persistent median bias."
    if spread_ms is None:
        return bias_line
    tol_bit = f", only {pct_within_tol:.0f}% within ±2 ms" if pct_within_tol is not None else ""
    # A low within-tolerance share is itself a sign of a swinging cadence, even when the raw spread
    # sits just under SPREAD_MAX_MS — otherwise the sentence can call out "only 8% within ±2 ms" in
    # the same breath as "a steady, repeatable cadence", which contradicts itself.
    low_pct = pct_within_tol is not None and pct_within_tol < PCT_WITHIN_TOL_LOW
    if spread_ms > SPREAD_MAX_MS or low_pct:
        spread_line = (f" Spread is {spread_ms:.0f} ms{tol_bit}—inconsistent cadence between peeks, not just "
                      "a single fixed delay.")
    else:
        spread_line = f" Spread is {spread_ms:.0f} ms{tol_bit}—a steady, repeatable cadence."
    return bias_line + spread_line


def choose_drill(n: int, overlap_rate_pct: Optional[float], spread_ms: Optional[float],
                 median_ms: Optional[float], median_ad_ms: Optional[float],
                 median_da_ms: Optional[float]) -> Optional[Drill]:
    """The first matching rule. None below MIN_STRAFES or when the core numbers are missing."""
    drills = matching_drills(n, overlap_rate_pct, spread_ms, median_ms, median_ad_ms, median_da_ms)
    return drills[0] if drills else None


def matching_drills(n: int, overlap_rate_pct: Optional[float], spread_ms: Optional[float],
                    median_ms: Optional[float], median_ad_ms: Optional[float],
                    median_da_ms: Optional[float]) -> list[Drill]:
    """Every matching rule in priority order (bias, then spread), so a session late/early one way and
    inconsistent the other gets both drills — never more than two. 'Dialed in' and 'no single rule' only
    appear on their own. Empty below MIN_STRAFES or when the core numbers are missing (v1.07)."""
    if n < MIN_STRAFES or overlap_rate_pct is None or spread_ms is None or median_ms is None:
        return []
    dirs = {name: m for name, m in (("A → D", median_ad_ms), ("D → A", median_da_ms)) if m is not None}
    out: list[Drill] = []

    late = [(k, m) for k, m in dirs.items() if m < -LATE_MS]
    if not late and overlap_rate_pct > OVERLAP_RATE_MAX and dirs:
        k_min = min(dirs, key=lambda k: dirs[k])          # the direction leaning latest, even under 8 ms
        if dirs[k_min] < 0:
            late = [(k_min, dirs[k_min])]
    early = [(k, m) for k, m in dirs.items() if m > EARLY_MS]

    if late or early or overlap_rate_pct > OVERLAP_RATE_MAX:
        out.append(_bias_drill(late, early, overlap_rate_pct))
    if spread_ms > SPREAD_MAX_MS and abs(median_ms) <= CENTER_MS:
        out.append(_spread_drill(spread_ms))
    if out:
        return out

    medians = [median_ms, *dirs.values()]
    if spread_ms <= SPREAD_MAX_MS and all(abs(m) <= CENTER_MS for m in medians):
        return [Drill("dialed", "", TEXT["dialed"], f"spread {spread_ms:.1f} ms, overlap {overlap_rate_pct:.0f} %, "
                                                    f"medians within ±{CENTER_MS:.0f} ms")]
    return [Drill("mixed", "", TEXT["mixed"], f"spread {spread_ms:.1f} ms, overlap {overlap_rate_pct:.0f} %, "
                                              f"median {median_ms:+.1f} ms")]


def _bias_drill(late: list[tuple[str, float]], early: list[tuple[str, float]], overlap_rate_pct: float) -> Drill:
    cues, labels, reason_bits = [], [], []
    for k, m in late:
        out_key, in_key = NAMES[k]
        cues.append(f"{BIAS_REPS} reps {k} lifting {out_key} cleanly before tapping {in_key}")
        labels.append(f"{k} Overlap")
        reason_bits.append(f"{k} {abs(m):.1f} ms late")
    for k, m in early:
        out_key, in_key = NAMES[k]
        cues.append(f"{BIAS_REPS} reps {k} snapping {in_key} with zero pause")
        labels.append(f"{k} Gap")
        reason_bits.append(f"{k} {m:.1f} ms early")
    if not labels:   # overlap rate alone triggered, no direction has a key to name
        title = "Fix Counter-Strafe Overlap"
        text = (f"{BIAS_MINUTES} min single-direction isolation in Refrag Angle Trainer or aim_botz—practice "
                "releasing the outgoing key before tapping the counter-strafe, both directions.")
    else:
        title = "Fix " + " / ".join(labels)
        text = (f"{BIAS_MINUTES} min single-direction isolation in Refrag Angle Trainer or aim_botz—"
                + ", then ".join(cues) + ".")
    if overlap_rate_pct > OVERLAP_RATE_MAX:
        reason_bits.insert(0, f"overlap rate {overlap_rate_pct:.0f} %")
    return Drill("bias", title, text, ", ".join(reason_bits))


def _spread_drill(spread_ms: float) -> Drill:
    title = f"Tighten {spread_ms:.0f} ms Rhythm Spread"
    text = (f"{SPREAD_MINUTES} min fixed-tempo counter-strafe cadence in Refrag REPEEK—slow down "
            f"{SPREAD_SLOWDOWN_PCT}% and string together {SPREAD_REPS_LOW}–{SPREAD_REPS_HIGH} controlled "
            "stops before firing.")
    return Drill("spread", title, text, f"spread {spread_ms:.1f} ms")
