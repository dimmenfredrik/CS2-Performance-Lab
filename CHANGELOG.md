# Changelog

Each version comes in its own folder, `CS2_Performance_Lab_vX.YY`. Your data is not in these folders
(it is in `%APPDATA%\CS2PerformanceLab`), so every version uses the same history, and you can keep an
older folder as a fallback. An older version will refuse to open a database that a newer version has
upgraded; a backup is made automatically before every upgrade.

## v1.04 — Movement Lab 3-state flow, Leetify integration, session insight engine

### Movement Lab — Ready → Active → Review
- Three-state UX: Ready panel (pick session type, see current config), Active panel (live stats + chart),
  Review panel (finding + suggestion after the session ends). One `QStackedWidget`, no button clutter.
- Session types on the Ready panel: **Baseline** (builds your comparison pool), **Deathmatch** (tracked,
  kept separate from baseline stats), **Warmup** (logged for reference, not counted). Config summary shown
  before you start.
- Review panel: coloured finding card (green/amber/red dot + title + detail) and a suggestion card with a
  white accent bar. Suggestions flagged as hypotheses are marked clearly.
- Gear dialog accessible from both Ready and Active states: classifier settings (preset, tolerance, cutoff),
  physical input check, software timing check.
- New session contexts in the database: `baseline`, `deathmatch`, `warmup` (alongside existing `drill`,
  `free_play`, `unspecified`).

### Schema v4 — Leetify match history
- New `leetify_matches` table: match ID, map, aim rating, Leetify rating, CT/T aim rating, raw JSON,
  link to lab session, link to hardware config, fetch timestamp.
- No-delete trigger: Leetify history cannot be removed.

### Leetify integration (`services/leetify_service.py`)
- Fetches your match list and per-match stats from `api.leetify.com` using your Steam64 ID and API key.
- Links matches to lab sessions by timestamp proximity (±90 minutes).
- Handles all three Leetify API response shapes and both unix and ISO 8601 timestamps.
- Config stored in `user_settings` (key `leetify_config`).

### Aim Lab page — real page
- Steam64 ID and API key setup form; Save and Sync buttons.
- Match table: Date, Map, Aim rating, Leetify rating, Lab session linked (if any).
- Thread-safe background sync (Qt signal bridge).

### Session insight engine (`services/insight_service.py`)
- Analyses a completed session against your baseline pool.
- Outputs one `Finding` (what happened) and one `Suggestion` (what to do) per session.
- Guards: requires ≥3 baseline sessions and ≥5 strafe events; blocks change suggestions until a streak
  of ≥3 consecutive deviating sessions is confirmed. Never recommends a change from one session alone.
- Review panel reads from this service automatically when a session ends.

## v1.03 — Raw data kept for accuracy checks
- Every physical input check and software timing check now saves its raw timestamps and result to
  `%APPDATA%\\CS2PerformanceLab\\diagnostics\\` (one small JSON file per run). Nothing else changed.
- Log files kept longer (10 files of 5 MB).

## v1.02 — Overlay, hotkeys, sound cues, physical input check
- Overlay: always-on-top, click-through window with the latest result, A/D key states and timing; minimal and
  expanded modes; adjustable position, size and opacity. Position and size follow the screen resolution
  (same place at 1280×960 and 1024×768). Optional narrower drawing for 4:3 stretched.
- Global hotkeys (Windows RegisterHotKey): show/hide overlay, monitoring on/off. Configurable.
- Optional sound cues, off by default: low tone = late, high tone = early, optional tick for perfect.
- Physical input check: finds your keyboard's reporting rhythm in 30 seconds of real key presses and measures
  timing jitter around it.
- The generated-key self-test is renamed "Software timing check" and described as software-only.
- Tray menu: show/hide overlay.
- FACEIT is out of scope: not developed or tested for it.

## v1.01 — Strafe monitoring (Phase A)
- Counter-strafe monitoring engine: A/D overlap and gap per direction switch, read through Windows Raw Input
  in a separate process.
- Live view in Movement Lab: latest result, statistics by direction, chart of recent strafes.
- Raw timing is stored; perfect/early/late is worked out on display, with adjustable tolerance.
- App stays in the system tray when the window is closed; monitoring continues.
- Software timing self-test.
- Backups reduced to one per day (newest 7 kept); disk use shown under Hardware & Settings.
- Strafe measurements included in CSV/JSON export.
- `start.bat` launcher; libraries are installed once and shared by all version folders.

## v1.00 — Foundation (Milestone 1)
- App shell and dark interface, SQLite database with no-delete protection and backups.
- Configuration snapshots with restore, sessions, dashboard, CS2 sensitivity detection, export.
