# Independent critic review of RESEARCH.md (smooth, safe motion for the native V1)

2026-12-02 · Opus 5.5, zero trust · read and run only · probes and outputs in the session scratchpad
`motion-critic/` (`probes/`, `out/`, a patched copy of `sim/`).

## 1. Verdict

**Adopt with changes.** The direction is right, but the report should not go to the owner for a Rule §2 sign-off as written: its stop and settle figures are not bounds, its train = run argument doesn't hold up, and the target generator in its spec text is not the one it simulated.

I rebuilt the comparison and separated three ingredients. They do different jobs:

- **`Acceleration` 254 instead of 50** gives most of the lag gain, but only if the servo's planner really works the way the `vc` model assumes. Nobody has measured that.
- **Interpolating each 30 Hz row up to 100 Hz** is the most robust gain. It helps train = run in every condition I tested. I added a variant the report never simulated, E0: the board interpolates rows and there is no tracker. E0 beats the recommended E2 on lag (54 vs 56 ms), fingertip error (12.9 vs 13.5 mm) and train = run (1.9 vs 2.7 mrad).
- **The tracker** only bounds things: chunk joins (11.7 instead of 23 rad/s²), far starts (22 instead of 38 rad/s²) and jerk. These bounds hold for every servo model. But as specified it overshoots and swings back whenever the stream stops, and it gives the PC an unchecked velocity input.

**What I think is best:**
1. Add `v_ff` and `span` to the protocol now, with strict validation (M4).
2. Build the board-side row interpolation now. Stamp each frame's age from its arrival time in microseconds. This is needed by both designs and leaves Q10 intact at the board.
3. Build the tracker with the fixes below:
   - when the stream goes stale, brake in place instead of returning;
   - a braking constraint at the clamp band;
   - limits per joint.
4. Decide whether the tracker is on by default after X1 (planner) and X4 (discontinuities) on a real V1. If X1 shows the servo itself bounds acceleration at 254 (`vc`), E0 is LeRobot plus interpolation and fully defensible. If it shows `none`, the tracker is needed.
5. Make `Acceleration` 254 depend on X1 and X8 (noise and heat), not "bench-confirmable" afterwards.

## 2. Findings

### Blocker

**B1. When the stream stops, the tracker overshoots and swings back; the safety figures understate it** (§1.2 "no overshoot", §1.4, §4.3 "Link loss … ≤ 28 mrad, 0.34 s"). CONFIRMED in simulation.
- **What is wrong:** a zero-lag feed-forward tracker cannot know the target will stop. When a moving target freezes, the tracker brakes past it and then comes back. This happens on a TELEOP relay stall, a SETPOINT gap or hold, the end of a row, and link loss. The servo's own can-stop-at-goal planner never passes the goal. This is the same defect the report condemns in HOLD_MEASURED. "No overshoot" is true only for steps from rest; I tested all sizes from 1 to 1899 ticks and found 0 overshoot there.
- **Evidence** (`probes/tracker_props.py`, `probes/hold_probe.py`):

  | Case | Overshoot past the frozen target, then return |
  |---|---|
  | Moving target stops dead, 0.5 rad/s | 9.4 mrad |
  | 1 rad/s | 26.5 mrad |
  | 2 rad/s | 85.3 mrad |
  | 3 rad/s | 176 mrad |
  | 4 rad/s | 301 mrad |
  | Teleop, 0.25 s relay stall at the fastest moment of each of 6 episodes, T-E | 35–60 mrad (about 13–28 mm at the tip) |
  | Same, T-C and T-LR | about 0 |
  | Inference holds, slow round trips, E2 | up to 17 mrad |

  The report's 28 mrad is one sample from an arm moving at about 0.3 rad/s.
- **Fix:**
  - When a TELEOP setpoint is older than 15 ms, a SETPOINT's age reaches `span`, or the link is lost, switch to the brake-in-place law: target = the tracker's own position every cycle, `v_t = 0`. The arm then stops and stays, with no return.
  - Restate §1.4 and §4.3 with the bound growing with v².
  - Add a bar for overshoot and swing-back to X6.

