"""Warmup Gate card for the Dashboard (v1.07): one verdict, three instrument gauges against your own range,
the sample and baseline meters, today's routine and your rule.

Verdict states (approved at Checkpoint 1): READY TO QUEUE (mint) · WARM UP n MIN (saffron) ·
BUILDING BASELINE (dusk blue). The verdicts and wording come from services/warmup_gate.py.
"""
from __future__ import annotations

import datetime as dt
import logging
import time
from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QVBoxLayout, QWidget

from interface import ds
from interface.ds import BODY, DUSK, DUSK_TEXT, MICRO, MINT, S1, S2, S3, S4, S5, SAFFRON, T1, T2, T3, TOMATO
from interface.widgets.instruments import Gauge, Meter, Pips
from services import warmup_gate as G
from services.context import AppContext

log = logging.getLogger(__name__)

# verdict → (header colour, header text)
VERDICT_HEAD = {
    "normal": (MINT, "Warmup Gate · within your range"),
    "outside": (SAFFRON, "Warmup Gate · outside your range"),
    "no_baseline": (DUSK_TEXT, "Warmup Gate · building your range"),
    "too_few": (T3, "Warmup Gate · too few strafes"),
}
# kept for anything that still reads the old badge mapping
VERDICT_BADGE = {
    "normal": ("Normal", MINT),
    "outside": ("Outside your range", SAFFRON),
    "no_baseline": ("Building range", T3),
    "too_few": ("Too few strafes", T3),
}
SHORT_LABEL = {"abs_median_us": "Release timing", "iqr_us": "Consistency", "overlap_rate": "Overlap rate"}
HELP = (f"Your first {G.WINDOW_S // 60} minutes of strafing each gaming day (06:00 to 06:00), compared with your "
        f"own normal range: the middle 80% of your daily values over the last {G.BASELINE_DAYS} days. Only a "
        f"worse-than-usual value is flagged. It needs {G.MIN_STRAFES} strafes in the window and "
        f"{G.MIN_BASELINE_DAYS} days of checks before it gives verdicts. Nothing to start: it records itself "
        "while you play.")


def _hbox(*widgets, stretch_at: Optional[int] = None) -> QWidget:
    host = QWidget()
    h = QHBoxLayout(host)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(S2)
    for i, w in enumerate(widgets):
        h.addWidget(w, 1 if i == stretch_at else 0)
    return host


def _tidy(text: str) -> str:
    """Display only: no space before punctuation, single spaces ('Strafe , Stop' → 'Strafe, Stop').
    The saved rule itself is not rewritten."""
    import re
    return re.sub(r"\s+([,.;:!?])", r"\1", " ".join(text.split()))


def _when(ms: int) -> str:
    return dt.datetime.fromtimestamp(ms / 1000).strftime("%H:%M")


class _MeasureTile(QWidget):
    """One gate measure as an instrument: ticked scale, your normal range shaded, today's needle.
    Sits in a shared strip; hairlines between the three, no box of its own."""

    def __init__(self, key: str):
        super().__init__()
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(S3, 12, S3, 8)
        self.body.setSpacing(S1)
        self.key = key
        self.note = ds.t("", MICRO, T3)
        self.body.addLayout(ds.box("h", S2, (0, 0, 0, 0), ds.micro(SHORT_LABEL[key]), "stretch", self.note))
        _label, unit, _div, dec = G.MEASURES[key]
        self.gauge = Gauge(unit=("" if unit == "%" else " ") + unit, fmt=f"{{:.{dec}f}}")
        self.body.addWidget(self.gauge)
        self.setToolTip(G.MEASURES[key][0] + " — lower is better.")
        self.value_text = "—"

    def show_result(self, value: Optional[float], rng, outside: bool, baseline_days: int = 0) -> None:
        _label, unit, div, dec = G.MEASURES[self.key]
        sep = "" if unit == "%" else " "
        disp = None if value is None else value / div
        band = None if rng is None else (rng.low / div, rng.high / div)
        self.gauge.auto_scale([disp, band[1] if band else None])
        self.gauge.set_values(disp, band, SAFFRON if outside else T1)
        self.value_text = "—" if disp is None else f"{disp:.{dec}f}{sep}{unit}"
        if band:
            self.note.setText(f"usual {band[0]:.{dec}f}–{band[1]:.{dec}f}{sep}{unit}")
        else:
            left = max(G.MIN_BASELINE_DAYS - baseline_days, 0)
            self.note.setText(f"range after {left} more day{'s' if left != 1 else ''}" if left else "range pending")

    def clear(self) -> None:
        self.gauge.set_values(None, None)
        self.note.setText("")
        self.value_text = "—"


