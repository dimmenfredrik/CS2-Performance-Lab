"""Insight engine — variance detection and session review findings.

Takes the most recent completed session and compares it to the player's
baseline pool to produce ONE finding and ONE suggestion (or a no-change
message when the signal is noise).

Design rules
------------
* Never recommend changing anything unless the signal is clear and consistent.
* One finding. One suggestion. No lists, no maybe-also.
* "Variance" is the default explanation — a bad session is probably not a
  settings problem.
* Recommendations are hypotheses, not verdicts. Phrased as "try X, check
  if it helps over 3+ sessions."
* Warmup sessions are excluded from all statistics.
"""
from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass
from typing import Optional

from database.database import Database

log = logging.getLogger(__name__)

# Minimum number of baseline sessions before we report any findings
MIN_BASELINE_SESSIONS = 3
# Sessions within this many SDs of the mean are "normal"
NORMAL_SD_THRESHOLD = 1.5
# Need this many consecutive out-of-bounds sessions before recommending a change
SIGNAL_MIN_STREAK = 3


@dataclass
class Finding:
    """One thing to notice about the last session."""
    level: str          # "good" | "notice" | "investigate"
    title: str
    detail: str


@dataclass
class Suggestion:
    """One concrete action — or a reason to do nothing."""
    action: str         # "none" | "try_change" | "wait_more_data" | "rest"
    title: str
    detail: str
    is_hypothesis: bool = True


@dataclass
class SessionReview:
    session_id: int
    finding: Optional[Finding]
    suggestion: Optional[Suggestion]
    baseline_n: int      # how many baseline sessions in the pool
    is_variance: bool    # True when pattern looks like a bad day, not a real signal


# ── public API ───────────────────────────────────────────────────────────────

def review_session(db: Database, session_id: int) -> SessionReview:
    """Generate a review for the given completed session."""
    session = db.query_one("SELECT * FROM sessions WHERE id = ?", (session_id,))
    if session is None:
        return _empty_review(session_id, reason="Session not found")

    context = session["context"] or "unspecified"

    # Warmup: never analysed
    if context == "warmup":
        return SessionReview(
            session_id=session_id,
            finding=Finding("good", "Warmup complete", "Warmup sessions aren't counted in your stats."),
            suggestion=Suggestion("none", "Nothing to do", "Head into your match.", is_hypothesis=False),
            baseline_n=0,
            is_variance=False,
        )

    baseline_sessions = _load_baseline_pool(db, exclude_session=session_id)
    baseline_n = len(baseline_sessions)

    if baseline_n < MIN_BASELINE_SESSIONS:
        return SessionReview(
            session_id=session_id,
            finding=Finding("notice", "Building your baseline",
                            f"You have {baseline_n} baseline session{'s' if baseline_n != 1 else ''} so far. "
                            f"You need at least {MIN_BASELINE_SESSIONS} before the app can spot real patterns."),
            suggestion=Suggestion("wait_more_data", "Keep playing baseline sessions",
                                  "Label a few more sessions as Baseline to build your reference pool.",
                                  is_hypothesis=False),
            baseline_n=baseline_n,
            is_variance=False,
        )

    # Pull strafe offset stats for this session
    session_stats = _session_strafe_stats(db, session_id)
    baseline_stats = _pooled_strafe_stats(db, [s["id"] for s in baseline_sessions])

    if session_stats is None or baseline_stats is None:
        return SessionReview(
            session_id=session_id,
            finding=Finding("notice", "Not enough strafe data",
                            "This session didn't record enough strafe events to compare."),
            suggestion=Suggestion("wait_more_data", "Play more in the next session",
                                  "Move more — the app needs counter-strafes to measure.", is_hypothesis=False),
            baseline_n=baseline_n,
            is_variance=False,
        )

    # Compare mean offset to baseline
    deviation_ms = (session_stats["mean_offset_us"] - baseline_stats["mean_offset_us"]) / 1000
    baseline_sd_ms = baseline_stats["sd_offset_ms"]

    if baseline_sd_ms == 0:
        baseline_sd_ms = 1.0  # guard against zero SD

    z_score = abs(deviation_ms) / baseline_sd_ms
    is_variance = z_score < NORMAL_SD_THRESHOLD

    if is_variance:
        # Within normal range — good session or typical variance
        if deviation_ms < 0:
            title = "Timing looks normal"
            detail = (f"Your average offset this session was {abs(deviation_ms):.1f} ms tighter than your baseline — "
                      f"well within normal variation ({baseline_sd_ms:.1f} ms SD).")
            level = "good"
        else:
            title = "Timing looks normal"
            detail = (f"Your offset was {deviation_ms:.1f} ms looser than your baseline this session, "
                      f"but that's within the usual {baseline_sd_ms:.1f} ms variation — probably just variance.")
            level = "good"
        return SessionReview(
            session_id=session_id,
            finding=Finding(level, title, detail),
            suggestion=Suggestion("none", "Nothing to change",
                                  "One session in the normal range is good. Keep logging and the picture will get clearer.",
                                  is_hypothesis=False),
            baseline_n=baseline_n,
            is_variance=True,
        )

    # Outside normal range — check if it's a streak
    streak = _count_deviant_streak(db, session_id, baseline_stats, NORMAL_SD_THRESHOLD)
    direction = "tighter" if deviation_ms < 0 else "looser"

    if streak < SIGNAL_MIN_STREAK:
        return SessionReview(
            session_id=session_id,
            finding=Finding("notice", f"Offset {direction} than usual",
                            f"{deviation_ms:+.1f} ms vs your baseline mean — {z_score:.1f}× your normal variation. "
                            f"That's outside the usual range, but only over {streak} session(s). "
                            f"One session off is usually a bad day, not a settings problem."),
            suggestion=Suggestion("none", "Don't change anything yet",
                                  f"Wait until you see {SIGNAL_MIN_STREAK}+ consecutive sessions like this "
                                  f"before treating it as a real pattern.",
                                  is_hypothesis=False),
            baseline_n=baseline_n,
            is_variance=True,
        )

    # Clear streak — now it's worth investigating
    if direction == "looser":
        title = "Consistently later releases"
        detail = (f"Your offset has been {abs(deviation_ms):.1f} ms looser than your baseline for "
                  f"{streak} sessions in a row — {z_score:.1f}× your normal variation. "
                  f"This pattern is consistent enough to be worth investigating.")
        sugg_title = "Check your release timing"
        sugg_detail = ("Try focusing on releasing the previous key faster on direction changes. "
                       "If the pattern persists after deliberate practice, your actuation point "
                       "setting may be making early release harder.")
    else:
        title = "Consistently earlier releases"
        detail = (f"Your offset has been {abs(deviation_ms):.1f} ms tighter than your baseline for "
                  f"{streak} sessions in a row. This could mean you're releasing faster — "
                  f"good — or clipping the wrong key on quick direction changes.")
        sugg_title = "Confirm intentional or accidental"
        sugg_detail = ("Check whether your aim rating held up. Tight timing + good aim = improvement. "
                       "Tight timing + worse aim = may be clipping. Watch a few of your direction changes.")

    return SessionReview(
        session_id=session_id,
        finding=Finding("investigate", title, detail),
        suggestion=Suggestion("try_change", sugg_title, sugg_detail, is_hypothesis=True),
        baseline_n=baseline_n,
        is_variance=False,
    )


