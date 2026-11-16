"""Analytics page — Milestone 1 scope: session history, flagging and export.
Charts per metric and configuration comparison arrive once trials exist (Milestones 2–5)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QInputDialog, QMessageBox, QPushButton

from interface.widgets.common import Card, Page, fill_table, label, make_table, short_time
from services.context import AppContext
from services.export_service import export_all


class AnalyticsPage(Page):
    def __init__(self, ctx: AppContext):
        super().__init__("Analytics", "Every session and trial is stored permanently. Sessions you don't trust "
                                      "(distracted, unwell, hardware issue) can be flagged — they're excluded from "
                                      "analysis but never deleted.")
        self.ctx = ctx

        card = Card()
        card.body.addWidget(label("Session history", "SectionTitle"))
        self.table = make_table(["#", "Started", "Ended", "Status", "Stage", "Configuration", "Trials",
                                 "Strafes", "Rating", "Flag", "Notes"])
        self.table.setMinimumHeight(320)
        card.body.addWidget(self.table)
        row = QHBoxLayout()
        self.flag_btn = QPushButton("Flag as invalid…")
        self.flag_btn.clicked.connect(self._flag)
        self.unflag_btn = QPushButton("Remove flag")
        self.unflag_btn.clicked.connect(self._unflag)
        row.addWidget(self.flag_btn)
        row.addWidget(self.unflag_btn)
        row.addStretch(1)
        card.body.addLayout(row)
        self.add(card)

        exp = Card()
        exp.body.addWidget(label("Export", "SectionTitle"))
        exp.body.addWidget(label("Exports configurations, configuration history, sessions, trials, strafe measurements and every "
                                 "measurement (with its source: hardware / game telemetry / estimated / manual).",
                                 "Dim", wrap=True))
        r2 = QHBoxLayout()
        for fmt in ("csv", "json"):
            b = QPushButton(f"Export all to {fmt.upper()}")
            b.clicked.connect(lambda _=False, f=fmt: self._export(f))
            r2.addWidget(b)
        r2.addStretch(1)
        exp.body.addLayout(r2)
        self.export_status = label("", "Dim", wrap=True)
        exp.body.addWidget(self.export_status)
        self.add(exp)

        pending = Card()
        pending.body.addWidget(label("Charts and comparisons", "SectionTitle"))
        pending.body.addWidget(label(
            "Not built yet. Sensitivity-vs-accuracy, actuation-vs-counterstrafe, variation across sessions and "
            "multi-configuration comparison need recorded trials, which the test modules produce from Milestone 2 "
            "onward. They will be added here then — with confidence intervals, not just averages.", "Dim", wrap=True))
        self.add(pending)
        self.refresh()

    def refresh(self) -> None:
        sessions = self.ctx.sessions.list_sessions()
        fill_table(self.table, [
            (s["id"], short_time(s["started_at"]), short_time(s["ended_at"]), s["status"], s["stage"],
             s["config_name"], s["n_trials"], s["n_strafes"], s["self_rating"] or "",
             f"⚑ {s['flag_reason']}" if s["flagged_invalid"] else "", s["notes"])
            for s in sessions
        ], user_data=[s["id"] for s in sessions])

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
