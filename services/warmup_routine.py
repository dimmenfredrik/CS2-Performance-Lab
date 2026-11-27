"""Today's Warmup Routine: your own prescription rules applied to data the app already has.

Inputs (read-only, nothing new is stored):
  1. Today's Warmup Gate check (services.warmup_gate): its verdict and which measures were
     outside your normal range.
  2. Leetify: the mean of your most recent RECENT_N matches vs. the mean of your older
     matches, for reaction time, preaim, spotted accuracy and counter-strafing.

A Leetify metric only counts as "worse" when the recent mean is worse than the baseline mean
by more than the normal match-to-match noise: an approximate 95% interval of the difference
(Welch). Without that, the routine would flip with almost every match.

The drills are the user's rules (16 Nov 2026). The app does not claim they work; it applies
them consistently and shows the numbers that triggered them. Priority when several fire:
strafes (today's own data) > reaction time > aim; the rest are listed as "also flagged".
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Optional

from database.database import Database

RECENT_N = 15
MIN_BASELINE_MATCHES = 15

# metric key -> (label, better direction, unit for display)
TREND_METRICS = {
    "reaction_time": ("Reaction time", "lower", "ms"),
    "preaim": ("Preaim", "lower", "°"),
    "accuracy_enemy_spotted": ("Spotted accuracy", "higher", "%"),
    "counter_strafing_shots_good_ratio": ("Counter-strafing", "higher", "%"),
}

ROUTINES = {
    "strafes": [(5, "CS2 Surf: smooth A/D release timing"), (5, "CS2 Deathmatch: counter-strafe focus")],
    "reaction": [(4, "KovaaK's Pasu: dynamic target switching"), (5, "CS2 Deathmatch")],
    "aim": [(4, "KovaaK's 1w4ts / micro-flicks"), (5, "CS2 Deathmatch")],
}
ALL_GREEN = "All green: 5 min DM warm-up or queue directly."


@dataclass(frozen=True)
class Trend:
    key: str
    recent: float
    baseline: float
    margin: float          # ~95% interval half-width of (recent - baseline)
    worse: bool
    n_recent: int
    n_baseline: int

    def describe(self) -> str:
        label, _better, unit = TREND_METRICS[self.key]
        sep = "" if unit in ("%", "°") else " "
        return (f"{label} {self.recent:.1f}{sep}{unit} over your last {self.n_recent} matches vs "
                f"{self.baseline:.1f}{sep}{unit} before")


@dataclass
class Routine:
    kind: str                                   # strafes | reaction | aim | green | no_data
    steps: list = field(default_factory=list)   # [(minutes, text)]
    reasons: list = field(default_factory=list) # why the chosen routine fired
    also: list = field(default_factory=list)    # other rules that fired
    notes: list = field(default_factory=list)   # what could not be judged

    @property
    def minutes(self) -> int:
        return sum(m for m, _ in self.steps)

    def line(self) -> str:
        if self.kind == "green":
            return ALL_GREEN
        if self.kind == "no_data":
            return "Nothing to compare yet: no Warmup Gate verdict today and not enough Leetify matches."
        return " → ".join(f"{m} min {t}" for m, t in self.steps)

    def details(self) -> str:
        parts = []
        if self.reasons:
            parts.append("Why: " + "; ".join(self.reasons) + ".")
        if self.also:
            parts.append("Also flagged: " + "; ".join(self.also) + ".")
        if self.notes:
            parts.append(" ".join(self.notes))
        return " ".join(parts)


# ── Leetify trend ─────────────────────────────────────────────────────────────

def _mean_sd(vals: list[float]) -> tuple[float, float]:
    m = sum(vals) / len(vals)
    sd = math.sqrt(sum((v - m) ** 2 for v in vals) / (len(vals) - 1)) if len(vals) > 1 else 0.0
    return m, sd


def leetify_trends(db: Database, steam_id: str, recent_n: int = RECENT_N) -> dict[str, Trend]:
    """Recent-vs-baseline comparison per metric. Empty when there aren't enough matches."""
    from services.leetify_service import player_metrics

    rows = db.query("SELECT match_data_json FROM leetify_matches ORDER BY played_at DESC")
    per_match = [player_metrics(r["match_data_json"], steam_id) for r in rows]
    out: dict[str, Trend] = {}
    for key, (_label, better, _unit) in TREND_METRICS.items():
        vals = [m[key] for m in per_match if key in m]
        recent, base = vals[:recent_n], vals[recent_n:]
        if len(recent) < recent_n or len(base) < MIN_BASELINE_MATCHES:
            continue
        mr, sr = _mean_sd(recent)
        mb, sb = _mean_sd(base)
        margin = 1.96 * math.sqrt(sr ** 2 / len(recent) + sb ** 2 / len(base))
        diff = mr - mb
        worse = diff > margin if better == "lower" else diff < -margin
        out[key] = Trend(key, mr, mb, margin, worse, len(recent), len(base))
    return out


