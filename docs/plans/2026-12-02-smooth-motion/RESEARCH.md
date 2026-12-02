# How the native V1 app should move the arm — research report

2026-12-02 · worktree `motion-research` (origin/main `f7e46ebd`) · not committed (the main session reviews and commits)
· scripts and raw outputs under `sim/` (commands in §10).

Labels: **CONFIRMED** = I ran it or read the exact source (file and symbol named); **SOURCED** = a paper or
document I read, cited; **PLAUSIBLE** = argued, not proven. Every simulation number is CONFIRMED *as a
simulation result*; whether the real V1 does the same is what the hardware gates of §6 decide.

## State of work

Complete. Resume points, if this is extended: `sim/run_all.sh` (all servo variants), `sim/summarize.py` and
`sim/cross_variant.py` (tables), `sim/out/` (raw JSON of every run quoted here).

---

## 0. The answer in one paragraph

Put **one motion shaper on the follower's board** — a per-joint, jerk-limited, velocity-feed-forward tracker
in integer arithmetic (`sim/tracker.py::TrackerI`, C port `sim/c/bp_track.c`) — between the target and the
`Goal_Position` write in TELEOP and SETPOINT, with limits taken from the envelope of real teleoperated motion
(4.36 rad/s, 30.7 rad/s², 1534 rad/s³), and **raise the servos' `Acceleration` register from 50 to 254** in
those modes so the servo's own, undocumented planner stops adding speed-dependent lag and becomes a backstop.
Send each inference action **together with its successor** (a two-point rail message), so the board
interpolates forward between rows at 100 Hz exactly like a 100 Hz teleop stream. Keep the Cloud-Inferenz
schedule unchanged (0.3/0.7 blend, latency alignment, holds, blind cap); keep programs (TRAJ) as they are.
In simulation, against today's spec-C plan (one setpoint per 30 Hz action, `Acceleration` 50, owner decision
Q10), this halves lag (117 → 56 ms) and fingertip error (27 → 13.5 mm rms) and makes inference reproduce
teleop's follower motion about twice as closely (5.6 → 2.7 mrad rms; 1.2 with PC-side interpolation): train =
run applied to execution. Against the fast alternative without a shaper (LeRobot's own register setting,
`Acceleration` 254, direct writes) it halves the jerk at chunk joins (p99 290–453 → 144 rad/s³), cuts the join
acceleration 26–30 → 11.7 rad/s² and a far first action's acceleration 38 → 22 rad/s² and jerk 1339 → 569
rad/s³. Spec C is gentler at joins only by being 55 ms late, and only if the servo's undocumented planner
behaves as the fitted model says (if it does not, spec C hits 53 rad/s² at joins). It overturns Q10.

---

## 1. The recommended design

### 1.1 Where each piece runs

```
ENGINE (PC, Python)                              ARM LINK (PC, own process)       BOARD (HAT, ESP32, 100 Hz, integer)
Cloud-Inferenz schedule (unchanged)              teleop relay, 100 Hz:            per cycle, per joint:
  adopt / blend 0.3·old+0.7·new / align by obs_e   leader read → map → record      target generator
  hold / stall / blind cap / end rules             (unclamped) → clamp →             TELEOP:   newest setpoint q, v_ff
30 Hz tick pops row e                              SETPOINT{q, v_ff = EMA of        SETPOINT: row q_e + slope s_e,
  → rail msg [row_e @0, row_e+1 @1/fps]            reading differences, span 0}               extrapolated ≤ one row
     (one point if e+1 not queued)               inference bridge (spec C C4-09):  → TRACKER (V, A, J; v_ff)
Roboter Studio → TRAJ (unchanged)                  2-point msg → SETPOINT{q_e,     → per-cycle command clamp (m = 128)
                                                     v_ff = s_e, span = 1/fps}     → SYNC_WRITE Acc 254, goal,
                                                                                     Goal_Time 0, Goal_Speed 2840
                                                                                   MOVING (TRAJ): today's waypoint
                                                                                     interpolation, unchanged
SERVO (Feetech STS3215/STS3250): own planner (Acceleration register) + position loop (P 32, D 32, I 0)
```

### 1.2 The board: target, tracker, registers (TELEOP and SETPOINT)

**Target generator** (computed at each cycle start from the newest accepted SETPOINT; all integer):
- TELEOP: `p_t = q`, `v_t = v_ff` from the frame; `v_t = 0` once the setpoint is older than 15 ms
  (1.5 relay periods), so a stalled relay never lets the tracker run on.
- SETPOINT (inference): `p_t = q_e + s_e · min(age, span)`, `v_t = s_e` while `age < span`, else `v_t = 0`
  (`age` counted on the board clock from the cycle that applied the frame; `span` = 1/fps of the task, carried
  in the frame). This is forward interpolation between row e and row e+1: delay-free, because the chunk already
  holds row e+1, and bounded, because the board never extrapolates beyond the next row.
