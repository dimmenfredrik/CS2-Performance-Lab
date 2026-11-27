# CS2 Performance Lab

A personal, data-driven optimizer for CS2 settings (keyboard actuation / Rapid Trigger on any Hall Effect or
standard mechanical keyboard, and mouse sensitivity). It only recommends settings that your own repeated,
recorded measurements support, and it says so when the data can't pick a winner.

**Status: v1.08 — strafe monitoring, overlay, hotkeys, sound cues, input checks, Movement Lab, Optimizer,
Analytics, warmup gate, fast-loop A/B testing, Leetify integration, vendor-agnostic keyboard support and an
estimated early-shot counter are built.** See `CHANGELOG.md` for the version-by-version detail,
`docs/FEASIBILITY.md` for the overall assessment and `docs/OVERLAY_PROPOSAL.md` for the monitoring/overlay plan.

## Install (Windows 11)

1. [Download the latest release](https://github.com/dimmenfredrik/cs2-performance-lab/releases/latest) and unzip it anywhere.
2. Double-click **`start.bat`**.

That's it — no separate Python install needed. If Python isn't already on the PC, `start.bat` installs it for
you first (via `winget`, or by downloading the official python.org installer if `winget` isn't available),
to a per-user folder that needs no admin rights. After that it installs the app's own libraries (a few
minutes, once) and starts the app. The libraries are stored once in `%LOCALAPPDATA%\\CS2PerformanceLab\\venv`
and shared by every version folder, so a new version starts without reinstalling. If the automatic Python
install can't run (no internet, or everything's blocked by policy on that PC), `start.bat` says so and gives
the two-minute manual steps instead.

Versions: each release is its own folder (`CS2_Performance_Lab_vX.YY`); see `CHANGELOG.md`. All versions share the same data.

