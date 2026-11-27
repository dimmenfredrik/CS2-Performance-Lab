"""Instrument widgets (v1.07): ticked scales, needles and marked thresholds — the same physical-readout
language as the Hardware tab's 0–4 mm travel bar. Every widget is display-only and can be updated
with set_*(); nothing is drawn that the caller did not pass in (no invented values)."""
from __future__ import annotations

import math
from typing import Optional, Sequence

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from interface.ds import (DUSK_TEXT, GAP_TEXT, LINE, MICRO, MINT, OVERLAP_TEXT, SAFFRON, T1, T2, T3, TILE, TOMATO,
                          qfont)

TRACK = "#2C3230"
TICK = "#3A413E"
TICK_MAJOR = "#5C6460"


def _needle(p: QPainter, x: float, y_top: float, y_base: float, color: str, up: bool = True) -> None:
    """Small filled pointer + hairline, pointing at the track."""
    p.setPen(QPen(QColor(color), 1.4))
    p.drawLine(QPointF(x, y_top), QPointF(x, y_base))
    d = -6 if up else 6
    tri = QPolygonF([QPointF(x - 4.5, y_top + d), QPointF(x + 4.5, y_top + d), QPointF(x, y_top)])
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(tri)


def _nice_step(span: float, target: int = 6) -> float:
    raw = span / max(target, 1)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * mag:
            return m * mag
    return 10 * mag


class Gauge(QWidget):
    """Linear instrument scale: ticks, labelled majors, your normal range as a shaded band with end caps,
    the value as a needle with its reading above it. An optional hollow tick marks an earlier value."""

    def __init__(self, unit: str = "", fmt: str = "{:g}", color: str = T1, h: int = 66):
        super().__init__()
        self.lo, self.hi, self.major, self.minor = 0.0, 1.0, 0.2, 0.05
        self.band: Optional[tuple] = None
        self.value: Optional[float] = None
        self.was: Optional[float] = None
        self.unit, self.fmt, self.color = unit, fmt, color
        self.reading: Optional[str] = None
        self.label_fmt = fmt
        self.setFixedHeight(h)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_scale(self, lo: float, hi: float, major: Optional[float] = None, minor: Optional[float] = None,
                  label_fmt: Optional[str] = None) -> None:
        if hi <= lo:
            hi = lo + 1.0
        self.lo, self.hi = lo, hi
        self.major = major or _nice_step(hi - lo, 4)
        self.minor = minor or self.major / 4
        if label_fmt:
            self.label_fmt = label_fmt
        self.update()

    def auto_scale(self, values: Sequence[Optional[float]], floor0: bool = True) -> None:
        vals = [v for v in values if v is not None]
        if not vals:
            self.set_scale(0.0, 1.0)
            return
        hi_v = max(vals) * 1.35 or 1.0
        lo_v = 0.0 if floor0 else min(vals) - (hi_v - min(vals)) * 0.3
        step = _nice_step(hi_v - lo_v, 4)
        hi = math.ceil(hi_v / step) * step
        lo = math.floor(lo_v / step) * step
        self.set_scale(lo, hi, step, step / 4)

    def set_values(self, value: Optional[float], band: Optional[tuple] = None, color: Optional[str] = None,
                   reading: Optional[str] = None, was: Optional[float] = None) -> None:
        self.value, self.band, self.reading, self.was = value, band, reading, was
        if color:
            self.color = color
        self.update()

    def X(self, v: float) -> float:
        L, R = 8, 8
        v = min(max(v, self.lo), self.hi)
        return L + (v - self.lo) / (self.hi - self.lo) * (self.width() - L - R)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        ty = 30
        if self.band:
            b0, b1 = self.X(self.band[0]), self.X(self.band[1])
            c = QColor(MINT)
            c.setAlphaF(0.16)
            p.fillRect(QRectF(b0, ty - 7, max(b1 - b0, 2), 14), c)
            p.setPen(QPen(QColor(3, 206, 164, 150), 1))
            p.drawLine(QPointF(b0, ty - 9), QPointF(b0, ty + 9))
            p.drawLine(QPointF(b1, ty - 9), QPointF(b1, ty + 9))
        p.setPen(QPen(QColor(TRACK), 2))
        p.drawLine(QPointF(self.X(self.lo), ty), QPointF(self.X(self.hi), ty))
        n_minor = int(round((self.hi - self.lo) / self.minor)) if self.minor else 0
        p.setFont(qfont(MICRO - 1, 500, mono=True))
        for i in range(min(n_minor, 200) + 1):
            v = self.lo + i * self.minor
            x = self.X(v)
            k = (v - self.lo) / self.major
            is_major = abs(k - round(k)) < 1e-6
            p.setPen(QPen(QColor(TICK_MAJOR if is_major else TICK), 1))
            p.drawLine(QPointF(x, ty + 4), QPointF(x, ty + (10 if is_major else 7)))
            if is_major:
                p.setPen(QColor(T3))
                r = QRectF(x - 24, ty + 12, 48, 12)
                align = Qt.AlignHCenter
                if r.right() > self.width():
                    r, align = QRectF(self.width() - 48, ty + 12, 48, 12), Qt.AlignRight
                elif r.left() < 0:
                    r, align = QRectF(0, ty + 12, 48, 12), Qt.AlignLeft
                p.drawText(r, align, self.label_fmt.format(v))
        if self.was is not None:
            p.setPen(QPen(QColor(T2), 1.4))
            p.setBrush(QColor(TILE))
            p.drawEllipse(QPointF(self.X(self.was), ty), 3.5, 3.5)
        if self.value is not None:
            x = self.X(self.value)
            _needle(p, x, ty - 9, ty + 3, self.color)
            p.setFont(qfont(MICRO, 700, mono=True))
            p.setPen(QColor(T1))
            txt = self.reading or (self.fmt.format(self.value) + self.unit)
            if x < 40:
                p.drawText(QRectF(x - 4, ty - 28, 90, 13), Qt.AlignLeft, txt)
            elif x > self.width() - 40:
                p.drawText(QRectF(x - 86, ty - 28, 90, 13), Qt.AlignRight, txt)
            else:
                p.drawText(QRectF(x - 45, ty - 28, 90, 13), Qt.AlignHCenter, txt)
        p.end()


