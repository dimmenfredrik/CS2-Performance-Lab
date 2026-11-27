"""v1.07: the new display-only helpers behind the redesigned screens."""
import os

import pytest

from services.movement_drill import choose_drill, diagnosis, matching_drills


# ── drills: every matching rule, in priority order ───────────────────────────

def test_late_one_way_and_early_the_other_gets_one_combined_bias_drill():
    # Fredrik's de_cache match: A → D +13.0 ms (gap), D → A −5.1 ms, overlap 44 %
    drills = matching_drills(861, 44.0, 30.0, 4.0, 13.0, -5.1)
    assert [d.kind for d in drills] == ["bias"]
    assert [d.kind for d in matching_drills(861, 44.0, 54.0, 4.0, 13.0, -5.1)] == ["bias", "spread"]
    assert "overlap rate 44 %" in drills[0].reason and "A → D 13.0 ms early" in drills[0].reason
    assert choose_drill(861, 44.0, 54.0, 4.0, 13.0, -5.1).kind == "bias"   # first match is unchanged


def test_spread_is_listed_after_the_bias_drill():
    drills = matching_drills(500, 45.0, 53.6, 3.9, 9.0, -3.0)
    assert [d.kind for d in drills] == ["bias", "spread"]


def test_diagnosis_is_built_from_the_same_four_numbers():
    text = diagnosis(44.0, 53.6, 3.9, 13.0, -9.0, 55.0)
    assert "D → A -9.0 ms overlap = lifting D late" in text
    assert "A → D +13.0 ms gap = pressing D late" in text
    assert "53.6" not in text and "54 ms" in text   # rounded for display
    assert "55%" in text


def test_dialed_in_and_mixed_stand_alone():
    assert [d.kind for d in matching_drills(500, 20.0, 30.0, 1.0, 2.0, -2.0)] == ["dialed"]
    assert [d.kind for d in matching_drills(500, 20.0, 30.0, 11.0, 11.0, None)] == ["mixed"]
    assert matching_drills(299, 50.0, 30.0, 1.0, 2.0, -2.0) == []


# ── per-key gate numbers before the gates pass ────────────────────────────────

def test_pooled_medians_are_available_before_the_gates(ctx, baseline_config):
    from monitoring.classify import ClassifierConfig
    from services import wooting_suggest as W
    from tests.test_wooting_suggest import add_play
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    add_play(ctx, cid, 10, "de_mirage", 15_000, -12_000, n=50)
    p = W.pooled_medians(ctx.db, cid, ClassifierConfig())
    assert p["n_sessions"] == 1 and p["n_strafes"] == 100
    assert p["median_ad_ms"] == pytest.approx(15.0) and p["median_da_ms"] == pytest.approx(-12.0)
    assert W.analyse(ctx.db, cid, ClassifierConfig()).status == "not_enough"   # the gates still decide


def test_gate_values_pick_the_gap_and_overlap_sides():
    from interface.movement_lab import gate_values
    g = gate_values({"n_sessions": 4, "n_strafes": 2630, "median_ad_ms": 8.6, "median_da_ms": -4.2})
    assert (g["gap_dir"], g["ov_dir"], g["sessions"], g["strafes"], g["gap"], g["overlap"]) == \
        ("A → D", "D → A", True, True, True, False)
    g = gate_values({"n_sessions": 1, "n_strafes": 10, "median_ad_ms": -9.0, "median_da_ms": 12.0})
    assert g["gap_dir"] == "D → A" and g["gap"] and g["overlap"]


# ── per-setup timing (Analytics) ───────────────────────────────────────────────

def test_setup_timing_describes_one_configuration(ctx, baseline_config):
    from monitoring.classify import ClassifierConfig
    from services.setup_compare import configs_with_strafes, setup_timing, weekly_within
    from tests.test_wooting_suggest import add_play
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    add_play(ctx, cid, 10, "de_mirage", 1_000, -12_000, n=40)
    add_play(ctx, cid, 11, "de_nuke", 1_000, -12_000, n=40)
    t = setup_timing(ctx.db, cid, ClassifierConfig())
    assert t.n_strafes == 160 and t.n_sessions == 2 and t.n_days == 2
    assert t.pct_within == pytest.approx(50.0)
    assert t.median_ad_ms == pytest.approx(1.0) and t.median_da_ms == pytest.approx(-12.0)
    assert configs_with_strafes(ctx.db) == [cid]
    weeks = weekly_within(ctx.db, ClassifierConfig())
    assert sum(w["n"] for w in weeks) == 160 and all(cid in w["config_ids"] for w in weeks)


# ── Aim Lab windows ────────────────────────────────────────────────────────────

