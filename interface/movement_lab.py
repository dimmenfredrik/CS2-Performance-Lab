"""Movement Lab — 3-state counter-strafe monitor (v1.04).

Flow: Ready → Active → Review

Ready      Pick session type, see your current config, hit Start.
Active     Live key indicators and transition counter while you play.
           All advanced controls are behind a gear button.
Review     Stats summary, one finding, one suggestion, then Done.

The monitoring machinery (key capture, classifier, store) is unchanged.
This module only reorganises the UI around the new flow.
"""
from __future__ import annotations

import time
from typing import Optional

import pyqtgraph as pg
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy,
    QStackedWidget, QVBoxLayout, QWidget,
)

from interface import theme
from interface.widgets.common import Card, ChartCard, StatCard, badge, drop_widget, label, row_of
from monitoring import selftest, validation
from monitoring.classify import (
    EARLY, IGNORED, LATE, PERFECT, PRESET_REFERENCE, PRESET_SYMMETRIC,
    ClassifierConfig, classify, summarize_by_direction,
)
from monitoring.service import MonitorService
from services.context import AppContext
from services.insight_service import SessionReview, review_session
from services.session_service import CONTEXT_META

CLASS_COLOR = {PERFECT: theme.GOOD, LATE: theme.BAD, EARLY: theme.WARN, IGNORED: theme.NEUTRAL}


# ── small helpers ─────────────────────────────────────────────────────────────

def _fmt(v: Optional[float], suffix: str = "", digits: int = 1) -> str:
    return "—" if v is None else f"{v:.{digits}f}{suffix}"


def _describe_offset(offset_us: int) -> str:
    ms = abs(offset_us) / 1000
    return f"{ms:.1f} ms {'overlap' if offset_us < 0 else 'gap'}"


def _raw_note(result: dict) -> str:
    path = result.get("raw_path")
    return f"\nRaw data saved: {path}" if path else "\nRaw data could not be saved (see the log)."


# ── key pill ──────────────────────────────────────────────────────────────────

class _KeyPill(QLabel):
    def __init__(self, text: str):
        super().__init__(text)
        self.setAlignment(Qt.AlignCenter)
        self.setFixedSize(52, 52)
        self.set_down(False)

    def set_down(self, down: bool) -> None:
        bg = theme.ACCENT if down else theme.SURFACE
        fg = "#04121c" if down else theme.TEXT_DIM
        brd = theme.ACCENT if down else theme.BORDER
        self.setStyleSheet(
            f"background:{bg}; color:{fg}; border:1px solid {brd};"
            "border-radius:8px; font-size:14pt; font-weight:700;"
        )


# ── session type card ─────────────────────────────────────────────────────────

class _TypeCard(QWidget):
    """Selectable session-type card for the Ready state."""

    def __init__(self, context_key: str):
        super().__init__()
        meta = CONTEXT_META[context_key]
        self._key = context_key
        self._selected = False

        self.setFixedHeight(110)
        self.setCursor(Qt.PointingHandCursor)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(4)

        top = QHBoxLayout()
        self._dot = QLabel("●")
        self._dot.setFixedWidth(12)
        self._dot.setStyleSheet(f"color: {theme.NEUTRAL}; font-size: 9pt;")
        self._name = QLabel(meta["label"])
        self._name.setStyleSheet(f"font-size: 11pt; font-weight: 700; color: {theme.TEXT};")
        top.addWidget(self._dot)
        top.addWidget(self._name)
        top.addStretch(1)
        layout.addLayout(top)

        desc = QLabel(meta["description"])
        desc.setWordWrap(True)
        desc.setStyleSheet(f"font-size: 9pt; color: {theme.TEXT_DIM};")
        layout.addWidget(desc)

        self._set_style(False)

    @property
    def context_key(self) -> str:
        return self._key

    def set_selected(self, sel: bool) -> None:
        self._selected = sel
        self._set_style(sel)
        dot_color = {
            "baseline": theme.ACCENT,
            "deathmatch": theme.GOOD,
            "warmup": theme.WARN,
        }.get(self._key, theme.NEUTRAL)
        self._dot.setStyleSheet(f"color: {dot_color if sel else theme.NEUTRAL}; font-size: 9pt;")

    def _set_style(self, sel: bool) -> None:
        brd = theme.ACCENT if sel else theme.BORDER
        self.setStyleSheet(
            f"QWidget {{ background: {theme.SURFACE}; border: 1px solid {brd};"
            "border-radius: 10px; }}"
        )

    def mousePressEvent(self, _event) -> None:  # noqa: N802
        self.parent()._on_type_clicked(self._key)  # type: ignore[attr-defined]


