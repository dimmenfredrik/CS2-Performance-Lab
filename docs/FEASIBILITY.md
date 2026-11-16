# CS2 Performance Lab — Technical Feasibility Assessment

*Written 2026-11-14, before Milestone 1. Hardware: Wooting 60HE+, Endgame Gear OP1 8K V2 @ 800 DPI, Windows 11.*

---

## 0. Summary

| Goal | Feasible? | How | Main limitation |
|---|---|---|---|
| Record physical key travel (WASD) | **Yes, precisely** | Wooting Analog SDK (official, open source) | Reads key depth only, not your Wootility settings |
| Compare actuation / Rapid Trigger configs | **Yes** | Live A/B tests + offline replay of recorded key travel through simulated actuation/RT logic | Simulation ignores how your fingers adapt to a config, so live tests stay mandatory |
| Measure real in-game stopping time | **Yes, at 64 Hz** | Record a demo on a local practice server, parse per-tick position and button state | 15.6 ms tick resolution; sub-tick timing is not fully exposed |
| First-shot accuracy after counterstrafe | **Partly** | Demo: velocity at the `weapon_fire` tick, plus hits on bots/targets | "Accurate enough" is inferred from speed; the game's internal inaccuracy is not in the demo |
| Sensitivity comparisons | **Yes, precisely** | Built-in aim trainer using raw mouse counts and CS2's exact yaw formula | Not the CS2 engine, so transfer is checked with CS2 demo tests |
| Automatically apply Wooting settings | **No (no public API)** | Generated instructions + on-board profiles you switch manually; the app checks you're on the expected profile | You do the switching; the app guides and logs it |
| Automatically apply OP1 settings | **No (no public API)** | Mouse settings stay fixed anyway; the app *verifies* polling rate and DPI empirically | — |
| Change CS2 sensitivity | **Yes, safely** | Generated `.cfg` you `exec` in console; current sensitivity read (read-only) from your user convars | Never edits files while CS2 is running |
| Tell you when there is no winner | **Yes** | Confidence intervals across sessions, minimum sample rules | Small real differences may need many weeks of data |

The project is feasible. Two things need honest framing from day one: **hardware settings are applied by you, with the app guiding and logging**, and **small differences (e.g. sens 1.35 vs 1.40) may be statistically undetectable** with practical amounts of testing — the app will say so rather than pick a "winner".

---

## 1. Technical feasibility by area

### 1.1 Keyboard (Wooting 60HE+)
- **Wooting Analog SDK** is Wooting's official, open-source driver for analog keyboards. It returns per-key depth (0.0–1.0) and runs on Windows. This is the measurement backbone of the Movement Lab.
- Crucially, the SDK reports **raw physical travel independent of your Wootility actuation/RT settings**. That means a single recorded session of key travel can be replayed through *any* simulated actuation/RT config to compute when that config *would* have sent press/release events.
- **Writing settings:** I found no official, documented API for setting actuation points or Rapid Trigger values from third-party software. Wootility talks to the keyboard over a protocol that isn't publicly documented. Per your rule "never invent an API", the app does **not** write keyboard settings. Instead:
  - It generates the exact per-key values to enter in Wootility.
  - It uses the keyboard's **on-board profiles**: you store 2–4 test configs as profiles once, then switch per block.
  - It asks you to confirm the active profile before each block and logs it. A cheap sanity check (press each key slowly once; the analog trace plus the OS key-down event reveal the actual actuation depth) catches "wrong profile" mistakes. This check is planned for Milestone 3.
- **SOCD / Snap Tap features are excluded from experiments.** Valve kicks players from official servers for hardware/software that automates input resolution (2024 policy), so testing them would optimise for something you can't use. The app only tests actuation and Rapid Trigger.

### 1.2 Mouse (OP1 8K V2)
- Configured via Endgame Gear's Windows configuration tool, with on-board memory. I found no public SDK or documented API, so **the app never writes mouse settings**.
- What the app *can* do (Milestone 2), which is more useful than writing settings:
  - **Polling-rate verification:** measure actual report intervals from Windows Raw Input timestamps.
  - **DPI verification:** move the mouse a measured distance against a ruler; counts ÷ inches = actual CPI.
  - Fingerprint the mouse settings (DPI, polling, motion sync, LOD, angle snapping, debounce, firmware) into every trial so drift is visible.
- Windows pointer speed / Enhance Pointer Precision don't affect CS2 raw input, but they are recorded for completeness.

