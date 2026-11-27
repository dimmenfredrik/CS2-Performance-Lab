"""CS2 watcher, Game State Integration, recording gate, auto sessions and the Warmup Gate card."""
import json
import os
import time
import urllib.request

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication  # noqa: E402

from monitoring import selftest  # noqa: E402
from monitoring.service import MonitorService  # noqa: E402
from services import gsi as GSI  # noqa: E402
from services.cs2_watch import Cs2Watcher  # noqa: E402
from tests.test_monitor_service import FakeCapture, strafe  # noqa: E402

ME, OTHER = "76561190000000001", "76561190000000002"


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def monitor(app, ctx, baseline_config):
    ctx.configs.save_and_set_current(baseline_config, "Base")
    m = MonitorService(ctx, capture_factory=FakeCapture)
    yield m
    m.stop()


def payload(mode="deathmatch", map_name="de_mirage", map_phase="live", round_phase="live",
            player=ME, activity="playing", health=100, token="tok", in_game=True):
    p = {"auth": {"token": token}, "provider": {"steamid": ME},
         "player": {"steamid": player, "activity": activity, "state": {"health": health}}}
    if in_game:
        p["map"] = {"mode": mode, "name": map_name, "phase": map_phase}
        p["round"] = {"phase": round_phase}
    return p


# ── game state rules ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("kwargs, playing", [
    ({}, True),
    ({"health": 0}, False),                       # dead
    ({"player": OTHER}, False),                   # spectating someone else
    ({"activity": "menu"}, False),                # pause menu / scoreboard menus
    ({"activity": "textinput"}, False),           # typing in chat (A/D would look like strafes)
    ({"round_phase": "freezetime"}, False),       # buy time
    ({"in_game": False}, False),                  # main menu
    ({"map_phase": "warmup"}, True),              # warmup still counts as playing
])
def test_alive_and_playing(kwargs, playing):
    assert GSI.parse(payload(**kwargs)).alive_and_playing is playing


@pytest.mark.parametrize("kwargs, context", [
    ({"mode": "deathmatch"}, "deathmatch"),
    ({"mode": "competitive"}, "match"),
    ({"mode": "premier"}, "match"),
    ({"mode": "competitive", "map_phase": "warmup"}, "warmup"),
    ({"mode": "casual"}, "free_play"),
    ({"in_game": False}, None),
])
def test_session_context(kwargs, context):
    assert GSI.parse(payload(**kwargs)).session_context == context


def test_token_must_match():
    assert GSI.token_ok(payload(token="tok"), "tok")
    assert not GSI.token_ok(payload(token="nope"), "tok")
    assert not GSI.token_ok({"provider": {}}, "tok")


# ── cfg file ──────────────────────────────────────────────────────────────────

def test_cfg_install_only_touches_our_file(tmp_path):
    cfg_dir = tmp_path / "Steam" / GSI.CS2_SUBPATH
    cfg_dir.mkdir(parents=True)
    (cfg_dir / "autoexec.cfg").write_text("sensitivity 1.5\n")
    assert GSI.find_cfg_dir([tmp_path / "Steam"]) == cfg_dir
    path, changed = GSI.install_cfg(cfg_dir, 31982, "abc123")
    text = path.read_text()
    assert changed and path.name == GSI.CFG_FILENAME
    assert '"uri"       "http://127.0.0.1:31982"' in text and '"token" "abc123"' in text
    assert '"player_state" "1"' in text and '"map"          "1"' in text
    assert GSI.install_cfg(cfg_dir, 31982, "abc123") == (path, False)      # unchanged -> not rewritten
    assert (cfg_dir / "autoexec.cfg").read_text() == "sensitivity 1.5\n"   # other files untouched


def test_steam_library_folders_are_followed(tmp_path):
    root, lib = tmp_path / "Steam", tmp_path / "Games" / "SteamLibrary"
    (root / "steamapps").mkdir(parents=True)
    (root / "steamapps" / "libraryfolders.vdf").write_text(
        '"libraryfolders"\n{\n "1"\n {\n  "path"  "%s"\n }\n}\n' % str(lib).replace("\\", "\\\\"))
    (lib / GSI.CS2_SUBPATH).mkdir(parents=True)
    assert GSI.find_cfg_dir([root]) == lib / GSI.CS2_SUBPATH


# ── listener ──────────────────────────────────────────────────────────────────

