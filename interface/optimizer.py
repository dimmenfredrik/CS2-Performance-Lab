"""Optimizer (v1.07): three numbered sections, each with its own job and its own pass marks.

  1 · Per-key Wooting test   gates from every strafe on the current setup (services/wooting_suggest.py):
                             play sessions, strafes, the gap side past +8 ms, the overlap side past −8 ms,
                             then most play sessions agreeing. Decides which key to test.
  2 · Setup evidence         drill-trial minimums from your settings (services/evidence.py). Decides when
                             Analytics may compare setups.
  3 · Tests run              finished per-key tests with before / after numbers.

Display only: nothing is changed in Wootility, and no setting is proposed before its gates pass.
"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QVBoxLayout

from core.settings import app_settings
from interface import ds
from interface.ds import BODY, DUSK_TEXT, MICRO, MINT, S1, S2, S3, S4, S5, SAFFRON, T1, T2, T3, TOMATO
from interface.setup_text import ad_line
from interface.widgets.common import Page
from interface.widgets.instruments import Meter, Threshold
from services.context import AppContext


def _mark(ok: bool):
    lb = ds.t("✓" if ok else "✕", BODY - 1, MINT if ok else TOMATO, 700)
    lb.setFixedWidth(14)
    return lb


class _TweakRow:
    """One candidate-tweak row: the direction/kind/offset on the left, the exact value to try in the
    middle, the session count on the right. Both the test-ready and the preview state fill the same two
    rows (always [overlap row, gap row]) from services.wooting_suggest's Experiment list."""

    def __init__(self):
        self.left = ds.t("", BODY - 1, T2, wrap=True)
        self.badge = ds.t("", BODY - 1, MINT, 600)
        self.sess = ds.t("", MICRO, T3, 600)
        self.layout = ds.box("h", S2, (0, 0, 0, 0), (self.left, 1), self.badge, self.sess)

    def set(self, left: str, badge: str, sess: str) -> None:
        self.left.setText(left)
        self.badge.setText(badge)
        self.sess.setText(sess)

    def set_visible(self, visible: bool) -> None:
        for w in (self.left, self.badge, self.sess):
            w.setVisible(visible)


class _GateCell:
    def __init__(self, title: str, widget):
        self.mark = ds.t("", BODY - 1, T3, 700)
        self.mark.setFixedWidth(14)
        self.title = ds.t(title, BODY - 1, T2)
        self.value = ds.t("", BODY - 1, T3, 600, mono=True)
        self.widget = widget
        self.layout = ds.box("v", S1, (0, 0, 0, 0),
                             ds.box("h", S2, (0, 0, 0, 0), self.mark, self.title, "stretch", self.value), widget)

    def set(self, ok: bool, value: str, title: str = None) -> None:
        self.mark.setText("✓" if ok else "✕")
        ds.style_text(self.mark, BODY - 1, MINT if ok else TOMATO, 700)
        ds.style_text(self.value, BODY - 1, T1 if ok else T3, 600, mono=True)
        self.value.setText(value)
        if title:
            self.title.setText(title)