class Pips(QWidget):
    """Count-up meter: one pip per unit up to `need`, extra units shown as '+n'."""

    def __init__(self, color: str = MINT, h: int = 12):
        super().__init__()
        self.have, self.need, self.color = 0, 1, color
        self.setFixedHeight(h)

    def set_values(self, have: int, need: int, color: Optional[str] = None) -> None:
        self.have, self.need = max(int(have), 0), max(int(need), 1)
        if color:
            self.color = color
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        gap = 4
        extra = max(self.have - self.need, 0)
        tail = 28 if extra else 0
        w = (self.width() - tail - gap * (self.need - 1)) / self.need
        for i in range(self.need):
            on = i < self.have
            p.setPen(Qt.NoPen if on else QPen(QColor(TICK), 1))
            p.setBrush(QColor(self.color) if on else Qt.NoBrush)
            p.drawRoundedRect(QRectF(i * (w + gap) + 0.5, 1.5, w - 1, self.height() - 3), 2, 2)
        if extra:
            p.setFont(qfont(MICRO, 700, mono=True))
            p.setPen(QColor(T2))
            p.drawText(QRectF(self.width() - tail + 4, 0, tail, self.height()), Qt.AlignLeft | Qt.AlignVCenter,
                       f"+{extra}")
        p.end()


