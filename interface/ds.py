"""Design system (v1.07): tokens, text helpers, surfaces, icons, buttons and menu motion.

Tokens (approved at Checkpoint 3)
  surfaces  canvas #111312 · card #181B1A · tile #1F2321 · hover/active #252A28 · hairline #242826
  text      #F7F8E8 titles & hero · #C4CAC6 values & body · #7E8782 micro labels
  status    mint #03CEA4 on target · saffron #EAC435 gap / caution · tomato #FB4D3D overlap / late
  domain    movement = dusk blue #345995 (text tint #8FB0E6) · aim = amber #E8833A
  type      40 px hero · 14 px title/body (weight separates them) · 11 px micro caps
  space     4 / 8 / 16 / 24 / 32
  radius    card 14 = tile 6 + 8 px inset (concentric) · control 8 · menu 12 = item 6 + 6 px padding
  depth     tone steps and 1 px hairlines; no drop shadows
  motion    menus unfold from the control that opened them: open 180 ms ease-out, close 110 ms ease-in;
            buttons press instantly (one tone darker, label 1 px down)

Purely presentational: nothing here reads input, touches the game or writes data.
"""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import QEasingCurve, QPointF, QRectF, QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QIcon, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import (QComboBox, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget)

# ── tokens ────────────────────────────────────────────────────────────────────
CANVAS, CARD, TILE, RAISED, LINE = "#111312", "#181B1A", "#1F2321", "#252A28", "#242826"
TILE_LINE = "#262B29"
T1, T2, T3 = "#F7F8E8", "#C4CAC6", "#7E8782"
FAINT = "#5C6460"
MINT, SAFFRON, TOMATO = "#03CEA4", "#EAC435", "#FB4D3D"
DUSK, DUSK_TEXT, AMBER = "#345995", "#8FB0E6", "#E8833A"
OVERLAP_TEXT, GAP_TEXT = "#C98B80", "#C9B37A"     # quiet labels for the two sides of a timing scale
HERO, BODY, MICRO = 40, 14, 11
S1, S2, S3, S4, S5 = 4, 8, 16, 24, 32
R_CARD, R_TILE, R_CTRL, R_MENU = 14, 6, 8, 12
OPEN_MS, CLOSE_MS = 180, 110
SANS = '"Satoshi", "Inter", "Segoe UI"'
MONO = '"JetBrains Mono", "Cascadia Mono", "Consolas"'


def qfont(px: float, weight: int = 400, mono: bool = False) -> QFont:
    from interface import theme
    theme.load_fonts()
    f = QFont()
    f.setFamilies(["JetBrains Mono", "Cascadia Mono", "Consolas"] if mono else ["Satoshi", "Inter", "Segoe UI"])
    f.setPixelSize(max(int(round(px)), 1))
    f.setWeight(QFont.Weight(weight))
    return f


def rgba(hex_: str, a: float) -> str:
    c = QColor(hex_)
    return f"rgba({c.red()}, {c.green()}, {c.blue()}, {a})"


def signed(v: Optional[float], digits: int = 1, unit: str = "") -> str:
    """+13.0 / −5.1 with a real minus sign; '—' for None."""
    if v is None:
        return "—"
    return f"{v:+.{digits}f}{unit}".replace("-", "−")


def thin(n: int) -> str:
    """2 630 — thin-space thousands, as on the approved screens."""
    return f"{n:,}".replace(",", " ")


# ── text ──────────────────────────────────────────────────────────────────────

def style_text(lb: QLabel, size: float = BODY, color: str = T2, weight: int = 400, mono: bool = False,
               track: float = 0.0) -> QLabel:
    ls = f"letter-spacing: {track}px;" if track else ""
    lb.setStyleSheet(f"color: {color}; background: transparent; font-family: {MONO if mono else SANS}; "
                     f"font-size: {size}px; font-weight: {weight}; {ls}")
    return lb


def t(text: str = "", size: float = BODY, color: str = T2, weight: int = 400, mono: bool = False, wrap: bool = False,
      align=None, rich: bool = False) -> QLabel:
    lb = QLabel(text)
    style_text(lb, size, color, weight, mono)
    lb.setWordWrap(wrap)
    if rich:
        lb.setTextFormat(Qt.RichText)
    if align is not None:
        lb.setAlignment(align)
    return lb


