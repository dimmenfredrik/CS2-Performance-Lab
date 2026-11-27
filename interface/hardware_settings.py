"""Hardware & Settings page: record the setup you are using, keep a library of
configuration snapshots, and restore earlier ones.

Important: this page records settings. It does not change hardware — no public
API exists for writing Wooting or OP1 8K V2 settings (see docs/FEASIBILITY.md).
"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
                               QGridLayout, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSlider,
                               QSpinBox, QVBoxLayout, QWidget)

from core.paths import data_dir
from core.settings import hardware_profiles
from cs2 import config_manager as cs2cfg
from domain.models import (MOVEMENT_KEYS, CS2Config, HardwareConfig, KeyConfig, MouseConfig, ValidationError,
                           WootingConfig)
from interface import ds
from interface.widgets.common import Card, Collapsible, Page, fill_table, header_row, label, make_table, short_time
from interface.widgets.instruments import Travel
from services.context import AppContext

log = logging.getLogger(__name__)

TRI = [("Unknown", None), ("On", True), ("Off", False)]


def tri_combo(value: Optional[bool]) -> QComboBox:
    c = QComboBox()
    for text, v in TRI:
        c.addItem(text, v)
    set_tri(c, value)
    return c


def set_tri(c: QComboBox, value: Optional[bool]) -> None:
    c.setCurrentIndex([v for _, v in TRI].index(value))


def mm_spin(lo: float, hi: float, step: float, value: float) -> QDoubleSpinBox:
    s = QDoubleSpinBox()
    s.setRange(lo, hi)
    s.setDecimals(2)
    s.setSingleStep(step)
    s.setSuffix(" mm")
    s.setValue(value)
    return s


class _WheelGuard(QObject):
    """Installed on every spinbox, combobox and slider in the editor: scrolling the mouse wheel over one
    of them only changes its value while it actually has focus (click or Tab into it first). Otherwise the
    wheel event is handed straight to the page's own scroll area, so an idle scroll over a field never
    silently nudges a saved setting."""

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Wheel and not obj.hasFocus():
            area = obj.parentWidget()
            while area is not None and not isinstance(area, QScrollArea):
                area = area.parentWidget()
            if area is not None:
                QApplication.sendEvent(area, event)
            return True
        return False


def paired_slider(spin: QDoubleSpinBox, lo: float, hi: float, step: float) -> QWidget:
    """A compact horizontal slider next to `spin`, two-way synced (drag the slider or type the number —
    either updates the other, live). `scale` turns the float range into the integer one QSlider needs."""
    scale = max(1, round(1 / step))
    slider = QSlider(Qt.Horizontal)
    slider.setRange(round(lo * scale), round(hi * scale))
    slider.setMinimumWidth(110)
    slider.setMaximumWidth(150)
    busy = {"on": False}

    def from_spin(v: float) -> None:
        if busy["on"]:
            return
        busy["on"] = True
        slider.setValue(round(v * scale))
        busy["on"] = False

    def from_slider(v: int) -> None:
        if busy["on"]:
            return
        busy["on"] = True
        spin.setValue(v / scale)
        busy["on"] = False

    spin.valueChanged.connect(from_spin)
    slider.valueChanged.connect(from_slider)
    from_spin(spin.value())
    host = QWidget()
    row = QHBoxLayout(host)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(ds.S2)
    row.addWidget(spin)
    row.addWidget(slider, 1)
    host.slider = slider   # exposed for tests / further wiring
    return host


def pill_button(text: str, on_click) -> QPushButton:
    """A small capsule button in the existing 'Quiet' style (picked up by the page's own soften() pass —
    no new stylesheet rule)."""
    b = QPushButton(text)
    b.setObjectName("Quiet")
    b.setCursor(Qt.PointingHandCursor)
    b.setFixedHeight(28)
    b.clicked.connect(lambda _=False: on_click())
    return b


class KeyRow:
    def __init__(self, grid: QGridLayout, row: int, key: str):
        kb = hardware_profiles()["keyboard"]
        a, rt = kb["actuation_mm"], kb["rapid_trigger_sensitivity_mm"]
        self.key = key
        self._enabled = True
        self.label = label(key, "SectionTitle")
        self.actuation = mm_spin(a["min"], a["max"], a["step"], 2.0)
        self.rt = QCheckBox("Rapid Trigger")
        self.press = mm_spin(rt["min"], rt["max"], rt["step"], 0.3)
        self.release = mm_spin(rt["min"], rt["max"], rt["step"], 0.3)
        self.continuous = QCheckBox("Continuous")
        # each numeric box gets a compact inline slider beside it (same 0.10-4.00 mm range as the spinbox);
        # the grid keeps its six columns, just with a slider riding along inside the numeric ones.
        self.actuation_row = paired_slider(self.actuation, a["min"], a["max"], a["step"])
        self.press_row = paired_slider(self.press, rt["min"], rt["max"], rt["step"])
        self.release_row = paired_slider(self.release, rt["min"], rt["max"], rt["step"])
        for col, w in enumerate([self.label, self.actuation_row, self.rt, self.press_row, self.release_row,
                                 self.continuous]):
            grid.addWidget(w, row, col)
        self.rt.toggled.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        on = self.rt.isChecked() and self._enabled
        for w in (self.press_row, self.release_row, self.continuous):
            w.setEnabled(on)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        for w in (self.actuation_row, self.rt):
            w.setEnabled(enabled)
        self._sync()

    def get(self) -> KeyConfig:
        rt = self.rt.isChecked()
        return KeyConfig(
            actuation_mm=round(self.actuation.value(), 2), rapid_trigger=rt,
            rt_press_mm=round(self.press.value(), 2) if rt else None,
            rt_release_mm=round(self.release.value(), 2) if rt else None,
            continuous_rt=self.continuous.isChecked() if rt else False,
        )

    def put(self, k: KeyConfig) -> None:
        self.actuation.setValue(k.actuation_mm)
        self.rt.setChecked(k.rapid_trigger)
        if k.rt_press_mm is not None:
            self.press.setValue(k.rt_press_mm)
        if k.rt_release_mm is not None:
            self.release.setValue(k.rt_release_mm)
        self.continuous.setChecked(k.continuous_rt)
        self._sync()


def _auto_name(name: str) -> bool:
    """Names the app generated itself ('Config 19394f') say nothing; they are not shown."""
    import re
    return bool(re.fullmatch(r"Config [0-9a-f]{6}", name or ""))


def tidy_form(form: QFormLayout, max_width: int = 340) -> QFormLayout:
    for i in range(form.rowCount()):
        item = form.itemAt(i, QFormLayout.FieldRole)
        if item and item.widget() and not isinstance(item.widget(), type(label(""))):
            item.widget().setMaximumWidth(max_width)
    return form


class HardwareSettingsPage(Page):
    """v1.07 layout: the current setup as a locked-in instrument card (A / D keycaps, 0–4 mm travel, mouse and
    sensitivity specs) with its actions attached; the editor opens from 'Edit this setup'; setup history and
    app settings below."""
    config_changed = Signal()

    def __init__(self, ctx: AppContext, feedback=None):
        super().__init__("Hardware & Settings", help_text=(
            "Record the settings you actually use. Changing values here does NOT change your keyboard, mouse or "
            "CS2: apply them in your keyboard's and mouse's own configuration software and in CS2 first, then "
            "save. Every saved configuration is kept permanently and can be restored."))
        self.ctx = ctx
        self.feedback = feedback
        self.since_chip = self.add_header(ds.Chip("", ""))
        self._build_locked()

        # the editor: hidden until 'Edit this setup'
        self.editor = QWidget()
        ev = QVBoxLayout(self.editor)
        ev.setContentsMargins(0, 0, 0, 0)
        ev.setSpacing(ds.S3)
        page_add = self.add
        self.add = lambda w, stretch=0: (ev.addWidget(w, stretch), w)[1]   # builders below add into the editor
        try:
            self._build_cs2()
            self._build_mouse()
            self._build_keyboard()
            self._build_save()
        finally:
            del self.add
        page_add(self.editor)
        self.editor.setVisible(False)
        self._wheel_guard = _WheelGuard(self)
        for cls in (QAbstractSpinBox, QComboBox, QSlider):
            for w in self.editor.findChildren(cls):
                w.installEventFilter(self._wheel_guard)

        self._build_library()
        self._build_app_settings()
        # soft grouped style, as on the other tabs: 18 px cards, capsule buttons
        from PySide6.QtWidgets import QFrame as _QF
        cards = [w for w in self.findChildren(_QF) if w.objectName() == "Card"]
        buttons = [w for w in self.findChildren(QPushButton) if w.objectName() == "Quiet"]
        ds.soften(*cards, *buttons)
        from core.version import VERSION
        self.add(label(f"CS2 Performance Lab v{VERSION} · Database: {ctx.db.path}", "Caption", wrap=True))
        current = ctx.configs.current()
        self.load_into_editor(current.config if current else HardwareConfig())
        self.refresh()

    # ---- locked-in card -------------------------------------------------------
    def _build_locked(self) -> None:
        card = ds.VerdictCard(ds.MINT, "Locked in · current setup",
                              "saved settings — the app never writes to your keyboard or mouse software", soft=True)
        self.locked = card
        body = card.add_body((ds.S4, ds.S4, ds.S4, ds.S3), ds.S5, "h")
        self.travel = {}
        self.caps = {}
        for key in "AD":
            kc = ds.Keycap(key, "", None, 64)
            tr = Travel()
            self.caps[key], self.travel[key] = kc, tr
            body.addLayout(ds.box("h", ds.S3, (0, 0, 0, 0), (kc, 0), tr))
        body.addWidget(ds.vline())
        specs = QVBoxLayout()
        specs.setSpacing(ds.S2)
        self.kb_spec_label = ds.micro("Wooting 60HE+ · A and D")
        specs.addWidget(self.kb_spec_label)
        self.kb_big = ds.t("", 28, ds.T1, 800)
        self.kb_line = ds.t("", ds.BODY, ds.T2, wrap=True)
        specs.addWidget(self.kb_big)
        specs.addWidget(self.kb_line)
        specs.addSpacing(ds.S3)
        specs.addWidget(ds.micro("Endgame Gear OP1 8K V2 · CS2"))
        self.spec_edpi = ds.t("", 28, ds.T1, 800)
        self.spec_dpi = ds.t("", ds.BODY + 2, ds.T2, 700, mono=True)
        self.spec_cm = ds.t("", ds.BODY + 2, ds.T2, 700, mono=True)
        self.spec_hz = ds.t("", ds.BODY + 2, ds.T2, 700, mono=True)
        specs.addLayout(ds.box("h", ds.S5, (0, 0, 0, 0),
                               ds.box("v", 2, (0, 0, 0, 0), self.spec_edpi, ds.t("eDPI", ds.MICRO + 1, ds.T3)),
                               ds.box("v", 2, (0, 0, 0, 0), self.spec_dpi, ds.t("DPI · sens", ds.MICRO + 1, ds.T3)),
                               ds.box("v", 2, (0, 0, 0, 0), self.spec_cm, ds.t("per 360°", ds.MICRO + 1, ds.T3)),
                               ds.box("v", 2, (0, 0, 0, 0), self.spec_hz, ds.t("polling", ds.MICRO + 1, ds.T3)),
                               "stretch"))
        specs.addStretch(1)
        body.addLayout(specs, 1)
        # the setup's own actions: an inset footer, concentric with the card
        foot = ds.DTile(pad=(ds.S2, ds.S2, ds.S3, ds.S2), spacing=0)
        self.edit_setup_btn = ds.QuietButton("sliders", "Edit this setup", lambda: self.set_editing(not self.editor.isVisible()))
        self.detect_quick = ds.QuietButton("check", "Detect from CS2 config", self._detect_quick,
                                           "Reads your saved CS2 settings (read-only). Never edits game files.")
        self.input_check = ds.QuietButton("hardware", "Physical input check", self._input_check)
        self.locked_note = ds.t("Saving a change starts a new setup — its sessions are compared separately.",
                                ds.MICRO + 1, ds.T3)
        foot.body.addLayout(ds.box("h", ds.S2, (0, 0, 0, 0), self.edit_setup_btn, self.detect_quick, self.input_check,
                                   "stretch", self.locked_note))
        card.inset(foot)
        self.add(card)
        self.empty_setup = ds.t("No setup saved yet. Press 'Edit this setup', enter what you use, then save.",
                                ds.BODY, ds.T3, wrap=True)
        self.add(self.empty_setup)

    def set_editing(self, on: bool) -> None:
        self.editor.setVisible(on)
        self.edit_setup_btn.setText("Close editor" if on else "Edit this setup")

    def _detect_quick(self) -> None:
        self.set_editing(True)
        self.detect_cs2()

    def _input_check(self) -> None:
        w = self.window()
        if hasattr(w, "_open_tune"):
            w._open_tune()

    def _refresh_locked(self) -> None:
        from interface.setup_text import active_since, key_line
        current = self.ctx.configs.current()
        self.locked.setVisible(current is not None)
        self.empty_setup.setVisible(current is None)
        if current is None:
            self.since_chip.set_text("No setup saved yet")
            return
        cfg = current.config
        kb = cfg.keyboard
        ds.set_micro(self.kb_spec_label, f"{kb.model or 'Keyboard'} · A and D")
        if not kb.is_magnetic():
            for key in "AD":
                self.caps[key].set_state(sub="")
                self.travel[key].set_values(None, None, None)
            self.kb_big.setText(kb.model or "Standard mechanical")
            self.kb_line.setText("Fixed-actuation switches — no per-key travel or Rapid Trigger to record.")
        else:
            for key in "AD":
                k = kb.keys[key]
                self.caps[key].set_state(sub=f"{k.actuation_mm:.2f}")
                rt = k.rapid_trigger and k.rt_press_mm is not None and k.rt_release_mm is not None
                self.travel[key].set_values(k.actuation_mm, k.rt_press_mm if rt else None, k.rt_release_mm if rt else None)
            a, d = kb.keys["A"], kb.keys["D"]
            if a.actuation_mm == d.actuation_mm:
                self.kb_big.setText(f"{a.actuation_mm:.2f} mm actuation")
            else:
                self.kb_big.setText(f"A {a.actuation_mm:.2f} · D {d.actuation_mm:.2f} mm")
            same_wasd = kb.is_uniform()
            if a == d:
                line = key_line(a).split(" · ", 1)[1] if " · " in key_line(a) else ""
                self.kb_line.setText(("Rapid Trigger " + line.replace("RT ", "") if line.startswith("RT ") else line)
                                     + (" · same on W A S D" if same_wasd else ""))
            else:
                self.kb_line.setText(f"A {key_line(a)}\nD {key_line(d)}")
        self.spec_edpi.setText(f"{cfg.edpi:g}")
        self.spec_dpi.setText(f"{cfg.mouse.dpi} · {cfg.cs2.sensitivity:g}")
        self.spec_cm.setText(f"{cfg.cm_per_360:.1f} cm")
        self.spec_hz.setText(f"{cfg.mouse.polling_hz} Hz")
        since = active_since(self.ctx.db, current.id)
        n = self.ctx.db.query_one("SELECT COUNT(*) AS n FROM sessions WHERE config_id = ?", (current.id,))["n"]
        self.since_chip.set_text((f"Active since {since:%d %b} · " if since else "") + f"{n} session{'s' if n != 1 else ''}")

    # ---- editor sections ----------------------------------------------
    def _build_cs2(self) -> None:
        card = Card()
        card.body.addLayout(header_row("Counter-Strike 2"))
        form = QFormLayout()
        self.sens = QDoubleSpinBox()
        self.sens.setRange(0.01, 8.0)
        self.sens.setDecimals(4)
        self.sens.setSingleStep(0.01)
        self.zoom = QDoubleSpinBox()
        self.zoom.setRange(0.01, 3.0)
        self.zoom.setDecimals(4)
        self.resolution = QLineEdit()
        self.resolution.setPlaceholderText("e.g. 1280x960 stretched / 1920x1080")
        self.derived = label("", "Dim")
        detect_row = QHBoxLayout()
        self.detect_btn = QPushButton("Detect from CS2 config files")
        self.detect_btn.clicked.connect(self.detect_cs2)
        self.detect_btn.setToolTip("Reads your saved CS2 settings (read-only). Never edits game files.")
        self.detect_result = label("", "Caption", wrap=True)
        detect_row.addWidget(self.detect_btn)
        detect_row.addWidget(self.detect_result, 1)
        self.sens_row = paired_slider(self.sens, 0.20, 3.00, 0.01)
        self.sens_slider = self.sens_row.slider
        form.addRow("Sensitivity", self.sens_row)
        form.addRow("zoom_sensitivity_ratio", self.zoom)
        form.addRow("Resolution", self.resolution)
        form.addRow("", self.derived)
        card.body.addLayout(tidy_form(form))
        card.body.addLayout(detect_row)
        self.sens.valueChanged.connect(self._update_derived)
        self.add(card)

    def _build_mouse(self) -> None:
        card = Card()
        card.body.addLayout(header_row("Endgame Gear OP1 8K V2", help_text=(
            "Held constant during Phase 1. 'Unknown' is a valid answer and better than guessing.")))
        form = QFormLayout()
        prof = hardware_profiles()["mouse"]
        self.mouse_model = QComboBox()
        self.mouse_model.setEditable(True)
        self.mouse_model.addItems(["Endgame Gear OP1 8K V2", "Endgame Gear XM2we", "Logitech G Pro X Superlight 2",
                                   "Razer Viper V3 Pro", "Zowie EC2-C"])
        self.dpi = QSpinBox()
        self.dpi.setRange(prof["dpi"]["min"], prof["dpi"]["max"])
        self.dpi.setSingleStep(50)
        dpi_row = QHBoxLayout()
        dpi_row.setSpacing(ds.S2)
        dpi_row.addWidget(self.dpi)
        self.dpi_presets = {}
        for preset in (400, 800, 1600, 3200):
            btn = pill_button(str(preset), (lambda p=preset: self.dpi.setValue(p)))
            self.dpi_presets[preset] = btn
            dpi_row.addWidget(btn)
        dpi_row.addStretch(1)
        self.polling = QComboBox()
        for hz in prof["polling_rates_hz"]:
            self.polling.addItem(f"{hz} Hz", hz)
        self.mouse_fw = QLineEdit()
        self.motion_sync = tri_combo(None)
        self.lod = QComboBox()
        self.lod.addItems(prof["lift_off_distance_options"])
        self.angle_snap = tri_combo(None)
        self.debounce = QDoubleSpinBox()
        self.debounce.setRange(-1, 50)
        self.debounce.setSpecialValueText("Unknown")
        self.debounce.setSuffix(" ms")
        self.pointer = QSpinBox()
        self.pointer.setRange(0, 20)
        self.pointer.setSpecialValueText("Unknown")
        self.epp = tri_combo(None)
        form.addRow("Mouse model", self.mouse_model)
        form.addRow("DPI", dpi_row)
        form.addRow("Polling rate", self.polling)
        card.body.addLayout(tidy_form(form))
        self.mouse_advanced = Collapsible("Advanced mouse details")
        adv = QFormLayout()
        adv.addRow("Firmware version", self.mouse_fw)
        adv.addRow("Motion sync", self.motion_sync)
        adv.addRow("Lift-off distance", self.lod)
        adv.addRow("Angle snapping", self.angle_snap)
        adv.addRow("Debounce", self.debounce)
        adv.addRow("Windows pointer speed (1–20, default 10)", self.pointer)
        adv.addRow("Enhance pointer precision", self.epp)
        self.mouse_advanced.body.addLayout(tidy_form(adv))
        card.body.addWidget(self.mouse_advanced)
        self.dpi.valueChanged.connect(self._update_derived)
        self.add(card)

    def _build_keyboard(self) -> None:
        card = Card()
        head = header_row("Wooting 60HE+ · movement keys", help_text=(
            "Enter the values exactly as shown in your keyboard's configuration software for the profile "
            "you're using. Snap Tap / SOCD is intentionally not part of experiments (Valve servers kick for it)."))
        self.kb_header_label = head.itemAt(0).widget()
        card.body.addLayout(head)
        vendor_row = QHBoxLayout()
        vendor_row.setSpacing(ds.S2)
        self.kb_model = QComboBox()
        self.kb_model.setEditable(True)
        self.kb_model.addItems(["Wooting 60HE+", "Razer Huntsman V3 Pro", "SteelSeries Apex Pro", "DrunkDeer",
                               "Other Hall Effect", "Standard Mechanical Keyboard"])
        self.kb_switch = QComboBox()
        self.kb_switch.addItem("Magnetic / Hall Effect", "magnetic")
        self.kb_switch.addItem("Standard Mechanical", "mechanical")
        vendor_row.addWidget(label("Keyboard model", "Dim"))
        vendor_row.addWidget(self.kb_model, 1)
        vendor_row.addWidget(label("Switch type", "Dim"))
        vendor_row.addWidget(self.kb_switch)
        card.body.addLayout(vendor_row)
        self.kb_mechanical_note = ds.t(
            "Standard mechanical keyboards have fixed actuation — there's no per-key travel or Rapid Trigger to "
            "tune here. The Optimizer will suggest Movement Lab drills instead.", ds.BODY - 1, ds.T3, wrap=True)
        card.body.addWidget(self.kb_mechanical_note)
        meta_row = QHBoxLayout()
        meta_row.setSpacing(ds.S3)
        self.kb_split_rt = QCheckBox("Split RT sensitivity (press / release independent)")
        self.kb_split_rt.setChecked(True)
        self.kb_split_rt.setToolTip("Uncheck if your driver only exposes one Rapid Trigger slider — press and "
                                    "release are then kept identical here instead of set independently.")
        self.kb_split_rt.toggled.connect(self._on_split_rt_toggled)
        self.kb_socd = QCheckBox("SOCD / Snap Tap active")
        self.kb_socd.setToolTip("Metadata only, for honest record-keeping — sessions saved under this setup are "
                                "tagged, so a Snap Tap period doesn't silently skew counter-strafe comparisons.")
        meta_row.addWidget(self.kb_split_rt)
        meta_row.addWidget(self.kb_socd)
        meta_row.addStretch(1)
        card.body.addLayout(meta_row)
        top = QHBoxLayout()
        self.uniform = QCheckBox("Same settings for W, A, S, D")
        self.uniform.setChecked(True)
        self.uniform.toggled.connect(self._sync_uniform)
        self.profile_slot = QSpinBox()
        self.profile_slot.setRange(0, 4)
        self.profile_slot.setSpecialValueText("Not stored on-board")
        self.profile_slot.setPrefix("On-board profile ")
        self.kb_fw = QLineEdit()
        self.kb_fw.setPlaceholderText("Firmware version")
        top.addWidget(self.uniform)
        top.addStretch(1)
        top.addWidget(self.profile_slot)
        top.addWidget(self.kb_fw)
        card.body.addLayout(top)
        host = QWidget()
        grid = QGridLayout(host)
        grid.setContentsMargins(0, 6, 0, 0)
        for col, h in enumerate(["Key", "Actuation", "", "RT press", "RT release", ""]):
            grid.addWidget(label(h, "Dim"), 0, col)
        self.key_rows = {k: KeyRow(grid, i + 1, k) for i, k in enumerate(MOVEMENT_KEYS)}
        self.kb_grid_host = host
        card.body.addWidget(host)
        for row in self.key_rows.values():
            for w in (row.actuation, row.press, row.release):
                w.valueChanged.connect(self._mirror_uniform)
            for w in (row.rt, row.continuous):
                w.toggled.connect(self._mirror_uniform)
            self._wire_split_rt(row)
        self.kb_model.currentTextChanged.connect(self._sync_switch_type)
        self.kb_switch.currentIndexChanged.connect(self._sync_switch_type)
        self._sync_switch_type()
        self.add(card)

    def _wire_split_rt(self, row: "KeyRow") -> None:
        """While 'Split RT sensitivity' is unchecked, this row's press and release stay identical — for a
        driver that only exposes one Rapid Trigger slider. Two-way synced, same guarded pattern as paired_slider."""
        busy = {"on": False}

        def from_press(v: float) -> None:
            if busy["on"] or self.kb_split_rt.isChecked():
                return
            busy["on"] = True
            row.release.setValue(v)
            busy["on"] = False

        def from_release(v: float) -> None:
            if busy["on"] or self.kb_split_rt.isChecked():
                return
            busy["on"] = True
            row.press.setValue(v)
            busy["on"] = False

        row.press.valueChanged.connect(from_press)
        row.release.valueChanged.connect(from_release)

    def _on_split_rt_toggled(self, checked: bool) -> None:
        if not checked:   # unified now: snap every row's release to match its press right away
            for row in self.key_rows.values():
                row.release.setValue(row.press.value())

    def _sync_switch_type(self, *_args) -> None:
        mechanical = self.kb_switch.currentData() == "mechanical"
        model = self.kb_model.currentText().strip() or WootingConfig().model
        self.kb_header_label.setText(f"{model} · movement keys".upper())
        self.kb_grid_host.setVisible(not mechanical)
        self.kb_mechanical_note.setVisible(mechanical)

    def _build_save(self) -> None:
        card = Card()
        card.body.addLayout(header_row("Save configuration", help_text=(
            "Saves the values above as your current configuration. A name is optional: configurations are shown "
            "by their key values, e.g. '0.35mm · RT 0.70/0.40 · 600 eDPI'.")))
        row = QHBoxLayout()
        self.cfg_name = QLineEdit()
        self.cfg_name.setPlaceholderText("Name (optional)")
        self.cfg_notes = QLineEdit()
        self.cfg_notes.setPlaceholderText("Notes (optional)")
        self.save_btn = QPushButton("Save as current configuration")
        self.save_btn.setObjectName("Primary")
        self.save_btn.clicked.connect(self.save_current)
        row.addWidget(self.cfg_name, 2)
        row.addWidget(self.cfg_notes, 3)
        row.addWidget(self.save_btn)
        card.body.addLayout(row)
        self.save_status = label("", "Dim", wrap=True)
        card.body.addWidget(self.save_status)
        self.add(card)

    def _build_library(self) -> None:
        # folds away like the other tabs' secondary lists; the header carries the count
        self.lib_disc = ds.Disclosure("Setup history", "")
        self.add(self.lib_disc)
        card = Card()
        card.body.addWidget(ds.t("Every saved setup keeps its own sessions; none can be deleted.", ds.MICRO + 1, ds.T3))
        self.lib_table = make_table(["Configuration", "Details", "Name", "Created", "Sessions", "Current"])
        card.body.addWidget(self.lib_table)
        btns = QHBoxLayout()
        btns.setSpacing(ds.S2)
        self.load_btn = ds.QuietButton("sliders", "Load into editor", self._load_selected)
        self.restore_btn = ds.QuietButton("check", "Restore selected as current…", self._restore_selected)
        self.restore_prev_btn = ds.QuietButton("routine", "Restore previous working setup…", self._restore_previous)
        for b in (self.load_btn, self.restore_btn, self.restore_prev_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        card.body.addLayout(btns)
        self.history_fold = Collapsible("Change log")
        self.hist_table = make_table(["When", "Event", "Configuration", "Note"])
        self.history_fold.body.addWidget(self.hist_table)
        card.body.addWidget(self.history_fold)
        self.lib_disc.body.addWidget(card)
        self.lib_card = card

    def _build_app_settings(self) -> None:
        head, _ = ds.section_head("App settings")
        self.add_layout(head)
        card = Card(padding=ds.S3)
        card.body.setSpacing(0)

        def small(text: str, on_click) -> QPushButton:
            b = QPushButton(text)
            b.setObjectName("Small")
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False: on_click())
            return b

        def row(title: str, fold: Optional[Collapsible] = None, action: Optional[QPushButton] = None):
            """One settings row: title, value, and (for an editable row) a small Edit button that opens the
            row's panel underneath — the fold's own '▸ title' line is hidden so each fact is one row."""
            value = ds.t("", ds.BODY - 1, ds.T3)
            if fold is not None:
                fold.toggle.hide()
                fold.body.setContentsMargins(0, 0, 0, ds.S2)
                action = small("Edit", fold.toggle.toggle)
                fold.toggle.toggled.connect(lambda on, b=action: b.setText("Done" if on else "Edit"))
            line = ds.box("h", ds.S3, (0, 10, 0, 10), ds.t(title, ds.BODY - 1, ds.T1, 600), "stretch", value,
                          action)
            card.body.addLayout(line)
            if fold is not None:
                card.body.addWidget(fold)
            return value

        self.ov_fold = Collapsible("Overlay, hotkeys and sound")
        if self.feedback is not None:
            from interface.feedback_panel import FeedbackPanel
            self.feedback_panel = FeedbackPanel(self.feedback)
            self.ov_fold.body.addWidget(self.feedback_panel)
            self.feedback.settings_changed.connect(self._refresh_app_settings)
        self.ov_value = row("Overlay", self.ov_fold if self.feedback is not None else None)
        card.body.addWidget(ds.hline())
        self.snd_value = row("Sound")
        card.body.addWidget(ds.hline())
        self.gsi_value = row("CS2 integration")
        card.body.addWidget(ds.hline())
        from interface.leetify_card import LeetifyConnectionCard
        self.leetify_card = LeetifyConnectionCard(self.ctx)
        self.leetify_fold = Collapsible("Steam64 ID and API key")
        self.leetify_fold.body.addWidget(self.leetify_card)
        self.lt_value = row("Leetify", self.leetify_fold)
        card.body.addWidget(ds.hline())
        self.data_value = row("Data", action=small("Back up now", self._backup))
        self.data_size = self.data_value          # one line: disk use (set in refresh)
        self.backup_status = label("", "Caption", wrap=True)
        card.body.addWidget(self.backup_status)
        self.backup_status.hide()                 # shown once a backup has been written
        self.add(card)

    def _refresh_app_settings(self) -> None:
        import json as _json
        if self.feedback is not None:
            s = self.feedback.settings
            self.ov_value.setText(f"{'On' if s.overlay_enabled else 'Off'} · {s.mode} · {s.opacity:.0%} opacity · "
                                  f"toggle {s.hotkey_overlay}")
            self.snd_value.setText(f"On · {s.sound_volume} %" if s.sound_enabled else "Off")
        else:
            self.ov_value.setText("—")
            self.snd_value.setText("—")
        row = self.ctx.db.query_one("SELECT value FROM user_settings WHERE key = 'gsi'")
        try:
            port = _json.loads(row["value"]).get("port") if row else None
        except (ValueError, AttributeError):
            port = None
        self.gsi_value.setText(f"Game-state integration on port {port} · live status on the Dashboard" if port
                               else "Game-state integration sets itself up when CS2 is found")
        from services import leetify_service
        cfg = leetify_service.load_config(self.ctx.db)
        info = leetify_service.last_sync(self.ctx.db)
        if cfg is None:
            self.lt_value.setText("Not connected")
        elif info:
            import datetime as _dt
            when = _dt.datetime.fromtimestamp(info["at"]).strftime("%d %b %H:%M")
            self.lt_value.setText(f"Connected · last sync {when}" + ("" if info.get("ok") else " (failed)"))
        else:
            self.lt_value.setText("Connected · not synced yet")
        self.data_value.setToolTip("Daily automatic backup; the newest 7 are kept.")

    # ---- editor <-> model ---------------------------------------------
    def _sync_uniform(self) -> None:
        uniform = self.uniform.isChecked()
        for k in ("A", "S", "D"):
            self.key_rows[k].set_enabled(not uniform)
        self._mirror_uniform()

    def _mirror_uniform(self) -> None:
        if not self.uniform.isChecked():
            return
        src = self.key_rows["W"].get()
        for k in ("A", "S", "D"):
            row = self.key_rows[k]
            for w in (row.actuation, row.press, row.release, row.rt, row.continuous):
                w.blockSignals(True)
            row.put(src)
            for w in (row.actuation, row.press, row.release, row.rt, row.continuous):
                w.blockSignals(False)

    def editor_config(self) -> HardwareConfig:
        return HardwareConfig(
            keyboard=WootingConfig(
                keys={k: r.get() for k, r in self.key_rows.items()},
                onboard_profile=self.profile_slot.value() or None,
                firmware=self.kb_fw.text().strip(),
                model=self.kb_model.currentText().strip() or WootingConfig().model,
                switch_type=self.kb_switch.currentData() or WootingConfig().switch_type,
                split_rt=self.kb_split_rt.isChecked(),
                socd_active=self.kb_socd.isChecked(),
            ),
            mouse=MouseConfig(
                dpi=self.dpi.value(), polling_hz=self.polling.currentData(), firmware=self.mouse_fw.text().strip(),
                motion_sync=self.motion_sync.currentData(), lift_off_distance=self.lod.currentText(),
                angle_snapping=self.angle_snap.currentData(),
                debounce_ms=None if self.debounce.value() < 0 else round(self.debounce.value(), 2),
                windows_pointer_speed=self.pointer.value() or None,
                enhance_pointer_precision=self.epp.currentData(),
                model=self.mouse_model.currentText().strip() or MouseConfig().model,
            ),
            cs2=CS2Config(sensitivity=round(self.sens.value(), 4), zoom_sensitivity_ratio=round(self.zoom.value(), 4),
                          resolution=self.resolution.text().strip()),
        )

    def load_into_editor(self, cfg: HardwareConfig) -> None:
        self.sens.setValue(cfg.cs2.sensitivity)
        self.zoom.setValue(cfg.cs2.zoom_sensitivity_ratio)
        self.resolution.setText(cfg.cs2.resolution)
        m = cfg.mouse
        self.mouse_model.setCurrentText(m.model)
        self.dpi.setValue(m.dpi)
        idx = self.polling.findData(m.polling_hz)
        self.polling.setCurrentIndex(max(idx, 0))
        self.mouse_fw.setText(m.firmware)
        set_tri(self.motion_sync, m.motion_sync)
        self.lod.setCurrentText(m.lift_off_distance)
        set_tri(self.angle_snap, m.angle_snapping)
        self.debounce.setValue(-1 if m.debounce_ms is None else m.debounce_ms)
        self.pointer.setValue(m.windows_pointer_speed or 0)
        set_tri(self.epp, m.enhance_pointer_precision)
        kb = cfg.keyboard
        self.profile_slot.setValue(kb.onboard_profile or 0)
        self.kb_fw.setText(kb.firmware)
        self.kb_model.setCurrentText(kb.model)
        idx = self.kb_switch.findData(kb.switch_type)
        self.kb_switch.setCurrentIndex(max(idx, 0))
        self.kb_split_rt.blockSignals(True)
        self.kb_split_rt.setChecked(kb.split_rt)
        self.kb_split_rt.blockSignals(False)
        self.kb_socd.setChecked(kb.socd_active)
        self.uniform.blockSignals(True)
        self.uniform.setChecked(kb.is_uniform())
        self.uniform.blockSignals(False)
        for k, row in self.key_rows.items():
            row.put(kb.keys[k])
        self._sync_uniform()
        self._sync_switch_type()
        self._update_derived()

    def _update_derived(self) -> None:
        try:
            cfg = HardwareConfig(mouse=MouseConfig(dpi=self.dpi.value()), cs2=CS2Config(sensitivity=self.sens.value()))
            self.derived.setText(f"eDPI {cfg.edpi:g} · {cfg.cm_per_360:.2f} cm per 360° · "
                                 f"{cfg.cs2.sensitivity * cfg.cs2.m_yaw:.4f}° per count")
        except (ZeroDivisionError, AttributeError):
            self.derived.setText("")

    # ---- actions --------------------------------------------------------
    def detect_cs2(self) -> None:
        try:
            found = cs2cfg.detect()
        except Exception as e:  # filesystem edge cases must never crash the app
            log.exception("CS2 detection failed")
            self.detect_result.setText(f"Detection failed: {e}")
            return
        if not found:
            self.detect_result.setText("No CS2 user config found (Steam not found, or CS2 has not saved settings yet). "
                                       "Enter your sensitivity manually.")
            return
        d = found[0]
        extra = f" ({len(found)} files found; using the most recently modified)" if len(found) > 1 else ""
        if d.sensitivity is None:
            self.detect_result.setText(f"Found {d.path.name} for account {d.account_id}, but it has no 'sensitivity' "
                                       f"entry — CS2 may be using its default. Enter it manually.{extra}")
            return
        answer = QMessageBox.question(
            self, "Use detected sensitivity?",
            f"Found sensitivity {d.sensitivity:g} in\n{d.path}\n(last modified {d.modified:%Y-%m-%d %H:%M}).{extra}\n\n"
            "Fill it into the editor? (Nothing is saved until you press Save.)")
        if answer == QMessageBox.Yes:
            self.sens.setValue(d.sensitivity)
            if d.zoom_sensitivity_ratio is not None:
                self.zoom.setValue(d.zoom_sensitivity_ratio)
            self.detect_result.setText(f"Filled from {d.path.name} (account {d.account_id}).")

    def save_current(self) -> None:
        try:
            cfg = self.editor_config()
            cfg.validate()
        except ValidationError as e:
            QMessageBox.warning(self, "Invalid settings", str(e))
            return
        current = self.ctx.configs.current()
        if current and current.config.content_hash == cfg.content_hash:
            self.save_status.setText("These settings are identical to the current configuration — nothing to save.")
            return
        changes = cfg.diff(current.config) if current else ["(first configuration)"]
        if self.ctx.sessions.active_session():
            QMessageBox.warning(self, "Session active", "End the active session before changing configuration — a "
                                                        "session must use exactly one configuration.")
            return
        msg = ("Have you already applied these settings to your keyboard, mouse and CS2?\n\n"
               "This app records them; it does not change hardware.\n\nChanges:\n  " + "\n  ".join(changes[:25]))
        if QMessageBox.question(self, "Confirm configuration", msg) != QMessageBox.Yes:
            return
        cid = self.ctx.configs.save_and_set_current(cfg, self.cfg_name.text(), self.cfg_notes.text())
        stored = self.ctx.configs.get(cid)
        self.save_status.setText(f"Saved and set as current: {stored.config.label}.")
        self.cfg_name.clear()
        self.cfg_notes.clear()
        self.refresh()
        self.config_changed.emit()

    def _selected_id(self) -> Optional[int]:
        rows = self.lib_table.selectionModel().selectedRows()
        if not rows:
            QMessageBox.information(self, "Select a configuration", "Select a configuration in the table first.")
            return None
        return self.lib_table.item(rows[0].row(), 0).data(Qt.UserRole)

    def _load_selected(self) -> None:
        cid = self._selected_id()
        if cid is not None:
            self.load_into_editor(self.ctx.configs.get(cid).config)
            self.save_status.setText(f"Loaded {self.ctx.configs.label(cid)} into the editor (not saved or applied).")

    def _restore(self, cid: int) -> None:
        if self.ctx.sessions.active_session():
            QMessageBox.warning(self, "Session active", "End the active session before restoring a configuration.")
            return
        target = self.ctx.configs.get(cid)
        current = self.ctx.configs.current()
        changes = target.config.diff(current.config) if current else []
        steps = "\n  ".join(changes[:25]) or "(no setting differences)"
        msg = (f"Restore {target.config.label} as the current configuration?\n\n"
               f"Apply these changes on your hardware/in CS2 yourself:\n  {steps}\n\n"
               "Press Yes once they are applied.")
        if QMessageBox.question(self, "Restore configuration", msg) == QMessageBox.Yes:
            self.ctx.configs.restore(cid)
            self.load_into_editor(target.config)
            self.save_status.setText(f"Restored {target.config.label} as current.")
            self.refresh()
            self.config_changed.emit()

    def _restore_selected(self) -> None:
        cid = self._selected_id()
        if cid is not None:
            self._restore(cid)

    def _restore_previous(self) -> None:
        prev = self.ctx.configs.previous_id()
        if prev is None:
            QMessageBox.information(self, "Nothing to restore", "There is no previous configuration yet.")
            return
        self._restore(prev)

    def _backup(self) -> None:
        try:
            path = self.ctx.db.backup(reason="manual")
            self.backup_status.setText(f"Backup written: {path}")
            self.backup_status.show()
        except Exception as e:
            log.exception("Manual backup failed")
            QMessageBox.critical(self, "Backup failed", str(e))

    # ---- refresh --------------------------------------------------------
    def refresh(self) -> None:
        configs = self.ctx.configs.list_configs()
        current_id = self.ctx.configs.current_id()
        self.lib_table.setMinimumHeight(0)
        fill_table(self.lib_table, [
            (c["label"], f"sens {c['config'].cs2.sensitivity:g} · {c['config'].mouse.dpi} DPI · "
             f"{c['config'].mouse.polling_hz} Hz",
             "" if _auto_name(c["name"]) else c["name"],
             short_time(c["created_at"]), c["n_all_sessions"], "●" if c["id"] == current_id else "")
            for c in configs
        ], user_data=[c["id"] for c in configs])
        self.lib_disc.set_summary(f"{len(configs)} saved setup{'s' if len(configs) != 1 else ''} · load, restore, "
                                  "change log")
        t = self.lib_table
        t.setFixedHeight(t.horizontalHeader().height() + 38 * max(min(len(configs), 8), 1) + 4)
        labels = {c["id"]: c["label"] for c in configs}
        fill_table(self.hist_table, [
            (short_time(h["created_at"]), h["event_type"].replace("_", " "), labels.get(h["config_id"], h["name"]),
             h["note"])
            for h in self.ctx.configs.history()
        ])
        self.leetify_card.refresh()
        self._refresh_locked()
        self._refresh_app_settings()
        self.restore_prev_btn.setEnabled(self.ctx.configs.previous_id() is not None)
        size = self.ctx.db.size_bytes()
        n = self.ctx.db.query_one("SELECT COUNT(*) AS n FROM strafe_events")["n"]
        self.data_size.setText(f"Database {size['database'] / 1e6:.1f} MB · {n:,} strafes · backups "
                               f"{size['backups'] / 1e6:.1f} MB".replace(",", " "))