### Major

**M1. The headline gains depend on a planner nobody has measured.** CONFIRMED (`out/fit_servo_so100_pickplace.log`).
- The fit cannot tell the planner variants apart. The `none` fit at shift −5 has the best validation error of all (6.08 ticks, ωn 5.0). That fit is left out of the report's table, which shows `vc` at 6.38.
- `vm` and `am` in the `vc` fits never moved from their starting values (3.0 rad/s and 100 rad/s²), so they were not identified either.
- The `so100` and `weak` variants give identical lag, error and consistency, so there are really four informative variants, not five.
- Under `none`, §0's "halves lag and error" becomes 67 → 48 ms and 15.7 → 11.4 mm, about −28 %.
- **Fix:** state this condition in §0, and make X1 a precondition.

**M2. The spec text describes a different target generator from the one simulated.** CONFIRMED.
- The spec says age is counted from the cycle that applied the frame and `v_t = 0` once age reaches `span`.
- The simulation uses the arrival time to the millisecond and keeps `v_t` until 1.5 × `span`.
- Run as specified: E2 lag 60 ms (lin100 60, E1 62) and tool error 14.4 mm, so the claimed 4–6 ms advantage disappears. Arrival-stamped with the `span` cut-off: 58 ms, and the join acceleration maximum rises from 11.7 to 15.3 rad/s².
- **Fix:** specify arrival-stamped age in µs taken by the link task, choose the `v_t` cut-off explicitly, and re-run.

**M3. A fixed delay does not close the train = run gap** (§1.6, §3, owner question 7). CONFIRMED.

| Variant | Consistency (mrad) | Lag (ms) |
|---|---|---|
| E2 + 8 ms delay | 1.8 | 64 |
| lin100 (PC interpolation, Acc 254) | 1.2 | 60 |
| E1 (lin100 + board tracker) | 1.8 | 62 |
| E0 (board interpolation, no tracker) | 1.9 | 54 |

- E2 is never the best on train = run in any condition I ran.
- Most of the gap is the tracker's own cost: E0 1.9 vs E2 2.7.
- With leader noise of 2 ticks: E2 4.1 vs lin100 1.9.

**M4. The new `v_ff` and `span` fields are not validated** (§5, SETPOINT F 16 → F 32). CONFIRMED.
- With `v_t` saturated at the i16 maximum and a fixed target, the tracker's goal ran from tick 2048 to 4656. Only the band clamp stops it. The feed-forward is never checked against the position target, and the setpoint window check judges `q` only, not `q + v_ff·span`.
- **Fix:** refuse a frame if |v_ff| > `Goal_Speed`, if `span_us` is above a bound (for example 100 ms), or if `q + v_ff·span` lies outside the window. Fix this before B18.

**M5. One limit set for all joints is too loose for the base joint** (owner question 3). CONFIRMED (`out/demo_envelope.json`).
- The demonstrated p99.9 acceleration of joint 1 is 10.4 rad/s² (pickplace) and 4.3 rad/s² (stacking). The limit is 30.7, set by the shoulder.
- So a model jump on joint 1 swings the whole arm at 25 rad/s². That is roughly 2× today's impact speed (7.7 rad/s² at Acc 50) after the same short unexpected travel.
- **Fix:** limits per joint from day one, re-derived from V1 data. State the impact-speed trade-off in §4.3.

**M6. The recommended stop is longer than the simpler one** (§1.2, owner question 4). CONFIRMED from the author's own `tables_stop.md`. At Acc 254:

| From | Frozen goal (HOLD_COMMANDED) | Tracker stop |
|---|---|---|
| 2 rad/s | 106 mrad, 174 ms | 173 mrad, 209 ms |
| 4 rad/s | 313 mrad, 230 ms | 571 mrad, 296 ms |

The tracker stop is 60–80 % longer. For the BOOT key, a shorter stop is the safer one. The owner should see this trade-off, not only the comparison against Acc 50.

