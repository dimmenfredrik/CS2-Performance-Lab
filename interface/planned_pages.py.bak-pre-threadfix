"""Aim Lab and Optimizer pages.

AimLabPage is a real page as of v1.04 — it handles Leetify setup and shows
recent match data. The Optimizer page is still a placeholder.
"""
from __future__ import annotations

import json
import threading
from typing import Optional

from PySide6.QtCore import Qt, QTimer, Signal, QObject
from PySide6.QtWidgets import (
    QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QSizePolicy, QTableWidget, QTableWidgetItem, QHeaderView, QVBoxLayout, QWidget,
)

from interface import theme
from interface.widgets.common import Card, Page, StatCard, badge, fill_table, label, make_table, row_of
from services.context import AppContext
from services.session_service import STAGES


def status_card(milestone: str, items: list[str]) -> Card:
    card = Card()
    top = QHBoxLayout()
    top.addWidget(label("Module status", "SectionTitle"))
    top.addStretch(1)
    top.addWidget(badge(f"Not built yet · {milestone}", theme.WARN))
    card.body.addLayout(top)
    for it in items:
        card.body.addWidget(label("•  " + it, "Dim", wrap=True))
    return card


# ── Leetify sync signals (thread-safe) ───────────────────────────────────────

class _SyncSignals(QObject):
    done = Signal(dict)


# ── Aim Lab ──────────────────────────────────────────────────────────────────

class AimLabPage(Page):
    """Leetify integration: setup, recent match list, aim rating history."""

    def __init__(self, ctx: AppContext):
        super().__init__("Aim Lab",
                         "Links your Leetify data to your hardware settings. "
                         "Shows how your aim rating moves as your config changes.")
        self.ctx = ctx
        self._syncing = False
        self._signals = _SyncSignals()
        self._signals.done.connect(self._on_sync_done)
        self._build()
        self.refresh()

    def _build(self) -> None:
        # ── Leetify setup card ──
        setup_card = Card()
        setup_card.body.addWidget(label("Leetify connection", "SectionTitle"))
        setup_card.body.addWidget(label(
            "Enter your Steam64 ID and a Leetify API key. "
            "Get your API key at leetify.com/app/developer.",
            "Dim", wrap=True))

        form = QFormLayout()
        form.setVerticalSpacing(4)

        self._steam_id = QLineEdit()
        self._steam_id.setPlaceholderText("76561198…")
        self._steam_id.setMaxLength(20)
        form.addRow("Steam64 ID:", self._steam_id)
        steam_link = QLabel(
            '<a href="https://steamid.io/" style="color:#4cc2ff; font-size:8.5pt; text-decoration:none;">'
            "Find your Steam64 ID ↗</a>"
        )
        steam_link.setOpenExternalLinks(True)
        form.addRow("", steam_link)

        self._api_key = QLineEdit()
        self._api_key.setPlaceholderText("Your Leetify API key")
        self._api_key.setEchoMode(QLineEdit.Password)
        form.addRow("API key:", self._api_key)
        api_link = QLabel(
            '<a href="https://leetify.com/app/developer" style="color:#4cc2ff; font-size:8.5pt; text-decoration:none;">'
            "Get your API key at leetify.com/app/developer ↗</a>"
        )
        api_link.setOpenExternalLinks(True)
        form.addRow("", api_link)

        setup_card.body.addLayout(form)

        btn_row = QHBoxLayout()
        self._save_btn = QPushButton("Save")
        self._save_btn.clicked.connect(self._save_config)
        btn_row.addWidget(self._save_btn)
        self._sync_btn = QPushButton("Sync now")
        self._sync_btn.clicked.connect(self._sync)
        btn_row.addWidget(self._sync_btn)
        self._status_lbl = label("", "Dim", wrap=True)
        btn_row.addWidget(self._status_lbl, 1)
        setup_card.body.addLayout(btn_row)
        self.add(setup_card)

        # ── Recent matches ──
        matches_card = Card()
        matches_card.body.addWidget(label("Recent matches", "SectionTitle"))
        self._no_data_lbl = label(
            "No Leetify data yet. Save your credentials above and hit Sync.", "Dim", wrap=True)
        matches_card.body.addWidget(self._no_data_lbl)
        self._matches_table = make_table(
            ["Date", "Map", "Aim rating", "Leetify rating", "Lab session"],
        )
        self._matches_table.setVisible(False)
        self._matches_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        matches_card.body.addWidget(self._matches_table)
        self.add(matches_card)

        # ── Coming later ──
        self.add(status_card("v1.05", [
            "Aim rating sparkline over time, overlaid with config change markers.",
            "Before/after comparison when you change a hardware setting.",
            "Combined view: keyboard timing + aim rating in the same chart.",
        ]))

    def refresh(self) -> None:
        # Load saved credentials
        try:
            from services import leetify_service
            cfg = leetify_service.load_config(self.ctx.db)
            if cfg:
                self._steam_id.setText(cfg.steam_id)
                self._api_key.setText(cfg.api_key)
        except Exception:
            pass
        self._refresh_matches()

    def _save_config(self) -> None:
        steam_id = self._steam_id.text().strip()
        api_key = self._api_key.text().strip()
        if not steam_id or not api_key:
            QMessageBox.warning(self, "Missing fields", "Enter both a Steam64 ID and an API key.")
            return
        try:
            from services import leetify_service
            from services.leetify_service import LeetifyConfig
            leetify_service.save_config(self.ctx.db, LeetifyConfig(steam_id=steam_id, api_key=api_key))
            self._status_lbl.setText("Saved.")
            self._status_lbl.setStyleSheet(f"color: {theme.GOOD};")
        except Exception as exc:
            self._status_lbl.setText(f"Error: {exc}")
            self._status_lbl.setStyleSheet(f"color: {theme.BAD};")

    def _sync(self) -> None:
        if self._syncing:
            return
        steam_id = self._steam_id.text().strip()
        api_key = self._api_key.text().strip()
        if not steam_id or not api_key:
            QMessageBox.warning(self, "Not configured", "Save your Steam64 ID and API key first.")
            return
        self._syncing = True
        self._sync_btn.setEnabled(False)
        self._status_lbl.setText("Syncing…")
        self._status_lbl.setStyleSheet(f"color: {theme.TEXT_DIM};")

        from services.leetify_service import LeetifyConfig
        cfg = LeetifyConfig(steam_id=steam_id, api_key=api_key)
        db = self.ctx.db
        signals = self._signals

        def _work():
            from services import leetify_service
            result = leetify_service.sync(db, cfg)
            signals.done.emit(result)

        threading.Thread(target=_work, daemon=True).start()

    def _on_sync_done(self, result: dict) -> None:
        self._syncing = False
        self._sync_btn.setEnabled(True)
        if result.get("error"):
            self._status_lbl.setText(f"Error: {result['error']}")
            self._status_lbl.setStyleSheet(f"color: {theme.BAD};")
        else:
            msg = f"Done. {result['new']} new match(es)"
            if result["linked"]:
                msg += f", {result['linked']} linked to lab sessions"
            msg += "."
            self._status_lbl.setText(msg)
            self._status_lbl.setStyleSheet(f"color: {theme.GOOD};")
            self._refresh_matches()

    def _refresh_matches(self) -> None:
        try:
            from services import leetify_service
            matches = leetify_service.recent_matches(self.ctx.db, limit=20)
        except Exception:
            matches = []

        if not matches:
            self._no_data_lbl.setVisible(True)
            self._matches_table.setVisible(False)
            return

        import datetime
        rows = []
        for m in matches:
            ts = m.get("played_at") or 0
            date_str = datetime.datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d") if ts else "—"
            map_name = m.get("map_name") or "—"
            aim = f"{m['aim_rating']:.1f}" if m.get("aim_rating") is not None else "—"
            leet = f"{m['leetify_rating']:.1f}" if m.get("leetify_rating") is not None else "—"
            session = f"#{m['session_id']}" if m.get("session_id") else "—"
            rows.append((date_str, map_name, aim, leet, session))

        fill_table(self._matches_table, rows)
        self._no_data_lbl.setVisible(False)
        self._matches_table.setVisible(True)


