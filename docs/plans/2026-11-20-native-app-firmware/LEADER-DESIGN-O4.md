# O4 — The lighter V1 leader arm: design proposal (revision 2)

Status: **decided by the owner on 2026-12-12** (revision 2 of 2026-12-12, written as a proposal and folding in the
owner's answers of the same day, §1.1). The owner decided Q1–Q4 of §1.1 — Q1: STS3215 used only as position sensors,
torque off forever, which this file turns into the ST3215-C044/C046 choice (§3); Q2: the seam fix to B14's fix round;
Q3: no calibration step, a read-only „Leader prüfen“ instead (§6.6); Q4: the glitch rule decided after the
LEADER-GLITCH bench (§6.4, §10.4) — and §12's remaining question (the leader's own 6 V 2 A supply on a barrel plug,
not XT60): „yes“ (`DECISIONS-R1.md`, „Owner answers 2026-12-12 (evening)"). Folded the same day into `PLAN.md`,
`SPEC-DECISIONS.md` („Owner decisions 2026-12-12 (leader, boards, wrist camera)"), spec B (§17 lists the places) and
spec C (revision 11). Open: the §3.2 samples, the CAD, the springs' rates (§11.2).
Written against `main` `3872927d` and the B14 branch `feat/native-r2-b14` (`7de95c17`, in its fix round).
Decides PLAN §4 O4 (servo model, gear ratio, joint offsets, angle mapping to the follower, claw mapping) and closes
IDEA-B2's four checks (SPEC-B §15). English; German appears only in UI sentences.

Every claim is tagged **CONFIRMED** (a source read, a derivation checked numerically, or code run here, named) or
**PLAUSIBLE** (reasoned, not measured). Nothing here has run on a servo. Scratch scripts behind the numbers:
`/private/tmp/claude-501/s/738937023123/scratchpad/leader-o4/py/` (fk.py, grav.py, work.py, unwrap.py, balance.py).

---

## 0. The recommendation in one table

| Topic | Recommendation |
|---|---|
| Servos (owner) | **Feetech STS3215 on every leader joint, used only as position sensors** — torque off forever, chosen to turn easily by hand. |
| Variant per joint | **ST3215-C044 (7.4 V, 1:191) on joints 1, 2, 3; ST3215-C046 (7.4 V, 1:147) on joints 4, 5 and the claw** — LeRobot's SO-101 leader recipe with its 1:345 shoulder replaced by a counterbalance. Both report Model_Number 777 and read 4096 counts per joint turn, as the follower does. Same housing everywhere, so a joint's gearing can be swapped at the bench without new parts. |
| Voltage | **7.4 V class.** No easy-turning STS3215 is made for 12 V (Feetech's 12 V STS3215s are all 1:345). |
| Leader supply | **Its own regulated 6 V 2 A supply, barrel plug (5.5 × 2.1 mm) into the adapter's jack**, never XT60: the follower's 12 V XT60 supply then cannot be plugged into the leader by mistake (§8.1). Amends PLAN §2.1's "one 12 V XT60 supply per board" for the leader (question Q1). |
| Leader board | Its own **Waveshare Bus Servo Adapter (A)** (USB serial, about $5, jumper B = USB, CH343 1A86:55D3), its own USB port to the PC; ids 11–16, 1 Mbaud. |
| O8 fallback | **Still possible, no longer a plain cable swap:** the leader's chain joins the HAT's bus through a cable with a small 12 V → 6 V step-down in its power line (data and ground through). Decided only if O8 triggers (§8.2). |
| Gravity | **A torque-free, easy-turning arm does not hold itself, so the counterbalance is the primary answer:** two zero-free-length springs (joint 2 and joint 3) with a belt-held vertical reference at the elbow — balances the arm exactly in every pose (CONFIRMED numerically), sized k·a·b = 0.65 N·m (joint 2) and 0.81 N·m (joint 3), adjustable at the bench. Gear friction covers only the residual. Overhead retractor (ALOHA 2) is the fallback. |
| Geometry | The V1's kinematic chain unchanged (the URDF's frames), every link printed thin; ≈ 0.33 kg beyond the elbow and ≈ 0.44 kg beyond the shoulder (follower 1.27 kg). |
| Zero and mapping | The follower's own jig pose and provisioning (`Homing_Offset` so the jig reads 2048, the follower's windows) → **identity in calibrated joint space**; no per-kit file; **no calibration step for students** (owner Q3 = yes): a read-only „Leader prüfen“ with the leader in its printed holder. |
| Seam | The window-centred unwrap in `mapping.py` (§6.3) — **sent to B14's fix round** (owner). No glitch refusal now; a bench records real read glitches first (owner Q4: decide after the bench). |
| Claw | Limp blades moved by hand (owner), the follower's claw mechanics copied without the camera mount, a finger tab, a handle, an open stop at ≈ 0.92 rad; map = identity. |
| Provisioning | B11's `--role leader` (ids 11–16, `Max_Torque_Limit` 0, `Torque_Enable` only ever 0, read-back, power cycle); plus voltage-class checks so a 7.4 V servo never sits on a 12 V bus (§9). |
| Cost | ≈ €135 per leader (vs ≈ €330+ for a second V1 as leader). |

---

## 1. What is fixed (inputs, not decisions)

### 1.1 Owner answers of 2026-12-12 (this revision)
- **Q1 servos:** "I will use the STS3215 which have no torque, only sensor and are easy to rotate." → STS3215 on every
  joint, torque off forever; this file picks the variants (§3). The mixed 12 V set of revision 1 (1:345 on joints
  2/3 + Waveshare ST3215-HS) is dropped.
- **Q2 the seam fix:** sent to the B14 fix round, without a glitch refusal there.
- **Q3:** no calibration step; a read-only „Leader prüfen“ with the leader in a printed holder.
- **Q4 a relay rule for implausible jumps:** decided after the bench; this file adds the bench (LEADER-GLITCH).
- **Boards:** the follower stays on the Waveshare Bus Servo Driver HAT (A) (ESP32 + servo bus, our firmware); the
  leader is on the Waveshare Bus Servo Adapter (A) (USB serial, about $5) with its own USB port and its own power; O8
  (the leader on the HAT's bus, ids 11–16) stays the documented alternative.
- **O5:** the follower's wrist camera is the Innomaker U20CAM 720p; the owner designs its mount himself.

### 1.2 Earlier decisions this design keeps
- **PLAN §2.1:** a lighter copy with the same geometry; claw blades limp, moved by hand; no firmware on the leader;
  ids 11–16; the PC never writes the leader bus (only the provisioning tool does). PLAN's "12 V" for the leader's
  servos and its "one 12 V XT60 supply per board" change for the leader with this revision (§3, §8; Q1).
- **Owner Q-B2 / D-B20:** the leader is **structurally limp** (`Max_Torque_Limit` 16 = 0, RAM `Torque_Limit` 48 = 0
  after a power cycle, `Torque_Enable` 0; the arm link refuses any other leader). The owner's "no torque, only
  sensor" is the same rule. It also rules out every active leader feature (holding by the servos, a current-capped
  spring trigger as on the OMX or Koch).
- **Spec B:** B13 on `main` (`mapping.py` identity, `leader.py` fingerprint and sampling, `leader_bus.py` read-only);
  B14 on its branch (a 10 ms relay: `SYNC_READ(56, 2, 11..16)` → map → record unclamped → clamp → SETPOINT; the
  handover bound 0.30 rad at `Acceleration` 50, 0.10 rad at 254 without the tracker; PREPARE's stillness estimate,
  `LEADER_STILL_RAD_S` 0.05 rad/s, an assumption until X12).
- **Owner R6:** a V1 without a leader is an ordinary kit; the leader is an add-on.
- **The follower** (CLAUDE.md „v1_studio“, `native/protocol/arm_spec.py`): STS3215 (777) on j1/j4/j5/claw, STS3250
  (2825) on j2/j3, 12 V; EEPROM windows id1 1024–3072, id2 2048–4095, id3 2048–4095, id4 796–3300, id5 1024–3072,
  id6 2048–3072; jig = URDF zero (folded flat, j2/j3 at their window ends, claw closed) = tick 2048; signs +1;
  HOME `(0, 0.64, 0.64, 0, 0)`, claw open 0.90; two blades geared 18:19.

---

## 2. State of the art — what comparable leaders do

| Leader | Servos | Easy joints | Gravity | Gripper input | Source |
|---|---|---|---|---|---|
| **LeRobot SO-101** | 6 × STS3215 **7.4 V**: pan 1:191 (C044), **lift 1:345 (C001)**, elbow 1:191 (C044), wrist flex / roll / gripper 1:147 (C046); all torque off | lower reduction = easier to turn | gear friction only — the mix is chosen "to make sure it can both sustain its own weight and it can be moved without requiring much force" | handle + trigger | CONFIRMED: LeRobot `docs/source/so101.mdx`; SO-ARM100 README ("The leader arm is always 7.4V for the SO101", BOM, a 5 V supply) |
| **SO-100** | 6 × STS3215 1:345 **with the gears removed** | all free | none (encoders only) | — | CONFIRMED: LeRobot SO-100 guide; SO-ARM100 README ("no gear removal" in SO-101) |
| **GELLO** | Dynamixel XL330-M288-T ("the highest gear ratio offering the most resistance") | backdriven | "springs or rubber bands" where gravity is largest; ≈ 1.9 N to resist gravity without them | — | CONFIRMED: arXiv 2309.13037v2 |
| **ALOHA / ALOHA 2** | Dynamixel; ALOHA 2's leader gripper motor XL430-W250-T → lower-friction XC430-W150-T | — | ALOHA: rubber bands; ALOHA 2: passive adjustable hanging retractors on a frame — operators did better than with active compensation (1.38 vs 0.97 shapes/min) | rail gripper, opening force 14.68 N → 0.84 N | CONFIRMED: arXiv 2405.02292v1 §2.1, §2.3 |
| **Koch v1.1** (LeRobot) | 6 × XL330-M077 | — | none | gripper torque ON in current-based position mode as a "physical trigger" | CONFIRMED: LeRobot 0.5.2 `koch_leader.py` |
| **OMX** (today) | Dynamixel, joints 1–5 torque-free | — | none | trigger: −0.7 rad at 50 Hz under a 300 mA cap | CONFIRMED: CLAUDE.md Rule §2 |

Lessons: pure encoders collapse (SO-100); friction alone holds a short arm (SO-101) but costs ease on the gravity
joints; passive compensation is the established answer for longer arms (GELLO, ALOHA) and beats active compensation
(ALOHA 2); an active trigger needs torque on a leader servo — excluded here.

**LeRobot's leader → follower map** (CONFIRMED, LeRobot 0.5.2 `motors_bus.py::_normalize`): by default each joint is
normalised by the range the user swept at calibration, and `DEGREES` zeroes at the middle of that swept range. The V1
zeroes both arms on a jig instead (`tools/feetech_provision.py`: "never swept ranges"), §6.

---

## 3. Decision 1 — which STS3215, per joint

### 3.1 The variants (CONFIRMED unless tagged)
| Variant | V | Reduction | Stall torque | Weight | Price | Use here |
|---|---|---|---|---|---|---|
| ST3215-**C044** | 5–8.4 (typ. 6 / 7.4) | **1:191** | 16 kg·cm @7.4 V | 55 ± 1 g | $13.89 | **joints 1, 2, 3** |
| ST3215-**C046** | 7.4 V class (range as C044, PLAUSIBLE) | **1:147** | — | ≈ 55 g | $13.89 | **joints 4, 5, claw** |
| ST3215-C001 | 7.4 V class | 1:345 | 19.5 kg·cm @7.4 V | ≈ 55 g | $13.89 | not used (SO-101's shoulder) |
| ST3215-C018 / C047 (the follower's) | 6–12.6 | 1:345 | 30 kg·cm @12 V | ≈ 55 g | $21.99 | not used: the stiffest |

Sources: Feetech's own ST-3215-C044 specification (2025-04-15: input 5–8.4 V, 1:191, 55 g, idle current 21 mA,
backlash ≤ 0.5°, 12-bit magnetic sensor, 0.088°/count, 0–4095 = 360°, signal high 2–5 V); Seeed's Feetech hub
(C046 7.4 V 1:147, C044 7.4 V 1:191, C001 7.4 V 1:345, C047 12 V 1:345); the SO-ARM100 BOM (prices).

**Why 7.4 V.** Easy turning comes from a low reduction, and Feetech publishes the 1:147 and 1:191 STS3215s only as
7.4 V parts; the 12 V STS3215 (C018/C047) is 1:345 — the hardest of all to turn by hand (PLAUSIBLE absence from
resellers' catalogues, not a statement from Feetech). Waveshare's 12 V ST3215-HS turns faster (106 rpm vs 45), but its
reduction and model number are unpublished and it is not an STS3215 part — not chosen. A limp leader needs its servos'
electronics only, so the voltage class costs nothing in function; its consequences are the supply (§8.1), the O8
fallback (§8.2) and the spare-parts rule (§9.3).

**Why 1:191 on joints 1–3 and 1:147 on 4, 5 and the claw.** The hand drives joints 4, 5 and the claw directly
(fingers, wrist), so they get the lowest reduction, as on SO-101 and as ALOHA 2 did for its gripper. Joints 1–3 are
moved through the whole arm (a long lever, so their breakaway costs little hand force) and keep a little friction:
the base does not swing while the student works the wrist, and the counterbalance's residual error (§5.4) is held
instead of drifting. SO-101 needs 1:345 at the shoulder to hold its own weight; here the counterbalance takes that
job, so 1:191 suffices. Same housing everywhere: if LEADER-FEEL finds joints 2/3 too stiff, they become C046 with no
new part (and LEADER-STAY re-run).

**Ratio 1 to the follower (IDEA-B2 check 2): CONFIRMED.** The resolution is specified at the output (0.088°/count over
360°, absolute at power-on) for a 1:191 gearbox, which only an output-side sensor can give; LeRobot uses one
resolution (4096) for every STS3215 variant and maps SO-101's 1:147/1:191/1:345 one-to-one. Gear backlash therefore
does not enter the leader's reading.

**All variants report Model_Number 777** (CONFIRMED by practice: LeRobot's `_assert_motors_exist` refuses a motor
whose pinged model differs from the declared one, and `so_leader.py` declares the SO-101's C001/C044/C046 all as
`sts3215` = 777). So the model number cannot tell a leader servo from a follower servo; ids 11–16, register 16 = 0
and the voltage checks of §9 do.

### 3.2 The sample bench for the chosen variants (owner: kept, for C044 and C046)
Two C044 and two C046 (≈ €55), on the leader's own adapter at 6 V, about an hour:
1. **Register dump** (B9 style, regs 0–86): Model_Number (expect 777), firmware, `Max/Min_Voltage_Limit` (14/15:
   do the 7.4 V parts carry another factory value than the follower's 12 V parts? — feeds §9.2), factory
   `Protection_Current`.
2. **Protocol:** PING/READ/SYNC_READ at 1 Mbaud through `leader_bus.py`'s allowlist; the provisioning tool's writes
   (Lock, Phase bit 4, Angular_Resolution, Homing_Offset, windows, register 16) read back.
3. **4096 counts per output turn** on each variant.
4. **LEADER-LIMP** (appendix proofs §2) on each: registers 16 and 48 read 0 after a power cycle, and with
   `Torque_Enable 1` the joint still follows the hand.
5. **Breakaway torque**, torque off: a spring gauge on a 100 mm arm, 5 readings each way, per variant — the number
   §5.4's friction budget needs.
6. **The adapter at 6 V:** 10 min of SYNC_READs of six servos at 100 Hz, zero failed reads (the board's text says
   9–12.6 V; SO-101 runs it at 5 V in practice).
7. **Optional, destructive, one spare C046:** 12 V for 10 min, torque off — does it still read? (Feetech's spec lists
   over-voltage protection only above 16 V, PLAUSIBLY because the electronics survive while the motor is off; the
   rating is 8.4 V.) Tells whether a supply mix-up is fatal.

---

## 4. Decision 2 — geometry and build

### 4.1 Same kinematic chain (CONFIRMED from `public/v1-urdf/v1.urdf`)
joint1 at z 0.0502 (table = 0), joint2 0.04175 above it (shoulder 0.092 above the table); upper arm (0.1555, −0.032) =
L2 0.1588; forearm L3 0.2225; wrist joint5 at 0.07195; TCP 0.1086 beyond. Joints 2/3/4 are parallel and j3's axis is
flipped against j2's, so the forearm's absolute angle is q2 − q3. The leader copies these frames exactly, every servo
mounted in the follower's orientation (signs +1). A scaled-down leader (GELLO uses α = 0.5) would map identically,
but the servos dominate the mass and their lever arms scale only linearly, so it saves little; "same geometry" stands.

### 4.2 What changes against the follower
- **Pockets:** every pocket takes an STS3215; the follower's STS3250 pockets fit unchanged (same 45.2 × 24.7 × 35 mm
  housing, CONFIRMED). **Every structural part re-derived from the follower's CAD** (the `5dof_assembly_urdf2` export):
  same frames and horn interfaces, thin walls, low infill, hollow upper arm and forearm, no metal brackets.
- **The counterbalance** (§5): spring anchors and pulleys on link 1, link 2 and link 3, a 1:1 belt along the upper arm.
- **Mass budget (gate):** ≤ 0.35 kg beyond the elbow, ≤ 0.45 kg beyond the shoulder (the springs' sizes follow from
  these masses, so a heavier print is re-tuned, not ignored).
- **End stops** printed at every window end + ≈ 3° (j1 ±93°, j4 ±113°, j5 ±93°, j2/j3 at 0 and π + 3°, claw 0 and
  ≈ 0.92 rad): a healthy leader is then never more than 0.052 rad outside a window — below both handover bounds — so
  `leader_out_of_range` marks only a fault.
- **Handle** on link 5 (rotates with the wrist roll) and a **finger tab** on the driven claw blade (§7).
- **Base:** two table clamps (SO-101 style); no tower plate.
- **Holder** (printed, ships with the kit): holds the leader at HOME `(0, 0.64, 0.64, 0, 0)` when not in use. At
  activation the follower glides to HOME and the sync glide is then near zero; it is also the pose of „Leader prüfen“.
- **Leader jig** (printed, EduBotics bench only): fixes j1 = j2 = j3 = j4 = j5 = 0 and the claw closed (the follower's
  jig pose is held by a fixture, not by link contact — "collision-free, link1–link3 7.1 mm"; thin leader links would
  touch at another angle). Accuracy ≤ 0.5° per joint.
- **No camera** on the leader (§8.3).

### 4.3 How the student holds it
Clamped at the table edge 30–50 cm beside the follower, **facing the same way**. One hand on the handle (thumb or index
finger on the claw tab), the other on the elbow for large moves. Released, it stays (§5).

---

## 5. Decision 5 — gravity: the counterbalance is the primary answer

### 5.1 Why it is required
A torque-free arm on 1:147/1:191 gearing will not hold the V1's long links: the leader's gravity torques (shipped URDF,
FK and inertials; leader mass model below; `grav.py`, `work.py`):

| Pose | Follower j2 / j3 (N·m) | Leader j2 / j3 (N·m) |
|---|---|---|
| HOME | 0.93 / 2.20 (CLAUDE.md gives 0.934 for j2 — CONFIRMED within 1 %) | 0.36 / 0.81 |
| 245 strict-vertical IK poses over the zone (r 0.11–0.34 m, z 0.015–0.20 m) | j2 ≤ 3.19 / j3 ≤ 1.84 | j2 0.20–1.15 (median 0.64); j3 0.64–0.68 |
| worst over the windows | 4.06 / 2.20 | 1.46 / 0.81 |

Mass model (PLAUSIBLE): each follower link scaled to an STS3215 (55 g) plus a thin print — 0.44 kg beyond the
shoulder, of which 0.325 kg beyond the elbow (CoM 0.254 m from it). SO-101's stretched leader needs about 0.8 / 0.4 N·m
(hand estimate from its URDF), and its friction holds that only with 1:345 at the shoulder. And it is a **safety**
requirement, not only comfort (CONFIRMED from the specs): in TELEOP the board writes the relayed leader reading and "a
far goal is executed as is" (owner Q10), the tower guard does not cover teleop, and the collision stop reacts only on
contact — a leader that sags when released drives the follower down with it; one that creeps fails PREPARE's
stillness bar (0.05 rad/s) and activation fails.

### 5.2 The mechanism: two zero-free-length springs and a vertical reference at the elbow
- **Principle (CONFIRMED by derivation and by `balance.py`):** a link pivoting at O, its mass m at distance r, is
  balanced in every angle by a zero-free-length spring of stiffness k from a point A a distance a straight above O to a
  point B on the link at distance b, when **k·a·b = m·g·r** (the spring's torque k·a·b·sinθ equals the weight's
  m·g·r·sinθ). For the V1's planar shoulder–elbow pair (j2, j3 parallel): spring 2 from link 1 (above the shoulder)
  to the upper arm; spring 3 from a point above the **elbow** to the forearm, where "above" is kept vertical by a 1:1
  belt (a pulley fixed to link 1 on the shoulder axis, a pulley on a bearing on the elbow axis, a closed timing belt
  along the upper arm — a parallelogram in belt form). Then
  - joint 3: k₃·a₃·b₃ = M₃·g·r₃ = 0.325 kg · 9.81 · 0.254 m = **0.81 N·m**
  - joint 2: k₂·a₂·b₂ = (m₂·r₂ + M₃·L₂)·g = (0.015 + 0.052) kg·m · 9.81 = **0.65 N·m**

  and the arm's potential energy is constant over every (q2, q3) — `balance.py` finds a spread of 2·10⁻¹⁵ J over the
  full circle in both joints, i.e. exact. It holds for any base yaw (the springs act in the arm's plane, the reference
  is vertical).
- **Example sizes (PLAUSIBLE starting point, tuned at the bench):** a = 40 mm, b = 80 mm → k₂ ≈ 0.20 N/mm,
  k₃ ≈ 0.25 N/mm; peak cord force 25 N (j2) and 30 N (j3); spring travel up to 2·min(a, b) = 80 mm. Larger a, b lower
  the forces (peak ≈ k·(a + b)). Steel pins, 623 bearings as cord pulleys, heat-set inserts at the anchors.
- **Zero free length in practice:** a cord from B over a pulley at A to an ordinary extension spring lying along the
  link; the spring's initial tension and the cord length are set so its force is k·|AB| (the standard way to realise
  a zero-free-length spring from a normal one; the term means the force extrapolates to zero at zero A–B distance,
  per the counterbalance literature). **Tuning:** B has a row of holes every 5 mm along each link (adjusts b, i.e. the
  balanced torque, ±40 %), and the cord's clamp sets the zero.
- **What it does not balance:** the wrist flex (j4, up to 0.15 N·m with the claw horizontal, ≈ 0.02 N·m with the tool
  vertical) and the shift of the distal CoM when j4/j5 move. j4 rides on C046 friction; if LEADER-STAY shows the claw
  drooping from horizontal, a small torsion spring at j4 (≈ 0.1 N·m at the straight wrist) is added — not in the first
  build.

### 5.3 Alternatives
| | For | Against |
|---|---|---|
| **Springs + belt reference (primary)** | exact in every pose, inside the arm, no external part, adjustable | belt, two pulleys, two springs in the CAD; 25–30 N cord forces |
| Overhead constant-force retractor on a mast (ALOHA 2) — **fallback** | simple CAD, proven, compensates j2 and j3 at once if hooked at the distal CoM (≈ 3.2 N) | a mast and a cord at the hand; the cord leaves vertical as the arm moves: under a 0.8 m mast its angle reaches ≈ 20° at the zone's edge, a ≈ 1.2 N sideways pull toward the centre that the easy-turning base must resist — against "stays where released" |
| A joint-2 spring only (revision 1) | simplest | leaves 0.81 N·m at the elbow, far beyond 1:191 friction |
| Counterweights | trivial | ≈ 1 kg more to balance the forearm alone |
| Friction only (SO-101) | nothing to build | needs 1:345 on the gravity joints — the owner chose easy turning |
| Active holding by the servos | — | excluded (structurally limp, Q-B2) |

### 5.4 The residual and what holds it
A 20 % error in the mass model leaves 0.13 N·m at j2 and 0.16 N·m at j3 (`balance.py`); the 5 mm hole row tunes it
to about ±5 % (≈ 0.04 N·m). That residual — plus the j4 term — is what the C044/C046 friction must hold; their
breakaway torques are measured in §3.2 step 5 and LEADER-STAY proves the sum.

---

## 6. Decision 3 — joint zeros, signs, the angle mapping, the seam

### 6.1 Zero and storage
Provisioned exactly like the follower: on the leader jig, `Homing_Offset` (EEPROM 31) so every joint reads 2048 ± 4,
the follower's windows (EEPROM 9/11), signs +1. **Stored** in each servo's EEPROM and in the provisioning record
(`tools/v1_records/` + the `edu6_arm_records` upsert, `role: "leader"`). Nothing on the PC, nothing per kit.
→ **follower tick = leader tick** for the same physical pose.

### 6.2 Mapping
`mapping.py`: per joint `(scale 1, offset 0)` plus the unwrap of §6.3; the result is `action_rad` in follower joint
radians, recorded before any clamp (B14). The lighter leader and a second V1 as leader share one software contract,
so the arm link never needs to know which leader it reads. Two jigs at ≤ 0.5° each → ≤ ≈ 1° per joint between any
leader and any follower → ≤ ≈ 7 mm at the fingertip; the student's eye closes it in teleop, and only a policy moved
to another kit inherits it (LEADER-MAP bar, §10.4).

### 6.3 The seam (fix sent to B14's fix round, owner)
j2 and j3's windows end at tick 4095 = +π; a limp V1 rests on its +π stop at tick ≥ 4056 and tips forward from HOME —
where a leader is laid down. One tick past 4095 the servo reads 0. Today's identity map (`main` and the B14 branch,
CONFIRMED by running them, `unwrap.py`):

| leader j2 reading | `follower_radians` | B14 relay SETPOINT j2 |
|---|---|---|
| 4095 | 3.140 rad | 3967 |
| 0 / 30 | −3.142 / −3.096 rad | **2048** |

— during teleop a 1919-tick step from 2.94 rad to 0, swept back over the camera tower, and −π recorded. **The fix:**
take each reading as the representative nearest its window's centre, `t' = c + ((t − c + 2048) mod 4096) − 2048`,
`c = (lo + hi) // 2`: identity inside every window, correct 3° beyond both ends (CONFIRMED over all six windows);
j2 tick 30 → 3.188 rad → clamped to 3967. The flip moves to the middle of each joint's unreachable arc (j2/j3 at tick
1023, the arm folded into its own base). Same rule in the on-board table if O8 triggers.

