"""Telemetry widgets (v1.05): folder-tab status cards, tiles, keycaps and small painted charts.

Everything is plain QSS + QPainter: no animations, no extra dependencies. All charts draw
only the numbers they are given; empty input draws an empty frame, never made-up data.
"""
from __future__ import annotations

from typing import Optional, Sequence

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from interface import theme as T


# ── small pieces ──────────────────────────────────────────────────────────────

def caps(text: str, name: str = "CardLabel") -> QLabel:
    lb = QLabel(text.upper())
    lb.setObjectName(name)
    return lb


def dot(color: str, size: int = 7) -> QLabel:
    d = QLabel()
    d.setFixedSize(size, size)
    d.setStyleSheet(f"background: {color}; border-radius: {size // 2}px;")
    return d


def chip(text: str, color: str, mono: bool = True) -> QLabel:
    """Small outlined tag, e.g. a delta like '−12 pts'."""
    lb = QLabel(text)
    lb.setFont(T.font(7.8, 600, mono=mono))
    lb.setStyleSheet(f"background: {T.rgba(color, 0.12)}; color: {color}; border: 1px solid {T.rgba(color, 0.38)};"
                     "border-radius: 5px; padding: 1px 7px;")
    lb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return lb


def set_chip(lb: QLabel, text: str, color: str) -> None:
    lb.setText(text)
    lb.setStyleSheet(f"background: {T.rgba(color, 0.12)}; color: {color}; border: 1px solid {T.rgba(color, 0.38)};"
                     "border-radius: 5px; padding: 1px 7px;")


def divider() -> QFrame:
    f = QFrame()
    f.setObjectName("Divider")
    f.setFixedHeight(1)
    return f


def legend_item(color: str, text: str, value: str = "") -> QWidget:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(6)
    h.addWidget(dot(color, 8))
    t = QLabel(text)
    t.setObjectName("Dim")
    t.setFont(T.font(8.6, 500))
    h.addWidget(t)
    if value:
        v = QLabel(value)
        v.setFont(T.font(8.6, 600, mono=True))
        v.setStyleSheet(f"color: {T.TEXT_2};")
        h.addWidget(v)
        w.value = v  # type: ignore[attr-defined]
    return w


class KVRow(QWidget):
    """'Label ........ value' row; `.value` is the value label (same API idea as StatCard)."""

    def __init__(self, key: str, value: str = "—"):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 2, 0, 2)
        k = QLabel(key)
        k.setObjectName("Dim")
        k.setFont(T.font(9, 400))
        h.addWidget(k)
        h.addStretch(1)
        self.value = QLabel(value)
        self.value.setObjectName("Mono")
        self.value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        h.addWidget(self.value)
        self.detail = QLabel("")   # kept for StatCard-style callers; shown as tooltip
        self.detail.hide()

    def set(self, value: str, detail: str = "", badge_text: str = "", badge_color: str = T.NEUTRAL) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.setToolTip(detail)
        self.value.setStyleSheet(f"color: {badge_color};" if badge_text else "")


# ── cards ─────────────────────────────────────────────────────────────────────

class Tile(QFrame):
    """Recessed inner tile."""

    def __init__(self, padding: int = 14):
        super().__init__()
        self.setObjectName("Tile")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding - 2, padding, padding)
        self.body.setSpacing(6)


