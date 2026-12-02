# How the native V1 app should move the arm — research report (revision 2)

2026-12-02 · worktree `motion-research` (origin/main `f7e46ebd`) · not committed (the main session reviews and commits)
· scripts and small outputs under `sim/` (commands in §11); raw JSON over 200 KB stays in scratch, regenerable.

Labels: **CONFIRMED** = I ran it or read the exact source (file and symbol named); **SOURCED** = a paper or
document I read, cited; **PLAUSIBLE** = argued, not proven. Every simulation number is CONFIRMED *as a
simulation result*; whether the real V1 does the same is what the hardware gates of §6 decide. Every headline
number is given under **both** servo-planner models the data cannot tell apart, as "`vc` / `none`" (§2.4).

## Revision 2 — what changed and why

An independent critic reviewed revision 1 (`REVIEW-CRITIC.md`: one blocker, eight majors, seven minors). I re-ran
every finding with probes of my own (§9 lists each one, the probe and the verdict). All are confirmed; two numbers
in the critic's B1 fix I refined with evidence (table below). What changed:

1. **The recommendation.** Revision 1 recommended the board tracker (E2) and `Acceleration` 254 now. Revision 2
   recommends, now and with no Rule §2 change, **board-side forward interpolation of each inference row (E0's
   generator) at today's registers**, and makes the servo-planner test **X1 a precondition** of everything else:
   `Acceleration` 254 and the tracker follow X1 by a stated rule (§0). Why: E0 matches or beats E2 on lag, fingertip
   error and train = run in every condition (M3, confirmed); the tracker's value is a *bound* (chunk joins, far
   starts, impact speed), which is decisive only if the servo itself bounds nothing — and that is exactly what X1
   measures (M1, confirmed).
2. **B1 (blocker): the stale-stream law.** When a stream stops, the tracker now brakes in place (target = its own
   position, re-read every cycle, `v_t = 0`): no swing-back in any case (§2.5). Revision 1's frozen target swung back
   by up to 241 mrad.
3. **M2: the spec text is the simulated code** (`sim/pipelines2.py`): µs arrival stamps taken by the link task, an
   explicit `v_t` cut-off, a 10 ms grace (§1.2).
4. **M4: the new fields are validated** (five rules, fuzzed with 200 000 frames and 2 000 closed-loop sequences, §1.3,
   §2.8). **M5: per-joint limits** (joint 1: 12.9 instead of 30.7 rad/s², §1.4). **m2: a band-edge constraint that
   holds under a full acceleration reversal** (the first version did not; found by the fuzz, §2.8).
5. **M6: stops per source** — deliberate stops stay HOLD_COMMANDED (shortest in both models); the tracker brake only
   for a stale stream (§1.6, §2.6).
6. **M7: program legs measured against the camera tower** with the guard's own margin function, on today's driver
   (§2.7). **M8, m1–m7** folded (§1.7, §1.10, §5, §9).
7. **§5, §6, §8 rewritten**: the spec changes split into "now", "with the tracker" and "after X1"; three new
   hardware gates (X10 backlash, X11 collision refit, X12 leader noise), X1 a precondition, new pass bars for X4, X6
   and X7 (X7 on today's product); every owner question revised with the critic's position beside mine.

**Refined, not adopted as written** (the critic's direction kept; the number changed on evidence):

| finding | as written | revision 2 | evidence |
|---|---|---|---|
| B1 fix, TELEOP | "older than 15 ms → brake in place" | extrapolate `q + v_ff·age` for up to 30 ms, then brake in place | under Windows-like relay timing (2 ms jitter, 2 % lost frames) the 15 ms rule brakes on 2.8 % of all cycles: teleop lag 64 → 86 ms, fingertip 16.3 → 21.8 mm; 30 ms extrapolation: 60 ms, 15.3 mm, no brake cycle, stall swing-back ≤ 1.5 mrad (`sim/out/tables_tele_rule.md`) |
| B1 fix, SETPOINT | "age reaches `span` → brake" | brake after `span` + 10 ms; target and `v_t` extrapolated through the grace | without the grace: 92 brake cycles per run at normal timing, lag 56 → 86 ms, train = run 2.3 → 15.4 mrad (`E2-g0`, `sim/out/tables_compare2.md`) |
| M7 "the risk is larger than stated" | fingertip deviation up to 38 mm at tempo 2 | deviation confirmed (swept boxes up to 24 mm nominal, 30 mm with heavier joints) — but at the guard's binding points it costs at most 1.4 / 2.6 mm of margin; the urgency is a measurement, not a stop (§2.7) | `sim/out/tables_program_path2.md` |
| m3 (leader noise) | — (finding only) | keep `v_ff` = EMA 0.5 until X12 measures the real leader noise | EMA 0.25 halves the jitter at rest under 2-tick noise but costs 1.5 mrad of train = run (§2.9) |

## State of work

Complete. Resume points: `sim/run_all2.sh` (the revision-2 comparison, 10 runs), `sim/summarize2.py` (tables),
the probes listed in §11. Revision 1's scripts (`pipelines.py`, `tracker.py`, `run_compare.py`, …) are kept
unchanged for reproducibility of its numbers.

---

## 0. The answer

The single largest unknown is the servo's own planner behind the `Acceleration` register (X1). Under the model
that fits the SO-100 data best physically (`vc`: the servo trails a stream of goals by about v/2A so it can always
stop at the newest one), `Acceleration` 50 costs ~40 ms of lag; under the model that fits it just as well
numerically (`none`: no planner), the register does nothing at all — and then nothing in spec C bounds a chunk join
or a far first action. Every recommendation below is therefore conditional on X1, and every number is given for both.

**The recommendation, in order:**

1. **Now, no Rule §2 change:** the inference rail message carries the next row; SETPOINT carries `v_ff` and `span`
   (validated, §1.3); the board interpolates each row forward to the next from the frame's µs arrival stamp (**E0**'s
   generator, §1.2). TELEOP stays direct; the registers stay as spec B/C wrote them (`Acceleration` 50). Q10 holds
   (a far setpoint is still executed as is). Effect against spec C as written: lag 117 / 67 → 91 / 46 ms, fingertip
   27.1 / 15.7 → 21.5 / 10.7 mm, train = run 5.6 / 4.6 → 2.3 / 2.2 mrad.
2. **Before anything else is decided: X1 (planner) and X8 (noise and heat) on a real V1**, and in the same bench
   session **X7 on today's product** (program legs next to the camera tower, §2.7).
3. **If X1 finds a `vc`-like planner and X8 passes:** `Acceleration` 254 in TELEOP and SETPOINT (amends D-B8;
   sign-off): lag 54 ms, fingertip 12.6 mm. Joins and far starts are then shaped by the servo itself (24 and
   38 rad/s²), and an unexpected 0.1 rad of travel reaches 2.8 rad/s on joint 1 (1.2 at `Acceleration` 50). The owner then
   chooses whether to add the **tracker as a bound** (E2: +2 ms on smooth input, +8 ms on real ACT chunks; join
   acceleration 24 → 15 rad/s², far start 38 → 24 rad/s², joint-1 impact speed 2.8 → 1.6 rad/s), against its two
   costs found in this revision: a noisy leader degrades its train = run (X12, §2.9) and its sharper teleop reversals
   raise what the collision residual sees (X11). My weighting: on, if X12 finds the leader quiet (≤ 1 tick) and X11
   refits cleanly; off otherwise.
4. **If X1 finds no planner (`none`-like):** the register shapes nothing (50 = 254), joins reach 35 rad/s² and a far
   first action 66 rad/s² and 4 057 rad/s³: **turn the tracker on** (13 and 37 rad/s², 1 319 rad/s³). The tracker is
   built and verified now (revision-2 law, C port bit-equal, vectors), behind one compiled switch for TELEOP and
   SETPOINT together, so this step is a configuration, not a development.
5. **Stops:** the BOOT key, the heartbeat watchdog and MODE HOLD stay HOLD_COMMANDED (with the mode's register): the
   shortest stop in both models. The tracker's brake-in-place serves only a stale stream. A dataset should not be
   resumed across executor configurations; the stamp can wait until a V1 dataset can exist (R6).

**Headline numbers** (nominal V1 servo model; medians over 6 SO-100 episodes, real ACT chunks for the joins and far
starts; "`vc` / `none`"):

| pipeline | lag ms | fingertip rms mm | train = run rms mrad | ACT join acc max rad/s² | far first action: acc rad/s² / jerk rad/s³ |
|---|---|---|---|---|---|
| **C**: spec C as written (one setpoint per 30 Hz row, Acc 50) | 117 / 67 | 27.1 / 15.7 | 5.6 / 4.6 | 7.6 / 52.8 | 7.9 / 66.1 · 274 / 4 057 |
| LR: LeRobot's way (one setpoint per row, Acc 254) | 80 / 68 | 18.5 / 15.7 | 5.8 / 4.6 | 30.0 / 50.2 | 38.0 / 66.0 · 1 339 / 3 987 |
| **E0-50**: + board interpolation, Acc 50 (step 1) | 91 / 46 | 21.5 / 10.7 | 2.3 / 2.2 | 7.7 / 35.0 | 7.9 / 66.1 · 278 / 4 057 |
| **E0**: + Acc 254 (step 3) | 54 / 46 | 12.6 / 10.7 | 2.3 / 2.2 | 23.8 / 35.0 | 38.0 / 66.1 · 1 337 / 4 057 |
| **E2**: + the tracker (steps 3–4) | 56 / 48 | 13.2 / 11.1 | 2.3 / 2.4 | 14.9 / 13.2 | 24.4 / 36.5 · 560 / 1 319 |
| lin100: PC-side 100 Hz interpolation, Acc 254 | 60 / 52 | 14.1 / 12.1 | 1.2 / 1.2 | 26.2 / 55.8 | 38.0 / 66.1 · 1 337 / 4 057 |

Under `none` the `Acceleration` register has nothing to act on, so E0-50 = E0 and C ≈ LR there. The ranking of lag
and fingertip error (E0 ≤ E2 < lin100 < LR ≤ C) holds in every condition simulated (Windows-like timing, 2-tick
leader noise, heavier joints 2 and 3, a third dataset; §2.2), and so does "E0 matches or beats E2 on train = run".

---

## 1. The recommended design

### 1.1 Where each piece runs

```
ENGINE (PC, Python)                              ARM LINK (PC, own process)       BOARD (HAT, ESP32, 100 Hz, integer)
Cloud-Inferenz schedule (unchanged)              teleop relay, 100 Hz:            link task: CRC ok → stamp arrival_us
  adopt / blend 0.3·old+0.7·new / align by obs_e   leader read → map → record      → validate (§1.3) → newest frame
  hold / stall / blind cap / end rules             (unclamped) → clamp →          per cycle, per joint (§1.2):
30 Hz tick pops row e; Schedule.next_row()         SETPOINT{q, v_ff = EMA 0.5,      target generator
  → rail msg [row_e @0, row_e+1 @1/fps]                     span 0}                  TELEOP:   q (+ v_ff·age ≤ 30 ms*)
     (one point if e+1 not queued)               inference bridge (spec C C4-09):    SETPOINT: q + v_ff·min(age, span)
Roboter Studio → TRAJ (unchanged)                  2-point msg → SETPOINT{q_e,      → [TRACKER*: TRACK / BRAKE]
                                                     v_ff = slope, span = 1/fps}  → clamp into the window W_j
                                                                                   → SYNC_WRITE Acc (per-mode table),
                                                                                     goal, Goal_Time 0, Goal_Speed 2840
                                                                                   MOVING (TRAJ): unchanged
SERVO (Feetech STS3215/STS3250): own planner (Acceleration register) + position loop (P 32, D 32, I 0)
* only while the compiled switch BP_TRACKER is on (TELEOP and SETPOINT together; default decided by X1/X4, §0)
```

### 1.2 The board's target generator (spec text = `sim/pipelines2.py::run`, REVIEW-CRITIC M2)

- **Stamping.** The board's link task (its USB receive path) stamps every frame with `arrival_us` (the board's
  monotonic µs clock) the moment its CRC checks; a frame is validated (§1.3) and then becomes *the newest frame* (a frame never replaces one that
  arrived later). The generator runs once per cycle after the sync read (≈ cycle start + 1.5 ms) and computes
  `age = now_us − arrival_us` of the newest frame, in µs, integer.
- **SETPOINT, a row** (`span_us > 0`):
  - without the tracker (E0): `goal = round(q + v_ff · min(age, span) / 10⁶)`: forward interpolation to the next
    row, frozen there if the next frame is late;
  - with the tracker (E2): while `age ≤ span + G` (G = 10 000 µs): target `q + v_ff · age / 10⁶`, `v_t = v_ff`,
    law TRACK; afterwards law BRAKE (the stream is stale). The grace is load-bearing: rows arrive with the
    engine's tick jitter; without it E2 brakes 92 times per run and its lag rises 56 → 86 ms (`E2-g0`).
- **SETPOINT, a rest frame** (`span_us = 0`, `v_ff = 0`: the cloud tick had no next row): E0: `goal = q`; E2: target
  `q`, `v_t = 0`, TRACK, until the joint passes `q` while moving (the error changes sign while |v| > ¼ tick/cycle);
  from then on BRAKE, latched until the next frame — it never returns to `q`.
- **TELEOP** (`span_us = 0`): E0: `goal = q` (spec B as written). E2: while `age ≤ H_TELE` (30 000 µs): target
  `q + v_ff · age / 10⁶`, `v_t = v_ff`, TRACK; afterwards BRAKE. (A 15 ms limit brakes on every late relay frame
  under Windows-like timing; §2.5.)
- **BRAKE** (REVIEW-CRITIC B1, m1): every cycle the target is the tracker's own position *of that cycle* and
  `v_t = 0`, at the stop limits `A_s`, `J_s`: the joint decelerates to rest and stays there. It never goes back to an
  earlier target. A new valid frame returns the joint to TRACK.
- **Clamp.** The target is clamped into the joint's window `W_j` (the EEPROM window ∩ the per-cycle clamp band
  [128, 3967]) before the tracker; without the tracker the goal is. The per-cycle command clamp (m = 128) stays.