class Meter(QWidget):
    """Fill meter on a ticked scale with the required minimum marked: mint once met, grey until then."""

    def __init__(self, h: int = 22):
        super().__init__()
        self.have, self.need, self.max, self.ticks = 0.0, 1.0, 1.5, None
        self.setFixedHeight(max(h, 22) + 4)

    def set_values(self, have: float, need: float, scale_max: Optional[float] = None,
                   ticks: Optional[float] = None) -> None:
        self.have, self.need = float(have), float(max(need, 1e-9))
        self.max = scale_max or max(self.need * 1.5, self.have * 1.1, 1.0)
        self.ticks = ticks
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width() - 2
        X = lambda v: 1 + min(max(v, 0), self.max) / self.max * w  # noqa: E731
        ok = self.have >= self.need
        ty = 16                      # 'MIN' gets its own row with 4 px of air above the marker
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(TRACK))
        p.drawRoundedRect(QRectF(1, ty, w, 5), 2.5, 2.5)
        if self.have > 0:
            p.setBrush(QColor(MINT if ok else T3))
            p.drawRoundedRect(QRectF(1, ty, max(X(self.have) - 1, 3), 5), 2.5, 2.5)
        if self.ticks:
            p.setPen(QPen(QColor(TICK), 1))
            n = int(self.max / self.ticks)
            for i in range(1, min(n, 60) + 1):
                x = X(i * self.ticks)
                p.drawLine(QPointF(x, ty + 8), QPointF(x, ty + 10))
        xm = X(self.need)
        p.setPen(QPen(QColor(T1), 1.4))
        p.drawLine(QPointF(xm, ty - 2), QPointF(xm, ty + 8))
        p.setFont(qfont(MICRO - 2, 700))
        p.setPen(QColor(T3))
        p.drawText(QRectF(xm - 20, 0, 40, 9), Qt.AlignHCenter | Qt.AlignTop, "MIN")
        p.end()


class Threshold(QWidget):
    """Signed threshold scale for a per-key gate: the value's needle against the line it must cross.
    The zone beyond the line (where the gate passes) is tinted."""

    def __init__(self, threshold: float, lo: float, hi: float, side_color: str, h: int = 46):
        super().__init__()
        self.value: Optional[float] = None
        self.th, self.lo, self.hi, self.col = threshold, lo, hi, side_color
        self.setFixedHeight(max(h, 46))

    def set_value(self, value: Optional[float]) -> None:
        self.value = value
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        L, R = 12, 12
        X = lambda v: L + (min(max(v, self.lo), self.hi) - self.lo) / (self.hi - self.lo) * (self.width() - L - R)  # noqa: E731
        ty = 18
        a, b = (X(self.th), X(self.hi)) if self.th > 0 else (X(self.lo), X(self.th))
        c = QColor(self.col)
        c.setAlphaF(0.12)
        p.fillRect(QRectF(a, ty - 6, b - a, 12), c)
        p.setPen(QPen(QColor(TRACK), 2))
        p.drawLine(QPointF(X(self.lo), ty), QPointF(X(self.hi), ty))
        p.setFont(qfont(MICRO - 1, 500, mono=True))
        v = math.ceil(self.lo / 2) * 2
        while v <= self.hi:
            x = X(v)
            major = v % 4 == 0
            p.setPen(QPen(QColor(TICK_MAJOR if major else TICK), 1))
            p.drawLine(QPointF(x, ty + 4), QPointF(x, ty + (9 if major else 6)))
            if major:
                p.setPen(QColor(T3))
                p.drawText(QRectF(x - 16, ty + 10, 32, 12), Qt.AlignHCenter, f"{v:+d}".replace("-", "−") if v else "0")
            v += 2
        xt = X(self.th)
        p.setPen(QPen(QColor(self.col), 1.4, Qt.DashLine))
        p.drawLine(QPointF(xt, ty - 10), QPointF(xt, ty + 6))
        if self.value is not None:
            _needle(p, X(self.value), ty - 8, ty + 3, T1)
        p.end()


