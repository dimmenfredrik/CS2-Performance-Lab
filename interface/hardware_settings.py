"""Hardware & Settings page: record the setup you are using, keep a library of
configuration snapshots, and restore earlier ones.

Important: this page records settings. It does not change hardware — no public
API exists for writing Wooting or OP1 8K V2 settings (see docs/FEASIBILITY.md).
"""
from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGridLayout, QHBoxLayout,
                               QLineEdit, QMessageBox, QPushButton, QSpinBox, QWidget)

from core.paths import data_dir
from core.settings import hardware_profiles
from cs2 import config_manager as cs2cfg
from domain.models import (MOVEMENT_KEYS, CS2Config, HardwareConfig, KeyConfig, MouseConfig, ValidationError,
                           WootingConfig)
from interface.widgets.common import Card, Page, fill_table, label, make_table, short_time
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
        for col, w in enumerate([self.label, self.actuation, self.rt, self.press, self.release, self.continuous]):
            grid.addWidget(w, row, col)
        self.rt.toggled.connect(self._sync)
        self._sync()

    def _sync(self) -> None:
        on = self.rt.isChecked() and self._enabled
        for w in (self.press, self.release, self.continuous):
            w.setEnabled(on)

    def set_enabled(self, enabled: bool) -> None:
        self._enabled = enabled
        for w in (self.actuation, self.rt):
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


def tidy_form(form: QFormLayout, max_width: int = 340) -> QFormLayout:
    for i in range(form.rowCount()):
        item = form.itemAt(i, QFormLayout.FieldRole)
        if item and item.widget() and not isinstance(item.widget(), type(label(""))):
            item.widget().setMaximumWidth(max_width)
    return form


