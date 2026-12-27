# EduBotics native app + arm firmware: the plan (2026-11-24, owner answers folded in)

Status: **plan with every owner decision of 2026-11-24 folded in, including the Q&A that followed
`VERIFICATION.md`; ready for the architect.** It is split into three specs (§8). Evidence for every
technical claim is in `FINDINGS.md`, the four reports under `research/` and `VERIFICATION.md` (which
corrects some of them); this file does not repeat it. Where this plan and `BRIEF.md`, `FINDINGS.md` or a
report disagree, this plan wins. **[owner]** marks an owner decision.

**Review-round decisions 2026-11-28 (owner, `SPEC-DECISIONS.md` R1–R15):** they amend §2.1 („Provisioning": new followers through the HAT's USB socket before SW1 is glued; „Stop button": the BOOT key stops and holds), §2.2 (unsigned pilot with a per-PC Smart App Control / AppLocker check), §2.3 (iPad mode: pairing secret, maintenance only on the PC), §2.4 („Link loss in a program": torque off after 5 minutes without a heartbeat instead of a damped release; a V1 without a leader activates to HOME only) and §2.5 (kit state per PC; no rosbridge call timeout). Where they differ from this plan, they win.

**Motion design (2026-12-02, owner: „Yes" to the staged plan of `docs/specs/2026-12-02-smooth-motion/RESEARCH.md` revision 2, `SPEC-DECISIONS.md` MD1–MD14):** it amends §2.5 „Inference" now (the rail message carries the next row; the board interpolates each row forward from its arrival stamp; nothing buffered beyond one row). It amends §2.4 „A goal far from the last one" (Q10) and spec B's D-B8 (`Acceleration` 50) only conditionally: `Acceleration` 254 in teleop and setpoint mode after hardware gates X1 and X8 and the owner's sign-off; the board tracker, built and verified now behind one switch, switched on only by X1's rule — and only then is a far goal executed through the tracker instead of as is. Deliberate stops stay HOLD_COMMANDED. O9 (the chunk blend), M18 and R18 are kept. X7 (program legs next to the camera tower) is measured on today's V1 now.

**Cut point amended 2026-12-07 (owner: „Yes proceed“ to the cut from `v2.41.9`, `SPEC-DECISIONS.md` Q1-E; for the cut it replaces every release-number note below):** after 2.41.6, three more releases shipped from `main`: 2.41.7 (the black live picture fix, tagged but never released), 2.41.8 (the Kamera-Tafel resting on the table, with 2.41.7's fix) and 2.41.9 (the security round and the camera stream reader). **`release/2.41` is cut from `v2.41.9`** (`f005474c`), on 2026-12-07. Wherever a note below names the cut, the cut tag or something recorded from that tag (`A-BRANCH-CUT`, C4-00's legacy-client recording, spec C's reference image), read `v2.41.9`; what it says 2.41.5 and 2.41.6 contain stays true. WP-A8 is in `v2.41.9` too.

**Round 1 amendments (owner, 2026-12-08 and 2026-12-10; `SPEC-DECISIONS.md` „Round 1", spec revision 9):** §2.4
„Link loss in a program" as amended by R5 now reads: torque off 300 s after the later of the last heartbeat and the
last successful energise (D1), a servo that refuses it asked again once a second (Q1). `main` is a cloud-only line at
3.0.0 since C4-00 merged (2026-12-11; tags `v3.0.N`, no client); the WSL product ships 2.41.x from `release/2.41`; the
first native version is decided at C7-01 (4.0.0 recommended). The live pictures run at 15 a second by default
(OD-CAM-5).

**Data-pipeline review (owner, 2026-12-11: „take all recommendations"; `DATA-PIPELINE-REVIEW-SUMMARY.md`,
`SPEC-DECISIONS.md` „Revision 10", spec revision 10):** the native recorder records V1 datasets at h264 CRF 21
`tune=psnr` `veryfast` on LeRobot 0.6.1 while training and inference stay on 0.5.1 — **Rule §5 is amended** for that
gap, behind a cross-version training fence (N3); a resumed dataset keeps its own encoder profile (N6); V1 datasets carry
a per-frame timing column (N5). Cameras are bound to their device link and the capture is made faithful (N1; spec C
C4-10b, C4-10c). The teleop handover bound follows the servos' acceleration register and the sync glide waits for a
still leader (N2). A move is one rail message and „Stopp" stops along the path (N4). **O10 is decided:** the collision
stop also covers every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) — programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — once the X11 bench run
shows no false trips on all of them; Cloud-Inferenz stays outside it (N7; the scope is the owner's answer (a)). F-11, device names, exact decode goldens and the Cloud-Inferenz upload rule follow the measurements
(N8). The same day the owner decided F9 without a measurement gate: inference drives the arm exactly as recording
did, the two-row message on every robot (the OMX in 2.41.10). The fleet (2.41.10) and the cloud (v3.0.1) get their
own fixes outside this plan.

**Leader, boards and wrist camera (owner, 2026-12-12; `LEADER-DESIGN-O4.md` revision 3, `SPEC-DECISIONS.md` „Owner
decisions 2026-12-12 (leader, boards, wrist camera)"):** O4 is decided (§2.1 „Leader arm", §4): the leader's servos
are Feetech STS3215 used only as position sensors, torque off forever — **ST3215-C001 on all six** (owner, the same
night: „note down for the leader only C001 servos"), a 7.4 V class part (CONFIRMED, Feetech's page), PLAUSIBLY 1:345,
the stiffest STS3215 gearing, so how easily it turns is the risk LEADER-FEEL judges —; two zero-free-length springs
carry the arm's weight; zero on the follower's jig, identity mapping, nothing stored per
kit; no calibration step, a read-only „Leader prüfen“ instead; no stand-in second V1 for now. **The leader gets its own
6 V supply on a barrel plug, not XT60** (§1, §2.1 „Power"), so the O8 fallback needs a 12 V → 6 V step-down cable
(§4). The boards are confirmed (§2.1). O5's camera is the Innomaker U20CAM 720p; the owner designs its mount (§2.1
„Cameras", §4). Where they differ from this plan, they win.

**Release numbers, final (2026-11-30, owner: „2.41.5 after the other release“ and „Hold the cut, ship 2.41.6“, `SPEC-DECISIONS.md` Q1-D; for reading this file it replaces every older release-number note below):** 2.41.1 was the arm check's stillness fix, 2.41.2 the tower-camera probe fix, 2.41.3 the skippable arm check, 2.41.4 the Kamera-Tafel hand lens step, each shipped alone. **Phase 0 (spec A) is 2.41.5.** The dataset-timing change (`docs/specs/2026-11-30-dataset-fidelity/`, D6) ships from `main` as **2.41.6**, and **`release/2.41` is cut from `v2.41.6`**. Wherever the text below names a number for Phase 0's release or tag, read 2.41.5; wherever it names the cut, the cut tag or something recorded from that tag (`A-BRANCH-CUT`, C4-00's legacy-client recording, the transcripts' reference image), read 2.41.6; wherever it names the release before Phase 0, read 2.41.4. WP-A8 ships in 2.41.5 and so is in `v2.41.6`.

**Release numbers amended a third time 2026-11-29 (owner: „do a new release“, `SPEC-DECISIONS.md` Q1-C):** the skippable arm check (the camera measured alone) shipped alone as **2.41.3** (PR #72); Phase 0 ships as **2.41.4**, and `release/2.41` is cut from `v2.41.4`. In the notes and text below, read every „2.41.3“ that names Phase 0's release, its tag or the cut as „2.41.4“, and every release they name before Phase 0 as „2.41.3“.

**Release numbers amended again 2026-11-28 (owner: „do the release so students get the fix“, `SPEC-DECISIONS.md` Q1-B):** the tower-camera probe fix shipped alone as **2.41.2**; Phase 0 ships as **2.41.3**, and `release/2.41` is cut from `v2.41.3`. In the note below, read every „2.41.2“ as „2.41.3“, and every release it names before Phase 0 as „2.41.2“.

**Release numbers amended 2026-11-26 (owner, `SPEC-DECISIONS.md` Q1-A):** the arm-check stillness fix shipped alone as **2.41.1**; Phase 0 ships as **2.41.2**, and `release/2.41` is cut from `v2.41.2`. Every „2.41.1" below that names Phase 0's release or the cut reads „2.41.2".

Proof status, stated once: nothing here has run on Windows, on an iPad or on a robot. Every such claim
has a named test (16 Windows spikes: S0–S5, S7–S14, S16, S-J in `research/03` §15; 13 bench scripts
B1–B13 in `research/02` §10). The owner allowed Windows spikes on GitHub Actions under a standard account
on spike branches only, and has a provisioned V1, parts for a second V1, a HAT (A) and a locked-down
Windows PC for bench work.

---

## 1. Target in one paragraph

One arm family, the EduBotics **V1**: a follower and a **lighter leader copy** [owner]. The **follower**
sits on a **Waveshare Bus Servo Driver HAT (A) running our firmware**; the **leader** sits on a **plain
Waveshare Bus Servo Adapter (A)**, has no firmware and is read by the PC [owner]. Both are on USB to the
PC, each with its own supply: the follower 12 V through its XT60, the leader its own 6 V through a barrel plug
[owner, 2026-12-12]. A **native Windows 11 app** [owner] (no WSL, no Docker, no ROS)
shows the React interface in a WebView2 window hosted by Python (pywebview) [owner] and runs a ROS-free
Python engine that reuses today's recorder, Daten, Roboter Studio and Cloud-Inferenz code. Teleop goes
**leader adapter → PC → follower board** [owner]. All **real-time** arm safety (limits, watchdogs,
collision stop) lives on the follower's board; planning, IK, floor and tower checks stay in the engine.
Wi-Fi is not used at all [owner]; Bluetooth is built in from the start and switched on once its proofs
and the legal check pass [owner]. The cloud is unchanged except where a decision below names a change.
The OMX and the WSL/Docker/ROS stack are retired at the end.

```
Student PC (Windows 11 x64)                               Arm kit
┌──────────────────────────────────────────────┐   USB    ┌──────────────────────────────────────────┐
│ Host (Python, pywebview): window, supervisor, │◄───────►│ FOLLOWER: HAT (A), our firmware, ids 1–6  │
│  self-updater, sandbox start                  │         │  boot read-only, keep holding             │
│  ├─ WebView2: React UI (named changes only)   │         │  100 Hz loop, setpoint/waypoint executor  │
│  ├─ Engine (CPython 3.13, ROS-free)           │         │   (integer ticks, µs), stop generator     │
│  │   rosbridge subset + HTTP, login-protected │         │  every driver guard + full EEPROM check   │
│  │   recorder · Daten · Studio · cloud client │         │  tracking-error / wrong-way watchdog      │
│  │   System page (/api/system contract)       │         │  gravity-compensated collision stop       │
│  ├─ Arm link process: both COM ports,         │         │  link watchdog, health stream             │
│  │   teleop relay ~100 Hz, state to engine    │   USB    ├──────────────────────────────────────────┤
│  ├─ Capture process: tower + wrist camera     │◄───────►│ LEADER: plain Bus Servo Adapter (A),      │
│  ├─ Daten sidecar + workers                   │         │  ids 11–16, no firmware; read by the PC,  │
│  └─ Student code: AppContainer + Job Object   │         │  never written (except by the EduBotics   │
└──────────────────────────────────────────────┘         │  provisioning tool)                       │
   │ HTTPS (unchanged)            ▲ optional, IT-enabled: └──────────────────────────────────────────┘
   ▼                              │ iPad browser as the station's screen
 Cloud API · RunPod · Modal · Supabase · Hugging Face      Bluetooth (later, follower only): identify,
                                                           status, setup, updates, iPad remote
```

---

## 2. Decisions

### 2.1 Hardware
| Topic | Decision |
|---|---|
| Follower board | **The Waveshare Bus Servo Driver HAT (A) is the final follower board. There is no custom-board track.** [owner] Its weak points are permanent and get fixed mitigations: the bus-bypass slide switch SW1 glued to the ESP32 position; an inline fuse and an XT60-only supply (never the barrel jack); firmware that keeps holding when opening the COM port resets the chip. Bluetooth stays 4.2. |
| Leader board | **A plain Waveshare Bus Servo Adapter (A)** (CH343, today's V1 adapter), no MCU, no firmware. The arm-link process reads the leader bus directly; it never writes to it. Only the EduBotics provisioning tool writes there. [owner] Both boards confirmed by the owner on 2026-12-12 (the follower on the HAT (A) with our firmware, the leader on its own Adapter (A), about 5 USD, jumper B = USB, its own USB port). |
| Roles | Follower ids 1–6 on the HAT; leader ids 11–16 on the adapter. The arm link tells the ports apart by protocol (the HAT answers our HELLO; the adapter's servos answer a Feetech ping of 11–16), never by COM number. A HAT that finds ids 11–16 on its bus runs teleop on the board only in the O8 fallback (§4). |
| Leader arm | A lighter copy with the same geometry and easier-turning servos (the aim of 2026-11-24; with the C001 below, how easily it turns is the risk named below); claw blades limp, moved by hand. [owner] **O4 decided 2026-12-12 (`LEADER-DESIGN-O4.md` revision 3):** Feetech STS3215 on every joint, used only as position sensors, torque off forever [owner] — **ST3215-C001 on all six** [owner]: 7.4 V class, operating 6–7.4 V (CONFIRMED, Feetech's C001 page), gear ratio 1:345 and Model_Number 777 PLAUSIBLE (not on Feetech's page; the sample ping confirms the model number); 1:345 is the stiffest STS3215 gearing, so the feel of the base, wrist and claw is a risk LEADER-FEEL judges (if it fails, the owner decides — removing the gears, SO-100's method, is his option) (the „12 V" of this row is dropped: C001 is a 7.4 V part); two zero-free-length springs carry its weight (shoulder ≈ 0.65 N·m, elbow ≈ 0.81 N·m through a belt), an overhead spring reel the fallback; zeroed on the follower's jig pose, identity mapping to the follower, nothing stored per kit; no calibration step — a read-only „Leader prüfen“ with the leader in a printed holder [owner]; no stand-in second V1 for now [owner]. |
| Power | **The follower: one 12 V supply through its XT60 only**; its size after the bench power test. [owner] **The leader (2026-12-12): its own regulated 6 V 2 A supply on a 5.5 × 2.1 mm barrel plug into its adapter, never XT60**, so the follower's 12 V supply cannot reach the 7.4 V leader servos (C001: 6–7.4 V; the 6 V supply sits at the bottom of that range, so the sample bench checks it and a 7–7.4 V supply on the same plug is the owner's alternative); a voltage read refuses a leader on the wrong supply at provisioning and before every teleop start (`LEADER-DESIGN-O4.md` §8.1, §9.2). [owner] |
| Teleop path | Through the PC, about 100 times a second, in the arm-link process. A bench test on a slow laptop must confirm the lag (numbers: §5). [owner] |
| Stop button | **None.** The on-screen stop and the firmware link watchdog. [owner] |
| Flashing | **EduBotics flashes every HAT before shipping**; the app updates it later over our own protocol. [owner] |
| Provisioning | Follower: a **gated firmware passthrough**, used only by an EduBotics provisioning tool (never the student app). Leader: the same tool, directly on the adapter's bus (`--role leader`, ids 11–16, `Return_Delay` 0). [owner] |
| Soft board | Our board protocol in Python over a plain adapter: **development and CI only, never shipped.** Today's pilot V1 followers are converted to a HAT. [owner] |
| HOME / joint 3 | Decided after measuring rig gate RG-H1. [owner] |
| Cameras | Tower camera plus a wrist camera (role `gripper`). [owner] The wrist camera is the Innomaker U20CAM 720p; the owner designs its mount (2026-12-12). [owner] |
| Kit cost | No hard ceiling. [owner] |
| Rejected | The Waveshare "Servo Driver with ESP32" (CP2102 driver, 5 A barrel-jack supply) except as an optional second test target; a custom ESP32-S3 board. |

### 2.2 Radios, legal, signing
| Topic | Decision |
|---|---|
| Wi-Fi | Not used; compiled out. [owner] |
| Bluetooth | Follower board only. Designed and bench-measured from the start; shipped when its safety proofs and the legal check pass. [owner] |
| Bluetooth uses | Identify and status broadcast; setup and firmware update; a native iPad remote (jog, hand-guide, stop). [owner] |
| Compliance | A consultant reviews radio, CE and Cyber Resilience Act duties **before Bluetooth is switched on or anything is sold**. Pilot kits with our firmware may go to pilot schools before that. [owner] |
| Firmware authenticity | **Signed updates with rollback; no eFuses are burned on the HAT** (no secure boot). [owner] |
| Legal entity | Expected within 3 months; Windows signing as an EU organisation and the Apple organisation account wait for it. [owner] |
| Signing before the entity | **Pilot builds ship unsigned to pilot PCs** (mostly open; SmartScreen warnings accepted for the pilot only). [owner] |

### 2.3 iPad and other platforms
| Topic | Decision |
|---|---|
| iPad alone at a station | Dropped. [owner] |
| iPad for cloud work | Yes (Safari; needs a small "cloud host" build mode of the student app). |
| iPad as the screen of a Windows station | **In the first release**, as an IT-enabled network mode. Lightning iPads included. [owner] Details: switched on **only by IT policy** (the per-machine installer, which also adds the inbound firewall rule a standard user cannot add); access with the Pi's robot login (one-time cloud ticket → session cookie) **for any role, without a teacher claim step**; the PC's own window and an iPad may be used **at the same time** (one robot token slot, the Pi's take-over handling); the PC shows a URL and a QR code on a **fixed machine-wide port**; **plain HTTP accepted** as on the Pi, stated in the IT sheet. [owner] |
| iPad remote app | Native iPad app over Bluetooth, after the Windows app. [owner] |
| Touch work | Later, no standing rule now. [owner] |
| Orange Pi | Frozen: existing Pis keep today's software; no V1 engine on the Pi. [owner] |
| Next platform | None planned; the engine avoids Windows-only choices where it is free. [owner] |
| OMX | Retired; today's WSL product gets fixes only until the end of the school year in which the native app ships. [owner] |

### 2.4 Safety (Rule §2 sign-offs given in principle; each needs its bench result)
| Topic | Decision |
|---|---|
| Boot | Read-only probe, keep holding torqued servos, report the restart reason. [owner] |
| Energise | Only at an explicit „Umgebung starten“; nothing moves before activation (as today). [owner] |
| Link loss in a program | Stop and hold; after a long idle hold a slow release in the servos' damping mode, only if the bench shows a controlled settle. [owner] As built (2026-12-25, `D-20261225-an-interrupted-motion-is-over`): the program is over, whatever interrupted it, and moves nothing until „Roboter aktivieren“ has gone through. |
| Link loss in teleop | Stop and hold after about 1 s; teleop resumes **only by a student action and a sync glide**. [owner] |
| A goal far from the last one (after a PC stall; teleop and inference) | **Executed as is**, shaped only by the servos' speed and acceleration registers (as the OMX and LeRobot do). The tracking watchdog is the floor, and the collision stop once the arm stands on something (it does not judge an arm that is led: `SPEC-B-appendix-protocol.md` §7.4). [owner] Kept on 2026-12-02 (`SPEC-DECISIONS.md` MD6) until the board tracker is switched on after hardware gate X1; from then on such a goal is executed through the tracker's per-joint limits. |
| New firmware guard | Continuous watchdog, thresholds from bench data: a **wrong-way runaway** (error over half a turn the long way) **torques that joint off** (as the post-energise abort today); a **tracking error while moving stops and holds** the arm. [owner] |
| Collision stop | Gravity-compensated residual on the follower's board: it stops an arm that stands on something; while the arm is led the servos' own torque limit bounds the force, about 12 N at the claw at HOME by the vendor's numbers. Recovery stays the two-step flow, step 1 glides to the **V1 HOME**. [owner] **Scope: decided 2026-12-11 (O10, owner N7, answer (a)) — teleop and recording, and also every moving arm motion — programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — once the X11 bench run shows 0 false trips on all of them; Cloud-Inferenz stays outside it.** |
| Tower and table in teleop and Cloud-Inferenz | **Unguarded, as Rule §2 says for the OMX** (collision stop only). The **sync glide** at teleop start is planned by the engine through the floor ladder and the tower guard, like the home glide. [owner] |
| Orderly end (app close, „Stoppen“) | The engine **glides the arm to a rest pose on the table, away from the tower, then torques off**; if that glide is refused: the tower question, then torque off. The rest pose joins the fixture contract. [owner] |
| Damping mode | May be written on the bench only. [owner] |
| Models from another robot | Refused at start (robot type and joint names). Needs the training dataset's `info.json` at reserve time (the model meta carries neither); Daten's other-robot refusal is the pattern. [owner] |
| Teleop on blocks … | Exactly today's leader-gated set, re-keyed on "teleop is on": a real program start; a Cloud-Inferenz start (a running run is ended); jog and the manual home glide; hand-guide on; manual record start; replay. React keeps refusing simulator previews. Leader-Vormachen requires teleop on. Not gated (as today): simulator runs on the server, hand-guide off, capture pose, mark destination. [owner] |
| Student-code sandbox | AppContainer + Job Object, provided the standard-user spikes pass. If they fail, the failure is confirmed first and then decided (O11). [owner] |
| Firmware scope | Execution-and-safety kernel only; planning, IK, floor and tower checks stay in the engine. |
| Limp servos | The firmware never writes a goal to a servo that should be limp (hand-guided follower). The PC never writes to the leader bus. |

### 2.5 Windows app and engine
| Topic | Decision |
|---|---|
| Windows versions | Windows 11 only, 64-bit. [owner] |
| Install | Both channels from one build: per-user (self-install, self-update) and per-machine (IT). [owner] |
| Compatibility | The cloud and the firmware protocol stay compatible with **app N and N−1**; app N−2 shows a blocking German notice for robot work and keeps the cloud pages. [owner] |
| Firmware versions | The app **never downgrades** firmware; firmware speaks protocol N and N−1; an older app that meets newer firmware says „App aktualisieren“. [owner] |
| Updates on IT-installed PCs | IT rolls them out; the app tolerates being one release behind. [owner] |
| Window host | Python (pywebview); the engine is a supervised child process. [owner] |
| Setup UI | Today's tkinter flows (arm connection, camera roles, tower camera check, cloud-only choice, start/stop, factory reset, Protokoll, update prompt, legal links) move to a **React System page served by the engine with the Pi agent's `/api/system` contract**, the same page an iPad screen sees. [owner] |
| React | **Unchanged by default; small changes are allowed when a spec names each one** (known: V1 phase pictures, the hard-coded `localhost:8769` control bridge, Pi-mode detection for the screen mode, the System page). [owner] |
| Engine API | The rosbridge subset React uses today, login-protected, no client publishing; a typed interface later. Its behaviour, error texts included („does not exist“ marks an older image), is the contract. [owner] |
| Migration off ROS | Compatibility layer first (tested against real ROS), then module-by-module clean-up. [owner] |
| Inference | One action per control tick, **plus its successor's slope** (amended 2026-12-02, `SPEC-DECISIONS.md` MD1: the rail message carries the next row, and the board interpolates each row forward to the next); nothing buffered beyond one row; on every robot, the OMX too (owner F9, 2026-12-11: „Drive the arm during inference
exactly as during recording." — the OMX from maintenance release 2.41.10). **Cloud-Inferenz keeps its chunk blending** (0.3·old + 0.7·new = LeRobot async inference's default `weighted_average`). [owner] |
| Recorded action | **The leader reading mapped into the follower's joint space, before any PC or firmware clamp** — exactly what LeRobot's record loop saves (it records the teleop action, not the clamped sent action). Recording needs teleop on. [owner] |
| Dataset type name | Stays `v1_studio`. [owner] |
| HF token | In memory only. [owner] |
| Java | A trimmed JDK with the compiler. [owner] |
| Removed | Rosbag recording mode, local GPU inference, the seven unserved calibration `.srv` types, the old dataset-edit service, the phone camera, **the seven dead services** (`/training/status`, `/training/command`, `/training/get_training_info`, `/browse_file`, `/dataset/get_info`, `/get_saved_policies`, `/get_policy_list`), **MyModels' download to the robot**, **the OMX leader joystick buttons**. [owner] Kept: the Training page's robot-side lists. What the cloud path shares with local inference (timer name, `operation_mode`, `on_inference`, `_preflight_contract`, `INFERENCE_LOADING`) stays; the `record_rosbag2` field stays in `TaskInfo` while React sends it. |
| Runtime | CPython 3.13, numpy 2.x, a curated hash-locked dependency set; camera capture and the arm link each in their own process; named pipes for student code; a stable per-user loopback port with a per-session secret (the iPad network mode adds the fixed machine-wide LAN port). |
| Phase 0 | The stronger fix (never delete a disk, refuse a foreign one, import without admin per user); per-user distros and images (several GB per Windows account) accepted for the pilot; ships as **patch 2.41.1 through the normal pipeline** (tag → installer → hardware test → W6). It concerns only today's WSL product. [owner] |
| Branches | After 2.41.1, a **`release/2.41` maintenance branch** carries WSL-product fixes; **main carries the native work**; the cloud stays on main and serves both products. [owner] |

### 2.6 Context the owner gave
No school depends on the product yet (pilot only), school PCs are mostly open, there is no fixed date.

---

## 3. What the owner's choices change against `FINDINGS.md` and the reports

1. **Two separate buses, and the leader has no firmware.** Teleop is relayed by the PC, so it pauses
   when the PC stalls (the follower holds its last goal; a far goal after the stall is executed as is).
   In exchange the PC sees the exact action it records, "is teleop on?" is a plain engine state, and each
   arm has its own bus and its own supply. The follower bus (6 servos, our firmware) needs about
   1.6–2.6 ms per cycle by report 02's arithmetic (§3.2; t_turn 20–100 µs, full health reads at the upper
   end), unmeasured (B1). The leader is read by the PC over USB, so its cycle depends on the adapter and
   Windows (S13c, the teleop-lag bench). The relay runs in the arm-link process, not in the engine.
2. **Two clock domains.** Leader samples carry the PC's arrival time; follower samples carry the board's
   µs. Each source gets its own `ClockMap`; the recorded action's stamp is the leader sample's.
3. **The firmware's teleop mode changes meaning.** The follower board never sees the leader. The 0.30 rad
   proximity check at teleop start moves to the PC; the board keeps a teleop mode so the collision stop
   knows when it is armed. (2026-12-11, owner N2: the bound follows the servos' acceleration register — 0.30 rad
   at today's 50, 0.10 rad at 254 without the tracker — and the PC waits for a still leader.)
4. **pywebview instead of a native host.** Self-update, supervision and sandbox start are written in
   Python; the window does not survive a crash of its own Python process. The engine is a separate child
   so that an engine crash leaves the window and its German error message standing.
5. **Windows 11 only** removes the Windows 10 test matrix.
6. **iPad as a screen in the first release.** A page from a non-loopback host is a Pi to the SPA
   (`utils/piMode.js`), so the engine serves the Pi agent's `/api/system` contract (login, robot key,
   update check, status, System page). The Orange Pi's robot login (one-time tickets, session cookie,
   encrypted token hand-over) is reused without the claim step.
7. **Pilot-only fleet** makes migration off WSL a small step rather than a rollout.

---

## 4. Open points

| # | Point | Why it is open | Settled by |
|---|---|---|---|
| O1 | iPad remote jog and the camera-tower guard | A tablet that jogs the board directly would bypass the engine's tower guard. | Owner (Rule §2) when the remote is specified: route jog through a PC engine, or limit the remote to hand-guide, stop and identify. |
| O2 | Touch gaps and iPad-as-screen | Touch work was deferred, but the screen mode ships in the first release. | The iPad test checklist; then the owner decides which fixes are in. |
| O4 | Lighter leader design | **Decided 2026-12-12 [owner]** (`LEADER-DESIGN-O4.md`): servo model and gearing (ST3215-C001 on all six as sensors, 7.4 V class, PLAUSIBLY 1:345), zeros (the follower's jig), angle mapping (identity), claw mapping (identity), its own 6 V supply. Open only: the sample bench (2 × C001 beside a follower 12 V part), the CAD, the springs' rates; after the bench, the owner's calls if needed (a 7–7.4 V supply if 6 V is marginal; the gears out if LEADER-FEEL fails). | Sample bench, CAD, then the built leader's benches (LEADER-LIMP, -BALANCE, -FEEL, -STAY, -MAP, -SEAM, the LEADER-GLITCH record) and the teleop-lag bench on it. |
| O5 | Wrist camera | **Model chosen 2026-12-12 [owner]: the Innomaker U20CAM 720p; the owner designs its mount.** Open: the mount, cable route, effect on the claw's reach, the tower guard's arm model and the clip-on calibration target. | The owner's mount design + bench. |
| O7 | Follower supply size, HOME pose | Wait for the bench. | Bench power test, RG-H1. |
| O8 | Teleop lag through the PC | Unmeasured on a slow Windows laptop. | Teleop-lag bench. **Fallback decided: the leader on the follower HAT's bus (ids 11–16), teleop on the board.** [owner] Since 2026-12-12 (7.4 V leader servos) through a leader bus cable with a 12 V → 6 V step-down in its power line, not a plain cable (`LEADER-DESIGN-O4.md` §8.2). |
| O10 | Collision-stop scope | Teleop and recording only (as the OMX), or also programs, manual moves, Cloud-Inferenz. | **Decided 2026-12-11 (owner N7, answer (a)):** every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7) — programs, the jog, replays of recorded takes (hand-guided contact takes included), the manual home glide, and the activation and sync glides — joins after X11 shows 0 false trips on all of them; Cloud-Inferenz stays outside (a later question). |
| O11 | Sandbox fallback | Only if S1–S5 fail. | Confirm the failure first, then the owner decides (Blockly only, WASM, …). |

Settled since `VERIFICATION.md`: O3 (plain HTTP accepted), O6 (no custom board), O9 (chunk blending kept).

---

## 5. Proof obligations (gates, not opinions)

**Pass bars.** Where a gate needs a number (teleop lag, the train-and-run success rate, the collision
trip force), it is measured the same way on today's OMX where possible; the V1 must match that baseline;
the owner approves each number at its gate. [owner]

| Gate | Proves | Before |
|---|---|---|
| RG-H1 + bench power, register dump, port-open reset, goal-write auto-torque, bus timing | The V1 hardware can hold HOME, the supply size, the board boots safely, 100 Hz fits | Any firmware design freeze |
| Windows spikes S1–S5, S-J | CPython and the JVM run inside an AppContainer as a standard user; every escape attempt is refused | Sandbox work is planned in detail |
| Spikes S7, S8, S16 | The dependency set imports and records on Windows; installed size; camera capture | The engine skeleton |
| Spike S10 | `daten_smoke.py` on Windows with a concurrent reader | Daten moves |
| Spikes S11, S13 | Timer jitter; the HAT's and the adapter's USB chips without admin and without resets | Teleop and recording |
| Firmware: shared test vectors, simulator, decoder fuzzing, hardware-in-the-loop | Every ported guard behaves like the Python driver | Any firmware release |
| Link-loss, stall-smoothness and teleop-lag benches | Stop within the bound; smooth motion through PC stalls; teleop lag within the OMX baseline | Leader and recording work |
| Collision bench (load maps, contact force, 30 min without a false trip) | The residual detector works | Owner sign-off of the collision stop and its scope (O10) |
| Compatibility layer differential test against real ROS | None of the 19 ROS-held behaviours is lost | The engine replaces the node |
| `record_fsm_smoke.py`, `daten_smoke.py`, `code_e2e_smoke.py` on Windows as a standard user | Recording, Daten and student code work natively | Release |
| One full trial: record → train → Cloud-Inferenz on the V1, success rate measured against the OMX baseline | The V1 with tower + wrist camera learns | The OMX is removed |
| Radio jitter and wrong-arm protection tests; compliance review | Bluetooth is safe and lawful to switch on | Bluetooth ships |

---

## 6. Phases

**Phase 0 — field fix of today's installer** (WSL product only). Never delete a disk, refuse a foreign
one, import without admin per user, name the situation in German. Gate: executed PowerShell tests for
every disk state (S0 on a real PC). Ships as 2.41.1; then `release/2.41` is cut.

**Phase 1 — bench and Windows spikes** (in parallel). Bench: RG-H1, VR gates on the follower, power,
register dump, port-open reset, goal-write auto-torque, bus timing (a minimal diagnostic firmware where a
bench script needs one), OMX baselines (teleop lag, success rate). Windows: spikes S1–S5, S7–S14, S16 and
S-J on CI as a standard user and on the locked-down PC. Gate: every result recorded; a decided fix for
every failure.

**Phase 2 — firmware kernel on the HAT (A).** Protocol (integer ticks, microseconds, generated structs,
shared test vectors), read-only boot, role check, 100 Hz loop, setpoint/waypoint executor with a stop
generator, every driver guard and the full EEPROM check, link watchdog, health stream, signed update with
rollback (no eFuses), the gated provisioning passthrough, a Python soft board and a bus simulator.
Bluetooth: transport and security layer designed, loop jitter with the radio on measured. Gates:
link-loss, stall smoothness, guard vectors, fuzzing.

**Phase 3 — leader, teleop, new guards.** Lighter leader built to `LEADER-DESIGN-O4.md` (decided 2026-12-12;
no stand-in second V1 for now [owner]); the arm-link process with the leader reader and the teleop relay; the sync
glide; tracking-error / wrong-way watchdog; gravity-compensated collision stop; damping-mode bench.
Gates: teleop lag, collision bench, owner sign-off per guard and of O10.

**Phase 4 — engine step 1.** Compatibility layer, generated message classes, the arm-link client in place
of the arm container, rosbridge subset with a session secret, capture process (tower split, wrist
camera), the whole 2.41.0 tower kit carried over (the full list is in `VERIFICATION.md` §6 C1), the
System page contract, pywebview host with supervision. Gate: the React build connects, shows twin and
cameras, activates the arm, runs the tower calibration.

**Phase 5 — recording, Daten, Cloud-Inferenz on the V1.** Profile flags, the teleop gates (§2.4), the
recorded action (§2.5), cross-robot model refusal, Daten's Windows portability layer, token in memory.
Gates: the smokes on Windows; the full train-and-run trial.

**Phase 6 — Roboter Studio and the sandbox.** Workflow callables rebound, manual modes, Vormachen with the
leader, AppContainer runner over named pipes, trimmed JDK. Gates: the code end-to-end matrix against the
native runner; Rule §2's four conditions re-proven; owner sign-off.

**Phase 7 — product.** Both installers, signing (unsigned for the pilot; the legal entity's signature
afterwards), self-updater, the IT-enabled network mode for iPad-as-screen, the cloud-host build for iPad
Safari, data import from WSL, removal of the OMX code and the WSL stack, engine step 2 (compatibility
layer replaced). Gate: install and first lesson on a clean Windows 11 PC with a standard account; iPad
test checklist.

**Tracks beside the phases**
- Bluetooth release on the follower board: identify and status, setup, firmware update (after proofs and
  the legal check).
- Native iPad remote (after the Windows app; O1 first).

No date is fixed. A time estimate follows once Phase 1's results are in.

---

## 7. Pointers
- Evidence: `FINDINGS.md`; `research/01-engine-seam.md` (19 ROS-held behaviours, parity matrix),
  `research/02-firmware-board-transports.md` (driver spec, bench scripts B1–B13),
  `research/03-windows-native.md` (spikes, Phase 0 analysis), `research/04-ipad-crossplatform.md`
  (iPad facts, test checklist).
- Corrections and code gaps: `VERIFICATION.md` (§3 factual corrections, §6 the independent code check).
- Original idea: `BRIEF.md` (superseded where this plan differs).

---

## 8. The three specs (owner: at most three; division decided by Claude, 2026-11-24)

The seam is the **board protocol and the arm-link process**: everything below it is proven and built in
spec B; everything above it is built in spec C, which is written only once spec B's numbers exist.

| Spec | Covers | Why this cut | Starts |
|---|---|---|---|
| **A — Phase 0: WSL field fix** | Phase 0 only: `import_edubotics_wsl.ps1`, the finalize path, the GUI's remedies, executed PowerShell tests (no test covers the delete branch today), spike S0, release 2.41.1, cutting `release/2.41`. | A live data-loss bug in the product schools run today; a different product, release train and test surface from everything else. | Now |
| **B — Proofs, firmware and the arm link** | Phases 1–3: all bench gates and scripts, the OMX baselines, the 16 Windows spikes, the firmware kernel on the HAT (A), the protocol and its generated codec and vectors, the soft board and the bus simulator, provisioning (passthrough + leader), the arm-link process (both COM ports, leader reader, teleop relay, sync glide hook), the new guards and their benches. | Everything here is hardware- or platform-bound and must produce numbers before the app is designed; its output (a frozen protocol, a tested arm-link package, the spike results) is spec C's input. | Now, in parallel with A (no shared files) |
| **C — The native app** | Phases 4–7: engine step 1 and 2, capture, tower kit, System page, recording/Daten/Cloud-Inferenz on the V1, Roboter Studio and the sandbox, installers, updater, signing hooks, iPad screen mode, cloud-host build, data import, OMX/WSL removal. | One software product on one seam; its design depends on spike results (sandbox, timers, MSMF, Daten on Windows) and the protocol freeze. | After spec B's Phase 1 results and the protocol freeze |