def set_capsule(lb: QLabel, text: str, color: str) -> None:
    """Status words as a tinted capsule (22 px, radius 11)."""
    lb.setText(text)
    lb.setStyleSheet(f"color: {color}; background: {rgba(color, 0.11)}; border: 1px solid {rgba(color, 0.28)}; "
                     f"border-radius: 11px; padding: 2px 10px; font-family: {SANS}; font-size: 13px; "
                     "font-weight: 600;")
    lb.setFixedHeight(22)


def micro(text: str, color: str = T3, weight: int = 600) -> QLabel:
    lb = QLabel(text.upper())
    return style_text(lb, MICRO, color, weight, track=0.9)


def set_micro(lb: QLabel, text: str, color: str = T3, weight: int = 600) -> None:
    lb.setText(text.upper())
    style_text(lb, MICRO, color, weight, track=0.9)


def box(direction: str = "v", spacing: int = S2, margins=(0, 0, 0, 0), *items):
    """Layout from a list: widgets, layouts, 'stretch', an int (spacing) or (widget, stretch)."""
    lay = QVBoxLayout() if direction == "v" else QHBoxLayout()
    lay.setSpacing(spacing)
    lay.setContentsMargins(*margins)
    for it in items:
        if it is None or it is False:
            continue
        if isinstance(it, str) and it == "stretch":
            lay.addStretch(1)
        elif isinstance(it, int) and not isinstance(it, bool):
            if it:
                lay.addSpacing(it)
        elif isinstance(it, tuple):
            if isinstance(it[0], QWidget):
                lay.addWidget(it[0], it[1])
            else:
                lay.addLayout(it[0], it[1])
        elif isinstance(it, QWidget):
            lay.addWidget(it)
        else:
            lay.addLayout(it)
    return lay


def host(layout) -> QWidget:
    w = QWidget()
    w.setLayout(layout)
    w.setAttribute(Qt.WA_StyledBackground, False)
    return w


class Dot(QLabel):
    def __init__(self, color: str = FAINT, d: int = 7):
        super().__init__()
        self.d = d
        self.setFixedSize(d, d)
        self.set_color(color)

    def set_color(self, color: str) -> None:
        self.setStyleSheet(f"background: {color}; border-radius: {self.d // 2}px;")


def hline() -> QFrame:
    f = QFrame()
    f.setFixedHeight(1)
    f.setStyleSheet(f"background: {LINE}; border: none;")
    return f


def vline() -> QFrame:
    f = QFrame()
    f.setFixedWidth(1)
    f.setStyleSheet(f"background: {LINE}; border: none;")
    return f


# ── surfaces ──────────────────────────────────────────────────────────────────

class DCard(QFrame):
    """Card: radius 14, hairline border, faint top highlight (tonal depth, no shadow). Styled in theme.STYLESHEET."""

    def __init__(self, pad: int = S3, spacing: int = S3):
        super().__init__()
        self.setObjectName("DsCard")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(pad, pad, pad, pad)
        self.body.setSpacing(spacing)


class DTile(QFrame):
    """Tile inside a card: radius 6 (= 14 − 8 px inset)."""

    def __init__(self, pad=(S3, 12, S3, 12), spacing: int = S1):
        super().__init__()
        self.setObjectName("DsTile")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(*pad)
        self.body.setSpacing(spacing)