# ── internals ────────────────────────────────────────────────────────────────

def _empty_review(session_id: int, reason: str) -> SessionReview:
    return SessionReview(
        session_id=session_id,
        finding=Finding("notice", "No data", reason),
        suggestion=None,
        baseline_n=0,
        is_variance=False,
    )


def _load_baseline_pool(db: Database, exclude_session: int) -> list[dict]:
    return [dict(r) for r in db.query(
        """SELECT id FROM sessions
           WHERE context = 'baseline'
             AND status = 'completed'
             AND flagged_invalid = 0
             AND id != ?
           ORDER BY started_at DESC""",
        (exclude_session,),
    )]


def _session_strafe_stats(db: Database, session_id: int) -> Optional[dict]:
    rows = db.query(
        "SELECT offset_us FROM strafe_events WHERE session_id = ?", (session_id,)
    )
    offsets = [r["offset_us"] for r in rows]
    if len(offsets) < 5:
        return None
    return {"mean_offset_us": statistics.mean(offsets), "n": len(offsets)}


def _pooled_strafe_stats(db: Database, session_ids: list[int]) -> Optional[dict]:
    if not session_ids:
        return None
    placeholders = ",".join("?" * len(session_ids))
    rows = db.query(
        f"SELECT offset_us FROM strafe_events WHERE session_id IN ({placeholders})",
        session_ids,
    )
    offsets = [r["offset_us"] for r in rows]
    if len(offsets) < 10:
        return None
    mean_us = statistics.mean(offsets)
    sd_ms = statistics.stdev(offsets) / 1000 if len(offsets) > 1 else 1.0
    return {"mean_offset_us": mean_us, "sd_offset_ms": sd_ms, "n": len(offsets)}


def _count_deviant_streak(db: Database, current_session_id: int,
                           baseline_stats: dict, threshold: float) -> int:
    """Count how many recent sessions (including this one) are outside the threshold."""
    recent = db.query(
        """SELECT s.id FROM sessions s
           WHERE s.context IN ('baseline', 'deathmatch')
             AND s.status = 'completed'
             AND s.flagged_invalid = 0
           ORDER BY s.started_at DESC LIMIT 10""",
    )
    if not recent:
        return 1

    mean_us = baseline_stats["mean_offset_us"]
    sd_ms = baseline_stats["sd_offset_ms"]
    streak = 0
    for row in recent:
        stats = _session_strafe_stats(db, row["id"])
        if stats is None:
            break
        dev_ms = (stats["mean_offset_us"] - mean_us) / 1000
        z = abs(dev_ms) / sd_ms if sd_ms > 0 else 0
        if z >= threshold:
            streak += 1
        else:
            break
    return max(streak, 1)
