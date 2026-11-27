"""Today's Warmup Routine: the user's rules, the noise guard, priorities and the card."""
import copy
import datetime
import json
import os
from pathlib import Path

import pytest

from services import leetify_service as L
from services import warmup_routine as R
from services.warmup_gate import CheckResult, DayMeasures

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "leetify_match.json").read_text())
ME = "76561190000000000"


def gate(verdict, outside=()):
    return CheckResult(gate_day="2026-11-16", verdict=verdict, measures=DayMeasures(n=100), window_start_ms=0,
                       window_end_ms=0, config_id=None, outside=list(outside))


def trend(key, worse):
    return R.Trend(key, 1.0, 1.0, 0.1, worse, 15, 85)


def test_strafes_outside_range_gives_surf_then_dm():
    r = R.prescribe(gate("outside", ["overlap_rate"]), {})
    assert r.kind == "strafes" and r.minutes == 10
    assert r.line() == "5 min CS2 Surf: smooth A/D release timing → 5 min CS2 Deathmatch: counter-strafe focus"
    assert "overlap rate" in r.reasons[0]


def test_slower_reaction_gives_pasu_then_dm():
    r = R.prescribe(gate("normal"), {"reaction_time": trend("reaction_time", True)})
    assert r.kind == "reaction" and r.minutes == 9 and "Pasu" in r.line()


@pytest.mark.parametrize("key", ["preaim", "accuracy_enemy_spotted"])
def test_aim_rules_give_microflicks_then_dm(key):
    r = R.prescribe(gate("normal"), {key: trend(key, True)})
    assert r.kind == "aim" and "1w4ts" in r.line()


def test_leetify_counter_strafing_counts_as_a_strafe_problem():
    r = R.prescribe(gate("normal"), {"counter_strafing_shots_good_ratio":
                                     trend("counter_strafing_shots_good_ratio", True)})
    assert r.kind == "strafes"


def test_priority_strafes_then_reaction_then_aim():
    r = R.prescribe(gate("outside", ["iqr_us"]), {"reaction_time": trend("reaction_time", True),
                                                  "preaim": trend("preaim", True)})
    assert r.kind == "strafes" and len(r.also) == 2 and r.minutes == 10


def test_all_green_only_when_something_was_judged():
    assert R.prescribe(gate("normal"), {}).line() == R.ALL_GREEN
    assert R.prescribe(None, {"preaim": trend("preaim", False)}).kind == "green"
    nothing = R.prescribe(None, {})
    assert nothing.kind == "no_data" and nothing.line().startswith("Nothing to compare yet")
    assert R.prescribe(gate("no_baseline"), {}).kind == "no_data"


def _store_matches(ctx, monkeypatch, reaction_recent, reaction_old, n_recent=15, n_old=30):
    games = []
    for i in range(n_recent + n_old):
        g = copy.deepcopy(FIXTURE)
        g["id"] = f"m{i}"
        g["finished_at"] = (datetime.datetime(2026, 11, 12, 22) - datetime.timedelta(hours=i)).isoformat() + "Z"
        base = reaction_recent if i < n_recent else reaction_old
        g["stats"][0]["reaction_time"] = base + (i % 5 - 2) * 0.01      # small spread
        games.append(g)
    monkeypatch.setattr(L, "_get", lambda url, key, timeout=15: games)
    L.sync(ctx.db, L.LeetifyConfig(steam_id=ME, api_key="k"))


def test_trend_flags_only_a_difference_bigger_than_the_noise(ctx, monkeypatch):
    _store_matches(ctx, monkeypatch, reaction_recent=0.70, reaction_old=0.50)
    t = R.leetify_trends(ctx.db, ME)["reaction_time"]
    assert t.worse and t.n_recent == 15 and t.n_baseline == 30
    assert t.recent == pytest.approx(700, abs=5) and t.baseline == pytest.approx(500, abs=5)


def test_same_level_is_not_flagged(ctx, monkeypatch):
    _store_matches(ctx, monkeypatch, reaction_recent=0.50, reaction_old=0.50)
    assert not R.leetify_trends(ctx.db, ME)["reaction_time"].worse


def test_too_few_matches_means_no_trend(ctx, monkeypatch):
    _store_matches(ctx, monkeypatch, reaction_recent=0.7, reaction_old=0.5, n_old=10)
    assert R.leetify_trends(ctx.db, ME) == {}


def test_card_button_shows_one_line(ctx, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from interface.warmup_card import WarmupGateCard
    _store_matches(ctx, monkeypatch, reaction_recent=0.70, reaction_old=0.50)
    L.save_config(ctx.db, L.LeetifyConfig(steam_id=ME, api_key="k"))
    card = WarmupGateCard(ctx)
    card.routine_btn.click()
    assert card.routine_lbl.text().startswith("9 min: 4 min KovaaK's Pasu")
    assert "Reaction time" in card.routine_lbl.toolTip()