### 1.3 Validating the new fields (REVIEW-CRITIC M4; `sim/setpoint_validate.py`)

SETPOINT (0x08) gains `v_ff i16[6]` (ticks/s) and `span_us u32`. On arrival, before the frame replaces the current
one, the board refuses it — exactly like today's window refusal of `q` (dropped, counted, `setpoint_refused`, the
previous frame stays) — on the first rule that fails:

| rule | condition (per joint j) |
|---|---|
| R0 | `q_j ∈ W_j` (today's check) |
| R1 | `|v_ff_j| ≤ V_j`, the joint's speed limit (§1.4; ≤ `Goal_Speed` 2840) |
| R2 | `span_us = 0` or `5 000 ≤ span_us ≤ 100 000` (30 fps: 33 333) |
| R3 | SETPOINT mode: `span_us = 0 ⇒ v_ff = 0` (a rest frame carries no velocity); TELEOP mode: `span_us = 0` |
| R4 | `q_j·10⁶ + v_ff_j·S ∈ [lo_j·10⁶, hi_j·10⁶]`, exact in integers, `S` = the longest the generator extrapolates the frame: `span + G` (SETPOINT row) or `H_TELE` (TELEOP) |

Fuzzed (200 000 frames, both modes, edge values included) and run closed loop (2 000 sequences of 60 frames, half of
them the most aggressive legal frame toward an edge, frames late or missing): **no accepted frame's target ever
leaves `W_j`** (exact check over every age), **no written goal leaves `W_j`**, the goal never steps more than
⌈V_j·h⌉ + 1 ticks per cycle (max 23 of the 24 allowed). The critic's case (`v_ff` at the i16 maximum, a fixed `q`)
is refused by R1; unvalidated, it drives the target to the band edge (tick 3967 on joint 1, whose window ends at 3072).
48 representative vectors (frame, mode, verdict, rule) are in `sim/out/setpoint_validate.json` for B08's tests.

### 1.4 The tracker (behind `BP_TRACKER`; `sim/tracker2.py::TrackerI2`, C port `sim/c/bp_track2.c`)

Per joint; `p`, `v`, `a` in Q8 ticks per cycle^k; integer only:

```
p      = clamp(p + v, lo_j, hi_j)        if clamped against v: v = a = 0        (anti-windup)
goal   = round_half_away(p / 256)                                             (written this cycle)
TRACK: e = p_t − p ;  w = min( isqrt(Ac² + 2|e|·A) − Ac , |e| / n_lin )
       v_des = clamp(v_t + sign(e)·w, −V, V)
       v_des = clamp(v_des, −edge(p − lo_j), edge(hi_j − p))                  (band-edge constraint, m2)
BRAKE: v_des = 0, limits A_s, J_s                                             (target = own position, every cycle)
a_des  = clamp(round((v_des − v) / n_v), −A, A) ;  a = clamp(a_des, a − J, a + J) ;  v = clamp(v + a, −V, V)
Ac = A²/(2J) + A·n_v     edge(d) = isqrt(Ae² + 2d·A) − Ae,  Ae = A²/J + A·n_v  (a full acceleration reversal)
```

The edge constraint of my first revision-2 draft used `Ac`; the closed-loop fuzz found it does not hold when the
tracker is accelerating toward the edge as a far frame arrives (the anti-windup then stops the goal abruptly: a
second difference of 7 ticks/cycle², 107 rad/s², the critic's m2 again). With `Ae` the fuzz finds no clamp event:
the largest goal second difference is 4 ticks/cycle² (the stop limit plus rounding).

**Limits per joint** (REVIEW-CRITIC M5; `sim/envelope_per_joint.py`, `sim/out/envelope_per_joint.json`): the
p99.9 of the teleoperated leader over three SO-100 datasets (pick-place, stacking, sorting) × 1.25, rounded up to an
exact Q8 integer; V capped at `Goal_Speed` 2840.

| joint | V rad/s | A rad/s² | J rad/s³ | demonstrated p99.9 (v / a / j) |
|---|---|---|---|---|
| 1 (base) | 2.60 | 12.9 | 527 | 2.08 / 10.4 / 418 |
| 2 (shoulder) | 3.47 | 36.4 | 1 216 | 2.77 / 29.1 / 972 |
| 3 (elbow) | 2.57 | 20.3 | 677 | 2.05 / 16.2 / 537 |
| 4 (wrist) | 1.70 | 24.2 | 1 073 | 1.36 / 19.4 / 857 |
| 5 (roll) | 1.58 | 28.5 | 1 576 | 1.26 / 22.7 / 1 256 |
| claw | 4.36 | 23.0 | 920 | not in the SO-100 arm columns: a fixed set |
| stop (all) | — | 39.0 (`A_s`) | 3 068 (`J_s`) | the servo's own ceiling at `Acceleration` 254 |

These are re-derived from the first V1 recordings (§6 X3). T_V = 20 ms, T_LIN = 80 ms (n_v = 2, n_lin = 8).
`isqrt32_ok` proves at render time that every radicand stays below 2³¹ for the arm's limits and band (REVIEW-CRITIC
m5: true while Aq ≤ ~768; the per-joint maximum is 608, the stop limit 650); `arm_spec.py`'s renderer asserts it.
The C port equals the Python reference bit for bit over 360 000 joint-cycles (4 limit sets, per-joint ones included,
5 adversarial streams, random BRAKE cycles; `sim/out/c_port2_check.json`), 168 ns per 6-joint cycle on the host.

**What the tracker is and is not** (REVIEW-CRITIC m4): it is a bound, not a general smoother. In ordinary motion it
*raises* the peak acceleration (perfect policy: E2 29.8 / 26.3 vs E0 23.7 / 25.4 vs lin100 25.0 / 27.1 rad/s²) —
PLAUSIBLY because it removes the servo's lag and with it some of the servo's rounding of corners. Its gains are at
discontinuities: chunk joins, far starts, model jumps, impact speed.

### 1.5 Registers

`Goal_Speed` 2840 and `Goal_Time` 0 as today. `Acceleration` per mode: 50 in every mode until X1 and X8 are in
(spec B/C as written); then 254 in TELEOP and SETPOINT if X1 finds a planner that bounds acceleration and X8 passes
(D-B8 amendment, sign-off). Under `none` the register is irrelevant and stays 50. MOVING keeps 50 until X7 (§2.7).
LeRobot runs its SO followers at 254 (CONFIRMED: `lerobot/motors/feetech/feetech.py::configure_motors`), ALOHA its
Dynamixel followers with the profile off (SOURCED: `tonyzhaozh/aloha` `config/puppet_modes_left.yaml`).

### 1.6 Stops, per source (REVIEW-CRITIC M6; §2.6)

| source | stop | why |
|---|---|---|
| BOOT key | HOLD_COMMANDED (the last goal, the mode's register) | the shortest stop in both models: from 2 rad/s 106 / 60 mrad at Acc 254 (tracker brake 175 / 129) |
| heartbeat watchdog (1.0 s, PC gone) | HOLD_COMMANDED; latch as specified | by then the stale-stream rule has already stopped the arm (30 ms / span + 10 ms after the last frame) |
| MODE HOLD (the PC asks: on-screen stop, run end) | HOLD_COMMANDED | the student asked for a stop: shortest wins |
| stale stream (TELEOP older than 30 ms, SETPOINT older than span + 10 ms; link loss) | tracker on: BRAKE (no return); tracker off: the frozen goal (E0: the row's end) | a glitch may resume: brake without a return; never jump back |
| collision relax, tracking stop | HOLD_MEASURED, unchanged | they fire at near-zero speed, where it is safe (§2.6) |

Under `none` the frozen goal stops hardest (64 rad/s², 2 004 rad/s³ from 4 rad/s, 5 mrad swing-back) — the inner
loop's own stop, as in every LeRobot follower. If X1 finds `none` and the owner wants a softer deliberate stop, the
tracker brake is the alternative (43 rad/s², 879 rad/s³) at 2.3× the distance (280 vs 121 mrad): a trade-off for
the owner (§8 Q4).

### 1.7 Engine and arm link

- **Chunk joining and alignment: unchanged.** `inference/cloud_schedule.py::Schedule` already indexes rows by the
  observation's step, drops rows in the past, blends overlaps 0.3·old + 0.7·new (= LeRobot's `weighted_average`),
  and adopts during a hold only a chunk observed after it began. Owner decision O9 stands.
- **The rail message carries the next row,** read through a method of the schedule (REVIEW-CRITIC M8d): a new
  `Schedule.next_row()` returns the row that the next tick will execute, or `None` (simulated as
  `sim/pipelines2.py::ScheduleNR.next_row`); the cloud tick never reads `queue`. The tick publishes `[row_e @ 0,
  row_{e+1} @ 1/fps]` when it exists, else `[row_e @ 0]`; the bridge maps a 2-point message to `setpoint(q = p₀,
  v_ff = (p₁ − p₀)/(t₁ − t₀), span = t₁ − t₀)` and a 1-point message to `setpoint(p₀)` (a rest frame).
- **The teleop relay sends its velocity** only when the tracker is on: `v_ff = 0.5·v_ff + 0.5·(q − q_prev)/Δt`
  (ticks/s) per 10 ms read, `span = 0`. With the tracker off TELEOP needs no `v_ff` (send 0).
- **Programs** (`traj`, MOVING): unchanged.

### 1.8 What the student sees

| event | E0 (tracker off) | E2 (tracker on) | evidence |
|---|---|---|---|
| run start, first action 0.5 rad away | the servo's own shaping: 38.0 / 66.1 rad/s² (`vc` / `none`) | the tracker's: 24.4 / 36.5 rad/s² | §2.2 |
| chunk adoption | join acc max 23.8 / 35.0 rad/s² | 14.9 / 13.2 | §2.2 |
| empty queue / hold (M18) | freezes at the last row's end; resumes on the next chunk | brakes in place at span + 10 ms; resumes through the tracker | §2.5 |
| stream ends, link dead | stops at the row's end: travel ≤ 145 / 111 mrad, no swing-back | brakes in place: travel ≤ 230 / 197 mrad, no swing-back | §2.5 |
| model jumps 0.1 rad on joint 1 | reaches 2.8 rad/s at Acc 254 (1.2 at Acc 50; `none`: the motor's limit) | 1.6 rad/s | §4.3 |
| BOOT key from 2 rad/s | HOLD_COMMANDED: 106 / 60 mrad at Acc 254 (315 / 60 at Acc 50) | the same | §2.6 |

### 1.9 Train = run

The owner's rule for observations (LeRobot's newest-at-instant rule, 2.41.6) has an execution twin: the follower
should answer an inference action as it answered the leader during the recording. LeRobot gets this by construction
(one loop, one `Goal_Position` write per frame for teleop and policy alike, CONFIRMED:
`lerobot/scripts/lerobot_record.py::record_loop`). Measured as "follower under inference minus follower under teleop
of the same demonstration" (`run_compare.py::consistency`; each inference pipeline against the teleop pipeline that
runs the same board and servo path): spec C 5.6 / 4.6 mrad rms, E0 and E2 2.3 / 2.2–2.4, PC-side interpolation
through the relay (lin100) 1.2 / 1.2. lin100's 1.2 is the floor that 30 Hz rows standing in for a 100 Hz leader
leave; it rides the relay exactly like teleop does and shares teleop's lag (60 vs E0's 54 ms). E0's extra ~1 mrad is
the board path's different timing — being faster than the recording is itself a train = run difference. **No fixed
delay closes the gap** (REVIEW-CRITIC M3, confirmed: E2 + 8 ms reaches 1.8 at +8 ms of lag): it removes only the
timing part. Every interpolating design halves spec C's mismatch or better; lin100 is the best on train = run and is
not the recommended one because its target stops with every PC stall and it is the slowest of them (§3). Whether
1–2 mrad matter to a policy is unknown; X3 measures it on hardware.

