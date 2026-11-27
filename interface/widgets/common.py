"""Reusable UI building blocks."""
from __future__ import annotations

from typing import Iterable, Optional, Sequence

import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QHeaderView, QLabel, QScrollArea, QSizePolicy, QStackedLayout,
                               QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget)

from interface import theme

pg.setConfigOptions(antialias=True, background=theme.SURFACE, foreground=theme.FAINT)


def label(text: str, name: str = "", wrap: bool = False) -> QLabel:
    lb = QLabel(text)
    if name:
        lb.setObjectName(name)
    lb.setWordWrap(wrap)
    lb.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lb


def badge(text: str, color: str) -> QLabel:
    lb = QLabel(text)
    lb.setObjectName("Badge")
    c = QColor(color)
    rgb = f"{c.red()}, {c.green()}, {c.blue()}"
    lb.setStyleSheet(f"background: rgba({rgb}, 0.12); color: {color}; border: 1px solid rgba({rgb}, 0.38);")
    lb.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    return lb


def drop_widget(w: Optional[QWidget]) -> None:
    """Remove a widget from its layout immediately (deleteLater alone leaves it visible until the next loop)."""
    if w is None:
        return
    w.hide()
    w.setParent(None)
    w.deleteLater()


class Card(QFrame):
    def __init__(self, parent: Optional[QWidget] = None, padding: int = 20):
        super().__init__(parent)
        self.setObjectName("Card")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding - 2, padding, padding)
        self.body.setSpacing(10)


class StatCard(Card):
    """Label / big value / detail line, with an optional status badge."""

    def __init__(self, title: str, help_text: str = ""):
        super().__init__()
        self.body.addLayout(header_row(title, "CardLabel", help_text))
        row = QHBoxLayout()
        self.value = label("—", "CardValue")
        row.addWidget(self.value)
        row.addStretch(1)
        self._badge_slot = row
        self._badge: Optional[QLabel] = None
        self.body.addLayout(row)
        self.detail = label("", "CardDetail", wrap=True)
        self.body.addWidget(self.detail)
        self.body.addStretch(1)
        self.setMinimumHeight(104)

    def as_tile(self) -> "StatCard":
        """Recessed look for stat tiles that sit inside another card."""
        self.setObjectName("Tile")
        self.body.setContentsMargins(14, 12, 14, 12)
        self.body.setSpacing(4)
        self.setMinimumHeight(0)
        return self

    def set(self, value: str, detail: str = "", badge_text: str = "", badge_color: str = theme.NEUTRAL) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        drop_widget(self._badge)
        self._badge = None
        if badge_text:
            self._badge = badge(badge_text, badge_color)
            self._badge_slot.addWidget(self._badge)


def help_icon(text: str) -> QLabel:
    """Small round '?' that shows `text` on hover. Keeps explanations out of the way of the numbers."""
    lb = QLabel("?")
    lb.setObjectName("Help")
    lb.setToolTip(text)
    lb.setFixedSize(16, 16)
    lb.setAlignment(Qt.AlignCenter)
    lb.setCursor(Qt.WhatsThisCursor)
    return lb


def header_row(title: str, name: str = "SectionTitle", help_text: str = "") -> QHBoxLayout:
    """Title (+ optional '?') with a stretch after it; add buttons/badges to the returned layout."""
    row = QHBoxLayout()
    row.setSpacing(6)
    # Section and card labels are set in caps (Qt style sheets have no text-transform).
    row.addWidget(label(title.upper() if name in ("SectionTitle", "CardLabel") else title, name))
    if help_text:
        row.addWidget(help_icon(help_text))
    row.addStretch(1)
    return row


class Collapsible(QWidget):
    """A '▸ Title' toggle with a hidden body; `body` is a QVBoxLayout to fill."""

    def __init__(self, title: str, expanded: bool = False):
        super().__init__()
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        self.toggle = QToolButton()
        self.toggle.setObjectName("Disclosure")
        self.toggle.setText(title)
        self.toggle.setCheckable(True)
        self.toggle.setChecked(expanded)
        self.toggle.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.DownArrow if expanded else Qt.RightArrow)
        self.toggle.toggled.connect(self._toggled)
        v.addWidget(self.toggle)
        self.content = QWidget()
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(18, 0, 0, 0)
        self.content.setVisible(expanded)
        v.addWidget(self.content)

    def _toggled(self, on: bool) -> None:
        self.toggle.setArrowType(Qt.DownArrow if on else Qt.RightArrow)
        self.content.setVisible(on)