class TimingRuler(QWidget):
    """Millisecond ruler: overlap ◀ 0 ▶ gap with the ±tolerance target zone at the centre. A → D is marked
    above the scale and D → A below it; faint ticks are other sessions' medians on the same setup.
    Values beyond the span sit at the end of the scale with their real number in the label."""

    def __init__(self, span: int = 16, h: int = 104):
        super().__init__()
        self.span, self.tol = span, 2.0
        self.markers: list = []
        self.ghosts: list = []
        self.setFixedHeight(h)

    def set_data(self, markers: Sequence[tuple], ghosts: Sequence[tuple] = (), tol: float = 2.0) -> None:
        """markers: (label, value_ms or None, above, colour); ghosts: (value_ms, above, colour)."""
        self.markers = [m for m in markers if m[1] is not None]
        self.ghosts = [g for g in ghosts if g[0] is not None]
        self.tol = tol
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        L, R = 18, 18
        w = self.width() - L - R
        X = lambda v: L + (max(min(v, self.span), -self.span) + self.span) / (2 * self.span) * w  # noqa: E731
        ty = (self.height() - 14) / 2 + 2
        for a, b, col in ((-self.span, -self.tol, TOMATO), (self.tol, self.span, SAFFRON)):
            c = QColor(col)
            c.setAlphaF(0.07)
            p.fillRect(QRectF(X(a), ty - 14, X(b) - X(a), 28), c)
        z = QColor(MINT)
        z.setAlphaF(0.18)
        p.fillRect(QRectF(X(-self.tol), ty - 14, X(self.tol) - X(-self.tol), 28), z)
        p.setPen(QPen(QColor(TRACK), 2))
        p.drawLine(QPointF(X(-self.span), ty), QPointF(X(self.span), ty))
        for v in range(-self.span, self.span + 1):
            x = X(v)
            major = v % 4 == 0
            p.setPen(QPen(QColor(T2 if v == 0 else (TICK_MAJOR if major else TICK)), 1.4 if v == 0 else 1))
            hh = 14 if v == 0 else (8 if major else 4)
            p.drawLine(QPointF(x, ty - hh), QPointF(x, ty + hh))
        p.setFont(qfont(MICRO, 700))
        p.setPen(QColor(OVERLAP_TEXT))
        p.drawText(QRectF(0, ty - 7, L - 2, 14), Qt.AlignRight | Qt.AlignVCenter, "◀")
        p.setPen(QColor(GAP_TEXT))
        p.drawText(QRectF(L + w + 2, ty - 7, R, 14), Qt.AlignLeft | Qt.AlignVCenter, "▶")
        p.setFont(qfont(MICRO - 1, 500, mono=True))
        p.setPen(QColor(T3))
        below = [m[1] for m in self.markers if not m[2]]
        for v in range(-self.span, self.span + 1, 4):
            # a needle below the scale carries its own value: drop a tick label it would cover
            if v and not any(abs(v - b) < 1.6 for b in below):
                p.drawText(QRectF(X(v) - 16, ty + 16, 32, 12), Qt.AlignHCenter, f"{v:+d}".replace("-", "−"))
        p.setPen(QColor(T2))
        p.drawText(QRectF(X(0) - 16, ty + 16, 32, 12), Qt.AlignHCenter, "0")
        p.setFont(qfont(MICRO, 600))
        p.setPen(QColor(OVERLAP_TEXT))
        p.drawText(QRectF(0, self.height() - 14, 260, 14), Qt.AlignLeft | Qt.AlignVCenter, "◀ overlap — both keys down")
        p.setPen(QColor(GAP_TEXT))
        p.drawText(QRectF(self.width() - 260, self.height() - 14, 260, 14), Qt.AlignRight | Qt.AlignVCenter,
                   "gap — neither key down ▶")
        p.setFont(qfont(MICRO - 1, 500, mono=True))
        p.setFont(qfont(MICRO, 600))
        p.setPen(QColor(MINT))
        p.drawText(QRectF(X(0) - 40, ty - 30, 80, 13), Qt.AlignHCenter, f"±{self.tol:g} ms")
        for v, above, col in self.ghosts:
            c = QColor(col)
            c.setAlphaF(0.45)
            p.setPen(QPen(c, 1.2))
            y0, y1 = (ty - 16, ty - 10) if above else (ty + 10, ty + 16)
            p.drawLine(QPointF(X(v), y0), QPointF(X(v), y1))
        for label, v, above, col in self.markers:
            x = X(v)
            if above:
                _needle(p, x, ty - 16, ty, col, up=True)
                ly = ty - 40
            else:
                _needle(p, x, ty + 16, ty, col, up=False)
                ly = ty + 28
            p.setFont(qfont(MICRO + 1, 700, mono=True))
            p.setPen(QColor(T1))
            txt = f"{label}  {v:+.1f}".replace("-", "−")
            r = QRectF(x - 70, ly, 140, 15)
            if r.right() > self.width():
                r.moveRight(self.width())
            if r.left() < 0:
                r.moveLeft(0)
            p.drawText(r, Qt.AlignHCenter, txt)
        p.end()