**M7. The program-path number is mis-quantified, and the risk is larger than stated** (§2.6, owner question 2). CONFIRMED in simulation, PLAUSIBLE on hardware.
- The report's 19.2 mm uses a 0.78 s leg duration. A 1.2 rad leg never runs that fast: the default is 2.5 s and the fastest tempo gives 1.25 s.
- Realistic figures under `vc` at Acc 50 with today's 50 Hz writes (`probes/program_path_tempo.py`):

| Leg | Tempo 1 (2.5 s) | Tempo 2 (1.25 s, or the speed floor if longer) |
|---|---|---|
| The report's 1.2 rad leg | 3.5 mm | 11.5 mm |
| Large swings (j1 2.0–2.8 rad plus a lift) | 11–14 mm | 19–38 mm |
| Planner `none`, any leg | ≤ 2 mm | ≤ 2 mm |

- The calibrated tower residual is 13 mm, and nobody has checked whether the deviation points toward the tower.
- **Fix:** run X1 and X7 on today's V1 driver before fast programs near the tower rely on the guard. Correct the number in the report.

**M8. Spec items are missing.**
- (a) The B16 collision residual has no inertial term and arms only at |ω| ≤ 0.05 rad/s. B6/B16 must be fitted under the executor that actually ships (Acc 254 and the tracker).
- (b) O8's on-board teleop path (MODE 3, protocol §5.6) is not covered.
- (c) As written, C5-01's executor stamp includes the firmware build, so it would refuse every resume after any firmware update. The D58 pattern would also need a Daten merge rule. And under R6 no V1 dataset can exist until a leader ships, so this can wait.
- (d) The cloud tick should read the next row through a method on the schedule, not through `queue` internals.

### Minor

- **m1.** "Target := the tracker's own position" can be read as fixed once at the stop. Read that way, it swings back 66 mrad from 2 rad/s. Specify per cycle (CONFIRMED).
- **m2.** At the clamp band edge (joints 2 and 3 above tick 3967), every variant, the specified anti-windup included, steps the goal (123 rad/s²). Add a constraint `v_des ≤ brake(edge − p)`. Today's driver clamp also steps there, so this is not a regression (CONFIRMED).
- **m3.** The velocity estimate amplifies leader noise at rest: 2-tick noise gives 2.24 ticks rms of goal jitter and 54 goal changes per second (CONFIRMED).
- **m4.** The tracker raises peak acceleration in ordinary motion:
  - perfect policy: E2 28.6 vs lin100 25.0 rad/s²;
  - slow round trips: 31.6 vs 22.8;
  - teleop: 30.5 vs 25.5.

  It is a bound, not a general smoother; the report should say so.
- **m5.** A 32-bit `isqrt` is safe only while Aq ≤ about 768 (roughly 46 rad/s²). Add an assertion when the per-arm table is rendered (CONFIRMED). `isqrt` itself is correct on 2 000 013 values.
- **m6.** "Decide before B18" is overstated: after the freeze a new message type can still be added (append-only).
- **m7.** E1 was rejected for the wrong reasons:
  - its lag gap disappears under the spec text;
  - E2 also stops with every PC stall.

  The real argument for doing it on the board is robustness to PC timing jitter. Under Windows-like jitter, E1's join jerk is 903 vs E2's 506 rad/s³.

## 3. Reproduction

I re-ran `run_compare.py --servo nominal --planner vc --seed 7`. It is bit-identical to the author's re-run: 27 926 fields, 0 different. The C port check gives 0 mismatches in 540 000 joint-cycles.

| Metric | Report (C / LR / E2) | Mine |
|---|---|---|
| Lag, ms | 117 / 80 / 56 | same |
| Fingertip rms, mm | 27.1 / 18.5 / 13.5 | same |
| Inference vs teleop, mrad | 5.6 / 5.8 / 2.7 (lin100 1.2) | same |
| ACT join acceleration max, rad/s² | 7.6 / 30.0 / 11.7 | same |
| ACT jerk p99, rad/s³ | 158 / 453 / 144 | same |
| Far start, rad/s² and rad/s³ | 7.9 and 274 / 38 and 1339 / 22.4 and 569 | same |

