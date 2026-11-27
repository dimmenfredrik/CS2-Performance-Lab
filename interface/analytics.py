"""Analytics (v1.07): setups side by side as hardware profile cards, the weekly trend, and the session log.

Each profile card shows what was recorded on that setup (every strafe, flagged sessions left out) and its
pass / fail minimums for comparison (drill trials, sessions, days — services/evidence.py). A difference
between two setups is only described; it is held back as a comparison until both meet the minimums, and
no setup is ever called better.
"""
from __future__ import annotations

import datetime as dt
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QFrame, QHBoxLayout, QInputDialog, QMessageBox, QPushButton, QVBoxLayout

from core.settings import app_settings
from interface import ds
from interface.ds import BODY, DUSK_TEXT, MICRO, MINT, S1, S2, S3, S4, SAFFRON, T1, T2, T3
from interface.setup_text import key_line
from interface.widgets.common import Collapsible, Page, fill_table, make_table, short_time
from interface.widgets.instruments import Line, Meter
from services.context import AppContext
from services.export_service import export_all


def _span(first: Optional[str], last: Optional[str]) -> str:
    if not first:
        return "no strafes yet"
    a = dt.datetime.fromisoformat(first).astimezone()
    b = dt.datetime.fromisoformat(last).astimezone()
    return f"{a:%d %b}" if a.date() == b.date() else f"{a:%d %b} – {b:%d %b}"


class ProfileCard(QFrame):
    """One setup as a hardware profile: keycap, spec line, the within-tolerance hero, the two medians,
    and the pass / fail minimum-sample meters."""

    def __init__(self):
        super().__init__()
        self.setObjectName("SoftCard")
        o = QVBoxLayout(self)
        o.setContentsMargins(0, 0, 0, 0)
        o.setSpacing(0)
        self.head = ds.VerdictCard(T3, "", soft=True)   # use only its status capsule and right note
        head = self.head.head
        head.setParent(self)
        self.head.right.setParent(self)
        top = QHBoxLayout()
        top.setContentsMargins(S4, S4 - 4, S4, 0)
        top.setSpacing(S2)
        top.addWidget(head)
        top.addStretch(1)
        top.addWidget(self.head.right)
        o.addLayout(top)
        self.hdot, self.htitle, self.hright = self.head.dot, self.head.title, self.head.right
        body = QHBoxLayout()
        body.setContentsMargins(S4, S4, S4, S3)
        body.setSpacing(S4)
        self.keycap = ds.Keycap("D", "", None, 56)
        body.addWidget(self.keycap, 0, Qt.AlignTop)
        spec = QVBoxLayout()
        spec.setSpacing(2)
        self.name = ds.t("", BODY, T1, 600)
        self.cur = ds.t("current", MICRO, DUSK_TEXT, 700)
        spec.addLayout(ds.box("h", S2, (0, 0, 0, 0), self.name, self.cur, "stretch"))
        self.spec = ds.t("", MICRO + 1, T3, mono=True)
        spec.addWidget(self.spec)
        spec.addSpacing(S2)
        self.within = ds.t("—", 34, T1, 800)
        self.within_lbl = ds.t("within ±2 ms", BODY, T3)
        spec.addLayout(ds.box("h", S2, (0, 0, 0, 0), self.within, self.within_lbl, "stretch"))
        self.medians = ds.t("", MICRO + 1, T2, mono=True)
        spec.addWidget(self.medians)
        body.addLayout(spec, 1)
        o.addLayout(body)
        self.mins = ds.DTile(pad=(S3, 10, S3, 10), spacing=S2)
        self.mins.setObjectName("SoftTile")      # 10 px, 8 px inside the 18 px card
        self.mins.body.addWidget(ds.micro("Minimum sample · from your settings"))
        self.rows = {}
        for key, title in (("trials", "Drill trials"), ("sessions", "Sessions with trials"), ("days", "Days with trials")):
            mark = ds.t("", BODY - 1, T3, 700)
            mark.setFixedWidth(14)
            val = ds.t("", BODY - 1, T3, 600, mono=True)
            meter = Meter(h=20)
            lbl = ds.t(title, BODY - 1, T2)
            lbl.setFixedWidth(150)
            val.setFixedWidth(64)
            val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            # one line per minimum: mark, name, the meter, the count (instrument row, no stacked label)
            self.mins.body.addLayout(ds.box("h", S2, (0, 0, 0, 0), mark, lbl, (meter, 1), val))
            self.rows[key] = (mark, val, meter)
        lay = QVBoxLayout()
        lay.setContentsMargins(S2, 0, S2, S2)
        lay.addWidget(self.mins)
        o.addLayout(lay)

    def display(self, label: str, config, timing, evidence, current: bool, tol_ms: float) -> None:
        from services.evidence import ELIGIBLE, UNTESTED
        m = app_settings()["evidence"]
        need = {"trials": m["min_trials_tested"], "sessions": m["min_sessions_tested"], "days": m["min_days_tested"]}
        have = {"trials": evidence.n_trials, "sessions": evidence.n_sessions, "days": evidence.n_days}
        ok_all = evidence.level == ELIGIBLE
        col = MINT if ok_all else (SAFFRON if evidence.level != UNTESTED else T3)
        word = "Eligible to compare" if ok_all else ("Not tested yet" if evidence.level == UNTESTED
                                                      else "Not yet eligible")
        self.head.set_status(col, word, _span(timing.first, timing.last))
        d = config.keyboard.keys["D"]
        self.keycap.set_state(sub=f"{d.actuation_mm:.2f}")
        self.name.setText(label)
        self.cur.setVisible(current)
        self.spec.setText(f"D {key_line(d, arrows=False)} · sens {config.cs2.sensitivity:g}")
        self.within.setText("—" if timing.pct_within is None else f"{timing.pct_within:.0f} %")
        self.within_lbl.setText(f"within ±{tol_ms:g} ms")
        self.medians.setText(f"A → D {ds.signed(timing.median_ad_ms)} · D → A {ds.signed(timing.median_da_ms)} ms "
                             f"median · {ds.thin(timing.n_strafes)} strafes, {timing.n_sessions} "
                             f"session{'' if timing.n_sessions == 1 else 's'}")
        ticks = {"trials": 10, "sessions": 1, "days": 1}
        for key, (mark, val, meter) in self.rows.items():
            ok = have[key] >= need[key]
            mark.setText("✓" if ok else "✕")
            ds.style_text(mark, BODY - 1, MINT if ok else ds.TOMATO, 700)
            val.setText(f"{have[key]} / {need[key]}")
            ds.style_text(val, BODY - 1, T1 if ok else T3, 600, mono=True)
            meter.set_values(have[key], need[key], max(need[key] * 1.35, have[key]), ticks=ticks[key])