class VerdictCard(QFrame):
    """Card with a calm tinted status header (tint + dot + coloured caps), radius 14; header corners 13."""

    def __init__(self, color: str = T3, title: str = "", right: str = "", soft: bool = True):
        super().__init__()
        self.soft = soft
        self.setObjectName("SoftCard" if soft else "DsCard")
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(0, 0, 0, 0)
        self.outer.setSpacing(0)
        self.head = QFrame()
        self.head.setObjectName("VHead")
        self.head.setFixedHeight(28)
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(S3, 0, S3, 0)
        hl.setSpacing(S2)
        if soft:   # status as a capsule inside the card (no full-width band): softer, Apple grouped-card feel
            self.head.setFixedHeight(26)
            hl.setContentsMargins(10, 0, 12, 0)
            hl.setSpacing(6)
        self.dot = Dot(color, 7)
        self.title = micro(title, color, 700)
        self.right = t(right, MICRO + 1, T3)
        hl.addWidget(self.dot)
        hl.addWidget(self.title)
        if soft:
            row = QHBoxLayout()
            row.setContentsMargins(S4, S4 - 4, S4, 0)
            row.setSpacing(S2)
            row.addWidget(self.head)
            row.addStretch(1)
            row.addWidget(self.right)
            self.outer.addLayout(row)
        else:
            hl.addStretch(1)
            hl.addWidget(self.right)
            self.outer.addWidget(self.head)
        self.set_status(color, title, right)

    def set_status(self, color: str, title: Optional[str] = None, right: Optional[str] = None) -> None:
        if self.soft:
            self.head.setStyleSheet(f"QFrame#VHead {{ background: {rgba(color, 0.11)}; "
                                    f"border: 1px solid {rgba(color, 0.28)}; border-radius: 13px; }}")
        else:
            self.head.setStyleSheet(f"QFrame#VHead {{ background: {rgba(color, 0.10)}; border: none; "
                                    f"border-bottom: 1px solid {rgba(color, 0.25)}; border-top-left-radius: 13px; "
                                    "border-top-right-radius: 13px; }")
        self.dot.set_color(color)
        if title is not None:
            set_micro(self.title, title, color, 700)
        else:
            style_text(self.title, MICRO, color, 700, track=0.9)
        if right is not None:
            self.right.setText(right)

    def add_body(self, margins=(S4, S4, S4, S4), spacing: int = S3, direction: str = "v"):
        lay = QVBoxLayout() if direction == "v" else QHBoxLayout()
        lay.setContentsMargins(*margins)
        lay.setSpacing(spacing)
        self.outer.addLayout(lay)
        return lay

    def inset(self, widget: QWidget) -> None:
        """Inset at the card's bottom edge, concentric: 6 px tile 8 px inside a 14 px card; on a soft card a
        10 px tile 8 px inside its 18 px corners."""
        lay = QVBoxLayout()
        lay.setContentsMargins(S2, 0, S2, S2)
        if self.soft and widget.objectName() == "DsTile":
            widget.setObjectName("SoftTile")
        lay.addWidget(widget)
        self.outer.addLayout(lay)


def section_head(title: str, right: str = "", number: str = "", number_color: str = T2):
    """Micro section label with an optional right-hand note; returns (layout, right_label)."""
    rl = t(right, MICRO + 1, T3)
    lay = box("h", S2, (0, 0, 0, 0), t(number, BODY, number_color, 700, mono=True) if number else None,
              micro(title), "stretch", rl)
    return lay, rl


# ── icons ─────────────────────────────────────────────────────────────────────