# ── advanced / gear dialog ────────────────────────────────────────────────────

class _GearDialog(QDialog):
    """Classifier settings + accuracy checks behind the gear button."""

    def __init__(self, monitor: MonitorService, parent: QWidget):
        super().__init__(parent)
        self.monitor = monitor
        self.setWindowTitle("Advanced settings")
        self.setMinimumWidth(500)
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # Classifier
        layout.addWidget(label("Classifier settings", "SectionTitle"))
        form = QFormLayout()
        self.preset = QComboBox()
        self.preset.addItem("Symmetric tolerance", PRESET_SYMMETRIC)
        self.preset.addItem("Reference tool rules", PRESET_REFERENCE)
        form.addRow("Mode:", self.preset)
        self.tol = QDoubleSpinBox()
        self.tol.setRange(0.5, 10.0)
        self.tol.setSingleStep(0.5)
        self.tol.setSuffix(" ms")
        form.addRow("Tolerance (symmetric):", self.tol)
        self.cut = QDoubleSpinBox()
        self.cut.setRange(50, 500)
        self.cut.setSingleStep(10)
        self.cut.setSuffix(" ms")
        form.addRow("Slow-strafe cut-off:", self.cut)
        layout.addLayout(form)
        apply_btn = QPushButton("Apply")
        apply_btn.clicked.connect(self._apply)
        layout.addWidget(apply_btn)

        layout.addWidget(label("Measurement accuracy", "SectionTitle"))

        # Physical input check
        layout.addWidget(label(
            "Physical input check — drum on W, A, S, D for 30 s to measure capture timing precision.",
            "Dim", wrap=True))
        self.validation_lbl = label("", wrap=True)
        layout.addWidget(self.validation_lbl)
        self.validation_btn = QPushButton("Start 30-second physical input check")
        self.validation_btn.clicked.connect(self._run_validation)
        layout.addWidget(self.validation_btn)

        # Software timing check
        layout.addWidget(label(
            "Software timing check — measures this application's own timing error (not your keyboard). "
            "Takes ~5 s, will not run while CS2 is open.", "Dim", wrap=True))
        self.accuracy_lbl = label("", wrap=True)
        layout.addWidget(self.accuracy_lbl)
        self.selftest_btn = QPushButton("Run software timing check")
        self.selftest_btn.clicked.connect(self._run_selftest)
        layout.addWidget(self.selftest_btn)

        close_btn = QDialogButtonBox(QDialogButtonBox.Close)
        close_btn.rejected.connect(self.reject)
        layout.addWidget(close_btn)

        monitor.selftest_finished.connect(self._on_selftest)
        monitor.validation_finished.connect(self._on_validation)
        self._refresh()

    def _refresh(self) -> None:
        cfg = self.monitor.classifier
        self.preset.setCurrentIndex(self.preset.findData(cfg.preset))
        self.tol.setValue(cfg.tolerance_us / 1000)
        self.cut.setValue(cfg.cutoff_us / 1000)
        self.tol.setEnabled(cfg.preset == PRESET_SYMMETRIC)
        avail = self.monitor.available()
        self.selftest_btn.setEnabled(avail)
        self.validation_btn.setEnabled(avail and self.monitor._validation is None)
        self.accuracy_lbl.setText(selftest.describe(self.monitor.store.last_selftest()))
        self.validation_lbl.setText(validation.describe(self.monitor.store.last_validation()))

    def _apply(self) -> None:
        cfg = ClassifierConfig(
            tolerance_us=int(round(self.tol.value() * 1000)),
            cutoff_us=int(round(self.cut.value() * 1000)),
            preset=self.preset.currentData(),
        )
        try:
            self.monitor.set_classifier(cfg)
        except ValueError as exc:
            QMessageBox.warning(self, "Invalid value", str(exc))

    def _run_selftest(self) -> None:
        self.selftest_btn.setEnabled(False)
        self.accuracy_lbl.setText("Running…")
        self.monitor.run_selftest()

    def _on_selftest(self, result: dict) -> None:
        self.selftest_btn.setEnabled(self.monitor.available())
        self.accuracy_lbl.setText(selftest.describe(result) + _raw_note(result))

    def _run_validation(self) -> None:
        self.validation_btn.setEnabled(False)
        self.validation_lbl.setText("Recording for 30 seconds — drum on W, A, S and D now…")
        self.monitor.start_validation(30)

    def _on_validation(self, result: dict) -> None:
        self.validation_btn.setEnabled(self.monitor.available() and self.monitor._validation is None)
        self.validation_lbl.setText(validation.describe(result) + _raw_note(result))


