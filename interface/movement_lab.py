"""Movement Lab (v1.07): counter-strafe telemetry, one focal point — the timing verdict split by direction.

Shows what the keyboard capture recorded, with no setup screens: sessions open
by themselves while CS2 runs (Game State Integration labels them), and a
session can still be started by hand from the header bar.

  Header    session picker (unfolds from its edge), the setup that produced the numbers, live A/D keys
  Verdict   A → D and D → A medians, every matching drill (services/movement_drill.py), the −16…+16 ms
            ruler with the other sessions on this setup as faint ticks, and the all-switch numbers
  Below     the release-to-press distribution, the per-key Wooting test gates, quiet tool buttons

Classifier settings and the physical input check open from the quiet buttons at the bottom.
Nothing here changes how strafes are captured or stored.
"""
from __future__ import annotations

from typing import Optional

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from interface import ds, theme
from interface.ds import (BODY, DUSK_TEXT, GAP_TEXT, MICRO, MINT, OVERLAP_TEXT, S1, S2, S3, S4, S5, SAFFRON, T1, T2,
                          T3, TOMATO)
from interface.setup_text import chip_line
from interface.widgets.common import Collapsible, Page, fill_table, label, make_table, short_time
from interface.widgets.instruments import CalmHistogram, Meter, Threshold, TimingRuler
from monitoring import selftest, validation
from monitoring.classify import (
    EARLY, IGNORED, LATE, PERFECT, PRESET_REFERENCE, PRESET_SYMMETRIC,
    ClassifierConfig, classify, summarize_by_direction,
)
from monitoring.service import MonitorService
from services.context import AppContext

CLASS_COLOR = {PERFECT: theme.GOOD, LATE: theme.BAD, EARLY: theme.WARN, IGNORED: theme.NEUTRAL}
HIST_RANGE_MS = 45     # distribution shows -45..+45 ms; anything beyond is counted, not drawn
HIST_BIN_MS = 3        # 30 bins; edges fall on 0, so overlap and gap never share a bar
SLIGHT_MS = 5.0        # "slight gap / slight overlap" below this distance from 0
CONTEXT_LABELS = {"match": "Match", "deathmatch": "Deathmatch", "warmup": "Warmup", "drill": "Drill",
                  "baseline": "Baseline", "free_play": "Free play", "unspecified": "Session"}


# ── small helpers ─────────────────────────────────────────────────────────────

def _fmt(v: Optional[float], suffix: str = "", digits: int = 1) -> str:
    return "—" if v is None else f"{v:.{digits}f}{suffix}"


def _timing(ms: Optional[float], cfg: ClassifierConfig) -> str:
    """A median in words: 'on target' inside the perfect tolerance, else 'x ms early' (gap) / 'x ms late' (overlap)."""
    if ms is None:
        return "—"
    if classify(int(round(ms * 1000)), cfg) == PERFECT:
        return "on target"
    return f"{abs(ms):.1f} ms {'early' if ms > 0 else 'late'}"


def _summary_html(overall: Optional[float], ad: Optional[float], da: Optional[float], cfg: ClassifierConfig) -> str:
    """One plain-English line for the selected session, built only from its medians."""
    if overall is None:
        return ""
    words = _timing(overall, cfg)
    if words == "on target":
        head = "Overall you are <b>on target</b>"
    else:
        kind = "gap" if overall > 0 else "overlap"
        size = "slight " if abs(overall) < SLIGHT_MS else ""
        head = f"Overall you are <b>{words}</b> ({size}{kind})"
    parts = [f"<b>{name}</b> is typically <b>{_timing(v, cfg)}</b>" for name, v in (("A → D", ad), ("D → A", da))
             if v is not None]
    if len(parts) == 2:
        return f"{head}: {parts[0]}, while {parts[1]}."
    return f"{head}: {parts[0]}." if parts else f"{head}."


def _describe_offset(offset_us: int) -> str:
    ms = abs(offset_us) / 1000
    return f"{ms:.1f} ms {'overlap' if offset_us < 0 else 'gap'}"


def _status_for(ms: Optional[float], cfg: ClassifierConfig) -> tuple[str, str]:
    """Folder-tab status for a median: on target = mint, gap (early) = saffron,
    slight overlap = saffron, larger overlap = tomato. Returns (status, words)."""
    if ms is None:
        return "neutral", "no data"
    words = _timing(ms, cfg)
    if words == "on target":
        return "good", words
    if ms > 0:
        return "warn", words
    return ("warn" if abs(ms) < SLIGHT_MS else "bad"), words


def _raw_note(result: dict) -> str:
    path = result.get("raw_path")
    return f"\nRaw data saved: {path}" if path else "\nRaw data could not be saved (see the log)."


# ── key pill ──────────────────────────────────────────────────────────────────

class _KeyPill(ds.Keycap):
    """Live A/D indicator drawn as a keycap; lights up mint while held."""

    def __init__(self, text: str, size: int = 30):
        super().__init__(text, "", None, size=size)

    def set_down(self, down: bool) -> None:
        self.set_state(down=down)




# ── advanced / gear dialog ────────────────────────────────────────────────────

