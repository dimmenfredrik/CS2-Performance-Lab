"""The on-screen overlay.

An ordinary desktop window that Windows draws above other windows: frameless,
transparent, always on top, click-through, and never takes keyboard focus. It
is not injected into CS2 and knows nothing about the game.

Limit: Windows does not let any window draw over a game in exclusive
"Fullscreen". The overlay shows over "Fullscreen Windowed" and "Windowed".

It repaints only when something changes (a key state or a new result), so it
costs nothing while idle.
"""
from __future__ import annotations

import sys
from typing import Optional

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPen
from PySide6.QtWidgets import QWidget

from feedback.settings import MODE_EXPANDED, FeedbackSettings
from interface import theme
from monitoring.classify import EARLY, IGNORED, LATE, PERFECT, GroupStats

# Layout in "base units": 1 unit = 1 pixel on a 1080-pixel-high screen at scale 1.0.
BASE_W, BASE_H_MIN, BASE_H_EXP = 310, 84, 190
STRETCH_FACTOR = 0.75  # 4:3 shown on 16:9 is stretched by 4/3 horizontally; draw at 3/4 width to cancel it
FLASH_MS = 700

CLASS_COLOR = {PERFECT: theme.GOOD, LATE: theme.BAD, EARLY: theme.WARN, IGNORED: theme.NEUTRAL}
CLASS_WORD = {PERFECT: "PERFECT", LATE: "LATE", EARLY: "EARLY", IGNORED: "—"}


def overlay_geometry(screen: tuple[int, int, int, int], s: FeedbackSettings) -> tuple[int, int, int, int, float]:
    """Screen rect (x, y, w, h) + settings → overlay rect (x, y, w, h) and the unit size in pixels.

    Everything is proportional to the screen, so switching between 1280×960 and 1024×768
    keeps the overlay in the same place and at the same relative size.
    """
    sx, sy, sw, sh = screen
    unit = sh / 1080.0 * s.scale
    w = BASE_W * unit * (STRETCH_FACTOR if s.compensate_stretch else 1.0)
    h = (BASE_H_EXP if s.mode == MODE_EXPANDED else BASE_H_MIN) * unit
    w, h = min(w, sw), min(h, sh)
    x = min(max(sx + s.x * sw - w / 2, sx), sx + sw - w)
    y = min(max(sy + s.y * sh - h / 2, sy), sy + sh - h)
    return round(x), round(y), max(1, round(w)), max(1, round(h)), unit


