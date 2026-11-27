"""Connects the monitoring engine to the overlay, hotkeys and sound cues.

The engine knows nothing about any of these; they are listeners. Removing this
whole package would leave monitoring and storage working unchanged.
"""
from __future__ import annotations

import logging
from dataclasses import replace
from typing import Optional

from PySide6.QtCore import QObject, Signal

from feedback import settings as fs
from feedback.hotkeys import HotkeyManager
from feedback.overlay import OverlayWindow
from feedback.sound import SoundFeedback
from monitoring.classify import IGNORED, classify, summarize_by_direction
from monitoring.service import MonitorService
from services.context import AppContext

log = logging.getLogger(__name__)

HOTKEY_OVERLAY, HOTKEY_MONITOR = 1, 2


class FeedbackController(QObject):
    settings_changed = Signal()

    def __init__(self, ctx: AppContext, monitor: MonitorService, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.monitor = monitor
        self.settings = fs.load(ctx.db)
        self.overlay = OverlayWindow()
        self.sound = SoundFeedback()
        self.hotkeys = HotkeyManager()
        self.hotkey_problems: dict[int, str] = {}
        self._last: Optional[tuple[str, int]] = None  # (direction, offset_us)

        monitor.key_state.connect(self.overlay.set_key)
        monitor.transition.connect(self._on_transition)
        monitor.flushed.connect(self._refresh_stats)
        monitor.state_changed.connect(self._on_state)
        monitor.classifier_changed.connect(self._on_classifier)
        self._apply()

    # ---- settings --------------------------------------------------------
    def update(self, **changes) -> None:
        self.settings = replace(self.settings, **changes).clamped()
        fs.save(self.ctx.db, self.settings)
        self._apply()
        self.settings_changed.emit()

    def toggle_overlay(self) -> None:
        self.update(overlay_enabled=not self.settings.overlay_enabled)

    def toggle_monitoring(self) -> None:
        if self.monitor.monitoring:
            self.monitor.stop()
            return
        try:
            self.monitor.start()
        except RuntimeError as e:
            log.warning("Hotkey could not start monitoring: %s", e)

    def _apply(self) -> None:
        s = self.settings
        self.overlay.set_monitoring(self.monitor.monitoring)
        self.overlay.apply_settings(s)
        self.sound.configure(s.sound_enabled, s.sound_volume, s.sound_on_perfect)
        self.hotkey_problems = {}
        for hotkey_id, text, cb in ((HOTKEY_OVERLAY, s.hotkey_overlay, self.toggle_overlay),
                                    (HOTKEY_MONITOR, s.hotkey_monitor, self.toggle_monitoring)):
            problem = self.hotkeys.register(hotkey_id, text, cb)
            if problem:
                self.hotkey_problems[hotkey_id] = problem
        self._refresh_stats()

    # ---- live data -------------------------------------------------------
    def _on_transition(self, tr, _session_id: int) -> None:
        cls = classify(tr.offset_us, self.monitor.classifier)
        if cls == IGNORED:
            return
        self._last = (tr.direction, tr.offset_us)
        self.overlay.set_latest(cls, tr.direction, tr.offset_us)
        self.sound.play(cls)

    def _on_classifier(self) -> None:
        if self._last is not None:
            direction, offset = self._last
            self.overlay.set_latest(classify(offset, self.monitor.classifier), direction, offset, flash=False)
        self._refresh_stats()

    def _on_state(self) -> None:
        self.overlay.set_monitoring(self.monitor.monitoring)

    def _refresh_stats(self) -> None:
        if self.settings.mode != fs.MODE_EXPANDED or not self.settings.overlay_enabled:
            return
        sid = self.monitor.session_id
        if sid is None:
            self.overlay.set_stats(None)
            return
        offsets, dirs = self.monitor.store.for_session(sid)
        self.overlay.set_stats(summarize_by_direction(offsets, dirs, self.monitor.classifier))

    def shutdown(self) -> None:
        self.hotkeys.unregister_all()
        self.overlay.close()
