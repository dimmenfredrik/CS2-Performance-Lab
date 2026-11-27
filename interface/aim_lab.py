"""Aim Lab (v1.07): your Leetify matches with one calm aim accent (amber).

  Verdict    last 15 matches vs the 15 before: Leetify rating as the hero, the top takeaway from the
             Warmup Routine's own trend check, and three instrument gauges (now = needle, before = hollow tick)
  Chart      Leetify rating, one tick per match, the two windows bracketed with their dates and averages
  By setup   aligned table; a setup gets averages only with 15+ matches
  Matches    the match list, folded

Leetify's API has no per-match aim rating (only a profile average), so the per-match headline is the
Leetify rating. The Leetify connection lives in Hardware & Settings. Sync logic is unchanged from v1.06.
"""
from __future__ import annotations

import datetime
import json
import logging
import threading
from typing import Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout, QWidget

from interface import ds
from interface.ds import AMBER, BODY, MICRO, MINT, S1, S2, S3, S4, S5, T1, T2, T3, TOMATO
from interface.widgets.common import Page, fill_table, make_table
from interface.widgets.instruments import Gauge, WindowedLine
from services.context import AppContext

log = logging.getLogger(__name__)

TILES = [  # key, title, unit, decimals, higher is better
    ("counter_strafing_shots_good_ratio", "Counter-strafing", " %", 0, True),
    ("reaction_time", "Reaction time", " ms", 0, False),
    ("accuracy_enemy_spotted", "Spotted accuracy", " %", 1, True),
]
SETUP_ROWS = 5


class _SyncSignals(QObject):
    done = Signal(dict)


def _fmt(v: Optional[float], unit: str, decimals: int, signed: bool = False) -> str:
    if v is None:
        return "—"
    s = f"{v:+.{decimals}f}{unit}" if signed else f"{v:.{decimals}f}{unit}"
    return s.replace("-", "−") if signed else s


class _MetricTile(ds.DTile):
    def __init__(self, key: str, title: str, unit: str, dec: int, higher: bool):
        super().__init__(pad=(S3, 12, S3, 8))
        self.key, self.unit, self.dec, self.higher = key, unit, dec, higher
        self.delta = ds.Delta()
        self.body.addLayout(ds.box("h", S2, (0, 0, 0, 0), ds.micro(title), "stretch", self.delta))
        self.gauge = Gauge(unit=unit, fmt=f"{{:.{dec}f}}")
        self.body.addWidget(self.gauge)
        self.was = ds.t("", MICRO, T3)
        self.body.addLayout(ds.box("h", S2, (0, 0, 0, 0), ds.t("▼ last 15", MICRO, T2, 600), self.was, "stretch"))

    def display(self, now: Optional[float], before: Optional[float]) -> None:
        if now is None:
            self.gauge.set_values(None)
            self.delta.set("no data", None)
            self.was.setText("")
            return
        vals = [v for v in (now, before) if v is not None]
        lo, hi = min(vals), max(vals)
        pad = max((hi - lo) * 1.5, abs(hi) * 0.15, 1.0)
        self.gauge.set_scale(lo - pad, hi + pad, label_fmt="{:.0f}")
        self.gauge.set_values(now, None, T1, was=before)
        if before is None:
            self.delta.set("no earlier window", None)
            self.was.setText("")
            return
        diff = now - before
        tiny = abs(diff) < (0.5 if self.unit.strip() == "%" else 5)
        good = None if tiny else ((diff > 0) == self.higher)
        unit = " pts" if self.unit.strip() == "%" else self.unit
        self.delta.set("flat" if tiny else f"{diff:+.{self.dec}f}{unit}".replace("-", "−"), good)
        self.was.setText(f"○ previous 15 · {before:.{self.dec}f}{self.unit}")