def _post(port, body):
    req = urllib.request.Request(f"http://127.0.0.1:{port}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=2).read()


def test_listener_accepts_only_our_token():
    got = []
    server = GSI.GsiServer("tok", got.append)
    port = server.start(39000)
    try:
        _post(port, payload(token="wrong"))
        _post(port, payload(token="tok"))
        deadline = time.time() + 2
        while not got and time.time() < deadline:
            time.sleep(0.02)
        assert len(got) == 1 and got[0]["map"]["name"] == "de_mirage"
        assert server._httpd.server_address[0] == "127.0.0.1"
    finally:
        server.stop()


# ── CS2 watcher ───────────────────────────────────────────────────────────────

def test_watcher_reports_start_and_stop(app):
    running = {"v": False}
    w = Cs2Watcher(probe=lambda: running["v"])
    events = []
    w.started.connect(lambda: events.append("start"))
    w.stopped.connect(lambda: events.append("stop"))
    w.poll()
    running["v"] = True
    w.poll()
    w.poll()
    running["v"] = False
    w.poll()
    assert events == ["start", "stop"]


# ── monitor: gate and automatic sessions ──────────────────────────────────────

def test_strafes_are_skipped_unless_alive_and_playing(monitor, ctx, app):
    state = {"allowed": False}
    monitor.recording_gate = lambda: state["allowed"]
    monitor.start()
    app.processEvents()
    strafe(monitor, 0, gap_ms=3)
    assert monitor.skipped_not_playing == 1 and ctx.sessions.active_session() is None
    state["allowed"] = None          # no game state -> record as before
    strafe(monitor, 1000, gap_ms=3)
    state["allowed"] = True
    strafe(monitor, 2000, gap_ms=3)
    monitor.flush()
    assert ctx.db.query_one("SELECT COUNT(*) AS n FROM strafe_events")["n"] == 2


def test_mode_or_map_change_starts_a_new_labelled_session(monitor, ctx, app):
    monitor.start()
    app.processEvents()
    monitor.set_game_context("deathmatch", "deathmatch", "de_mirage")
    strafe(monitor, 0, gap_ms=3)
    first = ctx.sessions.active_session()
    assert (first["context"], first["game_mode"], first["map_name"]) == ("deathmatch", "deathmatch", "de_mirage")
    monitor.set_game_context("deathmatch", "deathmatch", "de_mirage")    # same -> same session
    strafe(monitor, 1000, gap_ms=3)
    assert ctx.sessions.active_session()["id"] == first["id"]
    monitor.set_game_context(None, None, None)                          # main menu -> nothing changes
    assert ctx.sessions.active_session()["id"] == first["id"]
    monitor.set_game_context("match", "competitive", "de_nuke")
    assert ctx.sessions.active_session() is None                        # closed; next strafe opens the new one
    strafe(monitor, 2000, gap_ms=3)
    second = ctx.sessions.active_session()
    assert second["id"] != first["id"] and second["map_name"] == "de_nuke" and second["context"] == "match"


def test_sessions_the_user_started_are_left_alone(monitor, ctx, app):
    sid = ctx.sessions.start(ctx.configs.current_id(), context="drill")
    monitor.start()
    app.processEvents()
    strafe(monitor, 0, gap_ms=3)
    monitor.set_game_context("match", "competitive", "de_nuke")
    assert ctx.sessions.active_session()["id"] == sid


def test_software_timing_check_is_disabled(monitor):
    out = []
    monitor.selftest_finished.connect(out.append)
    monitor.run_selftest()
    assert out and out[0]["note"] == selftest.DISABLED_REASON
    with pytest.raises(RuntimeError):
        selftest.inject()


# ── automation end to end ────────────────────────────────────────────────────

def test_cs2_opening_starts_monitoring_and_closing_stops_it(monitor, ctx, app, tmp_path):
    from services.automation import Automation
    (tmp_path / "Steam" / GSI.CS2_SUBPATH).mkdir(parents=True)
    running = {"v": False}
    gsi = GSI.GsiService(ctx.db, steam_roots=[tmp_path / "Steam"])
    auto = Automation(ctx, monitor, watcher=Cs2Watcher(probe=lambda: running["v"]), gsi=gsi)
    auto.start()
    try:
        assert (tmp_path / "Steam" / GSI.CS2_SUBPATH / GSI.CFG_FILENAME).exists()
        assert not monitor.monitoring
        running["v"] = True
        auto.watcher.poll()
        assert monitor.monitoring
        gsi._on_payload(payload(mode="deathmatch", map_name="de_inferno"))
        assert monitor._game == ("deathmatch", "deathmatch", "de_inferno")
        assert monitor.recording_gate() is True
        assert "deathmatch on de_inferno" in auto.status_text() and "recording" in auto.status_text()
        gsi._on_payload(payload(health=0))
        assert monitor.recording_gate() is False
        running["v"] = False
        auto.watcher.poll()
        assert not monitor.monitoring
    finally:
        auto.stop()


def test_monitoring_the_user_started_is_not_stopped_when_cs2_closes(monitor, ctx, app, tmp_path):
    from services.automation import Automation
    running = {"v": False}
    auto = Automation(ctx, monitor, watcher=Cs2Watcher(probe=lambda: running["v"]),
                      gsi=GSI.GsiService(ctx.db, steam_roots=[tmp_path]))
    auto.start()
    try:
        monitor.start()                  # started by hand before CS2
        running["v"] = True
        auto.watcher.poll()
        running["v"] = False
        auto.watcher.poll()
        assert monitor.monitoring
    finally:
        auto.stop()


# ── Warmup Gate card ─────────────────────────────────────────────────────────

def test_warmup_card_shows_progress_and_saves_the_rule(app, ctx, monitor):
    from interface.warmup_card import WarmupGateCard
    from services import warmup_gate as G
    card = WarmupGateCard(ctx)
    assert card.headline.text() == "No strafes yet today"
    monitor.start()
    app.processEvents()
    now_ms = int(time.time() * 1000)
    for i in range(5):
        strafe(monitor, i * 1000, gap_ms=3)
    monitor.flush()
    card.refresh()
    assert card.headline.text().startswith("Recording · 5 strafes")
    card.rule.setText("  5 more minutes of DM  ")
    card._save_rule()
    assert G.user_rule(ctx.db) == "5 more minutes of DM"
    assert now_ms > 0