class FolderCard(QFrame):
    """Card with a full-width coloured status strip across the top (the folder tab).

    `set_status(status, left, right)`: status is one of theme.STATUS keys
    (good / warn / bad / info / neutral). The body is `self.body` (a QVBoxLayout).
    """

    HEAD_H = 28

    def __init__(self, status: str = "info", left: str = "", right: str = "", padding: int = 20):
        super().__init__()
        self.setObjectName("Card")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self.head = QFrame()
        self.head.setObjectName("FolderHead")
        self.head.setFixedHeight(self.HEAD_H)
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(16, 0, 16, 0)
        hl.setSpacing(8)
        self.head_left = QLabel()
        self.head_left.setFont(T.font(7.8, 700, spacing=1.3))
        self.head_right = QLabel()
        self.head_right.setFont(T.font(8, 600, mono=True))
        hl.addWidget(self.head_left)
        hl.addStretch(1)
        self.head_slot = hl          # extra widgets (e.g. a '?' help icon) can be inserted here
        hl.addWidget(self.head_right)
        outer.addWidget(self.head)

        # The body is a plain layout on the card itself, so its widgets are children of the card.
        self.body = QVBoxLayout()
        self.body.setContentsMargins(padding, padding - 4, padding, padding)
        self.body.setSpacing(12)
        outer.addLayout(self.body, 1)
        self.head_status = ""
        self.set_status(status, left, right)

    def set_status(self, status: str, left: Optional[str] = None, right: Optional[str] = None) -> None:
        self.head_status = status
        color, ink = T.STATUS.get(status, T.ACCENT), T.ON_STATUS.get(status, T.TEXT)
        self.head.setStyleSheet(f"QFrame#FolderHead {{ background: {color}; border: none; "
                                "border-top-left-radius: 9px; border-top-right-radius: 9px; }"
                                f"QLabel {{ color: {ink}; background: transparent; }}")
        if left is not None:
            self.head_left.setText(left.upper())
        if right is not None:
            self.head_right.setText(right.upper())


# ── painted widgets ───────────────────────────────────────────────────────────

class RangeStrip(QWidget):
    """A track with your normal range shaded and today's value as a marker."""

    def __init__(self, height: int = 18):
        super().__init__()
        self.setFixedHeight(height)
        self.setMinimumWidth(80)
        self._data: Optional[tuple] = None

    def set_values(self, lo: float, hi: float, band: Optional[tuple[float, float]], value: Optional[float],
                   color: str) -> None:
        self._data = (lo, hi, band, value, color)
        self.update()

    def _x(self, v: float, lo: float, hi: float) -> float:
        v = min(max(v, lo), hi)
        return 6 + (v - lo) / ((hi - lo) or 1) * (self.width() - 12)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        cy = self.height() / 2
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(T.BORDER))
        p.drawRoundedRect(QRectF(6, cy - 2, self.width() - 12, 4), 2, 2)
        if self._data:
            lo, hi, band, value, color = self._data
            if band is not None:
                b0, b1 = self._x(band[0], lo, hi), self._x(band[1], lo, hi)
                c = QColor(T.GOOD)
                c.setAlphaF(0.38)
                p.setBrush(c)
                p.drawRoundedRect(QRectF(b0, cy - 3, max(b1 - b0, 4), 6), 3, 3)
            if value is not None:
                p.setBrush(QColor(color))
                p.setPen(QPen(QColor(T.TILE), 2))
                p.drawEllipse(QPointF(self._x(value, lo, hi), cy), 5.5, 5.5)
        p.end()


class ProportionBar(QWidget):
    """Late / perfect / early as one segmented bar (tomato / mint / saffron)."""

    def __init__(self, height: int = 10):
        super().__init__()
        self.setFixedHeight(height)
        self.parts: list[tuple[float, str]] = []

    def set_parts(self, late: Optional[float], perfect: Optional[float], early: Optional[float]) -> None:
        self.parts = [(late or 0.0, T.BAD), (perfect or 0.0, T.GOOD), (early or 0.0, T.WARN)]
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        total = sum(v for v, _ in self.parts)
        if total <= 0:
            p.setBrush(QColor(T.BORDER))
            p.drawRoundedRect(QRectF(0, 0, self.width(), self.height()), 2.5, 2.5)
            p.end()
            return
        shown = [(v, c) for v, c in self.parts if v > 0]
        gap = 3.0
        avail = self.width() - gap * (len(shown) - 1)
        x = 0.0
        for v, c in shown:
            seg = max(avail * v / total, 3.0)
            p.setBrush(QColor(c))
            p.drawRoundedRect(QRectF(x, 0, seg, self.height()), 2.5, 2.5)
            x += seg + gap
        p.end()