def draw_icon(p: QPainter, kind: str, color: str, fill_bg: str = CARD) -> None:
    """16×16 grid, 1.6 px stroke, round caps — one family for every icon in the app."""
    pen = QPen(QColor(color), 1.6)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)
    L = lambda a, b, c, d: p.drawLine(QPointF(a, b), QPointF(c, d))  # noqa: E731
    if kind == "dashboard":
        for x, y in ((2.5, 2.5), (9, 2.5), (2.5, 9), (9, 9)):
            p.drawRoundedRect(QRectF(x, y, 4.5, 4.5), 1.2, 1.2)
    elif kind == "movement":
        L(2, 5.5, 13, 5.5); L(10.5, 3, 13, 5.5); L(10.5, 8, 13, 5.5)
        L(14, 10.5, 3, 10.5); L(5.5, 8, 3, 10.5); L(5.5, 13, 3, 10.5)
    elif kind == "aim":
        p.drawEllipse(QPointF(8, 8), 5, 5); L(8, 1.5, 8, 4.5); L(8, 11.5, 8, 14.5); L(1.5, 8, 4.5, 8)
        L(11.5, 8, 14.5, 8)
    elif kind == "analytics":
        L(3, 13.5, 3, 8); L(8, 13.5, 8, 3); L(13, 13.5, 13, 6)
    elif kind == "optimizer":
        p.drawEllipse(QPointF(8, 8), 2.2, 2.2)
        for a, b, c, d in ((8, 1.5, 8, 4), (8, 12, 8, 14.5), (1.5, 8, 4, 8), (12, 8, 14.5, 8),
                           (3.4, 3.4, 5.2, 5.2), (10.8, 10.8, 12.6, 12.6), (12.6, 3.4, 10.8, 5.2), (5.2, 10.8, 3.4, 12.6)):
            L(a, b, c, d)
    elif kind in ("hardware", "key"):
        p.drawRoundedRect(QRectF(1.5, 4.5, 13, 7.5), 2, 2); L(5, 9.5, 11, 9.5)
        for x in (4.5, 8, 11.5):
            p.drawPoint(QPointF(x, 7))
    elif kind == "check":
        p.drawRoundedRect(QRectF(2, 2, 12, 12), 3, 3); L(5, 8.3, 7.2, 10.5); L(7.2, 10.5, 11, 5.5)
    elif kind == "sliders":
        for y, x in ((4, 10), (8, 5.5), (12, 9)):
            L(2, y, 14, y)
            p.setBrush(QColor(fill_bg)); p.drawEllipse(QPointF(x, y), 1.9, 1.9); p.setBrush(Qt.NoBrush)
    elif kind == "export":
        L(8, 2, 8, 10); L(5, 7, 8, 10); L(11, 7, 8, 10); L(2.5, 13.5, 13.5, 13.5)
    elif kind in ("routine", "timer"):
        p.drawEllipse(QPointF(8, 8.5), 5.5, 5.5); L(8, 8.5, 8, 5.5); L(8, 8.5, 10.2, 9.8); L(6.5, 1.5, 9.5, 1.5)
    elif kind == "rule":
        L(3, 4.5, 13, 4.5); L(3, 8, 13, 8); L(3, 11.5, 9, 11.5)
    elif kind == "leetify":
        p.drawPolyline(QPolygonF([QPointF(2, 12), QPointF(6, 7.5), QPointF(9, 10), QPointF(14, 3.5)]))
    elif kind == "play":
        path = QPainterPath(); path.moveTo(5, 3); path.lineTo(13, 8); path.lineTo(5, 13); path.closeSubpath()
        p.drawPath(path)
    elif kind == "stop":
        p.drawRoundedRect(QRectF(4, 4, 8, 8), 1.5, 1.5)
    elif kind == "chev":
        L(4, 6, 8, 10); L(8, 10, 12, 6)
    elif kind == "chev_right":
        L(6, 4, 10, 8); L(10, 8, 6, 12)
    elif kind in ("manual", "override"):
        p.drawEllipse(QPointF(8, 8), 6, 6); L(8, 5, 8, 8.4); L(8, 8.4, 10.4, 10)
    elif kind == "mouse":
        p.drawRoundedRect(QRectF(4, 1.5, 8, 13), 4, 4); L(8, 3.5, 8, 6)
    elif kind == "display":
        p.drawRoundedRect(QRectF(1.5, 2.5, 13, 8.5), 1.5, 1.5); L(6, 14, 10, 14); L(8, 11, 8, 14)
    elif kind == "data":
        p.drawEllipse(QRectF(3, 2, 10, 4)); L(3, 4, 3, 12); L(13, 4, 13, 12)
        p.drawArc(QRectF(3, 10, 10, 4), 180 * 16, 180 * 16)
    elif kind == "sound":
        path = QPainterPath(); path.moveTo(2.5, 6); path.lineTo(5, 6); path.lineTo(8.5, 3); path.lineTo(8.5, 13)
        path.lineTo(5, 10); path.lineTo(2.5, 10); path.closeSubpath(); p.drawPath(path)
        p.drawArc(QRectF(8, 5, 5, 6), -60 * 16, 120 * 16)
    elif kind == "eye":
        p.drawEllipse(QPointF(8, 8), 2, 2)
        path = QPainterPath(); path.moveTo(1.5, 8); path.quadTo(8, 1.5, 14.5, 8); path.quadTo(8, 14.5, 1.5, 8)
        p.drawPath(path)
    elif kind == "plug":
        L(6, 2, 6, 5); L(10, 2, 10, 5); p.drawRoundedRect(QRectF(4, 5, 8, 5), 2, 2); L(8, 10, 8, 14)


