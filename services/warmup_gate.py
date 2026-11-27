"""Warmup Gate: compares today's first strafes with your own normal range.

Nothing is typed in or started by hand. Once monitoring runs (started automatically
when CS2 opens), the first WINDOW_S seconds of strafing on a gaming day form that
day's check. When the window has closed, `record_due_check` stores one row in
`warmup_checks` with the verdict as it was judged that day.

Measures (all from strafe_events; lower is better for every one):
  abs_median_us  how far the typical switch is from perfect (|median offset|)
  iqr_us         spread of the signed offset (75th - 25th percentile): consistency
  overlap_rate   share of switches with both keys down at once

Scoring:
  * Fewer than MIN_STRAFES switches in the window -> 'too_few' (no verdict).
  * Baseline = earlier checks of the same method_version within BASELINE_DAYS,
    one value per day (strafes from different days are never pooled).
  * Fewer than MIN_BASELINE_DAYS usable days -> 'no_baseline' (numbers only).
  * Normal range of a measure = the RANGE_LOW..RANGE_HIGH percentiles of the daily
    values. A measure is only flagged when it is above RANGE_HIGH, since every
    measure is lower-is-better: an unusually good day is not a warning.
  * Any flagged measure -> 'outside', otherwise 'normal'.

What to do about an 'outside' day is the user's own rule (USER_RULE_KEY); this
module never invents advice. `gate_vs_matches` checks, over time, whether
'outside' days really go with worse Leetify numbers.

All thresholds are starting values to be tuned with real data; changing one
means bumping METHOD_VERSION so old and new checks are never mixed.
"""
from __future__ import annotations

import datetime as dt
import json
import random
from dataclasses import asdict, dataclass, field
from typing import Optional

import numpy as np

from database.database import Database, utc_now

METHOD_VERSION = "wg-1"
WINDOW_S = 300                 # first 5 minutes of strafing on a gaming day
MIN_STRAFES = 60               # fewer switches than this in the window -> no verdict
CUTOFF_US = 200_000            # same cut-off as the Movement Lab: slower switches are not strafes
BASELINE_DAYS = 30
MIN_BASELINE_DAYS = 7
RANGE_LOW, RANGE_HIGH = 10.0, 90.0   # middle 80% of daily values
DAY_START_HOUR = 6             # a gaming day runs 06:00-06:00 local, so late-night play counts as the evening before
USER_RULE_KEY = "warmup_gate_rule"   # user_settings key for the user's own "outside range" rule

MEASURES = {
    # key: (label, unit, divisor for display, decimals)
    "abs_median_us": ("Release timing (distance from perfect)", "ms", 1000.0, 1),
    "iqr_us": ("Consistency (spread)", "ms", 1000.0, 1),
    "overlap_rate": ("Overlap rate", "%", 0.01, 0),
}


# ── gaming days ───────────────────────────────────────────────────────────────

def gaming_day(ts_ms: int, tz: Optional[dt.tzinfo] = None) -> str:
    """Local gaming day (YYYY-MM-DD) for a wall-clock time in ms since 1970 (UTC)."""
    local = dt.datetime.fromtimestamp(ts_ms / 1000, dt.timezone.utc).astimezone(tz)
    return (local - dt.timedelta(hours=DAY_START_HOUR)).date().isoformat()


def day_bounds_ms(day: str, tz: Optional[dt.tzinfo] = None) -> tuple[int, int]:
    """[start, end) of a gaming day in ms since 1970 (UTC)."""
    d = dt.date.fromisoformat(day)
    start = dt.datetime(d.year, d.month, d.day, DAY_START_HOUR)
    end = start + dt.timedelta(days=1)
    if tz is None:
        start, end = start.astimezone(), end.astimezone()   # local time zone, DST-aware per moment
    else:
        start, end = start.replace(tzinfo=tz), end.replace(tzinfo=tz)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


# ── measures ──────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class DayMeasures:
    n: int
    median_us: Optional[float] = None
    abs_median_us: Optional[float] = None
    iqr_us: Optional[float] = None
    overlap_rate: Optional[float] = None