class Keycap(QWidget):
    """Wootility-style keycap: legend top-left, a small readout bottom-right, optional status outline.

    `down=True` draws it pressed (used for the live A/D indicators)."""

    def __init__(self, legend: str, sub: str = "", accent: Optional[str] = None, size: int = 56):
        super().__init__()
        self.legend, self.sub, self.accent, self.down = legend, sub, accent, False
        self.setFixedSize(size, size)

    def set_state(self, sub: Optional[str] = None, accent: Optional[str] = None, down: Optional[bool] = None):
        if sub is not None:
            self.sub = sub
        self.accent = accent
        if down is not None:
            self.down = down
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        edge = QColor(self.accent) if self.accent else QColor("#2E3431")
        if self.down:
            edge = QColor(T.GOOD)
        p.setPen(QPen(edge, 1.4))
        p.setBrush(QColor("#151817"))
        p.drawRoundedRect(r, 8, 8)
        face = r.adjusted(5, 3 + (3 if self.down else 0), -5, -8 + (3 if self.down else 0))
        g = QLinearGradient(face.topLeft(), face.bottomLeft())
        if self.down:
            g.setColorAt(0, QColor(3, 206, 164, 70))
            g.setColorAt(1, QColor(3, 206, 164, 30))
        else:
            g.setColorAt(0, QColor("#262B29"))
            g.setColorAt(1, QColor("#1D2120"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(face, 6, 6)
        p.setPen(QColor(T.TEXT))
        p.setFont(T.font(11.5, 600))
        p.drawText(face.adjusted(7, 3, 0, 0), Qt.AlignLeft | Qt.AlignTop, self.legend)
        if self.sub:
            p.setPen(QColor(self.accent) if self.accent else QColor(T.TEXT_DIM))
            p.setFont(T.font(6.8, 500, mono=True))
            p.drawText(face.adjusted(0, 0, -6, -3), Qt.AlignRight | Qt.AlignBottom, self.sub)
        p.end()


class SessionBars(QWidget):
    """Perfect rate per session as bars, coloured by session type; the latest is highlighted."""

    CTX_COLOR = {"baseline": T.GOOD, "drill": T.GOOD, "deathmatch": T.ACCENT, "match": "#6F93D1",
                 "warmup": "#59605C"}

    def __init__(self, height: int = 190):
        super().__init__()
        self.setFixedHeight(height)
        self.rows: list[dict] = []

    def set_rows(self, rows: Sequence[dict]) -> None:
        """rows: dicts with 'perfect' (0-100), 'context', 'label' (short date), oldest first."""
        self.rows = list(rows)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, right, top, bottom = 34, 6, 18, 24
        w, h = self.width() - left - right, self.height() - top - bottom
        lo, hi = 0.0, 100.0

        def y(v):
            return top + h - (min(max(v, lo), hi) - lo) / (hi - lo) * h

        p.setFont(T.font(7, 500, mono=True))
        for tick in (0, 25, 50, 75, 100):
            p.setPen(QPen(QColor(T.HAIRLINE), 1))
            p.drawLine(QPointF(left, y(tick)), QPointF(left + w, y(tick)))
            p.setPen(QColor(T.FAINT))
            p.drawText(QRectF(0, y(tick) - 7, left - 8, 14), Qt.AlignRight | Qt.AlignVCenter, f"{tick}")
        if not self.rows:
            p.setPen(QColor(T.FAINT))
            p.setFont(T.font(9, 500))
            p.drawText(QRectF(left, top, w, h), Qt.AlignCenter, "No sessions with strafes yet")
            p.end()
            return
        n = len(self.rows)
        slot = w / n
        bw = min(26.0, slot * 0.56)
        last = n - 1
        for i, r in enumerate(self.rows):
            cx = left + slot * (i + 0.5)
            c = QColor(self.CTX_COLOR.get(r.get("context"), T.NEUTRAL))
            if i == last:
                c = QColor(T.TEXT)
            top_y = y(r["perfect"])
            path = QPainterPath()
            path.addRoundedRect(QRectF(cx - bw / 2, top_y, bw, max(y(lo) - top_y, 2)), 3, 3)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawPath(path)
            p.setFont(T.font(6.8, 500, mono=True))
            p.setPen(QColor(T.TEXT_2 if i == last else T.FAINT))
            p.drawText(QRectF(cx - 30, top + h + 6, 60, 14), Qt.AlignHCenter, r.get("label", ""))
            if i == last:
                p.setFont(T.font(7.4, 700, mono=True))
                p.drawText(QRectF(cx - 30, top_y - 16, 60, 14), Qt.AlignHCenter, f"{r['perfect']:.0f}%")
        p.end()


class OffsetHistogram(QWidget):
    """Signed release-to-press distribution: overlap (late) left in tomato, gap (early) right in
    saffron, the perfect tolerance zone shaded mint. Bin edges fall on 0."""

    def __init__(self, height: int = 220):
        super().__init__()
        self.setFixedHeight(height)
        self.counts: list[int] = []
        self.centres: list[float] = []
        self.colors: list[str] = []
        self.span = 6.0
        self.tol: tuple[float, float] = (-2.0, 2.0)
        self.median: Optional[float] = None

    def set_data(self, offsets_ms: Sequence[float], tol: tuple[float, float], median_ms: Optional[float],
                 colour_of) -> int:
        """Draws |offset| <= an adaptive span (6..45 ms). Returns how many values fell outside it.
        colour_of(centre_ms) -> colour for that bin (from the classifier)."""
        import math

        import numpy as np
        x = np.asarray(offsets_ms, dtype=float)
        self.tol, self.median = tol, median_ms
        if x.size == 0:
            self.counts, self.centres, self.colors = [], [], []
            self.update()
            return 0
        p95 = float(np.percentile(np.abs(x), 95))
        span = min(45.0, max(6.0, math.ceil(p95 / 2) * 2 + 2))
        bin_ms = 0.5 if span <= 8 else (1.0 if span <= 16 else (2.0 if span <= 30 else 3.0))
        span = math.ceil(span / bin_ms) * bin_ms
        edges = np.arange(-span, span + bin_ms / 2, bin_ms)
        shown = x[np.abs(x) <= span]
        counts, _ = np.histogram(shown, bins=edges)
        self.span = span
        self.counts = [int(c) for c in counts]
        self.centres = [float(e + bin_ms / 2) for e in edges[:-1]]
        self.colors = [colour_of(c) for c in self.centres]
        self.update()
        return int(x.size - shown.size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        left, right, top, bottom = 10, 10, 26, 34
        w, h = self.width() - left - right, self.height() - top - bottom
        span = self.span

        def x(v):
            return left + (v + span) / (2 * span) * w

        zone = QColor(T.GOOD)
        zone.setAlphaF(0.08)
        t0, t1 = max(self.tol[0], -span), min(self.tol[1], span)
        p.fillRect(QRectF(x(t0), top - 10, x(t1) - x(t0), h + 10), zone)
        p.setPen(QPen(QColor(3, 206, 164, 140), 1, Qt.DashLine))
        for v in (t0, t1):
            p.drawLine(QPointF(x(v), top - 10), QPointF(x(v), top + h))
        p.setFont(T.font(7, 600, mono=True))
        p.setPen(QColor(T.GOOD))
        tol_txt = (f"±{self.tol[1]:g} ms" if abs(self.tol[0] + self.tol[1]) < 1e-9
                   else f"{self.tol[0]:g}…{self.tol[1]:g} ms").replace("-", "−")
        p.drawText(QRectF(x(t0) - 40, top - 24, x(t1) - x(t0) + 80, 12), Qt.AlignHCenter, tol_txt)

        if self.counts:
            peak = max(self.counts) or 1
            bw = w / len(self.counts)
            p.setPen(Qt.NoPen)
            for i, c in enumerate(self.counts):
                if not c:
                    continue
                bh = c / peak * h
                p.setBrush(QColor(self.colors[i]))
                p.drawRoundedRect(QRectF(left + i * bw + min(1.5, bw * 0.15), top + h - bh,
                                         max(bw - min(3.0, bw * 0.3), 1), bh), 2, 2)
        else:
            p.setPen(QColor(T.FAINT))
            p.setFont(T.font(9, 500))
            p.drawText(QRectF(left, top, w, h), Qt.AlignCenter, "No strafes in this selection")

        p.setPen(QPen(QColor(T.BORDER), 1))
        p.drawLine(QPointF(left, top + h), QPointF(left + w, top + h))
        if self.median is not None and abs(self.median) <= span:
            p.setPen(QPen(QColor(T.TEXT), 1.4))
            mx = x(self.median)
            p.drawLine(QPointF(mx, top - 4), QPointF(mx, top + h))
            p.setFont(T.font(7.2, 600, mono=True))
            lab = f"median {self.median:+.2f} ms".replace("-", "−")
            if mx > left + w - 130:
                p.drawText(QRectF(mx - 166, top - 6, 160, 12), Qt.AlignRight, lab)
            else:
                p.drawText(QRectF(mx + 6, top - 6, 160, 12), Qt.AlignLeft, lab)
        p.setFont(T.font(7, 500, mono=True))
        p.setPen(QColor(T.FAINT))
        step = 1 if span <= 6 else (2 if span <= 12 else (5 if span <= 30 else 10))
        t = -int(span // step) * step
        while t <= span:
            s = f"{t:+g}".replace("-", "−") if t else "0"
            p.drawText(QRectF(x(t) - 20, top + h + 6, 40, 12), Qt.AlignHCenter, s)
            t += step
        p.setFont(T.font(7, 700, spacing=0.8))
        p.setPen(QColor(T.BAD))
        p.drawText(QRectF(left, top + h + 20, 260, 12), Qt.AlignLeft, "◀  LATE · KEYS OVERLAP")
        p.setPen(QColor(T.WARN))
        p.drawText(QRectF(left + w - 260, top + h + 20, 260, 12), Qt.AlignRight, "EARLY · GAP BETWEEN KEYS  ▶")
        p.end()


class LogoMark(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedSize(26, 26)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(T.GOOD), 1.4))
        p.setBrush(QColor("#141716"))
        p.drawRoundedRect(QRectF(1, 1, 24, 24), 6, 6)
        p.setPen(Qt.NoPen)
        for i, (hgt, c) in enumerate(((7, T.BAD), (12, T.GOOD), (9, T.WARN))):
            p.setBrush(QColor(c))
            p.drawRoundedRect(QRectF(6 + i * 5, 19 - hgt, 3.2, hgt), 1.2, 1.2)
        p.end()


# ══ v1.06: Tinyboost-style layout pieces ══════════════════════════════════════

def _draw_icon(p: QPainter, kind: str, color: str) -> None:
    """Line icons on a 16×16 grid."""
    pen = QPen(QColor(color), 1.5)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    L = lambda a, b, c, d: p.drawLine(QPointF(a, b), QPointF(c, d))  # noqa: E731
    if kind == "dashboard":
        for x, y in ((2, 2), (9, 2), (2, 9), (9, 9)):
            p.drawRoundedRect(QRectF(x, y, 5, 5), 1.2, 1.2)
    elif kind == "movement":
        L(2, 5, 13, 5); L(10, 2, 13, 5); L(10, 8, 13, 5)
        L(14, 11, 3, 11); L(6, 8, 3, 11); L(6, 14, 3, 11)
    elif kind == "aim":
        p.drawEllipse(QPointF(8, 8), 5.5, 5.5)
        L(8, 0.5, 8, 4); L(8, 12, 8, 15.5); L(0.5, 8, 4, 8); L(12, 8, 15.5, 8)
    elif kind == "analytics":
        for i, h in enumerate((6, 11, 8)):
            p.drawRoundedRect(QRectF(2.5 + i * 4.3, 14 - h, 2.6, h), 1, 1)
    elif kind == "hardware" or kind == "key":
        p.drawRoundedRect(QRectF(1.5, 4, 13, 8.5), 2, 2)
        for x in (4, 7, 10):
            p.drawPoint(QPointF(x + 0.5, 7))
        L(5, 10, 11, 10)
    elif kind == "sliders":
        for y, x in ((4, 10), (8, 5), (12, 9)):
            L(2, y, 14, y)
            p.setBrush(QColor(color)); p.drawEllipse(QPointF(x, y), 1.8, 1.8); p.setBrush(Qt.NoBrush)
    elif kind == "override":
        p.drawEllipse(QPointF(8, 8), 6, 6); L(8, 5, 8, 8.5); L(8, 8.5, 10.5, 10)
    elif kind == "check":
        p.drawRoundedRect(QRectF(2, 2, 12, 12), 3, 3); L(5, 8.5, 7.2, 10.5); L(7.2, 10.5, 11, 5.5)
    elif kind == "export":
        L(8, 2, 8, 10); L(5, 7, 8, 10); L(11, 7, 8, 10); L(2.5, 13.5, 13.5, 13.5)
    elif kind == "leetify":
        from PySide6.QtGui import QPolygonF
        p.drawPolyline(QPolygonF([QPointF(2, 12), QPointF(6, 7), QPointF(9, 10), QPointF(14, 3)]))
    elif kind == "mouse":
        p.drawRoundedRect(QRectF(4, 1.5, 8, 13), 4, 4); L(8, 3.5, 8, 6)
    elif kind == "display":
        p.drawRoundedRect(QRectF(1.5, 2.5, 13, 8.5), 1.5, 1.5); L(6, 14, 10, 14); L(8, 11, 8, 14)
    elif kind == "timer":
        p.drawEllipse(QPointF(8, 9), 5.5, 5.5); L(8, 9, 8, 6); L(6.5, 1.5, 9.5, 1.5)


class Icon(QWidget):
    def __init__(self, kind: str, color: str = T.TEXT_DIM, size: int = 16):
        super().__init__()
        self.kind, self.color = kind, color
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width() / 16
        p.scale(s, s)
        _draw_icon(p, self.kind, self.color)
        p.end()


def icon_qicon(kind: str, off: str = T.TEXT_DIM, on: str = T.TEXT, size: int = 16):
    """QIcon with a dim 'off' and bright 'on' (checked) state, for nav tabs."""
    from PySide6.QtGui import QIcon, QPixmap
    icon = QIcon()
    for color, state in ((off, QIcon.Off), (on, QIcon.On)):
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 16, size / 16)
        _draw_icon(p, kind, color)
        p.end()
        icon.addPixmap(pm, QIcon.Normal, state)
        icon.addPixmap(pm, QIcon.Active, state)
    return icon


def section(text: str) -> QLabel:
    """Plain section label above a block ('Timing', 'Setup', …)."""
    lb = QLabel(text)
    lb.setObjectName("Section")
    return lb


def named(text: str, name: str, wrap: bool = False, align=None) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName(name)
    lb.setWordWrap(wrap)
    if align is not None:
        lb.setAlignment(align)
    return lb


class SubValue(QWidget):
    """Small caps key over a mono value. `.value` + `.set()` match StatCard's API."""

    def __init__(self, key: str, color: Optional[str] = None):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(1)
        v.addWidget(named(key.upper(), "SubKey", align=Qt.AlignHCenter))
        self.value = named("—", "SubValue", align=Qt.AlignHCenter)
        self.value.setStyleSheet(f"color: {color or T.TEXT_2};")
        v.addWidget(self.value)
        self.detail = QLabel("")   # StatCard compatibility; shown as tooltip
        self.detail.hide()

    def set(self, value: str, detail: str = "", badge_text: str = "", badge_color: str = T.NEUTRAL) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.setToolTip(detail)


class HeroColumn(QWidget):
    """One big number: coloured caps title, the value, optional range strip, sub-values underneath.
    `.value` + `.set()` match StatCard, so pages and tests read it the same way."""

    def __init__(self, title: str, color: str = T.TEXT_DIM, help_text: str = ""):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 0, 16, 0)
        v.setSpacing(2)
        self.title = named(title.upper(), "HeroTitle", align=Qt.AlignHCenter)
        self.set_color(color)
        v.addWidget(self.title)
        v.addSpacing(4)
        self.value = named("—", "HeroNumber", align=Qt.AlignHCenter)
        v.addWidget(self.value)
        self.strip = RangeStrip()
        self.strip.hide()
        v.addWidget(self.strip)
        v.addSpacing(6)
        self._subs = QHBoxLayout()
        self._subs.setSpacing(18)
        self._subs.addStretch(1)
        self._subs.addStretch(1)
        v.addLayout(self._subs)
        self.detail = QLabel("")
        self.detail.hide()
        if help_text:
            self.setToolTip(help_text)

    def set_color(self, color: str) -> None:
        self.title.setStyleSheet(f"color: {color};")

    def sub(self, key: str, color: Optional[str] = None) -> SubValue:
        s = SubValue(key, color)
        self._subs.insertWidget(self._subs.count() - 1, s)
        return s

    def set(self, value: str, detail: str = "", badge_text: str = "", badge_color: str = T.NEUTRAL) -> None:
        self.value.setText(value)
        self.detail.setText(detail)


class HeroRow(QFrame):
    """Card with HeroColumns separated by hairlines (Tinyboost's 'Temperatures' row)."""

    def __init__(self, columns: Sequence[HeroColumn]):
        super().__init__()
        self.setObjectName("Card")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 18, 0, 16)
        h.setSpacing(0)
        for i, c in enumerate(columns):
            if i:
                s = QFrame()
                s.setObjectName("Divider")
                s.setFixedWidth(1)
                h.addWidget(s)
            h.addWidget(c, 1)


