"""Leetify integration: parsing the real API shape, syncing, config linking, stats gating."""
import copy
import datetime
import json
import threading
from pathlib import Path

import pytest

from services import leetify_service as L

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "leetify_match.json").read_text())
ME = "76561190000000000"


def _ts(iso: str) -> int:
    return int(datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp())


def _match(i: int, finished_at: str, ratio: float = 0.8) -> dict:
    m = copy.deepcopy(FIXTURE)
    m["id"] = f"match-{i}"
    m["finished_at"] = finished_at
    m["stats"][0]["counter_strafing_shots_good_ratio"] = ratio
    return m


def test_parse_real_shape_picks_the_player_and_skips_others():
    data = copy.deepcopy(FIXTURE)
    other = dict(data["stats"][0], steam64_id="76561190000009999", leetify_rating=0.99)
    data["stats"].insert(0, other)
    row = L._parse_match(data["id"], data, ME)
    assert row["played_at"] == _ts(FIXTURE["finished_at"])
    assert row["map_name"] == FIXTURE["map_name"]
    assert row["leetify_rating"] == pytest.approx(FIXTURE["stats"][0]["leetify_rating"])
    assert row["aim_rating"] is None  # the API has no per-match aim rating; never invented


def test_parse_keeps_zero_values():
    data = copy.deepcopy(FIXTURE)
    data["stats"][0]["leetify_rating"] = 0
    assert L._parse_match("x", data, ME)["leetify_rating"] == 0.0


def test_player_metrics_scaling():
    m = L.player_metrics(json.dumps(FIXTURE), ME)
    s = FIXTURE["stats"][0]
    assert m["counter_strafing_shots_good_ratio"] == pytest.approx(s["counter_strafing_shots_good_ratio"] * 100)
    assert m["reaction_time"] == pytest.approx(s["reaction_time"] * 1000)
    assert L.player_metrics(json.dumps(FIXTURE), "someone-else") == {}


def test_sync_stores_all_matches_once(ctx, monkeypatch):
    games = [_match(i, f"2026-11-1{i % 5}T20:00:00.000Z") for i in range(30)]
    monkeypatch.setattr(L, "_get", lambda url, key, timeout=15: games)
    cfg = L.LeetifyConfig(steam_id=ME, api_key="k")
    first = L.sync(ctx.db, cfg)
    assert first["new"] == 30 and first["error"] is None   # no 20-match cap
    again = L.sync(ctx.db, cfg)
    assert again["new"] == 0
    info = L.last_sync(ctx.db)
    assert info["ok"] is True


def test_sync_error_is_reported_and_recorded(ctx, monkeypatch):
    def boom(url, key, timeout=15):
        raise L.LeetifyAPIError("HTTP 401")
    monkeypatch.setattr(L, "_get", boom)
    res = L.sync(ctx.db, L.LeetifyConfig(steam_id=ME, api_key="bad"))
    assert res["error"] == "HTTP 401"
    assert L.last_sync(ctx.db)["ok"] is False


def test_sync_works_from_a_worker_thread_with_its_own_connection(ctx, monkeypatch):
    from database.database import Database
    monkeypatch.setattr(L, "_get", lambda url, key, timeout=15: [_match(1, "2026-11-12T20:00:00.000Z")])
    out = {}

    def work():
        db = Database(ctx.db.path)
        try:
            out.update(L.sync(db, L.LeetifyConfig(steam_id=ME, api_key="k")))
        finally:
            db.close()
    t = threading.Thread(target=work)
    t.start()
    t.join()
    assert out["new"] == 1


def _add_event(ctx, config_id: int, iso: str) -> None:
    ctx.db.execute("INSERT INTO config_events(config_id, event_type, note, created_at) VALUES (?,?,?,?)",
                   (config_id, "set_current", "test", iso))


def test_config_at_uses_config_current_when_match_finished(ctx, baseline_config):
    cid, _created = ctx.configs.save(baseline_config, name="A")
    _add_event(ctx, cid, "2026-11-10T00:00:00.000+00:00")
    assert L.config_at(ctx.db, _ts("2026-11-09T12:00:00Z")) is None      # before any config
    assert L.config_at(ctx.db, _ts("2026-11-12T12:00:00Z")) == cid


def test_stats_hidden_until_enough_matches(ctx, monkeypatch):
    few = [_match(i, "2026-11-12T20:00:00.000Z") for i in range(L.MIN_MATCHES_PER_CONFIG - 1)]
    monkeypatch.setattr(L, "_get", lambda url, key, timeout=15: few)
    L.sync(ctx.db, L.LeetifyConfig(steam_id=ME, api_key="k"))
    groups = L.stats_by_config(ctx.db, ME)
    total = sum(g["n"] for g in groups)
    assert total == L.MIN_MATCHES_PER_CONFIG - 1
    assert all(not g["enough"] and g["metrics"]["counter_strafing_shots_good_ratio"]["mean"] is None
               for g in groups)


def test_stats_shown_with_interval_once_enough(ctx, monkeypatch):
    n = L.MIN_MATCHES_PER_CONFIG
    games = [_match(i, "2026-11-12T20:00:00.000Z", ratio=0.7 if i % 2 else 0.9) for i in range(n)]
    monkeypatch.setattr(L, "_get", lambda url, key, timeout=15: games)
    L.sync(ctx.db, L.LeetifyConfig(steam_id=ME, api_key="k"))
    g = [g for g in L.stats_by_config(ctx.db, ME) if g["n"] == n][0]
    e = g["metrics"]["counter_strafing_shots_good_ratio"]
    assert g["enough"]
    assert 70 < e["mean"] < 90 and e["ci95"] > 0