class WarmupGateCard(QWidget):
    """The gate (verdict, meters, three gauges in one quiet strip) and, under it, a grouped 'Today' section
    with the routine and your rule — one fact per row."""

    def __init__(self, ctx: AppContext, automation=None):
        super().__init__()
        self.ctx = ctx
        self.automation = automation
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(S4)

        gate = ds.VerdictCard(T3, "Warmup Gate", "")
        gate.setToolTip(HELP)
        self.gate = gate
        self.right = gate.right
        top = gate.add_body((S4, S4, S4, S3), S5, "h")
        left = QVBoxLayout()
        left.setSpacing(S2)
        self.verdict = ds.t("", 40, T1, 800)
        self.headline = ds.t("", BODY, T2, wrap=True)
        self.lines = ds.t("", BODY - 1, T3, wrap=True)
        left.addWidget(self.verdict)
        left.addWidget(self.headline)
        left.addWidget(self.lines)
        left.addStretch(1)
        top.addLayout(left, 3)
        right = QVBoxLayout()
        right.setSpacing(S3)
        self.sample = Meter()
        self.sample_val = ds.t("", MICRO + 1, T2, 600, mono=True)
        right.addLayout(ds.box("v", S1, (0, 0, 0, 0), ds.box("h", S2, (0, 0, 0, 0), ds.micro("Today's sample · strafes"),
                                                              "stretch", self.sample_val), self.sample))
        self.pips = Pips(MINT)
        self.pips_val = ds.t("", MICRO + 1, T2, 600, mono=True)
        right.addLayout(ds.box("v", S1, (0, 0, 0, 0), ds.box("h", S2, (0, 0, 0, 0),
                                                              ds.micro("Your baseline · days of checks"), "stretch",
                                                              self.pips_val), self.pips))
        right.addStretch(1)
        top.addLayout(right, 2)

        # three gauges in one inset strip, split by hairlines (no box per gauge)
        self.tiles = {k: _MeasureTile(k) for k in G.MEASURES}
        strip = ds.DTile(pad=(0, 0, 0, 0), spacing=0)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        for i, tile in enumerate(self.tiles.values()):
            if i:
                row.addWidget(ds.vline())
            row.addWidget(tile, 1)
        strip.body.addLayout(row)
        self.tiles_host = QWidget()
        hl = QVBoxLayout(self.tiles_host)
        hl.setContentsMargins(S2, 0, S2, S2)
        hl.addWidget(strip)
        gate.outer.addWidget(self.tiles_host)
        self.hero_section = self.tiles_host   # older name
        outer.addWidget(gate)

        # Today: routine and your rule, one row each
        group = ds.GroupSection("Today's plan")
        self.plan = group
        r1 = ds.GroupRow("Routine", "routine", wrap=True)
        self.routine_lbl = r1.value
        self.routine_lbl.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.routine_btn = QPushButton("Update")
        self.routine_btn.setObjectName("Small")
        self.routine_btn.setCursor(Qt.PointingHandCursor)
        self.routine_btn.setToolTip("Applies your routine rules to today's Warmup Gate check and your last 15 "
                                    "Leetify matches vs your older ones. Updates automatically once today's check "
                                    "is done.")
        self.routine_btn.clicked.connect(self.show_routine)
        r1.trail.addWidget(self.routine_btn)
        group.add(r1)

        r2 = ds.GroupRow("", "rule", wrap=True)
        r2.title.hide()          # the label itself reads "Your rule: …"
        self.rule_text = ds.t("", BODY, T2, wrap=True)
        self.edit_btn = QPushButton("Edit")
        self.edit_btn.setObjectName("Small")
        self.edit_btn.setCursor(Qt.PointingHandCursor)
        self.edit_btn.clicked.connect(lambda: self._editing(True))
        self.rule_view = _hbox(self.rule_text, self.edit_btn, stretch_at=0)
        self.rule = QLineEdit()
        self.rule.setPlaceholderText("For a day outside your range, e.g. \"5 more minutes of DM before queuing\"")
        save = QPushButton("Save")
        save.setObjectName("Primary")
        save.clicked.connect(self._save_rule)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(lambda: self._editing(False))
        self.rule_edit = _hbox(self.rule, save, self.cancel_btn, stretch_at=0)
        r2.value.hide()
        r2.h.insertWidget(r2.h.indexOf(r2.value), self.rule_view, 1)
        r2.h.insertWidget(r2.h.indexOf(r2.value), self.rule_edit, 1)
        group.add(r2)
        self.status = ds.t("", MICRO + 1, T3, wrap=True)
        self.status_row = ds.host(ds.box("h", 0, (S3, 8, S3, 8), self.status))
        group.add(self.status_row)
        outer.addWidget(group)
        self._show_rule()

        if automation is not None:
            automation.status_changed.connect(self.refresh_status)
            automation.warmup_recorded.connect(lambda _r: self.refresh())
        self._timer = QTimer(self)   # keeps the countdown current while the card is on screen
        self._timer.setInterval(15_000)
        self._timer.timeout.connect(lambda: self.refresh() if self.isVisible() else None)
        self._timer.start()
        self.refresh()

    def set_status(self, color: str, title=None, right=None) -> None:
        self.gate.set_status(color, title, right)

    # ---- your rule -----------------------------------------------------------
    def _show_rule(self) -> None:
        saved = G.user_rule(self.ctx.db)
        self.rule_text.setText(f"Your rule: {_tidy(saved)}")
        self.rule_text.setToolTip(saved)
        self._editing(not saved)
        self.cancel_btn.setVisible(bool(saved))

    def _editing(self, on: bool) -> None:
        if on:
            self.rule.setText(G.user_rule(self.ctx.db))
        self.rule_edit.setVisible(on)
        self.rule_view.setVisible(not on)

    def _save_rule(self) -> None:
        G.save_user_rule(self.ctx.db, self.rule.text())
        self._show_rule()
        self.refresh()

    # ---- display ---------------------------------------------------------------
    def _baseline_days(self) -> int:
        row = self.ctx.db.query_one("SELECT COUNT(*) AS n FROM warmup_checks WHERE method_version = ? "
                                    "AND verdict <> 'too_few'", (G.METHOD_VERSION,))
        return int(row["n"]) if row else 0

    def _latest_row(self) -> Optional[dict]:
        row = self.ctx.db.query_one("SELECT * FROM warmup_checks WHERE method_version = ? "
                                    "ORDER BY gate_day DESC LIMIT 1", (G.METHOD_VERSION,))
        return dict(row) if row else None

    def _show_measures(self, result) -> None:
        for k, tile in self.tiles.items():
            tile.show_result(getattr(result.measures, k), result.ranges.get(k), k in result.outside,
                             self._baseline_days())

    def _set_head(self, color: str, title: str, right: str = "") -> None:
        self.set_status(color, title, right)

    def _routine_minutes(self) -> Optional[int]:
        try:
            from services.warmup_routine import todays_routine
            r = todays_routine(self.ctx.db)
            return r.minutes if r.kind not in ("green", "no_data") and r.minutes else None
        except Exception:
            return None

    def refresh(self) -> None:
        try:
            p = G.today_progress(self.ctx.db, int(time.time() * 1000))
        except Exception:
            log.exception("Reading the Warmup Gate failed")
            self.headline.setText("Could not read today's check (see the log).")
            return
        days = self._baseline_days()
        self.pips.set_values(days, G.MIN_BASELINE_DAYS, MINT if days >= G.MIN_BASELINE_DAYS else DUSK_TEXT)
        self.pips_val.setText(f"{days} / {G.MIN_BASELINE_DAYS}")
        n_today = p["n"] if p["state"] != "none" else 0
        self.sample.set_values(n_today, G.MIN_STRAFES, max(G.MIN_STRAFES * 2.5, n_today * 1.1), ticks=20)
        self.sample_val.setText(f"{n_today} / {G.MIN_STRAFES}")

        if p["state"] == "stored":
            result = G.result_from_row(p["stored"])
            span = f"Today {_when(result.window_start_ms)}–{_when(result.window_end_ms)} · " \
                   f"{G.WINDOW_S // 60} min window · {result.measures.n} strafes"
            color, title = VERDICT_HEAD.get(result.verdict, (T3, "Warmup Gate"))
            self._set_head(color, title, span)
            if result.verdict == "normal":
                self.verdict.setText("READY TO QUEUE")
                head = f"All three measures sit inside your own {result.baseline_days}-day range."
            elif result.verdict == "outside":
                mins = self._routine_minutes()
                self.verdict.setText(f"WARM UP {mins} MIN" if mins else "WARM UP FIRST")
                head = "Outside your normal range: " + ", ".join(SHORT_LABEL[k].lower() for k in result.outside) + "."
            elif result.verdict == "no_baseline":
                self.verdict.setText("BUILDING BASELINE")
                left = max(G.MIN_BASELINE_DAYS - days, 0)
                head = (f"Today's numbers are recorded. Verdicts start after {G.MIN_BASELINE_DAYS} days of checks "
                        f"({left} to go).")
            else:
                self.verdict.setText("TOO FEW STRAFES")
                head = "Not enough strafes today"
            self.headline.setText(head)
            lines = [ln for ln in G.describe(result) if not any(ln.startswith(G.MEASURES[k][0])
                                                                  for k in G.MEASURES)]
            lines = [ln for ln in lines if ln != "All within your normal range." and not ln.startswith("Building")]
            self.lines.setText("\n".join(lines))
            self.lines.setVisible(bool(lines))
            self._show_measures(result)
            self.tiles_host.setVisible(result.verdict != "too_few")
            self.show_routine()   # automatic once today's check is stored
        elif p["state"] == "recording":
            m, s = divmod(p["seconds_left"], 60)
            self._set_head(DUSK_TEXT, "Warmup Gate · recording", f"{m}:{s:02d} left in today's window")
            self.verdict.setText("RECORDING")
            self.headline.setText(f"Recording · {p['n']} strafes · {m}:{s:02d} left")
            self.lines.setText(f"The first {G.WINDOW_S // 60} minutes of today's strafing form the check.")
            self.lines.setVisible(True)
            self._show_last()
        elif p["state"] == "closed":
            self._set_head(DUSK_TEXT, "Warmup Gate · window done", f"{p['n']} strafes")
            self.verdict.setText("WINDOW DONE")
            self.headline.setText(f"Window done · {p['n']} strafes")
            self.lines.setText("The result appears within a minute.")
            self.lines.setVisible(True)
            self._show_last()
        else:
            self._set_head(T3, "Warmup Gate · waiting for today's first strafes", "")
            self.verdict.setText("NO CHECK YET")
            self.headline.setText("No strafes yet today")
            self.lines.setText("Starts with your first strafes once CS2 is running.")
            self.lines.setVisible(True)
            self._show_last()
        if p["state"] != "stored":
            self.show_routine()      # the routine line is useful before today's check too (Leetify trend)
        self.refresh_status()

    def _show_last(self) -> None:
        """Before today's check exists, the gauges show your most recent check (labelled with its day)."""
        row = self._latest_row()
        if row is None or row["verdict"] == "too_few":
            for tile in self.tiles.values():
                tile.clear()
            self.tiles_host.setVisible(False)
            return
        result = G.result_from_row(row)
        self._show_measures(result)
        day = dt.date.fromisoformat(result.gate_day)
        self.right.setText(f"Gauges: last check {day:%a %d %b} · {result.measures.n} strafes")
        self.tiles_host.setVisible(True)

    def show_routine(self) -> None:
        from services.warmup_routine import todays_routine
        try:
            r = todays_routine(self.ctx.db)
        except Exception:
            log.exception("Building today's routine failed")
            self.routine_lbl.setText("Could not build today's routine (see the log).")
            return
        prefix = "" if r.kind in ("green", "no_data") else f"{r.minutes} min: "
        text = prefix + r.line()
        color = {"green": MINT, "no_data": T3}.get(r.kind, T1)
        days = self._baseline_days()
        if r.kind == "green" and days < G.MIN_BASELINE_DAYS:
            # nothing is "green" while the range is still being built: calm, neutral wording instead
            text = (f"Baseline in progress — complete today's check normally; verdicts unlock on day "
                    f"{G.MIN_BASELINE_DAYS} ({days} of {G.MIN_BASELINE_DAYS} done).")
            color = T2
        self.routine_lbl.setText(text)
        ds.style_text(self.routine_lbl, BODY, color)
        self.routine_lbl.setToolTip(r.details() or "Nothing flagged.")

    def refresh_status(self) -> None:
        text = self.automation.status_text() if self.automation is not None else ""
        self.status.setText(text)
        self.status_row.setVisible(bool(text))
        if getattr(self.status_row, "_sep", None) is not None:
            self.status_row._sep.setVisible(bool(text))