class _GearDialog(QDialog):
    """Classifier settings + accuracy checks behind the gear button."""

    def __init__(self, monitor: MonitorService, parent: QWidget):
        super().__init__(parent)
        self.monitor = monitor
        self.setWindowTitle("Classifier and input checks")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(S4, S4, S4, S4)
        layout.setSpacing(S3)

        # 1 · classifier — one soft grouped card
        layout.addWidget(ds.micro("Classifier"))
        cls_card = ds.DCard(pad=S3, spacing=S2)
        form = QFormLayout()
        form.setHorizontalSpacing(S3)
        form.setVerticalSpacing(S2)
        self.preset = QComboBox()
        self.preset.addItem("Symmetric tolerance", PRESET_SYMMETRIC)
        self.preset.addItem("Reference tool rules", PRESET_REFERENCE)
        form.addRow(ds.t("Mode", BODY - 1, T2), self.preset)
        self.tol = QDoubleSpinBox()
        self.tol.setRange(0.5, 10.0)
        self.tol.setSingleStep(0.5)
        self.tol.setSuffix(" ms")
        form.addRow(ds.t("Tolerance (symmetric)", BODY - 1, T2), self.tol)
        self.cut = QDoubleSpinBox()
        self.cut.setRange(50, 500)
        self.cut.setSingleStep(10)
        self.cut.setSuffix(" ms")
        form.addRow(ds.t("Slow-strafe cut-off", BODY - 1, T2), self.cut)
        cls_card.body.addLayout(form)
        apply_btn = QPushButton("Apply")
        apply_btn.setObjectName("Primary")
        apply_btn.clicked.connect(self._apply)
        cls_card.body.addLayout(ds.box("h", 0, (0, 0, 0, 0), "stretch", apply_btn))
        layout.addWidget(cls_card)

        # 2 · measurement accuracy — one card, two rows split by a hairline
        layout.addWidget(ds.micro("Measurement accuracy"))
        acc = ds.DCard(pad=S3, spacing=S2)
        acc.body.addWidget(ds.t("Physical input check", BODY, T1, 600))
        acc.body.addWidget(ds.t("Drum on W, A, S, D for 30 s to measure capture timing precision.", BODY - 1, T3,
                                wrap=True))
        self.validation_lbl = ds.t("", BODY - 1, T2, wrap=True)
        acc.body.addWidget(self.validation_lbl)
        self.validation_btn = ds.QuietButton("check", "Start 30-second physical input check")
        self.validation_btn.clicked.connect(self._run_validation)
        acc.body.addWidget(self.validation_btn, 0, Qt.AlignLeft)
        acc.body.addSpacing(S1)
        acc.body.addWidget(ds.hline())
        acc.body.addSpacing(S1)
        acc.body.addWidget(ds.t("Software timing check", BODY, T1, 600))
        acc.body.addWidget(ds.t("Measures this application's own timing error (not your keyboard). Takes ~5 s, "
                                "will not run while CS2 is open.", BODY - 1, T3, wrap=True))
        self.accuracy_lbl = ds.t("", BODY - 1, T2, wrap=True)
        acc.body.addWidget(self.accuracy_lbl)
        self.selftest_btn = ds.QuietButton("routine", "Run software timing check")
        self.selftest_btn.clicked.connect(self._run_selftest)
        acc.body.addWidget(self.selftest_btn, 0, Qt.AlignLeft)
        layout.addWidget(acc)
        ds.soften(self.validation_btn, self.selftest_btn)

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
        self.selftest_btn.setEnabled(avail and selftest.ENABLED)
        if not selftest.ENABLED:
            self.selftest_btn.setToolTip(selftest.DISABLED_REASON)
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



# ── page ──────────────────────────────────────────────────────────────────────

DIR_NAME = {"AD": "A → D", "DA": "D → A"}
GHOST_SESSIONS = 8            # faint ticks: the newest other sessions on this setup
GHOST_MIN_STRAFES = 100


def _dir_words(ms: Optional[float], cfg: ClassifierConfig, key: str) -> tuple[str, str]:
    """(colour, words) for one direction's median: gap = the incoming key pressed late, overlap = the
    outgoing key lifted late."""
    if ms is None:
        return T3, "no switches"
    out_key, in_key = key[0], key[1]
    if classify(int(round(ms * 1000)), cfg) == PERFECT:
        return MINT, "on target"
    if ms > 0:
        return SAFFRON, f"gap — {in_key} pressed late"
    return TOMATO, f"overlap — {out_key} lifted late"


def _banner_headline(ms: Optional[float], cfg: ClassifierConfig) -> str:
    if ms is None:
        return "No strafes yet"
    if abs(ms) * 1000 <= cfg.tolerance_us:
        return "On target — clean counter-strafes"
    return "Leaning early — gaps between your keys" if ms > 0 else "Leaning late — your keys overlap"