class SpecCard(QFrame):
    """Tinyboost 'System' card: icon + caps label, a value, a mono sub line, and a 'brand' word
    or widget on the right. `.value` + `.set()` match StatCard."""

    def __init__(self, icon: str, title: str, big: bool = False, extra: Optional[QWidget] = None):
        super().__init__()
        self.setObjectName("Spec")
        h = QHBoxLayout(self)
        h.setContentsMargins(18, 14, 18, 14)
        h.setSpacing(12)
        v = QVBoxLayout()
        v.setSpacing(3)
        top = QHBoxLayout()
        top.setSpacing(6)
        top.addWidget(Icon(icon, T.TEXT_DIM, 14))
        top.addWidget(named(title.upper(), "CardLabel"))
        top.addStretch(1)
        v.addLayout(top)
        v.addSpacing(6 if big else 2)
        self.value = named("—", "SpecValueBig" if big else "SpecValue")
        v.addWidget(self.value)
        self.sub = named("", "SpecSub", wrap=True)
        v.addWidget(self.sub)
        v.addStretch(1)
        h.addLayout(v, 1)
        self.brand = named("", "SpecBrand")
        h.addWidget(self.brand, 0, Qt.AlignVCenter)
        if extra is not None:
            h.addWidget(extra, 0, Qt.AlignVCenter)
        self.detail = self.sub

    def set(self, value: str, detail: str = "", badge_text: str = "", badge_color: str = T.NEUTRAL) -> None:
        self.value.setText(value)
        self.sub.setText(detail)


