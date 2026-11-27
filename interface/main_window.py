"""Main window (v1.07): one top bar (brand, six tabs, live A/D state, Start monitoring, manual session ▾),
and the page underneath. The session menu ▾ also shows the open session and holds Quit (v1.07.1: no footer)."""
from __future__ import annotations

import logging

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QSizePolicy
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox,
                               QPushButton, QSpinBox, QStackedWidget, QSystemTrayIcon, QToolButton, QVBoxLayout,
                               QWidget, QWidgetAction)

from core.version import VERSION
from feedback.controller import FeedbackController
from interface import ds, theme
from interface.analytics import AnalyticsPage
from interface.dashboard import DashboardPage
from interface.hardware_settings import HardwareSettingsPage
from interface.movement_lab import MovementLabPage
from interface.aim_lab import AimLabPage
from interface.optimizer import OptimizerPage
from interface.tray import Tray, make_icon
from monitoring.service import MonitorService
from services.context import AppContext
from services.session_service import SessionError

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
    NAV = [("dashboard", "Dashboard"), ("movement", "Movement"), ("aim", "Aim Lab"),
           ("analytics", "Analytics"), ("optimizer", "Optimizer"), ("hardware", "Hardware")]
    # Manual session types (a fallback: while CS2 runs, sessions open and label themselves).
    SESSION_TYPES = [("drill", "Drill"), ("baseline", "Baseline"), ("deathmatch", "Deathmatch"), ("warmup", "Warmup")]

    def __init__(self, ctx: AppContext, monitor: MonitorService, feedback: FeedbackController = None,
                 recovered_sessions: int = 0, automation=None):
        super().__init__()
        self.ctx = ctx
        self.monitor = monitor
        self.feedback = feedback or FeedbackController(ctx, monitor)
        self._automation = automation
        self._quitting = False
        self._tray_hint_shown = False
        self.setWindowIcon(make_icon(theme.ACCENT))
        self.setWindowTitle(f"CS2 Performance Lab v{VERSION}")
        self.resize(1360, 880)
        self.setMinimumSize(1100, 700)

        root = QWidget()
        root.setObjectName("Root")
        v = QVBoxLayout(root)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)

        self.stack = QStackedWidget()
        self.pages = {
            "dashboard": DashboardPage(ctx, automation), "movement": MovementLabPage(ctx, monitor, self.feedback),
            "aim": AimLabPage(ctx), "analytics": AnalyticsPage(ctx, monitor), "optimizer": OptimizerPage(ctx, monitor),
            "hardware": HardwareSettingsPage(ctx, self.feedback),
        }
        for key, _ in self.NAV:
            self.stack.addWidget(self.pages[key])
        v.addWidget(self._build_top_bar())
        v.addWidget(self.stack, 1)
        self.setCentralWidget(root)

        self.nav_group.idClicked.connect(self._go)
        self.pages["hardware"].config_changed.connect(self.refresh_all)
        self.nav_buttons["dashboard"].setChecked(True)
        self._go(0)
        self.statusBar().hide()  # the database location is shown in Hardware & Settings
        self._refresh_session_bar()
        monitor.state_changed.connect(self._refresh_session_bar)
        monitor.key_state.connect(self._on_key)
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
        key = self.NAV[index][0]
        btn = self.nav_buttons.get(key)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)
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
            "• your CS2 sensitivity (use 'Detect from CS2 config' or type it)\n"
            "• your mouse settings (800 DPI, polling rate, …)\n"
            "• your keyboard's actuation / Rapid Trigger values for W, A, S, D as shown in its configuration "
            "software\n\n"
            "Then press 'Save as current configuration'.")
        self.go_to("hardware")
        self.pages["hardware"].set_editing(True)

    # ---- top bar: brand, one row of tabs, live state, monitoring, manual session ----------------------
    def _build_top_bar(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        bar.setFixedHeight(56)
        h = QHBoxLayout(bar)
        h.setContentsMargins(ds.S5, 0, ds.S5, 0)
        h.setSpacing(ds.S1)
        h.addWidget(ds.LogoMark())
        h.addSpacing(ds.S2)
        h.addWidget(ds.t("Performance Lab", ds.BODY, ds.T1, 700))
        h.addSpacing(ds.S4)
        self.nav_group = QButtonGroup(self)
        self.nav_buttons = {}
        for i, (key, text) in enumerate(self.NAV):
            b = QPushButton(text)
            b.setObjectName("TopTab")
            b.setProperty("domain", key)
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setIcon(ds.qicon(key, ds.T3, 16, checked_color=ds.T1))
            b.setIconSize(QSize(16, 16))
            b.setFixedHeight(56)
            bold = theme.font(10, 600)
            bold.setPixelSize(14)
            # width from the bold (checked) label + 16 px icon + gap + 12 px padding each side, so nothing clips
            b.setMinimumWidth(QFontMetrics(bold).horizontalAdvance(text) + 16 + 8 + 24 + 2)
            self.nav_group.addButton(b, i)
            self.nav_buttons[key] = b
            h.addWidget(b)
        h.addStretch(1)

        self.live_pill = QFrame()
        self.live_pill.setObjectName("LivePill")
        self.live_pill.setFixedHeight(28)
        pl = QHBoxLayout(self.live_pill)
        pl.setContentsMargins(10, 0, 12, 0)
        pl.setSpacing(ds.S2)
        self.live_dot = ds.Dot(ds.FAINT, 7)
        self.live_text = ds.t("Live A/D off", ds.MICRO + 1, ds.T3, 500)
        self.live_keys = {k: ds.t(k, ds.MICRO + 1, ds.FAINT, 700, mono=True) for k in "AD"}
        pl.addWidget(self.live_dot)
        pl.addWidget(self.live_text)
        for lb in self.live_keys.values():
            lb.hide()
            pl.addWidget(lb)
        self.live_pill.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)   # never clipped by the tabs
        h.addWidget(self.live_pill)
        h.addSpacing(ds.S2)

        self.monitor_btn = QPushButton("Start monitoring")
        self.monitor_btn.setObjectName("Monitor")
        self.monitor_btn.setFixedHeight(32)
        self.monitor_btn.setIconSize(QSize(16, 16))
        self.monitor_btn.setCursor(Qt.PointingHandCursor)
        self.monitor_btn.clicked.connect(self._toggle_monitoring)
        h.addWidget(self.monitor_btn)
        h.addSpacing(ds.S1)

        self.override_btn = QPushButton()
        self.override_btn.setObjectName("IconSquare")
        self.override_btn.setFixedSize(32, 32)
        self.override_btn.setIcon(ds.qicon("manual", ds.T2, 16))
        self.override_btn.setIconSize(QSize(16, 16))
        self.override_btn.setCursor(Qt.PointingHandCursor)
        self.override_btn.setToolTip("Session ▾ — the open session, starting or ending one by hand, and Quit. While CS2 is running, "
                                     "sessions open and label themselves (warmup, deathmatch, match, map).")
        self._build_manual_menu()
        self.override_btn.clicked.connect(lambda: self.manual_menu.show_below(self.override_btn))
        h.addWidget(self.override_btn)
        return bar

    def _build_manual_menu(self) -> None:
        menu = ds.AnchoredPopup(self, width=320)
        # the open session (it opens and labels itself while CS2 runs); the top bar's live pill shows the state
        self.session_dot = ds.Dot(ds.FAINT, 6)
        self.session_label = ds.t("", ds.MICRO + 1, ds.T2, wrap=True)
        menu.body.addLayout(ds.box("h", ds.S2, (0, 0, 0, 0), (self.session_dot, 0), (self.session_label, 1)))
        menu.body.addWidget(ds.hline())
        menu.body.addWidget(ds.micro("Manual session"))
        menu.body.addWidget(ds.t("Only when CS2 isn't running, or for a specific label.", ds.MICRO + 1, ds.T3,
                                 wrap=True))
        self.stage_combo = QComboBox()   # session type for a manually started session
        for key, text in self.SESSION_TYPES:
            self.stage_combo.addItem(text, key)
        self.stage_combo.setToolTip("Type for a session you start by hand.")
        menu.body.addWidget(self.stage_combo)
        buttons = QHBoxLayout()
        buttons.setSpacing(ds.S2)
        self.start_btn = QPushButton("Start session")
        self.start_btn.setObjectName("Primary")
        self.start_btn.clicked.connect(menu.close)
        self.start_btn.clicked.connect(self._start_session)
        self.end_btn = QPushButton("End session")
        self.end_btn.clicked.connect(menu.close)
        self.end_btn.clicked.connect(self._end_session)
        buttons.addWidget(self.start_btn, 1)
        buttons.addWidget(self.end_btn, 1)
        menu.body.addLayout(buttons)
        menu.body.addWidget(ds.hline())
        quit_btn = QPushButton(f"Quit CS2 Performance Lab  ·  v{VERSION}")
        quit_btn.setObjectName("Link")
        ds.style_text(quit_btn, ds.MICRO + 1, ds.T3, 600)
        quit_btn.setCursor(Qt.PointingHandCursor)
        quit_btn.setToolTip("Stop monitoring and close the app completely (the window's X only hides it to the tray)")
        quit_btn.clicked.connect(menu.close)
        quit_btn.clicked.connect(self.quit_app)
        menu.body.addWidget(quit_btn)
        self.manual_menu = menu

    def _on_key(self, code: str, down: bool) -> None:
        lb = self.live_keys.get(code)
        if lb is not None:
            ds.style_text(lb, ds.MICRO + 1, ds.MINT if down else ds.T3, 700, mono=True)

    def _toggle_monitoring(self) -> None:
        if self.monitor.monitoring:
            self.monitor.stop()
        else:
            self.monitor.start()
        self._refresh_session_bar()

    def _open_tune(self) -> None:
        from interface.movement_lab import _GearDialog
        _GearDialog(self.monitor, self).exec()

    def _refresh_session_bar(self) -> None:
        active = self.ctx.sessions.active_session()
        if active:
            cfg = self.ctx.configs.get(active["config_id"])
            kind = (active.get("context") or "session").replace("_", " ").title()
            where = f" on {active['map_name']}" if active.get("map_name") else ""
            how = "automatic" if active["auto_created"] else "started by hand"
            self.session_label.setText(f"Session #{active['id']} · {kind}{where} · {how} · {cfg.config.label}")
        else:
            self.session_label.setText("No open session · one opens automatically when you play")
        self.session_dot.set_color(ds.MINT if active else ds.FAINT)
        available = self.monitor.available()
        rec = self.monitor.monitoring
        self.monitor_btn.setText("Stop monitoring" if rec else "Start monitoring")
        self.monitor_btn.setIcon(ds.qicon("stop" if rec else "play", ds.T1, 16))
        self.monitor_btn.setProperty("recording", "true" if rec else "false")
        self.monitor_btn.style().unpolish(self.monitor_btn)
        self.monitor_btn.style().polish(self.monitor_btn)
        self.monitor_btn.setEnabled(available or rec)
        if rec:
            text = "Live A/D"
        elif available:
            text = "Live A/D off · armed for CS2" if self._automation is not None else "Live A/D off"
        else:
            text = "Key capture needs Windows"
        self.live_text.setText(text)
        ds.style_text(self.live_text, ds.MICRO + 1, ds.T2 if rec else ds.T3, 500)
        self.live_text.setMinimumWidth(QFontMetrics(ds.qfont(ds.MICRO + 1, 500)).horizontalAdvance(text) + 6)
        self.live_dot.set_color(ds.MINT if rec else ds.FAINT)
        for lb in self.live_keys.values():
            lb.setVisible(rec)
            if not rec:
                ds.style_text(lb, ds.MICRO + 1, ds.T3, 700, mono=True)
        self.live_pill.setProperty("live", "true" if rec else "false")
        self.live_pill.style().unpolish(self.live_pill)
        self.live_pill.style().polish(self.live_pill)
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
            self.ctx.sessions.start(current, context=self.stage_combo.currentData())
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
                                      f"{state} Open it from the tray icon. To close it completely, use Quit in the session menu (top right) or in the tray menu.",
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
