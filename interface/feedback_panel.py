"""Settings card for the overlay, hotkeys and sound cues (shown on the Movement Lab page)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (QCheckBox, QComboBox, QGridLayout, QKeySequenceEdit, QPushButton, QSlider, QWidget)

from feedback.controller import HOTKEY_MONITOR, HOTKEY_OVERLAY, FeedbackController
from feedback.settings import MODE_EXPANDED, MODE_MINIMAL
from interface.widgets.common import Card, label


def _slider(lo: int, hi: int) -> QSlider:
    s = QSlider(Qt.Horizontal)
    s.setRange(lo, hi)
    s.setMinimumWidth(180)
    return s


class FeedbackPanel(Card):
    def __init__(self, feedback: FeedbackController):
        super().__init__()
        self.fb = feedback
        self._loading = False
        self.body.addWidget(label("Overlay, hotkeys and sound", "SectionTitle"))
        self.body.addWidget(label(
            "The overlay is a normal always-on-top window. It shows over CS2 in Fullscreen Windowed or Windowed "
            "mode; Windows does not allow anything to draw over exclusive Fullscreen. Position and size follow the "
            "screen resolution, so it stays in the same place at 1280×960 and 1024×768. Sound cues work in every "
            "display mode.", "Dim", wrap=True))

        host = QWidget()
        g = QGridLayout(host)
        g.setContentsMargins(0, 6, 0, 0)
        g.setHorizontalSpacing(14)
        g.setVerticalSpacing(8)
        g.setColumnStretch(3, 1)

        self.enabled = QCheckBox("Show overlay")
        self.mode = QComboBox()
        self.mode.addItem("Minimal — latest result and A/D keys", MODE_MINIMAL)
        self.mode.addItem("Expanded — plus session statistics", MODE_EXPANDED)
        self.pos_x, self.pos_y = _slider(0, 100), _slider(0, 100)
        self.scale, self.opacity = _slider(50, 300), _slider(15, 100)
        self.x_val, self.y_val, self.scale_val, self.opacity_val = (label("", "Dim") for _ in range(4))
        self.stretch = QCheckBox("I play 4:3 stretched — draw the overlay narrower so it looks normal")
        self.hk_overlay, self.hk_monitor = QKeySequenceEdit(), QKeySequenceEdit()
        for e in (self.hk_overlay, self.hk_monitor):
            e.setMaximumSequenceLength(1)
            e.setMaximumWidth(220)
        self.hk_apply = QPushButton("Apply hotkeys")
        self.hk_status = label("", "Dim", wrap=True)
        self.sound = QCheckBox("Sound cues (low tone = late, high tone = early)")
        self.sound_perfect = QCheckBox("Also a short tick for perfect")
        self.volume = _slider(0, 100)
        self.volume_val = label("", "Dim")
        self.sound_test = QPushButton("Play the three sounds")

        r = 0
        g.addWidget(self.enabled, r, 0)
        g.addWidget(self.mode, r, 1, 1, 2)
        for name, slider, val in (("Horizontal position", self.pos_x, self.x_val), ("Vertical position", self.pos_y, self.y_val),
                                  ("Size", self.scale, self.scale_val), ("Opacity", self.opacity, self.opacity_val)):
            r += 1
            g.addWidget(label(name), r, 0)
            g.addWidget(slider, r, 1)
            g.addWidget(val, r, 2)
        r += 1
        g.addWidget(self.stretch, r, 0, 1, 4)
        r += 1
        g.addWidget(label("Hotkey: show / hide overlay"), r, 0)
        g.addWidget(self.hk_overlay, r, 1)
        r += 1
        g.addWidget(label("Hotkey: monitoring on / off"), r, 0)
        g.addWidget(self.hk_monitor, r, 1)
        g.addWidget(self.hk_apply, r, 2)
        r += 1
        g.addWidget(self.hk_status, r, 0, 1, 4)
        r += 1
        g.addWidget(self.sound, r, 0, 1, 2)
        g.addWidget(self.sound_perfect, r, 2, 1, 2)
        r += 1
        g.addWidget(label("Volume"), r, 0)
        g.addWidget(self.volume, r, 1)
        g.addWidget(self.volume_val, r, 2)
        g.addWidget(self.sound_test, r, 3, Qt.AlignLeft)
        self.body.addWidget(host)

        self.enabled.toggled.connect(lambda v: self._set(overlay_enabled=v))
        self.mode.currentIndexChanged.connect(lambda _i: self._set(mode=self.mode.currentData()))
        self.pos_x.valueChanged.connect(lambda v: self._set(x=v / 100))
        self.pos_y.valueChanged.connect(lambda v: self._set(y=v / 100))
        self.scale.valueChanged.connect(lambda v: self._set(scale=v / 100))
        self.opacity.valueChanged.connect(lambda v: self._set(opacity=v / 100))
        self.stretch.toggled.connect(lambda v: self._set(compensate_stretch=v))
        self.hk_apply.clicked.connect(self._apply_hotkeys)
        self.sound.toggled.connect(lambda v: self._set(sound_enabled=v))
        self.sound_perfect.toggled.connect(lambda v: self._set(sound_on_perfect=v))
        self.volume.sliderReleased.connect(lambda: self._set(sound_volume=self.volume.value()))
        self.volume.valueChanged.connect(lambda v: self.volume_val.setText(f"{v} %"))
        self.sound_test.clicked.connect(self._test_sound)
        feedback.settings_changed.connect(self.load)
        self.load()

    def _set(self, **changes) -> None:
        if not self._loading:
            self.fb.update(**changes)

    def _apply_hotkeys(self) -> None:
        self.fb.update(hotkey_overlay=self.hk_overlay.keySequence().toString(QKeySequence.PortableText),
                       hotkey_monitor=self.hk_monitor.keySequence().toString(QKeySequence.PortableText))

    def _test_sound(self) -> None:
        from PySide6.QtCore import QTimer
        from monitoring.classify import EARLY, LATE, PERFECT
        snd = self.fb.sound
        was = (snd.enabled, snd.on_perfect)
        snd.configure(True, self.volume.value(), True)
        for i, cls in enumerate((LATE, EARLY, PERFECT)):
            QTimer.singleShot(i * 450, lambda c=cls: snd.play(c))
        QTimer.singleShot(1500, lambda: snd.configure(was[0], self.fb.settings.sound_volume, was[1]))

    def load(self) -> None:
        s = self.fb.settings
        self._loading = True
        try:
            self.enabled.setChecked(s.overlay_enabled)
            self.mode.setCurrentIndex(self.mode.findData(s.mode))
            self.pos_x.setValue(round(s.x * 100))
            self.pos_y.setValue(round(s.y * 100))
            self.scale.setValue(round(s.scale * 100))
            self.opacity.setValue(round(s.opacity * 100))
            self.stretch.setChecked(s.compensate_stretch)
            self.hk_overlay.setKeySequence(QKeySequence(s.hotkey_overlay))
            self.hk_monitor.setKeySequence(QKeySequence(s.hotkey_monitor))
            self.sound.setChecked(s.sound_enabled)
            self.sound_perfect.setChecked(s.sound_on_perfect)
            self.volume.setValue(s.sound_volume)
        finally:
            self._loading = False
        self.x_val.setText(f"{round(s.x * 100)} % from the left")
        self.y_val.setText(f"{round(s.y * 100)} % from the top")
        self.scale_val.setText(f"{round(s.scale * 100)} %")
        self.opacity_val.setText(f"{round(s.opacity * 100)} %")
        self.volume_val.setText(f"{s.sound_volume} %")
        problems = self.fb.hotkey_problems
        if not self.fb.hotkeys.supported:
            self.hk_status.setText("Hotkeys work on Windows only.")
        elif problems:
            names = {HOTKEY_OVERLAY: "Overlay hotkey", HOTKEY_MONITOR: "Monitoring hotkey"}
            self.hk_status.setText(" · ".join(f"{names[k]}: {v}" for k, v in problems.items()))
        else:
            self.hk_status.setText("Hotkeys active. While this app runs, these combinations are not passed on to "
                                   "CS2, so choose ones you don't use in game. Clear a field to disable it.")