class ToolBlock(QWidget):
    """Rail tool: title (with icon), one-line description, full-width button, optional note."""

    def __init__(self, icon: str, title: str, desc: str, button: str, on_click=None, note: str = ""):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addStretch(1)
        top.addWidget(Icon(icon, T.TEXT_2))
        self.title = named(title, "ToolTitle")
        top.addWidget(self.title)
        top.addStretch(1)
        v.addLayout(top)
        self.desc = named(desc, "ToolDesc", wrap=True, align=Qt.AlignHCenter)
        v.addWidget(self.desc)
        v.addSpacing(4)
        from PySide6.QtWidgets import QPushButton
        self.button = QPushButton(button)
        self.button.setObjectName("ToolButton")
        self.button.setCursor(Qt.PointingHandCursor)
        if on_click is not None:
            self.button.clicked.connect(on_click)
        v.addWidget(self.button)
        self.note = named(note, "ToolNote", wrap=True, align=Qt.AlignHCenter)
        self.note.setVisible(bool(note))
        v.addWidget(self.note)

    def set_note(self, text: str) -> None:
        self.note.setText(text)
        self.note.setVisible(bool(text))


class ToolsPanel(QFrame):
    """'TOOLS' card in the rail: tool blocks separated by hairlines."""

    def __init__(self, blocks: Sequence[QWidget], title: str = "Tools"):
        super().__init__()
        self.setObjectName("Tools")
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 18)
        v.setSpacing(14)
        v.addWidget(named(title.upper(), "RailTitle", align=Qt.AlignHCenter))
        for i, b in enumerate(blocks):
            if i:
                v.addWidget(divider())
            v.addWidget(b)