class Icon(QWidget):
    def __init__(self, kind: str, color: str = T3, size: int = 16):
        super().__init__()
        self.kind, self.color = kind, color
        self.setFixedSize(size, size)

    def set_color(self, color: str) -> None:
        self.color = color
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.width() / 16, self.height() / 16)
        draw_icon(p, self.kind, self.color)
        p.end()


def qicon(kind: str, color: str = T3, size: int = 16, checked_color: Optional[str] = None) -> QIcon:
    icon = QIcon()
    states = [(color, QIcon.Off)] + ([(checked_color, QIcon.On)] if checked_color else [])
    for col, state in states:
        pm = QPixmap(size * 3, size * 3)
        pm.setDevicePixelRatio(3)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size / 16, size / 16)
        draw_icon(p, kind, col)
        p.end()
        for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected):
            icon.addPixmap(pm, mode, state)
    return icon


class LogoMark(QWidget):
    def __init__(self, size: int = 26):
        super().__init__()
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        s = self.width() / 26
        p.scale(s, s)
        p.setPen(QPen(QColor(MINT), 1.4))
        p.setBrush(QColor("#141716"))
        p.drawRoundedRect(QRectF(1, 1, 24, 24), 6, 6)
        p.setPen(Qt.NoPen)
        for i, (hgt, c) in enumerate(((7, TOMATO), (12, MINT), (9, SAFFRON))):
            p.setBrush(QColor(c))
            p.drawRoundedRect(QRectF(6 + i * 5, 19 - hgt, 3.2, hgt), 1.2, 1.2)
        p.end()


class Keycap(QWidget):
    """A keycap with its legend top-left and a small mono value bottom-right (actuation, state…)."""

    def __init__(self, legend: str, sub: str = "", accent: Optional[str] = None, size: int = 44, down: bool = False):
        super().__init__()
        self.legend, self.sub, self.accent, self.down = legend, sub, accent, down
        self.setFixedSize(size, size)

    def set_state(self, sub: Optional[str] = None, accent: Optional[str] = "keep", down: Optional[bool] = None) -> None:
        if sub is not None:
            self.sub = sub
        if accent != "keep":
            self.accent = accent
        if down is not None:
            self.down = down
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setPen(QPen(QColor(self.accent or ("#2E7F6A" if self.down else "#30363A")), 1.3))
        p.setBrush(QColor("#151817"))
        p.drawRoundedRect(r, 8, 8)
        dy = 2 if self.down else 0
        face = r.adjusted(4, 2 + dy, -4, -6 + dy)
        g = QLinearGradient(face.topLeft(), face.bottomLeft())
        g.setColorAt(0, QColor(3, 206, 164, 70) if self.down else QColor("#2A2F2D"))
        g.setColorAt(1, QColor(3, 206, 164, 30) if self.down else QColor("#202422"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(face, 5, 5)
        big = self.width() >= 52
        p.setPen(QColor(T1))
        p.setFont(qfont(15 if big else 13, 600))
        p.drawText(face.adjusted(6, 2, 0, 0), Qt.AlignLeft | Qt.AlignTop, self.legend)
        if self.sub:
            p.setPen(QColor(self.accent or T3))
            p.setFont(qfont(10 if big else 9, 500, mono=True))
            p.drawText(face.adjusted(0, 0, -5, -2), Qt.AlignRight | Qt.AlignBottom, self.sub)
        p.end()


# ── controls ──────────────────────────────────────────────────────────────────

class QuietButton(QPushButton):
    """Secondary action: hairline border, 16 px icon on the text midline, 8 px gap. Styled in theme (#Quiet)."""

    def __init__(self, icon: str, text: str, on_click: Optional[Callable] = None, tooltip: str = ""):
        super().__init__(text)
        self.setObjectName("Quiet")
        self.setIcon(qicon(icon, T3, 16))
        self.setIconSize(QSize(16, 16))
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(32)
        if tooltip:
            self.setToolTip(tooltip)
        if on_click is not None:
            self.clicked.connect(lambda _=False: on_click())


class Chip(QFrame):
    """Read-only context chip (icon + one line), 32 px, radius 8."""

    def __init__(self, text: str = "", icon: str = "hardware"):
        super().__init__()
        self.setObjectName("Chip")
        self.setFixedHeight(32)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 0, 12, 0)
        lay.setSpacing(S2)
        if icon:
            lay.addWidget(Icon(icon, T3, 16))
        self.label = t(text, 13, T2, 500)
        lay.addWidget(self.label)

    def set_text(self, text: str) -> None:
        self.label.setText(text)


class Readout(QWidget):
    """Micro label over a value; `.value` is the value label, `.set(value, detail)` updates it."""

    def __init__(self, title: str, size: float = BODY, color: str = T2, weight: int = 600, mono: bool = True):
        super().__init__()
        self.size, self.weight, self.mono = size, weight, mono
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(2)
        self.title = micro(title)
        self.value = t("—", size, color, weight, mono)
        self.detail = t("", MICRO, T3)
        self.detail.hide()
        v.addWidget(self.title)
        v.addWidget(self.value)
        v.addWidget(self.detail)

    def set(self, value: str, detail: str = "", *_args) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))

    def set_color(self, color: str) -> None:
        style_text(self.value, self.size, color, self.weight, self.mono)