### 6.4 Clamp or refuse
Spec B's rule stays: the relay **clamps**, the recorded action stays **unclamped**, PREPARE **refuses** beyond the
handover bound (`leader_out_of_range`). The end stops keep a healthy leader within 3° of every window, so a refusal
marks a fault. **No glitch refusal now** (owner Q4: decide after the bench): LEADER-GLITCH (§10.4) records how often a
real leader read fails, arrives corrupt or jumps, and the owner decides a rule from that record.

### 6.5 Signs and order
Leader id 10 + k ↔ follower joint k; signs +1 by mounting; checked per leader with VR1 (order) and VR3 (signs) on
ids 11–16.

### 6.6 „Leader prüfen“ instead of a calibration step (owner Q3 = yes)
No calibration for students. On the System page the student lays the leader into its holder; the page reads the
fingerprint and one sample (PREPARE's reads — no motion, nothing written) and compares the mapped pose with HOME
(0.05 rad per joint; the holder is not a precision jig). Sentences:
„Lege den Leader-Arm in seine Halterung und drücke dann „Leader prüfen“.“ ·
„Der Leader-Arm ist richtig eingestellt.“ ·
„Der Leader-Arm weicht an Gelenk {n} um {grad} Grad ab. Bitte wende dich an deine Lehrkraft.“
A leader that fails is re-provisioned by EduBotics.

---

## 7. Decision 4 — the claw
- **Mechanics:** the follower's claw copied (two rotating blades, the 18:19 gear, `RL_joint` read by servo 16) —
  **without the follower's wrist-camera mount** — with a C046 at the claw. Blades **limp, moved by hand** (owner): a
  finger tab on the driven blade, the handle on link 5. Bar ≤ 1 N at the tab (ALOHA 2's 0.84 N as the reference).
- **No return spring, no active trigger.** An active trigger needs torque on a leader servo (excluded). A return
  spring would open the follower's claw whenever the student lets go, dropping what it carries; limp blades stay
  where left, so a grasp holds hands-free while the follower squeezes at its 150 torque floor.
- **Open stop at ≈ 0.92 rad** (the open command 0.90 + 1°): recordings stay inside the band programs and inference use
  (0…0.90), not the follower's full window (1.5708). Closed = blades touching = tick 2048 (jig).
- **Map:** identity. IDEA-B2's "two-point map" and appendix proofs §4.1's "16-point table" are the general forms for a
  claw whose travel differs from the follower's; with copied mechanics both are the identity. The on-board table keeps
  its slot.
- Follower note (not O4): LeRobot lowers the SO-101 follower gripper's limits "to avoid burnout" when it squeezes for
  long (CONFIRMED, `so_follower.py`); VR5's bench should include a 2-minute squeeze at the V1's 150.

---

## 8. Decision 6 — electrical and bus

### 8.1 The design: two boards, two USB ports, two supplies, two plugs
```
PC ── USB ── Driver HAT (A), our firmware ── bus, ids 1–6 (follower) ── 12 V supply, XT60 only (fuse)
PC ── USB ── Bus Servo Adapter (A), jumper B ── bus, ids 11–16 (leader) ── 6 V supply, 5.5 × 2.1 mm barrel only
```
- **The adapter** (CONFIRMED unless tagged): Waveshare Bus Servo Adapter (A) — a USB-to-serial bridge onto the
  half-duplex Feetech TTL bus, no MCU, no firmware; jumper at **B = USB** (A = UART header); power in through a 5.5 ×
  2.1 mm jack or a screw terminal; ST/SC servos. USB bridge CH343, VID:PID **1A86:55D3** — the V1's adapter today
  (`ARM_USB_IDS`), B13's discovery candidate. About $5 (owner); the SO-ARM100 BOM lists it at $10.60.
- **Its USB port** to the PC or the kit's hub. The arm link opens it read-only (`leader_bus.py`, PING/READ/SYNC_READ);
  only the provisioning tool writes on it. The ports are told apart by protocol (the HAT answers HELLO, the adapter's
  servos answer a ping of 11–16), never by COM number.
- **Bus:** ids 11–16, 1 Mbaud (Feetech default), `Return_Delay` 0, Response_Status_Level 1.
- **Supply:** **a regulated 6 V 2 A supply** with a 5.5 × 2.1 mm barrel plug into the adapter's jack. 6 V sits inside
  the servos' 5–8.4 V rating with margin on both sides and is a standard supply value (7.4 V supplies are rare; any
  regulated 6.0–7.5 V supply would do); SO-101 runs the same adapter at 5 V (CONFIRMED, SO-ARM100 BOM). The servos are
  fed from the adapter's input; its USB port powers only the bridge (PLAUSIBLE: the input "should match servo voltage",
  Waveshare wiki). Six limp servos draw ≈ 21 mA each idle (C044, CONFIRMED) → ≈ 0.15 A; 2 A leaves margin.