class _Facets(QWidget):
    """Faint static diagonal facets behind the primary bar (painted once, no animation)."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        w, h, step = self.width(), self.height(), 28
        for i, x in enumerate(range(-h, w + step, step)):
            p.setBrush(QColor(255, 255, 255, 9 if i % 2 else 4))
            path = QPainterPath()
            path.moveTo(x, h); path.lineTo(x + h, 0); path.lineTo(x + h + step / 2, 0); path.lineTo(x + step / 2, h)
            path.closeSubpath()
            p.drawPath(path)
        p.end()


class BarButton(QWidget):
    """Icon + small caption button for the right end of the primary bar."""

    def __init__(self, icon: str, caption: str, tooltip: str):
        super().__init__()
        from PySide6.QtWidgets import QToolButton
        self.button = QToolButton(self)
        self.button.setObjectName("BarButton")
        self.button.setToolTip(tooltip)
        self.button.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(78, 66)
        self.button.setGeometry(0, 0, 78, 66)
        v = QVBoxLayout(self.button)
        v.setContentsMargins(0, 14, 0, 12)
        v.setSpacing(5)
        ic = Icon(icon, T.TEXT, 18)
        ic.setAttribute(Qt.WA_TransparentForMouseEvents)
        v.addWidget(ic, 0, Qt.AlignHCenter)
        cap = named(caption, "BarCaption", align=Qt.AlignHCenter)
        cap.setAttribute(Qt.WA_TransparentForMouseEvents)
        v.addWidget(cap)


class PrimaryBar(QFrame):
    """The page's one primary action (big, left/centre), its state, and the rare controls as
    small captioned buttons on the right."""

    def __init__(self):
        super().__init__()
        self.setObjectName("PrimaryBar")
        self.setFixedHeight(68)
        self._facets = _Facets(self)
        from PySide6.QtWidgets import QPushButton
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addStretch(1)
        self.action = QPushButton("START MONITORING  ›")
        self.action.setObjectName("PrimaryAction")
        self.action.setCursor(Qt.PointingHandCursor)
        h.addWidget(self.action)
        h.addSpacing(16)
        sep = QFrame()
        sep.setObjectName("BarSep")
        sep.setFixedSize(1, 24)
        h.addWidget(sep)
        h.addSpacing(16)
        self.state_dot = dot(T.NEUTRAL, 8)
        h.addWidget(self.state_dot)
        h.addSpacing(8)
        info = QVBoxLayout()
        info.setSpacing(1)
        info.addStretch(1)
        self.state = named("", "PrimaryState")
        info.addWidget(self.state)
        self.detail = named("", "PrimaryDetail")
        info.addWidget(self.detail)
        info.addStretch(1)
        h.addLayout(info)
        h.addStretch(1)
        self._right = h

    def add_button(self, button: "BarButton") -> None:
        sep = QFrame()
        sep.setObjectName("BarSep")
        sep.setFixedWidth(1)
        self._right.addWidget(sep)
        self._right.addWidget(button)

    def set_state(self, recording: bool, state: str, detail: str, dot_color: str) -> None:
        self.setProperty("recording", "true" if recording else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.state.setText(state.upper())
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.state_dot.setStyleSheet(f"background: {dot_color}; border-radius: 4px;")

    def resizeEvent(self, e):
        self._facets.setGeometry(1, 1, self.width() - 2, self.height() - 2)
        self._facets.lower()
        super().resizeEvent(e)
