"""Per-key Wooting experiment suggestion from a persistent A→D vs D→A timing asymmetry.

Read-only: it reads strafe_events and the saved configuration and returns text. It never
touches Wootility, its files or the keyboard, and never generates input.

What each setting moves (Rapid Trigger on):
  * A key's RELEASE registers after it travels up by its RT release distance from its lowest
    point. Smaller release distance -> the release registers sooner.
  * A key's first PRESS registers at its actuation point. Smaller actuation -> registers sooner.

  X → Y late (overlap): X's release registers too late for Y's press.
      Test: smaller RT release on X.
  X → Y early (gap):    Y's press registers too late after X's release.
      Test: smaller actuation on Y (alternative: slightly larger RT release on X).

Expectation (stated in the UI): a 0.1-0.2 mm change shifts a switch by roughly a millisecond
or two at normal finger speed, so it can't remove a 10+ ms asymmetry alone; most of that is
finger timing. These are tests to run, never fixes.

Gates against single-map bias: at least MIN_SESSIONS play sessions and MIN_STRAFES strafes on the
current configuration, and at least AGREEMENT of the play sessions with enough strafes in both
directions must lean the same way. A play session is one gaming day on one map: session rows are
not counted directly, because one sitting can hold many of them (e.g. when game state flickered).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from database.database import Database
from domain.models import HardwareConfig
from monitoring.classify import ClassifierConfig

MIN_SESSIONS = 3
MIN_STRAFES = 1000
ASYMMETRY_MS = 8.0              # one direction late by more than this AND the other early by more than this
MIN_PER_DIRECTION = 30          # a session votes only with this many strafes in each direction
AGREEMENT = 2 / 3               # share of voting sessions that must lean the same way
RT_RELEASE_STEP_MM = 0.20
ACTUATION_STEP_MM = 0.10
ALT_RELEASE_STEP_MM = 0.10
MIN_MM = 0.10                   # Wooting 60HE+ lower limit (config/hardware_profiles.json)
TEST_SESSIONS = 3

NAMES = {"AD": ("A", "D"), "DA": ("D", "A")}   # direction -> (outgoing key, incoming key)


@dataclass
class Experiment:
    title: str          # e.g. "D → A is 12.5 ms late (overlap)"
    test: str           # e.g. "Try D with RT release 0.20 mm (now 0.40 mm) for 3 sessions."
    why: str            # the physics, one sentence
    alternative: str = ""
    compact: str = ""   # the same change, as a short badge: "RT ON · release 0.20 mm" / "D 0.70 mm (was 0.80) · A unchanged"


@dataclass
class Analysis:
    status: str                         # not_enough | no_asymmetry | inconsistent | asymmetry
    n_sessions: int = 0
    n_strafes: int = 0
    median_ad_ms: Optional[float] = None
    median_da_ms: Optional[float] = None
    voting_sessions: int = 0
    agreeing_sessions: int = 0
    experiments: list = field(default_factory=list)

    def headline(self) -> str:
        if self.status == "not_enough":
            return (f"Needs {MIN_SESSIONS} play sessions (day + map) and {MIN_STRAFES:,} strafes on this "
                    f"configuration (now {self.n_sessions}, {self.n_strafes:,} strafes).")
        ad, da = _signed(self.median_ad_ms), _signed(self.median_da_ms)
        if self.status == "no_asymmetry":
            return f"No persistent per-key asymmetry: A → D {ad}, D → A {da}."
        if self.status == "inconsistent":
            return (f"A → D {ad} vs D → A {da} overall, but only {self.agreeing_sessions} of "
                    f"{self.voting_sessions} play sessions lean that way, so it may be map- or day-specific.")
        return (f"Persistent asymmetry in {self.agreeing_sessions} of {self.voting_sessions} play sessions: "
                f"A → D {ad}, D → A {da}.")


def _signed(ms: Optional[float]) -> str:
    if ms is None:
        return "—"
    return f"{abs(ms):.1f} ms {'early' if ms > 0 else 'late'}"


def _mm(v: float) -> str:
    return f"{v:.2f} mm"


def _clamp(v: float) -> float:
    return max(MIN_MM, round(v / 0.05) * 0.05)


# ── analysis ──────────────────────────────────────────────────────────────────

def analyse(db: Database, config_id: int, classifier: ClassifierConfig,
            hw: Optional[HardwareConfig] = None) -> Analysis:
    rows = db.query(
        """SELECT e.occurred_ms, s.map_name, e.direction, e.offset_us FROM strafe_events e
           JOIN sessions s ON s.id = e.session_id
           WHERE s.config_id = ? AND s.flagged_invalid = 0 AND ABS(e.offset_us) <= ?""",
        (config_id, classifier.cutoff_us),
    )
    from services.warmup_gate import gaming_day
    by_session: dict[tuple, dict[str, list[int]]] = {}   # (gaming day, map) -> offsets per direction
    for r in rows:
        key = (gaming_day(r["occurred_ms"]), r["map_name"] or "unknown map")
        by_session.setdefault(key, {"AD": [], "DA": []})[r["direction"]].append(r["offset_us"])
    n_sessions, n_strafes = len(by_session), len(rows)
    out = Analysis(status="not_enough", n_sessions=n_sessions, n_strafes=n_strafes)
    if n_sessions < MIN_SESSIONS or n_strafes < MIN_STRAFES:
        return out

    pooled = {d: [o for s in by_session.values() for o in s[d]] for d in ("AD", "DA")}
    if not pooled["AD"] or not pooled["DA"]:
        out.status = "no_asymmetry"
        return out
    ad = float(np.median(pooled["AD"])) / 1000
    da = float(np.median(pooled["DA"])) / 1000
    out.median_ad_ms, out.median_da_ms = ad, da

    late_dir = early_dir = None
    if ad < -ASYMMETRY_MS and da > ASYMMETRY_MS:
        late_dir, early_dir = "AD", "DA"
    elif da < -ASYMMETRY_MS and ad > ASYMMETRY_MS:
        late_dir, early_dir = "DA", "AD"
    if late_dir is None:
        out.status = "no_asymmetry"
        return out

    lean = np.sign(ad - da)
    votes = [np.sign(np.median(s["AD"]) - np.median(s["DA"])) for s in by_session.values()
             if len(s["AD"]) >= MIN_PER_DIRECTION and len(s["DA"]) >= MIN_PER_DIRECTION]
    out.voting_sessions = len(votes)
    out.agreeing_sessions = int(sum(1 for v in votes if v == lean))
    if out.voting_sessions < MIN_SESSIONS or out.agreeing_sessions < AGREEMENT * out.voting_sessions:
        out.status = "inconsistent"
        return out

    out.status = "asymmetry"
    if hw is not None:
        out.experiments = experiments(late_dir, early_dir, ad if late_dir == "AD" else da,
                                      da if early_dir == "DA" else ad, hw)
    return out


def pooled_medians(db: Database, config_id: int, classifier: ClassifierConfig) -> dict:
    """The numbers behind the gates, available before the gates pass (v1.07, display only):
    pooled A → D / D → A medians in ms, play sessions (gaming day + map) and strafes on this configuration,
    plus the all-switch spread (ms) and the share within the perfect tolerance (%) — the same two numbers
    the Movement Lab shows, so the Optimizer can explain a bias vs. a rhythm problem with the same language."""
    rows = db.query(
        """SELECT e.occurred_ms, s.map_name, e.direction, e.offset_us FROM strafe_events e
           JOIN sessions s ON s.id = e.session_id
           WHERE s.config_id = ? AND s.flagged_invalid = 0 AND ABS(e.offset_us) <= ?""",
        (config_id, classifier.cutoff_us),
    )
    from services.warmup_gate import gaming_day
    plays = {(gaming_day(r["occurred_ms"]), r["map_name"] or "unknown map") for r in rows}
    ad = [r["offset_us"] for r in rows if r["direction"] == "AD"]
    da = [r["offset_us"] for r in rows if r["direction"] == "DA"]
    spread_ms = pct_within_tol = None
    if rows:
        from monitoring.classify import summarize_by_direction
        g = summarize_by_direction([r["offset_us"] for r in rows], [r["direction"] for r in rows], classifier)["all"]
        spread_ms, pct_within_tol = g.sd_offset_ms, g.pct_perfect
    return {"n_sessions": len(plays), "n_strafes": len(rows),
            "median_ad_ms": float(np.median(ad)) / 1000 if ad else None,
            "median_da_ms": float(np.median(da)) / 1000 if da else None,
            "spread_ms": spread_ms, "pct_within_tol": pct_within_tol}


def experiments(late_dir: str, early_dir: str, late_ms: float, early_ms: float, hw: HardwareConfig) -> list:
    if not hw.keyboard.is_magnetic():
        return []   # standard mechanical switches have no actuation/Rapid Trigger travel to adjust
    keys = hw.keyboard.keys
    out = []

    # Overlap: the outgoing key's release registers too late.
    x, y = NAMES[late_dir]
    k = keys[x]
    if k.rapid_trigger and k.rt_release_mm is not None:
        new = _clamp(k.rt_release_mm - RT_RELEASE_STEP_MM)
        if new < k.rt_release_mm:
            test = f"Try {x} with RT release {_mm(new)} (now {_mm(k.rt_release_mm)}), {y} unchanged, for {TEST_SESSIONS} sessions."
            compact = f"RT release {_mm(new)} (was {k.rt_release_mm:.2f})"
        else:
            test = f"{x}'s RT release is already at the minimum ({_mm(k.rt_release_mm)}); this one is finger timing."
            compact = f"{x} RT release at min ({_mm(k.rt_release_mm)})"
    else:
        test = (f"Rapid Trigger is off on {x}, so it releases only when it rises past {_mm(k.actuation_mm)}. "
                f"Try {x} with Rapid Trigger on, release {_mm(_clamp(RT_RELEASE_STEP_MM))}, for {TEST_SESSIONS} sessions.")
        compact = f"RT ON · release {_mm(_clamp(RT_RELEASE_STEP_MM))}"
    out.append(Experiment(
        title=f"{x} → {y} is {abs(late_ms):.1f} ms late (overlap)",
        test=test, compact=compact,
        why=f"{x} is still registered down when {y} goes down; a shorter release distance makes {x} let go sooner."))

    # Gap: the incoming key's press registers too late after the outgoing key's release.
    x, y = NAMES[early_dir]
    ky, kx = keys[y], keys[x]
    new = _clamp(ky.actuation_mm - ACTUATION_STEP_MM)
    if new < ky.actuation_mm:
        test = f"Try {y} with actuation {_mm(new)} (now {_mm(ky.actuation_mm)}), {x} unchanged, for {TEST_SESSIONS} sessions."
        compact = f"{y} {_mm(new)} (was {ky.actuation_mm:.2f}) · {x} unchanged"
    else:
        test = f"{y}'s actuation is already at the minimum ({_mm(ky.actuation_mm)})."
        compact = f"{y} actuation at min ({_mm(ky.actuation_mm)})"
    alt = ""
    if kx.rapid_trigger and kx.rt_release_mm is not None:
        alt = (f"Alternative: {x} with RT release {_mm(_clamp(kx.rt_release_mm + ALT_RELEASE_STEP_MM))} "
               f"(now {_mm(kx.rt_release_mm)}), so {x} lets go slightly later.")
    out.append(Experiment(
        title=f"{x} → {y} is {abs(early_ms):.1f} ms early (gap)",
        test=test, alternative=alt, compact=compact,
        why=f"Neither key is down between {x} letting go and {y} registering; a shallower actuation makes {y} register sooner."))
    return out


def preview_experiments(median_ad_ms: Optional[float], median_da_ms: Optional[float],
                        hw: Optional[HardwareConfig]) -> list:
    """Candidate per-key adjustments from the pooled A → D / D → A medians alone (same math as
    experiments(), the same gap/overlap split as the gate cells), without waiting for the cross-session
    agreement gate. For the Optimizer's 'Candidate Wooting Profile Adjustment' preview: a specific,
    testable value to try while the per-key test is still gathering evidence. Display only — nothing is
    changed in Wootility, and this is never a finished test, only a preview of what one would try."""
    if median_ad_ms is None or median_da_ms is None or hw is None:
        return []
    if median_da_ms > median_ad_ms:
        late_dir, early_dir, late_ms, early_ms = "AD", "DA", median_ad_ms, median_da_ms
    else:
        late_dir, early_dir, late_ms, early_ms = "DA", "AD", median_da_ms, median_ad_ms
    return experiments(late_dir, early_dir, late_ms, early_ms, hw)


EXPECTATION = ("Change one setting at a time. A 0.1–0.2 mm change probably shifts a switch by only a millisecond "
               "or two at normal finger speed (an estimate, not measured), so expect a small effect; what remains "
               "is finger timing. Save each version in Hardware & Settings so its sessions are compared separately.")