class _DirectionReadout(QWidget):
    """One direction: keycaps (released → pressed), its status words, the median as the hero number."""

    def __init__(self, key: str):
        super().__init__()
        self.key = key
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(S1)
        v.setSpacing(S2)
        self.dot = ds.Dot(T3, 7)       # kept for older callers; the status reads as a capsule now
        self.dot.hide()
        self.words = QLabel("")
        v.addLayout(ds.box("h", S1, (0, 0, 0, 0), ds.Keycap(key[0], "", None, 28), ds.t("→", MICRO, T3),
                           ds.Keycap(key[1], "", None, 28), S2, self.words, "stretch"))
        self.number = ds.t("—", 40, T1, 800)
        v.addLayout(ds.box("h", S2, (0, S1, 0, 0), self.number,
                           ds.t("ms median", BODY - 1, ds.FAINT, 500), "stretch"))
        self.sub = ds.t("", MICRO + 1, ds.FAINT, mono=True)
        v.addWidget(self.sub)
        self.setToolTip(f"{key[0]} released → {key[1]} pressed. Negative = both keys down at once (overlap).")

    def show_group(self, g, cfg: ClassifierConfig, x_dir: np.ndarray) -> None:
        color, words = _dir_words(g.median_offset_ms if g.n else None, cfg, self.key)
        self.dot.set_color(color)
        ds.set_capsule(self.words, words, color)
        self.number.setText(ds.signed(g.median_offset_ms) if g.n else "—")
        if not g.n:
            self.sub.setText("")
            return
        gap = 100.0 * float(np.mean(x_dir > 0)) if x_dir.size else 0.0
        ov = 100.0 * float(np.mean(x_dir < 0)) if x_dir.size else 0.0
        spread = "—" if g.sd_offset_ms is None else f"{g.sd_offset_ms:.0f} ms"
        self.sub.setText(f"{ds.thin(g.n)} switches · {gap:.0f}% gap · {ov:.0f}% overlap · spread {spread}")