class AnalyticsPage(Page):
    def __init__(self, ctx: AppContext, monitor=None):
        super().__init__("Analytics", help_text=(
            "Setups side by side, and every session. Sessions you don't trust (distracted, unwell, hardware issue) "
            "can be flagged: they're left out of analysis but never deleted."))
        self.ctx = ctx
        self.monitor = monitor
        self.add_header(ds.Chip("Setup comparison · every strafe, flagged sessions left out", "analytics"))
        self.compare = ds.AnimatedCombo()
        self.compare.setObjectName("SessionPicker")   # capsule picker that unfolds from its edge
        self.compare.setToolTip("The setup shown next to your current one.")
        self.compare.currentIndexChanged.connect(lambda _i: self._refresh_compare())
        self.add_header(ds.host(ds.box("h", S2, (0, 0, 0, 0), ds.micro("Compare with"), self.compare)))

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(S3)
        self.card_a, self.card_b = ProfileCard(), ProfileCard()
        row.addWidget(self.card_a, 1)
        row.addWidget(self.card_b, 1)
        self.cards_host = ds.host(row)
        self.add(self.cards_host)
        self.diff = ds.DTile(pad=(S3, 10, S3, 10))
        self.diff_val = ds.t("", BODY - 1, T2, mono=True)
        self.diff_note = ds.t("", BODY - 1, T3, wrap=True)
        self.diff.body.addLayout(ds.box("h", S3, (0, 0, 0, 0), ds.micro("Difference"), self.diff_val, "stretch"))
        self.diff.body.addWidget(self.diff_note)
        self.add(self.diff)
        self.empty = ds.t("No strafes recorded yet. Setups appear here once you've played on them.", BODY, T3, wrap=True)
        self.add(self.empty)

        self.add_space(S3)
        head, self.week_note = ds.section_head("Within tolerance per week · every strafe", "shaded = weeks on the "
                                               "current setup")
        self.add_layout(head)
        wc = ds.DCard(pad=S3, spacing=S2)
        self.weekly = Line(T2, h=100)
        wc.body.addWidget(self.weekly)
        self.add(wc)

        self.add_space(S3)
        # the full log folds away (like the Movement Lab's breakdowns); its header carries the count
        self.log_disc = ds.Disclosure("Session log", "")
        self.add(self.log_disc)
        card = ds.DCard(pad=S3, spacing=S2)
        card.body.addWidget(ds.t("Flag a session you don't trust: it's left out of analysis, never deleted.",
                                 MICRO + 1, T3))
        self.table = make_table(["Started", "Ended", "Type", "Map", "Configuration", "Strafes", "Status",
                                 "Rating", "Flag", "Notes"])
        self.table.setMinimumHeight(320)
        card.body.addWidget(self.table)
        row = QHBoxLayout()
        row.setSpacing(S2)
        self.flag_btn = ds.QuietButton("rule", "Flag as invalid…", self._flag)
        self.unflag_btn = ds.QuietButton("check", "Remove flag", self._unflag)
        row.addWidget(self.flag_btn)
        row.addWidget(self.unflag_btn)
        row.addStretch(1)
        exp = ds.host(ds.box("h", S2, (0, 0, 0, 0), ds.QuietButton("export", "Export CSV", lambda: self._export("csv")),
                             ds.QuietButton("export", "Export JSON", lambda: self._export("json"))))
        row.addWidget(exp)
        card.body.addLayout(row)
        self.log_disc.body.addWidget(card)
        # soft grouped style (as on the Movement Lab and Aim Lab)
        ds.soften(self.diff, wc, card, self.flag_btn, self.unflag_btn, *exp.findChildren(QPushButton))
        self.diff.setObjectName("SoftCard")
        self.diff.style().unpolish(self.diff)
        self.diff.style().polish(self.diff)
        self.export_status = ds.t("", MICRO + 1, T3, wrap=True)
        self.export_status.setToolTip("Exports configurations, configuration history, sessions, trials, strafe "
                                      "measurements and every measurement, each with its source.")
        self.log_disc.body.addWidget(self.export_status)
        self.refresh()

    def _classifier(self):
        if self.monitor is not None:
            return self.monitor.classifier
        from monitoring.store import StrafeStore
        return StrafeStore(self.ctx.db).classifier()

    def refresh(self) -> None:
        self._fill_compare()
        self._refresh_compare()
        self._refresh_weekly()
        sessions = self.ctx.sessions.list_sessions()
        from interface.dashboard import CONTEXT_LABELS
        # strafes counted the same way as everywhere else (slower than the cut-off left out)
        cutoff = self._classifier().cutoff_us
        counted = {r["session_id"]: r["n"] for r in self.ctx.db.query(
            "SELECT session_id, COUNT(*) AS n FROM strafe_events WHERE ABS(offset_us) <= ? GROUP BY session_id",
            (cutoff,))}
        self.table.setHorizontalHeaderLabels(["STARTED", "ENDED", "TYPE", "MAP", "CONFIGURATION", "STRAFES COUNTED",
                                              "STATUS", "RATING", "FLAG", "NOTES"])
        fill_table(self.table, [
            (short_time(s["started_at"]), short_time(s["ended_at"]),
             CONTEXT_LABELS.get(s.get("context"), s.get("context") or "—"), s.get("map_name") or "—",
             s["config_label"], ds.thin(counted.get(s["id"], 0)), s["status"], s["self_rating"] or "",
             f"⚑ {s['flag_reason']}" if s["flagged_invalid"] else "", s["notes"])
            for s in sessions
        ], user_data=[s["id"] for s in sessions])
        from PySide6.QtWidgets import QHeaderView
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        widths = {0: 140, 1: 140, 2: 96, 3: 110, 5: 130, 6: 100, 7: 64, 8: 110, 9: 120}
        for col in range(self.table.columnCount()):
            if col == 4:
                hh.setSectionResizeMode(col, QHeaderView.Stretch)     # the setup name takes the spare width
            else:
                hh.setSectionResizeMode(col, QHeaderView.Fixed)
                self.table.setColumnWidth(col, widths[col])
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.table.setWordWrap(False)          # one line per session; long text elides (full text in the tooltip)
        self.table.setTextElideMode(Qt.ElideRight)
        flagged = sum(1 for s in sessions if s["flagged_invalid"])
        self.log_disc.set_summary(f"{len(sessions)} sessions" + (f" · {flagged} flagged" if flagged else "")
                                  + " · flag, export")

    # ---- setup comparison -------------------------------------------------------
    def _fill_compare(self) -> None:
        from services.setup_compare import configs_with_strafes
        current = self.ctx.configs.current_id()
        previous = self.compare.currentData()
        ids = [c for c in configs_with_strafes(self.ctx.db) if c != current]
        labels = self.ctx.configs.labels()
        self.compare.blockSignals(True)
        self.compare.clear()
        for cid in ids:
            self.compare.addItem(labels.get(cid, f"Setup {cid}"), cid)
        idx = self.compare.findData(previous) if previous is not None else -1
        self.compare.setCurrentIndex(idx if idx >= 0 else 0)
        self.compare.blockSignals(False)
        self.compare.setEnabled(bool(ids))

    def _refresh_compare(self) -> None:
        from services.evidence import ELIGIBLE, evidence_for
        from services.setup_compare import setup_timing
        current = self.ctx.configs.current()
        other_id = self.compare.currentData()
        cls = self._classifier()
        tol = cls.tolerance_us / 1000
        labels = self.ctx.configs.labels()
        show = current is not None
        self.cards_host.setVisible(show)
        self.diff.setVisible(show)
        self.empty.setVisible(not show)
        if not show:
            return
        ta = setup_timing(self.ctx.db, current.id, cls)
        ea = evidence_for(self.ctx.db, current.id)
        self.card_a.display(labels.get(current.id, current.config.label), current.config, ta, ea, True, tol)
        self.card_b.setVisible(other_id is not None)
        if other_id is None:
            self.diff_val.setText("")
            self.diff_note.setText("Only one setup has strafes so far; a second card appears once another setup "
                                   "has been played.")
            return
        other = self.ctx.configs.get(other_id)
        tb = setup_timing(self.ctx.db, other_id, cls)
        eb = evidence_for(self.ctx.db, other_id)
        self.card_b.display(labels.get(other_id, other.config.label), other.config, tb, eb, False, tol)
        if ta.pct_within is None or tb.pct_within is None:
            self.diff_val.setText("—")
        else:
            d = round(ta.pct_within - tb.pct_within)
            self.diff_val.setText(("±0" if d == 0 else f"{d:+d}".replace("-", "−")) +
                                  f" pts within ±{tol:g} ms, current vs this one")
        missing = []
        m = app_settings()["evidence"]
        for ev, name in ((ea, "the current setup"), (eb, "this setup")):
            if ev.level != ELIGIBLE:
                need = [f"{m['min_trials_tested'] - ev.n_trials} more drill trials"] if ev.n_trials < m["min_trials_tested"] else []
                if ev.n_sessions < m["min_sessions_tested"]:
                    need.append(f"{m['min_sessions_tested'] - ev.n_sessions} more session"
                                f"{'s' if m['min_sessions_tested'] - ev.n_sessions != 1 else ''}")
                if ev.n_days < m["min_days_tested"]:
                    need.append(f"{m['min_days_tested'] - ev.n_days} more day"
                                f"{'s' if m['min_days_tested'] - ev.n_days != 1 else ''}")
                missing.append(f"{name} needs " + ", ".join(need))
        if missing:
            self.diff_note.setText("Held back as a comparison: " + "; ".join(missing) + ". Different maps, modes and "
                                   "days sit behind these numbers, so the difference is a description, not a result.")
        else:
            self.diff_note.setText("Both setups meet the minimums, so they may be compared — still a description: no "
                                   "setup is called better until the statistical comparison exists.")

    def _refresh_weekly(self) -> None:
        from services.setup_compare import weekly_within
        cls = self._classifier()
        weeks = weekly_within(self.ctx.db, cls)
        current = self.ctx.configs.current_id()
        shade = next((i for i, w in enumerate(weeks) if current in w["config_ids"]), None)
        self.weekly.set_data([w["pct"] for w in weeks], [w["week"] for w in weeks], shade, " %")
        self.week_note.setText("shaded = weeks with the current setup" if shade is not None else "")

    # ---- session log ----------------------------------------------------------------
    def _selected(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(self, "Select a session", "Select a session first.")
            return None
        return self.table.item(rows[0].row(), 0).data(Qt.UserRole)

    def _flag(self) -> None:
        sid = self._selected()
        if sid is None:
            return
        reason, ok = QInputDialog.getText(self, "Flag session", "Reason (required):")
        if ok and reason.strip():
            self.ctx.sessions.flag_session(sid, reason.strip())
            self.refresh()

    def _unflag(self) -> None:
        sid = self._selected()
        if sid is not None:
            self.ctx.sessions.unflag_session(sid)
            self.refresh()

    def _export(self, fmt: str) -> None:
        try:
            paths = export_all(self.ctx.db, fmt)
            self.export_status.setText(f"Exported {len(paths)} file(s) to {paths[0].parent}")
        except Exception as e:
            QMessageBox.critical(self, "Export failed", str(e))