### 1.10 On-board teleop (O8, appendix protocol §5.6; REVIEW-CRITIC M8b)

With `BP_FEATURE_ONBOARD_TELEOP` (MODE 3, TELEOP_ONBOARD) the board reads the leader (ids 11–16) in the same cycle
after the follower, and the goal is the mapped leader tick (per-joint `offset, sign, ratio_q16`; the claw by its
table); the STATE extension carries `leader_pos` and `action_tick` (the dataset's action) with the same `board_us`.
There is no relay and no stale stream: the target is one cycle old at most. E0: unchanged (goal = mapped leader).
E2: target = mapped leader, `v_t` = EMA 0.5 of the on-board differences of `action_tick` (no extrapolation needed,
age ≈ 0), and BRAKE when the leader read fails (`leader_ok_mask` bit clear) for 3 cycles — the same law as a stale
relay frame. Recordings made this way are the training data then; inference rows interpolated on the same board
differ from them by less than from a relay recording (no relay latency in either). B17's lag bench and X3 measure it.

---

## 2. Evidence

### 2.0 How modern stacks turn policy outputs into motion (survey, judged for the V1)

| stack | how actions reach the motors | servo-side shaping | (a) smooth / (b) safe / (c) faithful / (d) train = run, on the V1 |
|---|---|---|---|
| LeRobot 0.5.1 record loop, SO-100/101 (CONFIRMED) | one `Goal_Position` sync write per frame at the dataset fps, teleop and policy alike; optional `ActionInterpolator` (prev → current, N×) for policies only | Feetech `Acceleration` 254, `Maximum_Acceleration` 254, P 16 | (a) staircase + rough joins (LR) / (b) servo limits only / (c) good / (d) by construction (same loop) |
| LeRobot async inference (CONFIRMED) | robot client pops one action per `environment_dt`; chunks aligned by timestep, stale ones dropped, overlaps blended (`weighted_average` 0.3/0.7) | as above | the scheme our Cloud-Inferenz schedule already implements |
| LeRobot RTC (CONFIRMED in 0.5.1; SOURCED) | flow policies: freeze the prefix the delay consumes, inpaint the rest; queue skips `real_delay` actions | as above | flow/diffusion only — not ACT |
| LeRobot Koch / OMX followers (CONFIRMED) | direct `Goal_Position` per frame | Dynamixel profile registers never written | as LeRobot SO |
| ALOHA / ACT (SOURCED) | 50 Hz teleop and recording; ACT with temporal ensembling (n_action_steps 1) | Dynamixel profile 0 (off) | TE needs a query per step: impossible over our cloud |
| π0 / OpenPI (SOURCED) | H = 50, re-infer every 25 actions at 50 Hz; chunks open loop; TE "hurt policy performance" | robot-specific | open-loop chunks = our blind cap + blend |
| Diffusion Policy on UR5 (SOURCED) | 10 Hz commands linearly interpolated to the robot's 125 Hz input | the UR controller | the "interpolate at the controller rate" principle E0 adopts |
| Ruckig / Reflexxes OTG (SOURCED) | time-optimal jerk-limited state-to-state, online | — | right for steps, wrong for tracking a moving target (§3) |
| Today's OMX (CONFIRMED) | inference row → 1-point trajectory at 1.5/fps restarted per tick through the JTC | Dynamixel time-based profile 50/25 ms | the dataset-fidelity review's Blocker 1 |
| Today's V1 driver (CONFIRMED) | 50 Hz linear interpolation of rail trajectories | `Acceleration` 50, `Goal_Speed` 2840 | programs only today (the V1 is not `inferable`); the planner lag applies to its programs if the planner is `vc` (§2.7) |

### 2.1 Method

Revision 1's method holds (`sim/servo.py`, `sim/fit_servo.py`, the real `cloud_schedule.Schedule`, SO-100
demonstrations as teleop and "perfect policy", real ACT chunks from `lerobot/act_aloha_sim_transfer_cube_human`
run through `chunk_engine.ChunkEngine` in `physical-ai-server-opi:2.41.2`); revision 2 changes:

- **The board target generator is the spec text** (`sim/pipelines2.py`): µs arrival stamps (USB 1 ms +
  Exp(0.5 ms)), the generator at cycle start + 1.5 ms, the `v_t` cut-off and grace of §1.2, the rest-frame latch,
  the TELEOP rule. E0 (interpolation, no tracker) is simulated as its own pipeline (the critic's E0, spec-faithful).
- **The tracker is revision 2's** (`sim/tracker2.py`): TRACK/BRAKE, per-joint limits, the window as its band, the
  edge constraint with `Ae`.
- **Conditions** (REVIEW-CRITIC M3, m7): `base` (revision 1's timing), `windows` (engine tick jitter 3 ms, relay
  jitter 2 ms, 2 % of relay frames lost, USB latency Exp(1.5 ms)), `noise2` (leader read noise 2 ticks instead of
  0.5), `heavy` (joints 2 and 3: ωn × 0.7, ζ / 0.7, motor acceleration limit 15 rad/s²), `sorting` (a third dataset,
  `lerobot/svla_so100_sorting`); each under planner `vc` and `none`: 10 runs, `sim/run_all2.sh`.
- **E0 / E2 pairings for train = run**: E0 and lin100 against teleop direct at Acc 254 (T-0), E0-50 and C against
  teleop direct at Acc 50 (T-C), E1 and E2 against teleop through the tracker (T-E).

### 2.2 The comparison, both planner models

Perfect policy (the demonstration's own future), normal timing, `base`:

| pipeline | lag ms | fingertip rms mm | train = run mrad | jerk p99 rad/s³ | acc peak rad/s² | ripple mrad/s |
|---|---|---|---|---|---|---|
| C (spec C, Acc 50) | 117 / 67 | 27.1 / 15.7 | 5.6 / 4.6 | 189 / 587 | 8.5 / 38.5 | 5.0 / 43.2 |
| LR (Acc 254) | 80 / 68 | 18.5 / 15.7 | 5.8 / 4.6 | 519 / 578 | 26.1 / 36.1 | 20.3 / 41.7 |
| lin100 | 60 / 52 | 14.1 / 12.1 | 1.2 / 1.2 | 301 / 291 | 25.0 / 27.1 | 9.5 / 18.7 |
| **E0-50** | 91 / 46 | 21.5 / 10.7 | 2.3 / 2.2 | 168 / 260 | 8.5 / 25.4 | 3.4 / 17.3 |
| **E0** | 54 / 46 | 12.6 / 10.7 | 2.3 / 2.2 | 271 / 260 | 23.7 / 25.4 | 8.4 / 17.3 |
| E1 (lin100 + tracker) | 56 / 48 | 13.4 / 11.3 | 2.0 / 1.9 | 276 / 265 | 30.4 / 26.8 | 7.7 / 17.4 |
| **E2** | 56 / 48 | 13.2 / 11.1 | 2.3 / 2.4 | 262 / 254 | 29.8 / 26.3 | 7.6 / 17.3 |
| E2 with revision 1's uniform limits | 55 / 48 | 13.2 / 11.1 | 2.5 / 2.5 | 258 / 248 | 28.7 / 24.6 | 7.6 / 17.3 |
| E2 without the grace | 86 / 76 | 20.5 / 18.4 | 15.4 / 14.9 | 407 / 416 | 28.9 / 29.0 | 8.8 / 18.1 |

Real ACT chunks (12 streams), normal timing, `base` — the joins:

| pipeline | lag ms | fingertip rms mm | jerk p99 | join jerk max | join acc max | goal − arm max ticks |
|---|---|---|---|---|---|---|
| C | 111 / 70 | 9.3 / 6.9 | 158 / 423 | 268 / 3 333 | 7.6 / 52.8 | 269 / 113 |
| LR | 81 / 70 | 7.7 / 6.9 | 453 / 413 | 1 251 / 3 278 | 30.0 / 50.2 | 146 / 113 |
| lin100 | 64 / 55 | 5.9 / 5.5 | 290 / 307 | 1 180 / 2 921 | 26.2 / 55.8 | 156 / 115 |
| **E0-50** | 86 / 49 | 7.0 / 4.9 | 137 / 285 | 262 / 2 692 | 7.7 / 35.0 | 235 / 92 |
| **E0** | 57 / 49 | 5.3 / 4.9 | 285 / 285 | 1 188 / 2 692 | 23.8 / 35.0 | 120 / 92 |
| E1 | 71 / 65 | 6.3 / 6.0 | 138 / 131 | 537 / 712 | 13.8 / 13.5 | 63 / 45 |
| **E2** | 65 / 60 | 5.8 / 5.6 | 148 / 140 | 560 / 496 | 14.9 / 13.2 | 60 / 45 |

Far first action (−0.5, +0.4, +0.3 rad on joints 2, 3, 5; ACT): C and E0-50 7.9 / 66.1 rad/s², 274–278 / 4 057
rad/s³; LR, lin100, E0 38.0 / 66.1, 1 337 / 4 057; **E2 24.4 / 36.5, 560 / 1 319**; goal − arm 326 ticks for every
untracked path, 124 / 82 with the tracker.

Teleop (SO-100 leader at 100 Hz, 6 episodes), `base`:

| pipeline | lag ms | fingertip rms mm | jerk p99 | acc peak | ripple mrad/s |
|---|---|---|---|---|---|
| T-C: spec B TELEOP, Acc 50 | 98 / 52 | 24.7 / 13.1 | 194 / 346 | 8.6 / 30.1 | 5.3 / 24.8 |
| T-0: direct, Acc 254 (E0's teleop) | 60 / 52 | 15.1 / 13.1 | 358 / 346 | 25.5 / 30.1 | 16.3 / 24.8 |
| T-E: tracker, extrapolation 30 ms (E2's teleop) | 58 / 50 | 15.1 / 12.9 | 311 / 297 | 32.5 / 29.2 | 9.5 / 19.6 |

**The conditions** (`sim/out/tables_compare2.md` has every table): the ranking of lag and fingertip error does not
change in any of them. Perfect policy, "lag ms · train = run mrad", `vc` / `none`:

| condition | C | lin100 | E0-50 | E0 | E1 | E2 |
|---|---|---|---|---|---|---|
| base | 117/67 · 5.6/4.6 | 60/52 · 1.2/1.2 | 91/46 · 2.3/2.2 | 54/46 · 2.3/2.2 | 56/48 · 2.0/1.9 | 56/48 · 2.3/2.4 |
| windows | 118/68 · 5.1/4.5 | 62/54 · 1.5/1.3 | 93/46 · 2.9/2.5 | 54/46 · 2.8/2.5 | 57/49 · 2.6/2.5 | 57/49 · 3.0/3.0 |
| noise2 | 117/67 · 5.4/4.7 | 60/52 · 1.9/1.7 | 91/46 · 3.3/2.5 | 54/46 · 2.9/2.5 | 56/48 · **4.8/4.7** | 56/48 · **5.0/5.0** |
| heavy | 132/88 · 5.5/4.5 | 74/72 · 1.1/1.2 | 106/66 · 2.3/2.1 | 67/66 · 2.2/2.1 | 70/68 · 1.8/1.8 | 69/68 · 2.2/2.2 |
| sorting | 112/68 · 5.2/4.3 | 59/52 · 1.2/1.1 | 86/46 · 2.2/2.1 | 52/46 · 2.2/2.1 | 56/50 · 2.0/2.0 | 55/48 · 2.5/2.5 |

**Leader noise is the tracker's weak spot:** with 2-tick read noise, E2's train = run (5.0) is as poor as spec C's
(5.4), because its teleop (T-E) differentiates the noisy leader for `v_ff` and extrapolates it; E0's teleop writes the
reading as it is and stays at 2.9 (§2.9). Real ACT under `windows`: E1's join jerk max 798 vs E2's 438 rad/s³ (the
critic's m7: 903 vs 506) — the board-side generator is the more robust to PC timing jitter. Under `heavy`, every lag
grows by 13–20 ms, and on real ACT chunks E2's more than E0's (84 / 88 vs 72 / 70 ms): the per-joint limits then bind
on joints 2 and 3.

### 2.3 What decides

1. **The register sets most of the lag — if the planner is `vc`.** A stream of goals makes a `vc` servo trail by
   about v/(2A): 65 ms at 1 rad/s with Acc 50, 13 ms with 254. Under `none` the register does nothing: C's 117 ms
   becomes 67, E0-50 equals E0.
2. **Row interpolation is the most robust gain.** It halves train = run in every condition and planner model (C
   5.6 → E0 2.3; 4.6 → 2.2), and needs no register change and no sign-off.
3. **The tracker is a bound, and its value depends on X1.** Under `vc` at 254 the servo already limits joins and far
   starts to its 39 rad/s² (E0: 24–38 rad/s²) and the tracker improves them by a third to a half (15–24) at 2–8 ms
   of lag. Under `none` nothing else bounds them (E0: 35 and 66 rad/s², 4 057 rad/s³) and the tracker is the only
   bound (13 and 37, 1 319). Its other bound is the impact speed after a short unexpected travel (§4.3).

### 2.4 Uncertainty: the servo model (REVIEW-CRITIC M1, confirmed)

The SO-100 fit (`sim/out/fit_servo_so100_pickplace.log`; 12 episodes fitted, 38 validated):

| planner | shift ms | ωn | ζ | κ | validation rms ticks | note |
|---|---|---|---|---|---|---|
| `vc` | −15 | 39.1 | 1.64 | 0.23 | 6.38 | revision 1's choice; `vm`, `am` stayed at their start values (3.0 rad/s, 100 rad/s²): not identified |
| `vc` | +5 | 36.4 | 1.54 | 0.00 | 6.40 | |
| `none` | −15 | 39.5 | 1.71 | 0.09 | 6.29 | |
| **`none`** | **−5** | **5.0** | 1.33 | 0.84 | **6.08** | the best validation error of all; omitted from revision 1's table |
| `restart` | −15 | 255 | 0.66 | 0.85 | 49.8 | refuted |

The 30 Hz data cannot tell the planner apart, nor identify the motor's speed and acceleration limits; a 5 rad/s
inner loop with strong feed-forward fits as well as a 39 rad/s one. The `so100` and `weak` variants of revision 1
gave identical results (the 25 rad/s² motor limit did not bind in those runs), so revision 1 had four informative
variants, not five. Hence every number in this revision is given under `vc` and `none`, and X1 (§6) is a
precondition. What the margin does not cover either way: the inner loop of a 12 V STS3250 under the V1's own
inertia and gravity (X2), backlash and the dead zone at small signals (X10).

### 2.5 B1: the stream stops while the arm moves (`sim/b1_probe.py`, `sim/out/tables_b1.md`)

Isolated case — joint 2 near HOME, a target moving at v₀ freezes (overshoot past the last commanded position /
swing-back, mrad; `vc`, `none` alike within 4 %):

| v₀ rad/s | revision 1: frozen target | revision 2: BRAKE, stop limits | no tracker, frozen goal (Acc 254 and 50) |
|---|---|---|---|
| 1 | 7 / 5.4 | 12 / 0 (rests 12 past) | −2 / 0 |
| 2 | 48 / 47.0 | 49 / 0 | −2 / 0 |
| 3 | 128 / 126.6 | 109 / 0 | −2 / 0 |
| 4 | 242 / 241.0 | 196 / 0 | −2 / 0 (`none`: 6 / 4.8) |

The brake's rest point lies past the last command by ≈ v²/(2·A_s): 12, 49, 109, 196 mrad from 1–4 rad/s (the
formula gives 13, 51, 115, 205) — a bound that grows with v², as the critic asked §4.3 to state.

In context (worst joint, worst event; swing-back / travel to rest, mrad; `vc` · `none`):

| case | T-C / C (Acc 50) | T-0 / E0 (Acc 254) | revision 1 tracker | **revision 2 tracker** |
|---|---|---|---|---|
| teleop, 0.25 s relay stall at the fastest moment | 0.8 / 215 · 0.4 / 90 | 0.7 / 121 · 0.4 / 90 | 59.6 / 191 · 65.0 / 169 | ≤ 1.5 / 270 · ≤ 1.5 / 248 |
| teleop, 1.2 s stall (the stream watchdog latches at 1.0 s) | 0.8 / 218 · 0.4 / 90 | 0.7 / 121 · 0.4 / 90 | 112.9 / 143 · 115.1 / 119 | ≤ 1.5 / 271 · ≤ 1.5 / 249 |
| inference, link loss at the fastest moment | 0.0 / 250 · 0.0 / 94 | 0.4 / 145 · 0.4 / 111 | 129.7 / 101 · 131.1 / 68 | 0.4 / 230 · 0.4 / 197 |

The revision-2 teleop rows are the final rule (extrapolation 30 ms, per-joint limits). The swing-back is gone; the
price is distance: the tracker removes the servo's lag, so at a stall the arm is farther along and brakes from there
— 230–270 mrad of travel against 121–145 without the tracker at Acc 254. In inference holds (slow round trips) every
pipeline shows small reversals that the rows themselves command after a blend (C 14 mrad); revision 1's tracker 18,
revision 2's 2.7 (`sim/out/tables_b1.md`).

**The TELEOP stale rule** (`sim/tele_probe2.py`, `sim/out/tables_tele_rule.md`), `vc` / `none`:

| rule | base: lag ms, fingertip mm | windows: lag, fingertip, cycles in BRAKE | stall: swing-back / travel mrad |
|---|---|---|---|
| T-0 (no tracker) | 60 / 52, 15.1 / 13.1 | 62 / 54, 15.7 / 13.4, 0 | 0.7 / 121 · 0.4 / 90 |
| hold `q`, brake after 15 ms (the critic's literal rule) | 64 / 56, 16.3 / 14.3 | 86 / 76, 21.8 / 19.7, **2.8 %** | 0.3 / 233 · 0.3 / 199 |
| hold `q`, brake after 30 ms | 64 / 56, 16.3 / 14.3 | 66 / 56, 16.7 / 14.5, 0 | 0.7 / 245 · 0.7 / 226 |
| **extrapolate, brake after 30 ms** | 58 / 50, 15.1 / 12.9 | 60 / 50, 15.3 / 13.2, 0 | 1.4 / 270 · 1.5 / 248 |
| extrapolate, brake after 50 ms | 58 / 50, 15.1 / 12.9 | 60 / 50, 15.3 / 13.2, 0 | 4.5 / 316 · 4.5 / 294 |

**X6's pass bar** (new): after a 0.25 s relay stall and after link loss at the fastest moment, swing-back ≤ 3 ticks
(4.6 mrad; the simulation's ≤ 1.5 mrad plus the encoder's resolution and the dead zone) per joint, and travel ≤ 1.3 ×
simulation (the rows above).

### 2.6 Stops (REVIEW-CRITIC M6; `sim/stop_tests2.py`, `sim/out/tables_stop2.md`)

Joint 2 from HOME at v₀, the stop command at t = 1 s; distance mrad / time to rest ms / peak deceleration rad/s²:

| v₀ | frozen goal, Acc 254 | frozen goal, Acc 50 | tracker brake, stop limits | PATH_DECEL A_STOP 5000 |
|---|---|---|---|---|
| `vc` 1 rad/s | 40 / 136 / 17 | 92 / 205 / 8 | 63 / 160 / 15 | 120 / 223 / 9 |
| `vc` 2 | 106 / 174 / 28 | 315 / 332 / 8 | 175 / 210 / 25 | 396 / 357 / 11 |
| `vc` 4 | 313 / 230 / 37 | 1 170 / 586 / 8 | 430 / 272 / 34 | 1 413 / 617 / 11 |
| `none` 1 | 31 / 127 / 16 | = Acc 254 | 54 / 152 / 14 | 111 / 218 / 9 |
| `none` 2 | 60 / 149 / 34 | = Acc 254 | 129 / 188 / 26 | 350 / 351 / 17 |
| `none` 4 | 121 / 148 / 64 (5 mrad back) | = Acc 254 | 280 / 220 / 43 | 1 218 / 611 / 16 |

(Joint 2's per-joint V is 3.47 rad/s, so at 4 rad/s the tracker is already behind the ramp.) The frozen goal at Acc
254 is the shortest stop in both models; the tracker brake is 40–130 % longer and softer (jerk 450–880 vs 540–2 000
rad/s³). HOLD_MEASURED at speed overshoots and swings back by v²/2A under `vc` (revision 1: 0.31 rad at 2 rad/s,
1.17 at 4) — it must stay limited to near-zero speed, as spec B uses it. PATH_DECEL at A_STOP 5 000 (programs) is
the longest; programs run at most 2.88 rad/s by the velocity floor.

### 2.7 Programs next to the camera tower (REVIEW-CRITIC M7; `sim/program_path2.py`, `sim/out/tables_program_path2.md`)

The tower guard (`workflow/fixture_guard.py`) judges the *commanded* straight joint-space line; its allowance holds
the residual (13 mm calibrated, 26 mm uncalibrated), 1.5 mm for sampling, axis, build and top-rotation terms, and
**no term for servo dynamics**. I executed V1 legs through a servo model — today's driver (the server's 30 Hz
quintic points, the driver's 50 Hz linear interpolation, Acc 50) and the native board (100 Hz, Acc 50 and 254) — at
the shipped durations (`DEFAULT_MOVE_DURATION_S` 2.5 s and the HOME legs' 3.0 s, ÷ tempo 0.5 / 1 / 2, capped at 4.5 s,
then `build_segment`'s velocity floor) and evaluated **the guard's own margin function** (`TowerGuard.margins`, exact,
the contract-place tower, the test suite's nominal frames) on the executed path every 10 ms. Legs: HOME ↔ observation
pose with the claw open, holding, closed (the leg every looking block takes; 0.1 mm uncalibrated margin); the four
directly-passing hovers with the smallest margins from the observation pose and from HOME; a joint-1 swing across the
zone into the tower-side cut corner and back; a swing of −2.36 rad with a lift (joints 2 and 3 −1.3 rad).

Two measures: `d_min` = the executed path's smallest margin minus the commanded leg's (what the guard's verdict
would have been on the executed path; < 0 = closer to the tower), and `sweep` = how far the executed swept arm boxes
stand outside the commanded swept boxes (a pairing-free bound on the margin lost at *any* tower part, on any leg).

| executor, planner | worst `d_min` mm (nominal / heavy joints 2–3) | worst `sweep` mm (nominal / heavy) | worst fingertip deviation mm |
|---|---|---|---|
| today's driver, `vc` | −1.4 / −2.5 | 24.4 / 29.8 | 22.1 |
| today's driver, `none` | −0.2 / — | 1.9 / — | 1.8 |
| native board, Acc 50, `vc` | −1.4 / −2.6 | 24.3 / 29.7 | 22.0 |
| native board, Acc 254, `vc` | −0.2 / −2.3 | 5.5 / 13.0 | 5.0 |

The worst legs are the long reaches from the observation pose (OBS → hover r 0.34 m, az −30°) and from HOME at
tempo 2; at tempo 1 everything halves or better. **At the binding points the deviation costs at most 1.4 mm (2.6 mm
with heavier shoulder and elbow) of the guard's margin**: the servo's lag bends the path, but on these legs not toward
the tower where the margin is smallest. HOME ↔ OBS with the claw open (0.1 mm uncalibrated margin) keeps
`d_min` ≥ −0.1 mm in every case. The swept-box bound (up to 24–30 mm) says that a leg whose binding point lies where
the deviation is largest could lose that much; none of the simulated ones does. (The swing with a lift,
`sim/program_path2_swings.py`: fingertip 14.4 mm and `sweep` 15.3 mm at tempo 2 on today's driver, `d_min` 0.0 —
its smallest margin, 24.3 mm uncalibrated, lies elsewhere.)

**What that means for today's product:** no simulated leg turns a guard pass into contact (the physical gap stays at
the guard's allowance minus ≤ 2.6 mm: ≥ 13.6 mm calibrated, the allowance's fixed part being 16.2 mm). But the
deviation eats into the residual that the owner accepted as unproven (R32), which has 0.75 mm between its simulated
sample and its value — the dynamics are a second unproven term of comparable size. **Urgency: measure, not
stop.** X7 runs on today's V1 (encoders at 100 Hz, through the guard's margin function), at the bench session of X1.

**X7's pass bar:** on every listed leg, `d_min` ≥ −1.0 mm and `sweep` ≤ 13 mm (the calibrated residual: beyond it the
dynamics alone could use up as much clearance as the build error the guard allows for). The simulation predicts,
under `vc`: tempo 1 passes on today's driver (worst `sweep` 9.4 mm, `d_min` −0.6 mm), tempo 2 fails (24.4 mm,
−1.4 mm), the board at `Acceleration` 254 passes at tempo 2 (5.5 mm, −0.2 mm). If X7 fails, the options (all ask
first): a tempo cap of 1 for legs whose commanded margin is below the measured `sweep`; MOVING at `Acceleration` 254
(after X1/X8); a dynamics term in the guard's allowance (a Rule §2 change to the guard). Under `none` the question
disappears (≤ 2 mm at every tempo).

### 2.8 Validation and the integer law (REVIEW-CRITIC M4, m2, m5)

`sim/setpoint_validate.py` (§1.3): 200 000 fuzzed frames — verdicts setpoint: 20 063 accepted, R0 70 391, R1 9 398,
R2 79, R3 38, R4 31 (teleop alike); P1 (no accepted target ever leaves `W_j`): 0 violations; P2 (closed loop, 2 000
sequences × 60 frames, about 1.1 million board cycles): 0 goals outside `W_j`, goal step ≤ 23 ticks (cap 24), goal second
difference ≤ 4 ticks/cycle² (the stop limit plus rounding; 7 with the first edge constraint); P3: the critic's
saturated `v_ff` is refused by R1. `isqrt32_ok`: true for the per-joint limits and windows. The C port
(`sim/c/bp_track2.c`, `sim/c/check_c_port2.py`): 0 mismatches in 360 000 joint-cycles, no goal outside the band,
the largest goal step 29 ticks (the limit sets include V = 2840).

### 2.9 Leader noise at rest (REVIEW-CRITIC m3; `sim/noise_rest.py`, `sim/out/tables_noise_rest.md`)

A leader held still with Gaussian read noise σ, relayed at 100 Hz (`vc`; `none` within 10 %):

| σ | pipeline | goal jitter ticks rms | goal changes /s | arm jitter ticks rms | teleop lag ms (moving) |
|---|---|---|---|---|---|
| 0.5 | T-0 (direct) | 0.58 | 94 | 0.14 | 60 |
| 0.5 | T-E, EMA 0.5 | 0.84 | 58 | 0.31 | 58 |
| 0.5 | T-E, EMA 0.25 | 0.45 | 34 | 0.19 | 62 |
| 2 | T-0 (direct) | 2.09 | 97 | 0.81 | 61 |
| 2 | T-E, EMA 0.5 | 3.73 | 99 | 2.80 | 59 |
| 2 | T-E, EMA 0.25 | 1.88 | 90 | 1.21 | 62 |
| 2 | T-E, EMA 0.5, dead band 2 ticks | 3.59 | 97 | 2.80 | 64 |

Confirmed: the velocity estimate plus the extrapolation amplify read noise, 3.5× at rest at σ = 2 ticks (the
critic measured 2.24 ticks of goal jitter with revision 1's rule; the 30 ms extrapolation makes it 3.7). A dead
band does not help at that noise; EMA 0.25 halves it but costs 1.5 mrad of train = run at normal noise (E2 2.3 → 3.8
with the paired teleop; run kept in scratch as `out4_ema025`) and 4 ms of teleop lag, and under 2-tick noise it
recovers little (E2's train = run 5.0 → 4.4, against E0's 2.9). The real leader's noise is unknown (SO-100 data are
recorded leader *positions*; 0.5 tick is my assumption): X12 measures it. Without the tracker (E0) TELEOP sends no
`v_ff` and there is no amplification — **a noisy leader is an argument for leaving the tracker off**, or for a
better velocity source (the leader's own `Present_Speed` register, not simulated).

### 2.10 Reproducibility

Every script takes fixed seeds. Revision 1's key result was re-run three times bit-identically (27 926 fields, 0
different; the critic re-ran it bit-identically too). Revision 2's batch (`sim/run_all2.sh`, 10 runs, ~4.5 min on
18 cores) ran four times while the code changed (the TELEOP rule, the EMA, the edge constraint); the numbers quoted
are from the final code (scratch `out5/`); E0, E0-50, C, LR and lin100 are identical in all four runs (they do not
use the changed code), and E2's rows did not move with the edge constraint.

---

## 3. Rejected alternatives

| alternative | why not (evidence) |
|---|---|
| **Spec C as written / Q10 alone** (one SETPOINT per 30 Hz row, Acc 50) | 117 / 67 ms lag, 27 / 16 mm, train = run 5.6 / 4.6; if the planner is `none`, 53 rad/s² at joins and 4 057 rad/s³ at a far start with nothing to bound them. Row interpolation (E0-50) keeps Q10 and halves the mismatch at no cost |
| LeRobot's way (one setpoint per row, Acc 254) | 80 / 68 ms and the 30 Hz staircase (5.8 / 4.6 mrad); rough joins (30 / 50 rad/s²) |
| LeRobot `ActionInterpolator` | interpolates from the previous to the current action: one period of extra lag, no bound on joins |
| **Revision 1's recommendation (E2 now, tracker on by default before X1)** | E0 matches or beats it on lag, fingertip error and train = run everywhere; the tracker's bound is decisive only under `none` — decide it with X1 (REVIEW-CRITIC M3, confirmed) |
| PC-side 100 Hz interpolation (lin100 / E1) for SETPOINT | best train = run (1.2) but +6 ms lag over E0, its target stops with every PC stall, and under Windows-like jitter E1's join jerk is 798 vs E2's 438 rad/s³. A defensible alternative if X3 shows train = run matters more than 6 ms; it needs no protocol change beyond the relay. (Revision 1 rejected E1 partly on lag the spec text did not have — REVIEW-CRITIC m7, confirmed) |
| Cubic / Catmull-Rom / minimum-jerk interpolation of rows | indistinguishable from linear after the servo (revision 1: lag 60, error 17.6 both); needs two rows of look-ahead |
| Low-pass or one-euro filter on the target | adds lag on every motion and bounds nothing at a jump (PLAUSIBLE, not simulated) |
| Temporal ensembling (ACT) | needs a query every step: impossible over Cloud-Inferenz; SOURCED reports against it (π0, RTC) |
| Real-Time Chunking, its training-time variant, bidirectional decoding | flow/diffusion or stochastic policies only; ACT has none of that (SOURCED) |
| Cross-fade blend, naive switch | no better than the 0.7 blend (revision 1: join jerk 1 332 and 1 136 vs 569) |
| Ruckig re-planned every cycle | trails a moving target (89 ms lag, jerk p99 612) because each plan ends at rest at the target |
| A stale-stream rule that holds the last target (revision 1) | overshoots and swings back by up to 241 mrad (B1) |
| Braking at 15 ms in TELEOP, at `span` in SETPOINT (literal B1 fix) | brakes on ordinary jitter (2.8 % of cycles under Windows-like timing; 92 brakes per run in SETPOINT) |
| The tracker brake for every stop (revision 1) | 40–130 % longer than the frozen goal at Acc 254 (REVIEW-CRITIC M6) |
| One limit set for all joints (revision 1) | lets joint 1 accelerate at 30.7 rad/s² though students never exceed 10.4 (REVIEW-CRITIC M5) |
| Board buffering of the whole chunk | contradicts PLAN §2.5; one row of look-ahead suffices |

---

## 4. Safety analysis

### 4.1 Which limit lives where

| limit | enforced by | change |
|---|---|---|
| speed ≤ 2840 ticks/s | servo `Goal_Speed` (hardware); with the tracker also V_j per joint (firmware) | tracker optional |
| acceleration | servo `Acceleration` (hardware; only if the planner is `vc`); with the tracker A_j per joint, stop A_s | decided by X1 |
| jerk | with the tracker J_j | new, optional |
| position window | servo EEPROM window (hardware); setpoint window check incl. `q + v_ff·S` (firmware, §1.3); per-cycle clamp m = 128; the tracker's band = `W_j` | R1–R4 new |
| torque / force | `Max_Torque_Limit` 800, claw 150, `Protection_Current` (EEPROM) | unchanged |
| runaway, tracking stop, collision residual, idle torque-off, watchdogs | firmware (spec B §5.5, §7) | the collision residual must be refitted under the shipped executor (§4.4, X11) |
| floor, tower, no-go zones | engine, programs only (Rule §2) | unchanged; X7 measures the dynamics the tower guard does not model |
| hold / stall / blind cap / non-finite end | engine (`cloud_schedule`) | unchanged |

### 4.2 Stop categories (IEC 60204-1 as a reference, not a certification)

Category 0 (power removed): TORQUE_OFF, the runaway torque-off, the post-energise abort, the idle torque-off; a limp
V1 falls. Category 1: the orderly end. Category 2 (power kept): HOLD_COMMANDED (BOOT key, watchdog, MODE HOLD), the
tracker brake (stale stream), PATH_DECEL (MOVING), HOLD_MEASURED (collision relax, tracking stop; low speed only).
ISO 13850 / IEC 60204-1 allow only Categories 0 and 1 for an *emergency* stop (SOURCED via vendor summaries); the
product has no emergency stop by owner decision (PLAN §2.1) and none of these should be called one.

### 4.3 The cases

- **Link loss:** no swing-back in any recommended configuration; travel to rest ≤ 145 / 111 mrad without the tracker
  (Acc 254), ≤ 230 / 197 with it (§2.5); `setpoint_lost` latches at +1.0 s as specified.
- **NaN or malformed chunk:** the schedule ends the run (unchanged); the bridge sends `mode('hold')` → HOLD_COMMANDED.
  Nothing non-finite reaches the board (bridge refusal; R0–R4 on the board).
- **A model that outputs a far jump:** executed, not refused (Q10). The impact speed after an unexpected travel d
  from rest, joint 1 (`sim/out/envelope_per_joint.json`; the speed the arm reaches when it meets a hand after d):

  | d | Acc 50, `vc` (spec C today) | Acc 254, `vc`, no tracker (E0) | tracker, per joint (E2) | revision 1's uniform tracker |
  |---|---|---|---|---|
  | 0.05 rad | 0.88 rad/s | 1.97 | 1.13 | 1.74 |
  | 0.1 rad | 1.24 | 2.79 | 1.61 | 2.47 |
  | 0.2 rad | 1.75 | 3.95 | 2.27 | 3.50 |

  Under `none` neither register bounds it (the motor's own acceleration does); only the tracker does. Joints 2–5:
  the per-joint tracker sits between Acc 50 and Acc 254 (joint 2 at 0.1 rad: 1.24 / 2.79 / 2.68). This is the
  trade-off behind §0 step 3.
- **A student's hand in the way:** no executor detects contact. The executor sets the impact speed (above); the
  pressing force is the servo's torque limit; the pressing lasts until a guard acts (spec B's tracking stop ≈ 2 s;
  the collision residual only in TELEOP by default, O10). IDEA-B1's #3 (a faster tracking stop) needs a goal that
  does not race far ahead of the arm: with the tracker 60 / 45 ticks at normal timing and 124 / 82 at a far start,
  without it 120 / 92 and 326 (§2.2) — the tracker makes #3 feasible, E0 at Acc 254 at normal timing too.

### 4.4 What needs the owner's sign-off (Rule §2) and when

| item | when | note |
|---|---|---|
| board row interpolation (E0 generator) | now | reshapes the stream between rows like LeRobot's `ActionInterpolator`, forward; keeps Q10 and D-B8; not a guard. Listed for awareness, PLAN §2.5's wording changes |
| `Acceleration` 254 in TELEOP/SETPOINT | after X1 + X8 | amends D-B8; raises the impact speed (§4.3) |
| the tracker in TELEOP/SETPOINT | after X1 + X4 | modifies the pipeline; overturns Q10 for a far setpoint (executed through the tracker); acts on teleop and inference alike, so it removes an asymmetry instead of creating one |
| the stale-stream BRAKE | with the tracker | replaces a frozen goal only for a stale stream |
| a dynamics term in the tower guard's allowance, or a tempo cap near the tower | after X7, only if X7 fails | changes a Rule §2 guard |
| the collision residual refitted under the shipped executor | before the executor ships (X11) | B6/B16 bars unchanged; teleop at Acc 254 doubles, the tracker quadruples the acceleration the residual sees at reversals (simulated, §6 X11) — TELEOP is where the collision stop is on by default (O10) |
| a tighter tracking stop (IDEA-B1 #3) | after B5 data | unchanged from revision 1 |

---

## 5. Exact changes to spec B and spec C

### Now (independent of X1)

| place | change |
|---|---|
| spec B appendix protocol §3.2, SETPOINT (0x08) | add `v_ff i16[6]` (ticks/s) and `span_us u32`: F 16 → F 32 — preferably before B18 freezes protocol 1; after the freeze an append-only SETPOINT2 carries them (REVIEW-CRITIC m6) |
| appendix protocol §5.4, setpoint acceptance | the five rules R0–R4 of §1.3 (R0 = today's window check), refused like today's window refusal; the window `W_j` = EEPROM ∩ band; vectors from `sim/out/setpoint_validate.json` |
| appendix protocol §5.4 TELEOP/SETPOINT, new "target generator" | §1.2's text: µs arrival stamps by the link task; E0's row interpolation `q + v_ff·min(age, span)`; a rest frame writes `q`; TELEOP writes `q` (tracker off) |
| B08 (kernel) | + generator, R0–R4; tests `RowInterpolation` (goal = q + v_ff·min(age, span) at every cycle, frozen after span), `ArrivalOrder` (an older frame never replaces a newer one), `ValidateFields` (the vectors), `ModeEntryNoMotion` |
| B13 / B14 (arm link) | `ArmLinkClient.setpoint(q, v_ff=None, span_s=0)` (backward compatible default); the relay sends `v_ff` only when the board reports `BP_TRACKER` on |
| appendix protocol §9.2 (simulator) | the planner variants `vc`/`none`, the fitted inner loop (`sim/servo.py`) and the heavy-joint variant; B06's sim carries all until X1 decides |
| B09 (HIL) | + X1, X8, X10–X12 (§6) |
| spec C, `cloud_schedule.Schedule` | a public `next_row()` (REVIEW-CRITIC M8d); the cloud tick calls it, never `queue` |
| spec C, server package (`_cloud_inference_tick`, `tensor_array2joint_msgs`) | publish `[row_e @ 0, row_{e+1} @ 1/fps]` (V1; the OMX keeps 1.5/fps unless the owner opts in, §7) |
| spec C C4-09 `rail.py`, inference branch | a 2-point message → `setpoint(q = p₀, v_ff = (p₁ − p₀)/(t₁ − t₀), span = t₁ − t₀)`; a 1-point message → `setpoint(p₀)`; by-name mapping, non-finite refusal, latches unchanged. Acceptance: a 2-point message yields one SETPOINT with `v_ff`; `v_ff` beyond V_j is refused by the bridge before the board |
| spec C appendix invariants (Rule §2 text) | "Cloud-Inferenz drives the arm on the same rail and adds nothing" → "… on the same rail; the board interpolates between consecutive rows and adds nothing else" |
| owner decision text, PLAN §2.5 | "one action per control tick; no board-side buffering" → "… plus its successor's slope; nothing buffered beyond one row" |
| TELEOP stream watchdog (1.0 s) | unchanged |

### With the tracker (built and verified now; on by the X1/X4 rule)

| place | change |
|---|---|
| appendix protocol §5.4, new subsection "Tracker" | §1.4's law (TRACK, BRAKE, the anti-windup, the band-edge constraint with `Ae`), Q8 integers, `div_rha`, `isqrt32`; per-joint limits from `arm_spec.py` with the render-time `isqrt32_ok` assertion; the generator's TRACK/BRAKE selection of §1.2 (grace 10 ms, `H_TELE` 30 ms, the rest-frame latch); compiled switch `BP_TRACKER` (TELEOP and SETPOINT together); vectors `tracker/*.json` from `sim/tracker2.py`; mutants (drop the jerk clamp; `Ac` instead of `Ae` at the edge; brake at `span` without grace; freeze the BRAKE target once instead of every cycle; brake at 15 ms in TELEOP) must each fail ≥ 1 vector |
| appendix protocol §5.4, MODE entry | the tracker is initialised from the held goal (p = goal, v = a = 0): entering moves nothing |
| appendix protocol §5.5 | the stale-stream rule of §1.2 (BRAKE); BOOT key, heartbeat watchdog and MODE HOLD stay HOLD_COMMANDED (§1.6) |
| appendix protocol §7.2 | `E_j`, `N_TRACK` re-derived with the tracker (goal − arm ≤ 124 ticks at a far start instead of 326), with B5 data |
| B08 | tests: the vectors, bit-equality C ↔ Python, `TrackerSteps`, `RampNoLag`, `BrakeNoReturn` (from every v ≤ V: swing-back 0), `EdgeNoClamp` (the fuzz of §2.8: goal second difference ≤ A_s·h² + 2) |
| B13 / B14 | the relay's `v_ff` = EMA 0.5 of reading differences (a compiled constant, re-tuned by X12) |
| B17 | teleop at 254 + tracker only after X1 and the owner's sign-off |

### After X1 (registers)

| place | change |
|---|---|
| appendix protocol §5.2 step 5 | per-mode `Acceleration`: TELEOP/SETPOINT 254 if X1 (`vc`-like) and X8 pass; otherwise 50 everywhere |
| main spec §1 D-B8 | amended accordingly |

### Datasets (REVIEW-CRITIC M8c; deferred)

C5-01's executor stamp: the motion parameters only — the register table per mode, `BP_TRACKER` on/off, the hash of
the per-joint limit table, the generator rule version — **never the firmware build**; a resume across stamps refused
like D3/D58, and a ninth Daten merge check like `scene_camera`. Under R6 no V1 dataset can exist until a leader
ships (O4), so specify it then (non-goal with that trigger).

### Owner decisions this changes

| decision | now | recommended |
|---|---|---|
| Q10 | as stated | **keep** now (E0 executes a far setpoint as is); overturn only if the tracker is switched on after X1/X4 |
| PLAN §2.5 | as stated | amend the wording (one row's slope travels with it) |
| D-B8 | Goal_Speed 2840 + Acc 50 | keep until X1/X8; then 254 in TELEOP/SETPOINT if they pass |
| O9 (blend 0.3/0.7) | kept | **keep** |
| M18 / R18 | SETPOINT holds through gaps; every latch ends the run | **keep** |

---

## 6. Hardware gates (G-EXEC-V1)

On a real, assembled V1 with the `bench` firmware (spec B B09), per servo model (STS3215 joints 1/4/5, STS3250
joints 2/3). **X1 comes first; X1, X8 and X7 share one bench session.**

| # | test | pass bar / decision |
|---|---|---|
| **X1 planner identification (precondition)** | 100 Hz goal ramps at 0.5/1/2/3 rad/s with `Acceleration` 0, 50, 150, 254; 0.1 and 0.5 rad steps; a re-target mid-motion; at several poses | classify `vc`-like (lag ≈ v/2A + loop) or `none`-like (lag independent of the register) within ±10 ms; refit `sim/servo.py` and re-run §2.2 |
| X2 inner loop | `fit_servo.py` on bench data at P 32, on the assembled V1 at three poses (gravity), not a loose servo | validation rms ≤ 8 ticks |
| X3 replay parity | 10 teleop episodes through the chosen executor, their actions replayed as inference rows through the cloud schedule | inference-vs-teleop rms ≤ 5 mrad per joint, lag difference ≤ 10 ms; re-derive the per-joint limits from these recordings |
| **X4 discontinuities (decides the tracker under `vc`)** | first action 0.5 rad away; a 0.1 rad blend step; the first row after a 1 s hold; a +1 rad model jump — E0 at the X1 register, and E2 | encoder-derived peak acceleration ≤ 1.3 × the bound (E0: the register's A; E2: A_j), no overshoot > 10 ticks, no audible knock. If E0 fails, the tracker goes on; if it passes, §0 step 3's weighting (X11, X12) decides |
| X5 stops | HOLD_COMMANDED at the chosen register and the tracker brake, from 1, 2, 3 rad/s per joint | distance ≤ 1.3 × §2.6; no swing-back > 10 ticks; the owner sees both columns |
| **X6 stalls and link loss** | B4, B5; a 0.25 s relay stall and link loss at speed | swing-back ≤ 3 ticks (4.6 mrad) per joint; travel ≤ 1.3 × §2.5; `setpoint_lost` at 1.0 s ± 1 cycle |
| **X7 programs vs the tower — on today's product** | the legs of `sim/program_path2.py` at tempo 1 and 2 on today's V1 driver; encoders at 100 Hz through `TowerGuard.margins` | `d_min` ≥ −1.0 mm and `sweep` ≤ 13 mm on every leg (predicted under `vc`: tempo 1 passes, tempo 2 fails); else ask first: a tempo cap near the tower, MOVING at Acc 254, or a dynamics term in the allowance (§2.7) |
| X8 noise and heat | 30 min teleop at Acc 254 vs 50: microphone at 30 cm, servo temperature | ≤ 3 dB(A) above Acc 50 at equal speeds; temperature within the rating |
| X9 CPU | `max_cycle_us` with the generator and the tracker | ≤ 2 ms per cycle |
| **X10 backlash and dead zone** (new) | 0.5–5 tick goal steps and a 0.2 rad/s ramp per joint, both directions | the smallest step that moves the encoder; the ramp's following error; if > 2 ticks, the tracker's small signals are below the servo's resolution — feed the dead zone into `sim/servo.py` |
| **X11 collision residual under the executor** (new, REVIEW-CRITIC M8a) | B6's soak (0 false trips) and B16's thresholds re-run under the configuration that ships (register table, `BP_TRACKER`) | B6/B16's bars unchanged; a configuration change re-runs them. In simulation the acceleration the residual sees while armed (|ω| ≤ 0.05 rad/s) is in teleop 6.8 (Acc 50), 16.6 (Acc 254), 29.1 rad/s² (tracker) under `vc` — the tracker's sharper reversals — and at an inference far start under `none` 45 without, 6.5 with the tracker (`sim/out/tables_residual.md`) |
| **X12 leader noise and relay timing** (new) | the real leader at rest and moving, the relay's delivery jitter on the slowest supported laptop | sets the `v_ff` EMA (0.5 or 0.25, §2.9) and checks the 30 ms TELEOP rule (no BRAKE in ordinary teleop) |

Only hardware can tell: the real planner (X1), the inner loop under gravity (X2), backlash and the dead zone (X10),
noise and heat (X8), real contact forces, the real leader (X12), and whether the SO-100 envelope fits the V1's
students (X3).

---

## 7. Today's OMX app

Unchanged from revision 1: not worth a WP-4 before the native app unless an OMX rig shows the staircase. The OMX
follower runs a 50 ms time-based profile behind the JTC (a fixed span per goal, not the V1's speed-dependent lag;
PLAUSIBLE, not simulated). If the owner wants it, the two-point rail message of §1.7 is the whole change — the JTC
already interpolates linearly between points at its 100 Hz update (CONFIRMED by the dataset review's critic for JTC
4.36/4.39), so it becomes forward interpolation between rows; it lands in the server package anyway for the native
app; gate it per profile with WP-4's `ramp` rollback. Rule §2-adjacent, ask first; the OMX is retired later.

---

## 8. Open questions for the owner (revised)

| # | question | revision 2 recommends | the critic | revision 1 |
|---|---|---|---|---|
| 1 | Overturn Q10 and adopt the board tracker? | **Not yet.** Board row interpolation now (keeps Q10); the tracker built and verified now, switched on by the rule of §0 (`none` → on; `vc` → on if E0 fails X4, else on only with a quiet leader and a clean collision refit) | agrees (its own recommendation) | yes, now |
| 2 | `Acceleration` 254 in TELEOP/SETPOINT? | **After X1 and X8**, only if X1 finds a `vc`-like planner; X7 on today's product in the same session | agrees, more urgent | yes, now |
| 3 | Tracker limits? | **Per joint** from the demonstrated envelope (joint 1: 12.9 rad/s²), re-derived from V1 recordings; a tighten-only CONFIG for teachers | agrees | one set (30.7 rad/s²) |
| 4 | Which stop for BOOT key, watchdog, MODE HOLD? | **HOLD_COMMANDED** (shortest in both models); the tracker brake only for a stale stream. If X1 finds `none`, the owner may prefer the softer tracker brake for MODE HOLD (43 vs 64 rad/s² from 4 rad/s, 2.3× the distance) | agrees | tracker stop for all |
| 5 | Stamp the executor configuration into each dataset? | **Later**, when a V1 dataset can exist (R6/O4): motion parameters only, never the firmware build, plus a Daten merge rule | agrees | yes, with the firmware build |
| 6 | Tighten the tracking stop (IDEA-B1 #3)? | **Evaluate with bench data**; the goal − arm figures ignore gravity offsets (X2) | agrees | evaluate |
| 7 | Delay inference targets to close train = run? | **No.** No fixed delay closes it (E2 + 8 ms: 1.8 mrad at 64 ms); decide after X3 with real numbers | agrees | yes, after B17 |
| 8 | OMX WP-4 before the native app? | **No** unless an OMX rig shows the staircase | agrees | no |
| 9 | A lower speed cap for inference than for teleop? | **No**; one envelope for both (per joint) | agrees | no |
| 10 | (new) Fast programs next to the tower on today's product? | **Measure X7 now**; no change before it. If it fails: a tempo cap near the tower, MOVING at Acc 254, or a dynamics term in the guard (ask first) | raised it (M7) | — |

---

## 9. Re-check of the review, finding by finding

| finding | my probe | verdict | where it went |
|---|---|---|---|
| B1 tracker overshoots and swings back on a stale stream | `b1_probe.py` (isolated, teleop stall, holds, link loss; both planners) | CONFIRMED: 241 mrad at 4 rad/s isolated, 60 / 113 mrad teleop stalls, 130 mrad link loss (revision 1) | §1.2 BRAKE; §2.5; X6 bar. Thresholds refined (Revision 2 table) |
| M1 planner not identified | the fit log | CONFIRMED (`none` −5 ms: 6.08 ticks; `vm`/`am` not identified; `so100` = `weak`) | §0, §2.4, X1 precondition, both models everywhere |
| M2 spec text ≠ simulation | `pipelines2.py` is now the spec text | CONFIRMED; with µs arrival stamps and the grace E2 keeps 56 / 48 ms (critic: 58 with a hard `span` cut-off; 86 if it brakes there) | §1.2 |
| M3 train = run and E0 | `run_compare2.py`, 5 conditions × 2 planners | CONFIRMED: E0 ≤ E2 on lag, fingertip and train = run everywhere; no delay closes the gap | §0 recommendation, §1.9, §3, Q1/Q7 |
| M4 `v_ff`/`span` unvalidated | `setpoint_validate.py` | CONFIRMED (unvalidated: goal to the band edge) | §1.3, §2.8, §5 |
| M5 one limit set too loose for joint 1 | `envelope_per_joint.py` (3 datasets) | CONFIRMED (joint 1 p99.9 10.4 rad/s², limit 30.7) | §1.4, §4.3 |
| M6 the tracker stop is longer | `stop_tests2.py`, both planners | CONFIRMED (40–130 % longer) | §1.6, §2.6, Q4 |
| M7 program path mis-quantified | `program_path2.py` (+ `_swings`), the guard's own margin | CONFIRMED in size (up to 22 mm fingertip, 24–30 mm swept boxes); at the binding points ≤ 1.4 / 2.6 mm | §2.7, X7, Q10 |
| M8a collision residual | `residual_probe.py` | CONFIRMED, and sharper than stated: in teleop the tracker raises the armed-state acceleration 6.8 → 29.1 rad/s² (`vc`) | X11, §4.4 |
| M8b on-board teleop | read protocol §5.6 | CONFIRMED gap | §1.10 |
| M8c executor stamp keyed on the firmware build | read C5-01 text in revision 1 | CONFIRMED | §5 Datasets, Q5 |
| M8d `queue` internals | `ScheduleNR.next_row` in the sim | CONFIRMED | §1.7, §5 |
| m1 per-cycle BRAKE target | `tracker2.py` re-reads `p` every cycle | CONFIRMED | §1.2 |
| m2 goal step at the band edge | the closed-loop fuzz | CONFIRMED — and the first fix was insufficient (107 rad/s²); fixed with `Ae` | §1.4, §2.8 |
| m3 leader noise amplified | `noise_rest.py` | CONFIRMED (worse with the extrapolation: 3.7 ticks) | §2.9, X12 |
| m4 tracker raises peak acceleration | the comparison | CONFIRMED (29.8 vs 25.0 rad/s²) | §1.4 |
| m5 32-bit `isqrt` limit | `isqrt32_ok` incl. `Ae` | CONFIRMED; asserted at render time | §1.4 |
| m6 "before B18" overstated | protocol rules | CONFIRMED (append-only message after the freeze) | §5 |
| m7 E1 rejected for the wrong reasons | `windows` condition | CONFIRMED (E1 join jerk 798 vs E2 438 rad/s³ under Windows-like jitter) | §3 |
| critic's §3 reproduction | — | consistent with mine (`sim/out/tables_compare2.md`) | — |

---

## 10. Sources

Code (CONFIRMED, read in this checkout or in `ghcr.io/svendanilborodun/physical-ai-server-opi:2.41.2`, LeRobot
0.5.1): `inference/cloud_schedule.py::Schedule`; `inference/chunk_engine.py::validate_model_dir`, `ChunkEngine`;
`data_processing/data_converter.py::set_action_duration_from_fps`; `workflow/trajectory_builder.py` (`build_segment`,
`_velocity_safe_duration`); `workflow/handlers/motion.py` (`DEFAULT_MOVE_DURATION_S`, `DEFAULT_HOME_DURATION_S`,
`_tempo_scaled_duration`, `_MAX_STRETCHED_DURATION_S`, `go_to_observation_pose`); `workflow/fixture_guard.py`
(`make_guard`, `TowerGuard.margins`, `world_boxes`, `dense_samples`); `workflow/scene_fixture.py` (`TOWER_OBB_F`,
`tower_obbs_w`, the residuals, `ARM_V1`); `workflow/v1_ik.py` (`V1IKSolver`, `_FIXED`, `_AXES`, `_RZ_PI`);
`physical_ai_server/test/test_fixture_guard.py` (the nominal-frame harness reused by `program_path2.py`);
`docker/open_manipulator/feetech_arm_node.py` (`LOOP_HZ`, `WRITE_ACCELERATION`, `GOAL_SPEED_CAP_STEPS`,
`interpolate_trajectory`); `feetech_bus.py` (register map); LeRobot `scripts/lerobot_record.py::record_loop`,
`policies/rtc/action_interpolator.py`, `policies/rtc/action_queue.py`, `async_inference/configs.py::
AGGREGATE_FUNCTIONS`, `policies/act/modeling_act.py::ACTTemporalEnsembler`, `motors/feetech/feetech.py::
configure_motors`, `robots/so_follower/so_follower.py::configure`.

Papers and documents (SOURCED): Zhao et al., ACT/ALOHA, RSS 2023, arXiv 2304.13705; ALOHA
`config/puppet_modes_left.yaml`; Black, Galliker, Levine, RTC, arXiv 2506.07339; Black, Ren, Equi, Levine, arXiv
2512.05964; Liu et al., Bidirectional Decoding, arXiv 2408.17355; Black et al., π0, arXiv 2410.24164; Chi et al.,
Diffusion Policy, arXiv 2303.04137; Berscheid, Kröger, Ruckig, arXiv 2105.04830; Waveshare "ST Servo – Memory Table
Explanation"; IEC 60204-1, ISO 13850, ISO/TS 15066 via vendor summaries — references only.

Data (Hugging Face, public `lerobot/` only): `svla_so100_pickplace@v3.0`, `svla_so100_stacking@v3.0`,
`svla_so100_sorting@v3.0` (data files only), `act_aloha_sim_transfer_cube_human@27aff44a`,
`aloha_sim_transfer_cube_human@6a43d500`.

---

## 11. Commands (`PY` = the scratch venv, Python 3.13 with numpy 2.2.6, scipy, pyarrow; `S` = scratch)

```bash
# data: the public lerobot datasets' first data file (revision 1 fetched pick-place and stacking the same way)
curl -sL -o $S/data/svla_so100_sorting/data.parquet \
  https://huggingface.co/datasets/lerobot/svla_so100_sorting/resolve/v3.0/data/chunk-000/file-000.parquet
cd docs/plans/2026-12-02-smooth-motion/sim
# revision 2: the comparison (10 runs: 4 conditions + sorting, x 2 planners), raw JSON to scratch
bash run_all2.sh $PY $S/data/svla_so100_pickplace/data.parquet $S/data/svla_so100_sorting/data.parquet \
  $S/act_out/act_chunks.npz $S/out5
$PY -I summarize2.py $S/out5 out/tables_compare2.md out/compare2_summary.json
$PY -I envelope_per_joint.py out/envelope_per_joint.json $S/data/svla_so100_{pickplace,stacking,sorting}/data.parquet
$PY -I b1_probe.py $S/data/svla_so100_pickplace/data.parquet $S/act_out/act_chunks.npz out/b1_probe2.json
$PY -I summarize_b1.py out/b1_probe2.json > out/tables_b1.md
$PY -I tele_probe2.py $S/data/svla_so100_pickplace/data.parquet out/tele_probe2.json      # -> tables_tele_rule.md
$PY -I stop_tests2.py out/stop_tests2.json                                               # -> tables_stop2.md
$PY -I -W ignore program_path2.py out/program_path2.json                                 # -> tables_program_path2.md
$PY -I -W ignore program_path2_swings.py out/program_path2_swings.json
$PY -I setpoint_validate.py out/setpoint_validate.json
$PY -I noise_rest.py $S/data/svla_so100_pickplace/data.parquet out/noise_rest.json       # -> tables_noise_rest.md
$PY -I residual_probe.py $S/data/svla_so100_pickplace/data.parquet $S/act_out/act_chunks.npz out/residual_probe.json
cc -O2 -std=c11 -Wall -Wextra -shared -fPIC -o $S/libbptrack2.so c/bp_track2.c && $PY -I c/check_c_port2.py $S/libbptrack2.so out/c_port2_check.json
# revision 1 (unchanged, for its numbers): run_all.sh, summarize.py, cross_variant.py, stop_tests.py, fault_cases.py,
# program_path.py, step_reference.py, sweep_*.py, c/check_c_port.py — see revision 1's commands in git history
$PY -I tables2.py   # tables_tele_rule.md, tables_stop2.md, tables_program_path2.md, tables_noise_rest.md, tables_residual.md
```

Every JSON under `sim/out/` is below 120 KB. Scratch
(not in the repository): `/private/tmp/claude-501/-Users-svenborodun-Desktop-eduboticscode-Testre/1b35773c-86bf-4bdf-
b0cc-737fdf101a3a/scratchpad/motion-research/` — `venv/`, `data/` (three SO-100 data files), `act_out/act_chunks.npz`
(8 MB), `out5/` (revision 2's raw comparison JSON, 0.3–0.6 MB each), `out4_ema025/` (the EMA 0.25 run of §2.9),
`out_rev1/` (revision 1's raw comparison JSON, ~1 MB each, moved out of `sim/out/`).
