"""Interpretation of measured offsets: classification and statistics.

Nothing here is stored. Change the tolerance or cut-off and every historical
measurement is re-interpreted from its raw offset.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np

PERFECT, EARLY, LATE, IGNORED = "perfect", "early", "late", "ignored"

PRESET_SYMMETRIC = "symmetric"   # perfect when |offset| <= tolerance, on both sides
PRESET_REFERENCE = "reference"   # rules of the strafe-evaluation tool, for comparison only
REFERENCE_PERFECT_GAP_US = 1600  # that tool: gap under 1.6 ms is perfect; any overlap is late


@dataclass(frozen=True)
class ClassifierConfig:
    tolerance_us: int = 2000     # starting value chosen by the user; not a proven "true" threshold
    cutoff_us: int = 200_000     # slower switches are not treated as strafes
    preset: str = PRESET_SYMMETRIC

    def validate(self) -> None:
        if not 0 <= self.tolerance_us <= 50_000:
            raise ValueError("Tolerance must be between 0 and 50 ms")
        if not 10_000 <= self.cutoff_us <= 500_000:
            raise ValueError("Cut-off must be between 10 and 500 ms")
        if self.preset not in (PRESET_SYMMETRIC, PRESET_REFERENCE):
            raise ValueError(f"Unknown preset '{self.preset}'")


def classify(offset_us: int, cfg: ClassifierConfig) -> str:
    if abs(offset_us) > cfg.cutoff_us:
        return IGNORED
    if cfg.preset == PRESET_REFERENCE:
        if offset_us < 0:
            return LATE
        return PERFECT if offset_us < REFERENCE_PERFECT_GAP_US else EARLY
    if abs(offset_us) <= cfg.tolerance_us:
        return PERFECT
    return LATE if offset_us < 0 else EARLY


@dataclass(frozen=True)
class GroupStats:
    n: int = 0
    pct_perfect: Optional[float] = None
    pct_early: Optional[float] = None
    pct_late: Optional[float] = None
    mean_overlap_ms: Optional[float] = None   # mean of all overlaps (offset < 0), regardless of class
    mean_gap_ms: Optional[float] = None       # mean of all gaps (offset > 0), regardless of class
    median_offset_ms: Optional[float] = None  # signed: negative leans late, positive leans early
    sd_offset_ms: Optional[float] = None      # spread of the signed offset: lower = more consistent
    n_ignored: int = 0


def summarize(offsets_us, cfg: ClassifierConfig) -> GroupStats:
    x = np.asarray(offsets_us, dtype=np.int64)
    keep = np.abs(x) <= cfg.cutoff_us
    n_ignored = int((~keep).sum())
    x = x[keep]
    n = int(x.size)
    if n == 0:
        return GroupStats(n_ignored=n_ignored)
    if cfg.preset == PRESET_REFERENCE:
        late = x < 0
        perfect = (x >= 0) & (x < REFERENCE_PERFECT_GAP_US)
    else:
        perfect = np.abs(x) <= cfg.tolerance_us
        late = (x < 0) & ~perfect
    early = ~perfect & ~late
    overlaps, gaps = -x[x < 0], x[x > 0]
    return GroupStats(
        n=n,
        pct_perfect=100.0 * perfect.sum() / n,
        pct_early=100.0 * early.sum() / n,
        pct_late=100.0 * late.sum() / n,
        mean_overlap_ms=float(overlaps.mean()) / 1000 if overlaps.size else None,
        mean_gap_ms=float(gaps.mean()) / 1000 if gaps.size else None,
        median_offset_ms=float(np.median(x)) / 1000,
        sd_offset_ms=float(x.std(ddof=1)) / 1000 if n > 1 else None,
        n_ignored=n_ignored,
    )


def summarize_by_direction(offsets_us, directions, cfg: ClassifierConfig) -> dict[str, GroupStats]:
    """directions: sequence of "AD"/"DA", same length as offsets."""
    x = np.asarray(offsets_us, dtype=np.int64)
    d = np.asarray(directions)
    return {
        "all": summarize(x, cfg),
        "AD": summarize(x[d == "AD"], cfg),
        "DA": summarize(x[d == "DA"], cfg),
    }