def delta(text: str, good: Optional[bool]):
    col = MINT if good is True else (TOMATO if good is False else T3)
    return box("h", S1, (0, 0, 0, 0), t("▲" if good else ("▼" if good is False else "■"), 9, col),
               t(text, MICRO + 1, col, 600, mono=True))


class Delta(QWidget):
    """Updatable ▲/▼/■ delta chip."""

    def __init__(self):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(S1)
        self.arrow = t("", 9)
        self.text = t("", MICRO + 1, mono=True)
        h.addWidget(self.arrow)
        h.addWidget(self.text)

    def set(self, text: str, good: Optional[bool]) -> None:
        col = MINT if good is True else (TOMATO if good is False else T3)
        self.arrow.setText("▲" if good else ("▼" if good is False else "■"))
        style_text(self.arrow, 9, col)
        self.text.setText(text)
        style_text(self.text, MICRO + 1, col, 600, mono=True)


# ── motion: menus unfold from the control that opened them ────────────────────

class Unfold:
    """Reveal a popup top-down from its anchored edge with a mask (content is revealed, never scaled).
    Open 180 ms ease-out; close 110 ms ease-in, then `done()`."""

    def __init__(self, popup: QWidget):
        self.popup = popup
        self.anim: Optional[QVariantAnimation] = None
        self.closing = False

    def _apply(self, frac: float) -> None:
        w, h = self.popup.width(), self.popup.height()
        self.popup.setMask(QRegion(0, 0, w, max(1, int(round(h * frac)))))

    def open(self) -> None:
        self.closing = False
        self._run(0.0, 1.0, OPEN_MS, QEasingCurve.OutCubic, lambda: self.popup.clearMask())

    def close(self, done: Callable[[], None]) -> None:
        if self.closing:
            return
        self.closing = True

        def finish():
            self.closing = False
            done()
            self.popup.clearMask()
        self._run(1.0, 0.0, CLOSE_MS, QEasingCurve.InQuad, finish)

    def _run(self, a: float, b: float, ms: int, curve, finished: Callable[[], None]) -> None:
        if self.anim is not None:
            self.anim.stop()
        anim = QVariantAnimation(self.popup)
        anim.setStartValue(a)
        anim.setEndValue(b)
        anim.setDuration(ms)
        anim.setEasingCurve(curve)
        anim.valueChanged.connect(lambda v: self._apply(float(v)))
        anim.finished.connect(finished)
        self.anim = anim
        self._apply(a)
        anim.start()


class AnimatedCombo(QComboBox):
    """QComboBox whose list drops from the picker's bottom edge (combobox-popup: 0 in the stylesheet)."""

    def __init__(self):
        super().__init__()
        self._unfold: Optional[Unfold] = None

    def _container(self) -> QWidget:
        return self.view().window()

    def showPopup(self) -> None:
        super().showPopup()
        c = self._container()
        if self._unfold is None or self._unfold.popup is not c:
            self._unfold = Unfold(c)
        self._unfold.open()

    def hidePopup(self) -> None:
        c = self._container()
        if self._unfold is None or not c.isVisible():
            super().hidePopup()
            return
        self._unfold.close(lambda: QComboBox.hidePopup(self))


