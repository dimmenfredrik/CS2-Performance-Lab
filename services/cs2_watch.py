"""Notices when CS2 starts and stops, by looking at the list of running process NAMES.

Anti-cheat guardrail (non-negotiable):
  * Only the Windows process list is read (CreateToolhelp32Snapshot / Process32*W),
    which returns names and ids. CS2 is never opened: no OpenProcess, no handles,
    no memory access, nothing sent to it.
  * Polling every few seconds costs a fraction of a millisecond.
"""
from __future__ import annotations

import logging
import sys
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

log = logging.getLogger(__name__)

CS2_PROCESS_NAME = "cs2.exe"
POLL_INTERVAL_MS = 3000


def process_names() -> set[str]:  # pragma: no cover - Windows only, exercised on the user's PC
    """Lower-case names of all running processes. Empty set off Windows or on error."""
    if sys.platform != "win32":
        return set()
    import ctypes
    from ctypes import wintypes

    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD),
                    ("szExeFile", wintypes.WCHAR * 260)]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return set()
    names: set[str] = set()
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            names.add(entry.szExeFile.lower())
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    return names


def cs2_running() -> bool:
    return CS2_PROCESS_NAME in process_names()


class Cs2Watcher(QObject):
    """Emits started / stopped when CS2 appears in or leaves the process list."""

    started = Signal()
    stopped = Signal()

    def __init__(self, probe: Optional[Callable[[], bool]] = None, interval_ms: int = POLL_INTERVAL_MS, parent=None):
        super().__init__(parent)
        self._probe = probe or cs2_running
        self.running = False
        self._timer = QTimer(self)
        self._timer.setInterval(interval_ms)
        self._timer.timeout.connect(self.poll)

    def start(self) -> None:
        self._timer.start()
        self.poll()

    def stop(self) -> None:
        self._timer.stop()

    def poll(self) -> None:
        try:
            now = bool(self._probe())
        except Exception:
            log.exception("Checking for CS2 failed")
            return
        if now == self.running:
            return
        self.running = now
        log.info("CS2 %s", "started" if now else "closed")
        (self.started if now else self.stopped).emit()
