"""The single monitoring engine used by every part of the app.

    capture process ──► MonitorService ──► database (batched, one writer)
                                   └────► Qt signals (Movement Lab live view, later the overlay)

Everything that displays strafe data listens to this one object; nothing else
collects key events.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer, Signal

from monitoring import diagnostics, selftest, validation
from monitoring.classify import ClassifierConfig
from monitoring.capture import CaptureProcess, capture_available
from monitoring.detector import LEFT, RIGHT, Transition, TransitionDetector
from monitoring.early_shot import MOUSE1, EarlyShotDetector
from monitoring.store import StrafeStore
from services.context import AppContext

log = logging.getLogger(__name__)

FLUSH_INTERVAL_MS = 1000


class MonitorService(QObject):
    state_changed = Signal()                 # monitoring started/stopped, capture ready, error
    key_state = Signal(str, bool)            # "A"/"D", is_down  (for the live key indicators)
    transition = Signal(object, int)         # Transition, session_id  (emitted immediately)
    flushed = Signal()                       # new rows were written to the database
    selftest_finished = Signal(object)       # result dict
    validation_finished = Signal(object)     # result dict (physical input check)
    classifier_changed = Signal()            # tolerance / cut-off / preset changed

    _message = Signal(object)                # capture-thread → main-thread bridge
    _selftest_done = Signal(object)          # self-test thread → main-thread bridge

    def __init__(self, ctx: AppContext, capture_factory: Optional[Callable] = None, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.store = StrafeStore(ctx.db)
        self.classifier = self.store.classifier()
        self._validation: Optional[dict] = None  # {"times": [...], "down": {...}, "started_capture": bool}
        self.detector = TransitionDetector()
        self.early_shot = EarlyShotDetector()
        self.monitoring = False
        self.capture_ready = False
        self.last_error = ""
        self.session_id: Optional[int] = None
        self._session_is_auto = False
        # Optional source of "may I record right now?": True / False, or None = unknown (record as before).
        # Set to the Game State Integration service, so strafes count only while alive and playing.
        self.recording_gate: Optional[Callable[[], Optional[bool]]] = None
        self.skipped_not_playing = 0
        # (context, game_mode, map_name) for automatically opened sessions; updated from game state.
        self._game: tuple[str, Optional[str], Optional[str]] = ("free_play", None, None)
        self._buffer: list[tuple] = []
        self._early_shot_buffer: list[tuple] = []
        self._anchor: Optional[tuple[float, int]] = None  # (wall ms, monotonic µs) at the same instant
        self._selftest_events: Optional[list[tuple[bool, int]]] = None
        self._capture = (capture_factory or CaptureProcess)(self._message.emit)
        self._message.connect(self._on_message)
        self._selftest_done.connect(self._finish_selftest)
        self._timer = QTimer(self)
        self._timer.setInterval(FLUSH_INTERVAL_MS)
        self._timer.timeout.connect(self.flush)

    # ---- availability ----------------------------------------------------
    @staticmethod
    def available() -> bool:
        return capture_available()

    # ---- start / stop ----------------------------------------------------
    def start(self) -> None:
        """Start monitoring. Raises RuntimeError with a user-readable reason if it can't."""
        if self.monitoring:
            return
        if self.ctx.configs.current_id() is None:
            raise RuntimeError("Save your current configuration in Hardware & Settings first, so every "
                               "measurement can be tied to the settings it was made with.")
        self.last_error = ""
        self.detector.reset()
        self.early_shot.reset()
        self._capture.start()
        self.monitoring = True
        self._timer.start()
        log.info("Monitoring started")
        self.state_changed.emit()

    def stop(self) -> None:
        if not self.monitoring and not self._capture.running:
            return
        self.monitoring = False
        self._timer.stop()
        self.flush()
        self._capture.stop()
        self.capture_ready = False
        self._end_auto_session()
        log.info("Monitoring stopped")
        self.state_changed.emit()

    def session_changed(self) -> None:
        """Call when the user starts or ends a session, so the next strafe goes to the right one."""
        self.flush()
        self.session_id = None
        self._session_is_auto = False

    # ---- incoming data ---------------------------------------------------
    def _on_message(self, msg: tuple) -> None:
        kind = msg[0]
        if kind == "key":
            self.feed_event(msg[1], msg[2], msg[3])
        elif kind == "ready":
            self.capture_ready = True
            self._anchor = (time.time() * 1000.0, msg[3])
            log.info("Capture ready (pid %s, timer %s Hz)", msg[1], msg[2])
            self.state_changed.emit()
        elif kind == "error":
            self.last_error = msg[1]
            log.error("Capture error: %s", msg[1])
            self.state_changed.emit()
        elif kind == "stopped":
            if self.monitoring:  # ended without being asked to
                self.last_error = self.last_error or "The capture process stopped unexpectedly."
                self.monitoring = False
                self._timer.stop()
                self.flush()
                self._end_auto_session()
            self.capture_ready = False
            self.state_changed.emit()

    def feed_event(self, code: str, down: bool, t_us: int) -> None:
        """One key event. Public so tests (and later the Wooting source) can drive the engine."""
        if code == "F24":
            if self._selftest_events is not None:
                self._selftest_events.append((down, t_us))
            return
        if self._validation is not None and code in ("W", "A", "S", "D"):
            held = self._validation["down"]
            if held.get(code) != down:  # skip auto-repeat: Windows generates those, not the keyboard
                held[code] = down
                self._validation["times"].append(t_us)
        if code == MOUSE1:
            if down and self.monitoring:
                offset_us = self.early_shot.on_shot(t_us)
                if offset_us is not None:
                    self._record_early_shot(t_us, offset_us)
            return
        if code not in (LEFT, RIGHT) or not self.monitoring:
            return
        self.early_shot.on_key(code, down, t_us)
        was_down = self.detector.is_down(code)
        tr = self.detector.feed(code, down, t_us)
        if was_down != down:
            self.key_state.emit(code, down)
        if tr is not None:
            self._record(tr)

    def _record(self, tr: Transition) -> None:
        if self.recording_gate is not None:
            try:
                allowed = self.recording_gate()
            except Exception:
                log.exception("Recording gate failed; recording anyway")
                allowed = None
            if allowed is False:  # dead, spectating, in a menu, typing or in buy time
                self.skipped_not_playing += 1
                return
        try:
            sid = self._ensure_session()
        except Exception as e:
            self.last_error = str(e)
            log.exception("Could not open a session for monitoring")
            self.state_changed.emit()
            return
        if self._anchor is None:
            self._anchor = (time.time() * 1000.0, tr.t_us)
        wall_ms = int(self._anchor[0] + (tr.t_us - self._anchor[1]) / 1000.0)
        self._buffer.append((sid, wall_ms, tr.direction, tr.offset_us, tr.prev_hold_us))
        self.transition.emit(tr, sid)

    def _record_early_shot(self, t_us: int, offset_us: int) -> None:
        if self.recording_gate is not None:
            try:
                allowed = self.recording_gate()
            except Exception:
                log.exception("Recording gate failed; recording early shot anyway")
                allowed = None
            if allowed is False:  # dead, spectating, in a menu, typing or in buy time
                return
        try:
            sid = self._ensure_session()
        except Exception as e:
            self.last_error = str(e)
            log.exception("Could not open a session for monitoring")
            self.state_changed.emit()
            return
        if self._anchor is None:
            self._anchor = (time.time() * 1000.0, t_us)
        wall_ms = int(self._anchor[0] + (t_us - self._anchor[1]) / 1000.0)
        self._early_shot_buffer.append((sid, wall_ms, offset_us, self.early_shot.window_us))

    def _ensure_session(self) -> int:
        if self.session_id is not None:
            return self.session_id
        active = self.ctx.sessions.active_session()
        if active:
            self.session_id, self._session_is_auto = active["id"], bool(active["auto_created"])
        else:
            # Created only when the first strafe arrives, so idle monitoring leaves no empty sessions.
            context, mode, map_name = self._game
            notes = f"Automatic: {mode} on {map_name}" if map_name else "Free monitoring"
            self.session_id = self.ctx.sessions.start(
                self.ctx.configs.current_id(), stage="unassigned", notes=notes,
                context=context, auto_created=True, game_mode=mode, map_name=map_name)
            self._session_is_auto = True
            self.state_changed.emit()
        return self.session_id

    def set_game_context(self, context: Optional[str], mode: Optional[str], map_name: Optional[str]) -> None:
        """What CS2 says is being played. A change of mode, map or warmup/live closes the automatic
        session, so the next strafe opens one labelled correctly. Sessions the user started are left alone.
        context None (main menu) changes nothing: the next game decides."""
        if context is None:
            return
        new = (context, mode, map_name)
        if new == self._game:
            return
        self._game = new
        if self.session_id is not None and self._session_is_auto:
            self.flush()
            self._end_auto_session()
            self.state_changed.emit()

    def _end_auto_session(self) -> None:
        if self.session_id is not None and self._session_is_auto:
            active = self.ctx.sessions.active_session()
            if active and active["id"] == self.session_id:
                self.ctx.sessions.end(self.session_id)
        self.session_id = None
        self._session_is_auto = False

    def flush(self) -> None:
        if self._buffer:
            rows, self._buffer = self._buffer, []
            try:
                self.store.insert_batch(rows)
            except Exception:
                log.exception("Writing %d strafe measurements failed; keeping them for the next attempt", len(rows))
                self._buffer = rows + self._buffer
            else:
                self.flushed.emit()
        if self._early_shot_buffer:
            rows, self._early_shot_buffer = self._early_shot_buffer, []
            try:
                self.store.insert_early_shot_batch(rows)
            except Exception:
                log.exception("Writing %d early-shot measurements failed; keeping them for the next attempt",
                              len(rows))
                self._early_shot_buffer = rows + self._early_shot_buffer
            else:
                self.flushed.emit()

    # ---- interpretation settings ------------------------------------------
    def set_classifier(self, cfg: ClassifierConfig) -> None:
        self.store.save_classifier(cfg)  # validates
        self.classifier = cfg
        self.classifier_changed.emit()

    # ---- physical input check (real key presses) ---------------------------
    def start_validation(self, seconds: int = 30) -> None:
        """Collect real W/A/S/D key events for `seconds`, then analyse their timing grid."""
        if self._validation is not None:
            return
        started_capture = not self._capture.running
        if started_capture:
            self._capture.start()
        self._validation = {"times": [], "down": {}, "started_capture": started_capture}
        QTimer.singleShot(seconds * 1000, self.finish_validation)

    def finish_validation(self) -> None:
        if self._validation is None:
            return
        state, self._validation = self._validation, None
        result = validation.analyse(state["times"])
        path = diagnostics.save("physical_input_check", {"key_event_times_us": state["times"]}, dict(result))
        result["raw_path"] = str(path) if path else ""
        if state["started_capture"] and not self.monitoring:
            self._capture.stop()
            self.capture_ready = False
        try:
            self.store.save_validation(result)
        except Exception:
            log.exception("Saving the physical input check failed")
        log.info("Physical input check: %s", validation.describe(result))
        self.validation_finished.emit(result)
        self.state_changed.emit()

    # ---- software timing check (generated key presses) ---------------------
    def run_selftest(self) -> None:
        """Measure capture timing accuracy. Result arrives through selftest_finished."""
        if self._selftest_events is not None:
            return
        if not selftest.ENABLED:
            self.selftest_finished.emit({"n_sent": 0, "n_matched": 0, "note": selftest.DISABLED_REASON})
            return
        if selftest.cs2_is_running():
            self.selftest_finished.emit({"n_sent": 0, "n_matched": 0, "note":
                                         "CS2 is running. The self-test generates key presses (F24), so close CS2 "
                                         "first and run it again."})
            return
        started_capture = not self._capture.running
        if started_capture:
            self._capture.start()
        self._selftest_events = []

        def work() -> None:
            deadline = time.time() + 5
            while not self.capture_ready and time.time() < deadline:
                time.sleep(0.05)
            sent = selftest.inject() if self.capture_ready else []
            time.sleep(0.3)  # let the last events arrive
            self._selftest_done.emit((sent, started_capture))

        threading.Thread(target=work, name="selftest", daemon=True).start()

    def _finish_selftest(self, payload) -> None:
        sent, started_capture = payload
        received, self._selftest_events = self._selftest_events or [], None
        result = selftest.analyse(sent, received)
        path = diagnostics.save("software_timing_check",
                                {"sent_down_up_us": [list(p) for p in sent],
                                 "captured_isdown_time_us": [[bool(d), t] for d, t in received]}, dict(result))
        result["raw_path"] = str(path) if path else ""
        if not sent and not result["note"]:
            result["note"] = "The capture process did not become ready, so nothing was measured."
        if started_capture and not self.monitoring:
            self._capture.stop()
            self.capture_ready = False
        try:
            self.store.save_selftest(result)
        except Exception:
            log.exception("Saving the self-test result failed")
        log.info("Self-test: %s", selftest.describe(result))
        self.selftest_finished.emit(result)
        self.state_changed.emit()