class MovementLabPage(Page):
    def __init__(self, ctx: AppContext, monitor: MonitorService, feedback=None):
        super().__init__("Movement Lab", help_text=(
            "Counter-strafe timing from your keyboard: the time between releasing one strafe key and pressing the "
            "opposite one. Negative = overlap (both keys down, late release), positive = gap. Recording runs while "
            "CS2 is open and only while you're alive and playing."))
        self.ctx = ctx
        self.monitor = monitor
        self.layout_.setContentsMargins(32, 24, 32, 24)   # breathing room: the secondary parts are folded away
        self.layout_.setSpacing(16)
        self._build_header()
        self._build_verdict()
        # secondary breakdowns fold away under two disclosures; the verdict and ruler stay in front
        page_add = self.add
        self.dist_disc = ds.Disclosure("Distribution & all-switch stats")
        self.add = lambda w, stretch=0: (self.dist_disc.body.addWidget(w), w)[1]
        try:
            self.dist_disc.body.addWidget(self.all_tile)
            self._build_distribution()
        finally:
            del self.add
        page_add(self.dist_disc)
        self.gates_disc = ds.Disclosure("Gates & diagnostics")
        self.add = lambda w, stretch=0: (self.gates_disc.body.addWidget(w), w)[1]
        try:
            self._build_perkey()
            self._build_tools()
        finally:
            del self.add
        page_add(self.gates_disc)
        # the folded parts use the same soft 18 px grouped surface as the verdict card, and capsule buttons
        for w in (self.all_tile, self.dist_card, self.perkey):
            w.setObjectName("SoftCard")
        for b in (self.tool_check, self.tool_classifier, self.tool_export, self.tool_table):
            b.setProperty("capsule", "true")

        monitor.state_changed.connect(self._on_state)
        monitor.key_state.connect(self._on_key)
        monitor.transition.connect(self._on_transition)
        monitor.flushed.connect(self._on_flushed)
        monitor.classifier_changed.connect(self._refresh_session)
        monitor.classifier_changed.connect(self._refresh_perkey)
        self.refresh()

    # ---- header: picker, setup chip, live keys ------------------------------------
    def _build_header(self) -> None:
        self.session_pick = ds.AnimatedCombo()
        self.session_pick.setObjectName("SessionPicker")
        self.session_pick.setMinimumWidth(0)
        self.session_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.session_pick.setMinimumContentsLength(32)
        self.session_pick.setToolTip("Pinned: everything on your current configuration. Below: sessions, with "
                                     "back-to-back fragments of the same game merged.")
        self.session_pick.currentIndexChanged.connect(lambda _i: self._refresh_session())
        self.add_header(self.session_pick)
        self.config_chip = self.add_header(ds.Chip("", "hardware"))

        self.pill_a = _KeyPill("A")
        self.pill_d = _KeyPill("D")
        self.latest = ds.t("—", BODY, T2, 700, mono=True)
        self.latest_detail = ds.t("", MICRO + 1, T3)
        self.latest_detail.setMaximumWidth(190)
        live = ds.box("h", S2, (0, 0, 0, 0), self.pill_a, self.pill_d, S1,
                      ds.box("v", 0, (0, 0, 0, 0), self.latest, self.latest_detail))
        self.live_card = ds.host(live)
        self.live_card.setToolTip("Live keys and the latest switch while monitoring runs.")
        self.header.addWidget(self.live_card)

    # ---- the focal point: timing verdict split by direction -------------------------
    def _build_verdict(self) -> None:
        card = ds.VerdictCard(T3, "Timing verdict · split by direction", "", soft=True)
        self.session_card = card
        top = card.add_body((S4, S4, S4, S2), S4, "h")
        self.readouts = {k: _DirectionReadout(k) for k in ("AD", "DA")}
        top.addWidget(self.readouts["AD"], 3)
        top.addWidget(ds.vline())
        top.addWidget(self.readouts["DA"], 3)
        top.addWidget(ds.vline())
        drills = QVBoxLayout()
        drills.setSpacing(S2)
        self.drill = QLabel("")   # every matching drill for the selected session (services/movement_drill.py)
        self.drill.setTextFormat(Qt.RichText)
        self.drill.setWordWrap(True)
        self.drill.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        ds.style_text(self.drill, BODY - 1, T2)
        self.drill.setMinimumWidth(380)
        drills.addWidget(self.drill)
        drills.addStretch(1)
        self.drills_box = ds.host(drills)
        top.addWidget(self.drills_box, 6)

        # the ruler is its own instrument module: an inset tile (6 px radius, 8 px from the 14 px card edge)
        card.add_body((0, S3, 0, 0), 0)
        self.ruler_tile = ds.DTile(pad=(S3, 10, S3, 8), spacing=0)
        self.ruler = TimingRuler(span=16, h=100)
        self.ruler.setToolTip("Release → press scale in ms: overlap (both keys down) on the left, gap (neither key "
                              "down) on the right. Faint ticks are your other sessions on this setup.")
        self.ruler_tile.body.addWidget(self.ruler)
        card.inset(self.ruler_tile)

        tile = ds.DTile(pad=(S3, 10, S3, 10), spacing=S2)
        self.card_n = ds.Readout("Strafes")
        self.card_perfect = ds.Readout("Within ±2 ms")
        self.sub_late = ds.Readout("Late")
        self.sub_early = ds.Readout("Early")
        self.card_overlap = ds.Readout("Overlap")
        self.card_spread = ds.Readout("Spread")
        self.card_median = ds.Readout("Median")
        row = QHBoxLayout()
        row.setSpacing(S4)
        row.addWidget(ds.micro("All switches"), 0, Qt.AlignVCenter)
        for r in (self.card_n, self.card_perfect, self.sub_late, self.sub_early, self.card_overlap, self.card_spread,
                  self.card_median):
            row.addWidget(r)
        self.summary = QLabel("")
        self.summary.setTextFormat(Qt.RichText)
        self.summary.setWordWrap(True)
        ds.style_text(self.summary, BODY - 1, T3)
        self.summary.setMinimumWidth(320)
        self.summary.setToolTip("Early = gap between releasing one key and pressing the other; late = both keys down "
                                "at once (overlap). On target = inside your perfect tolerance.")
        row.addSpacing(S2)
        row.addWidget(self.summary, 1)
        tile.body.addLayout(row)
        self.early_shot_label = ds.t("", MICRO + 1, T2, 600)
        self.early_shot_label.setToolTip("Estimated: a Mouse1 press landing shortly after a counter-strafe key "
                                         "press, timed from raw key/click events — not CS2's own accuracy model.")
        self.early_shot_label.setVisible(False)
        tile.body.addWidget(self.early_shot_label)
        self.all_tile = tile        # lives in the 'Distribution & all-switch stats' disclosure
        self.add(card)
        self.empty = ds.t("No strafes recorded yet. Play with CS2 open and they appear here.", BODY, T3, wrap=True)
        self.add(self.empty)

    def _build_distribution(self) -> None:
        head, self.hist_note = ds.section_head("Distribution · release → press, 3 ms bins")
        self.dist_title = ds.host(head)
        self.add(self.dist_title)
        card = ds.DCard(pad=12, spacing=S2)
        self.plot = CalmHistogram(h=80)
        card.body.addWidget(self.plot)
        self.dir_more = QWidget()             # opened from the tools row, so the page fits the window by default
        dl = QVBoxLayout(self.dir_more)
        dl.setContentsMargins(0, 0, 0, 0)
        self.dir_more.body = dl
        self.dir_table = make_table(["Direction", "Strafes", "Perfect", "Late", "Early", "Median"])
        self.dir_table.setMinimumHeight(0)
        self.dir_table.setFixedHeight(122)
        self.dir_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.dir_more.body.addWidget(self.dir_table)
        self.dist_card = card
        self.add(card)

    def _build_perkey(self) -> None:
        from services import wooting_suggest as W
        self.perkey_label = ds.micro("Per-key actuation test")
        self.perkey_section = ds.host(ds.box("h", S2, (0, 0, 0, 0), self.perkey_label, "stretch",
                                             ds.t("full detail in Optimizer · display only", MICRO + 1, T3)))
        self.add(self.perkey_section)
        card = ds.DCard(pad=S3, spacing=S3)
        card.setToolTip(
            f"Looks at every strafe on your current configuration. Suggests a test only when one direction is "
            f"late by more than {W.ASYMMETRY_MS:.0f} ms while the other is early by more than {W.ASYMMETRY_MS:.0f} ms, "
            f"over at least {W.MIN_SESSIONS} play sessions (day + map) and {W.MIN_STRAFES:,} strafes, with most "
            f"play sessions agreeing. Display only: apply manually in your keyboard software. " + W.EXPECTATION)
        self.perkey = card
        row = QHBoxLayout()
        row.setSpacing(S5)
        self.g_sessions, self.g_sessions_v = Meter(), ds.t("", MICRO + 1, T2, 600, mono=True)
        self.g_strafes, self.g_strafes_v = Meter(), ds.t("", MICRO + 1, T2, 600, mono=True)
        self.g_gap = Threshold(W.ASYMMETRY_MS, 0, 16, SAFFRON)
        self.g_ov = Threshold(-W.ASYMMETRY_MS, -16, 0, TOMATO)
        self.g_gap_t, self.g_gap_v = ds.micro("Gap side · needs past +8"), ds.t("", MICRO + 1, T2, 600, mono=True)
        self.g_ov_t, self.g_ov_v = ds.micro("Overlap side · needs past −8"), ds.t("", MICRO + 1, T2, 600, mono=True)
        for title, val, w, stretch in ((ds.micro("Play sessions"), self.g_sessions_v, self.g_sessions, 2),
                                       (ds.micro("Strafes"), self.g_strafes_v, self.g_strafes, 2)):
            row.addLayout(ds.box("v", S1, (0, 0, 0, 0), ds.box("h", S2, (0, 0, 0, 0), title, "stretch", val), w), stretch)
        row.addWidget(ds.vline())
        for title, val, w in ((self.g_gap_t, self.g_gap_v, self.g_gap), (self.g_ov_t, self.g_ov_v, self.g_ov)):
            row.addLayout(ds.box("v", S1, (0, 0, 0, 0), ds.box("h", S2, (0, 0, 0, 0), title, "stretch", val), w), 3)
        card.body.addLayout(row)
        self.perkey_head = ds.t("", BODY - 1, T2, wrap=True)
        card.body.addWidget(self.perkey_head)
        self.perkey_body = QLabel("")
        self.perkey_body.setTextFormat(Qt.RichText)
        self.perkey_body.setWordWrap(True)
        ds.style_text(self.perkey_body, BODY - 1, T2)
        card.body.addWidget(self.perkey_body)
        self.perkey_note = ds.t(W.EXPECTATION, MICRO + 1, T3, wrap=True)
        card.body.addWidget(self.perkey_note)
        self.add(card)

    def _build_tools(self) -> None:
        self.tool_check = ds.QuietButton("check", "Physical input check · 30 s", self._open_gear,
                                         "Press A and D for 30 s to measure your real capture timing.")
        self.tool_classifier = ds.QuietButton("sliders", "Classifier", self._open_gear)
        self.tool_export = ds.QuietButton("export", "Export CSV", self._export,
                                          "Every strafe with session, map and config, for your own analysis.")
        self.tool_table = ds.QuietButton("analytics", "Per-direction table", self._toggle_table)
        self.tool_table.setCheckable(True)
        self.tool_note = ds.t("", MICRO + 1, T3)
        self.add(ds.host(ds.box("h", S2, (0, 0, 0, 0), self.tool_check, self.tool_classifier, self.tool_export,
                                self.tool_table, S2,
                                self.tool_note, "stretch")))
        self.dir_card = ds.DCard(pad=12, spacing=0)
        self.dir_card.body.addWidget(self.dir_more)
        self.dir_card.setVisible(False)
        self.add(self.dir_card)

    def _toggle_table(self) -> None:
        self.dir_card.setVisible(self.tool_table.isChecked())

    def _open_gear(self) -> None:
        _GearDialog(self.monitor, self).exec()

    def _export(self) -> None:
        w = self.window()
        if hasattr(w, "pages"):
            w.pages["analytics"]._export("csv")
            self.tool_note.setText(w.pages["analytics"].export_status.text())

    # ---- live ------------------------------------------------------------------
    def _set_status(self) -> None:
        cfg = self.monitor.classifier
        self.tool_classifier.setText(f"Classifier · ±{cfg.tolerance_us / 1000:.1f} ms, "
                                     f"{cfg.cutoff_us / 1000:.0f} ms cut-off")
        current = self.ctx.configs.current()
        self.config_chip.set_text(chip_line(current.config) if current else "No setup saved yet")
        if not self.monitor.monitoring:
            self.latest.setText("—")
            ds.style_text(self.latest, BODY, T3, 700, mono=True)
            self.latest_detail.setText("live keys · start with CS2" if self.monitor.available()
                                       else "live keys need Windows")
            self.pill_a.set_down(False)
            self.pill_d.set_down(False)

    def _on_state(self) -> None:
        self._set_status()
        self._reload_sessions()

    def _on_key(self, code: str, down: bool) -> None:
        (self.pill_a if code == "A" else self.pill_d).set_down(down)

    def _on_transition(self, tr, _session_id: int) -> None:
        cls = classify(tr.offset_us, self.monitor.classifier)
        names = {PERFECT: "PERFECT", LATE: "LATE RELEASE", EARLY: "EARLY", IGNORED: "IGNORED"}
        self.latest.setText(names[cls])
        ds.style_text(self.latest, BODY, CLASS_COLOR[cls], 700, mono=True)
        arrow = DIR_NAME.get(tr.direction, tr.direction)
        self.latest_detail.setText(f"{_describe_offset(tr.offset_us)} · {arrow}")

    def _on_flushed(self) -> None:
        data = self.session_pick.currentData()
        live = self.monitor.session_id
        if (self.session_pick.count() == 0 or (data and data[0] == "rollup")
                or (data and data[0] == "block" and live in data[1])):
            self._reload_sessions()

    # ---- session ---------------------------------------------------------------
    def _blocks(self):
        from services import session_blocks as B
        return [b for b in B.build_blocks(self.ctx.sessions.list_sessions(limit=100_000)) if b.n_strafes > 0][:40]

    def _reload_sessions(self) -> None:
        """Picker: three pinned rollups on the current config, then clumped session blocks (display only)."""
        from services import session_blocks as B
        previous = self.session_pick.currentData()
        active = self.monitor.session_id
        current_cfg = self.ctx.configs.current_id()
        blocks = self._blocks()
        self._block_list = blocks
        # counted strafes: the same rule as every number on the page (slower than the cut-off are left out)
        cutoff = self.monitor.classifier.cutoff_us
        counted = {r["session_id"]: r["n"] for r in self.ctx.db.query(
            "SELECT session_id, COUNT(*) AS n FROM strafe_events WHERE ABS(offset_us) <= ? GROUP BY session_id",
            (cutoff,))}

        self.session_pick.blockSignals(True)
        self.session_pick.clear()
        n_rollups = 0
        if current_cfg is not None:
            for kind, name in B.ROLLUPS.items():
                n = sum(1 for o in B.strafes_for_rollup(self.ctx.db, current_cfg, kind)[0] if abs(o) <= cutoff)
                self.session_pick.addItem(f"{name} · {n:,} strafe{'' if n == 1 else 's'}", ("rollup", kind))
                n_rollups += 1
            if blocks:
                self.session_pick.insertSeparator(n_rollups)
        live_data = None
        for b in blocks:
            kind = CONTEXT_LABELS.get(b.context, "Session")
            where = f" · {b.map_name}" if b.map_name else ""
            merged = f" ({b.merged} merged)" if b.merged > 1 else ""
            flag = " · ⚑ flagged" if b.flagged else ""
            live = " · live" if active in b.session_ids else ""
            data = ("block", tuple(b.session_ids))
            if live:
                live_data = data
            n = sum(counted.get(sid, 0) for sid in b.session_ids)
            plural = "" if n == 1 else "s"
            self.session_pick.addItem(f"{short_time(b.started_at)} · {kind}{where} · {n:,} strafe{plural}"
                                      f"{merged}{flag}{live}", data)

        idx = -1
        if live_data is not None and (previous is None or previous[0] == "block"):
            idx = self.session_pick.findData(live_data)      # follow the live block
        if idx < 0 and previous is not None:
            idx = self.session_pick.findData(previous)
        if idx < 0 and previous is not None and previous[0] == "block":
            # the block grew (a new fragment joined it): keep following it by its first session
            idx = next((i for i in range(self.session_pick.count())
                        if (d := self.session_pick.itemData(i)) and d[0] == "block" and d[1][0] == previous[1][0]), -1)
        if idx < 0:
            idx = n_rollups + 1 if blocks and n_rollups else 0   # newest block
        self.session_pick.setCurrentIndex(idx)
        self.session_pick.blockSignals(False)
        self._refresh_session()

    def select_session(self, session_id: int) -> None:
        """Select the block that contains this session (from the Dashboard's 'Open in Movement Lab')."""
        for i in range(self.session_pick.count()):
            d = self.session_pick.itemData(i)
            if d and d[0] == "block" and session_id in d[1]:
                self.session_pick.setCurrentIndex(i)
                return

    def _selected_strafes(self) -> Optional[tuple[list, list]]:
        from services import session_blocks as B
        data = self.session_pick.currentData()
        if not data:
            return None
        if data[0] == "rollup":
            cfg = self.ctx.configs.current_id()
            return B.strafes_for_rollup(self.ctx.db, cfg, data[1]) if cfg is not None else None
        return B.strafes_for_sessions(self.ctx.db, list(data[1]))

    def _selected_early_shots(self) -> int:
        from services import session_blocks as B
        data = self.session_pick.currentData()
        if not data:
            return 0
        if data[0] == "rollup":
            cfg = self.ctx.configs.current_id()
            return B.early_shots_for_rollup(self.ctx.db, cfg, data[1]) if cfg is not None else 0
        return B.early_shots_for_sessions(self.ctx.db, list(data[1]))

    def _ghosts(self, cfg: ClassifierConfig) -> list:
        """Medians of the newest other sessions on the current setup, as faint ticks on the ruler."""
        from services import session_blocks as B
        current = self.ctx.configs.current_id()
        data = self.session_pick.currentData()
        chosen = set(data[1]) if data and data[0] == "block" else set()
        out = []
        n = 0
        for b in getattr(self, "_block_list", []):
            if b.config_id != current or set(b.session_ids) & chosen or b.flagged or b.n_strafes < GHOST_MIN_STRAFES:
                continue
            offsets, dirs = B.strafes_for_sessions(self.ctx.db, b.session_ids)
            g = summarize_by_direction(offsets, dirs, cfg)
            out.append((g["AD"].median_offset_ms, True, _dir_words(g["AD"].median_offset_ms, cfg, "AD")[0]))
            out.append((g["DA"].median_offset_ms, False, _dir_words(g["DA"].median_offset_ms, cfg, "DA")[0]))
            n += 1
            if n >= GHOST_SESSIONS:
                break
        self._n_ghosts = n
        return out

    def _refresh_session(self) -> None:
        selected = self._selected_strafes()
        has = bool(selected and selected[0])
        data = self.session_pick.currentData()
        self.empty.setText("No strafes in this range on your current configuration yet."
                           if data and data[0] == "rollup" else
                           "No strafes recorded yet. Play with CS2 open and they appear here.")
        for w in (self.dist_card, self.dist_title, self.session_card, self.dist_disc):
            w.setVisible(has)
        self.empty.setVisible(not has)
        if not has:
            for card in (self.card_n, self.card_perfect, self.card_median, self.card_spread, self.card_overlap):
                card.set("—")
            self.session_card.set_status(T3, "Timing verdict", "")
            self._show_drills([], "")
            self.early_shot_label.setVisible(False)
            return
        cfg = self.monitor.classifier
        offsets, dirs = selected
        groups = summarize_by_direction(offsets, dirs, cfg)
        g = groups["all"]
        keep = np.asarray([abs(o) <= cfg.cutoff_us for o in offsets], dtype=bool)
        x = np.asarray(offsets, dtype=float)[keep] / 1000.0
        d = np.asarray(dirs)[keep] if len(dirs) else np.asarray([])
        tol_ms = cfg.tolerance_us / 1000

        self.card_n.set(f"{g.n:,}")
        self.card_perfect.title.setText(f"WITHIN ±{tol_ms:g} MS")
        self.card_perfect.set(_fmt(g.pct_perfect, " %", 0))
        self.sub_late.set(_fmt(g.pct_late, " %", 0))
        self.sub_early.set(_fmt(g.pct_early, " %", 0))
        overlap_pct = 100.0 * float(np.mean(x < 0)) if x.size else None
        self.card_overlap.set(_fmt(overlap_pct, " %", 0))
        self.card_spread.set(_fmt(g.sd_offset_ms, " ms"))
        self.card_median.set(_timing(g.median_offset_ms, cfg))
        self.card_median.set_color(_status_color(g.median_offset_ms, cfg))
        self.summary.setText(_summary_html(g.median_offset_ms, groups["AD"].median_offset_ms,
                                           groups["DA"].median_offset_ms, cfg))
        if g.n > 0:
            early_n = self._selected_early_shots()
            pct = 100.0 * early_n / g.n
            self.early_shot_label.setText(f"Est. early shots: {ds.thin(early_n)} / {ds.thin(g.n)} strafes "
                                          f"({pct:.0f}%)")
            self.early_shot_label.setVisible(True)
        else:
            self.early_shot_label.setVisible(False)

        for key in ("AD", "DA"):
            self.readouts[key].show_group(groups[key], cfg, x[d == key] if d.size else np.asarray([]))
        # header colour: the worse direction (overlap beats gap beats on target)
        colors = [_dir_words(groups[k].median_offset_ms if groups[k].n else None, cfg, k)[0] for k in ("AD", "DA")]
        head = TOMATO if TOMATO in colors else (SAFFRON if SAFFRON in colors else (MINT if MINT in colors else T3))
        title = "Timing verdict · split by direction" if head != MINT else "Timing verdict · on target both ways"
        self.session_card.set_status(head, title, f"{ds.thin(g.n)} strafes counted · {g.n_ignored} slower than "
                                                  f"{cfg.cutoff_us / 1000:.0f} ms left out")

        self.dist_disc.set_summary(f"{ds.thin(g.n)} strafes · {_fmt(g.pct_perfect, ' %', 0)} within ±{tol_ms:g} ms · "
                                   f"spread {_fmt(g.sd_offset_ms, ' ms')}")
        from services.movement_drill import diagnosis, matching_drills
        drills = matching_drills(g.n, overlap_pct, g.sd_offset_ms, g.median_offset_ms,
                                 groups["AD"].median_offset_ms, groups["DA"].median_offset_ms)
        diag = diagnosis(overlap_pct, g.sd_offset_ms, g.median_offset_ms,
                         groups["AD"].median_offset_ms, groups["DA"].median_offset_ms, g.pct_perfect,
                         tol_ms=tol_ms) \
            if drills and drills[0].kind not in ("dialed", "mixed") else ""
        self._show_drills(drills, diag)

        ad_m, da_m = groups["AD"].median_offset_ms, groups["DA"].median_offset_ms
        self.ruler.set_data([("A → D", ad_m, True, _dir_words(ad_m, cfg, "AD")[0]),
                             ("D → A", da_m, False, _dir_words(da_m, cfg, "DA")[0])],
                            self._ghosts(cfg), tol_ms)

        tol = (0.0, 1.6) if cfg.preset == PRESET_REFERENCE else (-tol_ms, tol_ms)
        beyond, b_ov, b_gap = self.plot.set_data(x, tol, g.median_offset_ms)
        shown = int(x.size) - beyond
        pct = 100.0 * shown / x.size if x.size else 0
        self.hist_note.setText(f"showing {ds.thin(shown)} of {ds.thin(int(x.size))} ({pct:.0f}%) · {beyond} beyond "
                               f"±45 ms not drawn ({b_gap} gap side, {b_ov} overlap side)"
                               if beyond else f"all {ds.thin(int(x.size))} switches drawn")

        rows = []
        for key, name in DIR_NAME.items():
            dg = groups[key]
            rows.append((name, dg.n, _fmt(dg.pct_perfect, " %", 0), _fmt(dg.pct_late, " %", 0),
                         _fmt(dg.pct_early, " %", 0), _timing(dg.median_offset_ms, cfg)))
        fill_table(self.dir_table, rows)

    def _show_drills(self, drills: list, diag: str = "") -> None:
        self.drill.setVisible(bool(drills))
        if not drills:
            self.drill.setText("")
            return
        from services.movement_drill import BIAS_MINUTES, SPREAD_MINUTES
        drill_minutes = {"bias": BIAS_MINUTES, "spread": SPREAD_MINUTES}
        minutes = sum(drill_minutes.get(dr.kind, 0) for dr in drills)
        parts = [f"<div style='color:{DUSK_TEXT}; font-size:11px; font-weight:700; letter-spacing:0.9px;'>"
                 f"{'DRILLS' if len(drills) > 1 else 'DRILL'} FOR THE SELECTED SESSION · NEXT "
                 f"{minutes or 5} MIN</div>"]
        if diag:
            parts.append(f"<p style='margin-top:8px'><span style='color:{T2}'>{diag}</span></p>")
        for i, dr in enumerate(drills, 1):
            color = MINT if dr.kind == "dialed" else T1
            num = f"<span style='color:{DUSK_TEXT}; font-family:JetBrains Mono; font-weight:700'>{i}</span>&nbsp;&nbsp;" \
                if len(drills) > 1 else ""
            title = f"<b style='color:{T1}'>{dr.title}:</b> " if dr.title else ""
            parts.append(f"<p style='margin-top:6px'>{num}{title}<span style='color:{color}'>{dr.text}</span> "
                         f"<span style='color:{T3}; font-size:12px'>({dr.reason})</span></p>")
        self.drill.setText("".join(parts))
        self.drill.setToolTip("Your drill rules, applied to the selected session (from 300 strafes); every "
                              "matching rule is listed, most important first. Not a measured effect.")

    def _refresh_perkey(self) -> None:
        from services import wooting_suggest as W
        current = self.ctx.configs.current()
        visible = current is not None
        self.perkey.setVisible(visible)
        self.perkey_section.setVisible(visible)
        if not visible:
            return
        try:
            a = W.analyse(self.ctx.db, current.id, self.monitor.classifier, current.config)
            pooled = W.pooled_medians(self.ctx.db, current.id, self.monitor.classifier)
        except Exception:
            self.perkey_head.setText("Could not analyse the per-key timing (see the log).")
            self.perkey_body.setText("")
            self.perkey_note.setVisible(False)
            return
        gates = gate_values(pooled)
        self.g_sessions.set_values(pooled["n_sessions"], W.MIN_SESSIONS, max(W.MIN_SESSIONS + 2, pooled["n_sessions"]),
                                   ticks=1)
        self.g_sessions_v.setText(f"{pooled['n_sessions']} / {W.MIN_SESSIONS} {'✓' if gates['sessions'] else '✕'}")
        self.g_strafes.set_values(pooled["n_strafes"], W.MIN_STRAFES, max(W.MIN_STRAFES * 3, pooled["n_strafes"]),
                                  ticks=500)
        self.g_strafes_v.setText(f"{ds.thin(pooled['n_strafes'])} / {ds.thin(W.MIN_STRAFES)} "
                                 f"{'✓' if gates['strafes'] else '✕'}")
        ds.set_micro(self.g_gap_t, f"{gates['gap_dir']} gap · needs past +{W.ASYMMETRY_MS:g}")
        ds.set_micro(self.g_ov_t, f"{gates['ov_dir']} overlap · needs past −{W.ASYMMETRY_MS:g}")
        self.g_gap.set_value(gates["gap_ms"])
        self.g_ov.set_value(gates["ov_ms"])
        self.g_gap_v.setText(f"{ds.signed(gates['gap_ms'])} {'✓' if gates['gap'] else '✕'}")
        self.g_ov_v.setText(f"{ds.signed(gates['ov_ms'])} {'✓' if gates['overlap'] else '✕'}")
        met = sum(gates[k] for k in ("sessions", "strafes", "gap", "overlap"))
        ds.set_micro(self.perkey_label, f"Per-key actuation test · {met} of 4 gates")
        self.gates_disc.set_summary(f"per-key actuation test {met} of 4 gates · input check, classifier, export")

        self.perkey_head.setText(a.headline())
        self.perkey_head.setVisible(a.status != "not_enough")   # the meters above already say what is missing
        parts = []
        for e in a.experiments:
            alt = f"<br><span style='color:{T3}'>{e.alternative}</span>" if e.alternative else ""
            parts.append(f"<b style='color:{T1}'>{e.title}</b><br>{e.test}<br><span style='color:{T3}'>{e.why}</span>{alt}")
        self.perkey_body.setText("<br><br>".join(parts))
        self.perkey_body.setVisible(bool(parts))
        self.perkey_note.setVisible(bool(parts))

    def refresh(self) -> None:
        self._set_status()
        self._reload_sessions()
        self._refresh_perkey()


