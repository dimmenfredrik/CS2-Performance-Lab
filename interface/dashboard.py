"""Dashboard (v1.07): today's state at a glance. Only data that was recorded is shown.

  Warmup Gate     verdict (READY TO QUEUE / WARM UP n MIN / BUILDING BASELINE), three instrument gauges
                  against your own range, the sample meter and baseline pips, your routine and rule
  Today's plan    routine and your rule, one row each
  Active setup    grouped rows with the A / D keycaps; 'Update setup' as a row action
  Last session    grouped rows: the newest full session, its A → D / D → A medians, strafes counted
  Title row       small secondary actions (Leetify fetch, CSV export)

Every session is listed in Analytics → Session log; the Dashboard stays one screen with no scrolling.
"""
from __future__ import annotations

import datetime as dt
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from interface import ds, theme
from interface.ds import BODY, DUSK_TEXT, MICRO, S1, S2, S3, S4, SAFFRON, T1, T2, T3, TOMATO
from interface.setup_text import active_since, ad_line, resolution
from interface.widgets.common import Page
from monitoring.classify import summarize_by_direction
from monitoring.store import StrafeStore
from services.context import AppContext

CONTEXT_LABELS = {"match": "Match", "deathmatch": "Deathmatch", "warmup": "Warmup", "drill": "Drill",
                  "baseline": "Baseline", "free_play": "Free play", "unspecified": "—"}
CONTEXT_COLORS = {"baseline": theme.GOOD, "drill": theme.GOOD, "deathmatch": "#8FB0E6", "match": "#8FB0E6",
                  "warmup": theme.TEXT_DIM}
FULL_SESSION_STRAFES = 100   # "last full session": the newest unflagged session with at least this many strafes