Extra conditions, E2 compared with the alternatives:

| Condition | Lag: E2 / lin100 / E0 (ms) | Train = run: E2 / lin100 (mrad) | Join acceleration max: E2 / lin100 (rad/s²) |
|---|---|---|---|
| Third dataset (SO-100 sorting) | 56 / 59 / – | 2.6 / 1.2 | 11.7 / 26.2 |
| Episodes 20–25 | 58 / 61 / – | 3.0 / 1.4 | same as baseline |
| Round trip 0.15 s | 56 / 60 / – | 2.6 / 1.2 | 16.5 / 18.3 |
| Leader noise 2 ticks | 56 / 60 / – | 4.1 / 1.9 | – |
| Windows-like timing | 56 / 62 / 54 | 4.3 / 2.0 | 16.1 / 31.3 |
| Heavier joints 2 and 3 | 70 / 74 / – | 2.5 / 1.1 | – |
| Planner `none` | 48 / 52 / 46 | – | 20.1 / 55.8 |
| Spec-faithful E2 | 60 / 60 / – | – | – |

- **What holds:** the tracker's bound on joins and far starts, in every condition.
- **What does not:**
  - E2 is never best on train = run.
  - E0 beats E2 on lag in every condition I ran it in (54 vs 56; 46 vs 48 under `none`; 54 vs 56 under Windows-like timing).

## 4. The owner's nine questions

| # | My recommendation | Versus the author |
|---|---|---|
| 1 Overturn Q10 | Build board interpolation now (keeps Q10). Adopt the tracker only with the B1, M4, M5 and m2 fixes; decide its default after X1/X4 | Partly disagree |
| 2 Acc 254 | Yes, but conditional on X1 and X8. Run X1/X7 on today's V1 now; the risk is up to 38 mm at tempo 2 under `vc` | Agree, more urgent |
| 3 One limit set | No: per joint (joint 1 about 3× lower) | Disagree |
| 4 Tracker stop for every stop | Not for the key or the watchdog; show the owner HOLD_COMMANDED at 254, which is shorter. Use the tracker brake for a stale stream | Disagree |
| 5 Executor stamp | Later. Never key it on the firmware build; motion parameters only, plus a merge rule | Disagree as written |
| 6 Tighten the tracking stop | Evaluate on bench data; the 127-tick figure ignores gravity offsets | Agree |
| 7 Delay inference targets | It reaches 1.8 mrad at 64 ms; decide after B17 with real numbers | Disagree with "closes" |
| 8 OMX WP-4 first | No | Agree |
| 9 Lower inference speed cap | No, but use limits per joint for both | Agree |

## 5. What only hardware can settle

| Unknown | Gate | Gap |
|---|---|---|
| Servo planner at Acc 50 and 254 | X1 | none |
| Inner loop under gravity, STS3250 at 12 V | X2 | must be measured on an assembled V1 at several poses, not a loose servo |
| Noise and heat at 254 | X8 | none |
| Backlash and dead zone at small tracker signals | none | needs a gate |
| Overshoot after a stall | X6 | needs a pass bar |
| Stop distance vs HOLD_COMMANDED at 254 | X5 | needs the comparison |
| Today's program paths vs the tower | X7 | needs a pass bar tied to the guard's residual, and must run on today's product |
| Collision residual under the new executor | none | needs B6/B16 refit under the shipped executor |
| Real leader noise and relay timing | X3, B17/O8 | X3 needs O4's leader, which does not exist yet |

Sources spot-checked: the Waveshare ST memory table, the RTC paper (arXiv 2506.07339), the π0 paper (arXiv 2410.24164), the ALOHA follower configuration (`config/puppet_modes_left.yaml`). The LeRobot 0.5.1 citations were confirmed inside the released server image: `configure_motors` writes 254, `weighted_average` is 0.3/0.7, and `real_delay` and `ActionInterpolator` are as the report says.