class AnchoredPopup(QFrame):
    """Frameless popup panel that unfolds from the bottom edge of the button that opened it.
    Radius 12 (= 6 px item radius + 6 px padding). Closes on an outside click, with the close motion."""

    closed = Signal()

    def __init__(self, parent: QWidget, width: int = 300):
        super().__init__(parent, Qt.Popup | Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedWidth(width)
        self.panel = QFrame(self)
        self.panel.setObjectName("Menu")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.panel)
        self.body = QVBoxLayout(self.panel)
        self.body.setContentsMargins(S3 - 2, 12, S3 - 2, 12)
        self.body.setSpacing(S2)
        self._unfold = Unfold(self)
        self._really_close = False

    def show_below(self, anchor: QWidget, align_right: bool = True) -> None:
        self.adjustSize()
        g = anchor.mapToGlobal(anchor.rect().bottomLeft())
        x = g.x() + (anchor.width() - self.width() if align_right else 0)
        self.move(x, g.y() + 4)
        self.show()
        self._unfold.open()

    def closeEvent(self, e) -> None:
        if self._really_close:
            self._really_close = False
            self.closed.emit()
            super().closeEvent(e)
            return
        e.ignore()

        def done():
            self._really_close = True
            self.close()
        self._unfold.close(done)


# ── grouped lists (v1.07.2): inset grouped sections, one row per fact ─────────

class GroupRow(QWidget):
    """One row of a grouped section: 16 px icon, title, then the value (T2) with a quieter detail and an optional
    trailing widget. `.value` / `.detail` are labels; `.set(value, detail)` updates both."""

    def __init__(self, title: str, icon: Optional[str] = None, mono_value: bool = False, wrap: bool = False):
        super().__init__()
        self.setMinimumHeight(44)
        h = QHBoxLayout(self)
        h.setContentsMargins(S3, 10, S3, 10)
        h.setSpacing(S2 + 2)
        if icon:
            h.addWidget(Icon(icon, T3, 16), 0, Qt.AlignVCenter)
        self.title = t(title, BODY, T1, 500)
        h.addWidget(self.title, 0, Qt.AlignVCenter)
        if not wrap:            # facts sit right-aligned; running text (wrap) starts right after the title
            h.addStretch(1)
        else:
            h.addSpacing(S3)
        self.lead = QHBoxLayout()           # optional widgets before the value (keycaps, dots)
        self.lead.setSpacing(S2)
        h.addLayout(self.lead)
        self.value = t("", BODY, T2, 500, mono=mono_value, wrap=wrap)
        self.value.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.detail = t("", BODY - 1, T3, mono=mono_value)
        self.detail.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.detail.hide()
        h.addWidget(self.value, 0 if not wrap else 1)
        h.addWidget(self.detail)
        self.trail = QHBoxLayout()
        self.trail.setSpacing(S2)
        h.addLayout(self.trail)
        self.h = h

    def set(self, value: str, detail: str = "", *_args) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))


class GroupSection(QWidget):
    """Micro title (+ right note) above one card whose rows are split by hairlines inset 16 px — layering and
    spacing carry the hierarchy, not heavy outlines. Card radius 14, rows sit flush inside it."""

    def __init__(self, title: str, note: str = ""):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(S2)
        self.note = t(note, MICRO + 1, T3)
        self.head = micro(title)
        v.addLayout(box("h", S2, (S1, 0, S1, 0), self.head, "stretch", self.note))
        self.card = QFrame()
        self.card.setObjectName("Group")
        self.rows = QVBoxLayout(self.card)
        self.rows.setContentsMargins(1, 1, 1, 1)
        self.rows.setSpacing(0)
        v.addWidget(self.card)
        self._n = 0

    def add(self, w: QWidget) -> QWidget:
        if self._n:
            sep = QFrame()
            sep.setFixedHeight(1)
            sep.setStyleSheet(f"background: {LINE}; border: none; margin-left: {S3}px;")   # Apple-style left inset
            self.rows.addWidget(sep)
            w._sep = sep          # so a row that hides itself can hide its hairline too
        self.rows.addWidget(w)
        self._n += 1
        return w


