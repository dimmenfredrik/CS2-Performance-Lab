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


def main() -> int:
    setup_logging()
    from core.version import VERSION

    log.info("Starting CS2 Performance Lab v%s", VERSION)

    from PySide6.QtWidgets import QApplication, QMessageBox

    from interface.main_window import MainWindow
    from interface.theme import STYLESHEET
    from services.context import AppContext

    app = QApplication(sys.argv)
    app.setApplicationName("CS2 Performance Lab")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLESHEET)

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
    window = MainWindow(ctx, monitor, recovered_sessions=recovered)  # also creates the overlay controller
    if window.tray is None:
        app.setQuitOnLastWindowClosed(True)  # no system tray on this system → closing the window quits
    window.show()
    code = app.exec()
    monitor.stop()
    ctx.close()
    log.info("Exited with code %s", code)
    return code


if __name__ == "__main__":
    import multiprocessing

    multiprocessing.freeze_support()  # the key-capture process is started with multiprocessing
    sys.exit(main())