class CalmHistogram(QWidget):
    """Release → press distribution. Bars outside tolerance are quiet (overlap side slightly warmer, gap side
    slightly yellower); only the target bars carry full colour. Median as a dashed line."""

    def __init__(self, h: int = 96, span: float = 45.0, bin_ms: float = 3.0):
        super().__init__()
        self.span, self.bin = span, bin_ms
        self.counts = np.zeros(int(2 * span / bin_ms))
        self.centres = np.arange(-span, span, bin_ms) + bin_ms / 2
        self.tol: tuple = (-2.0, 2.0)
        self.median: Optional[float] = None
        self.setFixedHeight(h)

    def set_data(self, offsets_ms, tol: tuple, median: Optional[float]) -> tuple[int, int, int]:
        """Returns (beyond, beyond_overlap_side, beyond_gap_side)."""
        x = np.asarray(offsets_ms, dtype=float)
        shown = x[np.abs(x) <= self.span]
        edges = np.arange(-self.span, self.span + self.bin / 2, self.bin)
        self.counts, _ = np.histogram(shown, bins=edges)
        self.centres = edges[:-1] + self.bin / 2
        self.tol, self.median = tol, median
        self.update()
        out = x[np.abs(x) > self.span]
        return int(out.size), int((out < 0).sum()), int((out > 0).sum())

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        T, B = 18, 20
        w, h, span = self.width(), self.height() - T - B, self.span
        X = lambda v: (v + span) / (2 * span) * w  # noqa: E731
        z = QColor(MINT)
        z.setAlphaF(0.07)
        p.fillRect(QRectF(X(self.tol[0]), T - 6, X(self.tol[1]) - X(self.tol[0]), h + 6), z)
        peak = max(int(self.counts.max()) if self.counts.size else 0, 1)
        bw = w / max(len(self.counts), 1)
        p.setPen(Qt.NoPen)
        for i, (c, ctr) in enumerate(zip(self.counts, self.centres)):
            if not c:
                continue
            inside = self.tol[0] <= ctr <= self.tol[1]
            col = QColor(MINT) if inside else QColor("#6B3B34" if ctr < 0 else "#6B5A30")
            bh = c / peak * h
            p.setBrush(col)
            p.drawRoundedRect(QRectF(i * bw + 2, T + h - bh, max(bw - 4, 1), bh), 2, 2)
        p.setPen(QPen(QColor(LINE), 1))
        p.drawLine(QPointF(0, T + h), QPointF(w, T + h))
        lo, hi = self.tol
        lab = f"±{hi:g} ms" if lo == -hi else f"{lo:g}…{hi:g} ms"
        p.setFont(qfont(MICRO, 600))
        tol_w = p.fontMetrics().horizontalAdvance(lab)
        tol_l, tol_r = (X(lo) + X(hi)) / 2 - tol_w / 2, (X(lo) + X(hi)) / 2 + tol_w / 2
        p.setPen(QColor(MINT))
        p.drawText(QRectF(tol_l, T - 16, tol_w, 14), Qt.AlignHCenter, lab)
        if self.median is not None:
            p.setPen(QPen(QColor(T2), 1.2, Qt.DashLine))
            mx = X(max(min(self.median, span), -span))
            p.drawLine(QPointF(mx, T - 4), QPointF(mx, T + h))
            p.setFont(qfont(MICRO, 500))
            p.setPen(QColor(T3))
            text = "all-switch median"
            tw = p.fontMetrics().horizontalAdvance(text)
            x0 = mx + 6
            if x0 < tol_r + 8 and x0 + tw > tol_l - 8:     # would touch the tolerance label: step clear of it
                x0 = tol_r + 10 if mx >= (tol_l + tol_r) / 2 else tol_l - 10 - tw
            p.drawText(QRectF(x0, T - 16, tw + 4, 14), Qt.AlignLeft, text)
        p.setFont(qfont(MICRO, 500, mono=True))
        p.setPen(QColor(T3))
        for v in range(-40, 41, 10):
            s = f"{v:+d}".replace("-", "−") if v else "0"
            p.drawText(QRectF(X(v) - 20, T + h + 5, 40, 14), Qt.AlignHCenter, s)
        p.end()