- **The plug rule (why not XT60):** the follower's supply is 12 V and must never reach a 7.4 V servo. The follower
  takes power **only through its XT60** (its jack and screw terminal stay empty, KIT-ASSEMBLY), the leader **only
  through the barrel jack** (its screw terminal stays empty), so neither supply fits the other board. The HAT's own
  5.5 × 2.5 mm jack would loosely take the leader's 2.1 mm plug: it gets a blanking plug (feeding 6 V into the follower
  is harmless, but confusing). Both supplies labelled with their board.
- **Isolation and hot-plug (B2d):** separate supplies; the only shared ground is the PC's USB ground. Plugging the
  leader's USB or 6 V must not disturb the follower (B2d's bars). The arm link re-scans every 2 s (`leader_ok`); a
  leader unplugged in teleop → the relay sends nothing → `teleop_lost` after `T_STREAM` 1 s; the follower holds.
- **Cables:** the follower's daisy-chain routing copied, slack loops at j1, j2, j3; the adapter on the leader's clamp
  base with strain relief; no cable past the handle; the belt and springs (§5) routed clear of the servo cable.

### 8.2 The documented alternative: O8 — the leader on the follower HAT's bus
Only if B17's teleop-lag bench fails on the slow laptop and the owner confirms (PLAN §4 O8, spec B B17).
- **With 7.4 V leader servos it is no longer a plain cable swap:** the HAT's bus carries 12 V, above the servos' 8.4 V
  rating. **Answer:** a short "leader bus cable" with a small 12 V → 6 V step-down module (≈ 1 A) in its power line;
  ground and data pass straight through, so the leader's servos see 6 V and share the HAT's data line and ground
  (PLAUSIBLE: the servos' data input accepts 2–5 V highs, CONFIRMED from the C044 spec; the HAT's data level is read on
  a scope at the bench). The leader's adapter, USB cable and 6 V supply are then left out; ids stay 11–16. A normal
  servo cable from the leader to the HAT is the one thing that must never be used — the leader bus cable gets a keyed
  or differently coloured connector at its HAT end.
