# Counter-strafe monitoring and overlay — implementation proposal

*Written 2026-11-15. Status: proposal, awaiting approval. No code has been changed.*

Reference project studied: `patrikzudel/strafe-evaluation`, commit `b2cfd08` (last commit 3 Sep 2024). I read its full source: `src-tauri/src/main.rs` (177 lines, all the measuring) and `src/App.jsx` (411 lines, the display and statistics).

---

## Decisions I need from you

1. **Write our own monitoring instead of copying the reference code** (recommended, see sections 1 and 8).
2. **Let the app live in the system tray**, so monitoring and the overlay keep running when the main window is closed (section 6).
3. **Tell me your CS2 display mode** (Fullscreen or Fullscreen Windowed, and whether you play stretched). The overlay cannot draw over exclusive fullscreen (section 2).
4. **Tell me whether you play FACEIT.** My default is that monitoring pauses itself whenever FACEIT Anti-cheat is running (section 5).
5. **Accept a changed build order**: movement monitoring first, mouse and aim work after (section 9).

---

## 1. What the reference project actually does, and how I'd integrate it

### How it works (from the source)

| Aspect | What the code does |
|---|---|
| Key capture | No hook. A loop asks Windows "is this key down right now?" (`GetAsyncKeyState`, through the `inputbot` library) and then sleeps 1 ms, forever. |
| Keys | A and D, plus the left and right arrow keys. On AZERTY layouts, Q replaces A. |
| Timing | Wall-clock time (`SystemTime`) taken when the loop *notices* a change, not when the key event happened. |
| Early release | One key released, then the other pressed. Gap between 1.6 ms and 200 ms. |
| Perfect | Same pattern, gap under 1.6 ms. In practice this means the release and the press were seen in the same loop pass. |
| Late release | Both keys seen down at once, for under 200 ms. **Any** overlap counts as late, even one loop pass. There is no tolerance on this side. |
| Ignored | Gaps or overlaps of 200 ms or more (treated as "not a strafe switch"). |
| Statistics | Kept in the window's memory only: count, average, median, min, max, standard deviation, and a histogram in 5 ms buckets. |
| Not present | No direction (A→D vs D→A), no saving to disk, no link to keyboard settings, no overlay. |

### Weaknesses worth not inheriting

- **Resolution depends on the sleep.** Windows does not promise a 1 ms sleep; depending on the system timer it can be much longer. Every measurement is rounded to whenever the loop next woke up. I have not measured how bad this is on your PC.
- **"Perfect" is lopsided.** A 1 ms gap is perfect but a 1 ms overlap is late.
- **Wall clock.** `SystemTime` can jump if Windows adjusts the clock. A monotonic timer is the right tool.
- **One false-positive path.** If you tap A twice and then press D while A is still held, the old "A released" time is still stored and can be reported as an early release.

### What I propose

Build the same measurement natively in the Lab, with a better design:

- **Event-driven capture** (section 3) instead of polling, timestamped with the high-resolution monotonic timer.
- **One signed number per transition**: negative = overlap (late), positive = gap (early), in milliseconds. Stored raw.
- **Classification is derived, not stored as truth.** "Perfect" = within a tolerance you set (default ±2 ms, symmetric). Change the tolerance later and all history re-classifies. A "reference-compatible" preset reproduces the original tool's rules for comparison.
- **Direction** on every transition (A→D or D→A).
- **The 200 ms cut-off stays**, configurable, so ordinary movement isn't counted as strafe switches.

Because your Wooting reports to the PC 1000 times per second, about 1 ms is the hard floor for any tool. A tolerance below that is meaningless, and with Rapid Trigger a release and a press can arrive in the same report (a true zero).

---

## 2. How the real-time overlay will work

A second, small Qt window owned by the same app:

- Frameless, transparent background, always on top.
- **Click-through and never takes focus**, so it cannot steal mouse or keyboard input from CS2.
- Draws only when a new result arrives. No animation loop, so negligible CPU/GPU cost.
- **Minimal mode:** one coloured indicator for the latest transition (green perfect, red late, yellow early) with the milliseconds.
- **Expanded mode:** adds total count, % perfect/early/late, average overlap and gap, split by A→D and D→A.
- Position, size and opacity adjustable and remembered. Position is set in an "edit mode" where the overlay temporarily accepts the mouse.
- Show/hide and monitoring on/off through configurable global hotkeys, using Windows' official hotkey registration (no hook). The chosen combination is taken from the game while the app runs, so it must be one you don't use in CS2.