class WindowedLine(QWidget):
    """Per-match line with the two comparison windows bracketed under the axis and their averages dashed."""

    def __init__(self, color: str, h: int = 176):
        super().__init__()
        self.color = color
        self.ys: list = []
        self.split = 0
        self.windows: list = []
        self.lo, self.hi, self.ticks = 0.0, 1.0, (0.0, 1.0)
        self.fmt = "{:g}"
        self.setFixedHeight(h)

    def set_data(self, ys: Sequence[float], split: int, windows: Sequence[tuple], fmt: str = "{:+.1f}") -> None:
        """windows: (start, end, label, dates, average)."""
        self.ys, self.split, self.windows, self.fmt = list(ys), split, list(windows), fmt
        if self.ys:
            lo, hi = min(self.ys), max(self.ys)
            step = _nice_step((hi - lo) or 1.0, 3)
            self.lo, self.hi = math.floor(lo / step) * step, math.ceil(hi / step) * step
            if self.hi == self.lo:
                self.hi += step
            self.ticks = tuple(self.lo + i * step for i in range(int(round((self.hi - self.lo) / step)) + 1))
        self.update()

    def paintEvent(self, _):
        if not self.ys:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        L, R, T, B = 40, 16, 10, 50
        w, h = self.width() - L - R, self.height() - T - B
        n = len(self.ys)
        step = w / n
        X = lambda i: L + (i + 0.5) * step  # noqa: E731
        Y = lambda v: T + h - (v - self.lo) / (self.hi - self.lo) * h  # noqa: E731
        p.setFont(qfont(MICRO - 1, 500, mono=True))
        for tick in self.ticks:
            p.setPen(QPen(QColor("#202422"), 1))
            p.drawLine(QPointF(L, Y(tick)), QPointF(L + w, Y(tick)))
            p.setPen(QColor(T3))
            p.drawText(QRectF(0, Y(tick) - 7, L - 8, 14), Qt.AlignRight | Qt.AlignVCenter,
                       f"{tick:+g}".replace("-", "−") if tick else "0")
        for (a, b, _label, _dates, avg) in self.windows:
            x0, x1 = L + a * step, L + b * step
            p.setPen(QPen(QColor(self.color if b == n else T3), 1.2, Qt.DashLine))
            p.drawLine(QPointF(x0 + 4, Y(avg)), QPointF(x1 - 4, Y(avg)))
        p.setPen(QPen(QColor(TICK), 1))
        for i in range(n):
            p.drawLine(QPointF(X(i), T + h), QPointF(X(i), T + h + 4))
        path = QPainterPath()
        for i, y in enumerate(self.ys):
            (path.moveTo if i == 0 else path.lineTo)(QPointF(X(i), Y(y)))
        c = QColor(self.color)
        c.setAlphaF(0.8)
        p.setPen(QPen(c, 1.5))
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        for i, y in enumerate(self.ys):
            p.setBrush(QColor(T1 if i == n - 1 else (self.color if i >= self.split else T3)))
            r = 3.2 if i == n - 1 else 2.2
            p.drawEllipse(QPointF(X(i), Y(y)), r, r)
        for (a, b, label, dates, avg) in self.windows:
            x0, x1 = L + a * step + 3, L + b * step - 3
            yb = T + h + 12
            col = QColor(self.color if b == n else T3)
            p.setPen(QPen(col, 1.2))
            p.drawLine(QPointF(x0, yb), QPointF(x1, yb))
            p.drawLine(QPointF(x0, yb - 4), QPointF(x0, yb))
            p.drawLine(QPointF(x1, yb - 4), QPointF(x1, yb))
            p.setFont(qfont(MICRO, 700))
            p.drawText(QRectF(x0, yb + 4, x1 - x0, 14), Qt.AlignHCenter,
                       f"{label} · avg {self.fmt.format(avg)}".replace("-", "−"))
            p.setFont(qfont(MICRO - 1, 500, mono=True))
            p.setPen(QColor(T3))
            p.drawText(QRectF(x0, yb + 19, x1 - x0, 13), Qt.AlignHCenter, dates)
        p.end()