def latest_match_age_days(db: Database, now_s: Optional[float] = None) -> Optional[float]:
    row = db.query_one("SELECT MAX(played_at) AS t FROM leetify_matches")
    if row is None or row["t"] is None:
        return None
    return ((now_s if now_s is not None else time.time()) - row["t"]) / 86400.0


# ── rules ─────────────────────────────────────────────────────────────────────

def prescribe(gate, trends: dict[str, Trend], match_age_days: Optional[float] = None) -> Routine:
    """gate: today's warmup_gate.CheckResult (or None). trends: from leetify_trends()."""
    from services.warmup_gate import MEASURES

    fired: list[tuple[str, str]] = []   # (rule, reason) in priority order
    notes: list[str] = []

    if gate is not None and gate.verdict == "outside":
        names = ", ".join(MEASURES[k][0].split(" (")[0].lower() for k in gate.outside)
        fired.append(("strafes", f"today's strafes outside your normal range ({names})"))
    elif gate is not None and gate.verdict in ("no_baseline", "too_few"):
        notes.append("Today's strafes: no verdict yet (range still building or too few strafes).")
    elif gate is None:
        notes.append("Today's strafes: no Warmup Gate check yet.")

    t = trends.get("counter_strafing_shots_good_ratio")
    if t is not None and t.worse:
        fired.append(("strafes", t.describe()))
    t = trends.get("reaction_time")
    if t is not None and t.worse:
        fired.append(("reaction", t.describe()))
    for key in ("preaim", "accuracy_enemy_spotted"):
        t = trends.get(key)
        if t is not None and t.worse:
            fired.append(("aim", t.describe()))

    if not trends:
        notes.append(f"Leetify: needs {RECENT_N + MIN_BASELINE_MATCHES} matches to compare.")
    elif match_age_days is not None and match_age_days > 14:
        notes.append(f"Leetify's newest match is {match_age_days:.0f} days old.")

    judged = (gate is not None and gate.verdict in ("normal", "outside")) or bool(trends)
    if not fired:
        return Routine(kind="green" if judged else "no_data", notes=notes)

    chosen = fired[0][0]
    return Routine(kind=chosen, steps=list(ROUTINES[chosen]),
                   reasons=[r for k, r in fired if k == chosen],
                   also=[r for k, r in fired if k != chosen], notes=notes)


def todays_routine(db: Database, now_ms: Optional[int] = None) -> Routine:
    """Everything the card needs, from the database alone."""
    from services import leetify_service, warmup_gate

    now_ms = now_ms if now_ms is not None else int(time.time() * 1000)
    stored = warmup_gate.stored_check(db, warmup_gate.gaming_day(now_ms))
    gate = warmup_gate.result_from_row(stored) if stored else None
    cfg = leetify_service.load_config(db)
    trends = leetify_trends(db, cfg.steam_id) if cfg else {}
    return prescribe(gate, trends, latest_match_age_days(db, now_ms / 1000))