- The existing window check of a setpoint (`setpoint_refused`) and the per-cycle command clamp stay. The target
  is clamped into the per-cycle clamp's band **before** the tracker, and the tracker's own `p` is held in that
  band (anti-windup: a clamped `p` zeroes the outward `v` and `a`), so the written goal and the tracker state never
  part (j2/j3's legal setpoints above tick 3967 are the case). `sim/pipelines.py` clamps the target and the
  written goal; the state clamp is a spec item for B08 that the simulation does not exercise (the tracker does
  not overshoot a clamped target).

**Tracker** (per joint; `p`, `v`, `a` in Q8 ticks per cycle^k; `sim/tracker.py::TrackerI`, `sim/c/bp_track.c`):

```
p      = p + v                               Goal_Position written this cycle = round_half_away(p / 256)
e      = p_t - p
w      = min( isqrt(Ac² + 2·|e|·A) - Ac ,  |e| / n_lin )     # jerk-aware braking speed; linear zone near target
v_des  = clamp(v_t + sign(e)·w, -V, V)
a_des  = clamp(round((v_des - v) / n_v), -A, A)
a      = clamp(a_des, a - J, a + J)                          # jerk limit
v      = clamp(v + a, -V, V)
with Ac = A²/(2J) + A·n_v  (braking distance d(w) = w²/2A + w·(A/2J + T_V), the law's own reaction included)
```

Parameters (defaults; compiled per arm in `arm_spec.py`, a tighten-only `CONFIG` key may lower them):

| quantity | ticks | rad | Q8 per cycle (exact) | source |
|---|---|---|---|---|
| V (speed) | 2840 /s | 4.357 /s | 7270 | = `Goal_Speed` cap today (`feetech_arm_node.GOAL_SPEED_CAP_STEPS`) |
| A (acceleration) | 20 000 /s² | 30.68 /s² | 512 | SO-100 teleop p99.9 ≤ 29.1 rad/s² (`sim/out/demo_envelope.json`) |
| J (jerk) | 1.0·10⁶ /s³ | 1534 /s³ | 256 | SO-100 teleop p99.9 ≤ 1256 rad/s³ |
| T_V, T_LIN | — | 20 ms, 80 ms | n_v = 2, n_lin = 8 | critically damped linear zone (T_LIN = 4·T_V) |
| stop A_s, J_s | 25 400 /s², 2·10⁶ /s³ | 39.0, 3068 | 650, 512 | the servo's own ceiling (Acceleration 254) |

Properties (CONFIRMED in `sim/`): smooth input inside the limits passes with zero ramp lag (velocity
feed-forward); a 0.5 rad step reaches 90 % in 230 ms (time-optimal Ruckig reference: 210 ms) and a 2 rad step in
500 ms (Ruckig: 500 ms), with no overshoot; a 1 Hz, 0.3 rad sine is followed with 6.1 ticks rms (Ruckig re-planned
per cycle: 18.1) (`sim/out/step_reference.json`); for the recommended limits the integer law equals the float
reference within 1.03 ticks on all six test streams (for limit sets whose A and J are not exact Q8 integers the
two drift apart on noisy or stalled input, up to 44 ticks — the integer law is the specification, the float one a
reference); the C port equals the Python integer reference bit for bit over 540 000 joint-cycles
(`sim/out/c_port_check.json`); the written goal never moves more than ⌈V·h⌉ + 1 = 29 ticks per cycle.

**Servo registers** (per-mode table, spec B appendix protocol §5.2 step 5): TELEOP and SETPOINT write
`Acceleration 254`, `Goal_Time 0`, `Goal_Speed 2840` with every goal. 254 (= 25 400 steps/s² = 39 rad/s²,
ST memory table unit 8.7°/s², SOURCED) sits 1.27× above the tracker's A, so the servo's planner no longer
shapes normal motion and is left as a hardware backstop. MOVING keeps 50 until G-EXEC-V1 (§6) has measured the
real planner (see §2.6, program paths). LeRobot runs its SO followers at 254 (CONFIRMED:
`lerobot/motors/feetech/feetech.py::configure_motors`, `robots/so_follower/so_follower.py::configure`), ALOHA its
Dynamixel followers with the profile off (`profile_velocity: 0`, `profile_acceleration: 0`, SOURCED:
`tonyzhaozh/aloha` `config/puppet_modes_left.yaml`).

**Mode entry, holds and stops in TELEOP/SETPOINT:**
- MODE entry (HOLD → TELEOP/SETPOINT): tracker := (held goal, 0, 0). Entering moves nothing (spec B's invariant
  holds). The first setpoint, however far, is executed **through the tracker** (bounded v, a, j), never refused,
  never clamped in position. This replaces Q10's "shaped only by Goal_Speed/Acceleration".
- A gap in the setpoints (Cloud-Inferenz's empty queue, M18): the target holds at the last row's end, the tracker
  settles on it, torque stays on; nothing else changes (SETPOINT still has no stream watchdog).
- Every stop that today is HOLD_COMMANDED in TELEOP/SETPOINT (MODE HOLD, the heartbeat watchdog's latch, the BOOT
  key, a latch other than collision/tracking): a **Category-2 stop on the tracker** — target := the tracker's own
  position, `v_t = 0`, limits switched to A_s, J_s — then hold. Collision and tracking stop keep HOLD_MEASURED
  (they fire at near-zero speed, where it is safe; §2.6 shows why it must stay there).

### 1.3 The engine: chunks, rail, relay

- **Chunk joining and alignment: unchanged.** `inference/cloud_schedule.py::Schedule` already does what the
  literature does: rows are indexed by the observation's step (`obs_e + i`), rows in the past are dropped (the
  latency compensation of LeRobot async inference and RTC's `real_delay`, CONFIRMED:
  `lerobot/policies/rtc/action_queue.py::ActionQueue._replace_actions_queue`), overlapping rows are blended
  0.3·old + 0.7·new (= LeRobot's `weighted_average`, CONFIRMED: `lerobot/async_inference/configs.py::
  AGGREGATE_FUNCTIONS`), a hold adopts only a chunk observed after it began. Owner decision O9 stands.
- **The inference rail message carries the next row.** The cloud tick publishes `[row_e @ 0 s, row_{e+1} @
  1/fps]` when `queue[e+1]` exists, else `[row_e @ 0 s]`. The bridge (spec C C4-09 `rail.py`) maps a two-point
  inference message to `setpoint(q = row_e, v_ff = (row_{e+1} − row_e)·fps, span = 1/fps)` and a one-point
  message to `setpoint(row_e, 0, 0)`. Nothing is buffered beyond one row on the board.
- **The teleop relay sends its velocity**: `v_ff = 0.5·v_ff + 0.5·(q − q_prev)/Δt` (ticks/s) per 10 ms read,
  `span = 0`. (Without feed-forward the tracker lags teleop by 138 ms instead of 64 ms; with the estimate it is
  within 2 ms of the exact derivative: `sim/out/sweep_vff.json`.)
- **Programs** (`traj`, MOVING): unchanged — today's waypoint interpolation (driver parity, spec B §8.6) and
  PATH_DECEL.

### 1.4 Run start, holds, late chunks, stops — what the student sees

| event | behaviour (recommended) | evidence |
|---|---|---|
| run start, first action up to 0.5 rad away | the tracker glides there: peak acceleration ≤ 22–29 rad/s², peak jerk ≤ 569–784 rad/s³ | §2.2 far start |
| chunk adoption (blend step) | the step is spread by the tracker: join acceleration max 11.7 rad/s² (direct paths 26–38) | §2.2 ACT table |
| empty queue / hold (M18) | holds at the last row's end, torque on, no latch; the next adopted chunk starts from the held pose (schedule D8) | `cloud_schedule.py` docstring step 3 |
| late chunk (2.5 s round trip) | as today's schedule: hold, stale chunk dropped; motion resumes through the tracker | `sim/out/tables_nominal_vc.md` late+stall |
| PC or arm-link stall 0.25–0.5 s | target stops at the row's end, tracker settles; on resume it catches up within A, J | `sim/out/tables_nominal_vc.md` late+stall |
| stream ends (NaN chunk → `_end_inference`; link dead) | target stops at the row's end; at rest within 0.34 s after ≤ 28 mrad (4 mm at the tip) | `sim/out/fault_cases.json` |
| model jumps +1 rad | executed within V, A, J: peak 3.7 rad/s, 25 rad/s², 409 rad/s³ (direct Acc254: 4.7, 47, 1414) | `sim/out/fault_cases.json` |
| stop from 2 rad/s | Category 2: 173 mrad, 209 ms, ≤ 26 rad/s² (today's HOLD_COMMANDED at Acc 50: 315 mrad, 332 ms; PATH_DECEL at Acc 50: 605 mrad) | §2.6 |

### 1.5 One executor for teleop, inference and programs

TELEOP and SETPOINT share the target→tracker→clamp→write path and the stop; they differ only in the target
generator (newest sample vs. forward interpolation of a row) and in the stream watchdog (TELEOP only, as today).
MOVING shares the clamp, the registers' write, every watchdog, latch, guard and the link loss rule, but keeps its
waypoint interpolation (it is already quintic and velocity-floored; making it pass the tracker would break
spec B's driver parity for no gain inside the limits). A mode switch initialises the tracker from the last
written goal, so no switch moves the arm.

### 1.6 Train = run

The owner's rule for observations (LeRobot's newest-at-instant rule, 2.41.6) has an execution twin: **the
follower must answer an inference action exactly as it answered the leader during the recording.** LeRobot gets
this by construction (one loop, one `send_action` = one `Goal_Position` write for teleop and policy at the
dataset fps, CONFIRMED: `lerobot/scripts/lerobot_record.py::record_loop`). Our teleop runs at 100 Hz through the
arm link, so inference must reach the board as an equivalent 100 Hz-smooth target through the **same** shaper
with the **same** limits and registers. Measured as "follower under inference minus follower under teleop of
the same demonstration" (`sim/run_compare.py::consistency`): spec C 5.6 mrad rms (p99 21), recommended design
2.7 (p99 10), PC-side 100 Hz interpolation 1.2 (p99 4.4). The residual of the recommended design is a timing
offset (the board-side interpolation is ~8 ms faster than the teleop relay path); it closes by delaying
inference targets by the relay's measured latency (B17 measures it; owner question 7).

One consequence: the executor shapes the recorded follower states, so **a dataset recorded under one executor
configuration should not be resumed under another** (owner question 5, the D3/D58 pattern).

---

## 2. Evidence

### 2.0 How modern stacks turn policy outputs into motion (survey, judged for the V1)

| stack | how actions reach the motors | servo-side shaping | (a) smooth / (b) safe / (c) faithful / (d) train = run, on the V1 |
|---|---|---|---|
| LeRobot 0.5.1 record loop, SO-100/101 (CONFIRMED) | one `Goal_Position` sync write per frame at the dataset fps, teleop and policy alike; optional `ActionInterpolator` (prev → current, N×) for policies only | Feetech `Acceleration` 254, `Maximum_Acceleration` 254, P 16 | (a) staircase + rough joins (§2.2 LR) / (b) servo limits only / (c) good / (d) by construction (same loop) |
| LeRobot async inference (CONFIRMED) | robot client pops one action per `environment_dt`; chunks aligned by timestep, stale ones dropped, overlaps blended (`weighted_average` 0.3/0.7) | as above | the scheme our Cloud-Inferenz schedule already implements |
| LeRobot RTC (CONFIRMED in 0.5.1; SOURCED) | flow policies: freeze the prefix the delay consumes, inpaint the rest; queue skips `real_delay` actions | as above | flow/diffusion only — not ACT |
| LeRobot Koch / OMX followers (CONFIRMED) | direct `Goal_Position` per frame | Dynamixel profile registers never written (factory default, which the e-manual gives as 0 = no profile: PLAUSIBLE) | as LeRobot SO |
| ALOHA / ACT (SOURCED) | 50 Hz teleop and recording; ACT with temporal ensembling (n_action_steps 1) | Dynamixel profile 0 (off) | TE needs a query per step: impossible over our cloud |
| π0 / OpenPI (SOURCED) | H = 50, re-infer every 25 actions at 50 Hz (16 at 20 Hz), chunks open loop; TE "hurt policy performance" | robot-specific | open-loop chunks = our blind cap + blend |
| Diffusion Policy on UR5 (SOURCED) | 10 Hz commands linearly interpolated to the robot's 125 Hz input | the UR controller | the "interpolate at the controller rate" principle we adopt |
| Ruckig / Reflexxes OTG (SOURCED) | time-optimal jerk-limited state-to-state, online | — | right for steps, wrong for tracking a moving target (§3) |
| Today's OMX (CONFIRMED) | inference row → 1-point trajectory at 1.5/fps restarted per tick through the JTC | Dynamixel time-based profile 50/25 ms | REVIEW-CRITIC Blocker 1 |
| Today's V1 driver (CONFIRMED) | 50 Hz linear interpolation of rail trajectories | `Acceleration` 50, `Goal_Speed` 2840 | the planner lag of §2.3 applies to it today if the planner is `vc` (PLAUSIBLE until G-EXEC-V1) |

### 2.1 Method (what was simulated)

- **Servo** (`sim/servo.py`): a 1 kHz model of one STS position-mode servo: (1) the servo's planner fed by
  `Goal_Position`, `Acceleration` (100 steps/s² per LSB, 0 = unlimited, SOURCED: Waveshare ST memory table) and
  `Goal_Speed`; variants `vc` (velocity-continuous, can-stop-at-goal, re-planned from the current reference
  velocity on every new goal), `none` (no planner), `restart` (re-planned from rest); (2) the inner position
  loop `θ'' = ωn²(r − θ) + 2ζωn(κ·r' − θ')` with speed and acceleration saturation, a 1-tick dead zone and an
  integer encoder.
- **Fit on real hardware data** (`sim/fit_servo.py`, `sim/out/fit_servo_so100_pickplace.*`): the SO-100 arm is six
  STS3215 recorded by LeRobot at 30 fps with `Acceleration 254`, P 16, D 32, I 0; its dataset is a 30 Hz
  step-response record (goal = action, response = observation.state). Fitted on 12 episodes, validated on 38:

  | planner | ωn | ζ | κ | validation rms | |
  |---|---|---|---|---|---|
  | `vc` | 39.1 | 1.64 | 0.23 | 6.38 ticks (9.8 mrad) | best physical fit |
  | `none` | 39.5 | 1.71 | 0.09 | 6.29 ticks | indistinguishable at Acc 254 |
  | `restart` | 255 | 0.66 | 0.85 | 49.8 ticks | **refuted** (caps a 30 Hz stream at 0.64 rad/s; the data reach 2.95) |
  | baseline "state = previous action" | | | | 21.9 ticks | |

  The V1 runs factory P 32 (the driver never writes P), so the **nominal** V1 model scales ωn by √2 and ζ by
  1/√2 (ωn 55, ζ 1.16); the sensitivity variants are `so100` (the fit itself), `stiff` (ωn 78, ζ 0.82), `weak`
  (motor acceleration limit 25 rad/s²) and `nominal` with planner `none`. **The planner at Acceleration 50 is the
  central unknown**: the SO-100 data (254) cannot separate `vc` from `none`; at 50 they differ by ~50 ms of lag.
- **Board** (`sim/pipelines.py`): 10 ms cycle with a random phase, goal applied 3 ms into the cycle, USB 1 ms +
  Exp(0.5 ms), relay 100 Hz ± 0.5 ms, engine 30 Hz ± 1 ms, integer goals, the per-cycle clamp, the real
  `cloud_schedule.Schedule` imported from the repository, round trips log-normal (median 0.3 s, σ 0.3; "slow"
  0.7 s), plus a 2.5 s late chunk, a 0.25 s relay stall and a 0.5 s engine stall ("late+stall"), and a 0.5 rad
  far start.
- **Inputs**: (a) SO-100 demonstrations (`lerobot/svla_so100_pickplace@v3.0`, 6 episodes; `…_stacking` as a
  second dataset), degrees → V1 ticks 1:1 (same 4096 ticks/turn), shifted to the V1 HOME and clamped 0.15 rad
  inside the EEPROM windows; teleop = the leader as a 100 Hz C¹ path with 0.5-tick read noise; "perfect policy"
  = chunks of the demonstration's own future leader readings. (b) Real ACT chunks: `lerobot/act_aloha_sim_
  transfer_cube_human@27aff44a` run through `chunk_engine.ChunkEngine.load(dir, 'cpu')` in
  `physical-ai-server-opi:2.41.2` on every frame of 4 episodes of its own dataset (`sim/act_chunks.py`; an
  open-loop replay on the recorded observations, so consecutive chunks are the model's real answers to real
  successive observations), each of the two simulated arms mapped to 5 V1 joints (waist, shoulder, elbow,
  wrist angle, wrist rotate; radians 1:1, shifted to HOME), the 50 fps rows played at 30 Hz (motion slowed to
  0.6×); consecutive chunks differ at the join by p95 9–25 mrad, max 105 mrad per joint (cadence 5). (c) Temporal ensembling: the same ACT chunks ensembled at every step (m = 0.01).
- **Metrics** (`sim/metrics.py`): error against the intended path (C¹ curve through the executed rows; the leader
  for teleop) in mrad and at the fingertip (V1 FK, `workflow/v1_ik.py::V1IKSolver.fk`), best-fit lag, the error
  left after removing that lag ("shape"), the motion-band (15 Hz) acceleration and jerk, the ripple the 100 Hz
  write staircase leaves above 15 Hz, peaks within 150 ms after each chunk adoption, the goal's step rate,
  inference-vs-teleop follower difference.

### 2.2 The comparison (nominal servo, planner `vc`; medians over sources, peaks = maxima)

Perfect policy, normal timing (6 SO-100 episodes) — faithfulness and train = run:

| pipeline | err rms mrad | tool rms / p99 mm | lag ms | jerk p99 rad/s³ | inf-vs-tele rms / p99 mrad |
|---|---|---|---|---|---|
| **C**: spec C today — setpoint per 30 Hz action, Acc 50 (Q10) | 33.6 | 27.1 / 119 | 117 | 189 | 5.6 / 21.2 |
| LR: same, Acc 254 (LeRobot's register) | 23.0 | 18.5 / 80 | 80 | 519 | 5.8 / 22.2 |
| LRi3: LeRobot `ActionInterpolator` ×3, Acc 254 | 24.3 | 19.5 / 85 | 84 | 337 | – |
| lin100 (PC 100 Hz forward), Acc 50 | 28.5 | 23.0 / 102 | 99 | 167 | 1.1 / 4.1 |
| lin100, Acc 254 | 17.6 | 14.1 / 61 | 60 | 301 | 1.2 / 4.4 |
| cubic100 (Catmull-Rom), Acc 254 | 17.6 | 14.1 / 61 | 60 | 325 | – |
| E1: lin100 + board tracker, Acc 254 | 18.2 | 14.6 / 64 | 62 | 251 | 1.8 / 6.4 |
| **E2: rows + board interpolation + tracker, Acc 254 (recommended)** | **16.8** | **13.5 / 61** | **56** | 254 | 2.7 / 10.2 |
| E2, Acc 150 | 18.8 | 15.3 / 70 | 64 | 242 | 2.7 / 10.4 |
| E2 with Ruckig per cycle instead of the tracker | 28.9 | 21.8 / 91 | 89 | 612 | – |

Real ACT chunks, normal timing (8 streams) — smoothness at chunk joins:

| pipeline | err rms mrad | lag ms | jerk p99 / peak rad/s³ | join acc max rad/s² | join jerk max | ripple mrad/s |
|---|---|---|---|---|---|---|
| **C** (spec C, Acc 50) | 17.1 | 111 | 158 / 268 | 7.6 | 268 | 5.2 |
| LR (Acc 254) | 12.3 | 81 | 453 / 1251 | 30.0 | 1251 | 15.8 |
| LRi3 | 12.6 | 84 | 295 / 1192 | 29.3 | 1192 | 10.7 |
| lin100, Acc 254 | 10.1 | 64 | 290 / 1180 | 26.2 | 1180 | 10.4 |
| naive switch (w = 1) + lin100 | 11.5 | 65 | 356 / 1136 | 32.3 | 1136 | 11.3 |
| xfade (ramped blend) + tracker | 10.6 | 63 | 163 / 1332 | 21.0 | 1332 | 7.8 |
| **E2, Acc 254 (recommended)** | **10.2** | **61** | **144 / 569** | **11.7** | **569** | 7.6 |
| E2, Acc 150 | 11.1 | 67 | 131 / 530 | 12.0 | 500 | 6.5 |
| temporal ensembling, local, every step, + E2 (not reachable over the cloud) | 8.4 | 55 | 78 / 197 | – | – | 7.4 |

Far first action (the arm starts −0.5, +0.4, +0.3 rad away on joints 2, 3, 5; ACT): C 7.9 rad/s² / 274 rad/s³ (servo-limited, 115 ms lag); LR and
lin100 38.0 / 1339; **E2 22.4 / 569** (tool p99 error during the glide 250 mm for every tracked or Acc-50 path vs
150 mm for the unshaped ones — the shaped glide simply takes longer).

Teleop (SO-100 leader at 100 Hz, 6 episodes):

| pipeline | err rms mrad | tool rms mm | lag ms | jerk p99 | ripple mrad/s |
|---|---|---|---|---|---|
| T-C: spec B TELEOP, Acc 50 | 30.5 | 24.7 | 98 | 194 | 5.3 |
| T-LR: direct, Acc 254 | 18.7 | 15.1 | 60 | 358 | 16.3 |
| **T-E: tracker (v_ff estimated), Acc 254** | 20.1 | 16.3 | 64 | 288 | 9.3 |
| T-E, Acc 150 | 22.2 | 18.0 | 71 | 274 | 7.7 |

Full tables per scenario: `sim/out/tables_nominal_vc.md`; holds per run: none in normal, 1 in late+stall, 2–4
in slow.

### 2.3 What decides the choice

1. **The `Acceleration` register, not the upstream method, sets most of the lag.** Under the planner that fits
   the data, a stream of goals makes the servo trail by about v/(2A) seconds (it must always be able to stop at
   the newest goal): 65 ms at 1 rad/s with Acceleration 50, 13 ms with 254. Every Acc-50 pipeline lags 96–119 ms;
   every Acc-254 pipeline 56–84 ms; fingertip error falls from 23–27 mm to 13.5–14.6 mm for the interpolated
   Acc-254 paths (18.5 mm for direct 30 Hz writes at 254). This is the largest
   single effect in the study and it applies to teleop too (98 → 60–64 ms).
2. **The tracker is what bounds discontinuities**, and it is robust to the servo model. At chunk joins it halves
   jerk p99 (290 → 144) and cuts join acceleration from 26–32 to 11.7 rad/s²; at a far start it cuts 38 → 22
   rad/s² and 1339 → 569 rad/s³. If the servo's planner is not what the data suggest (variant `none`), Acc 50
   shapes nothing at all — spec C then hits 53 rad/s² at joins and 4057 rad/s³ at a far start — while the tracker
   still bounds them (20.1 and 1260). Spec C's Acceleration 50 has the lowest join acceleration (7.6 rad/s²) only
   by being 50–55 ms late; the tracker's jerk p99 at joins (144) is already below spec C's (158).
3. **Interpolating rows is what makes inference look like teleop.** Sending one setpoint per 30 Hz action gives
   a staircase the servo answers differently from the 100 Hz leader stream: 5.6 mrad rms mismatch whatever the
   register. Any forward interpolation brings it to 1.1–2.7.

The choice E2 + tracker + Acc 254 is the only pipeline that is best or within 1 mrad / 5 ms of best on error
and lag while also bounding acceleration and jerk at joins and far starts; LeRobot's own register setting
(254) without a shaper is as fast but 2–4× rougher at joins.

### 2.4 Uncertainty: the servo model

Across the five servo variants (`sim/out/tables_cross_variant.md`) absolute numbers move — lag of E2 41–86 ms,
fingertip rms 10.0–19.9 mm, join jerk p99 100–232 — but **the ranking never changes**: E2 has the lowest lag and
error in every variant (ties with E2 at Acc 150 under planner `none`), the tracked paths have the lowest join acceleration and jerk among the non-Acc-50 paths in
every variant, and the inference-vs-teleop mismatch is 2.4–2.9 (E2) vs 4.6–5.6 (spec C) in every variant.
What the margin does **not** cover: the real planner semantics at Acceleration 50 (vc vs none moves spec C's lag
from 117 to 67 ms), the inner loop of a 12 V STS3250 under the V1's own inertia and gravity, backlash and the
1-tick dead zone at the tracker's small signals — all G-EXEC-V1 items (§6).

### 2.5 Faults

`sim/out/fault_cases.json` (perfect policy, SO-100 episode 1, normal timing):

| case | C (Acc 50) | LR (Acc 254) | E2 (Acc 254) |
|---|---|---|---|
| stream ends (NaN chunk) — travel after, time to rest | 19 mrad, 108 ms | 13 mrad, 91 ms | 27 mrad, 337 ms (settles on the row's end) |
| model jumps +1 rad (j1): v / a / j peak | 2.6 / 7.9 / 268 | 4.7 / 46.6 / 1414 | 3.7 / 25.3 / 409 |
| joint 2 blocked 0.05 rad ahead (a hand): goal runs ahead (max), spec B tracking stop trips after | 0.54 rad, 2.05 s | 0.52 rad, 2.08 s | 0.51 rad, 2.12 s |

The executor does not change the blocked-joint story: the goal keeps advancing with the policy, the servo pushes
with its torque limit until spec B §7.2's tracking stop trips (|error| > 300 ticks for 0.5 s) about two seconds
after contact. That is IDEA-B1's territory (§4.4).

### 2.6 Stops and program paths

Stop from a moving state (joint 2 at HOME; `sim/out/tables_stop.md`; distance mrad / time to rest ms / peak
deceleration rad/s² / peak jerk rad/s³):

| v₀ rad/s | HOLD_COMMANDED Acc 50 | HOLD_COMMANDED Acc 254 | HOLD_MEASURED Acc 50 | PATH_DECEL Acc 50 | **tracker stop (A_s, J_s), Acc 254** |
|---|---|---|---|---|---|
| 1 | 92 / 205 / 8 / 157 | 40 / 136 / 17 / 575 | 89 then back 89 / 427 | 172 / 287 / 7 / 148 | 61 / 158 / 16 / 494 |
| 2 | 315 / 332 / 8 / 178 | 106 / 174 / 28 / 725 | 312 then back 313 / 743 | 605 / 489 / 8 / 162 | 173 / 209 / 26 / 528 |
| 4 | 1170 / 586 / 8 / 203 | 313 / 230 / 37 / 756 | 1168 then back 1170 / 1377 | 2270 / 889 / 8 / 182 | 571 / 296 / 36 / 692 |

Findings: (a) with Acceleration 50, today's stop paths take 0.3–2.3 rad to stop from 2–4 rad/s; (b)
**HOLD_MEASURED while moving overshoots and swings back by v²/(2A)** under the fitted planner (0.31 rad at 2
rad/s, 1.17 rad at 4 rad/s): spec B uses it only for the collision relax (|ω| ≤ 0.05 rad/s gate) and the tracking
stop (no progress), where that is harmless — it must never become a stop at speed; (c) the tracker's Category-2
stop is 1.5–2× shorter than today's HOLD_COMMANDED at 50 with bounded deceleration and jerk; HOLD_COMMANDED at 254
is shorter still but leaves the deceleration to the servo's opaque planner (if the planner is `none`, it is
unbounded).

**Program paths** (`sim/out/program_path.json`): a quintic leg at the velocity floor's top speed, judged as the
fingertip's largest distance from the commanded path. Planner `vc` at Acceleration 50: **2.5–19.2 mm** (the j1
swing + j2 leg; the joint error at the planned end time is 0.15–0.19 rad); at 254: 1.0–6.2 mm; planner `none`:
0.4–1.7 mm. The tower and floor guards judge the commanded line (allowances: `TOWER_SAMPLE_M` 1.5 mm, residual
13–26 mm). If G-EXEC-V1 finds the `vc` behaviour at 50, today's V1 programs already bend their paths by up to
~19 mm at speed — a finding for the owner whichever executor is chosen (§8, question 2).

### 2.7 Integer arithmetic and CPU

- `sim/tracker.py::TrackerI` uses Python integers only (Q8 state, `isqrt`, `div_rha` = the executor's rounding);
  `sim/c/bp_track.c` is its C11 port (int32 state, int64 intermediates, no float, no division by a variable other
  than the compiled `n_v`, `n_lin` and 256). `sim/c/check_c_port.py`: **0 mismatches in 540 000 joint-cycles**
  over 5 limit sets × 6 adversarial streams (smooth, steps up to the whole window, noise, ramps beyond V,
  stalls, register extremes); the written goal never moved more than 29 ticks per cycle (V = 28.4).
- Cost: host (Apple silicon, `-O2`) **76 ns per 6-joint cycle**. ESP32 estimate (PLAUSIBLE, by operation count):
  per joint one integer square root (for these limits the radicand stays below 2³¹, so a 16-iteration 32-bit
  `isqrt` suffices), two 32-bit divisions, ~30 compares/adds → ~250–600 cycles; 6 joints ≤ 3 600 cycles ≈
  **≤ 15 µs at 240 MHz, ≤ 0.15 % of the 10 ms cycle**; the forward interpolation adds one multiply and one
  division per joint. B09's `max_cycle_us` (HEALTH) measures it on the HAT.

### 2.8 Reproducibility

Every script takes fixed seeds (`--seed`, `numpy.random.default_rng`). The key result (`run_compare.py
--servo nominal --planner vc --seed 7`) was run three times: the first run and two re-runs agree on **every**
numeric field (`repro_check.py`: rerun1 vs rerun2 27 926 fields, 0 different; first run vs rerun1 26 362 common
fields, 0 different — the re-runs carry one extra metric, the goal-to-arm distance below). A different seed
(`--seed 8`) and a second dataset (`lerobot/svla_so100_stacking`) move the decisive numbers by at most a few
percent and never the ranking (E2 lag 56 → 56 / 58 ms; tool rms 13.5 → 13.4 / 14.2 mm; inference-vs-teleop
2.7 → 2.7 / 2.6 mrad; spec C 117 → 117 / 123 ms; the per-run *maxima* move more: E2's join acceleration max
11.7 → 17.6 rad/s² with seed 8, still below every untracked path's 26–30). Tables:
`sim/out/tables_nominal_vc_rerun1.md`, the seed and dataset rows in `sim/out/tables_repro.md`.

**Goal-to-arm distance** (the quantity spec B §7.2's tracking stop judges; re-runs, all scenarios): the largest
|written goal − arm| in normal operation is **127 ticks with the recommended design** (far start included;
teleop 104) against **326 ticks** for spec C and every untracked path at a far start (269 with real ACT chunks
at normal timing). With the tracker, a far first action no longer forces the tracking stop's threshold up to 300
ticks; ~1.5 × 127 ≈ 190 ticks would leave the same margin (IDEA-B1 #3, owner question 6).

---

## 3. Rejected alternatives

| alternative | why not (evidence) |
|---|---|
| **Today's spec-C plan / Q10** (one SETPOINT per 30 Hz action, shaped only by `Goal_Speed`/`Acceleration 50`) | 117 ms lag, 27 mm rms fingertip error, 5.6 mrad train-run mismatch; its smoothness depends entirely on an undocumented planner (if `none`: 53 rad/s² at joins, 4057 rad/s³ at a far start). "As the OMX and LeRobot do" does not hold: LeRobot writes Acceleration 254 (CONFIRMED), the OMX a 50 ms time-based profile behind a JTC (REVIEW-CRITIC Blocker 1) |
| LeRobot's way (direct `Goal_Position` at fps, Acc 254) | fast (80 ms) but 2–4× rougher at chunk joins and far starts (join acc 30, jerk 1251) and still the 30 Hz staircase (5.8 mrad mismatch) |
| LeRobot `ActionInterpolator` | interpolates from the previous to the current action: one period of extra lag (84 vs 60 ms), no bound on joins (CONFIRMED: `lerobot/policies/rtc/action_interpolator.py`) |
| Cubic / Catmull-Rom / minimum-jerk interpolation of rows | indistinguishable from linear after the servo (lag 60, err 17.6 both); more code, needs two rows of look-ahead |
| Low-pass or one-euro filter on the target | adds lag on every motion and bounds nothing at a jump (PLAUSIBLE, not simulated); the tracker's linear zone is already a critically damped second-order filter with zero ramp lag |
| Temporal ensembling (ACT) | needs a policy query every step: impossible over Cloud-Inferenz (one observation in flight, 0.3–0.7 s round trips; the cloud refuses TE models, `chunk_engine.validate_model_dir`). Smoothest in simulation when local, but SOURCED reports go against it: π0 "found that it hurt policy performance"; RTC saw TE oscillations trigger protective stops at +100/+200 ms |
| Real-Time Chunking (inference-time inpainting) and its training-time variant | flow/diffusion policies only (SOURCED: Black et al. 2025, §limitations; Black et al. 2512.05964); ACT has no denoising loop. Revisit if the product trains π0/SmolVLA |
| Bidirectional decoding | needs many sampled chunks per step from a stochastic policy (ACT decodes at z = 0); 2.3× RTC's latency in RTC's comparison (SOURCED) |
| Cross-fade (ramped blend weights) | no better than the 0.7 blend once the tracker runs (join jerk max 1332 vs 569); keep O9 |
| Naive switch (w = 1) | rougher joins than the blend (32 vs 26 rad/s²) |
| Ruckig re-planned every cycle | time-optimal for a step (210 vs 230 ms) but trails a moving target (89 ms lag, jerk p99 612) because each plan ends at the target with zero acceleration; float, heavy and its community wheel failed on valid states (3 of 300 cycles on a sine) |
| Tracker with Acceleration 50 kept | +40 ms lag, no gain beyond Acc-50's own smoothing |
| Acceleration 0 (planner off) under the tracker | ripple doubles and far-start jerk rises (`sim/out/sweep_params_nominal.json`: join acc 33.7, peak jerk 1260) |
| PC-side 100 Hz interpolation (E1) instead of board-side (E2) | slightly better train-run match (1.8 vs 2.7) but +5–6 ms lag and its target stops with every PC stall; E2's residual is closed by a fixed delay (owner question 7) |
| Board buffering of the whole chunk (TRAJ APPEND horizon) | would ride through PC stalls, but contradicts PLAN §2.5 "no board-side buffering" and adds splice complexity for no measured gain; one row of look-ahead suffices |

---

## 4. Safety analysis

### 4.1 Which limit lives where

| limit | enforced by | change |
|---|---|---|
| speed ≤ 2840 ticks/s | servo `Goal_Speed` (hardware) **and** tracker V (firmware) | tracker added |
| acceleration | tracker A, stop A_s (firmware); servo `Acceleration 254` backstop (hardware, if the planner is `vc`) | from "servo only, 7.7 rad/s²" to "firmware 30.7, servo backstop 39" |
| jerk | tracker J (firmware) | new |
| position window | servo EEPROM window (hardware); setpoint window check, per-cycle clamp m = 128 (firmware) | unchanged |
| torque / force | `Max_Torque_Limit` 800, claw 150, `Protection_Current` (hardware EEPROM) | unchanged |
| runaway, tracking stop, collision residual, idle torque-off, watchdogs | firmware (spec B §5.5, §7) | unchanged (tracking stop may tighten, §4.4) |
| floor, tower, no-go zones | engine, programs only (Rule §2); teleop and Cloud-Inferenz unguarded against obstacles | unchanged |
| hold / stall / blind cap / non-finite end of a cloud run | engine (`cloud_schedule`) | unchanged |

### 4.2 Stop categories (IEC 60204-1 as a reference, not a certification)

- **Category 0** (power removed at once): TORQUE_OFF, the runaway torque-off, the post-energise abort, the idle
  torque-off. A limp V1 falls under gravity (tower question R7).
- **Category 1** (controlled stop, then power off): the orderly end (glide to the rest pose, then torque off) and
  R7's "ask, then torque off".
- **Category 2** (controlled stop, power kept): the tracker stop (new, TELEOP/SETPOINT), PATH_DECEL (MOVING),
  HOLD_MEASURED (collision relax, tracking stop; low speed only).
- The BOOT key and the on-screen stop are stop-and-hold functions (Category 2). ISO 13850 / IEC 60204-1 allow only
  Categories 0 and 1 for an *emergency* stop (SOURCED via vendor summaries); the product has no emergency stop by
  owner decision (PLAN §2.1), and none of these should be called one. For this arm a Category 0 is arguably the
  worse stop (it drops the arm), so Category 2 for "stop" is right.

### 4.3 The cases asked about

- **Link loss**: the PC stops sending; SETPOINT's target stops at the last row's end and the tracker settles
  there (≤ 28 mrad, 0.34 s); the heartbeat watchdog latches `setpoint_lost` at +1.0 s as specified (M18,
  R18) and the run ends. In TELEOP the stream watchdog (1.0 s) latches likewise; the tracker has already stopped.
- **NaN or malformed chunk**: the schedule ends the run (`'nonfinite'`/`'malformed'`, never clamped, unchanged);
  the bridge sends `mode('hold')` → tracker Category-2 stop. Nothing non-finite reaches the board (the bridge
  refuses it, C4-09; the board refuses a setpoint outside the window).
- **A model that outputs a far jump**: executed, not refused (Q10's spirit kept), within 4.36 rad/s, 30.7 rad/s²,
  1534 rad/s³ — about the fastest 0.1 % of the SO-100 teleop motion. Today's plan would execute it at the
  servo's 4.36 rad/s and 7.7 rad/s² (or unbounded acceleration if the planner is `none`).
- **A student's hand in the way**: no executor detects contact. The executor sets the *impact speed* (the
  demonstrated speed; bounded by V) and nothing else; the pressing force is the servo's torque limit; the pressing
  lasts until a guard acts — spec B's tracking stop ≈ 2 s after contact in simulation, the collision residual only
  in TELEOP by default (O10). This is exactly IDEA-B1: #3 (a servo-response tracking stop, ~100 ms) needs a goal
  that does not race far ahead of the arm in normal operation — the tracker provides that (§2.8: at most 127
  ticks in every simulated normal run against 326 without it), so the threshold can come down; #4 (lower torque caps on j1/j5) bounds the
  force in every mode; #5 (programs in scope). The tracker is not a substitute for any of them.

### 4.4 What needs the owner's Rule §2 sign-off

1. The tracker in TELEOP and SETPOINT (it modifies the pipeline). Unlike the inference envelopes removed under
   Rule §2, it acts on teleop and inference alike, so it *removes* a recording↔inference asymmetry instead of
   creating one.
2. `Acceleration 254` in TELEOP/SETPOINT (amends D-B8: the servo register stops being the primary shaper).
3. The Category-2 tracker stop replacing HOLD_COMMANDED's frozen goal in TELEOP/SETPOINT (stop distances change,
   §2.6).
4. Reversing Q10.
5. Any tightening of the tracking stop or a "leash" that holds the target when the arm falls behind (IDEA-B1 #3).
6. If G-EXEC-V1 confirms the planner lag at 50: moving MOVING (programs) to 254 too (it changes the executed
   program path the tower and floor guards assume, §2.6).

---

## 5. Exact changes to spec B and spec C

### Spec B (proofs, firmware, arm link)

| place | change |
|---|---|
| appendix protocol §3.2, SETPOINT (0x08) | add `v_ff i16[6]` (ticks/s, saturating) and `span_us u32` (0 = no extrapolation; inference = 10⁶/fps): F 16 → F 32. Decide before B18 freezes protocol 1 |
| appendix protocol §5.2 step 5 | per-mode `Acceleration` table: TELEOP/SETPOINT 254 (bench-confirmable), MOVING 50 until G-EXEC-V1 |
| appendix protocol §5.4 TELEOP/SETPOINT bullet | goal = tracker output of the target generator (§1.2); "a far setpoint is executed as is, shaped only by Goal_Speed/Acceleration (owner Q10)" → "executed through the tracker (V, A, J), never refused or clamped in position"; MODE entry initialises the tracker from the held goal; MODE HOLD from TELEOP/SETPOINT = Category-2 tracker stop, then HOLD |
| appendix protocol §5.4 new subsection "Tracker" | the law, the Q8 integers, `div_rha`, `isqrt`, the parameters per arm from `arm_spec.py`, the stop limits; vectors family `tracker/*.json` generated from the Python reference; mutants (drop the jerk clamp; drop the `T_V` term from `Ac`; let `v_t` live past 1.5 periods) must each fail ≥ 1 vector |
| appendix protocol §5.5 | heartbeat watchdog in SETPOINT and the BOOT key in TELEOP/SETPOINT: Category-2 tracker stop instead of HOLD_COMMANDED's frozen goal (latches unchanged); every other latch in those modes as today |
| appendix protocol §7.2 | `E_j`, `N_TRACK` to be re-derived with the tracker (the goal no longer jumps), with B5/VR12 data (IDEA-B1 #3) |
| appendix protocol §9.2 (simulator) | the planner variants `vc`/`none` and the fitted inner loop (`sim/servo.py`); B06's sim must carry both until G-EXEC-V1 decides |
| main spec §1 D-B8 | amended: Goal_Speed 2840 stays a hardware second limit; Acceleration becomes 254 in TELEOP/SETPOINT, the firmware tracker is the shaper |
| B08 (kernel, executor) | + tracker, target generators, stop; tests: the vectors, bit-equality C ↔ Python reference, `TrackerSteps` (0.5 rad: t90 ≤ 250 ms, overshoot 0), `RampNoLag` (|e| ≤ 1 tick at constant v), `ModeEntryNoMotion` |
| B09 (HIL) | + G-EXEC-V1 (§6) |
| B13 / B14 (arm link) | relay sends `v_ff` (EMA 0.5 of reading differences), `span 0`; `ArmLinkClient.setpoint(q, v_ff=None, span_s=0)` (backward compatible default) |
| B17 | "teleop stays Acceleration 50 unless …" → start at 254 + tracker; the lag bench compares against the OMX baseline as planned |
| B02 / B5 (stall smoothness) | bars unchanged; add the tracker's catch-up after a stall (peak acc ≤ A·1.1) |
| §15 IDEA-B1 | note: #3 becomes feasible with a tracked goal |

### Spec C (native app)

| place | change |
|---|---|
| C4-09 `rail.py`, inference branch | "every message's last point is one `setpoint(q)`" → a two-point message gives `setpoint(q = p₀, v_ff = (p₁ − p₀)/(t₁ − t₀), span = t₁ − t₀)`, a one-point message `setpoint(p₀)`; by-name mapping (F-18), non-finite refusal, latches and `_end_inference` unchanged |
| server package (`data_processing/data_converter.py::tensor_array2joint_msgs`, the cloud tick `physical_ai_server.py::_cloud_inference_tick`) | publish `[row_e @ 0, row_{e+1} @ 1/fps]` from `Schedule.queue[e+1]` for the V1 (gate per profile: the OMX keeps 1.5/fps unless the owner opts in, §7) |
| C5-01 / C5 recording | the dataset records the executor configuration (tracker limits, register table, firmware build) beside the D58 stamp; a resume across configurations is refused like D3 (owner question 5) |
| appendix invariants (Rule §2 text for the V1) | "Cloud-Inferenz drives the arm on the same rail and adds nothing" → "… on the same rail and the same board shaper as teleop" |
| C4-09 acceptance | add: a 2-point message yields one SETPOINT with `v_ff`; a far first action reaches the board unclamped (the board shapes it) |

### Owner decisions this changes

| decision | now | recommended |
|---|---|---|
| **Q10** (PLAN §2.4 "a goal far from the last one … executed as is, shaped only by the servos' speed and acceleration registers") | as stated | **overturn**: executed as is through the board's jerk-limited tracker within the demonstrated envelope; never refused, never clamped in position. Reason: the registers at 50 cost 55 ms of lag and their shaping is undocumented (if absent, unbounded); LeRobot does not use them that way |
| PLAN §2.5 "Inference: one action per control tick; no board-side buffering" | as stated | amend: one action per tick plus its successor's slope; nothing buffered beyond one row |
| D-B8 | Goal_Speed 2840 + Acceleration 50 the hardware second limit | Goal_Speed stays; Acceleration 254 (TELEOP/SETPOINT) as backstop; the firmware tracker shapes |
| B17's acceleration rule | teleop stays 50 unless a sign-off | 254 + tracker from the start |
| O9 (blend 0.3/0.7 kept) | kept | **keep** (simulated alternatives are not better) |
| M18 / R18 | SETPOINT holds through gaps; every latch ends the run | **keep** |
| IDEA-C2 D8 (WP-4 its own spec later) | open | this report is that spec's input; for the OMX see §7 |

---

## 6. Hardware gates (G-EXEC-V1) — before it ships

Run on a real V1 with the `bench` firmware (spec B B09), two arms if available, per servo model (STS3215 j1/j4/j5,
STS3250 j2/j3):

| # | test | pass bar |
|---|---|---|
| X1 planner identification | 100 Hz goal ramps at 0.5/1/2/3 rad/s with Acceleration 50, 150, 254, 0; 0.1 and 0.5 rad steps; a re-target mid-motion | the measured lag vs speed matches `vc` (lag ≈ v/2A + inner loop) or `none` within ±10 ms; the model of §2.1 is refitted either way |
| X2 inner loop | `fit_servo.py` on bench data at P 32 | validation rms ≤ 8 ticks; feed the fit into `sim/` and re-run §2.2 |
| X3 replay parity (the dataset PROPOSAL's G-EXEC, V1 form) | 10 teleop episodes through the recommended executor; their action columns replayed as inference rows through the cloud schedule (local stand-in server, real round-trip distribution) | follower inference-vs-teleop rms ≤ 5 mrad per joint (sim 2.7), lag difference ≤ 10 ms |
| X4 discontinuities | first action 0.5 rad away; a 0.1 rad blend step; the first row after a 1 s hold; a +1 rad model jump | encoder-derived peak acceleration ≤ 1.3·A, no overshoot > 10 ticks, no audible knock |
| X5 stops | Category-2 stop from 1, 2, 3 rad/s per joint | distance ≤ 1.3 × simulation (61/173/335 mrad on j2), no swing-back > 10 ticks |
| X6 stalls and link loss | B4, B5 with the tracker | B5's bars; `setpoint_lost` at 1.0 s ± 1 cycle |
| X7 program paths | the three legs of `sim/program_path.py` at Acceleration 50 and 254, fingertip measured (camera tower or encoders + FK) | path deviation recorded; owner decides MOVING's register (§4.4 item 6) |
| X8 noise and heat | 30 min teleop at Acc 254 vs 50: microphone at 30 cm, servo temperature | ≤ 3 dB(A) above Acc 50 at equal speeds; temperature rise within the servo's rating |
| X9 CPU | `max_cycle_us` with the tracker | ≤ 2 ms per cycle on the HAT |

Only hardware can tell: the real planner (X1), the inner loop under the V1's inertia and gravity (X2), backlash
and the dead zone at the tracker's small signals, noise and heat at higher accelerations, real contact forces,
and whether the SO-100 envelope fits the V1's students (re-derive A and J from the first V1 recordings).

---

## 7. Today's OMX app

Not worth a WP-4 before the native app unless an OMX rig shows the staircase. The OMX follower runs a 50 ms
time-based profile behind the JTC (REVIEW-CRITIC Blocker 1): a fixed span per goal, not the V1's speed-dependent
can-stop lag (PLAUSIBLE; this study did not simulate the OMX), so the V1's largest finding (§2.3 item 1) does not
carry over; what remains is train = run (today's 1.5/fps ramp restarted per tick vs teleop's direct command,
REVIEW-CRITIC's 23–43 vs 0.3–3.7 mrad), which the dataset PROPOSAL's G-EXEC can price on a rig. If the owner wants
it, the two-point rail message of §1.3 is the whole change — the JTC already interpolates linearly between points
at its 100 Hz update (CONFIRMED by the critic for JTC 4.36/4.39), so it becomes forward interpolation between rows
— and it lands in the server package anyway for the native app; gate it per profile with WP-4's `ramp` rollback.
It is a Rule §2-adjacent change to Cloud-Inferenz's motion (ask-first), and the OMX is retired later.

---

## 8. Open questions for the owner (each with a recommendation)

1. **Overturn Q10 and adopt the board tracker in TELEOP/SETPOINT?** Recommend **yes** (§2.3).
2. **Servo `Acceleration` 254 in TELEOP/SETPOINT now; MOVING after G-EXEC-V1?** Recommend **yes**; and treat the
   program-path deviation at 50 (up to ~19 mm if the planner is `vc`) as a tower-guard question to measure first.
3. **Tracker limits = the demonstrated envelope** (4.36 rad/s, 30.7 rad/s², 1534 rad/s³, one set for all joints,
   re-derived per joint from the first V1 recordings)? Recommend **yes**; a lower teacher-selectable set via the
   tighten-only CONFIG is cheap if wanted.
4. **Category-2 tracker stop with the servo-ceiling stop limits** for every TELEOP/SETPOINT stop? Recommend **yes**.
5. **Stamp the executor configuration into each dataset and refuse a resume across configurations** (D3/D58
   pattern)? Recommend **yes**.
6. **Tighten the tracking stop / add a leash (IDEA-B1 #3) once B5 data exist?** Recommend **evaluate with the
   bench data**; it is the only fast answer to a hand in the way during inference while O10 keeps the collision
   stop off there.
7. **Delay inference targets by the teleop relay's measured latency** (closes the last ~1.5 mrad of the
   train-run mismatch)? Recommend **yes, after B17 measures it**, as a compiled constant.
8. **OMX WP-4 before the native app?** Recommend **no** unless an OMX rig check shows staircase motion.
9. **A lower speed cap for inference than for teleop?** Recommend **no**: it would reintroduce a train↔run
   asymmetry; bound both by the same envelope.

---

## 9. Sources

Code (CONFIRMED, read in this checkout or in `ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2`, LeRobot
0.5.1): `inference/cloud_schedule.py::Schedule`; `inference/chunk_engine.py::validate_model_dir`, `ChunkEngine`;
`data_processing/data_converter.py::set_action_duration_from_fps`; `workflow/trajectory_builder.py`;
`docker/open_manipulator/feetech_arm_node.py` (`LOOP_HZ`, `WRITE_ACCELERATION`, `GOAL_SPEED_CAP_STEPS`,
`interpolate_trajectory`, `_write_targets`); `feetech_bus.py` (register map); LeRobot `scripts/lerobot_record.py::
record_loop`, `policies/rtc/action_interpolator.py::ActionInterpolator`, `policies/rtc/action_queue.py`,
`policies/rtc/modeling_rtc.py`, `async_inference/configs.py::AGGREGATE_FUNCTIONS`, `async_inference/robot_client.py::
control_loop_action`, `policies/act/modeling_act.py::ACTTemporalEnsembler`, `motors/feetech/feetech.py::
configure_motors`, `motors/feetech/tables.py`, `robots/so_follower/so_follower.py::configure`, `send_action`.

Papers and documents (SOURCED):
- Zhao, Kumar, Levine, Finn, "Learning Fine-Grained Bimanual Manipulation with Low-Cost Hardware" (ACT/ALOHA),
  RSS 2023, arXiv 2304.13705 — 50 Hz teleop and recording; temporal ensembling wᵢ = exp(−m·i), +3.3 % success; the
  5 Hz study interpolated in joint space and sent at 50 Hz.
- ALOHA follower configuration: `github.com/tonyzhaozh/aloha`, `config/puppet_modes_left.yaml` (profile 0).
- Black, Galliker, Levine, "Real-Time Execution of Action Chunking Flow Policies", NeurIPS 2025, arXiv 2506.07339 —
  RTC; flow/diffusion only; TE oscillations; BID 2.3× latency.
- Black, Ren, Equi, Levine, "Training-Time Action Conditioning for Efficient Real-Time Chunking", arXiv 2512.05964.
- Liu et al., "Bidirectional Decoding: Improving Action Chunking via Guided Test-Time Sampling", ICLR 2025,
  arXiv 2408.17355.
- Black et al., "π0: A Vision-Language-Action Flow Model for General Robot Control", arXiv 2410.24164 — H = 50,
  re-inference every 25 actions at 50 Hz; temporal ensembling hurt performance.
- Chi et al., "Diffusion Policy", RSS 2023, arXiv 2303.04137 — 10 Hz commands linearly interpolated to the UR5's
  125 Hz input.
- Berscheid, Kröger, "Jerk-limited Real-time Trajectory Generation with Arbitrary Target States" (Ruckig), RSS 2021,
  arXiv 2105.04830.
- Waveshare, "ST Servo – Memory Table Explanation" (Acceleration 8.7°/s² per unit, 0 = maximum; speed 0 = maximum).
- IEC 60204-1 stop categories and the ISO 13850 emergency-stop restriction, via vendor summaries (Lenze, Kollmorgen,
  Schneider); ISO/TS 15066 (now ISO 10218-2:2025 Annex M) quasi-static hand/finger limit 140 N, via a vendor note —
  references only, no certification claim.

Data (Hugging Face, public `lerobot/` only): `svla_so100_pickplace@v3.0`, `svla_so100_stacking@v3.0` (data files
only), `act_aloha_sim_transfer_cube_human@27aff44a`, `aloha_sim_transfer_cube_human@6a43d500`.

---

## 10. Commands (exact; `PY` = a Python 3.13 venv with numpy 2.2.6, scipy, pyarrow, ruckig; `S` = scratch)

```bash
# data (public lerobot datasets, data parquet only)
curl -sL -o $S/data/svla_so100_pickplace/data.parquet \
  https://huggingface.co/datasets/lerobot/svla_so100_pickplace/resolve/v3.0/data/chunk-000/file-000.parquet
# (same for svla_so100_stacking)
# real ACT chunks, in the released server image (CPU, LeRobot 0.5.1), HF cache in scratch
docker run --rm --platform linux/arm64 -v "$PWD":/w:ro -v $S/act_out:/out -v $S/hfcache:/root/.cache/huggingface \
  -e HF_HUB_DISABLE_TELEMETRY=1 --entrypoint /bin/bash ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2 \
  -c 'python3 /w/docs/plans/2026-12-02-smooth-motion/sim/act_chunks.py /out/act_chunks.npz'
cd docs/plans/2026-12-02-smooth-motion/sim
$PY -I fit_servo.py $S/data/svla_so100_pickplace/data.parquet out/fit_servo_so100_pickplace.json
$PY -I demo_envelope.py $S/data/svla_so100_pickplace/data.parquet $S/data/svla_so100_stacking/data.parquet > out/demo_envelope.json
bash run_all.sh $PY $S/data/svla_so100_pickplace/data.parquet $S/act_out/act_chunks.npz      # 5 servo variants
$PY -I summarize.py out/compare_nominal_vc.json > out/tables_nominal_vc.md
$PY -I cross_variant.py out/compare_{nominal_vc,so100_vc,stiff_vc,weak_vc,nominal_none}.json > out/tables_cross_variant.md
$PY -I sweep_params.py $S/data/svla_so100_pickplace/data.parquet $S/act_out/act_chunks.npz out/sweep_params_nominal.json
$PY -I sweep_vff.py $S/data/svla_so100_pickplace/data.parquet out/sweep_vff.json
$PY -I stop_tests.py out/stop_tests.json
$PY -I fault_cases.py $S/data/svla_so100_pickplace/data.parquet out/fault_cases.json
$PY -I program_path.py out/program_path.json
$PY -I step_reference.py out/step_reference.json
cc -O2 -std=c11 -Wall -Wextra -shared -fPIC -o $S/libbptrack.so c/bp_track.c && $PY -I c/check_c_port.py $S/libbptrack.so out/c_port_check.json
# reproducibility
for r in rerun1 rerun2; do $PY -I run_compare.py $S/data/svla_so100_pickplace/data.parquet $S/act_out/act_chunks.npz \
  out/compare_nominal_vc_$r.json --servo nominal --planner vc --seed 7; done
$PY -I run_compare.py $S/data/svla_so100_pickplace/data.parquet $S/act_out/act_chunks.npz out/compare_nominal_vc_seed8.json --servo nominal --planner vc --seed 8
$PY -I run_compare.py $S/data/svla_so100_stacking/data.parquet $S/act_out/act_chunks.npz out/compare_nominal_vc_stacking.json \
  --servo nominal --planner vc --seed 7 --scenarios normal,far-start
$PY -I repro_check.py out/compare_nominal_vc_rerun1.json out/compare_nominal_vc_rerun2.json   # 27 926 fields, 0 different
$PY -I repro_check.py out/compare_nominal_vc.json out/compare_nominal_vc_rerun1.json         # 26 362 common, 0 different
$PY -I cross_variant.py out/compare_nominal_vc{,_rerun1,_rerun2,_seed8,_stacking}.json > out/tables_repro.md
# the ACT chunks (8 MB) stay in scratch: regenerate them with the docker command above
```

Scratch artefacts (not in the repository; regenerable with the commands above):
`/private/tmp/claude-501/-Users-svenborodun-Desktop-eduboticscode-Testre/1b35773c-86bf-4bdf-b0cc-737fdf101a3a/scratchpad/motion-research/`
— `venv/` (Python 3.13.13, numpy 2.2.6, scipy 1.18.1, pyarrow 26.0.1, ruckig 0.19.4, pypdf), `data/` (the two SO-100
data files), `act_out/act_chunks.npz` (8 MB, the ACT chunks), `lerobot051/` (the LeRobot 0.5.1 sources read for
§2.0, extracted from the image), `hfcache/` (the public model and dataset), `libbptrack.so` (the host build of the C
port). `sim/out/` holds 8.4 MB of raw JSON; the main session may prefer to commit only the tables and the
`repro_*`, `fit_*`, `stop_*`, `fault_*`, `program_*`, `step_*`, `c_port_*`, `sweep_*` and `demo_*` files.