### 1.3 CS2
- **Allowed and used:** local practice servers, workshop/aim maps, `record` demos, user config files, console `exec`.
- **Never used:** memory reading, injection, overlays hooking the game, input automation. VAC risk is zero because the app never touches the game process.
- **Demo files:** Python's `demoparser2` exposes per-tick player position, derived velocity, button state (FORWARD/LEFT/RIGHT/BACK pressed) and events like `weapon_fire` and `player_hurt` (with hitgroup). CS2 demos don't carry a velocity network property, so velocity is derived from position deltas — the app will compute it itself and document the method.
- **Game State Integration** (official HTTP push) gives round/weapon state but no position or velocity, so it's of little use here.
- `cl_showpos` velocity is interpolated client-side and not trustworthy as a measurement; demos are the source of truth.

### 1.4 Input capture on Windows
- **Raw Input** (`RegisterRawInputDevices` / `WM_INPUT`) via `ctypes` is legitimate and gives unaccelerated mouse counts with timestamps.
- **Risk:** at 8000 Hz polling, Python may not keep up with one `WM_INPUT` message per report. Mitigation: a dedicated capture thread using `GetRawInputBuffer` batching. Milestone 2 starts with a throughput test; if Python drops reports, the capture loop moves to a small C extension. **Your polling rate will not be lowered to make measurement easier** — that would change the variable being tested.

---

## 2. Architecture

```
CS2_Performance_Lab/
  main.py                    entry point (logging, backup, crash-safe startup)
  core/                      paths, logging, app settings
  config/                    application_settings.json, hardware_profiles.json (limits, verify-against-Wootility)
  database/                  schema + migrations, repository, backups
  domain/                    pure data models: WootingConfig, MouseConfig, CS2Config, HardwareConfig
  services/                  config manager, session manager, evidence status, export
  hardware/                  wooting (Analog SDK), mouse (verification), input_capture (Raw Input)
  testing/                   standardized test protocols (movement, flick, tracking, micro)
  trainer/                   built-in aim trainer (CS2-exact yaw/FOV), M4
  cs2/                       config_manager (read vcfg, generate exec cfg), demo_analysis, telemetry
  optimization/              statistical_analysis, scoring, optimizer_engine (Optuna/sequential design)
  interface/                 PySide6 pages + theme + widgets
  tests/                     pytest
```

**Key design rules baked into the database (already in Milestone 1):**
- **Configurations are immutable snapshots**, identified by a content hash. Editing a setting creates a new snapshot; "current" is an event log (`config_events`), so you can always restore an earlier working config and see exactly when each one was active.
- **Results can't be deleted.** SQLite triggers abort any `DELETE` on sessions, trials, measurements, configs or config events. Bad sessions are *flagged* (excluded from analysis), never removed.
- **Every measurement carries a provenance tag:** `hardware` (Analog SDK / Raw Input), `game_telemetry` (demo), `estimated` (model/simulation), `manual` (typed in). Analytics never mix them silently.
- **Automatic rotating backups** on every launch (SQLite online-backup API), plus a manual backup button.
- **Interrupted sessions** (app crash, power loss) are detected at startup and marked `interrupted`, not lost.

---

## 3. How counterstrafing is actually measured

Three separate layers, never merged:

**Layer A — Hardware (Analog SDK, ~1 kHz).** For each counterstrafe: when you began releasing A, when you began pressing D, depth curves of both keys, overlap/gap between them. Then, offline, for each candidate config (actuation 0.1–1.0 mm, RT press/release sensitivity): *when would the release event and the press event have fired?* This yields, e.g., "with 0.4 mm/RT 0.15 the counter-key registered 9 ms earlier on average than with 1.0 mm, but produced 6% accidental double inputs." Labelled **hardware-measured + simulated**.

**Layer B — Game telemetry (demo, 64 Hz).** A standardized routine on a local server (e.g. `sv_cheats 1` offline map, bots or static targets), recorded with `record`. Per tick: position → speed, button state, `weapon_fire` events. Metrics:
- Time from counter-key registered (button state in demo) to speed below the accuracy threshold.
- Speed at the moment of each shot (shots while still moving = failed counterstrafes).
- Overshoot: movement in the opposite direction after stopping.
- Consistency: SD of stopping time per config.

