"""Dashboard page."""
from __future__ import annotations

from datetime import date

from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QWidget

from interface import theme
from interface.widgets.common import (Card, ChartCard, Page, StatCard, fill_table, label, make_table, short_time)
from services import dashboard
from services.context import AppContext
from services.evidence import ELIGIBLE, INSUFFICIENT, UNTESTED
from services.session_service import STAGES

STAGE_LABELS = {
    "baseline": "1 · Baseline", "keyboard": "2 · Keyboard", "sensitivity": "3 · Sensitivity",
    "combined": "4 · Combined validation", "long_term": "5 · Long-term validation",
}
EVIDENCE_TEXT = {UNTESTED: "Untested", INSUFFICIENT: "Insufficient data", ELIGIBLE: "Min. sample met"}


class DashboardPage(Page):
    def __init__(self, ctx: AppContext):
        super().__init__("Dashboard", "Current setup, evidence status and testing history. Everything shown here comes "
                                      "from recorded data — nothing is estimated or filled in.")
        self.ctx = ctx

        grid_host = QWidget()
        grid = QGridLayout(grid_host)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(12)
        self.card_keyboard = StatCard("Current Wooting config")
        self.card_sens = StatCard("Current sensitivity")
        self.card_mouse = StatCard("DPI · Polling")
        self.card_score = StatCard("Overall performance score")
        self.card_best_kb = StatCard("Best keyboard config")
        self.card_best_sens = StatCard("Best sensitivity")
        self.card_evidence = StatCard("Evidence for current config")
        self.card_totals = StatCard("Recorded data")
        cards = [self.card_keyboard, self.card_sens, self.card_mouse, self.card_score,
                 self.card_best_kb, self.card_best_sens, self.card_evidence, self.card_totals]
        for i, c in enumerate(cards):
            grid.addWidget(c, i // 4, i % 4)
        self.add(grid_host)

        charts = QWidget()
        ch = QHBoxLayout(charts)
        ch.setContentsMargins(0, 0, 0, 0)
        ch.setSpacing(12)
        self.chart_score = ChartCard("Performance over time", "day", "overall score",
                                     "No scored trials yet.\nScores appear once tests record results (Milestone 2+).")
        self.chart_activity = ChartCard("Testing activity", "day", "trials recorded",
                                        "No trials recorded yet.")
        ch.addWidget(self.chart_score, 3)
        ch.addWidget(self.chart_activity, 2)
        self.add(charts)

        bottom = QWidget()
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(12)

        cfg_card = Card()
        cfg_card.body.addWidget(label("Settings status", "SectionTitle"))
        cfg_card.body.addWidget(label("Current vs best vs recommended vs insufficiently tested. A configuration is "
                                      "never shown as optimal without statistical support.", "Dim", wrap=True))
        self.cfg_table = make_table(["Configuration", "Settings", "Role", "Evidence"])
        cfg_card.body.addWidget(self.cfg_table)
        bl.addWidget(cfg_card, 3)

        right = QWidget()
        rl = QHBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        stage_card = Card()
        stage_card.body.addWidget(label("Optimization progress", "SectionTitle"))
        self.stage_labels = {}
        for s in STAGES:
            if s == "unassigned":
                continue
            row = QHBoxLayout()
            row.addWidget(label(STAGE_LABELS[s]))
            row.addStretch(1)
            val = label("0 sessions", "Dim")
            row.addWidget(val)
            self.stage_labels[s] = val
            stage_card.body.addLayout(row)
        self.stage_note = label("", "Dim", wrap=True)
        stage_card.body.addWidget(self.stage_note)
        stage_card.body.addStretch(1)
        rl.addWidget(stage_card)
        bl.addWidget(right, 2)
        self.add(bottom)

        hist_card = Card()
        hist_card.body.addWidget(label("Recent sessions", "SectionTitle"))
        self.hist_table = make_table(["#", "Started", "Status", "Stage", "Configuration", "Trials", "Strafes", "Rating"])
        hist_card.body.addWidget(self.hist_table)
        self.add(hist_card)

        self.refresh()

    def refresh(self) -> None:
        d = dashboard.load(self.ctx)
        if d.current:
            cfg = d.current.config
            self.card_keyboard.set(f"{cfg.keyboard.keys['A'].actuation_mm:.2f} mm" if cfg.keyboard.is_uniform()
                                   else "Per-key", cfg.keyboard.summary())
            self.card_sens.set(f"{cfg.cs2.sensitivity:g}",
                               f"eDPI {cfg.edpi:g} · {cfg.cm_per_360:.1f} cm/360°")
            self.card_mouse.set(f"{cfg.mouse.dpi} · {cfg.mouse.polling_hz} Hz",
                                "Recorded settings (verified measurement arrives in Milestone 2)")
        else:
            for c in (self.card_keyboard, self.card_sens, self.card_mouse):
                c.set("Not set", "Enter your current setup in Hardware & Settings.", "Setup needed", theme.WARN)

        if d.score_series:
            last = d.score_series[-1][1]
            self.card_score.set(f"{last:.1f}", f"Latest day's mean · {len(d.score_series)} days of data")
        else:
            self.card_score.set("—", "No scored trials yet. Scoring is built in Milestone 2.", "No data", theme.NEUTRAL)
        self.card_best_kb.set("—", d.best_keyboard, "Not determined", theme.NEUTRAL)
        self.card_best_sens.set("—", d.best_sensitivity, "Not determined", theme.NEUTRAL)

        ev = d.current_evidence
        if ev:
            self.card_evidence.set(EVIDENCE_TEXT[ev.level], ev.message)
            self.card_evidence.value.setStyleSheet(f"color: {theme.EVIDENCE_COLORS[ev.level]};")
        else:
            self.card_evidence.set("—", "No current configuration")
        active = f" · session #{d.active_session['id']} active" if d.active_session else ""
        self.card_totals.set(_plural(d.n_trials, "trial"), f"{_plural(d.n_sessions, 'session')} · {_plural(d.n_configs, 'configuration')}{active}")

        self.chart_score.show_series([("overall", _day_index(d.score_series), [v for _, v in d.score_series],
                                       theme.ACCENT)])
        self.chart_activity.show_series([("trials", _day_index(d.activity_series),
                                          [v for _, v in d.activity_series], theme.GOOD)])

        rows = []
        for r in d.config_rows:
            role = "Current" if r["is_current"] else "Saved"
            rows.append((r["name"], r["summary"], role, r["evidence"].message))
        fill_table(self.cfg_table, rows)

        total = sum(v for k, v in d.stage_counts.items() if k != "unassigned")
        for s, lb in self.stage_labels.items():
            n = d.stage_counts.get(s, 0)
            lb.setText(f"{n} session{'s' if n != 1 else ''}")
        self.stage_note.setText("No staged sessions yet. The guided stage workflow arrives with the Optimizer "
                                "(Milestone 5)." if total == 0 else "")

        fill_table(self.hist_table, [
            (s["id"], short_time(s["started_at"]), s["status"] + (" ⚑" if s["flagged_invalid"] else ""),
             s["stage"], s["config_name"], s["n_trials"], s["n_strafes"], s["self_rating"] or "")
            for s in d.recent_sessions
        ])


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _day_index(series) -> list[float]:
    """Days since the first data point (x-axis for time charts)."""
    if not series:
        return []
    first = date.fromisoformat(series[0][0])
    return [(date.fromisoformat(day) - first).days for day, _ in series]