def gate_values(pooled: dict) -> dict:
    """The four per-key gates as numbers (shared with the Optimizer). The gap side is the direction with the
    larger median, the overlap side the other one; analyse() decides the same way."""
    from services import wooting_suggest as W
    ad, da = pooled["median_ad_ms"], pooled["median_da_ms"]
    if ad is not None and da is not None and da > ad:
        gap_dir, gap_ms, ov_dir, ov_ms = "D → A", da, "A → D", ad
    else:
        gap_dir, gap_ms, ov_dir, ov_ms = "A → D", ad, "D → A", da
    return {
        "sessions": pooled["n_sessions"] >= W.MIN_SESSIONS,
        "strafes": pooled["n_strafes"] >= W.MIN_STRAFES,
        "gap": gap_ms is not None and gap_ms > W.ASYMMETRY_MS,
        "overlap": ov_ms is not None and ov_ms < -W.ASYMMETRY_MS,
        "gap_dir": gap_dir, "gap_ms": gap_ms, "ov_dir": ov_dir, "ov_ms": ov_ms,
    }


def _status_color(ms: Optional[float], cfg: ClassifierConfig) -> str:
    status, _ = _status_for(ms, cfg)
    return {"good": MINT, "warn": SAFFRON, "bad": TOMATO}.get(status, T3)
