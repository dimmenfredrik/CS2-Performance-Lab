"""Leetify connection (Steam64 ID + API key), shown in Hardware & Settings."""
from __future__ import annotations

from PySide6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton

from interface import theme
from interface.widgets.common import Card, header_row, label
from services.context import AppContext


class LeetifyConnectionCard(Card):
    def __init__(self, ctx: AppContext):
        super().__init__()
        self.ctx = ctx
        self.body.addLayout(header_row("Leetify connection", help_text=(
            "Used by Aim Lab to fetch your recent matches (read-only). The key is stored only in this app's "
            "local database. Matches sync on start-up and every 30 minutes.")))
        form = QFormLayout()
        form.setVerticalSpacing(6)
        self.steam_id = QLineEdit()
        self.steam_id.setPlaceholderText("76561198…")
        self.steam_id.setMaxLength(20)
        self.steam_id.setMinimumWidth(260)
        steam_link = QLabel('<a href="https://steamid.io/" style="color:#7FA3DE; text-decoration:none;">'
                            "Find your Steam64 ID ↗</a>")
        steam_link.setOpenExternalLinks(True)
        row1 = QHBoxLayout()
        row1.addWidget(self.steam_id)
        row1.addWidget(steam_link)
        row1.addStretch(1)
        form.addRow("Steam64 ID", row1)
        self.api_key = QLineEdit()
        self.api_key.setPlaceholderText("Your Leetify API key")
        self.api_key.setEchoMode(QLineEdit.Password)
        self.api_key.setMinimumWidth(260)
        key_link = QLabel('<a href="https://leetify.com/app/developer" style="color:#7FA3DE; text-decoration:none;">'
                          "Get an API key ↗</a>")
        key_link.setOpenExternalLinks(True)
        row2 = QHBoxLayout()
        row2.addWidget(self.api_key)
        row2.addWidget(key_link)
        row2.addStretch(1)
        form.addRow("API key", row2)
        self.body.addLayout(form)
        btns = QHBoxLayout()
        self.save_btn = QPushButton("Save")
        self.save_btn.clicked.connect(self.save)
        self.status = label("", "Caption")
        btns.addWidget(self.save_btn)
        btns.addWidget(self.status, 1)
        self.body.addLayout(btns)
        self.refresh()

    def refresh(self) -> None:
        from services import leetify_service
        cfg = leetify_service.load_config(self.ctx.db)
        if cfg and not self.steam_id.text().strip():
            self.steam_id.setText(cfg.steam_id)
        if cfg and not self.api_key.text().strip():
            self.api_key.setText(cfg.api_key)
        if cfg and not self.status.text():
            self.status.setText("Connected")
            self.status.setStyleSheet(f"color: {theme.GOOD};")

    def save(self) -> None:
        steam_id, api_key = self.steam_id.text().strip(), self.api_key.text().strip()
        if not steam_id or not api_key:
            QMessageBox.warning(self, "Missing fields", "Enter both a Steam64 ID and an API key.")
            return
        from services import leetify_service
        try:
            leetify_service.save_config(self.ctx.db, leetify_service.LeetifyConfig(steam_id=steam_id, api_key=api_key))
            self.status.setText("Saved. Aim Lab syncs within 30 minutes, or press Sync now there.")
            self.status.setStyleSheet(f"color: {theme.GOOD};")
        except Exception as exc:
            self.status.setText(f"Error: {exc}")
            self.status.setStyleSheet(f"color: {theme.BAD};")
