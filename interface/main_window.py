"""Main window: sidebar navigation, session bar, page stack."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QHBoxLayout, QLineEdit, QMainWindow, QMessageBox, QPushButton, QSpinBox,
                               QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from core.version import VERSION
from feedback.controller import FeedbackController
from interface import theme
from interface.analytics import AnalyticsPage
from interface.dashboard import DashboardPage
from interface.hardware_settings import HardwareSettingsPage
from interface.movement_lab import MovementLabPage
from interface.planned_pages import AimLabPage, OptimizerPage
from interface.tray import Tray, make_icon
from interface.widgets.common import badge, drop_widget, label
from monitoring.service import MonitorService
from services.context import AppContext
from services.session_service import STAGES, SessionError

log = logging.getLogger(__name__)


class EndSessionDialog(QDialog):
    def __init__(self, parent, notes: str):
        super().__init__(parent)
        self.setWindowTitle("End session")
        form = QFormLayout(self)
        self.rating = QSpinBox()
        self.rating.setRange(0, 5)
        self.rating.setSpecialValueText("Skip")
        self.notes = QLineEdit(notes)
        form.addRow("How did you feel? (1 = poor, 5 = great)", self.rating)
        form.addRow("Notes", self.notes)
        btns = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        btns.accepted.connect(self.accept)
        btns.rejected.connect(self.reject)
        form.addRow(btns)


class MainWindow(QMainWindow):
    NAV = [("dashboard", "Dashboard"), ("movement", "Movement Lab"), ("aim", "Aim Lab"),
           ("analytics", "Analytics"), ("optimizer", "Optimizer"), ("hardware", "Hardware && Settings")]

    def __init__(self, ctx: AppContext, monitor: MonitorService, feedback: FeedbackController = None,
                 recovered_sessions: int = 0):
        super().__init__()
        self.ctx = ctx
        self.monitor = monitor
        self.feedback = feedback or FeedbackController(ctx, monitor)
        self._quitting = False
        self._tray_hint_shown = False
        self.setWindowIcon(make_icon(theme.ACCENT))
        self.setWindowTitle(f"CS2 Performance Lab v{VERSION}")
        self.resize(1360, 880)
        self.setMinimumSize(1100, 700)

        root = QWidget()
        h = QHBoxLayout(root)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)

        # sidebar
        side = QWidget()
        side.setObjectName("Sidebar")
        side.setFixedWidth(220)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 12)
        sv.setSpacing(2)
        sv.addWidget(label("CS2 Performance Lab", "AppTitle"))
        sv.addWidget(label("Personal settings optimisation", "AppSubtitle"))
        self.nav_group = QButtonGroup(self)
        self.nav_buttons = {}
        for i, (key, text) in enumerate(self.NAV):
            b = QPushButton(text)
            b.setObjectName("NavButton")
            b.setCheckable(True)
            self.nav_group.addButton(b, i)
            self.nav_buttons[key] = b
            sv.addWidget(b)
        sv.addStretch(1)
        sv.addWidget(label(f"v{VERSION} · Monitoring + overlay", "AppSubtitle"))
        h.addWidget(side)

        # content: session bar + pages
        content = QWidget()
        cv = QVBoxLayout(content)
        cv.setContentsMargins(0, 0, 0, 0)
        cv.setSpacing(0)
        cv.addWidget(self._build_session_bar())
        self.stack = QStackedWidget()
        self.pages = {
            "dashboard": DashboardPage(ctx), "movement": MovementLabPage(ctx, monitor, self.feedback), "aim": AimLabPage(ctx),
            "analytics": AnalyticsPage(ctx), "optimizer": OptimizerPage(ctx), "hardware": HardwareSettingsPage(ctx),
        }
        for key, _ in self.NAV:
            self.stack.addWidget(self.pages[key])
        cv.addWidget(self.stack, 1)
        h.addWidget(content, 1)
        self.setCentralWidget(root)

        self.nav_group.idClicked.connect(self._go)
        self.pages["hardware"].config_changed.connect(self.refresh_all)
        self.nav_buttons["dashboard"].setChecked(True)
        self.statusBar().showMessage(f"Data: {ctx.db.path}")
        self._refresh_session_bar()
        monitor.state_changed.connect(self._refresh_session_bar)
        self.tray = None
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray = Tray(self, monitor, self.feedback)
            self.tray.show()

        if recovered_sessions:
            QTimer.singleShot(300, lambda: QMessageBox.information(
                self, "Interrupted session recovered",
                f"{recovered_sessions} session(s) were still open when the app last closed. They are marked "
                "'interrupted'; their data is kept and can be flagged in Analytics if you don't trust it."))
        if ctx.configs.current() is None:
            QTimer.singleShot(400, self._first_run)

    # ---- navigation ------------------------------------------------------
    def _go(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        page = self.stack.currentWidget()
        try:
            page.refresh()
        except Exception:
            log.exception("Refreshing page failed")

    def go_to(self, key: str) -> None:
        idx = [k for k, _ in self.NAV].index(key)
        self.nav_buttons[key].setChecked(True)
        self._go(idx)

    def refresh_all(self) -> None:
        for p in self.pages.values():
            p.refresh()
        self._refresh_session_bar()

    def _first_run(self) -> None:
        QMessageBox.information(
            self, "Welcome",
            "First, record your current setup as the baseline configuration:\n\n"
            "• your CS2 sensitivity (use 'Detect from CS2 config files' or type it)\n"
            "• your mouse settings (800 DPI, polling rate, …)\n"
            "• your Wooting actuation / Rapid Trigger values for W, A, S, D as shown in Wootility\n\n"
            "Then press 'Save as current configuration'.")
        self.go_to("hardware")

    # ---- session bar ----------------------------------------------------
    def _build_session_bar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("SessionBar")
        hb = QHBoxLayout(bar)
        hb.setContentsMargins(20, 8, 20, 8)
        self.session_badge_slot = QHBoxLayout()
        hb.addLayout(self.session_badge_slot)
        self.session_label = label("", "Dim")
        hb.addWidget(self.session_label, 1)
        self.stage_combo = QComboBox()
        for s in STAGES:
            self.stage_combo.addItem(s.replace("_", " ").title(), s)
        hb.addWidget(label("Stage", "Dim"))
        hb.addWidget(self.stage_combo)
        self.start_btn = QPushButton("Start session")
        self.start_btn.setObjectName("Primary")
        self.start_btn.clicked.connect(self._start_session)
        self.end_btn = QPushButton("End session")
        self.end_btn.clicked.connect(self._end_session)
        hb.addWidget(self.start_btn)
        hb.addWidget(self.end_btn)
        self._session_badge = None
        return bar

    def _refresh_session_bar(self) -> None:
        active = self.ctx.sessions.active_session()
        drop_widget(self._session_badge)
        if active:
            self._session_badge = badge(f"Session #{active['id']} active", theme.GOOD)
            cfg = self.ctx.configs.get(active["config_id"])
            kind = "Free monitoring (opened automatically)" if active["auto_created"] else f"Stage: {active['stage']}"
            self.session_label.setText(f"  {kind} · Configuration: {cfg.name}")
        else:
            self._session_badge = badge("No active session", theme.NEUTRAL)
            self.session_label.setText("  Strafe monitoring records into the active session, or opens one itself.")
        self.session_badge_slot.addWidget(self._session_badge)
        self.start_btn.setEnabled(active is None)
        self.stage_combo.setEnabled(active is None)
        self.end_btn.setEnabled(active is not None)

    def _start_session(self) -> None:
        current = self.ctx.configs.current_id()
        if current is None:
            QMessageBox.warning(self, "No configuration", "Save your current configuration in Hardware & Settings first.")
            self.go_to("hardware")
            return
        try:
            self.ctx.sessions.start(current, stage=self.stage_combo.currentData())
        except SessionError as e:
            QMessageBox.warning(self, "Cannot start session", str(e))
        self.monitor.session_changed()
        self.refresh_all()

    def _end_session(self) -> None:
        active = self.ctx.sessions.active_session()
        if not active:
            return
        dlg = EndSessionDialog(self, active["notes"])
        if dlg.exec() != QDialog.Accepted:
            return
        self.monitor.session_changed()  # writes pending strafes first; the next strafe opens a new session
        self.ctx.sessions.end(active["id"], self_rating=dlg.rating.value() or None, notes=dlg.notes.text())
        self.refresh_all()

    # ---- window / tray / quit ----------------------------------------------
    def show_from_tray(self) -> None:
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()
        self.refresh_all()

    def closeEvent(self, event) -> None:
        """Closing the window hides it; monitoring keeps running. Quit is in the tray menu."""
        if self.tray is not None and not self._quitting:
            event.ignore()
            self.hide()
            if not self._tray_hint_shown:
                self._tray_hint_shown = True
                state = "Monitoring is still running." if self.monitor.monitoring else "Monitoring is off."
                self.tray.showMessage("CS2 Performance Lab is still running",
                                      f"{state} Right-click the tray icon to open the app or quit.",
                                      QSystemTrayIcon.Information, 6000)
            return
        if not self._quitting and not self._shutdown():
            event.ignore()
            return
        event.accept()

    def quit_app(self) -> None:
        if self._shutdown():
            QApplication.instance().quit()

    def _shutdown(self) -> bool:
        """Stop monitoring and settle the active session. Returns False if the user cancelled."""
        self.monitor.stop()  # writes pending strafes and ends an automatically opened session
        active = self.ctx.sessions.active_session()
        if active:
            ans = QMessageBox.question(
                self, "Session active",
                "A session is still active. End it now (marked completed)?\n\n"
                "Choose No to leave it open — it will be marked 'interrupted' next start.",
                QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
            if ans == QMessageBox.Cancel:
                return False
            if ans == QMessageBox.Yes:
                self.ctx.sessions.end(active["id"])
        self._quitting = True
        self.feedback.shutdown()
        if self.tray is not None:
            self.tray.hide()
        return True