**No injection.** It is an ordinary desktop window that Windows composites over the game, the same category as a clock or a notes app set to "always on top".

### Display-mode limit (confirmed in principle, to be tested on your PC)

Windows does not let other windows draw over a game in **exclusive fullscreen**. Overlay vendors document the same limit and tell users to switch to borderless. So:

| CS2 display mode | Overlay |
|---|---|
| Fullscreen Windowed (borderless) | Expected to work |
| Windowed | Expected to work |
| Fullscreen (exclusive) | Expected **not** to show |

If you play exclusive fullscreen (common with stretched 4:3), the options are:
1. Use Fullscreen Windowed for practice sessions.
2. Put the overlay on a second monitor.
3. **Sound feedback**: an optional short tone for late and a different one for early. Works in every display mode and doesn't need you to look away from the crosshair. I'd build this regardless, as a setting.

Monitoring and data collection work in every display mode; only the *visual* is affected.

---

## 3. How keyboard monitoring will work

### Capture method: Windows Raw Input in the background

| Option | Verdict |
|---|---|
| **Raw Input, background mode** | **Chosen.** Windows delivers each key-down and key-up as it happens. It is a listener, not part of the input path, so it cannot delay or alter what CS2 receives. |
| Low-level keyboard hook | Rejected. A hook sits *in* the input path: if our app stalls, your keys stall. That breaks "must not interfere with gameplay", and hooks are the technique anti-cheats are most wary of. |
| Polling key state (the reference's method) | Rejected as primary. Resolution limited by the loop. Kept only as a cross-check during validation. |
| Wooting Analog SDK | Added later as a second, richer source (section 7), not a replacement. |

### Keeping timestamps accurate in Python

Keyboard events are low-volume (tens per second), so Python is fast enough. The risk is *jitter*: if the interface is busy, Python can delay the capture code by several milliseconds, which is as large as the thing being measured.

Solution: capture runs in **its own small process** that does nothing else, at raised priority. It timestamps each event immediately and passes it to the main app. This also gives the "monitoring independent of the dashboard" property for free.

### Privacy and scope

Only A, D (and W, S for later movement tests) are processed. Other keys are discarded in the capture process and never stored or logged. Monitoring has a visible on/off state in the tray icon and overlay.

### What gets detected

A small state machine over key events:
- A down → D down while A still down → A up: **overlap**, direction A→D.
- A up → D down: **gap**, direction A→D.
- Mirror image for D→A.
- Anything at or over the cut-off (default 200 ms) is not a strafe switch.
- The stale-release case from the reference is handled: a release only pairs with the *next* opposite press if no same-key press came in between.

This logic is pure and needs no Windows, so it gets full automated tests with scripted event sequences.

---

## 4. What can and cannot be measured in CS2

| Measurement | Source | Status |
|---|---|---|
| A/D transition timing (overlap, gap, direction) | Keyboard events as Windows reports them | **Measurable**, ~1 ms floor |
| How long the counter-key is held (tap length) | Same | Measurable, added in Phase C |
| Physical key travel, where your finger was | Wooting Analog SDK | Measurable, Phase D, needs testing |
| Player speed, stopping time, speed when each shot fired | Demo recorded on a practice server, 64 ticks/s | Measurable **after** the session, ~15.6 ms steps |
| Hits and headshots in a drill | Demo events | Measurable after the session |
| Live in-game velocity during play | — | **Not available** without reading game memory. Will not be done. |
| The game's internal accuracy value per shot | — | **Not available.** Inferred from speed only. |
| Exactly when CS2 processed a key within a frame | — | **Not available.** |

Two cautions that shape the design:

- **Key timing is not stopping.** The overlay shows what your fingers and keyboard did. Whether the player model stopped sooner is a separate question answered by demos. The two are stored with different source labels and never merged into one number.
- **A/D switching is one pattern.** It describes direction changes (ADAD, jiggle peeks). A stop-and-shoot counter-strafe is a short *tap* of the opposite key, where tap length matters as much as the switch. Both get measured, separately.

---

## 5. FACEIT Anti-cheat

What is known:
- The reference tool's author warns that tracking will likely not work while FACEIT AC runs.
- FACEIT says that software it doesn't allow will generally produce a warning that it cannot be used while the Anti-cheat is running.
- I found no statement from FACEIT about passive key-timing tools or desktop overlays specifically.

What that means:
- **Unknown, and not mine to decide.** Whether Raw Input listening and an always-on-top window are tolerated is FACEIT's call. I can't promise there is no risk to your account.
- **No workarounds, ever.** If FACEIT blocks it, it stays blocked.

Proposed default: **FACEIT-safe mode, on by default.** When the FACEIT Anti-cheat process is detected, the app stops capture, hides the overlay and shows "paused: FACEIT" in the tray. You practise with monitoring in offline maps, workshop maps and other non-FACEIT play.

If you want it during FACEIT play, the right step is to ask FACEIT support whether such a tool is permitted, and only then switch the safe mode off.

For Valve's own servers: the app never touches the game process and doesn't alter input, so it isn't in the category Valve's input-automation rule targets (that rule is about tools that generate or rewrite inputs). That is my reading, not an official clearance.

---

## 6. Data flow and architecture

```
 Capture process (Raw Input, own process, high priority)
        │  key events: key, down/up, timestamp
        ▼
 Monitoring engine (transition detector, pure logic)
        │  transition: time, direction, signed ms, raw key times
        ├──────────────► Database writer (batched, one writer)
        │                     strafe_events table
        └──────────────► Live event bus
                              ├── Overlay window
                              └── Movement Lab live view
 Analysis / recommendations  ◄── read from database only
```

- **One engine, one database.** The overlay and the Movement Lab page are two displays of the same live stream. Nothing is collected twice.
- **New table `strafe_events`**: timestamp, session, configuration, direction, signed offset (ms), the four raw key timestamps, context, capture source. Classification is computed from the offset and the tolerance, so it is never stale. Same no-delete protection as the rest of the database.
- **Every event belongs to a session.** If monitoring is on and you haven't started a session, the app opens a "free monitoring" session tied to the current configuration and closes it when monitoring stops. That keeps the Milestone 1 rule that every result has exactly one configuration.
- **Context label on each session**: `drill` (a standardized routine) or `free play`. They are never pooled, because matches contain many A/D presses that aren't deliberate strafes.
- **Tray-resident app.** Closing the main window hides it to the system tray; capture, overlay and saving continue. Quit is an explicit tray action. This is the main architectural change to Milestone 1.
- **Crash safety.** Events are written in small batches every second or so; a crash loses at most the last batch, and the session is marked interrupted as today.

---

## 7. How the optimization engine uses the data

### Process measures vs outcome measures

- **Process measures** (transition timing, overlap/gap, consistency) describe *how* you press. They generate hypotheses.
- **Outcome measures** (stopping time, speed at the moment of the shot, first-shot hits in a fixed drill, from demos) describe whether it *worked*. They decide.

A setting is only called an improvement when outcome measures improve. Better-looking key timing with no better outcome is reported as exactly that.

### Telling a settings problem from a player problem

Timing data alone can't fully separate these. The Wooting Analog SDK can: it shows where the key physically was.
- Finger still fully down when the other key registered → timing habit; no setting fixes it.
- Key already travelling up but not yet past the release point → setting-sensitive; a more sensitive release would have registered sooner.
- Large spread from one strafe to the next under one setting → consistency, addressed by practice.

Recorded key travel can also be replayed against other actuation and Rapid Trigger values to predict the effect before you change anything. Predictions are labelled as estimates and always verified live, because your fingers adapt to a new setting.

### The controlled loop

1. **Baseline**: several comparable drill sessions on current settings.
2. **Analyse**: pattern across many transitions, by direction.
3. **Recommend exactly one change**, with the reasoning and the evidence shown.
4. **You approve and apply it** in Wootility. The app records the new configuration.
5. **Collect comparable sessions** on the new setting.
6. **Compare** with confidence intervals, not single averages.
7. **Verdict**: improved, worse, or no reliable difference.
8. **Experiment ledger**: every change tried, its result and the evidence, kept permanently.

Honest limits: one session before and one after cannot separate a setting from a good day. The app will ask for alternating blocks (old, new, old, new) across at least two days before giving a verdict, and will say "not enough data" until then.

---

## 8. Licensing

I read the repository's `LICENSE` file: it is the standard, unmodified GNU GPL version 3. I'm not a lawyer; this is my reading of the text.

- **Private use and private modification are unconditional.** The licence says you may make, run and propagate covered works that you do not convey, without conditions.
- **Obligations start when you "convey"**, meaning anything that lets someone else receive a copy. Sending the app to a friend or teammate, putting it on GitHub, or selling it all count.
- **If we copied or adapted its code and you later conveyed the app**, the whole combined program would have to be released under GPL-3.0, with full source code and the original notices. Your own code would be pulled under the same licence.
- **Translating counts as adapting.** Porting the Rust code line by line into Python would most likely make ours a derived work, even though no line is identical.
- **Ideas aren't covered.** Measuring overlap and gap between two keys is a method, not code. An independent implementation carries no GPL obligation.
- **"Private" is not a permanent guarantee**, as you said. Plans change: sharing with a teammate would be enough to trigger everything above.

Recommendation: **independent implementation, no code, interface or artwork taken from the reference**, with a credit line naming the project as the inspiration. It costs nothing, since the reference's measuring logic is about 100 lines and I'd design it differently anyway (section 1), and it keeps every future option open.

For completeness: the interface library we already use, PySide6, is under the LGPL. That is also unconditional for private use and has its own, lighter conditions if you ever distribute the app.

---

## 9. Phased plan

Each phase ends with something you can run and a test of the uncertain part.

| Phase | What you get | Main thing being tested |
|---|---|---|
| **A. Monitoring engine** | Capture process, transition detector, `strafe_events` table, live view in Movement Lab with per-direction statistics | Timestamp accuracy on your PC |
| **B. Overlay** | Minimal and expanded overlay, hotkeys, position/size/opacity, sound cues, tray mode, FACEIT-safe mode | Does it show over CS2 in your display mode |
| **C. History and comparison** | Per-configuration charts, A→D vs D→A, tap length, confidence intervals, compare two or more configurations | — |
| **D. Wooting key travel** | Analog SDK capture alongside key events, settings-vs-player attribution, replay simulation | Does the SDK work with CS2 in focus, at what rate |
| **E. Recommendations and experiments** | One-change recommendations, approval flow, alternating-block comparison, experiment ledger | — |
| **F. In-game outcome link** | Demo parsing for stopping time and speed-at-shot, tied to the same sessions | Demo data quality (the test demo I asked for earlier) |

After F, the plan returns to the mouse side: capture, the aim trainer and sensitivity search.

**Change to the earlier roadmap:** this puts movement ahead of the mouse capture work that was next in Milestone 2. Nothing from Milestone 1 is thrown away; the session bar, configuration snapshots and database are all reused.

---

## 10. What is uncertain and how each gets tested

| Uncertainty | Test |
|---|---|
| Timestamp jitter of the capture process | A built-in self-test sends a harmless unused key (F24) at known intervals and reports the measured error spread. Run only with CS2 closed, since it generates input. |
| Agreement with the reference tool | Run both side by side for a few hundred strafes in a practice map and compare distributions. |
| Raw Input delivery while CS2 has focus | Phase A check: count events while playing offline. |
| Overlay over CS2 in each display mode | Phase B check on your PC, each mode, with a screenshot of the result. |
| Overlay effect on frame rate or latency | Compare CS2's own frame-time readout with overlay on and off. |
| Hotkey behaviour in game | Phase B check; confirm the combination doesn't reach CS2 and nothing else does either. |
| Analog SDK with the game focused, and its update rate | Phase D check before anything is built on it. |
| FACEIT behaviour | Not tested by trial. Safe mode by default; ask FACEIT support if you want more. |
| Whether timing improvements improve stopping | This is the experiment the whole system exists to run (Phases E and F). No assumption either way. |

I could not run any of the Windows-specific parts in my workspace, so the first run of each on your PC is its first real test. The detection logic, statistics and database work are testable here and will ship with automated tests.
