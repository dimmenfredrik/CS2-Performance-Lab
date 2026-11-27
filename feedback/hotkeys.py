"""Global hotkeys through Windows' official RegisterHotKey (not a keyboard hook).

Windows delivers a WM_HOTKEY message to this app when the combination is
pressed. While registered, the combination is NOT passed on to other programs,
so pick one you don't use in CS2.
"""
from __future__ import annotations

import logging
import sys
from typing import Callable, Optional

from PySide6.QtCore import QAbstractNativeEventFilter, QCoreApplication

log = logging.getLogger(__name__)

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x1, 0x2, 0x4, 0x8, 0x4000
WM_HOTKEY = 0x0312
_MODS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "meta": MOD_WIN, "win": MOD_WIN}


class HotkeyError(ValueError):
    pass


def parse(text: str) -> tuple[int, int]:
    """'Ctrl+Alt+F9' → (modifier flags, virtual-key code). Letters, digits and F1–F24 are supported."""
    parts = [p.strip() for p in text.split("+") if p.strip()]
    if not parts:
        raise HotkeyError("No key chosen")
    mods = 0
    for p in parts[:-1]:
        if p.lower() not in _MODS:
            raise HotkeyError(f"'{p}' is not a modifier (use Ctrl, Alt, Shift)")
        mods |= _MODS[p.lower()]
    key = parts[-1].upper()
    if len(key) == 1 and (key.isdigit() or "A" <= key <= "Z"):
        if not mods & (MOD_CONTROL | MOD_ALT | MOD_WIN):
            raise HotkeyError("Letters and digits need Ctrl or Alt, otherwise the key would stop working everywhere")
        vk = ord(key)
    elif key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    else:
        raise HotkeyError(f"'{parts[-1]}' is not supported (use a letter, a digit or F1–F24)")
    return mods, vk


class HotkeyManager(QAbstractNativeEventFilter):
    def __init__(self):
        super().__init__()
        self._callbacks: dict[int, Callable[[], None]] = {}
        self._user32 = None
        if sys.platform == "win32":
            import ctypes
            self._user32 = ctypes.WinDLL("user32", use_last_error=True)
            app = QCoreApplication.instance()
            if app is not None:
                app.installNativeEventFilter(self)

    @property
    def supported(self) -> bool:
        return self._user32 is not None

    def register(self, hotkey_id: int, text: str, callback: Callable[[], None]) -> Optional[str]:
        """Returns None on success, or a readable reason why it could not be registered."""
        self.unregister(hotkey_id)
        if not text.strip():
            return None  # no hotkey wanted
        try:
            mods, vk = parse(text)
        except HotkeyError as e:
            return str(e)
        if not self.supported:
            return "Hotkeys need Windows"
        if not self._user32.RegisterHotKey(None, hotkey_id, mods | MOD_NOREPEAT, vk):
            return f"Windows refused '{text}' (probably already used by another program)"
        self._callbacks[hotkey_id] = callback
        return None

    def unregister(self, hotkey_id: int) -> None:
        if hotkey_id in self._callbacks and self.supported:
            self._user32.UnregisterHotKey(None, hotkey_id)
        self._callbacks.pop(hotkey_id, None)

    def unregister_all(self) -> None:
        for hotkey_id in list(self._callbacks):
            self.unregister(hotkey_id)

    def nativeEventFilter(self, event_type, message):  # pragma: no cover - Windows only
        if bytes(event_type) == b"windows_generic_MSG":
            try:
                from ctypes import wintypes
                msg = wintypes.MSG.from_address(int(message))
                if msg.message == WM_HOTKEY:
                    cb = self._callbacks.get(int(msg.wParam))
                    if cb is not None:
                        cb()
                        return True, 0
            except Exception:
                log.exception("Hotkey handling failed")
        return False, 0