class Page(QWidget):
    """Scrollable page with a title row (optional '?' help and extra widgets) and an optional subtitle."""

    def __init__(self, title: str, subtitle: str = "", help_text: str = "", show_title: bool = True):
        super().__init__()
        self.setObjectName("Page")
        self.page_title = title
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("Page")
        self.layout_ = QVBoxLayout(inner)
        self.layout_.setContentsMargins(32, 24, 32, 24)   # v1.07: 32 px sides, 24 px top/bottom
        self.layout_.setSpacing(16)
        self.header = header_row(title, "PageTitle", help_text)
        self.layout_.addLayout(self.header)
        if not show_title:   # pages that open with a status banner instead of a title
            for i in range(self.header.count()):
                w = self.header.itemAt(i).widget()
                if w is not None:
                    w.hide()
        if subtitle:
            self.layout_.addWidget(label(subtitle, "PageSubtitle", wrap=True))
        self.layout_.addStretch(1)
        scroll.setWidget(inner)
        outer.addWidget(scroll)

    def add(self, w: QWidget, stretch: int = 0) -> QWidget:
        self.layout_.insertWidget(self.layout_.count() - 1, w, stretch)
        return w

    def refresh(self) -> None:  # overridden by pages that show live data
        pass

    def add_header(self, w: QWidget) -> QWidget:
        """Put a widget in the title row, right after the title (before the stretch)."""
        self.header.setSpacing(16)
        self.header.insertWidget(self.header.count() - 1, w)
        return w

    def add_layout(self, lay) -> None:
        self.layout_.insertLayout(self.layout_.count() - 1, lay)

    def add_space(self, px: int) -> None:
        self.layout_.insertSpacing(self.layout_.count() - 1, px)


class ChartCard(Card):
    """A pyqtgraph plot with an explicit empty state (never shows fabricated data)."""

    def __init__(self, title: str, x_label: str, y_label: str, empty_text: str, height: int = 230):
        super().__init__()
        self.body.addWidget(label(title.upper(), "SectionTitle"))
        holder = QWidget()
        self.stack = QStackedLayout(holder)
        self.plot = pg.PlotWidget()
        self.plot.showGrid(x=True, y=True, alpha=0.15)
        self.plot.setLabel("bottom", x_label)
        self.plot.setLabel("left", y_label)
        self.plot.getPlotItem().getViewBox().setMouseEnabled(x=True, y=False)
        self.empty = label(empty_text, "Dim", wrap=True)
        self.empty.setAlignment(Qt.AlignCenter)
        self.stack.addWidget(self.empty)
        self.stack.addWidget(self.plot)
        holder.setMinimumHeight(height)
        self.body.addWidget(holder)

    def show_series(self, series: Sequence[tuple[str, Sequence[float], Sequence[float], str]]) -> None:
        self.plot.clear()
        has_data = any(len(xs) for _, xs, _, _ in series)
        if not has_data:
            self.stack.setCurrentWidget(self.empty)
            return
        legend = self.plot.addLegend(offset=(10, 10)) if len(series) > 1 else None
        for name, xs, ys, color in series:
            self.plot.plot(list(xs), list(ys), name=name, pen=pg.mkPen(color, width=2),
                           symbol="o", symbolSize=6, symbolBrush=color, symbolPen=None)
        _ = legend
        self.stack.setCurrentWidget(self.plot)


def row_of(*widgets: QWidget) -> QWidget:
    """Plain horizontal container (keeps child cards' own styling)."""
    host = QWidget()
    h = QHBoxLayout(host)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(12)
    for w in widgets:
        h.addWidget(w)
    return host


def make_table(headers: Sequence[str]) -> QTableWidget:
    t = QTableWidget(0, len(headers))
    t.setHorizontalHeaderLabels([h.upper() for h in headers])
    t.verticalHeader().setVisible(False)
    t.setAlternatingRowColors(True)
    t.setEditTriggers(QTableWidget.NoEditTriggers)
    t.setSelectionBehavior(QTableWidget.SelectRows)
    t.setSelectionMode(QTableWidget.SingleSelection)
    t.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    t.horizontalHeader().setStretchLastSection(True)
    t.setSizeAdjustPolicy(QTableWidget.AdjustIgnored)
    t.setMinimumWidth(100)
    t.setMinimumHeight(200)
    t.setAlternatingRowColors(False)
    t.setShowGrid(False)
    t.setFrameShape(QFrame.NoFrame)
    t.setFocusPolicy(Qt.NoFocus)
    t.verticalHeader().setDefaultSectionSize(38)
    t.horizontalHeader().setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
    t.horizontalHeader().setHighlightSections(False)
    return t


def fill_table(t: QTableWidget, rows: Iterable[Sequence[object]], user_data: Optional[Sequence[object]] = None) -> None:
    rows = list(rows)
    t.setRowCount(len(rows))
    for r, row in enumerate(rows):
        for c, val in enumerate(row):
            item = QTableWidgetItem("" if val is None else str(val))
            item.setToolTip(item.text())   # full text on hover when a column is narrow
            if c == 0 and user_data is not None:
                item.setData(Qt.UserRole, user_data[r])
            t.setItem(r, c, item)
    t.resizeColumnsToContents()
    hdr = t.horizontalHeader()
    for c in range(t.columnCount() - 1):
        hdr.resizeSection(c, min(hdr.sectionSize(c) + 16, 420))


def short_time(iso: Optional[str]) -> str:
    """ISO UTC timestamp → local 'YYYY-MM-DD HH:MM'."""
    if not iso:
        return ""
    from datetime import datetime
    try:
        return datetime.fromisoformat(iso).astimezone().strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return iso