class DashboardPage(Page):
    def __init__(self, ctx: AppContext, automation=None):
        super().__init__("Today", help_text="Everything here comes from recorded data. Nothing is estimated or "
                                            "filled in.")
        self.ctx = ctx
        self.store = StrafeStore(ctx.db)
        self.date_lbl = self.add_header(ds.t("", BODY, T3))
        # secondary actions: small, quiet, together on the right of the title row
        self.tool_note = ds.t("", MICRO + 1, T3)
        self.tool_leetify = self._small("Fetch Leetify matches", self._fetch_leetify,
                                        "Your last 15 matches vs older ones feed today's routine.", "leetify")
        self.tool_export = self._small("Export CSV", self._export,
                                       "Every strafe with session, map and config, for your own analysis.", "export")
        for w in (self.tool_note, self.tool_leetify, self.tool_export):
            self.header.addWidget(w)

        from interface.warmup_card import WarmupGateCard
        self.warmup_card = WarmupGateCard(ctx, automation)
        self.add(self.warmup_card)

        cols = QHBoxLayout()
        cols.setContentsMargins(0, 0, 0, 0)
        cols.setSpacing(S3)
        cols.addWidget(self._build_setup(), 1, Qt.AlignTop)
        cols.addWidget(self._build_last_session(), 1, Qt.AlignTop)
        self.add(ds.host(cols))
        self.refresh()

    @staticmethod
    def _small(text: str, on_click, tip: str, icon: str) -> QPushButton:
        b = QPushButton(text)
        b.setObjectName("Small")
        b.setIcon(ds.qicon(icon, T3, 14))
        b.setCursor(Qt.PointingHandCursor)
        b.setToolTip(tip)
        b.clicked.connect(lambda _=False: on_click())
        return b

    # ---- builders --------------------------------------------------------------
    def _build_setup(self) -> QWidget:
        g = ds.GroupSection("Active setup")
        self.setup_group = g
        self.card_keyboard = ds.GroupRow("Keyboard", "key", mono_value=True)
        self.keycaps = {k: ds.Keycap(k, "", None, 24) for k in "AD"}
        for kc in self.keycaps.values():
            self.card_keyboard.lead.addWidget(kc)
        self.card_mouse = ds.GroupRow("OP1 8K V2", "mouse", mono_value=True)
        self.card_sens = ds.GroupRow("Sensitivity", "aim", mono_value=True)
        self.card_display = ds.GroupRow("Resolution", "display", mono_value=True)
        for r in (self.card_keyboard, self.card_mouse, self.card_sens, self.card_display):
            g.add(r)
        self.tool_setup = ds.LinkRow("Update setup", lambda: self._go("hardware"), "chev_right")
        self.tool_setup.setLayoutDirection(Qt.RightToLeft)
        self.tool_setup.setToolTip("Changed something in your keyboard or mouse software, or in CS2? Save it so "
                                   "sessions are compared fairly.")
        g.add(self.tool_setup)
        return g

    def _build_last_session(self) -> QWidget:
        g = ds.GroupSection("Last full session")
        self.last_group = g
        self.last_row = ds.GroupRow("Session", "movement")
        self.last_title = self.last_row.value
        self.ad_row = ds.GroupRow("A → D", None, mono_value=True)
        self.da_row = ds.GroupRow("D → A", None, mono_value=True)
        self.dot_ad, self.dot_da = ds.Dot(SAFFRON, 7), ds.Dot(TOMATO, 7)
        self.ad_row.lead.addWidget(self.dot_ad, 0, Qt.AlignVCenter)
        self.da_row.lead.addWidget(self.dot_da, 0, Qt.AlignVCenter)
        self.last_ad, self.last_da = self.ad_row.value, self.da_row.value
        self.n_row = ds.GroupRow("Strafes counted", None, mono_value=True)
        self.last_n = self.n_row.value
        for r in (self.last_row, self.ad_row, self.da_row, self.n_row):
            g.add(r)
        self.open_btn = ds.LinkRow("Open in Movement Lab", self._open_last, "chev_right")
        self.open_btn.setLayoutDirection(Qt.RightToLeft)
        g.add(self.open_btn)
        self.no_last = ds.t("No full session yet (100+ strafes).", BODY - 1, T3)
        self.last_card = g
        self._last_session_id: Optional[int] = None
        return g

    # ---- actions ---------------------------------------------------------------
    def _main(self):
        w = self.window()
        return w if hasattr(w, "go_to") else None

    def _go(self, key: str) -> None:
        w = self._main()
        if w is not None:
            w.go_to(key)

    def _open_last(self) -> None:
        w = self._main()
        if w is None or self._last_session_id is None:
            return
        w.go_to("movement")
        w.pages["movement"].select_session(self._last_session_id)

    def _fetch_leetify(self) -> None:
        w = self._main()
        if w is None:
            return
        from services import leetify_service
        if leetify_service.load_config(self.ctx.db) is None:
            self.tool_note.setText("Leetify isn't connected yet: add your Steam64 ID and API key in Hardware.")
            w.go_to("hardware")
            return
        w.go_to("aim")
        w.pages["aim"]._sync()

    def _export(self) -> None:
        w = self._main()
        if w is None:
            return
        analytics = w.pages["analytics"]
        analytics._export("csv")
        self.tool_note.setText(analytics.export_status.text())

    # ---- refresh ---------------------------------------------------------------
    def _refresh_setup(self) -> None:
        current = self.ctx.configs.current()
        if not current:
            self.card_keyboard.set("Add your setup in Hardware")
            for r in (self.card_mouse, self.card_sens, self.card_display):
                r.set("—")
            self.setup_group.note.setText("")
            return
        cfg = current.config
        for key, kc in self.keycaps.items():
            kc.setToolTip(f"{key}: {cfg.keyboard.keys[key].actuation_mm:.2f} mm actuation")
        self.card_keyboard.title.setText(cfg.keyboard.model or "Keyboard")
        self.card_keyboard.set(ad_line(cfg))
        self.card_keyboard.setToolTip(cfg.keyboard.summary())
        self.card_mouse.set(f"{cfg.mouse.dpi} DPI · {cfg.mouse.polling_hz} Hz")
        self.card_mouse.setToolTip("As recorded in Hardware & Settings. The app does not measure DPI or polling rate.")
        self.card_sens.set(f"{cfg.cs2.sensitivity:g}", f"{cfg.edpi:g} eDPI · {cfg.cm_per_360:.1f} cm/360°")
        self.card_display.set(resolution(cfg), f"zoom ratio {cfg.cs2.zoom_sensitivity_ratio:g}")
        since = active_since(self.ctx.db, current.id)
        self.setup_group.note.setText(f"active since {since:%d %b}" if since else "")

    def _refresh_last(self, sessions: list) -> None:
        last = next((s for s in sessions if s["n_strafes"] >= FULL_SESSION_STRAFES and not s["flagged_invalid"]),
                    None)
        self.last_card.setVisible(last is not None)
        if last is None:
            self._last_session_id = None
            return
        self.last_group.note.setText(f"session #{last['id']}")
        self._last_session_id = last["id"]
        started = dt.datetime.fromisoformat(last["started_at"]).astimezone()
        kind = CONTEXT_LABELS.get(last.get("context"), "") or (last.get("game_mode") or "Session").title()
        where = f" · {last['map_name']}" if last.get("map_name") else ""
        self.last_title.setText(f"{started:%a %d %b %H:%M} · {kind}{where}")
        ds.style_text(self.last_title, BODY, T1, 600)
        offsets, dirs = self.store.for_session(last["id"])
        cfg = self.store.classifier()
        g = summarize_by_direction(offsets, dirs, cfg)
        for lb, dot, grp in ((self.last_ad, self.dot_ad, g["AD"]), (self.last_da, self.dot_da, g["DA"])):
            m = grp.median_offset_ms
            if m is None:
                lb.setText("—")
                dot.set_color(ds.FAINT)
            elif abs(m) * 1000 <= cfg.tolerance_us:
                lb.setText(f"{ds.signed(m)} ms on target")
                dot.set_color(ds.MINT)
            else:
                lb.setText(f"{ds.signed(m)} ms {'gap' if m > 0 else 'overlap'}")
                dot.set_color(SAFFRON if m > 0 else TOMATO)
        self.last_n.setText(ds.thin(g["all"].n))
        self.last_n.setToolTip(f"{g['all'].n_ignored} slower than {cfg.cutoff_us / 1000:.0f} ms left out, as in the "
                               "Movement Lab.")

    def refresh(self) -> None:
        now = dt.datetime.now()
        self.date_lbl.setText(f"{now:%A} {now.day} {now:%B}")
        self._refresh_setup()
        sessions = self.ctx.sessions.list_sessions(limit=200)
        self._refresh_last(sessions)

        self.warmup_card.refresh()
