# Changelog

Each version comes in its own folder, `CS2_Performance_Lab_vX.YY`. Your data is not in these folders
(it is in `%APPDATA%\CS2PerformanceLab`), so every version uses the same history, and you can keep an
older folder as a fallback. An older version will refuse to open a database that a newer version has
upgraded; a backup is made automatically before every upgrade.

## v1.08 update 5 — `start.bat` installs Python itself when it's missing (28 Nov 2026)

- A friend downloading a release no longer needs to install Python by hand first. `start.bat` now checks for
  Python, and if it's not found, installs it automatically: `winget` if available, otherwise a silent,
  per-user install of the official python.org build to `%LOCALAPPDATA%\Programs\CS2PerformanceLabPython` —
  no admin rights required either way. Everything after that (the app's own libraries, then the app) runs
  exactly as before.
- If the automatic install can't complete (no internet, python.org unreachable, `winget` and the direct
  download both fail), `start.bat` says so plainly and falls back to the original two-step manual
  instructions, instead of leaving a cryptic error.
- README's install section updated to match: download the release, double-click `start.bat`, that's it.

## v1.08 update 4 — Estimated "early shot" counter in movement telemetry (28 Nov 2026)

- Layout, colors, spacing and card structure unchanged everywhere, including Optimizer, Setup Evidence and
  Tests Run — new telemetry signal, one new compact line in Movement Lab, nothing else moved.
- New schema migration (v7): an `early_shot_events` table records a Mouse1 press that landed shortly after a
  counter-strafe key press (the key pressed to stop or reverse a strafe). Only the shots that qualify as
  "early" are stored — `occurred_ms`, `offset_us` (counter-press → shot), and the `window_us` in effect at the
  time, so later re-analysis with a different window is possible without re-deriving from raw input. Older
  sessions simply have no rows here (count 0): no backfill or migration of existing data was needed.