class OverlayWindow(QWidget):
    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
                         | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.NoFocus)
        self.settings = FeedbackSettings()
        self.unit = 1.0
        self.monitoring = False
        self.keys = {"A": False, "D": False}
        self.latest: Optional[tuple[str, str, int]] = None  # (class, direction, offset_us)
        self.stats: Optional[dict[str, GroupStats]] = None
        self._flash = False
        self._flash_timer = QTimer(self)
        self._flash_timer.setSingleShot(True)
        self._flash_timer.timeout.connect(self._end_flash)
        self._top_timer = QTimer(self)  # re-assert "always on top" now and then; games can reshuffle windows
        self._top_timer.setInterval(3000)
        self._top_timer.timeout.connect(self._stay_on_top)
        app = QGuiApplication.instance()
        app.primaryScreenChanged.connect(self._watch_screen)
        app.screenAdded.connect(lambda _s: self.reposition())
        app.screenRemoved.connect(lambda _s: self.reposition())
        self._watched = None
        self._watch_screen()

    # ---- placement -------------------------------------------------------
    def _watch_screen(self, *_args) -> None:
        screen = QGuiApplication.primaryScreen()
        if self._watched is not None:
            try:
                self._watched.geometryChanged.disconnect(self.reposition)
            except (RuntimeError, TypeError):
                pass
        self._watched = screen
        if screen is not None:
            screen.geometryChanged.connect(self.reposition)  # fires when the resolution changes
        self.reposition()

    def reposition(self, *_args) -> None:
        screen = QGuiApplication.primaryScreen()
        if screen is None:
            return
        g = screen.geometry()
        x, y, w, h, self.unit = overlay_geometry((g.x(), g.y(), g.width(), g.height()), self.settings)
        self.setGeometry(x, y, w, h)
        self.update()

    def apply_settings(self, s: FeedbackSettings) -> None:
        self.settings = s
        self.setWindowOpacity(s.opacity)
        self.reposition()
        if s.overlay_enabled:
            self.show()
            self._top_timer.start()
            self._stay_on_top()
        else:
            self._top_timer.stop()
            self.hide()

    def _stay_on_top(self) -> None:
        if sys.platform != "win32" or not self.isVisible():
            return
        try:  # pragma: no cover - Windows only
            import ctypes
            HWND_TOPMOST, FLAGS = -1, 0x0001 | 0x0002 | 0x0010  # NOSIZE | NOMOVE | NOACTIVATE
            ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(int(self.winId())), ctypes.c_void_p(HWND_TOPMOST),
                                              0, 0, 0, 0, FLAGS)
        except Exception:
            pass

    # ---- data ------------------------------------------------------------
    def set_monitoring(self, on: bool) -> None:
        self.monitoring = on
        if not on:
            self.keys = {"A": False, "D": False}
        self.update()

    def set_key(self, code: str, down: bool) -> None:
        if code in self.keys:
            self.keys[code] = down
            self.update()

    def set_latest(self, cls: str, direction: str, offset_us: int, flash: bool = True) -> None:
        self.latest = (cls, direction, offset_us)
        if flash:
            self._flash = True
            self._flash_timer.start(FLASH_MS)
        self.update()

    def set_stats(self, stats: Optional[dict[str, GroupStats]]) -> None:
        self.stats = stats
        if self.settings.mode == MODE_EXPANDED:
            self.update()

    def _end_flash(self) -> None:
        self._flash = False
        self.update()

    # ---- painting --------------------------------------------------------
    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        sx = self.unit * (STRETCH_FACTOR if self.settings.compensate_stretch else 1.0)
        p.scale(sx, self.unit)  # from here on, draw in base units
        expanded = self.settings.mode == MODE_EXPANDED
        height = BASE_H_EXP if expanded else BASE_H_MIN

        cls = self.latest[0] if (self.latest and self.monitoring) else None
        color = QColor(CLASS_COLOR[cls]) if cls else QColor(theme.NEUTRAL)

        # panel, tinted with the result colour for a moment after each strafe
        bg = QColor(17, 19, 18, 225)
        if self._flash and cls:
            bg = QColor(int(17 + color.red() * 0.28), int(19 + color.green() * 0.28), int(18 + color.blue() * 0.28), 235)
        p.setPen(QPen(color if cls else QColor(theme.BORDER), 2))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(1, 1, BASE_W - 2, height - 2), 14, 14)   # v1.07: soft corners like the app
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(QRectF(1, 1, 12, height - 2), 7, 7)  # colour bar on the left edge

        # A / D key states
        for i, key in enumerate(("A", "D")):
            rect = QRectF(24 + i * 44, 20, 38, 44)
            down = self.keys[key]
            p.setPen(QPen(QColor(theme.GOOD if down else theme.BORDER), 1.5))
            p.setBrush(QColor(theme.GOOD) if down else QColor(theme.SURFACE_2))
            p.drawRoundedRect(rect, 7, 7)
            p.setPen(QColor(theme.BG) if down else QColor(theme.TEXT_DIM))
            p.setFont(self._font(18, True))
            p.drawText(rect, Qt.AlignCenter, key)

        # latest result
        text_rect = QRectF(120, 10, BASE_W - 128, 42)
        detail_rect = QRectF(120, 50, BASE_W - 128, 24)
        if not self.monitoring:
            p.setPen(QColor(theme.TEXT_DIM))
            p.setFont(self._font(15, True))
            p.drawText(QRectF(120, 10, BASE_W - 128, 64), Qt.AlignVCenter | Qt.AlignLeft, "MONITORING OFF")
        elif self.latest is None:
            p.setPen(QColor(theme.TEXT_DIM))
            p.setFont(self._font(15, True))
            p.drawText(QRectF(120, 10, BASE_W - 128, 64), Qt.AlignVCenter | Qt.AlignLeft, "READY")
        else:
            cls, direction, offset = self.latest
            p.setPen(color)
            p.setFont(self._font(26, True))
            p.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, CLASS_WORD[cls])
            p.setPen(QColor(theme.TEXT))
            p.setFont(self._font(13, False))
            kind = "overlap" if offset < 0 else "gap"
            arrow = "A→D" if direction == "AD" else "D→A"
            p.drawText(detail_rect, Qt.AlignVCenter | Qt.AlignLeft, f"{abs(offset) / 1000:.1f} ms {kind} · {arrow}")

        if expanded:
            p.setPen(QPen(QColor(theme.BORDER), 1))
            p.drawLine(24, 88, BASE_W - 12, 88)
            p.setFont(self._font(12, False))
            for i, line in enumerate(self._stat_lines()):
                p.setPen(QColor(theme.TEXT if i == 0 else theme.TEXT_DIM))
                p.drawText(QRectF(24, 94 + i * 22, BASE_W - 34, 22), Qt.AlignVCenter | Qt.AlignLeft, line)
        p.end()

    def _stat_lines(self) -> list[str]:
        s = self.stats
        if not s or s["all"].n == 0:
            return ["No strafes in this session yet"]

        def pct(g: GroupStats) -> str:
            return f"P {g.pct_perfect:.0f}%  E {g.pct_early:.0f}%  L {g.pct_late:.0f}%"

        def ms(v) -> str:
            return "—" if v is None else f"{v:.1f} ms"

        a = s["all"]
        lines = [f"{a.n} strafes   {pct(a)}", f"avg overlap {ms(a.mean_overlap_ms)}   avg gap {ms(a.mean_gap_ms)}"]
        for key, name in (("AD", "A→D"), ("DA", "D→A")):
            g = s[key]
            lines.append(f"{name}  ({g.n})   {pct(g)}" if g.n else f"{name}  (0)")
        return lines

    @staticmethod
    def _font(px: int, bold: bool) -> QFont:
        f = QFont("Segoe UI")
        f.setPixelSize(px)
        f.setBold(bold)
        return f