class HardwareSettingsPage(Page):
    config_changed = Signal()

    def __init__(self, ctx: AppContext):
        super().__init__("Hardware & Settings",
                         "Record the settings you are actually using. Changing values here does NOT change your "
                         "keyboard, mouse or CS2 — apply them in Wootility, the Endgame Gear tool and CS2 first, "
                         "then save. Every saved configuration is kept permanently and can be restored.")
        self.ctx = ctx
        self._build_cs2()
        self._build_mouse()
        self._build_keyboard()
        self._build_save()
        self._build_library()
        self._build_data()
        current = ctx.configs.current()
        self.load_into_editor(current.config if current else HardwareConfig())
        self.refresh()

    # ---- editor sections ----------------------------------------------
    def _build_cs2(self) -> None:
        card = Card()
        card.body.addWidget(label("Counter-Strike 2", "SectionTitle"))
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
        self.detect_result = label("Reads your saved CS2 settings (read-only). Never edits game files.", "Dim", wrap=True)
        detect_row.addWidget(self.detect_btn)
        detect_row.addWidget(self.detect_result, 1)
        form.addRow("Sensitivity", self.sens)
        form.addRow("zoom_sensitivity_ratio", self.zoom)
        form.addRow("Resolution", self.resolution)
        form.addRow("", self.derived)
        card.body.addLayout(tidy_form(form))
        card.body.addLayout(detect_row)
        self.sens.valueChanged.connect(self._update_derived)
        self.add(card)

    def _build_mouse(self) -> None:
        card = Card()
        card.body.addWidget(label("Endgame Gear OP1 8K V2", "SectionTitle"))
        card.body.addWidget(label("Held constant during Phase 1. Unknown is a valid answer — it is better than "
                                  "guessing.", "Dim", wrap=True))
        form = QFormLayout()
        prof = hardware_profiles()["mouse"]
        self.dpi = QSpinBox()
        self.dpi.setRange(prof["dpi"]["min"], prof["dpi"]["max"])
        self.dpi.setSingleStep(50)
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
        form.addRow("DPI", self.dpi)
        form.addRow("Polling rate", self.polling)
        form.addRow("Firmware version", self.mouse_fw)
        form.addRow("Motion sync", self.motion_sync)
        form.addRow("Lift-off distance", self.lod)
        form.addRow("Angle snapping", self.angle_snap)
        form.addRow("Debounce", self.debounce)
        form.addRow("Windows pointer speed (1–20, default 10)", self.pointer)
        form.addRow("Enhance pointer precision", self.epp)
        card.body.addLayout(tidy_form(form))
        self.dpi.valueChanged.connect(self._update_derived)
        self.add(card)

    def _build_keyboard(self) -> None:
        card = Card()
        card.body.addWidget(label("Wooting 60HE+ — movement keys", "SectionTitle"))
        card.body.addWidget(label("Enter the values exactly as shown in Wootility for the profile you're using. "
                                  "Snap Tap / SOCD is intentionally not part of experiments (Valve servers kick "
                                  "for it).", "Dim", wrap=True))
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
        card.body.addWidget(host)
        for row in self.key_rows.values():
            for w in (row.actuation, row.press, row.release):
                w.valueChanged.connect(self._mirror_uniform)
            for w in (row.rt, row.continuous):
                w.toggled.connect(self._mirror_uniform)
        self.add(card)

    def _build_save(self) -> None:
        card = Card()
        card.body.addWidget(label("Save configuration", "SectionTitle"))
        row = QHBoxLayout()
        self.cfg_name = QLineEdit()
        self.cfg_name.setPlaceholderText("Name, e.g. 'Baseline — current setup'")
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
        card = Card()
        card.body.addWidget(label("Configuration library", "SectionTitle"))
        card.body.addWidget(label("All configurations ever saved. They cannot be deleted, so every past result "
                                  "stays attributable.", "Dim", wrap=True))
        self.lib_table = make_table(["ID", "Name", "Settings", "Created", "Valid trials", "Sessions", "Current"])
        card.body.addWidget(self.lib_table)
        btns = QHBoxLayout()
        self.load_btn = QPushButton("Load into editor")
        self.load_btn.clicked.connect(self._load_selected)
        self.restore_btn = QPushButton("Restore selected as current…")
        self.restore_btn.clicked.connect(self._restore_selected)
        self.restore_prev_btn = QPushButton("Restore previous working config…")
        self.restore_prev_btn.clicked.connect(self._restore_previous)
        for b in (self.load_btn, self.restore_btn, self.restore_prev_btn):
            btns.addWidget(b)
        btns.addStretch(1)
        card.body.addLayout(btns)
        card.body.addWidget(label("Configuration history", "SectionTitle"))
        self.hist_table = make_table(["When", "Event", "Configuration", "Note"])
        card.body.addWidget(self.hist_table)
        self.add(card)

    def _build_data(self) -> None:
        card = Card()
        card.body.addWidget(label("Data safety", "SectionTitle"))
        card.body.addWidget(label(f"Data folder: {data_dir()}", "Dim", wrap=True))
        self.data_size = label("", "Dim", wrap=True)
        card.body.addWidget(self.data_size)
        row = QHBoxLayout()
        b = QPushButton("Back up database now")
        b.clicked.connect(self._backup)
        row.addWidget(b)
        row.addStretch(1)
        card.body.addLayout(row)
        self.backup_status = label("A backup is also made automatically once a day when the app starts; the newest 7 are kept.", "Dim", wrap=True)
        card.body.addWidget(self.backup_status)
        self.add(card)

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
            ),
            mouse=MouseConfig(
                dpi=self.dpi.value(), polling_hz=self.polling.currentData(), firmware=self.mouse_fw.text().strip(),
                motion_sync=self.motion_sync.currentData(), lift_off_distance=self.lod.currentText(),
                angle_snapping=self.angle_snap.currentData(),
                debounce_ms=None if self.debounce.value() < 0 else round(self.debounce.value(), 2),
                windows_pointer_speed=self.pointer.value() or None,
                enhance_pointer_precision=self.epp.currentData(),
            ),
            cs2=CS2Config(sensitivity=round(self.sens.value(), 4), zoom_sensitivity_ratio=round(self.zoom.value(), 4),
                          resolution=self.resolution.text().strip()),
        )

    def load_into_editor(self, cfg: HardwareConfig) -> None:
        self.sens.setValue(cfg.cs2.sensitivity)
        self.zoom.setValue(cfg.cs2.zoom_sensitivity_ratio)
        self.resolution.setText(cfg.cs2.resolution)
        m = cfg.mouse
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
        self.uniform.blockSignals(True)
        self.uniform.setChecked(kb.is_uniform())
        self.uniform.blockSignals(False)
        for k, row in self.key_rows.items():
            row.put(kb.keys[k])
        self._sync_uniform()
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
        self.save_status.setText(f"Saved and set as current: '{stored.name}' (#{cid}).")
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
            self.save_status.setText(f"Loaded configuration #{cid} into the editor (not saved or applied).")

    def _restore(self, cid: int) -> None:
        if self.ctx.sessions.active_session():
            QMessageBox.warning(self, "Session active", "End the active session before restoring a configuration.")
            return
        target = self.ctx.configs.get(cid)
        current = self.ctx.configs.current()
        changes = target.config.diff(current.config) if current else []
        steps = "\n  ".join(changes[:25]) or "(no setting differences)"
        msg = (f"Restore '{target.name}' (#{cid}) as the current configuration?\n\n"
               f"Apply these changes on your hardware/in CS2 yourself:\n  {steps}\n\n"
               "Press Yes once they are applied.")
        if QMessageBox.question(self, "Restore configuration", msg) == QMessageBox.Yes:
            self.ctx.configs.restore(cid)
            self.load_into_editor(target.config)
            self.save_status.setText(f"Restored '{target.name}' as current.")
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
        except Exception as e:
            log.exception("Manual backup failed")
            QMessageBox.critical(self, "Backup failed", str(e))

    # ---- refresh --------------------------------------------------------
    def refresh(self) -> None:
        configs = self.ctx.configs.list_configs()
        current_id = self.ctx.configs.current_id()
        fill_table(self.lib_table, [
            (c["id"], c["name"], f"sens {c['config'].cs2.sensitivity:g} · {c['config'].mouse.dpi} DPI · "
             f"{c['config'].mouse.polling_hz} Hz · {c['config'].keyboard.summary()}",
             short_time(c["created_at"]), c["n_trials"], c["n_sessions"], "●" if c["id"] == current_id else "")
            for c in configs
        ], user_data=[c["id"] for c in configs])
        fill_table(self.hist_table, [
            (short_time(h["created_at"]), h["event_type"].replace("_", " "), f"#{h['config_id']} {h['name']}", h["note"])
            for h in self.ctx.configs.history()
        ])
        self.restore_prev_btn.setEnabled(self.ctx.configs.previous_id() is not None)
        size = self.ctx.db.size_bytes()
        n = self.ctx.db.query_one("SELECT COUNT(*) AS n FROM strafe_events")["n"]
        self.data_size.setText(f"Disk use: database {size['database'] / 1e6:.2f} MB ({n:,} strafe measurements) · "
                               f"backups {size['backups'] / 1e6:.2f} MB")