- New `monitoring/early_shot.py`: a small, isolated, pure-logic `EarlyShotDetector` — no Windows, no Qt, no
  database — that recognises a counter-strafe key press directly from key state (the opposite key is still
  down, or was released a moment ago) rather than waiting on `TransitionDetector`'s own result, since an
  "overlap"-style switch isn't resolved there until the outgoing key is released, which can be after the shot
  already happened. The early-shot window (150 ms default) and the gap-style pending-release cap (500 ms,
  mirroring `detector.py`'s own capture cap) are both constructor parameters, kept in this one file so they
  can be tuned — or the whole signal ignored — without touching the strafe-transition detector, the
  classifier, or anything that stores data. This is explicitly an ESTIMATE: a coarse timing proxy for
  "fired before the stop likely settled," not a reconstruction of CS2's own accuracy model.
- `monitoring/capture_win.py` (Windows Raw Input) now also registers for the mouse device and forwards Mouse1
  down/up events (`("key", "MOUSE1", is_down, t_us)`) alongside the existing W/A/S/D/F24 stream — still a pure
  listener (`RIDEV_INPUTSINK`), nothing else about mouse movement or other buttons is read or sent anywhere.
- `monitoring/service.py`: `MonitorService` now also feeds A/D key events and Mouse1-down events to an
  `EarlyShotDetector`, batches qualifying early shots the same way strafe transitions are batched, and
  flushes them to a new `StrafeStore.insert_early_shot_batch()` / `early_shot_count()` pair.
- Movement Lab: one new compact line under the existing "All switches" stats tile — no new card, no
  animation — `Est. early shots: 80 / 500 strafes (16%)`, denominator the same "strafes" count already shown
  alongside it. Reads cleanly as `0 / N strafes (0%)` when there's session data but no early shots, and is
  hidden entirely (alongside the rest of the stats tile) when there's no strafe data to show at all.
  `services/session_blocks.py` gained `early_shots_for_sessions()` / `early_shots_for_rollup()`, matching the
  existing `strafes_for_sessions()` / `strafes_for_rollup()` pattern exactly.
- Tests: 23 new (`tests/test_early_shot.py` — pure detector logic; `tests/test_monitor_service.py` — Mouse1
  end to end through `MonitorService`; `tests/test_monitoring.py` — store round-trip, immutability, and old
  sessions reading back a clean 0; `tests/test_session_blocks.py` — the two new query helpers;
  `tests/test_early_shot_ui.py` — the Movement Lab line's text and visibility in all three states).
  269 tests pass (246 + 23 new).

## v1.08 update 3 — Wooting/Wootility sweep + magnetic-keyboard future-proofing (28 Nov 2026)

- Layout, colors, spacing and card structure unchanged everywhere; copy, new fields, and one shared-helper fix.
- Swept the remaining hardcoded "Wooting"/"Wootility" strings: Dashboard's keyboard card now shows the saved
  `model` as its title (was always "Wooting 60HE+") and its "Update setup" tooltip is vendor-neutral; Movement
  Lab's per-key section is "Per-key actuation test" (was "Per-key Wooting test") and its context chip shows the
  saved model's own name via `chip_line()` (was always prefixed "Wooting 60HE+ ·"); the first-run welcome dialog
  no longer names Wooting/Wootility specifically. `interface/setup_text.py`'s `ad_line()`/`chip_line()` (shared
  by the Dashboard, Movement Lab's chip, and the Optimizer's top chip) now show "fixed actuation" instead of a
  bare mm reading for a standard mechanical setup — this is also what fixed the Optimizer's "Current setup" chip.
- `domain/models.py`: `WootingConfig` gets two more backward-compatible fields: `split_rt` (default `True`; when
  `False`, RT press and release are kept identical by the editor, for a driver that only exposes one RT slider)
  and `socd_active` (default `False`, metadata only — tags a setup's sessions so a Snap Tap/SOCD period doesn't
  silently pass as ordinary counter-strafing). `HardwareConfig.from_dict` now rebuilds `WootingConfig` via
  `**kwargs` instead of a hand-listed set of keyword args, so a future field added there will round-trip through
  a saved config automatically — the previous hand-listed version is what silently dropped `model`/`switch_type`
  until update 2's fix, and would have done the same again here.
- `config/hardware_profiles.json`: actuation and Rapid Trigger sensitivity now go down to 0.05 mm (was 0.10 mm)
  in 0.01 mm steps (was 0.05 mm) — the Hardware & Settings spinboxes and their paired sliders pick this up
  automatically, since they already read their range from this file.
- Hardware & Settings, keyboard section: two new checkboxes next to the model/switch-type row — "Split RT
  sensitivity (press / release independent)", checked by default, and "SOCD / Snap Tap active". Unchecking split
  RT immediately syncs every key row's release to its press value and keeps the two mirrored from then on
  (either field can still be typed into; the other follows).
- 13 new tests (the dynamic Dashboard/Movement Lab/Optimizer copy, the step-precision config, split-RT sync in
  both directions, SOCD/split-RT round-trip through the editor and through serialization, old-config defaults);
  246 tests pass.

## v1.08 update 2 — vendor-agnostic keyboard support (27 Nov 2026)

- Layout, colors, spacing and card structure unchanged everywhere; this is new fields + copy only.
- `domain/models.py`: `WootingConfig` gets two new backward-compatible fields — `model` (free text, default
  "Wooting 60HE+") and `switch_type` ("magnetic" or "mechanical", default "magnetic"). A mechanical board skips
  the per-key actuation/Rapid Trigger range validation entirely (there's nothing there to range-check), and
  `summary()` reports "<model> · fixed actuation" instead of a fake mm reading. Fixed a related bug while here:
  `HardwareConfig.from_dict` built `WootingConfig` from explicit keyword args rather than `**kwargs`, so the new
  fields would silently not round-trip through saved configs without this fix.
- Hardware & Settings, keyboard section: the model is now an editable dropdown (Wooting 60HE+, Razer Huntsman V3
  Pro, SteelSeries Apex Pro, DrunkDeer, Other Hall Effect, Standard Mechanical Keyboard, or free text), next to a
  Magnetic/Hall Effect vs. Standard Mechanical switch-type toggle. The card header and the locked-setup card's
  keyboard label now track the selected model. Choosing Standard Mechanical hides the per-key actuation/RT
  travel grid and shows a short explanatory note instead; the locked-setup card shows the model name and "fixed
  actuation" rather than a mm reading for a mechanical setup.
- Optimizer, Section 1 only: "Per-key Wooting test" → "Per-key actuation test", "nothing changes in Wootility" /
  "no Wootility write" → "apply manually in your keyboard software", "candidate Wooting adjustment" → "candidate
  actuation adjustment". For a standard mechanical setup, `services/wooting_suggest.experiments()` /
  `preview_experiments()` now return no hardware-tweak candidates (there's no travel to adjust), and the card
  instead points to Movement Lab for a targeted drill on the same timing asymmetry — both before and after the
  four gates pass. The gate grid itself (sessions/strafes/gap/overlap) is unchanged; only the recommendation
  underneath it differs.
- 17 new tests (domain-model defaults/validation/summary/round-trip, the wooting_suggest gating, the Optimizer
  copy and mechanical fallback, the Hardware & Settings model/switch-type UI); 233 tests pass.

## v1.08 — habit & rhythm coaching copy (27 Nov 2026)

- Text only — no layout, color, spacing, or component changes; all v1.07 soft-card styling is unchanged.
- Movement Lab ("DRILL FOR THE SELECTED SESSION"): the drill text now opens with a plain-English diagnosis
  built from the session's own numbers — median bias (which key, which direction, how late: e.g. "D → A −5.0 ms
  overlap = lifting D late") kept separate from spread/rhythm variance (e.g. "Spread is 33 ms, only 5% within
  ±2 ms—inconsistent cadence between peeks, not just a single fixed delay"). Overlap and gap findings now
  combine into one titled drill (e.g. "Fix D → A Overlap / A → D Gap") with exact reps and minutes, instead of
  two separate generic lines; a wide-spread finding keeps its own separate "Tighten N ms Rhythm Spread" drill.
  Never more than the two drills.
- Optimizer (per-key test hero card): while gates haven't all passed yet, the card's text now states the
  average directional offsets in ms and a "Candidate Wooting profile adjustment (preview — N of 4 gates,
  display only — nothing changes in Wootility)" with the specific actuation / Rapid Trigger values that would
  be tested, computed from the pooled medians alone (`services/wooting_suggest.preview_experiments`), ahead of
  the cross-session agreement gate that the real per-key test still waits for.
- `services/movement_drill.py` and `services/wooting_suggest.py` (new `pooled_medians` fields `spread_ms` /
  `pct_within_tol`, new `preview_experiments()`); 205 tests pass (193 + 12 new, covering the new copy).
- Fix (found testing against a real session): the spread sentence could say "only 8% within ±2 ms—a steady,
  repeatable cadence" in the same breath — a low within-tolerance share now reads as inconsistent even when the
  raw spread sits just under the 40 ms cutoff. 206 tests pass.
- Version string bumped to 1.08 (was left at 1.07 in the first v1.08 package; window title and Quit button now
  read correctly).
- Optimizer, per-key test card, left column only (an explicit exception to "text only" above, requested
  separately): the long recommendation paragraph is replaced by a compact "CANDIDATE TWEAKS" block — a muted
  header, the two rows (overlap / gap, each with its exact value and "3 sess"), and a single muted footer line.
  Drives both the test-ready state (`a.experiments`) and the pre-gate preview (`preview_experiments`) off the
  same `Experiment.compact` field (new); the gate grid, Setup evidence, Tests run, and every other screen are
  untouched. 207 tests pass.
- Hardware & Settings, editor only (card layout, colors, spacing and typography unchanged everywhere else):
  three targeted usability upgrades.
  - Scroll-wheel guard: every spinbox, dropdown and slider in the editor only changes value from a wheel
    scroll while it has focus (click or Tab into it first); an idle scroll over any of them now scrolls the
    page instead, via a Qt event filter installed across the editor (`_WheelGuard`).
  - Sensitivity gets a compact slider (0.20–3.00, step 0.01) next to the number box, two-way synced and
    live-updating eDPI / cm-per-360°; DPI gets four one-click presets (400 / 800 / 1600 / 3200); Actuation,
    RT press and RT release each get an inline slider (0.10–4.00 mm) beside the existing number box, for every
    key row.
  - The mouse model is now an editable dropdown (a few common mice plus free text) instead of a fixed label —
    `MouseConfig.model` (new field, defaults to "Endgame Gear OP1 8K V2", backward-compatible with saved
    configs).
  - 9 new tests (the wheel guard in isolation and wired into the real page, the paired-slider two-way sync,
    the DPI presets, the mouse-model round trip); 216 tests pass.

## v1.07 update 11 — soft grouped style everywhere (27 Nov 2026)

- The soft style is now the app default (`interface/theme.py`): every card 18 px with a faint top highlight and a
  1 px #262B29 border, inner tiles 10 px, buttons and inputs 10 px, quiet buttons and chips as capsules, menus
  and tooltips 12 / 8 px. Status headers are capsules inside their card on every screen (Dashboard included).
- The classifier / input-check dialog is two grouped cards (Classifier; Measurement accuracy).
- The in-game overlay's panel uses the same softer 14 px corners (drawing only; what it shows is unchanged).
- Layout and styling only; 193 tests pass.

## v1.07 update 10 — Hardware & Settings soft grouped cards (27 Nov 2026)

- Soft style (18 px cards, status capsule, capsule buttons) on the locked-in setup, the editor and app settings.
- Setup history is a disclosure ("13 saved setups · load, restore, change log").
- App settings are one row per fact; editable rows (Overlay, Leetify) open their panel from a small Edit button,
  and Data carries a Back up now button. The page fits a 1360 × 880 window.
- All five tabs now share the soft grouped style; the Dashboard keeps its approved grouped lists. 193 tests pass.

## v1.07 update 9 — Optimizer soft grouped cards (27 Nov 2026)

- Soft style on the three numbered sections (18 px cards, status capsules). The per-key status names every
  blocking gate ("blocked by play sessions and A → D") instead of "+1". 193 tests pass.

## v1.07 update 8 — Analytics soft grouped cards (27 Nov 2026)

- Soft style: profile cards with 18 px corners and a status capsule, the minimum-sample tile at 10 px inside them,
  capsule buttons and a capsule "Compare with" picker that unfolds from its edge.
- Each minimum is one instrument row (mark, name, meter, count), so the page fits a 1360 × 880 window.
- The session log is a disclosure ("345 sessions · flag, export"), with fixed column widths and one line per
  session; its strafe column counts the same way as everywhere else (slower than the 200 ms cut-off left out).
- 193 tests pass.

## v1.07 update 7 — Aim Lab soft grouped cards (27 Nov 2026)

- Aim Lab gets the Movement Lab's soft style (`ds.soften`): 18 px cards, 10 px metric tiles 8 px inside them,
  the trend status as a capsule, capsule buttons. "All matches" is a disclosure like the Movement Lab's.
- Layout and data unchanged; 193 tests pass.

## v1.07 update 6 — Movement Lab soft grouped cards (27 Nov 2026)

- Softer grouped surfaces on the Movement Lab: 18 px corners with 10 px inner tiles 8 px inside them (concentric),
  a faint top highlight and a 1 px #262B29 border instead of a hard outline. The verdict status is a tinted capsule
  inside the card instead of a full-width band.
- Direction status words are capsules; the medians are larger (40 px) and their labels quieter, so the numbers
  carry the hierarchy. Disclosure rows are 52 px with 18 px corners; the tools are capsule buttons.
- Other screens keep their approved styling. Layout only; 193 tests pass.

## v1.07 update 5 — Movement Lab disclosures (26 Nov 2026)

- On load the Movement Lab shows only the session picker, setup chip, the A → D / D → A readouts, the drills
  and the −16…+16 ms ruler.
- Two disclosures fold the rest away, each unfolding from its own header (180 ms ease-out, closing 110 ms
  ease-in): "Distribution & all-switch stats" (all-switch numbers + histogram) and "Gates & diagnostics"
  (per-key Wooting test, physical input check, classifier, CSV export, per-direction table). Their headers
  carry a one-line summary (strafes, within ±2 ms, spread / gates met).
- Layout only; 193 tests pass.

## v1.07 update 4 — Movement Lab modules (26 Nov 2026)

- The timing ruler and the all-switch numbers are inset instrument modules inside the verdict card (6 px tiles,
  8 px from the 14 px card edge, faint top highlight); cards and tiles get a slightly stronger top highlight.
- Session picker and setup chip are capsules.
- No overlapping labels: a tick label under a needle is dropped (the needle shows its value), and the
  'all-switch median' label steps clear of the ±2 ms label.
- The per-direction table opens from the tools row, so the page fits a 1360 × 880 window with no scrolling.
- Layout only; 191 tests pass.

## v1.07 update 2 — grouped Dashboard (26 Nov 2026)

- Dashboard sections are grouped lists, Apple-settings style: one fact per row, rows split by hairlines inset
  16 px, a micro title above each group. Today's plan (routine, your rule with a small Edit), Active setup and
  Last full session sit side by side; Update setup and Open in Movement Lab are row actions.
- The three gauges share one strip split by hairlines instead of three boxed tiles.
- Fetch Leetify matches and Export CSV are small buttons on the title row; Start monitoring stays the one
  prominent action, in the top bar.
- Layout only (`interface/ds.py` GroupSection / GroupRow / LinkRow; `dashboard.py`, `warmup_card.py`, theme).
  No telemetry, threshold or read-only change. 190 tests pass.

## v1.07 update — Dashboard clean-up (26 Nov 2026)

- Dashboard is one screen: the Recent sessions table is gone (every session is in Analytics → Session log), and
  the bottom status bar is removed. The open session line and Quit now sit in the session menu ▾ (top right).
- Building baseline: no "All green" routine line while the range is being built; it reads "Baseline in progress —
  complete today's check normally; verdicts unlock on day 7 (n of 7 done)."
- One strafe count everywhere: the session picker, the timing verdict and the Dashboard's last session all count
  strafes the same way (slower than the 200 ms cut-off left out).
- Tabs are sized for their bold (selected) label, so "Dashboard" no longer clips; the live pill never clips.
- Tests: 190 pass. One more existing assertion follows the approved layout (the configuration label is checked in
  Analytics' session log instead of the removed Dashboard table); 3 new tests.

## v1.07 — design system and instrument screens (Checkpoints 1–3, approved 26 Nov 2026)

Layout and display only. Capture, storage, the database (same schema), the Warmup Gate rules, the classifier,
the per-key gates and the evidence minimums are unchanged; the anti-cheat rules are untouched (no input is sent,
no game process is read). Same database as v1.04–v1.06. The v1.05 folder stays as a fallback.

### Whole app
- **One top bar**: brand, six tabs (Dashboard, Movement, Aim Lab, Analytics, Optimizer, Hardware), the live
  A/D state, **Start monitoring**, and the **manual session ▾** menu. The side rail is gone; each page's tools
  are a quiet button row at its bottom. A thin footer shows the open session, the version and Quit.
- **Design system** (`interface/ds.py`): charcoal surfaces #111312 / #181B1A / #1F2321 / #252A28 with 1 px
  hairlines and no drop shadows; concentric corners (card 14 = tile 6 + 8 px inset, controls 8, menus 12);
  one 16 × 16 icon set with a 1.6 px stroke; text #F7F8E8 / #C4CAC6 / #7E8782; status colours only on status.
- **Motion**: the session picker and the manual session menu unfold from the control that opened them
  (180 ms ease-out) and fold back into it (110 ms ease-in). Buttons press instantly: one tone darker, label 1 px down.
- **Instruments** (`interface/widgets/instruments.py`): ticked gauges with your range shaded, sample meters with a
  MIN mark, baseline pips, the −16…+16 ms timing ruler, threshold scales for the per-key gates, the key-travel bar.

### Dashboard
- Warmup Gate verdict (READY TO QUEUE / WARM UP n MIN / BUILDING BASELINE), the three measures as gauges against
  your own range (before today's check they show your last check, labelled with its day), today's sample meter,
  baseline pips, today's routine and your rule. Setup strip, last full session with **Open in Movement Lab**.

### Movement Lab
- Timing verdict split by direction (A → D / D → A medians), **every matching drill** in priority order
  (`movement_drill.matching_drills`; `choose_drill` still returns the first), the ruler with your other sessions
  on this setup as faint ticks, the all-switch numbers, the distribution, and the per-key gates as meters and
  threshold scales. Fits a 1360 × 880 window.

### Aim Lab
- Amber accent. Leetify rating, last 15 matches vs the 15 before, with dates; the top takeaway comes from the
  Warmup Routine's own trend check; three gauges (now vs previous). Leetify has no per-match aim rating, so the
  per-match number is the Leetify rating. By-setup table with aligned columns; the match list is folded.

### Analytics
- Setups side by side as profile cards (within-tolerance share, both medians, strafes, sessions) with pass / fail
  meters for the comparison minimums (drill trials, sessions, days). Differences are described and held back until
  both setups meet the minimums. Weekly trend and the session log (flagging, export) below.

### Optimizer (now in the navigation)
- 1 · Per-key Wooting test (gates with meters and thresholds, blocked-by in the header), 2 · Setup evidence
  (drill-trial minimums), 3 · Tests run. Nothing is proposed before every gate passes.

### Hardware & Settings
- Locked-in card: A / D keycaps with the 0–4 mm travel (roomier labels), mouse and sensitivity specs, and the
  setup's own actions in its footer. The editor opens from **Edit this setup**. Setup history, then app settings
  (overlay, hotkeys and sound are editable again; Leetify; data and backups).

### Tests
- 175 existing tests pass. Two assertions follow the approved layout: the Optimizer is now one of six pages
  (`test_all_pages_render`) and the drills sit in the timing verdict instead of the per-key card
  (`test_line_sits_in_the_per_key_card`). 12 new tests cover the new helpers and the menu motion (187 in total).

## v1.06 — Tinyboost-style layout: tool rail, big numbers, one primary action

Layout only. Capture, storage, the database, the Warmup Gate rules, the classifier and every number are
unchanged; the anti-cheat rules are untouched. Same database as v1.05 and v1.04.

### Window
- The left sidebar and top bar are gone. On the right is a **tool rail**: a navigation grid, then the
  current page's own tools (title, one line, one button).
- One primary action under every page: **START / STOP MONITORING** with the session state next to it.
  Classifier settings (**TUNE**) and the manual session controls (**MANUAL ▾**) are the two small
  captioned buttons at its right end.
- Your hardware is now shown in the Dashboard's Setup section, so nothing gets clipped in a narrow bar.

### Dashboard
- Warmup Gate banner (folder-tab coloured by today's verdict) with your rule and today's routine.
- **Today's check**: the three gate measures as big numbers, each with your normal range under it.
- **Setup**: keyboard (WASD keycaps), mouse and sensitivity cards. **Trend** and **Recent sessions** follow.
- Rail: recorded totals, then Leetify fetch, CSV export and Update setup.

### Movement Lab
- Session banner (folder-tab from the median) with a headline, the summary and the outcome bar.
- **Timing**: perfect rate, median and spread as big numbers with late / early, A → D / D → A,
  overlap, too-slow and not-drawn counts underneath.
- **Per key** cards show each direction's median as a big number.
- Rail: the Live card (A/D keys and latest switch), the session picker, and tools for the physical
  input check, classifier tolerance and export.

### Fix
- The app-wide font size rule overrode sizes set in code, so several large numbers rendered at normal
  size. Sizes now come from the theme's named styles.

## v1.05 — Telemetry look: new theme, Dashboard and Movement Lab layouts

Visual and layout refresh only. Capture, storage, the database format, the Warmup Gate rules, the
classifier and every recorded number are unchanged; the anti-cheat rules are untouched (no new
input, no game access). Same database as v1.04, so you can go back to the v1.04 folder at any time.

### Theme (whole app)
- Charcoal canvas `#111312`, cards `#181B1A`, borders `#262B29`, recessed tiles `#131615`.
- Warm off-white text `#F7F8E8`, muted labels `#8C9490`.
- One meaning per colour: Mint `#03CEA4` on target / ready, Saffron `#EAC435` early / slight drift,
  Tomato `#FB4D3D` late / overlap, Dusk Blue `#345995` primary action and neutral info.
- Fonts: Satoshi when installed (or dropped into `assets/fonts`), otherwise the bundled Inter;
  numbers in the bundled JetBrains Mono. Both bundled fonts are SIL Open Font License (see `assets/fonts`).
- 10 px radius and 16–20 px padding on cards, tiles, inputs and dropdowns; restyled combo boxes
  (custom chevron), buttons, tabs, tables and scrollbars. The in-game overlay uses the same palette.

### Main window
- Sidebar grouped into Training / Analysis / Setup, with a capture-status tile (Recording / Armed).
- Top bar shows where you are, the session pill and your current hardware (60HE+, mouse, sens).
- Session type, Start session and End session moved into a **Manual override ▾** menu: sessions still
  open and label themselves while CS2 runs.

### Dashboard
- **Warmup Gate** card with a folder-tab header coloured by today's verdict (Mint within range,
  Saffron outside range, Dusk Blue recording / building range) and one tile per measure showing
  today's value against your normal range. Rule, routine and wording are unchanged.
- Current setup card with WASD keycaps (actuation per key) and your RT, sensitivity, mouse, eDPI,
  cm/360° and resolution.
- Perfect rate by session chart (last 14 sessions with at least 20 strafes, coloured by type).
- Recorded data card (strafes, sessions, Leetify matches, Warmup Gate days toward a usable range).
- Recent sessions table gains a Perfect column.

### Movement Lab
- Session picker moved to the page header.
- Session card with a folder-tab header from the median (Mint on target, Saffron early or slight
  overlap, Tomato larger overlap), a late / perfect / early split bar and five stat tiles.
- Live card with A/D keycaps that light up while held and the latest switch.
- Release-to-press distribution redrawn: Tomato late bars, Mint tolerance zone, Saffron early bars,
  median marker, and a range that adapts to your data (±6 ms up to ±45 ms) so the area around
  perfect is readable.
- Per-direction cards for A → D and D → A (keycaps, perfect rate, split, median, spread, average
  overlap); the exact numbers are still available under *Table view*.
- Per-key test card with a folder-tab header (Saffron when a test is suggested).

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
