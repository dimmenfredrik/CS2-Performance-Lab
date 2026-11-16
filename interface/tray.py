"""System tray icon: keeps the app (and monitoring) alive when the main window is closed."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QMenu, QSystemTrayIcon

from interface import theme
from monitoring.service import MonitorService


def make_icon(color: str) -> QIcon:
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setBrush(QColor(theme.SURFACE))
    p.setPen(Qt.NoPen)
    p.drawRoundedRect(2, 2, 60, 60, 14, 14)
    p.setBrush(QColor(color))
    p.drawEllipse(18, 18, 28, 28)
    p.end()
    return QIcon(pm)


class Tray(QSystemTrayIcon):
    def __init__(self, window, monitor: MonitorService, feedback):
        super().__init__(make_icon(theme.NEUTRAL), window)
        self.window = window
        self.monitor = monitor
        self.feedback = feedback
        menu = QMenu()
        self.open_action = QAction("Open CS2 Performance Lab", menu)
        self.open_action.triggered.connect(window.show_from_tray)
        self.toggle_action = QAction("Start monitoring", menu)
        self.toggle_action.triggered.connect(self._toggle)
        self.overlay_action = QAction("Show overlay", menu)
        self.overlay_action.triggered.connect(feedback.toggle_overlay)
        feedback.settings_changed.connect(self.refresh)
        self.quit_action = QAction("Quit", menu)
        self.quit_action.triggered.connect(window.quit_app)
        menu.addAction(self.open_action)
        menu.addAction(self.toggle_action)
        menu.addAction(self.overlay_action)
        menu.addSeparator()
        menu.addAction(self.quit_action)
        self._menu = menu
        self.setContextMenu(menu)
        self.activated.connect(self._activated)
        monitor.state_changed.connect(self.refresh)
        self.refresh()

    def _activated(self, reason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.window.show_from_tray()

    def _toggle(self) -> None:
        if self.monitor.monitoring:
            self.monitor.stop()
            return
        try:
            self.monitor.start()
        except RuntimeError as e:
            self.showMessage("CS2 Performance Lab", str(e), QSystemTrayIcon.Warning)

    def refresh(self) -> None:
        on = self.monitor.monitoring
        self.setIcon(make_icon(theme.GOOD if on else theme.NEUTRAL))
        self.setToolTip("CS2 Performance Lab — monitoring " + ("ON" if on else "off"))
        self.toggle_action.setText("Stop monitoring" if on else "Start monitoring")
        self.toggle_action.setEnabled(self.monitor.available())
        self.overlay_action.setText("Hide overlay" if self.feedback.settings.overlay_enabled else "Show overlay")