class AimLabPage(Page):
    """Leetify match stats per configuration. The Leetify connection lives in Hardware & Settings."""

    AUTO_SYNC_INTERVAL_MS = 30 * 60 * 1000   # every 30 minutes while the app runs
    FIRST_AUTO_SYNC_DELAY_MS = 5 * 1000      # shortly after start-up

    def __init__(self, ctx: AppContext):
        super().__init__("Aim Lab", help_text=(
            "Your Leetify matches, each linked to the configuration that was current in this app when it "
            "finished. Leetify's API has no per-match aim rating (only a profile average), so the per-match "
            "number here is the Leetify rating."))
        self.ctx = ctx
        self._syncing = False
        self._signals = _SyncSignals()
        self._signals.done.connect(self._on_sync_done)
        self.status_chip = self.add_header(ds.Chip("", "leetify"))
        self._status_lbl = self.status_chip.label
        self._build()
        self.refresh()

        self._auto_timer = QTimer(self)
        self._auto_timer.setInterval(self.AUTO_SYNC_INTERVAL_MS)
        self._auto_timer.timeout.connect(self._auto_sync)
        self._auto_timer.start()
        QTimer.singleShot(self.FIRST_AUTO_SYNC_DELAY_MS, self._auto_sync)

    # ── layout ────────────────────────────────────────────────────────────────
    def _build(self) -> None:
        self._connect_card = ds.DCard(pad=S4, spacing=S2)
        self._connect_card.body.addWidget(ds.t("Leetify isn't connected yet.", BODY, T1, 600))
        self._connect_card.body.addWidget(ds.t("Add your Steam64 ID and Leetify API key in Hardware & Settings "
                                               "→ App settings → Leetify.", BODY - 1, T3, wrap=True))
        self._connect_card.body.addWidget(ds.QuietButton("hardware", "Open Hardware & Settings",
                                                          lambda: self._go("hardware")), 0, Qt.AlignLeft)
        self.add(self._connect_card)

        card = ds.VerdictCard(T3, "Aim trend", "", soft=True)
        self.trend_card = card
        body = card.add_body((S4, S4, S4, S3), S5, "h")
        hero = QVBoxLayout()
        hero.setSpacing(S2)
        hero.addWidget(ds.micro("Leetify rating · average"))
        self.hero_num = ds.t("—", 40, T1, 800)
        self.hero_from = ds.t("", BODY, T3)
        self.hero_delta = ds.Delta()
        hero.addLayout(ds.box("h", S2, (0, 0, 0, 0), self.hero_num, self.hero_from, S2, self.hero_delta, "stretch"))
        self.hero_line = ds.t("", BODY, T2, wrap=True)
        hero.addWidget(self.hero_line)
        hero.addStretch(1)
        body.addLayout(hero, 3)
        body.addWidget(ds.vline())
        take = QVBoxLayout()
        take.setSpacing(S2)
        take.addWidget(ds.micro("Top takeaway", AMBER, 700))
        self.take_head = ds.t("", BODY, T1, 600, wrap=True)
        self.take_body = ds.t("", BODY - 1, T3, wrap=True)
        take.addWidget(self.take_head)
        take.addWidget(self.take_body)
        take.addStretch(1)
        body.addLayout(take, 2)
        self.tiles = [_MetricTile(*spec) for spec in TILES]
        row = QHBoxLayout()
        row.setSpacing(S2)
        for tl in self.tiles:
            row.addWidget(tl, 1)
        card.inset(ds.host(row))
        self.add(card)

        head, self.chart_note = ds.section_head("Leetify rating · one tick per match", "dashed lines = window averages")
        self.chart_head = ds.host(head)
        self.add(self.chart_head)
        cc = ds.DCard(pad=S3, spacing=0)
        self.chart = WindowedLine(AMBER, h=176)
        cc.body.addWidget(self.chart)
        self.chart_card = cc
        self.add(cc)

        from services.leetify_service import MIN_MATCHES_PER_CONFIG
        head, _ = ds.section_head("By setup", f"Leetify numbers are noisy — a setup gets averages from "
                                              f"{MIN_MATCHES_PER_CONFIG} matches")
        self.add_layout(head)
        sc = ds.DCard(pad=S3, spacing=0)
        self._cfg_empty_lbl = ds.t("No matches stored yet.", BODY - 1, T3)
        sc.body.addWidget(self._cfg_empty_lbl)
        self.setup_grid = QGridLayout()
        self.setup_grid.setHorizontalSpacing(0)
        self.setup_grid.setVerticalSpacing(S3)
        sc.body.addLayout(self.setup_grid)
        self.setup_card = sc
        self.add(sc)

        self.matches_fold = ds.Disclosure("All matches", "newest 30, with the setup each was played on")
        self._no_data_lbl = ds.t("No Leetify matches yet.", BODY - 1, T3)
        mc = ds.DCard(pad=S3, spacing=S2)
        ds.soften(mc)
        self.matches_fold.body.addWidget(mc)
        mc.body.addWidget(self._no_data_lbl)
        self._matches_table = make_table(
            ["Date", "Map", "Leetify rating", "Counter-strafing", "Preaim", "Reaction time", "Configuration"])
        self._matches_table.setVisible(False)
        self._matches_table.setMinimumHeight(320)
        mc.body.addWidget(self._matches_table)
        self.add(self.matches_fold)

        self._sync_btn = ds.QuietButton("leetify", "Fetch matches", self._sync)
        account_btn = ds.QuietButton("sliders", "Leetify account", lambda: self._go("hardware"))
        self.add(ds.host(ds.box("h", S2, (0, 0, 0, 0), self._sync_btn, account_btn, "stretch")))
        # soft grouped style (as on the Movement Lab)
        ds.soften(self._connect_card, cc, sc, self._sync_btn, account_btn, *self.tiles)

    def _go(self, key: str) -> None:
        w = self.window()
        if hasattr(w, "go_to"):
            w.go_to(key)

    # ── data ──────────────────────────────────────────────────────────────────
    def refresh(self) -> None:
        from services import leetify_service
        configured = leetify_service.load_config(self.ctx.db) is not None
        self._connect_card.setVisible(not configured)
        self._sync_btn.setVisible(configured)
        if not self._syncing:
            self._refresh_last_sync()
        self._refresh_trend()
        self._refresh_matches()
        self._refresh_by_config()

    def _steam_id_for_stats(self) -> Optional[str]:
        from services import leetify_service
        cfg = leetify_service.load_config(self.ctx.db)
        return cfg.steam_id if cfg else None

    def _refresh_last_sync(self) -> None:
        from services import leetify_service
        n = self.ctx.db.query_one("SELECT COUNT(*) AS n FROM leetify_matches")["n"]
        info = leetify_service.last_sync(self.ctx.db)
        if not info:
            self._status_lbl.setText(f"Leetify · {n} matches stored" if n else "Leetify · not synced yet")
            return
        when = datetime.datetime.fromtimestamp(info["at"]).strftime("%d %b %H:%M")
        if info.get("ok"):
            self._status_lbl.setText(f"Leetify · {n} matches · synced {when}")
            self.status_chip.setToolTip("Syncs automatically on start-up and every 30 minutes.")
        else:
            self._status_lbl.setText(f"Leetify · sync failed {when}")
            self.status_chip.setToolTip(str(info.get("error")))

    def _refresh_trend(self) -> None:
        from services import aim_trend as A
        w = A.windows(self.ctx.db, self._steam_id_for_stats())
        has = bool(w.matches)
        for x in (self.trend_card, self.chart_card, self.chart_head):
            x.setVisible(has)
        if not has:
            return
        now, before = w.last.get(A.HEADLINE), w.prev.get(A.HEADLINE)
        self.hero_num.setText(_fmt(now, "", 1, signed=True))
        n_last = len(w.matches) - w.split
        if before is None:
            self.hero_from.setText(f"over your last {n_last} matches")
            self.hero_delta.set("needs 15 earlier matches", None)
            self.trend_card.set_status(AMBER, "Aim trend", f"last {n_last} matches")
        else:
            diff = now - before
            flat = abs(diff) < 1.0
            self.hero_from.setText(f"from {_fmt(before, '', 1, signed=True)}")
            self.hero_delta.set("flat" if flat else _fmt(diff, "", 1, signed=True), None if flat else diff > 0)
            word, col = ("flat", T3) if flat else (("up", MINT) if diff > 0 else ("down", TOMATO))
            self.trend_card.set_status(col, f"Aim trend · {word}", f"last {w.n_window} matches vs the "
                                                                   f"{w.n_window} before")
        self.hero_line.setText(self._mover_line(w))
        for tile in self.tiles:
            tile.display(w.last.get(tile.key), w.prev.get(tile.key))
        self._refresh_takeaway()
        windows = []
        if w.split:
            windows.append((0, w.split, f"previous {w.split}", w.prev_dates, before if before is not None else 0.0))
        windows.append((w.split, len(w.matches), f"last {n_last}", w.last_dates, now))
        self.chart.set_data([m["metrics"][A.HEADLINE] for m in w.matches], w.split, windows)

    @staticmethod
    def _mover_line(w) -> str:
        """Which detail metric moved most, in plain words (from the two windows; descriptive only)."""
        moves = []
        for key, title, unit, dec, higher in TILES:
            a, b = w.last.get(key), w.prev.get(key)
            if a is None or b is None or b == 0:
                continue
            rel = (a - b) / abs(b) * (1 if higher else -1)
            moves.append((rel, title))
        if not moves:
            return "Detail metrics appear once both windows have data."
        best, worst = max(moves), min(moves)
        parts = []
        if best[0] > 0.02:
            parts.append(f"{best[1]} moved the most in your favour.")
        if worst[0] < -0.02:
            parts.append(f"{worst[1]} moved the most against you.")
        return " ".join(parts) or "The detail metrics are close to the window before."

    def _refresh_takeaway(self) -> None:
        from services.warmup_routine import RECENT_N, TREND_METRICS, leetify_trends
        steam = self._steam_id_for_stats()
        trends = leetify_trends(self.ctx.db, steam) if steam else {}
        worse = [t for t in trends.values() if t.worse]
        if worse:
            t = max(worse, key=lambda x: abs(x.recent - x.baseline) / (x.margin or 1))
            label, _better, unit = TREND_METRICS[t.key]
            sep = "" if unit in ("%", "°") else " "
            self.take_head.setText(f"{label} is worse than before ({t.recent:.1f}{sep}{unit} vs "
                                   f"{t.baseline:.1f}{sep}{unit}).")
            self.take_body.setText(f"Your last {t.n_recent} matches vs your {t.n_baseline} older ones, beyond the "
                                   "usual match-to-match swing. Today's routine on the Dashboard includes a drill "
                                   "for it.")
        elif trends:
            self.take_head.setText("Nothing is worse than before.")
            self.take_body.setText(f"Reaction time, preaim, spotted accuracy and counter-strafing over your last "
                                   f"{RECENT_N} matches all sit within the usual swing of your older ones.")
        else:
            self.take_head.setText("Not enough matches to compare yet.")
            self.take_body.setText(f"The trend check needs your last {RECENT_N} matches plus 15 older ones.")

    def _refresh_matches(self) -> None:
        try:
            from services import leetify_service
            matches = leetify_service.recent_matches(self.ctx.db, limit=30, steam_id=self._steam_id_for_stats())
        except Exception:
            log.exception("Loading Leetify matches failed")
            matches = []
        if not matches:
            self._no_data_lbl.setVisible(True)
            self._matches_table.setVisible(False)
            return
        rows = []
        for m in matches:
            ts = m.get("played_at") or 0
            date_str = datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M") if ts else "—"
            mt = m.get("metrics") or {}
            leet = mt.get("leetify_rating")
            if leet is None and m.get("leetify_rating") is not None:
                leet = m["leetify_rating"] * 100   # API value is a small decimal; Leetify shows it x100
            rows.append((
                date_str, m.get("map_name") or "—", _fmt(leet, "", 2, signed=True),
                _fmt(mt.get("counter_strafing_shots_good_ratio"), "%", 1), _fmt(mt.get("preaim"), "°", 1),
                _fmt(mt.get("reaction_time"), " ms", 0), m.get("config_name") or "Before setups were recorded",
            ))
        fill_table(self._matches_table, rows)
        self._no_data_lbl.setVisible(False)
        self._matches_table.setVisible(True)

    def _refresh_by_config(self) -> None:
        from services import leetify_service
        while self.setup_grid.count():
            item = self.setup_grid.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        steam_id = self._steam_id_for_stats()
        groups = leetify_service.stats_by_config(self.ctx.db, steam_id) if steam_id else []
        self._cfg_empty_lbl.setVisible(not groups)
        if not groups:
            return
        need = leetify_service.MIN_MATCHES_PER_CONFIG
        current = self.ctx.configs.current_id()
        cols = [("Matches", 90, None), ("Leetify rating", 130, "leetify_rating"),
                ("Counter-strafing", 150, "counter_strafing_shots_good_ratio"), ("Reaction", 110, "reaction_time")]
        g = self.setup_grid
        g.addWidget(ds.micro("Setup"), 0, 0)
        for c, (name, w, _k) in enumerate(cols, 1):
            lb = ds.micro(name)
            lb.setFixedWidth(w)
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(lb, 0, c)
        g.setColumnStretch(0, 1)
        groups = sorted(groups, key=lambda x: (x["config_id"] != current, x["config_id"] is None))
        for r, grp in enumerate(groups[:SETUP_ROWS], 1):
            cur = grp["config_id"] == current
            name = grp["name"] if grp["config_id"] is not None else "Before setups were recorded"
            if grp["enough"]:
                sub, sub_col = ("current" if cur else ""), AMBER if cur else T3
            else:
                more = need - grp["n"]
                sub = ("current · " if cur else "") + f"{more} more match{'es' if more != 1 else ''} before it can be compared"
                sub_col = AMBER if cur else T3
            g.addLayout(ds.box("v", 2, (0, 0, 0, 0), ds.t(name, BODY, T1 if cur else T2, 600 if cur else 500),
                               ds.t(sub, MICRO + 1, sub_col, 600 if cur else 400) if sub else None), r, 0)
            vals = [str(grp["n"])]
            for _n, _w, key in cols[1:]:
                _lbl, unit, _scale, dec, _better = leetify_service.METRICS[key]
                e = grp["metrics"][key]
                vals.append("—" if e["mean"] is None else _fmt(e["mean"], unit, dec if key != "leetify_rating" else 1,
                                                                signed=key == "leetify_rating"))
            for c, ((cname, w, _k), val) in enumerate(zip(cols, vals), 1):
                lb = ds.t(val, BODY, T2 if (grp["enough"] or cname == "Matches") else T3, 500, mono=True)
                lb.setFixedWidth(w)
                lb.setAlignment(Qt.AlignRight | Qt.AlignTop)
                g.addWidget(lb, r, c)

    # ── sync (unchanged) ───────────────────────────────────────────────────────
    def _auto_sync(self) -> None:
        """Background sync with the saved credentials; does nothing if not set up."""
        from services import leetify_service
        cfg = leetify_service.load_config(self.ctx.db)
        if cfg is None or self._syncing:
            return
        self._start_sync(cfg, quiet=True)

    def _sync(self) -> None:
        from services import leetify_service
        cfg = leetify_service.load_config(self.ctx.db)
        if cfg is None or self._syncing:
            return
        self._start_sync(cfg, quiet=False)

    def _start_sync(self, cfg, quiet: bool) -> None:
        self._syncing = True
        self._sync_btn.setEnabled(False)
        self._status_lbl.setText("Leetify · syncing…")
        db_path = self.ctx.db.path
        signals = self._signals

        def _work():
            # SQLite connections can't be shared across threads, so the worker
            # opens its own connection to the same database file.
            from services import leetify_service
            from database.database import Database
            try:
                thread_db = Database(db_path)
                try:
                    result = leetify_service.sync(thread_db, cfg)
                finally:
                    thread_db.close()
            except Exception as exc:
                log.exception("Leetify sync crashed")
                result = {"fetched": 0, "new": 0, "linked": 0, "error": f"{type(exc).__name__}: {exc}"}
            result["quiet"] = quiet
            signals.done.emit(result)

        threading.Thread(target=_work, daemon=True, name="leetify-sync").start()

    def _on_sync_done(self, result: dict) -> None:
        self._syncing = False
        self._sync_btn.setEnabled(True)
        self.refresh()
        if not result.get("error") and result.get("new"):
            self._status_lbl.setText(self._status_lbl.text() + f" · {result['new']} new")