# ── ready panel ───────────────────────────────────────────────────────────────

class _ReadyPanel(QWidget):
    def __init__(self, ctx: AppContext, monitor: MonitorService, parent: "MovementLabPage"):
        super().__init__()
        self._ctx = ctx
        self._monitor = monitor
        self._page = parent
        self._selected = "baseline"
        self._type_cards: dict[str, _TypeCard] = {}
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 16, 28, 24)
        layout.setSpacing(0)

        # Push content to vertical centre
        layout.addStretch(1)

        # Header row: title + gear button
        hdr = QHBoxLayout()
        hdr.addWidget(label("Choose session type", "PageTitle"))
        hdr.addStretch(1)
        gear = QPushButton("⚙")
        gear.setFixedSize(34, 34)
        gear.setToolTip("Advanced settings & accuracy checks")
        gear.setStyleSheet(
            f"QPushButton {{ background: {theme.SURFACE}; color: {theme.TEXT_DIM}; "
            f"border: 1px solid {theme.BORDER}; border-radius: 7px; font-size: 14pt; }}"
            f"QPushButton:hover {{ color: {theme.TEXT}; border-color: {theme.ACCENT}; }}"
        )
        gear.clicked.connect(lambda: _GearDialog(self._monitor, self).exec())
        hdr.addWidget(gear)
        layout.addLayout(hdr)

        layout.addSpacing(12)

        # 3 session type cards
        type_row = QHBoxLayout()
        type_row.setSpacing(10)
        for key in ("baseline", "deathmatch", "warmup"):
            card = _TypeCard(key)
            self._type_cards[key] = card
            type_row.addWidget(card)
        layout.addLayout(type_row)
        self._type_cards["baseline"].set_selected(True)

        layout.addSpacing(16)

        # Config summary — simple one-liner, no card box
        self._config_lbl = QLabel("—")
        self._config_lbl.setAlignment(Qt.AlignCenter)
        self._config_lbl.setStyleSheet(f"color: {theme.TEXT_DIM}; font-size: 9.5pt;")
        layout.addWidget(self._config_lbl)

        layout.addSpacing(20)

        # Big, prominent Start button
        self._start_btn = QPushButton("▶  Start session")
        self._start_btn.setObjectName("Primary")
        self._start_btn.setFixedHeight(54)
        self._start_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._start_btn.setStyleSheet(
            f"QPushButton {{ font-size: 12pt; font-weight: 700; "
            f"background: {theme.ACCENT}; color: #04121c; border: none; border-radius: 10px; }}"
            f"QPushButton:hover {{ background: #5fc8ff; }}"
            f"QPushButton:disabled {{ background: {theme.SURFACE}; color: {theme.TEXT_DIM}; border: 1px solid {theme.BORDER}; }}"
        )
        self._start_btn.clicked.connect(self._on_start)
        layout.addWidget(self._start_btn)

        # Push from bottom
        layout.addStretch(1)

    def _on_type_clicked(self, key: str) -> None:
        self._selected = key
        for k, card in self._type_cards.items():
            card.set_selected(k == key)

    def _on_start(self) -> None:
        self._page._start_session(self._selected)

    def refresh(self) -> None:
        c = self._ctx.configs.current()
        if c:
            self._config_lbl.setText(f"Current config: {c.config.keyboard.summary()}")
        else:
            self._config_lbl.setText("No hardware config set — add one in Hardware & Settings")
        self._start_btn.setEnabled(self._monitor.available() and self._ctx.configs.current_id() is not None)


# ── active panel ──────────────────────────────────────────────────────────────