class OptimizerPage(Page):
    def __init__(self, ctx: AppContext, monitor=None):
        super().__init__("Optimizer", help_text=(
            "Two separate checks. The per-key test looks at every strafe on your current setup and decides which "
            "key a test would change. Setup evidence counts drill trials and decides when two setups may be "
            "compared. Neither ever names a best setup; nothing here changes your keyboard."))
        self.ctx = ctx
        self.monitor = monitor
        self.chip = self.add_header(ds.Chip("", "hardware"))
        self._build_perkey()
        self._build_evidence()
        self._build_tests()
        self.refresh()

    def _classifier(self):
        if self.monitor is not None:
            return self.monitor.classifier
        from monitoring.store import StrafeStore
        return StrafeStore(self.ctx.db).classifier()

    # ---- 1 · per-key test -----------------------------------------------------------
    def _build_perkey(self) -> None:
        self.add_layout(ds.section_head("Per-key actuation test", "uses every strafe on this setup · decides which "
                                        "key to test", number="1", number_color=DUSK_TEXT)[0])
        card = ds.VerdictCard(DUSK_TEXT, "Per-key test", "display only — apply manually in your keyboard software",
                              soft=True)
        self.perkey_card = card
        body = card.add_body((S4, S4, S4, S4), S5, "h")
        left = QVBoxLayout()
        left.setSpacing(S2)
        left.addWidget(ds.micro("Where the data points"))
        self.where = ds.t("", 28, T1, 800, wrap=True)
        self.where_line = ds.t("", BODY, T2, wrap=True)
        self.where_next = ds.t("", BODY - 1, T3, wrap=True)
        for w in (self.where, self.where_line, self.where_next):
            left.addWidget(w)
        self.tweaks_header = ds.micro("")
        self.tweak_rows = [_TweakRow(), _TweakRow()]
        self.tweaks_footer = ds.t("", MICRO + 1, T3, wrap=True)
        left.addWidget(self.tweaks_header)
        for row in self.tweak_rows:
            left.addLayout(row.layout)
        left.addWidget(self.tweaks_footer)
        self._show_tweaks(False)
        left.addStretch(1)
        body.addLayout(left, 4)
        body.addWidget(ds.vline())
        from services import wooting_suggest as W
        grid = QGridLayout()
        grid.setHorizontalSpacing(S4)
        grid.setVerticalSpacing(S3)
        self.m_sessions, self.m_strafes = Meter(), Meter()
        self.t_gap = Threshold(W.ASYMMETRY_MS, 0, 16, SAFFRON, h=38)
        self.t_ov = Threshold(-W.ASYMMETRY_MS, -16, 0, TOMATO, h=38)
        self.c_sessions = _GateCell("Play sessions (day + map)", self.m_sessions)
        self.c_strafes = _GateCell("Strafes", self.m_strafes)
        self.c_gap = _GateCell("Gap side past +8 ms", self.t_gap)
        self.c_ov = _GateCell("Overlap side past −8 ms", self.t_ov)
        for i, cell in enumerate((self.c_sessions, self.c_strafes, self.c_gap, self.c_ov)):
            grid.addLayout(cell.layout, i // 2, i % 2)
        self.agree = ds.t("", MICRO + 1, T3, wrap=True)
        grid.addWidget(self.agree, 2, 0, 1, 2)
        body.addLayout(grid, 5)
        self.add(card)

    def _show_tweaks(self, visible: bool) -> None:
        self.tweaks_header.setVisible(visible)
        self.tweaks_footer.setVisible(visible)
        for row in self.tweak_rows:
            row.set_visible(visible)

    def _fill_tweak_rows(self, experiments: list, g: dict) -> None:
        """experiments is always [overlap experiment, gap experiment] (services.wooting_suggest.experiments'
        fixed order); the left-side direction/offset labels come from the same gate_values() numbers the
        gate cells use, so the two stay in step whichever state (test-ready or preview) filled them."""
        from services import wooting_suggest as W
        sess = f"{W.TEST_SESSIONS} sess"
        overlap, gap = experiments[0], experiments[1]
        self.tweak_rows[0].set(f"{g['ov_dir']} overlap ({ds.signed(g['ov_ms'])} ms)", overlap.compact, sess)
        self.tweak_rows[1].set(f"{g['gap_dir']} gap ({ds.signed(g['gap_ms'])} ms)", gap.compact, sess)

    # ---- 2 · setup evidence -------------------------------------------------------
    def _build_evidence(self) -> None:
        self.add_space(S3)
        self.add_layout(ds.section_head("Setup evidence", "counts drill trials only (warmups excluded) · decides when "
                                        "Analytics may compare setups", number="2")[0])
        card = ds.VerdictCard(T3, "Setup evidence", "minimums from your settings", soft=True)
        self.ev_card = card
        row = card.add_body((S4, S4, S4, S3), S5, "h")
        self.ev_cells = {}
        for key, title in (("trials", "Drill trials"), ("sessions", "Sessions with trials"), ("days", "Days with trials")):
            cell = _GateCell(title, Meter())
            self.ev_cells[key] = cell
            row.addLayout(cell.layout, 1)
        note = card.add_body((S4, 0, S4, S4), 0)
        self.ev_note = ds.t("", MICRO + 1, T3, wrap=True)
        note.addWidget(self.ev_note)
        self.add(card)

    # ---- 3 · tests run ---------------------------------------------------------------
    def _build_tests(self) -> None:
        self.add_space(S3)
        self.add_layout(ds.section_head("Tests run", number="3")[0])
        card = ds.DCard(pad=S4 - 4, spacing=S1)
        ds.soften(card)
        card.body.addWidget(ds.t("No tests yet.", BODY, T2, 600))
        card.body.addWidget(ds.t("Each finished test lands here with before / after numbers and whether you kept "
                                 "the change.", BODY - 1, T3, wrap=True))
        self.add(card)

    # ---- refresh -------------------------------------------------------------------
    def refresh(self) -> None:
        current = self.ctx.configs.current()
        self.chip.set_text(f"Current setup · {ad_line(current.config, arrows=False)} · sens "
                           f"{current.config.cs2.sensitivity:g}" if current else "No setup saved yet")
        self.perkey_card.setVisible(current is not None)
        self.ev_card.setVisible(current is not None)
        if current is None:
            return
        self._refresh_perkey(current)
        self._refresh_evidence(current.id)

    def _refresh_perkey(self, current) -> None:
        from interface.movement_lab import gate_values
        from services import wooting_suggest as W
        cls = self._classifier()
        pooled = W.pooled_medians(self.ctx.db, current.id, cls)
        a = W.analyse(self.ctx.db, current.id, cls, current.config)
        g = gate_values(pooled)
        self.m_sessions.set_values(pooled["n_sessions"], W.MIN_SESSIONS, max(W.MIN_SESSIONS + 2, pooled["n_sessions"]),
                                   ticks=1)
        self.m_strafes.set_values(pooled["n_strafes"], W.MIN_STRAFES, max(W.MIN_STRAFES * 3, pooled["n_strafes"]),
                                  ticks=500)
        self.t_gap.set_value(g["gap_ms"])
        self.t_ov.set_value(g["ov_ms"])
        self.c_sessions.set(g["sessions"], f"{pooled['n_sessions']} / {W.MIN_SESSIONS}")
        self.c_strafes.set(g["strafes"], f"{ds.thin(pooled['n_strafes'])} / {ds.thin(W.MIN_STRAFES)}")
        self.c_gap.set(g["gap"], ds.signed(g["gap_ms"]), f"{g['gap_dir']} gap past +{W.ASYMMETRY_MS:g} ms")
        self.c_ov.set(g["overlap"], ds.signed(g["ov_ms"]), f"{g['ov_dir']} overlap past −{W.ASYMMETRY_MS:g} ms")
        names = {"sessions": "play sessions", "strafes": "strafes", "gap": g["gap_dir"], "overlap": g["ov_dir"]}
        failed = [k for k in ("sessions", "strafes", "gap", "overlap") if not g[k]]
        met = 4 - len(failed)
        if failed:
            blocked = [names[k] for k in failed]
            words = blocked[0] if len(blocked) == 1 else ", ".join(blocked[:-1]) + " and " + blocked[-1]
            self.perkey_card.set_status(DUSK_TEXT, f"{met} of 4 gates · blocked by {words}")
        elif a.status == "asymmetry":
            self.perkey_card.set_status(MINT, "4 of 4 gates · sessions agree · test ready")
        else:
            self.perkey_card.set_status(SAFFRON, "4 of 4 gates · sessions don't agree yet")
        if a.status in ("asymmetry", "inconsistent"):
            self.agree.setText(f"Agreement: {a.agreeing_sessions} of {a.voting_sessions} play sessions lean the "
                               f"same way (needs {W.AGREEMENT:.0%} with at least {W.MIN_PER_DIRECTION} strafes each "
                               "direction).")
        else:
            self.agree.setText(f"After the four gates: at least {W.AGREEMENT:.0%} of play sessions must lean the "
                               "same way.")

        ad, da = pooled["median_ad_ms"], pooled["median_da_ms"]
        late_key = early_key = None
        if g["ov_ms"] is not None and g["ov_ms"] < 0:
            late_key = g["ov_dir"][0]          # the outgoing key of the overlap direction is lifted late
        if g["gap_ms"] is not None and g["gap_ms"] > 0:
            early_key = g["gap_dir"][-1]       # the incoming key of the gap direction is pressed late
        if ad is None or da is None:
            self.where.setText("Not enough strafes yet")
            self.where_line.setText("Play with CS2 open on this setup; the per-key numbers fill in by themselves.")
        elif late_key and late_key == early_key:
            plays = f"{pooled['n_sessions']} play session{'' if pooled['n_sessions'] == 1 else 's'}"
            self.where.setText(f"The {late_key} key, both directions" + ("" if not failed else " — so far"))
            self.where_line.setText(f"{late_key} is pressed late in {g['gap_dir']} ({ds.signed(g['gap_ms'])} ms) and "
                                    f"lifted late in {g['ov_dir']} ({ds.signed(g['ov_ms'])} ms) across your {plays}."
                                    + (" Too early to act on until every gate passes." if failed else ""))
        else:
            self.where.setText("No single key stands out")
            self.where_line.setText(f"A → D {ds.signed(ad)} ms, D → A {ds.signed(da)} ms across your "
                                    f"{pooled['n_sessions']} play session{'' if pooled['n_sessions'] == 1 else 's'} "
                                    "on this setup.")
        is_mechanical = not current.config.keyboard.is_magnetic()
        if is_mechanical:
            self._show_tweaks(False)
            if failed:
                self.where_next.setText("Standard mechanical keyboard — there's no actuation or Rapid Trigger "
                                        "value to test here. Once every gate passes, check Movement Lab for a "
                                        "drill targeting this asymmetry instead.")
            else:
                self.where_next.setText("This setup is a standard mechanical keyboard, so there's no hardware "
                                        "value to adjust here. Head to Movement Lab for a drill targeting this "
                                        "timing pattern instead.")
        elif a.experiments:
            self.where_next.setText("")
            self._show_tweaks(True)
            ds.set_micro(self.tweaks_header, f"Candidate tweaks · try 1 change at a time ({W.TEST_SESSIONS} sessions each)")
            self._fill_tweak_rows(a.experiments, g)
            self.tweaks_footer.setText("Save each version in Hardware & Settings · ~1–2 ms est. per 0.1 mm · "
                                       "display only — apply manually in your keyboard software")
        elif ad is not None and da is not None:
            preview = W.preview_experiments(ad, da, current.config)
            if preview:
                self.where_next.setText("")
                self._show_tweaks(True)
                ds.set_micro(self.tweaks_header, f"Candidate tweaks · preview, {met} of 4 gates · try 1 change at a "
                                           f"time ({W.TEST_SESSIONS} sessions each)")
                self._fill_tweak_rows(preview, g)
                self.tweaks_footer.setText("Save each version in Hardware & Settings · ~1–2 ms est. per 0.1 mm · "
                                           "display only — apply manually in your keyboard software")
            else:
                self._show_tweaks(False)
                self.where_next.setText(f"Average offsets: A → D {ds.signed(ad)} ms, D → A {ds.signed(da)} ms. "
                                        "A candidate actuation adjustment will show here once a hardware profile "
                                        "is saved.")
        else:
            self._show_tweaks(False)
            self.where_next.setText("When every gate passes it proposes one change — actuation for a gap, Rapid Trigger "
                                    f"release for an overlap — to test for {W.TEST_SESSIONS} sessions. Nothing is "
                                    "proposed before that.")

    def _refresh_evidence(self, config_id: int) -> None:
        from services.evidence import ELIGIBLE, UNTESTED, evidence_for
        ev = evidence_for(self.ctx.db, config_id)
        m = app_settings()["evidence"]
        need = {"trials": m["min_trials_tested"], "sessions": m["min_sessions_tested"], "days": m["min_days_tested"]}
        have = {"trials": ev.n_trials, "sessions": ev.n_sessions, "days": ev.n_days}
        ticks = {"trials": 10, "sessions": 1, "days": 1}
        met = 0
        for key, cell in self.ev_cells.items():
            ok = have[key] >= need[key]
            met += ok
            cell.widget.set_values(have[key], need[key], max(need[key] * 1.35, have[key]), ticks=ticks[key])
            cell.set(ok, f"{have[key]} / {need[key]}")
        color = MINT if ev.level == ELIGIBLE else (T3 if ev.level == UNTESTED else SAFFRON)
        self.ev_card.set_status(color, f"{met} of 3 minimums met" + (" · not tested yet" if ev.level == UNTESTED else ""))
        if ev.level == UNTESTED:
            self.ev_note.setText("No drill trials are recorded on this setup yet. Trials come from structured drill "
                                 "tests; ordinary play and warmups don't count. Until the minimums are met, Analytics "
                                 "shows setups side by side but never compares them.")
        elif ev.level == ELIGIBLE:
            self.ev_note.setText("Minimums met: this setup may be compared in Analytics. That only means enough data, "
                                 "never that it is better.")
        else:
            self.ev_note.setText(ev.message + ".")