def test_aim_windows_split_last_n_from_the_n_before(ctx, monkeypatch):
    from services import aim_trend as A
    matches = [{"played_at": 1_790_000_000 + i * 86_400,
                "metrics": {"leetify_rating": float(i), "reaction_time": 500.0}} for i in range(40)]
    monkeypatch.setattr("services.leetify_service.recent_matches",
                        lambda db, limit=30, steam_id=None: list(reversed(matches))[:limit])
    w = A.windows(ctx.db, "me", n=15)
    assert len(w.matches) == 30 and w.split == 15
    assert w.last["leetify_rating"] == pytest.approx(sum(range(25, 40)) / 15)
    assert w.prev["leetify_rating"] == pytest.approx(sum(range(10, 25)) / 15)
    assert w.ready
    assert A.windows(ctx.db, None).matches == []


def test_aim_windows_need_a_full_earlier_window(ctx, monkeypatch):
    from services import aim_trend as A
    matches = [{"played_at": 1_790_000_000 + i, "metrics": {"leetify_rating": 1.0}} for i in range(20)]
    monkeypatch.setattr("services.leetify_service.recent_matches",
                        lambda db, limit=30, steam_id=None: list(reversed(matches))[:limit])
    w = A.windows(ctx.db, "me", n=15)
    assert w.split == 5 and "leetify_rating" not in w.prev and not w.ready


# ── design system pieces ───────────────────────────────────────────────────────

@pytest.fixture
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_motion_tokens_match_the_approved_spec():
    from interface import ds
    assert (ds.OPEN_MS, ds.CLOSE_MS) == (180, 110)
    assert ds.R_CARD == ds.R_TILE + ds.S2          # concentric: 14 = 6 + 8
    assert ds.R_MENU == 12


def test_menu_unfolds_and_closes_with_its_motion(qapp):
    # Animations are stepped by hand: no event loop, so no timers from other tests can fire here.
    from PySide6.QtCore import QEasingCurve
    from PySide6.QtWidgets import QPushButton, QWidget
    from interface import ds
    host = QWidget()
    btn = QPushButton("Manual", host)
    host.show()
    menu = ds.AnchoredPopup(host, 200)
    menu.body.addWidget(QPushButton("Start session"))
    closed = []
    menu.closed.connect(lambda: closed.append(True))
    menu.show_below(btn)
    anim = menu._unfold.anim
    assert menu.isVisible() and anim.duration() == ds.OPEN_MS and anim.easingCurve().type() == QEasingCurve.OutCubic
    assert (anim.startValue(), anim.endValue()) == (0.0, 1.0)          # unfolds from the button's edge
    anim.setCurrentTime(ds.OPEN_MS)
    menu.close()
    anim = menu._unfold.anim
    assert menu.isVisible() and not closed                               # the close motion runs first
    assert anim.duration() == ds.CLOSE_MS and anim.easingCurve().type() == QEasingCurve.InQuad
    anim.setCurrentTime(ds.CLOSE_MS)
    assert not menu.isVisible() and closed
    host.close()


def test_signed_and_thin_formatting():
    from interface import ds
    assert ds.signed(13.0) == "+13.0" and ds.signed(-5.1) == "−5.1" and ds.signed(None) == "—"
    assert ds.thin(2630) == "2 630"


def test_optimizer_shows_candidate_preview_before_gates_pass(ctx, qapp):
    from interface.optimizer import OptimizerPage
    from tests.test_wooting_suggest import add_play, hw
    cid = ctx.configs.save_and_set_current(hw(actuation=0.80, rt=False), "Base")
    # 3 play sessions and 2,400 strafes (both minimums met), gap exactly at +8 ms (fails the strict >8 gate),
    # overlap at −9 ms (passes) — the borderline case from the request.
    for day, m in ((10, "de_mirage"), (11, "de_inferno"), (12, "de_nuke")):
        add_play(ctx, cid, day, m, 8_000, -9_000, n=400)
    opt = OptimizerPage(ctx)
    assert "4 of 4 gates" not in opt.perkey_card.title.text()
    assert opt.where_next.text() == ""
    assert opt.tweak_rows[0].left.isVisibleTo(opt) and opt.tweaks_header.isVisibleTo(opt)
    header = opt.tweaks_header.text()
    assert "CANDIDATE TWEAKS" in header and "PREVIEW, 3 OF 4 GATES" in header and "3 SESSIONS EACH" in header
    ov_row, gap_row = opt.tweak_rows
    assert ov_row.left.text() == "D → A overlap (−9.0 ms)"
    assert ov_row.badge.text() == "RT ON · release 0.20 mm"
    assert ov_row.sess.text() == "3 sess"
    assert gap_row.left.text() == "A → D gap (+8.0 ms)"
    assert gap_row.badge.text() == "D 0.70 mm (was 0.80) · A unchanged"
    assert gap_row.sess.text() == "3 sess"
    footer = opt.tweaks_footer.text()
    assert "Save each version in Hardware & Settings" in footer
    assert "~1–2 ms est. per 0.1 mm" in footer
    assert "display only — apply manually in your keyboard software" in footer


