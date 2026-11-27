"""SQLite schema and migrations.

Design guarantees enforced *inside the database* (not just by application code):
  * Results are never deleted: DELETE on any result/config table aborts.
  * Recorded values are immutable: measurement values, trial metrics and config
    contents cannot be updated. Bad data is flagged (flagged_invalid) instead.
  * Every measurement carries its provenance (`source`).
"""

MEASUREMENT_SOURCES = ("hardware", "game_telemetry", "estimated", "manual")

MIGRATIONS: list[tuple[int, str]] = [
    (
        1,
        f"""
CREATE TABLE hardware_configs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    content_hash  TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    notes         TEXT NOT NULL DEFAULT '',
    config_json   TEXT NOT NULL,
    created_at    TEXT NOT NULL
);

CREATE TABLE config_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    config_id   INTEGER NOT NULL REFERENCES hardware_configs(id),
    event_type  TEXT NOT NULL CHECK (event_type IN ('set_current', 'restored')),
    note        TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE TABLE sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    uuid            TEXT NOT NULL UNIQUE,
    started_at      TEXT NOT NULL,
    ended_at        TEXT,
    status          TEXT NOT NULL CHECK (status IN ('active', 'completed', 'interrupted')),
    stage           TEXT NOT NULL DEFAULT 'unassigned',
    config_id       INTEGER NOT NULL REFERENCES hardware_configs(id),
    self_rating     INTEGER CHECK (self_rating BETWEEN 1 AND 5),
    notes           TEXT NOT NULL DEFAULT '',
    flagged_invalid INTEGER NOT NULL DEFAULT 0,
    flag_reason     TEXT NOT NULL DEFAULT ''
);

CREATE TABLE trials (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       INTEGER NOT NULL REFERENCES sessions(id),
    config_id        INTEGER NOT NULL REFERENCES hardware_configs(id),
    test_type        TEXT NOT NULL,
    protocol_version TEXT NOT NULL,
    block_index      INTEGER NOT NULL DEFAULT 0,
    attempt_index    INTEGER NOT NULL DEFAULT 0,
    started_at       TEXT NOT NULL,
    duration_ms      REAL,
    is_warmup        INTEGER NOT NULL DEFAULT 0,
    flagged_invalid  INTEGER NOT NULL DEFAULT 0,
    flag_reason      TEXT NOT NULL DEFAULT '',
    raw_data_path    TEXT
);

CREATE TABLE measurements (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    trial_id  INTEGER NOT NULL REFERENCES trials(id),
    metric    TEXT NOT NULL,
    value     REAL NOT NULL,
    unit      TEXT NOT NULL DEFAULT '',
    source    TEXT NOT NULL CHECK (source IN {MEASUREMENT_SOURCES!r})
);

CREATE INDEX idx_trials_session ON trials(session_id);
CREATE INDEX idx_trials_config ON trials(config_id, test_type);
CREATE INDEX idx_meas_trial ON measurements(trial_id);
CREATE INDEX idx_events_time ON config_events(created_at);

-- No-delete guarantees ------------------------------------------------------
CREATE TRIGGER no_delete_configs BEFORE DELETE ON hardware_configs
BEGIN SELECT RAISE(ABORT, 'Historical configurations cannot be deleted'); END;
CREATE TRIGGER no_delete_events BEFORE DELETE ON config_events
BEGIN SELECT RAISE(ABORT, 'Configuration history cannot be deleted'); END;
CREATE TRIGGER no_delete_sessions BEFORE DELETE ON sessions
BEGIN SELECT RAISE(ABORT, 'Sessions cannot be deleted; flag them as invalid instead'); END;
CREATE TRIGGER no_delete_trials BEFORE DELETE ON trials
BEGIN SELECT RAISE(ABORT, 'Trials cannot be deleted; flag them as invalid instead'); END;
CREATE TRIGGER no_delete_measurements BEFORE DELETE ON measurements
BEGIN SELECT RAISE(ABORT, 'Measurements cannot be deleted'); END;

-- Immutability of recorded content ----------------------------------------
CREATE TRIGGER immutable_config_content BEFORE UPDATE OF config_json, content_hash ON hardware_configs
BEGIN SELECT RAISE(ABORT, 'Configuration contents are immutable; save a new configuration'); END;
CREATE TRIGGER immutable_measurements BEFORE UPDATE ON measurements
BEGIN SELECT RAISE(ABORT, 'Measurements are immutable'); END;
CREATE TRIGGER immutable_trial_core BEFORE UPDATE OF session_id, config_id, test_type, protocol_version,
    started_at, duration_ms ON trials
BEGIN SELECT RAISE(ABORT, 'Recorded trial data is immutable; flag the trial instead'); END;
CREATE TRIGGER immutable_session_config BEFORE UPDATE OF config_id, started_at, uuid ON sessions
BEGIN SELECT RAISE(ABORT, 'A session''s configuration and start time are immutable'); END;
""",
    ),
    (
        2,
        """
ALTER TABLE sessions ADD COLUMN context TEXT NOT NULL DEFAULT 'unspecified';
ALTER TABLE sessions ADD COLUMN auto_created INTEGER NOT NULL DEFAULT 0;

-- One row per measured A/D transition. Only measurements are stored; the
-- perfect/early/late label is computed from offset_us when read.
--   occurred_ms   wall-clock time, milliseconds since 1970 (UTC)
--   direction     'AD' = A to D, 'DA' = D to A
--   offset_us     signed microseconds: negative = overlap, positive = gap
--   prev_hold_us  how long the outgoing key was held before the switch began
--   source        1 = Windows Raw Input key events
-- The configuration is the session's configuration (one per session).
CREATE TABLE strafe_events (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    occurred_ms   INTEGER NOT NULL,
    direction     TEXT NOT NULL CHECK (direction IN ('AD', 'DA')),
    offset_us     INTEGER NOT NULL,
    prev_hold_us  INTEGER,
    source        INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX idx_strafe_session ON strafe_events(session_id);
CREATE TRIGGER no_delete_strafes BEFORE DELETE ON strafe_events
BEGIN SELECT RAISE(ABORT, 'Strafe measurements cannot be deleted; flag the session instead'); END;
CREATE TRIGGER immutable_strafes BEFORE UPDATE ON strafe_events
BEGIN SELECT RAISE(ABORT, 'Strafe measurements are immutable'); END;

CREATE TABLE user_settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);

-- Results of the capture timing self-test (measured accuracy of the input capture).
CREATE TABLE capture_selftests (
    id                INTEGER PRIMARY KEY,
    ran_at            TEXT NOT NULL,
    n_sent            INTEGER NOT NULL,
    n_matched         INTEGER NOT NULL,
    mean_error_us     REAL,
    sd_error_us       REAL,
    p95_abs_error_us  REAL,
    max_abs_error_us  REAL,
    mean_latency_us   REAL,
    note              TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER no_delete_selftests BEFORE DELETE ON capture_selftests
BEGIN SELECT RAISE(ABORT, 'Self-test history cannot be deleted'); END;
""",
    ),
    (
        3,
        """
-- Results of the physical input check (real key presses; see monitoring/validation.py).
CREATE TABLE input_validations (
    id               INTEGER PRIMARY KEY,
    ran_at           TEXT NOT NULL,
    n_events         INTEGER NOT NULL,
    n_intervals      INTEGER NOT NULL,
    interval_us      INTEGER,
    jitter_sd_us     REAL,
    p95_residual_us  REAL,
    note             TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER no_delete_input_validations BEFORE DELETE ON input_validations
BEGIN SELECT RAISE(ABORT, 'Validation history cannot be deleted'); END;
""",
    ),
    (
        4,
        """
-- Leetify match data fetched from the public API, keyed by Leetify's own match ID.
-- session_id and hardware_config_id are nullable: a match may be linked to a lab session
-- after the fact by timestamp proximity, or may have no corresponding lab session at all.
CREATE TABLE leetify_matches (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    match_id            TEXT NOT NULL UNIQUE,
    played_at           INTEGER NOT NULL,   -- unix timestamp (UTC)
    map_name            TEXT,
    aim_rating          REAL,               -- Leetify aim rating 0-100
    leetify_rating      REAL,               -- overall Leetify rating 0-100
    ct_aim_rating       REAL,
    t_aim_rating        REAL,
    match_data_json     TEXT,               -- full parsed JSON blob
    session_id          INTEGER REFERENCES sessions(id),
    hardware_config_id  INTEGER REFERENCES hardware_configs(id),
    fetched_at          INTEGER NOT NULL    -- unix timestamp when we fetched this
);
CREATE INDEX idx_leetify_played ON leetify_matches(played_at DESC);
CREATE INDEX idx_leetify_session ON leetify_matches(session_id);
CREATE TRIGGER no_delete_leetify BEFORE DELETE ON leetify_matches
BEGIN SELECT RAISE(ABORT, 'Leetify match history cannot be deleted'); END;
""",
    ),
    (
        5,
        """
-- Warmup Gate: one row per gaming day (see services/warmup_gate.py), computed from that
-- day's first strafes. Stored as it was judged that day so the gate itself can later be
-- checked against Leetify results. A new method_version adds rows; old rows stay.
--   gate_day          local gaming day, YYYY-MM-DD (a day starts at 06:00 local time)
--   abs_median_us     |median offset| of the window: distance from a perfect switch
--   iqr_us            spread of the signed offset (75th - 25th percentile)
--   overlap_rate      share of strafes with both keys down at once (0-1)
--   verdict           too_few | no_baseline | normal | outside
--   detail_json       ranges and the measures that were outside, as shown to the user
CREATE TABLE warmup_checks (
    id               INTEGER PRIMARY KEY,
    gate_day         TEXT NOT NULL,
    method_version   TEXT NOT NULL,
    window_start_ms  INTEGER NOT NULL,
    window_end_ms    INTEGER NOT NULL,
    config_id        INTEGER REFERENCES hardware_configs(id),
    n_strafes        INTEGER NOT NULL,
    median_us        REAL,
    abs_median_us    REAL,
    iqr_us           REAL,
    overlap_rate     REAL,
    game_mode        TEXT,
    map_name         TEXT,
    verdict          TEXT NOT NULL CHECK (verdict IN ('too_few', 'no_baseline', 'normal', 'outside')),
    detail_json      TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    UNIQUE (gate_day, method_version)
);
CREATE TRIGGER no_delete_warmup_checks BEFORE DELETE ON warmup_checks
BEGIN SELECT RAISE(ABORT, 'Warmup checks cannot be deleted'); END;
CREATE TRIGGER immutable_warmup_checks BEFORE UPDATE ON warmup_checks
BEGIN SELECT RAISE(ABORT, 'Warmup checks are immutable; add a row with a new method_version'); END;

-- Fast-loop A/B tests: one setting, two saved configurations, A B B A blocks per sitting.
-- Block results are not stored here: each block is its own session, and its numbers are
-- computed from that session's strafe_events when read.
CREATE TABLE fast_loop_tests (
    id             INTEGER PRIMARY KEY,
    created_at     TEXT NOT NULL,
    setting        TEXT NOT NULL CHECK (setting IN ('rapid_trigger', 'sensitivity', 'actuation', 'other')),
    description    TEXT NOT NULL DEFAULT '',
    config_a_id    INTEGER NOT NULL REFERENCES hardware_configs(id),
    config_b_id    INTEGER NOT NULL REFERENCES hardware_configs(id),
    block_seconds  INTEGER NOT NULL DEFAULT 210,
    min_days       INTEGER NOT NULL DEFAULT 3,
    status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'completed', 'abandoned')),
    ended_at       TEXT,
    CHECK (config_a_id <> config_b_id)
);
CREATE TABLE fast_loop_blocks (
    id             INTEGER PRIMARY KEY,
    test_id        INTEGER NOT NULL REFERENCES fast_loop_tests(id),
    gate_day       TEXT NOT NULL,
    sitting_index  INTEGER NOT NULL,
    block_index    INTEGER NOT NULL CHECK (block_index BETWEEN 0 AND 3),
    arm            TEXT NOT NULL CHECK (arm IN ('A', 'B')),
    config_id      INTEGER NOT NULL REFERENCES hardware_configs(id),
    session_id     INTEGER REFERENCES sessions(id),
    started_at     TEXT NOT NULL,
    ended_at       TEXT,
    status         TEXT NOT NULL DEFAULT 'running'
                   CHECK (status IN ('running', 'done', 'interrupted', 'setup_uncertain')),
    UNIQUE (test_id, gate_day, sitting_index, block_index)
);
CREATE INDEX idx_fast_loop_blocks_test ON fast_loop_blocks(test_id);
CREATE TRIGGER no_delete_fast_loop_tests BEFORE DELETE ON fast_loop_tests
BEGIN SELECT RAISE(ABORT, 'Fast-loop tests cannot be deleted; mark them abandoned'); END;
CREATE TRIGGER no_delete_fast_loop_blocks BEFORE DELETE ON fast_loop_blocks
BEGIN SELECT RAISE(ABORT, 'Fast-loop blocks cannot be deleted'); END;
CREATE TRIGGER immutable_fast_loop_test_core BEFORE UPDATE OF setting, config_a_id, config_b_id, created_at
    ON fast_loop_tests
BEGIN SELECT RAISE(ABORT, 'A test keeps its setting and configurations; start a new test instead'); END;
CREATE TRIGGER immutable_fast_loop_block_core BEFORE UPDATE OF test_id, gate_day, sitting_index, block_index,
    arm, config_id ON fast_loop_blocks
BEGIN SELECT RAISE(ABORT, 'A block keeps its arm and configuration'); END;
""",
    ),
    (
        6,
        """
-- What CS2 reported (Game State Integration) when a session was opened automatically.
-- game_mode is stored raw (e.g. 'deathmatch', 'competitive'); NULL = unknown / not reported.
ALTER TABLE sessions ADD COLUMN game_mode TEXT;
ALTER TABLE sessions ADD COLUMN map_name TEXT;
""",
    ),
    (
        7,
        """
-- Estimated "early shot" timing: a Mouse1 press that landed shortly after a counter-strafe key
-- press (see monitoring/early_shot.py). This is a coarse ESTIMATE of shooting before the stop
-- likely settled, not a reconstruction of CS2's own accuracy model, so only the shots that
-- qualified are stored here rather than every Mouse1 press.
--   occurred_ms   wall-clock time of the Mouse1 press, milliseconds since 1970 (UTC)
--   offset_us     time from the counter-strafe key press to this shot, in microseconds (>= 0)
--   window_us     the early-shot window in effect when this was recorded, for later re-analysis
--   source        1 = Windows Raw Input key/mouse events
-- Older sessions simply have no rows here (count 0), so this is backward compatible with no
-- migration of existing data needed.
CREATE TABLE early_shot_events (
    id            INTEGER PRIMARY KEY,
    session_id    INTEGER NOT NULL REFERENCES sessions(id),
    occurred_ms   INTEGER NOT NULL,
    offset_us     INTEGER NOT NULL,
    window_us     INTEGER NOT NULL,
    source        INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX idx_early_shot_session ON early_shot_events(session_id);
CREATE TRIGGER no_delete_early_shots BEFORE DELETE ON early_shot_events
BEGIN SELECT RAISE(ABORT, 'Early-shot measurements cannot be deleted; flag the session instead'); END;
CREATE TRIGGER immutable_early_shots BEFORE UPDATE ON early_shot_events
BEGIN SELECT RAISE(ABORT, 'Early-shot measurements are immutable'); END;
""",
    ),
]