Manual alternative — open PowerShell in this folder and run:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```
3. Start the app:

   ```powershell
   python main.py
   ```

On first launch you're taken to **Hardware & Settings** to record your current setup as the baseline.

## Run the tests

```powershell
python -m pytest -q
```

269 tests cover the strafe detector, classification, monitoring engine, overlay placement, hotkey parsing, sound files, the physical-check maths, the database guarantees, configuration snapshots/restore, sessions and crash recovery, evidence rules, export, CS2 config detection, vendor-agnostic keyboard support, the estimated early-shot counter, and an offscreen UI smoke test.

## Phase A: counter-strafe monitoring

Open **Movement Lab** and press **Start monitoring**. Then switch between A and D, in CS2 or any window.

- Each direction switch is measured as one signed number: **overlap** (both keys registered, a late release) or **gap** (neither key registered, an early release), with its direction (A→D or D→A).
- The page shows the latest result, statistics for the session or for the current configuration, and a chart of recent strafes.
- **Measurements and labels are separate.** The raw timing is stored; "perfect / early / late" is worked out when displayed. Change the tolerance (default ±2 ms) and all history is re-labelled.
- Monitoring **keeps running when you close the window**: the app stays in the system tray (right-click the icon to open or quit).
- If no session is running, monitoring opens a "free monitoring" session at your first strafe and closes it when you stop.
- Only A and D are read. Other keys are dropped inside the capture process and never stored or logged.

**How keys are read:** Windows Raw Input in background mode, in a separate small process. It listens only; it is not a hook and cannot delay or change what CS2 receives. The app never touches the CS2 process.

**How accurate is it?** Two separate checks on the Movement Lab page:
- *Physical input check* (real key presses): drum on W, A, S, D for 30 seconds. It finds your keyboard's reporting rhythm and measures timing jitter around it, for the whole chain from keyboard to app.
- *Software timing check* (generated key presses): measures this app's own timing error only. It is not evidence of physical input accuracy.

Neither can measure a constant delay between the switch moving and the timestamp; that needs external hardware. One strafe's overlap or gap is uncertain by about one keyboard reporting interval, so rely on averages over many strafes.

**This is an input measurement.** It shows what your fingers and keyboard did, not whether the player model stopped. In-game stopping comes later from demo analysis.

**FACEIT:** out of scope. This app is built and tested for offline practice, workshop maps and other non-FACEIT play. Don't run it alongside FACEIT Anti-cheat.

**Disk use (measured):** about 39 bytes per stored strafe, so 1,000 strafes is about 40 KB. Automatic backups are made at most once a day and the newest 7 are kept, each a full copy. Current sizes are shown under Hardware & Settings → Data safety.

## v1.02: overlay, hotkeys and sound

Settings are on the Movement Lab page under "Overlay, hotkeys and sound". Everything here is off until you turn it on.

- **Overlay:** shows the latest result (green perfect, red late, yellow early), the A/D key states and the timing. Minimal or expanded (adds session statistics). It is click-through and never takes focus.
- **Display mode:** the overlay shows over CS2 in **Fullscreen Windowed** or Windowed. Windows does not let anything draw over exclusive Fullscreen. For 4:3 stretched in Fullscreen Windowed, the usual approach is to set the Windows desktop resolution to 1280×960 or 1024×768 first (with GPU scaling set to full-screen/stretch), then start CS2. This has not been tested with this app yet.
- **Resolution changes:** position and size are stored as fractions of the screen, so the overlay stays in the same place at both of your resolutions.
- **Stretched look:** tick "I play 4:3 stretched" to draw the overlay 25% narrower, so it looks normal after stretching.
- **Hotkeys:** Ctrl+Alt+F9 shows/hides the overlay and Ctrl+Alt+F10 turns monitoring on/off. Both can be changed. While the app runs, these combinations are not passed on to CS2.
- **Sound cues (optional):** a low tone for late and a high tone for early, at adjustable volume. They work in every display mode, including exclusive Fullscreen.

**Not built yet:** comparison charts, the standardized drill, Wooting key-travel capture, recommendations, and demo analysis.

## What works in Milestone 1

| Area | What it does |
|---|---|
| **Database** | SQLite with versioned migrations. Deleting results is blocked *by the database itself* (triggers), and recorded values are immutable. Bad data is flagged, never removed. Every measurement carries a source tag: `hardware`, `game_telemetry`, `estimated` or `manual`. |
| **Backups** | Automatic backup once a day at startup (newest 7 kept) plus a manual button. Backups are taken before any schema migration. |
| **Configurations** | Every setting that can affect results (CS2 sens, DPI, polling, mouse options, per-key actuation/RT, on-board profile, firmware) is stored as an immutable snapshot identified by a content hash. Identical settings map to the same snapshot. |
| **Current / restore** | "Current" is an event log, so you can see exactly when each configuration was active and restore any earlier one — including a one-click "restore previous working config". Restoring shows you what to change on your hardware. |
| **Sessions** | Start/end with a stage (baseline, keyboard, sensitivity, combined, long-term) and an optional self-rating. A session uses exactly one configuration. Sessions left open by a crash are marked `interrupted` at next start; their data is kept. |
| **Dashboard** | Current setup, eDPI and cm/360°, evidence status, recorded-data totals, performance and activity charts, settings status table, optimization progress, recent sessions. All from real data; empty states otherwise. "Best" cards stay *Not determined* until the statistics in Milestone 5 exist. |
| **CS2 detection** | Reads your sensitivity from `Steam\userdata\<id>\730\remote\cfg\cs2_user_convars_0_slot0.vcfg` (read-only; never edits game files). |
| **Export** | Everything to CSV or JSON. |
| **Logging** | Rotating log file in the data folder; unhandled exceptions are logged. |

## What is not built yet (and the app says so)

The standardized movement tests, Aim Lab trainer, scoring, the optimizer and charts per metric. Those pages show your real current settings and the plan, clearly badged *Not built yet · Milestone N*.

## Where your data lives

`%APPDATA%\CS2PerformanceLab\` — database, `backups\`, `logs\`, `exports\`. It's separate from the program folder, so updating the code never touches results.

## Hardware integration — honest summary

- **Keyboard (Wooting, Razer, SteelSeries, DrunkDeer, any Hall Effect board, or a standard mechanical board):**
  Hardware & Settings lets you name and select your own keyboard and switch type. No keyboard vendor exposes a
  public API for *writing* actuation/RT settings, so the app tells you what to set in your own keyboard
  software and logs what you confirm. A standard mechanical board skips the travel/RT fields entirely and the
  Optimizer recommends Movement Lab drills instead.
- **Mouse:** no public API found for any vendor. The app never changes mouse settings; it verifies polling
  rate and DPI empirically instead.
- **CS2:** no memory access, injection or input automation. Only practice servers, demos and config files.

## Project layout

```
main.py                 entry point
core/                   paths, logging, settings loader
config/                 application_settings.json, hardware_profiles.json (validation ranges)
database/               schema + migrations (no-delete triggers), connection, backups
feedback/               overlay window, hotkeys, sound cues (listeners on the monitoring engine)
monitoring/             strafe monitoring: capture process, detector, classification, store, self-test
domain/                 configuration data models (hashing, validation, cm/360)
services/               config manager, sessions, evidence rules, dashboard data, export
cs2/                    CS2 config detection (read-only)
interface/              PySide6 UI: theme, pages, widgets
tests/                  pytest suite
docs/FEASIBILITY.md     technical assessment, measurement methods, roadmap
```