class _ActivePanel(QWidget):
    def __init__(self, ctx: AppContext, monitor: MonitorService, parent: "MovementLabPage"):
        super().__init__()
        self._ctx = ctx
        self._monitor = monitor
        self._page = parent
        self._last_offset: Optional[tuple[int, str]] = None
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 20)
        layout.setSpacing(16)

        # Header: session type badge + recording dot
        hdr = QHBoxLayout()
        hdr.addWidget(label("Movement Lab", "PageTitle"))
        hdr.addStretch(1)
        self._type_badge = QLabel("")
        self._type_badge.setObjectName("Badge")
        self._type_badge.setStyleSheet(f"background: rgba(76,194,255,0.14); color: {theme.ACCENT}; "
                                        "border: 1px solid rgba(76,194,255,0.45); border-radius:9px; "
                                        "padding:2px 9px; font-size:8.5pt; font-weight:600;")
        hdr.addWidget(self._type_badge)
        self._rec_dot = QLabel("● REC")
        self._rec_dot.setStyleSheet(f"color: {theme.BAD}; font-size: 9pt; font-weight: 600;")
        hdr.addWidget(self._rec_dot)
        layout.addLayout(hdr)

        # Big live stats row
        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self._count_card = StatCard("Transitions")
        self._offset_card = StatCard("Latest offset")
        self._direction_card = StatCard("Direction")
        for c in (self._count_card, self._offset_card, self._direction_card):
            stats_row.addWidget(c, 1)
        layout.addLayout(stats_row)

        # Key pills
        keys_card = Card()
        keys_card.body.addWidget(label("Current keys", "CardLabel"))
        keys_row = QHBoxLayout()
        keys_row.addStretch(1)
        self._pill_a = _KeyPill("A")
        self._pill_d = _KeyPill("D")
        keys_row.addWidget(self._pill_a)
        keys_row.addWidget(self._pill_d)
        keys_row.addStretch(1)
        keys_card.body.addLayout(keys_row)
        layout.addWidget(keys_card)

        # Scatter chart
        chart_card = Card()
        chart_card.body.addWidget(label("Offset history (this session)", "CardLabel"))
        self._plot = pg.PlotWidget()
        self._plot.setFixedHeight(130)
        self._plot.setMouseEnabled(x=False, y=False)
        self._plot.getAxis("left").setLabel("ms")
        self._plot.getAxis("bottom").setLabel("strafes")
        self._scatter = pg.ScatterPlotItem(size=5, pen=None)
        self._plot.addItem(self._scatter)
        self._band = pg.LinearRegionItem(
            values=(-1.0, 1.0),
            orientation="horizontal",
            movable=False,
            brush=pg.mkBrush(76, 194, 255, 20),
            pen=pg.mkPen(theme.ACCENT, width=1, style=Qt.DashLine),
        )
        self._plot.addItem(self._band)
        chart_card.body.addWidget(self._plot)
        layout.addWidget(chart_card)

        layout.addStretch(1)

        # Bottom action bar
        bar = QHBoxLayout()
        self._stop_btn = QPushButton("Stop session")
        self._stop_btn.setFixedHeight(46)
        self._stop_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self._stop_btn.setStyleSheet(
            f"QPushButton {{ background:{theme.SURFACE_2}; border:1px solid {theme.BORDER}; "
            "border-radius:6px; font-size:11pt; font-weight:600; }"
            f"QPushButton:hover {{ border-color:{theme.BAD}; color:{theme.BAD}; }}"
        )
        self._stop_btn.clicked.connect(self._on_stop)
        bar.addWidget(self._stop_btn, 1)

        gear = QPushButton("⚙")
        gear.setFixedSize(46, 46)
        gear.setToolTip("Classifier settings & accuracy checks")
        gear.clicked.connect(lambda: _GearDialog(self._monitor, self).exec())
        bar.addWidget(gear)
        layout.addLayout(bar)

    def enter(self, context_key: str) -> None:
        """Called when switching into the Active state."""
        meta = CONTEXT_META.get(context_key, {})
        self._type_badge.setText(meta.get("label", context_key.title()))
        self.reset_stats()

    def reset_stats(self) -> None:
        self._count_card.set("0", "direction switches recorded")
        self._offset_card.set("—", "overlap or gap in ms")
        self._direction_card.set("—", "")
        self._pill_a.set_down(False)
        self._pill_d.set_down(False)
        self._scatter.setData([])
        self._last_offset = None

    def _on_stop(self) -> None:
        self._page._stop_session()

    def on_key(self, code: str, down: bool) -> None:
        (self._pill_a if code == "A" else self._pill_d).set_down(down)

    def on_transition(self, tr, _session_id: int) -> None:
        self._last_offset = (tr.offset_us, tr.direction)
        self._refresh_latest()

    def on_flushed(self) -> None:
        self._refresh_chart()

    def _refresh_latest(self) -> None:
        if self._last_offset is None:
            return
        offset_us, direction = self._last_offset
        cls = classify(offset_us, self._monitor.classifier)
        color = CLASS_COLOR.get(cls, theme.NEUTRAL)
        self._offset_card.set(
            f"{abs(offset_us) / 1000:.1f} ms",
            "overlap" if offset_us < 0 else "gap",
        )
        self._offset_card.value.setStyleSheet(f"font-size:17pt; font-weight:700; color:{color};")
        dir_text = {"AD": "A → D", "DA": "D → A"}.get(direction, direction)
        self._direction_card.set(dir_text, "")

    def _refresh_chart(self) -> None:
        sid = self._monitor.session_id
        if sid is None:
            return
        offsets, dirs = self._monitor.store.for_session(sid)
        cfg = self._monitor.classifier
        recent = self._monitor.store.recent(sid, 200)
        first = max(0, len(offsets) - len(recent))
        spots = []
        for i, r in enumerate(recent):
            cls = classify(r["offset_us"], cfg)
            if cls == IGNORED:
                continue
            spots.append({"pos": (first + i + 1, r["offset_us"] / 1000), "brush": pg.mkBrush(CLASS_COLOR[cls])})
        self._scatter.setData(spots)
        tol = (0.0, 1.6) if cfg.preset == PRESET_REFERENCE else (-cfg.tolerance_us / 1000, cfg.tolerance_us / 1000)
        self._band.setRegion(tol)
        # Update count
        self._count_card.set(str(len(offsets)), "direction switches recorded")