def test_optimizer_hides_candidate_preview_once_the_real_test_is_ready(ctx, qapp, baseline_config):
    from interface.optimizer import OptimizerPage
    from tests.test_wooting_suggest import add_play
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    for day, m in ((10, "de_mirage"), (11, "de_inferno"), (12, "de_nuke")):
        add_play(ctx, cid, day, m, 15_000, -12_000, n=200)
    opt = OptimizerPage(ctx)
    assert "4 OF 4 GATES" in opt.perkey_card.title.text()
    assert opt.where_next.text() == ""
    assert opt.tweak_rows[0].left.isVisibleTo(opt) and opt.tweaks_header.isVisibleTo(opt)
    header = opt.tweaks_header.text()
    assert "CANDIDATE TWEAKS" in header and "PREVIEW" not in header and "3 SESSIONS EACH" in header
    ov_row, gap_row = opt.tweak_rows
    assert ov_row.left.text() == "D → A overlap (−12.0 ms)"
    assert gap_row.left.text() == "A → D gap (+15.0 ms)"
    assert gap_row.sess.text() == "3 sess"


def test_optimizer_hides_tweaks_block_before_any_data(ctx, qapp):
    from interface.optimizer import OptimizerPage
    from domain.models import CS2Config, HardwareConfig, KeyConfig, MouseConfig, WootingConfig
    key = KeyConfig(actuation_mm=0.4, rapid_trigger=False)
    hw = HardwareConfig(keyboard=WootingConfig(keys={k: key for k in "WASD"}),
                        mouse=MouseConfig(dpi=800, polling_hz=1000), cs2=CS2Config(sensitivity=1.0))
    ctx.configs.save_and_set_current(hw, "Base")
    opt = OptimizerPage(ctx)
    assert not opt.tweaks_header.isVisibleTo(opt)
    assert not opt.tweak_rows[0].left.isVisibleTo(opt)
    assert "Not enough strafes yet" in opt.where.text()


def test_optimizer_and_analytics_render_with_data(ctx, qapp, baseline_config):
    from interface.analytics import AnalyticsPage
    from interface.optimizer import OptimizerPage
    from tests.test_wooting_suggest import add_play
    cid = ctx.configs.save_and_set_current(baseline_config, "Base")
    for day, m in ((10, "de_mirage"), (11, "de_inferno"), (12, "de_nuke")):
        add_play(ctx, cid, day, m, 15_000, -12_000, n=200)
    opt = OptimizerPage(ctx)
    assert opt.c_sessions.value.text() == "3 / 3" and opt.c_strafes.value.text() == "1 200 / 1 000"
    assert opt.c_gap.value.text() == "+15.0" and opt.c_ov.value.text() == "−12.0"
    assert "4 OF 4 GATES" in opt.perkey_card.title.text()
    assert opt.ev_cells["trials"].value.text() == "0 / 30"     # no drill trials recorded: nothing compared
    an = AnalyticsPage(ctx)
    assert an.card_a.within.text() == "0 %" and "Not tested yet".upper() in an.card_a.htitle.text()


def test_building_baseline_has_calm_routine_copy(ctx, qapp, monkeypatch):
    """No 'All green' while the range is still being built (v1.07.1)."""
    from services import warmup_routine as R
    from interface.warmup_card import WarmupGateCard
    green = type("Routine", (), {"kind": "green", "minutes": 5, "line": lambda self: R.ALL_GREEN,
                                 "details": lambda self: ""})()
    monkeypatch.setattr(R, "todays_routine", lambda db: green)
    card = WarmupGateCard(ctx)
    card.show_routine()
    text = card.routine_lbl.text()
    assert "All green" not in text and text.startswith("Baseline in progress") and "day 7" in text


def test_rule_is_tidied_for_display_only(ctx, qapp):
    from interface.warmup_card import WarmupGateCard, _tidy
    from services import warmup_gate as G
    assert _tidy("Aim Before shooting, Strafe , Stop Aim Shoot") == "Aim Before shooting, Strafe, Stop Aim Shoot"
    G.save_user_rule(ctx.db, "Strafe , Stop")
    card = WarmupGateCard(ctx)
    assert card.rule_text.text() == "Your rule: Strafe, Stop"
    assert G.user_rule(ctx.db) == "Strafe , Stop"          # what you saved is left as you wrote it


def test_disclosure_unfolds_with_the_menu_motion(qapp):
    from PySide6.QtCore import QEasingCurve
    from PySide6.QtWidgets import QLabel
    from interface import ds
    d = ds.Disclosure("Gates & diagnostics", "2 of 4 gates")
    d.body.addWidget(QLabel("inside"))
    d.show()
    assert not d.is_open() and not d.body_host.isVisibleTo(d)          # closed by default
    d.head.click()
    assert d.is_open() and d.body_host.isVisibleTo(d)
    assert d.anim.duration() == ds.OPEN_MS and d.anim.easingCurve().type() == QEasingCurve.OutCubic
    d.anim.setCurrentTime(ds.OPEN_MS)
    d.head.click()
    assert d.anim.duration() == ds.CLOSE_MS and d.anim.easingCurve().type() == QEasingCurve.InQuad
    d.anim.setCurrentTime(ds.CLOSE_MS)
    assert not d.body_host.isVisibleTo(d)