def compute_measures(offsets_us, cutoff_us: int = CUTOFF_US) -> DayMeasures:
    """Measures for one window. Switches slower than the cut-off are ignored."""
    a = np.asarray([o for o in offsets_us if abs(o) <= cutoff_us], dtype=float)
    if a.size == 0:
        return DayMeasures(n=0)
    med = float(np.median(a))
    q25, q75 = np.percentile(a, [25, 75])
    return DayMeasures(n=int(a.size), median_us=med, abs_median_us=abs(med),
                       iqr_us=float(q75 - q25), overlap_rate=float(np.mean(a < 0)))


@dataclass(frozen=True)
class Window:
    start_ms: int
    end_ms: int
    offsets_us: list = field(default_factory=list)
    config_id: Optional[int] = None
    game_mode: Optional[str] = None     # as CS2 reported it for the first strafe's session (GSI)
    map_name: Optional[str] = None


def first_window(db: Database, day: str, tz: Optional[dt.tzinfo] = None) -> Optional[Window]:
    """The first WINDOW_S seconds of strafing on a gaming day, or None if no strafes yet.

    Sessions flagged invalid are left out. The configuration is that of the session
    the first strafe belongs to (a session has exactly one configuration).
    """
    lo, hi = day_bounds_ms(day, tz)
    first = db.query_one(
        """SELECT e.occurred_ms, s.config_id, s.game_mode, s.map_name
           FROM strafe_events e JOIN sessions s ON s.id = e.session_id
           WHERE e.occurred_ms >= ? AND e.occurred_ms < ? AND s.flagged_invalid = 0
           ORDER BY e.occurred_ms LIMIT 1""",
        (lo, hi),
    )
    if first is None:
        return None
    start = first["occurred_ms"]
    end = min(start + WINDOW_S * 1000, hi)
    rows = db.query(
        """SELECT e.offset_us FROM strafe_events e JOIN sessions s ON s.id = e.session_id
           WHERE e.occurred_ms >= ? AND e.occurred_ms < ? AND s.flagged_invalid = 0
           ORDER BY e.occurred_ms""",
        (start, end),
    )
    return Window(start_ms=start, end_ms=end, offsets_us=[r["offset_us"] for r in rows],
                  config_id=first["config_id"], game_mode=first["game_mode"], map_name=first["map_name"])


# ── baseline and verdict ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class Range:
    low: float
    high: float
    n_days: int


def baseline_ranges(db: Database, day: str) -> dict[str, Range]:
    """Normal range per measure from earlier days' checks (same method version).

    Empty dict when fewer than MIN_BASELINE_DAYS usable days exist.
    """
    first_day = (dt.date.fromisoformat(day) - dt.timedelta(days=BASELINE_DAYS)).isoformat()
    rows = db.query(
        """SELECT abs_median_us, iqr_us, overlap_rate FROM warmup_checks
           WHERE method_version = ? AND gate_day >= ? AND gate_day < ? AND verdict <> 'too_few'""",
        (METHOD_VERSION, first_day, day),
    )
    if len(rows) < MIN_BASELINE_DAYS:
        return {}
    out = {}
    for key in MEASURES:
        vals = np.asarray([r[key] for r in rows if r[key] is not None], dtype=float)
        if vals.size >= MIN_BASELINE_DAYS:
            low, high = np.percentile(vals, [RANGE_LOW, RANGE_HIGH])
            out[key] = Range(low=float(low), high=float(high), n_days=int(vals.size))
    return out


@dataclass(frozen=True)
class CheckResult:
    gate_day: str
    verdict: str                       # too_few | no_baseline | normal | outside
    measures: DayMeasures
    window_start_ms: int
    window_end_ms: int
    config_id: Optional[int]
    ranges: dict = field(default_factory=dict)      # key -> Range
    outside: list = field(default_factory=list)     # measure keys above their range
    baseline_days: int = 0

    def detail(self) -> dict:
        return {
            "ranges": {k: asdict(r) for k, r in self.ranges.items()},
            "outside": list(self.outside),
            "baseline_days": self.baseline_days,
            "thresholds": {"window_s": WINDOW_S, "min_strafes": MIN_STRAFES, "range": [RANGE_LOW, RANGE_HIGH],
                           "baseline_days": BASELINE_DAYS, "min_baseline_days": MIN_BASELINE_DAYS},
        }