# ── review panel ──────────────────────────────────────────────────────────────

class _ReviewPanel(QWidget):
    def __init__(self, ctx: AppContext, parent: "MovementLabPage"):
        super().__init__()
        self._ctx = ctx
        self._page = parent
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 20)
        layout.setSpacing(14)

        layout.addWidget(label("Session review", "PageTitle"))
        self._header_badge = QLabel("")
        self._header_badge.setObjectName("Badge")
        layout.addWidget(self._header_badge)

        # Stats summary row
        stats_row = QHBoxLayout()
        stats_row.setSpacing(10)
        self._n_card = StatCard("Transitions")
        self._mean_card = StatCard("Mean offset")
        self._perfect_card = StatCard("Perfect")
        for c in (self._n_card, self._mean_card, self._perfect_card):
            stats_row.addWidget(c, 1)
        layout.addLayout(stats_row)

        # Finding card
        self._finding_card = Card()
        self._finding_top = QHBoxLayout()
        self._finding_dot = QLabel("●")
        self._finding_dot.setFixedWidth(12)
        self._finding_dot.setStyleSheet(f"color:{theme.NEUTRAL}; font-size:9pt;")
        self._finding_lbl = label("FINDING", "CardLabel")
        self._finding_top.addWidget(self._finding_dot)
        self._finding_top.addWidget(self._finding_lbl)
        self._finding_top.addStretch(1)
        self._finding_card.body.addLayout(self._finding_top)
        self._finding_title = QLabel("")
        self._finding_title.setStyleSheet(f"font-size:13pt; font-weight:700; color:{theme.TEXT};")
        self._finding_title.setWordWrap(True)
        self._finding_card.body.addWidget(self._finding_title)
        self._finding_detail = label("", wrap=True)
        self._finding_detail.setStyleSheet(f"font-size:9.5pt; color:{theme.TEXT_DIM};")
        self._finding_card.body.addWidget(self._finding_detail)
        layout.addWidget(self._finding_card)

        # Suggestion card (white left border accent)
        self._sugg_card = Card(padding=0)
        sugg_inner = QHBoxLayout()
        sugg_inner.setContentsMargins(0, 0, 0, 0)
        sugg_inner.setSpacing(0)
        accent_bar = QWidget()
        accent_bar.setFixedWidth(3)
        accent_bar.setStyleSheet(f"background:{theme.ACCENT}; border-radius:2px;")
        sugg_inner.addWidget(accent_bar)
        sugg_body = QVBoxLayout()
        sugg_body.setContentsMargins(14, 14, 14, 14)
        sugg_body.setSpacing(4)
        self._sugg_lbl = label("SUGGESTION", "CardLabel")
        sugg_body.addWidget(self._sugg_lbl)
        self._sugg_title = QLabel("")
        self._sugg_title.setStyleSheet(f"font-size:12pt; font-weight:700; color:{theme.TEXT};")
        sugg_body.addWidget(self._sugg_title)
        self._sugg_detail = label("", wrap=True)
        self._sugg_detail.setStyleSheet(f"font-size:9.5pt; color:{theme.TEXT_DIM};")
        sugg_body.addWidget(self._sugg_detail)
        sugg_inner.addLayout(sugg_body)
        self._sugg_card.body.addLayout(sugg_inner)
        layout.addWidget(self._sugg_card)

        # Hypothesis disclaimer
        self._hyp_note = label(
            "Suggestions are hypotheses — one change at a time, check over 3+ sessions before deciding.",
            "Dim", wrap=True)
        self._hyp_note.setStyleSheet(f"font-size:8.5pt; color:{theme.NEUTRAL};")
        layout.addWidget(self._hyp_note)

        layout.addStretch(1)

        # Done button
        done_btn = QPushButton("Done")
        done_btn.setObjectName("Primary")
        done_btn.setFixedHeight(46)
        done_btn.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        done_btn.clicked.connect(self._page._go_ready)
        layout.addWidget(done_btn)

    def load(self, session_id: int, context_key: str, db) -> None:
        """Populate the review for the just-completed session."""
        # Pull raw strafe stats
        offsets, dirs = [], []
        try:
            store = self._page._monitor.store
            offsets, dirs = store.for_session(session_id)
        except Exception:
            pass

        cfg = self._page._monitor.classifier
        stats = summarize_by_direction(offsets, dirs, cfg)
        total = stats["all"]

        self._n_card.set(str(total.n), "direction switches")
        mean_ms = _fmt(None if total.n == 0 else
                       (sum(offsets) / len(offsets) / 1000 if offsets else None), " ms")
        self._mean_card.set(mean_ms, "overlap (−) or gap (+)")
        pct_perfect = _fmt(total.pct_perfect, "%") if total.n > 0 else "—"
        self._perfect_card.set(pct_perfect, f"of {total.n} strafes")

        # Header badge
        meta = CONTEXT_META.get(context_key, {})
        type_label = meta.get("label", context_key.title())
        self._header_badge.setText(f"Session complete · {type_label}")
        self._header_badge.setStyleSheet(
            f"background:rgba(76,194,255,0.14); color:{theme.ACCENT}; "
            "border:1px solid rgba(76,194,255,0.45); border-radius:9px; "
            "padding:3px 10px; font-size:9pt; font-weight:600;"
        )

        # Insight
        try:
            review: SessionReview = review_session(db, session_id)
        except Exception as exc:
            review = None

        if review and review.finding:
            f = review.finding
            level_color = {
                "good": theme.GOOD,
                "notice": theme.WARN,
                "investigate": theme.ACCENT,
            }.get(f.level, theme.NEUTRAL)
            self._finding_dot.setStyleSheet(f"color:{level_color}; font-size:9pt;")
            self._finding_title.setText(f.title)
            self._finding_detail.setText(f.detail)
            self._finding_card.show()
        else:
            self._finding_card.hide()

        if review and review.suggestion:
            s = review.suggestion
            if s.action == "none":
                # Still show the suggestion card — it has useful text
                accent_color = theme.NEUTRAL
            else:
                accent_color = theme.ACCENT
            # Update accent bar color
            self._sugg_title.setText(s.title)
            self._sugg_detail.setText(s.detail)
            self._hyp_note.setVisible(s.is_hypothesis)
            self._sugg_card.show()
        else:
            self._sugg_card.hide()
            self._hyp_note.hide()