- **Software:** firmware `BP_FEATURE_ONBOARD_TELEOP` (appendix protocol §5.6: `SYNC_READ(56, 2, 11..16)` in the
  HAT's cycle, the generated per-joint table with the §6.3 unwrap, the write mask never including 11–16) and the arm
  link's switch (no leader COM port); one clock for leader and follower stamps.
- **Costs:** ≈ 0.2 A more from the follower's supply through the step-down; 12 servos per cycle (B1's bar covers 12);
  a leader fault sits on the follower's bus (OD-E5). Hot-plugging the leader onto a live HAT bus can dip the
  follower's rail and reset follower servos (PLAUSIBLE; research F6: the arm falls) — the O8 runbook says "connect the
  leader only with the 12 V off", and B2d gains an O8 variant. Which HAT connector takes the cable is read off the
  board at the bench.
- **Alternative for O8 kits:** 12 V servos on the leader (the follower's 1:345 C018/C047) — a plain cable swap, but the
  stiff gearing the owner rejected. Not recommended.

### 8.3 The wrist camera (O5)
The follower's wrist camera (Innomaker U20CAM 720p) and its mount are the owner's design. The leader carries no
camera and its claw copy leaves the mount out, so nothing here touches O5's mass, cable or the tower guard's arm model.

---

## 9. Decision 7 — provisioning

### 9.1 Torque disabled, as B11 specifies
`tools/feetech_provision.py --role leader` (owner Q-B2 = a; the owner's "no torque, only sensor"): ids 11–16; the
follower's sequence with exactly one value changed — `Max_Torque_Limit` (16) = `LEADER_MAX_TORQUE` 0, a literal, no
option — so the servo cannot produce output even if `Torque_Enable` were set; `Torque_Enable` is only ever written 0;
register 48 never written (the servo copies 16 into it at power-on, hence the German end line asking for one power
cycle of the leader's supply); mode 0, Phase bit 4 clear, Angular_Resolution 1, the jig offset, the follower's
windows, `Return_Delay` 0, `Lock 1`, the read-back pass. Refused with `--transport board` and when ids 1–6 answer,
before any write. `assign-id --from N --to M` gives each new servo its id 11–16 **before assembly** (connectors are
hard to reach later, as LeRobot's SO-100 guide warns).

### 9.2 The identity and voltage checks
- **Bus identity** (unchanged): ids 11–16 answer, model ∈ `LEADER_ACCEPTED_MODELS`, the windows, register 16 = 0,
  register 48 = 0, `Torque_Enable` 0 — appendix protocol §6.5, at every PREPARE; ids 1–6 on the leader port →
  `follower_on_leader_port`. With no second V1 as leader planned, `LEADER_ACCEPTED_MODELS` narrows to **{777}**
  (an STS3250 on the leader would mean a stiff servo — refusing it is right).
- **New, supply voltage (a READ, fits the read-only bus):** `Present_Voltage` (62, ×0.1 V) of every leader servo must
  lie in 5.0–8.4 V — at provisioning (refused before any write, German sentence naming the 12 V supply) and in the
  fingerprint at PREPARE (new fp code `voltage`). Catches the follower's 12 V supply on the leader (if the servos
  survive it, §3.2 step 7) and a dying 6 V supply.
- **New, voltage class (PLAUSIBLE, needs §3.2 step 1):** if the factory `Max_Voltage_Limit` (14) differs between 7.4 V
  and 12 V parts, the provisioning tool refuses a 7.4 V servo in the follower role (`--arm v1`) and a 12 V servo in the
  leader role — the spare-parts rule in software. A matching boot-probe check on the HAT is a later firmware item.
- **The record:** `role: "leader"`, a `leader_design` key (e.g. `"a"`) and each servo's model and firmware, outside
  `record_checksum` like `role` and `profile_id`.

### 9.3 A leader servo never becomes a follower spare
All variants report 777, so on top of §9.2: leader servos carry a coloured dot (C044 green, C046 blue) and their id
label, and leader spares are kept apart; a 7.4 V servo on the follower's 12 V bus is over its rating.

---

## 10. Decision 8 — what changes in software, and the benches

### 10.1 Code
| File | Change | When |
|---|---|---|
| `native/armlink/edubotics_armlink/mapping.py` | the window-centred unwrap (§6.3) | **B14's fix round (sent)** |
| `native/protocol/arm_spec.py` (+ `render.py`, generated files) | `LEADER_ACCEPTED_MODELS` = {777}; `LEADER_VOLTAGE_RANGE_DV` (50, 84); `LEADER_JOINT_LIMITS_RAD` stays = the follower's, deliberately | with the leader's first build |
| `native/armlink/edubotics_armlink/leader.py` | the `voltage` fingerprint check (one READ of reg 62 per servo at PREPARE) | same |
| `native/armlink/edubotics_armlink/texts_de.py` | the sentence for `leader_fingerprint`/`voltage`, e.g. „Am Leader-Arm liegt die falsche Spannung an. Bitte nur das Netzteil des Leader-Arms anschließen.“ | same |
| `tools/feetech_provision.py` | the voltage refusal before any write; the reg-14 class check (if §3.2 shows it); `leader_design` key | B11 |
| firmware O8 branch | the unwrap in the generated table | only if O8 triggers |
| none | a relay glitch rule | after LEADER-GLITCH (owner Q4) |

### 10.2 Documents to amend when the owner accepts
PLAN §2.1 (the leader row: STS3215 C044/C046 used as sensors, 7.4 V class; the power row: the leader's own 6 V supply
on a barrel plug), appendix proofs §4.1 ("12 V" → the 7.4 V class; the map, the claw, the models answered), appendix
protocol §6.5 (`{777}`, the `voltage` check) and §5.6 (the unwrap), spec B B11 (voltage refusal, record key) and §15
IDEA-B2 (closed: SO-101's recipe with a counterbalance instead of the 1:345 shoulder; checks 1–4 answered here and in
§3.2), B17/X12 (run on this leader). Spec C: the O4 row („Leader prüfen“, no calibration step), C5-01 (its O4 gate is
met by the identity map; **no leader field in the dataset stamp** — the action is defined in follower radians and
every leader shares one map; a future non-identity map would put its hash into MD9's stamp), C5-02 (the holder makes
the sync glide short), C5-09 (the leader's pictures need its meshes; the V1's stand in until the CAD exists).

### 10.3 Tests (CI, deps-free)
- `test_native_armlink_leader.py::Seam` — the B14 fix round's test (j2/j3 readings across the seam stay near π; every
  in-window tick unchanged).
- `LeaderFingerprint::test_voltage_outside_the_leader_band_is_refused` (sim servos reading 12.0 V → `voltage`, no
  write); `LeaderRole::test_leader_refused_on_a_12_volt_bus_before_any_write`.

### 10.4 Bench gates (new rows marked new; bars are proposals, PLAUSIBLE)
| Gate | Procedure | Bar |
|---|---|---|
| Samples (new) | §3.2 on C044 and C046 | as §3.2 |
| Mass (new) | weigh each printed link with its servo | ≤ 0.35 kg beyond the elbow, ≤ 0.45 kg beyond the shoulder |
| LEADER-LIMP (B11) | appendix proofs §2 on the built leader | registers 16 and 48 = 0; every joint follows the hand |
| **LEADER-BALANCE** (new) | springs off: hold each of 10 poses with a spring gauge at the wrist, record the holding force; springs on: tune b until the force is minimal | the tuned residual ≤ 0.05 N·m at j2 and j3 over the 10 poses |
| **LEADER-FEEL** (new) | spring gauge at the handle and the claw tab, each joint moved alone, 5 readings | ≤ 3 N per joint at the handle; ≤ 1 N at the tab |
| **LEADER-STAY** (new) | release at 20 poses (holder/HOME, the zone's corners at grasp and hover height, the outer edge, upright, claw horizontal); log 10 s | drift ≤ 0.02 rad per joint in 10 s, speed ≤ 0.01 rad/s after 1 s (5× under the stillness bar); never a sag |
| **LEADER-MAP** (new) | leader and follower (limp) in the same three pose fixtures (jig, HOME holder, a far block); the leader alone in its holder | mapped leader − follower ≤ 0.02 rad per joint (≈ 8 mm at 0.4 m); holder reads HOME ± 0.05 rad |
| **LEADER-SEAM** (new) | in teleop, lay the leader forward onto its j2/j3 stops, follower at HOME, hand on the 12 V switch | the follower follows to ≤ 2.94 rad and never steps back toward 0 |
| **LEADER-GLITCH** (new, owner Q4) | 2 h of the arm link's leader reads at 100 Hz: at rest, slow moves, fast flicks, the USB hub loaded by both cameras; log failed reads, bad checksums, missing servos and every read-to-read jump > 0.1 / 0.5 rad | no bar: a record; the owner decides the relay rule from it |
| B2d | appendix proofs §2 with the 6 V leader supply; plus the O8 variant (step-down cable, 12 V off while connecting) | no follower reset; dip ≤ 0.5 V |
| X12, V1-LAG | appendix proofs §2.1/§2 on this leader | as specified (they also set `LEADER_STILL_RAD_S`) |
| VR1 / VR3 (leader) | order and signs on ids 11–16 | all match |

---

## 11. Decision 9 — bill of materials and build sequence

### 11.1 BOM per leader (rough, € ≈ $)
| Item | Qty | ≈ € each | Source of the price |
|---|---|---|---|
| ST3215-C044, 7.4 V, 1:191 — joints 1, 2, 3 | 3 | 13 | SO-ARM100 BOM $13.89 (CONFIRMED) |
| ST3215-C046, 7.4 V, 1:147 — joints 4, 5, claw | 3 | 13 | SO-ARM100 BOM $13.89 (CONFIRMED) |
| Waveshare Bus Servo Adapter (A) | 1 | 5 | owner ≈ $5 (SO-ARM100 BOM $10.60) |
| regulated 6 V 2 A supply, 5.5 × 2.1 mm barrel | 1 | 9 | PLAUSIBLE |
| USB-C data cable 1 m | 1 | 5 | PLAUSIBLE |
| 3-pin servo cables (usually with the servos) | 6 | 0.5 | PLAUSIBLE |
| extension springs (≈ 0.2–0.25 N/mm, ≥ 80 mm travel) | 2 (+2 spare rates) | 2 | PLAUSIBLE |
| GT2 closed belt (≈ 360 mm) + 2 pulleys + 623 bearings + Dyneema cord + steel pins | 1 set | 10 | PLAUSIBLE |
| PETG/PLA filament (links, handle, tab, holder) | ≈ 0.35 kg | 8 | PLAUSIBLE |
| M2/M3 screws, heat-set inserts | 1 set | 4 | PLAUSIBLE |
| table clamps | 2 | 4 | SO-ARM100 BOM $9 for 4 (CONFIRMED) |
| **Total** | | **≈ €135** | |

For O8 kits only: one leader bus cable with a 12 V → 6 V step-down (≈ €5–8). EduBotics bench only (once): the leader
jig (printed) and the §3.2 samples (≈ €55). A second V1 as leader would cost ≈ €300–340 in servos alone.

### 11.2 Build sequence
1. **Samples** (§3.2) on C044 and C046; set `LEADER_ACCEPTED_MODELS` and the voltage numbers.
2. **CAD** from the follower's export: same frames, STS3215 pockets, hollow links, end stops, handle, claw tab without
   the camera mount, the counterbalance (anchors with hole rows, the belt pulleys), clamp base, holder, leader jig.
3. **Print, weigh** (mass gate); recompute k·a·b from the weighed masses (§5.2's two formulas).
4. **Ids:** `assign-id` each servo to 11–16 on the adapter before assembly; colour dot + id label.
5. **Assemble** with every servo in the follower's orientation; fit the belt and springs.
6. **Provision** on the leader jig (`--role leader`, 6 V supply); power-cycle; LEADER-LIMP.
7. **Tune and check:** LEADER-BALANCE, then VR1/VR3, LEADER-FEEL, LEADER-STAY, LEADER-MAP, LEADER-SEAM, LEADER-GLITCH,
   B2d.
8. **With the HAT follower:** X12 and V1-LAG (B17); the owner's sign-off; C5-01's leader gate opens.

---

## 12. Remaining owner question

| # | Question | Recommendation |
|---|---|---|
| **Q1** | The leader's power: its own **6 V 2 A supply on a 5.5 × 2.1 mm barrel plug** (deliberately not XT60, so the follower's 12 V supply cannot be plugged into the 7.4 V leader) — this amends PLAN §2.1's "one 12 V XT60 supply per board" for the leader. Agree? | **Yes.** **Answered by the owner 2026-12-12: yes** (`DECISIONS-R1.md`, „Leader supply"; PLAN §2.1 amended). |

Owner actions (not questions): order the §3.2 samples (2 × C044, 2 × C046, ≈ €55); the leader CAD (or delegate it).
Decided here and reversible at the bench: C044 on joints 1–3 (C046 if they feel stiff), the springs' exact rates, the
j4 torsion spring only if needed, the mast retractor only if the springs fail, the claw stop at ≈ 0.92 rad, no claw
return spring, the clamp base, the holder. O8's step-down cable is decided only if O8 triggers.

---

## 13. Sources
- LeRobot SO-101 guide — https://huggingface.co/docs/lerobot/so101 ; SO-100 guide — https://huggingface.co/docs/lerobot/so100
- TheRobotStudio SO-ARM100 README and BOM — https://github.com/TheRobotStudio/SO-ARM100 ; SO-101 URDF
  `Simulation/SO101/so101_new_calib.urdf`
- LeRobot 0.5.2 source: `motors/motors_bus.py`, `motors/feetech/tables.py`, `teleoperators/koch_leader/koch_leader.py`,
  `teleoperators/so_leader/so_leader.py`, `robots/so_follower/so_follower.py`
- Feetech product specification ST-3215-C044 (2025-04-15) — https://akizukidenshi.com/goodsaffix/ST-3215-C044%20SEPC.pdf
- Seeed Feetech servo hub — https://wiki.seeedstudio.com/feetech_servo/
- Waveshare ST3215 — https://docs.waveshare.com/ST3215_Servo ; ST3215-HS — https://www.waveshare.com/wiki/ST3215-HS_Servo_Motor ;
  Bus Servo Adapter (A) — https://www.waveshare.com/wiki/Bus_Servo_Adapter_(A)
- STS3250 listing — https://openelab.io/products/feetech-sts3250-c001-ttl-servo
- GELLO — https://arxiv.org/html/2309.13037v2 ; ALOHA 2 — https://arxiv.org/html/2405.02292v1
- Zero-free-length spring balancing: Deepak & Ananthasuresh, static balancing of planar linkages with
  zero-free-length springs and no auxiliary links (2012) — https://mecheng.iisc.ac.in/suresh/me254/HandoutsPapers/J68SangameshJMR.pdf ; the
  counterbalance-arm patent US 7428855 (force proportional to the A–B distance)
- Repo: `physical_ai_tools/physical_ai_manager/public/v1-urdf/v1.urdf`, `native/protocol/arm_spec.py`,
  `native/armlink/edubotics_armlink/{mapping,leader}.py` (main `3872927d`), `link.py`/`teleop.py` on
  `feat/native-r2-b14` (`7de95c17`), `tools/feetech_provision.py`, CLAUDE.md „v1_studio“, PLAN §2.1/§4, SPEC-DECISIONS
  IDEA-B2/MD9/R6, SPEC-B B11/B13/B14/B17/§15, appendix proofs §2/§4.1, appendix protocol §5.6/§6.5, SPEC-C row O4,
  C5-01/C5-02/C5-09, research 02 §3.5, DECISIONS-R1 (2026-12-12).