class LinkRow(QPushButton):
    """A whole row that acts: blue-grey title with a chevron, pressed = one tone darker (Apple-style list action)."""

    def __init__(self, text: str, on_click: Optional[Callable] = None, icon: Optional[str] = None):
        super().__init__(text)
        self.setObjectName("LinkRow")
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(42)
        if icon:
            self.setIcon(qicon(icon, DUSK_TEXT, 16))
            self.setIconSize(QSize(16, 16))
        if on_click is not None:
            self.clicked.connect(lambda _=False: on_click())


# ── disclosure (v1.07.5): a section that unfolds from its own header ─────────

class Disclosure(QWidget):
    """A capsule header row (title, quiet summary, chevron) and a body that unfolds downward from it:
    open 180 ms ease-out, close 110 ms ease-in, the same motion as the menus. Closed by default."""

    toggled = Signal(bool)

    def __init__(self, title: str, summary: str = ""):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(S2)
        self.head = QPushButton()
        self.head.setObjectName("DisclosureHead")
        self.head.setCheckable(True)
        self.head.setCursor(Qt.PointingHandCursor)
        self.head.setFixedHeight(52)
        hl = QHBoxLayout(self.head)
        hl.setContentsMargins(S4 - 4, 0, S3 + 2, 0)
        hl.setSpacing(S2)
        self.title = t(title, BODY, T1, 600)
        self.summary = t(summary, BODY - 1, T3)
        self.chev = Icon("chev_right", T3, 16)
        for w in (self.title, self.summary, self.chev):
            w.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        hl.addWidget(self.title)
        hl.addSpacing(S2)
        hl.addWidget(self.summary)
        hl.addStretch(1)
        hl.addWidget(self.chev)
        v.addWidget(self.head)
        self.body_host = QWidget()
        self.body = QVBoxLayout(self.body_host)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(S3)
        self.body_host.setVisible(False)
        self.body_host.setMaximumHeight(0)
        v.addWidget(self.body_host)
        self.anim: Optional[QVariantAnimation] = None
        self.head.toggled.connect(self.set_open)

    def is_open(self) -> bool:
        return self.head.isChecked()

    def set_summary(self, text: str) -> None:
        self.summary.setText(text)

    def set_open(self, on: bool, animate: bool = True) -> None:
        if self.head.isChecked() != on:
            self.head.blockSignals(True)
            self.head.setChecked(on)
            self.head.blockSignals(False)
        self.chev.kind = "chev" if on else "chev_right"
        self.chev.set_color(T2 if on else T3)
        if self.anim is not None:
            self.anim.stop()
        if on:
            self.body_host.setVisible(True)
            target = max(self.body_host.sizeHint().height(), 1)
            start = self.body_host.maximumHeight() if self.body_host.maximumHeight() < 16777215 else 0
            ms, curve, end = OPEN_MS, QEasingCurve.OutCubic, target
        else:
            start = min(self.body_host.height(), self.body_host.sizeHint().height())
            ms, curve, end = CLOSE_MS, QEasingCurve.InQuad, 0

        def finished():
            if on:
                self.body_host.setMaximumHeight(16777215)
            else:
                self.body_host.setVisible(False)
        if not animate:
            self.body_host.setMaximumHeight(end)
            finished()
        else:
            a = QVariantAnimation(self)
            a.setStartValue(int(start))
            a.setEndValue(int(end))
            a.setDuration(ms)
            a.setEasingCurve(curve)
            a.valueChanged.connect(lambda val: self.body_host.setMaximumHeight(int(val)))
            a.finished.connect(finished)
            self.anim = a
            a.start()
        self.toggled.emit(on)


def soften(*widgets: QWidget) -> None:
    """Apply the soft grouped style (approved on the Movement Lab): cards → 18 px SoftCard, inner tiles →
    10 px SoftTile, quiet buttons → capsules. Purely a style switch; layouts and data are untouched."""
    for w in widgets:
        if isinstance(w, QPushButton):
            w.setProperty("capsule", "true")
        elif w.objectName() in ("DsTile", "SoftTile"):
            w.setObjectName("SoftTile")
        else:
            w.setObjectName("SoftCard")
        w.style().unpolish(w)
        w.style().polish(w)