# ── main page ─────────────────────────────────────────────────────────────────

_STATE_READY, _STATE_ACTIVE, _STATE_REVIEW = 0, 1, 2


class MovementLabPage(QWidget):
    """Movement Lab — 3-state flow: Ready → Active → Review."""

    def __init__(self, ctx: AppContext, monitor: MonitorService, feedback=None):
        super().__init__()
        self.setObjectName("Page")
        self._ctx = ctx
        self._monitor = monitor
        self._active_session_id: Optional[int] = None
        self._active_context: str = "baseline"

        # Stack
        self._stack = QStackedWidget()
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self._stack)

        self._ready = _ReadyPanel(ctx, monitor, self)
        self._active_panel = _ActivePanel(ctx, monitor, self)
        self._review = _ReviewPanel(ctx, self)
        self._stack.addWidget(self._ready)        # index 0
        self._stack.addWidget(self._active_panel) # index 1
        self._stack.addWidget(self._review)       # index 2

        # Wire monitor signals
        monitor.state_changed.connect(self._on_monitor_state)
        monitor.key_state.connect(self._active_panel.on_key)
        monitor.transition.connect(self._on_transition)
        monitor.flushed.connect(self._active_panel.on_flushed)

        # If a session was already active when the page opens, resume Active state
        active = ctx.sessions.active_session()
        if active and monitor.monitoring:
            self._active_session_id = active["id"]
            self._active_context = active.get("context", "baseline")
            self._active_panel.enter(self._active_context)
            self._active_panel.on_flushed()
            self._stack.setCurrentIndex(_STATE_ACTIVE)
        else:
            self._stack.setCurrentIndex(_STATE_READY)
            self._ready.refresh()

    # ── state transitions ─────────────────────────────────────────────────

    def _start_session(self, context_key: str) -> None:
        cfg_id = self._ctx.configs.current_id()
        if cfg_id is None:
            QMessageBox.warning(self, "No hardware config",
                                "Save a hardware configuration in Hardware & Settings before recording.")
            return

        # End any stray auto-created session first
        active = self._ctx.sessions.active_session()
        if active:
            self._ctx.sessions.end(active["id"])

        try:
            sid = self._ctx.sessions.start(cfg_id, context=context_key, auto_created=False)
        except Exception as exc:
            QMessageBox.warning(self, "Could not start session", str(exc))
            return

        self._active_session_id = sid
        self._active_context = context_key

        # Start monitoring if not running
        if not self._monitor.monitoring:
            try:
                self._monitor.start()
            except RuntimeError as exc:
                # Roll back the session we just created
                try:
                    self._ctx.sessions.end(sid)
                except Exception:
                    pass
                QMessageBox.warning(self, "Cannot start monitoring", str(exc))
                return

        # Wire monitor so new transitions go to this session
        self._monitor.session_changed()

        self._active_panel.enter(context_key)
        self._stack.setCurrentIndex(_STATE_ACTIVE)

    def _stop_session(self) -> None:
        self._monitor.stop()

        sid = self._active_session_id
        if sid is not None:
            try:
                self._ctx.sessions.end(sid)
            except Exception:
                pass

        self._stack.setCurrentIndex(_STATE_REVIEW)
        if sid is not None:
            self._review.load(sid, self._active_context, self._ctx.db)
        self._active_session_id = None

    def _go_ready(self) -> None:
        self._ready.refresh()
        self._stack.setCurrentIndex(_STATE_READY)

    # ── monitor signal handlers ───────────────────────────────────────────

    def _on_monitor_state(self) -> None:
        # If monitoring stopped unexpectedly while in Active state, go to Review
        if self._stack.currentIndex() == _STATE_ACTIVE and not self._monitor.monitoring:
            self._stop_session()

    def _on_transition(self, tr, session_id: int) -> None:
        self._active_panel.on_transition(tr, session_id)
        # Update transition count in real time (flushed signal handles chart)
        offsets, _ = self._monitor.store.for_session(session_id)
        self._active_panel._count_card.set(str(len(offsets) + 1), "direction switches recorded")

    def refresh(self) -> None:
        """Called when the page becomes visible."""
        if self._stack.currentIndex() == _STATE_READY:
            self._ready.refresh()
