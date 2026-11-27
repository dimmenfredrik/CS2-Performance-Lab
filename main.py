"""CS2 Performance Lab — entry point.

    python main.py
"""
from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from core.logging_setup import setup_logging  # noqa: E402
from core.settings import app_settings  # noqa: E402

log = logging.getLogger("cs2lab")

INSTANCE_KEY = "CS2PerformanceLab-single-instance"


def _activate_running_instance() -> bool:
    """If another copy is already running, ask it to show its window and return True."""
    from PySide6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(INSTANCE_KEY)
    if not sock.waitForConnected(500):
        return False
    sock.write(b"show")
    sock.flush()
    sock.waitForBytesWritten(500)
    sock.disconnectFromServer()
    return True


def _listen_for_second_launch(window):
    """Bring this window forward whenever another launch is attempted."""
    from PySide6.QtNetwork import QLocalServer
    server = QLocalServer(window)
    QLocalServer.removeServer(INSTANCE_KEY)  # clears a stale name left by a crash
    if not server.listen(INSTANCE_KEY):
        log.warning("Single-instance listener failed: %s", server.errorString())
        return None

    def _on_connection():
        conn = server.nextPendingConnection()
        if conn is not None:
            conn.disconnected.connect(conn.deleteLater)
        window.show_from_tray()

    server.newConnection.connect(_on_connection)
    return server


def main() -> int:
    setup_logging()
    from core.version import VERSION

    log.info("Starting CS2 Performance Lab v%s", VERSION)

    from PySide6.QtWidgets import QApplication, QMessageBox

    from interface.main_window import MainWindow
    from interface import theme
    from services.context import AppContext

    app = QApplication(sys.argv)
    app.setApplicationName("CS2 Performance Lab")
    app.setStyle("Fusion")
    theme.load_fonts()                 # bundled Inter + JetBrains Mono; Satoshi is used if installed
    app.setFont(theme.font(10))
    app.setStyleSheet(theme.STYLESHEET)

    # Only one copy may run: two copies would write to the same database.
    if _activate_running_instance():
        log.info("Another copy is already running; brought its window forward and exiting")
        return 0

    try:
        ctx = AppContext.open()
        settings = app_settings()["backups"]
        if settings["backup_on_startup"]:
            ctx.db.backup_if_due(settings["min_hours_between_startup_backups"], keep_last=settings["keep_last"])
        recovered = ctx.sessions.recover_interrupted()
    except Exception as e:
        log.exception("Startup failed")
        QMessageBox.critical(None, "CS2 Performance Lab — startup failed",
                             f"{e}\n\nSee the log in the data folder for details. No data has been modified.")
        return 1

    from monitoring.service import MonitorService

    app.setQuitOnLastWindowClosed(False)  # closing the window hides it to the tray; monitoring continues
    monitor = MonitorService(ctx)

    # CS2 opens -> monitoring starts; Valve Game State Integration labels sessions and pauses recording
    # while not alive and playing; the Warmup Gate stores itself. Passive only (see services/automation.py).
    from services.automation import Automation
    automation = Automation(ctx, monitor)
    window = MainWindow(ctx, monitor, recovered_sessions=recovered,
                        automation=automation)  # also creates the overlay controller
    if window.tray is None:
        app.setQuitOnLastWindowClosed(True)  # no system tray on this system → closing the window quits
    window._instance_server = _listen_for_second_launch(window)  # kept alive with the window
    window.show()
    automation.start()
    code = app.exec()
    automation.stop()
    monitor.stop()
    ctx.close()
    log.info("Exited with code %s", code)
    return code


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()  # the key-capture process is started with multiprocessing
    sys.exit(main())
