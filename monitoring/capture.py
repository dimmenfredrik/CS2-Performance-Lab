"""Starts/stops the capture process and relays its messages.

`on_message` is called from a background reader thread with the tuples
described in capture_win.py, plus ("stopped",) when the process has ended.
"""
from __future__ import annotations

import logging
import multiprocessing
import sys
import threading
from typing import Callable, Optional

log = logging.getLogger(__name__)


def capture_available() -> bool:
    return sys.platform == "win32"


class CaptureProcess:
    def __init__(self, on_message: Callable[[tuple], None]):
        self._on_message = on_message
        self._proc: Optional[multiprocessing.Process] = None
        self._stop = None
        self._reader: Optional[threading.Thread] = None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.is_alive()

    def start(self) -> None:
        if self.running:
            return
        from monitoring import capture_win
        ctx = multiprocessing.get_context("spawn")
        parent_conn, child_conn = ctx.Pipe(duplex=False)
        self._stop = ctx.Event()
        self._proc = ctx.Process(target=capture_win.run, args=(child_conn, self._stop),
                                 name="cs2lab-capture", daemon=True)
        self._proc.start()
        child_conn.close()
        self._reader = threading.Thread(target=self._read, args=(parent_conn,), name="capture-reader", daemon=True)
        self._reader.start()
        log.info("Capture process started (pid %s)", self._proc.pid)

    def _read(self, conn) -> None:
        try:
            while True:
                self._on_message(conn.recv())
        except (EOFError, OSError):
            pass
        finally:
            self._on_message(("stopped",))

    def stop(self) -> None:
        if self._proc is None:
            return
        self._stop.set()
        self._proc.join(timeout=2.0)
        if self._proc.is_alive():
            log.warning("Capture process did not stop in time; terminating it")
            self._proc.terminate()
            self._proc.join(timeout=1.0)
        self._proc = None
        log.info("Capture process stopped")