Labelled **game-telemetry**, with ±15.6 ms resolution stated. The accuracy threshold (commonly cited as ~34% of the weapon's max speed) is treated as an **assumption to verify**, not a constant — the app will measure hit rate vs. speed-at-shot on static targets to check it.

**Layer C — Aligned.** Hardware timestamps and demo ticks are aligned (a marker key-press at session start) so key-travel events can be matched to in-game stops. Where alignment is uncertain, results stay in their own layer.

**What can't be measured:** the game's internal per-shot inaccuracy value, and exact sub-tick timing of movement. Neither is claimed.

---

## 4. How sensitivity performance is measured

**Primary: built-in aim trainer (Milestone 4).** CS2 turns mouse counts into view rotation as `degrees = counts × sensitivity × 0.022` (`m_yaw`/`m_pitch`). The trainer uses that exact formula on raw counts, with CS2's FOV for your aspect ratio, so 1.40 in the trainer equals 1.40 in-game in degrees per centimetre. Because the trainer owns the targets, it records everything precisely:

- **Flicks:** time to first on-target, time to click, overshoot/undershoot angle (from the full path), hit/miss, "head" zone hits.
- **Tracking:** time on target %, mean angular error, error variance, reacquisition time.
- **Micro-adjustments:** small-offset targets (<2°), correction time, number of correction reversals, overshoot.
- Fixed seeds per protocol so every config sees the same target sequence (order randomised per block).

**Secondary: CS2 transfer check.** A short standardized routine on an aim map with a recorded demo (kills/time, headshot ratio from `player_hurt` hitgroups). Coarser, but confirms trainer winners hold in the real game.

**Reaction time** is only reported where the stimulus onset is known (in the trainer). It is never inferred from demos.

---

## 5. Wooting 60HE+ integration — findings
- ✅ Official Analog SDK: read per-key depth — **used for measurement.**
- ✅ Analog values are independent of actuation settings — **enables offline replay.**
- ❌ No documented API for writing actuation/RT — **app generates instructions; you apply them in Wootility.**
- ✅ On-board profiles — **used to switch test configs quickly; the app logs which profile you confirm.**
- ⚠ Actuation/RT ranges and step sizes are stored in `config/hardware_profiles.json` flagged "verify against Wootility". They should be checked against what Wootility shows for your firmware.

## 6. OP1 8K V2 integration — findings
- ✅ Windows configuration tool with on-board memory.
- ❌ No public API/SDK found — **app never writes mouse settings.**
- ✅ Polling rate and DPI can be *verified* empirically (Milestone 2).
- Mouse settings stay constant throughout Phase 1, as you asked; the app warns if verification shows they changed.

---

## 7. Statistics — what "enough data" means

Human performance is noisy: block-to-block variation of 5–10% on aim scores is normal, plus warm-up and fatigue trends. A rough guide for a two-config comparison (80% power, 5% significance):

> blocks needed per config ≈ 16 × (SD ÷ difference)²

If your block-to-block SD is 8% and the true difference is 4%, that's **~64 blocks per config**. A 2% difference needs ~256. So:
- Coarse steps first (e.g. ±15% sensitivity), fine steps only around the leader.
- Randomised, interleaved blocks (ABBA-style) inside each session, so warm-up and fatigue hit every config equally.
- Session treated as a random effect; first block of each session flagged as warm-up.
- A winner is only declared when its confidence interval clears the runner-up on the chosen score, across **at least 3 separate days**. Otherwise the app says **"no reliable difference"** — and treats that as a real result (pick the more comfortable one).

**Optimizer choice:** sensitivity is one continuous variable — a noise-aware Gaussian-process / Optuna search proposes candidates, while the *decision* uses the statistical layer above. Keyboard configs are a small discrete set — sequential elimination (drop configs that are clearly worse, keep testing the rest) beats Bayesian optimisation there.

---

## 8. Realistic roadmap

| Milestone | Deliverable | Status |
|---|---|---|
| 1. Foundation | App shell, dark UI, SQLite with no-delete guarantees + backups, config snapshots & restore, session history, dashboard on real data, CS2 sensitivity detection (read-only), CSV/JSON export | **Built in this round** |
| 2. Testing infrastructure | Raw Input capture thread + throughput test, Analog SDK capture, polling/DPI verification, generic trial recorder, scoring framework with visible weights | Next |
| 3. Movement Lab | Counterstrafe protocols A–D, Analog-SDK replay simulator, demo parser (demoparser2) + alignment, Wootility instruction generator, profile check | |
| 4. Aim Lab | Built-in trainer (flick/track/micro), CS2-exact sensitivity mapping, CS2 exec-cfg generator, aim-map demo transfer test | |
| 5. Optimizer | Mixed-effects/bootstrap CIs, sequential elimination, GP/Optuna proposals, stage workflow 1–5, "insufficient evidence" reporting | |
| 6. Hardware workflow | Guided profile switching, pre-block verification, config rollback assistant | Reduced scope (no write APIs exist) |

---

## 9. Limitations and assumptions (explicit)
1. No hardware settings are applied automatically — no public write APIs exist for either device.
2. In-game movement data has 64 Hz resolution; sub-tick details are not measured.
3. "Accurate to shoot" is inferred from speed; the threshold is verified empirically, not assumed.
4. Trainer results are an exact *sensitivity* model but not the CS2 engine; CS2 transfer tests are coarser.
5. 8 kHz raw-input capture in Python is unproven; a C helper may be needed.
6. Performance also depends on sleep, tilt, time of day — the app logs session context (time, optional self-rating) so these can be checked, but can't control them.
7. The app runs only on Windows for capture; analysis and UI run anywhere (that's how it's tested here).
