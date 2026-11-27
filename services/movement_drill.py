"""Recommended movement drill for the selected Movement Lab session/block (the user's rules, 19 Nov 2026).

Inputs are the numbers already on screen: overlap rate, spread (SD of the offset) and the signed
medians (positive = early/gap, negative = late/overlap). Rules in priority order; choose_drill() returns
the first match, matching_drills() (v1.07) every match, so a session late one way and early the other
gets both drills:

  1. High overlap   overlap rate > 40 %, or either direction more than 8 ms late
  2. Large gap      either direction more than 12 ms early
  3. Wide spread    spread > 40 ms while the overall median is within ±10 ms
  4. Dialed in      spread <= 40 ms, overlap rate <= 40 %, all medians within ±10 ms
  otherwise         no single rule applies (said plainly; nothing is forced)

Shown only with at least MIN_STRAFES strafes. Display only: nothing is stored or sent anywhere.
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

TEXT = {
    "overlap": "Overlap is slightly high—run 5 min of Refrag REPEEK or Pistol Deathmatch focusing on releasing "
               "the outgoing key before tapping the counter-strafe.",
    "gap": "Slight gap between keys—run 5 min of Refrag Prefire or Angle Trainer to tighten your stop timing right "
           "on the peek.",
    "spread": "Center timing is solid, but consistency swings—run 5 min of Refrag Quickfire or CS2 Surf to smooth "
              "out your A/D rhythm.",
    "dialed": "Counter-strafing is dialed in—no extra movement drill needed.",
    "mixed": "No single drill rule fits this mix—see the numbers above.",
}


@dataclass(frozen=True)
class Drill:
    kind: str     # overlap | gap | spread | dialed | mixed
    text: str
    reason: str   # the numbers that decided it


def choose_drill(n: int, overlap_rate_pct: Optional[float], spread_ms: Optional[float],
                 median_ms: Optional[float], median_ad_ms: Optional[float],
                 median_da_ms: Optional[float]) -> Optional[Drill]:
    """The first matching rule. None below MIN_STRAFES or when the core numbers are missing."""
    drills = matching_drills(n, overlap_rate_pct, spread_ms, median_ms, median_ad_ms, median_da_ms)
    return drills[0] if drills else None


def matching_drills(n: int, overlap_rate_pct: Optional[float], spread_ms: Optional[float],
                    median_ms: Optional[float], median_ad_ms: Optional[float],
                    median_da_ms: Optional[float]) -> list[Drill]:
    """Every matching rule in priority order (overlap, gap, spread), so a session that is late one way and
    early the other gets both drills. 'Dialed in' and 'no single rule' only appear on their own.
    Empty below MIN_STRAFES or when the core numbers are missing (v1.07)."""
    if n < MIN_STRAFES or overlap_rate_pct is None or spread_ms is None or median_ms is None:
        return []
    dirs = {name: m for name, m in (("A → D", median_ad_ms), ("D → A", median_da_ms)) if m is not None}
    out: list[Drill] = []

    late = [f"{k} {abs(m):.1f} ms late" for k, m in dirs.items() if m < -LATE_MS]
    if overlap_rate_pct > OVERLAP_RATE_MAX or late:
        why = [f"overlap rate {overlap_rate_pct:.0f} %"] if overlap_rate_pct > OVERLAP_RATE_MAX else []
        out.append(Drill("overlap", TEXT["overlap"], ", ".join(why + late)))

    early = [f"{k} {m:.1f} ms early" for k, m in dirs.items() if m > EARLY_MS]
    if early:   # listed even next to an overlap trigger: the two directions need different drills
        out.append(Drill("gap", TEXT["gap"], ", ".join(early)))

    if spread_ms > SPREAD_MAX_MS and abs(median_ms) <= CENTER_MS:
        out.append(Drill("spread", TEXT["spread"], f"spread {spread_ms:.1f} ms, median {median_ms:+.1f} ms"))
    if out:
        return out

    medians = [median_ms, *dirs.values()]
    if spread_ms <= SPREAD_MAX_MS and all(abs(m) <= CENTER_MS for m in medians):
        return [Drill("dialed", TEXT["dialed"], f"spread {spread_ms:.1f} ms, overlap {overlap_rate_pct:.0f} %, "
                                                f"medians within ±{CENTER_MS:.0f} ms")]
    return [Drill("mixed", TEXT["mixed"], f"spread {spread_ms:.1f} ms, overlap {overlap_rate_pct:.0f} %, "
                                          f"median {median_ms:+.1f} ms")]
