"""Zero-manual-effort glue: CS2 opens -> monitoring starts; game state labels and gates recording;
the day's Warmup Gate check is stored as soon as its window closes.

    Cs2Watcher (process names) ──► MonitorService.start()/stop()
    GsiService (Valve GSI)     ──► MonitorService.recording_gate / set_game_context()
    every minute               ──► warmup_gate.record_due_check()

Passive only: see the guardrails in services/cs2_watch.py and services/gsi.py.
"""
from __future__ import annotations

import logging
import time
from typing import Optional

from PySide6.QtCore import QObject, QTimer, Signal

from services import warmup_gate
from services.context import AppContext
from services.cs2_watch import Cs2Watcher
from services.gsi import GameState, GsiService

log = logging.getLogger(__name__)

WARMUP_TICK_MS = 60 * 1000
# A new game mode / map must hold this long before the automatic session is split. Some community
# servers (e.g. aim maps) make GSI flip between 'custom' and 'deathmatch' several times a second,
# which split one sitting into hundreds of tiny sessions before this was added (fixed 19 Nov 2026).
CONTEXT_STABLE_S = 5.0


class Automation(QObject):
    status_changed = Signal()        # CS2 / game state / monitoring status changed (cheap to show)
    warmup_recorded = Signal(object) # a Warmup Gate check was stored (CheckResult)

    def __init__(self, ctx: AppContext, monitor, watcher: Optional[Cs2Watcher] = None,
                 gsi: Optional[GsiService] = None, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.monitor = monitor
        self.watcher = watcher or Cs2Watcher(parent=self)
        self.gsi = gsi or GsiService(ctx.db, parent=self)
        self.last_error = ""
        self._auto_started = False
        self._last_view: Optional[tuple] = None
        self._clock = time.monotonic
        self._applied_ctx: Optional[tuple] = None    # (context, mode, map) last handed to the monitor
        self._pending_ctx: Optional[tuple] = None
        self._pending_since = 0.0
        self._ctx_timer = QTimer(self)
        self._ctx_timer.setSingleShot(True)
        self._ctx_timer.timeout.connect(self._apply_pending)
        self._warmup_timer = QTimer(self)
        self._warmup_timer.setInterval(WARMUP_TICK_MS)
        self._warmup_timer.timeout.connect(self.tick_warmup)

    # ---- lifecycle ---------------------------------------------------------
    def start(self) -> None:
        self.gsi.start()
        self.monitor.recording_gate = self.gsi.recording_allowed
        self.gsi.state_changed.connect(self._on_state)
        self.watcher.started.connect(self._cs2_started)
        self.watcher.stopped.connect(self._cs2_stopped)
        self.watcher.start()
        self._warmup_timer.start()
        self.tick_warmup()

    def stop(self) -> None:
        self._warmup_timer.stop()
        self.watcher.stop()
        self.gsi.stop()

    # ---- CS2 process ---------------------------------------------------------
    def _cs2_started(self) -> None:
        if not self.monitor.monitoring:
            try:
                self.monitor.start()
                self._auto_started = True
                self.last_error = ""
                log.info("Monitoring started automatically (CS2 opened)")
            except RuntimeError as e:
                self.last_error = str(e)
                log.warning("Could not start monitoring automatically: %s", e)
        self.status_changed.emit()

    def _cs2_stopped(self) -> None:
        if self._auto_started and self.monitor.monitoring:
            self.monitor.stop()
            log.info("Monitoring stopped automatically (CS2 closed)")
        self._auto_started = False
        self.tick_warmup()
        self.status_changed.emit()

    # ---- game state ----------------------------------------------------------
    def _on_state(self, state: GameState) -> None:
        self._consider_context((state.session_context, state.mode, state.map_name))
        view = (state.session_context, state.map_name, state.alive_and_playing)
        if view != self._last_view:   # GSI posts up to 10x/s; only tell the UI when something visible changed
            self._last_view = view
            self.status_changed.emit()

    def _consider_context(self, ctx: tuple) -> None:
        """Hand a mode/map change to the monitor only once it has held for CONTEXT_STABLE_S."""
        if ctx[0] is None:                      # main menu: changes nothing
            return
        if self._applied_ctx is None:           # first game state: nothing to protect yet
            self._apply(ctx)
            return
        if ctx == self._applied_ctx:            # back to what's applied: drop a flicker
            self._pending_ctx = None
            self._ctx_timer.stop()
            return
        now = self._clock()
        if ctx != self._pending_ctx:
            self._pending_ctx, self._pending_since = ctx, now
            self._ctx_timer.start(int(CONTEXT_STABLE_S * 1000) + 50)
        elif now - self._pending_since >= CONTEXT_STABLE_S:
            self._apply(ctx)

    def _apply_pending(self) -> None:
        if self._pending_ctx is not None and self._clock() - self._pending_since >= CONTEXT_STABLE_S:
            self._apply(self._pending_ctx)

    def _apply(self, ctx: tuple) -> None:
        self._applied_ctx, self._pending_ctx = ctx, None
        self._ctx_timer.stop()
        self.monitor.set_game_context(*ctx)

    # ---- Warmup Gate -----------------------------------------------------------
    def tick_warmup(self) -> None:
        try:
            self.monitor.flush()  # make sure the window's strafes are in the database
            result = warmup_gate.record_due_check(self.ctx.db, int(time.time() * 1000))
        except Exception:
            log.exception("Storing the Warmup Gate check failed")
            return
        if result is not None:
            log.info("Warmup Gate %s: %s (%d strafes)", result.gate_day, result.verdict, result.measures.n)
            self.warmup_recorded.emit(result)

    # ---- status for the UI ---------------------------------------------------
    def status_text(self) -> str:
        parts = ["CS2 running" if self.watcher.running else "CS2 not running"]
        st = self.gsi.latest if self.gsi.receiving else None
        if st is not None and st.in_game:
            what = f"{st.mode or 'unknown mode'} on {st.map_name}"
            if st.map_phase == "warmup":
                what += " (warmup)"
            parts.append(what)
            parts.append("recording" if st.alive_and_playing else "paused (not alive and playing)")
        elif st is not None:
            parts.append("in menus")
        else:
            status = self.gsi.status.rstrip(".")
            parts.append(f"game state: {status[:1].lower() + status[1:]}")
        if self.watcher.running and not self.monitor.monitoring:
            parts.append(f"monitoring off{': ' + self.last_error if self.last_error else ''}")
        return " · ".join(parts)