class OptimizerPage(Page):
    LABELS = {
        "baseline": ("1 · Baseline", "Measure the current setup with enough repetitions for a reliable reference."),
        "keyboard": ("2 · Keyboard", "Sensitivity fixed. Actuation and Rapid Trigger configs tested in randomised, "
                                     "interleaved blocks."),
        "sensitivity": ("3 · Sensitivity", "Winning keyboard config fixed. Sensitivity search: coarse, then narrow."),
        "combined": ("4 · Combined", "Best keyboard + best sensitivity together; check the result matches expectations."),
        "long_term": ("5 · Long-term", "Repeat the leaders across several days to rule out good-day effects."),
    }

    def __init__(self, ctx: AppContext):
        super().__init__("Optimizer", "Staged, statistically controlled search. It will report 'no reliable "
                                      "difference' when the data can't separate configurations.")
        self.ctx = ctx
        self.stage_cards = {}
        for s in STAGES:
            if s == "unassigned":
                continue
            title, desc = self.LABELS[s]
            card = StatCard(title)
            card.detail.setText(desc)
            self.stage_cards[s] = (card, desc)
            self.add(card)
        self.add(status_card("Milestone 5", [
            "Randomised order, repeated baselines, warm-up and fatigue modelling, inconsistent-session detection.",
            "Confidence intervals across sessions; separate Movement and Aim scores with visible, configurable weights.",
            "Noise-aware Bayesian proposals for sensitivity; sequential elimination for the small set of keyboard configs.",
        ]))
        self.refresh()

    def refresh(self) -> None:
        counts = {r["stage"]: r["n"] for r in self.ctx.db.query("SELECT stage, COUNT(*) AS n FROM sessions GROUP BY stage")}
        for s, (card, desc) in self.stage_cards.items():
            n = counts.get(s, 0)
            card.set(f"{n} session{'s' if n != 1 else ''}", desc,
                     "Not started" if n == 0 else "In progress", theme.NEUTRAL if n == 0 else theme.ACCENT)