def evaluate(measures: DayMeasures, ranges: dict[str, Range], day: str, window: Window) -> CheckResult:
    common = dict(gate_day=day, measures=measures, window_start_ms=window.start_ms,
                  window_end_ms=window.end_ms, config_id=window.config_id)
    if measures.n < MIN_STRAFES:
        return CheckResult(verdict="too_few", **common)
    if not ranges:
        return CheckResult(verdict="no_baseline", **common)
    outside = [k for k, r in ranges.items() if getattr(measures, k) is not None and getattr(measures, k) > r.high]
    n_days = max(r.n_days for r in ranges.values())
    return CheckResult(verdict="outside" if outside else "normal", ranges=ranges, outside=outside,
                       baseline_days=n_days, **common)


def check_day(db: Database, day: str, tz: Optional[dt.tzinfo] = None) -> Optional[CheckResult]:
    """Judge a gaming day without storing anything. None if there are no strafes that day."""
    window = first_window(db, day, tz)
    if window is None:
        return None
    return evaluate(compute_measures(window.offsets_us), baseline_ranges(db, day), day, window)


def today_progress(db: Database, now_ms: int, tz: Optional[dt.tzinfo] = None) -> dict:
    """Where today's check stands: {'day', 'state', 'n', 'seconds_left', 'stored'}.

    state: 'none' (no strafes yet today) | 'recording' (window open) | 'stored' | 'closed'
    (window over but not stored yet; the next record_due_check stores it).
    """
    day = gaming_day(now_ms, tz)
    stored = stored_check(db, day)
    if stored is not None:
        return {"day": day, "state": "stored", "n": stored["n_strafes"], "seconds_left": 0, "stored": stored}
    window = first_window(db, day, tz)
    if window is None:
        return {"day": day, "state": "none", "n": 0, "seconds_left": WINDOW_S, "stored": None}
    n = compute_measures(window.offsets_us).n
    left = max(0, (window.end_ms - now_ms) // 1000)
    return {"day": day, "state": "recording" if left > 0 else "closed", "n": n, "seconds_left": int(left),
            "stored": None}


def result_from_row(row: dict) -> CheckResult:
    """Rebuild a stored check exactly as it was judged that day (for display)."""
    detail = json.loads(row["detail_json"])
    ranges = {k: Range(**v) for k, v in detail.get("ranges", {}).items()}
    m = DayMeasures(n=row["n_strafes"], median_us=row["median_us"], abs_median_us=row["abs_median_us"],
                    iqr_us=row["iqr_us"], overlap_rate=row["overlap_rate"])
    return CheckResult(gate_day=row["gate_day"], verdict=row["verdict"], measures=m,
                       window_start_ms=row["window_start_ms"], window_end_ms=row["window_end_ms"],
                       config_id=row["config_id"], ranges=ranges, outside=detail.get("outside", []),
                       baseline_days=detail.get("baseline_days", 0))


def user_rule(db: Database) -> str:
    row = db.query_one("SELECT value FROM user_settings WHERE key = ?", (USER_RULE_KEY,))
    return row["value"] if row else ""


def save_user_rule(db: Database, text: str) -> None:
    db.execute("INSERT INTO user_settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (USER_RULE_KEY, text.strip()))


# ── storing ───────────────────────────────────────────────────────────────────

def stored_check(db: Database, day: str) -> Optional[dict]:
    row = db.query_one("SELECT * FROM warmup_checks WHERE gate_day = ? AND method_version = ?",
                       (day, METHOD_VERSION))
    return dict(row) if row else None


def record_due_check(db: Database, now_ms: int, tz: Optional[dt.tzinfo] = None,
                     game_mode: Optional[str] = None, map_name: Optional[str] = None) -> Optional[CheckResult]:
    """Store today's check once its window has closed. Safe to call repeatedly (e.g. every minute).

    Returns the newly stored result, or None when nothing was stored (no strafes yet,
    window still open, or already stored).
    """
    day = gaming_day(now_ms, tz)
    if stored_check(db, day) is not None:
        return None
    window = first_window(db, day, tz)
    if window is None or now_ms < window.end_ms:
        return None
    result = evaluate(compute_measures(window.offsets_us), baseline_ranges(db, day), day, window)
    m = result.measures
    db.execute(
        """INSERT OR IGNORE INTO warmup_checks
           (gate_day, method_version, window_start_ms, window_end_ms, config_id, n_strafes,
            median_us, abs_median_us, iqr_us, overlap_rate, game_mode, map_name,
            verdict, detail_json, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (day, METHOD_VERSION, result.window_start_ms, result.window_end_ms, result.config_id, m.n,
         m.median_us, m.abs_median_us, m.iqr_us, m.overlap_rate,
         game_mode or window.game_mode, map_name or window.map_name,
         result.verdict, json.dumps(result.detail()), utc_now()),
    )
    return result


# ── wording for the UI ────────────────────────────────────────────────────────

def _fmt(key: str, value: Optional[float]) -> str:
    if value is None:
        return "—"
    _label, unit, div, dec = MEASURES[key]
    return f"{value / div:.{dec}f}{'' if unit == '%' else ' '}{unit}"


def describe(result: CheckResult, user_rule: Optional[str] = None) -> list[str]:
    """Plain-language lines for the dashboard card. Numbers only; no invented advice."""
    m = result.measures
    if result.verdict == "too_few":
        return [f"Only {m.n} strafes in the first {WINDOW_S // 60} minutes; need {MIN_STRAFES} for a check."]
    lines = [f"{MEASURES[k][0]}: {_fmt(k, getattr(m, k))}" for k in MEASURES]
    if result.verdict == "no_baseline":
        lines.append(f"Building your normal range: numbers only until {MIN_BASELINE_DAYS} days of checks exist.")
        return lines
    for k in result.outside:
        r = result.ranges[k]
        lines.append(f"{MEASURES[k][0]} {_fmt(k, getattr(m, k))} is above your normal range "
                     f"({_fmt(k, r.low)} to {_fmt(k, r.high)}, last {r.n_days} days).")
    if result.verdict == "normal":
        lines.append("All within your normal range.")
    elif user_rule:
        lines.append(f"Your rule: {user_rule}")
    return lines


# ── does the gate predict anything? ───────────────────────────────────────────

MIN_DAYS_PER_GROUP = 8
PERMUTATIONS = 5000


def gate_vs_matches(db: Database, steam_id: str, metric: str = "counter_strafing_shots_good_ratio",
                    tz: Optional[dt.tzinfo] = None) -> dict:
    """Compare a Leetify metric on 'normal' vs 'outside' gate days.

    One value per day: the mean of that day's matches that finished after the check's
    window. The p-value is a two-sided permutation test on the difference of day means
    (fixed seed, so the same data always gives the same answer). Until both groups have
    MIN_DAYS_PER_GROUP days, only the counts are returned.
    """
    from services.leetify_service import player_metrics

    checks = db.query(
        """SELECT gate_day, window_end_ms, verdict FROM warmup_checks
           WHERE method_version = ? AND verdict IN ('normal', 'outside')""",
        (METHOD_VERSION,),
    )
    per_day: dict[str, list[float]] = {"normal": [], "outside": []}
    for c in checks:
        _lo, hi = day_bounds_ms(c["gate_day"], tz)
        rows = db.query("SELECT match_data_json FROM leetify_matches WHERE played_at * 1000 >= ? AND played_at * 1000 < ?",
                        (c["window_end_ms"], hi))
        vals = [v for v in (player_metrics(r["match_data_json"], steam_id).get(metric) for r in rows) if v is not None]
        if vals:
            per_day[c["verdict"]].append(float(np.mean(vals)))

    normal, outside = per_day["normal"], per_day["outside"]
    out = {"metric": metric, "normal_days": len(normal), "outside_days": len(outside),
           "enough": len(normal) >= MIN_DAYS_PER_GROUP and len(outside) >= MIN_DAYS_PER_GROUP}
    if not out["enough"]:
        return out
    diff = float(np.mean(outside) - np.mean(normal))
    pooled, k = normal + outside, len(outside)
    rng = random.Random(0)
    extreme = 0
    for _ in range(PERMUTATIONS):
        rng.shuffle(pooled)
        if abs(np.mean(pooled[:k]) - np.mean(pooled[k:])) >= abs(diff) - 1e-12:
            extreme += 1
    out.update(normal_mean=float(np.mean(normal)), outside_mean=float(np.mean(outside)), difference=diff,
               p_value=(extreme + 1) / (PERMUTATIONS + 1))
    return out