class Line(QWidget):
    """One series as a quiet line with dots; an optional shaded tail (e.g. weeks on the current setup)."""

    def __init__(self, color: str = T2, h: int = 110):
        super().__init__()
        self.color = color
        self.ys: list = []
        self.labels: list = []
        self.shade_from: Optional[int] = None
        self.unit = ""
        self.setFixedHeight(h)

    def set_data(self, ys: Sequence[float], labels: Sequence[str], shade_from: Optional[int] = None,
                 unit: str = "") -> None:
        self.ys, self.labels, self.shade_from, self.unit = list(ys), list(labels), shade_from, unit
        self.update()

    def paintEvent(self, _):
        if not self.ys:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        L, R, T, B = 40, 28, 10, 20
        w, h = self.width() - L - R, self.height() - T - B
        n = len(self.ys)
        lo, hi = min(self.ys), max(self.ys)
        step = _nice_step((hi - lo) or 10.0, 2)
        lo, hi = math.floor(lo / step) * step, math.ceil(hi / step) * step
        if hi == lo:
            hi += step
        X = lambda i: L + (i / max(n - 1, 1)) * w if n > 1 else L + w / 2  # noqa: E731
        Y = lambda v: T + h - (v - lo) / (hi - lo) * h  # noqa: E731
        p.setFont(qfont(MICRO - 1, 500, mono=True))
        for tick in (lo, (lo + hi) / 2, hi):
            p.setPen(QPen(QColor("#202422"), 1))
            p.drawLine(QPointF(L, Y(tick)), QPointF(L + w, Y(tick)))
            p.setPen(QColor(T3))
            p.drawText(QRectF(0, Y(tick) - 7, L - 8, 14), Qt.AlignRight | Qt.AlignVCenter, f"{tick:g}{self.unit}")
        if self.shade_from is not None and self.shade_from < n:
            sx = X(self.shade_from) - (w / max(n - 1, 1)) / 2 if n > 1 else L
            p.fillRect(QRectF(max(sx, L), T, L + w - max(sx, L), h), QColor(255, 255, 255, 10))
        path = QPainterPath()
        for i, y in enumerate(self.ys):
            (path.moveTo if i == 0 else path.lineTo)(QPointF(X(i), Y(y)))
        c = QColor(self.color)
        c.setAlphaF(0.85)
        p.setPen(QPen(c, 1.6))
        p.drawPath(path)
        p.setPen(Qt.NoPen)
        for i, y in enumerate(self.ys):
            last = i == n - 1
            p.setBrush(QColor(T1 if last else self.color))
            r = 3.2 if last else 2.0
            p.drawEllipse(QPointF(X(i), Y(y)), r, r)
        p.setPen(QColor(T3))
        idx = sorted({0, n // 2, n - 1}) if n > 2 else range(n)
        for i in idx:
            if i < len(self.labels):
                p.drawText(QRectF(X(i) - 40, T + h + 5, 80, 14), Qt.AlignHCenter, self.labels[i])
        p.end()


class Travel(QWidget):
    """Wootility-style key travel, 0–4 mm with ticks every 0.25 mm: actuation point and the Rapid Trigger
    press / release distances (drawn from a sample point mid-travel), labels with room to breathe."""

    def __init__(self, h: int = 156):
        super().__init__()
        self.act: Optional[float] = None
        self.rp: Optional[float] = None
        self.rr: Optional[float] = None
        self.setFixedSize(196, h)

    def set_values(self, act: Optional[float], rt_press: Optional[float], rt_release: Optional[float]) -> None:
        self.act, self.rp, self.rr = act, rt_press, rt_release
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        T, B = 10, 10
        h = self.height() - T - B
        Y = lambda mm: T + mm / 4.0 * h  # noqa: E731
        x = 34
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(TRACK))
        p.drawRoundedRect(QRectF(x - 2, T, 4, h), 2, 2)
        p.setFont(qfont(MICRO - 1, 500, mono=True))
        for i in range(0, 17):
            mm = i * 0.25
            major = i % 4 == 0
            p.setPen(QPen(QColor(TICK_MAJOR if major else TICK), 1))
            p.drawLine(QPointF(x - (9 if major else 6), Y(mm)), QPointF(x - 3, Y(mm)))
            if major:
                p.setPen(QColor(T3))
                p.drawText(QRectF(0, Y(mm) - 7, x - 13, 14), Qt.AlignRight | Qt.AlignVCenter, f"{int(mm)}")
        if self.act is None:
            p.end()
            return
        p.setPen(QPen(QColor(T1), 1.6))
        p.drawLine(QPointF(x - 9, Y(self.act)), QPointF(x + 9, Y(self.act)))
        p.setFont(qfont(MICRO, 600, mono=True))
        p.drawText(QRectF(x + 22, Y(self.act) - 7, 160, 14), Qt.AlignLeft | Qt.AlignVCenter,
                   f"actuation {self.act:.2f}")
        mid = 2.0
        if self.rp is None or self.rr is None:
            p.setPen(QColor(T3))
            p.drawText(QRectF(x + 22, Y(mid) - 7, 160, 14), Qt.AlignLeft | Qt.AlignVCenter, "Rapid Trigger off")
            p.end()
            return
        p.setPen(QPen(QColor(DUSK_TEXT), 2.2))
        p.drawLine(QPointF(x + 12, Y(mid)), QPointF(x + 12, Y(mid - self.rr)))
        p.drawLine(QPointF(x + 12, Y(mid) + 3), QPointF(x + 12, Y(mid + self.rp)))
        p.setPen(QColor(T2))
        p.drawText(QRectF(x + 22, Y(mid - self.rr / 2) - 7, 160, 14), Qt.AlignLeft | Qt.AlignVCenter,
                   f"↑ release {self.rr:.2f}")
        p.drawText(QRectF(x + 22, Y(mid + self.rp / 2) - 7, 160, 14), Qt.AlignLeft | Qt.AlignVCenter,
                   f"↓ press {self.rp:.2f}")
        p.end()
