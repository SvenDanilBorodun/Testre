# What we build, step by step: the native EduBotics app and the V1 arm firmware

State on 2026-12-07. The source of each step is spec B (`SPEC-B-proofs-firmware-armlink.md`) or spec C
(`SPEC-C-native-app.md` and its appendices), revision 8. The verification against release 2.41.9
(`VERIFY-BC-2026-12-07.md`) found 0 blockers, 6 major and 9 minor findings, all folded into revision 8 (a board restart ending a cloud run: confirmed by the owner on 2026-12-07).
Nothing native is built yet. ⚑ marks a step that needs the owner's hardware, a decision or an action.

---

## The end state, and how it works

- **One Windows 11 app, no WSL, no Docker, no ROS.**
  - A small Python host opens one WebView2 window. It shows today's React interface, changed only where a
    spec names a change.
  - Behind the window a ROS-free Python engine runs today's recorder, Daten, Roboter Studio and Cloud-Inferenz
    code unchanged. It runs on a compatibility runtime that behaves like ROS 2 for exactly the parts that code
    uses.
  - Each part runs in its own process:
    - the **arm link**, which talks to both USB ports;
    - **capture**, for the tower and wrist cameras;
    - the **Daten** sidecar;
    - **student code**, inside a Windows sandbox (AppContainer + Job Object).
- **The arm kit, V1 only.**
  - The **follower** sits on a Waveshare Bus Servo Driver HAT (A) running our firmware. Every real-time
    safety rule runs on the board 100 times a second: joint limits, the link watchdog, the runaway and
    tracking stops, the collision stop. Planning, IK, the table floor and the tower guard stay in the engine.
  - The **leader** is a lighter copy on a plain adapter. The PC only reads it and never writes to it.
  - **Teleop** goes leader → PC → follower about 100 times a second.
- **The cloud** stays as it is, except where a step names a change.
- **At the end, the OMX and today's WSL product are retired.**

**Effect for schools:**
- An install without admin rights.
- No 6 GB image downloads, and no WSL disk or Docker failures.
- The V1 can record, train and run models. Today it is Roboter-Studio-only.
- Real-time safety does not depend on the PC: a stalled PC can no longer leave the arm moving.

---

## Phase 1 — measure before building (spec B)

| Step | What we build | How it works | Effect | Needs |
|---|---|---|---|---|
| **B01** Board protocol | One schema file generates the C codec (firmware) and the Python codec (app), plus test vectors. Hand-written framing: COBS plus CRC-32. Frozen bootstrap messages (PROBE … ACK). | A C runner built with sanitizers must decode exactly what Python encodes; a fuzzer runs 10 million frames. | One wire contract that the firmware, arm link and app all speak. Discovery and updates can never be broken by a later change. | Nothing. **Can start now.** |
| **B06** Feetech bus simulator | A software servo bus: register map, EEPROM/RAM, position loop, fault injection. Plus the 12 test arms. | Today's V1 driver and provisioning tool run unchanged on it, which proves the simulator is faithful. | Lets the firmware, arm link and provisioning be proven in CI without hardware. | Nothing. **Can start now.** |
| **B04** Windows spike harness | Scripts that run each test as a fresh standard user on GitHub's Windows runner and on a locked-down school PC. Spikes S7–S13 and S16. | Each spike writes a record; every failure gets a decided fix. | The Windows facts spec C is built on: Python stack, install size, paths, file swaps, timers, the cross-process clock, the session cookie, CH343 serial, camera capture. | Code now. ⚑ the school-PC runs. |
| **B05** Sandbox spikes | AppContainer, Job Object and named-pipe trials. Escape tests. A trimmed-JDK trial. | The escape tests run as a standard user. | Proves student code can be contained on Windows, or gives evidence for decision O11. | B04. ⚑ school PC. |
| **B02** Bench toolkit and X7 | Bench scripts that drive a real V1 with today's driver code. The OMX teleop-lag baseline. X7: recording real program moves next to the camera tower on today's product. | The driver's own functions are extracted and reused, so the bench behaves exactly like the product. | The measured facts every firmware decision rests on: HOME hold, power, registers, the tower margins under real servo motion. | B01, B06. ⚑ owner bench sessions (RG-H1 with the long hold, B2, B7, B9, VR set, OMX-LAG, X7 with the tower kit). |
| **B03** HAT firmware skeleton | An ESP-IDF 6.1.1 project with a portable C core and a thin ESP32 layer. A read-only boot probe and a diagnostic build. Reproducible builds and a signing script that refuses CI and in-tree keys. | Updates are signature-checked; no radio code in the image. | A first image that boots read-only to measure the bus, and the build and signing pipeline for later pilot firmware. | B01, B07a. ⚑ flash HAT #1, run bus timing B1, port-open reset B3, S13c. |

**Phase 1 gate:** every result is recorded and every bar approved by the owner.

## Phase 2 — the firmware kernel (spec B)

| Step | What we build | How it works | Effect | Needs |
|---|---|---|---|---|
| **B07a** Servo-bus codec and EEPROM check | The bus codec on the board, the register-40 rule, the provisioning fingerprint. | Vectors over the full value range, taken from today's driver. | The board refuses an unprovisioned or wrong arm exactly like today, and never writes a torque command other than 0 or 1. | B01. |
| **B07** Ported guards | The edge-parked refusal, the wrong-way rule, the command clamp, the goal seeding, the boot band. | Every value from −32767 to 32767 and every threshold edge, equal to the driver on the host and under QEMU. | The torque-on refusals and the clamp behave bit for bit like today. | B07a. ⚑ per-guard sign-off at B09. |
| **B08** Kernel, executor, watchdogs; the soft board | The 100 Hz state machine; a 512-point waypoint executor; heartbeat, teleop and 5-minute idle watchdogs; setpoint rules R0–R4 with row interpolation (MD1); a tracker behind a switch, left off. Plus a Python "soft board" of the same code. | Runs cycle by cycle on simulated time against the bus simulator; every integer path equals the reference. | The whole board behaviour is proven before any hardware: read-only boot and adopt, hold after a restart, the BOOT key stops, link loss, the idle torque-off, smooth motion. Revision 8 adds the claw (joint 6) to the setpoint test vectors. | B06, B07a, B07. |
| **B09** Kernel on the HAT, safety benches | The ESP32 integration: link task and bus task on separate cores, a watchdog, the BOOT key. | The same core code; static checks forbid allocation, logging and flash writes in the bus task. | The first firmware that holds and moves a real V1. Motion gates X1 (servo planner, first), X8, X2, X4, X5, X6, X9, X10. | B03, B08. ⚑ Phase-1 gate. ⚑ HIL benches B4, B5, B10. ⚑ sign-off per guard, link loss, BOOT key, idle torque-off. |
| **B10** Signed update with rollback | 512-byte update chunks with exact resume, never a downgrade, confirm after a self-test. A provisioning passthrough unlocked only by an owner-signed nonce. | The firmware checks the running key's signature; the passthrough serves only servo swaps. | Kits can be updated in the field and roll back a bad build; no pilot firmware can be made without the owner's checks. | B09, B14. ⚑ `OWNER-KEYS`. ⚑ P7 power-cut bench. |
| **B11** Provisioning tool | `feetech_provision.py --transport adapter\|board --role follower\|leader`. | The leader gets the same sequence with maximum torque 0. | EduBotics can set up kits (USB before SW1 is glued) and swap a servo on an assembled kit; the leader is limp by construction. | B02, B06, B10. ⚑ one kit assembled. ⚑ interim leader + LEADER-LIMP check. |
| **B12** Bluetooth design | The design document and a bench-only radio build. | Measures loop jitter with a phone connected for one hour. | Evidence for the later Bluetooth track. Nothing ships. | B09. ⚑ radio bench. Compliance consultant before any radio ships. |

## Phase 3 — the arm link, teleop and the new guards (spec B)

| Step | What we build | How it works | Effect | Needs |
|---|---|---|---|---|
| **B13a** Arm link session layer | Serial transport and the board client. | DTR/RTS released before the port opens (no chip reset); versions N and N−1; acknowledgement deadlines; `boot_id` ordering; settings re-applied after every board session. | The session every arm-link feature stands on. | B08. |
| **B13** Discovery, leader bus, the rail | Port discovery by protocol, never by COM number. A read-only leader reader with no write path. Joint mapping, today's trajectory rules, radian↔tick conversion, German texts. | Matches today's driver within 1 tick on every cycle of spec C's recorded rail messages plus 13 synthetic cases. | Today's motion stream reproduced on the board; every refusal has a German sentence; the leader can never be written. | B13a, C4-0R. |
| **B14** Teleop relay and IPC | A 100 Hz relay leader → follower, recording the unclamped action. The sync-glide hook. An engine-liveness gate. A typed `ArmLinkClient`. | One board heartbeat per engine heartbeat; 1 s of silence stops the relay; latest-wins calls that never block. | Teleop through the PC; the board stops when the engine goes blind. | B13. |
| **B15** Runaway and tracking stop | New continuous board guards. | Proven over the full value range: no legal state trips, and every seam crossing trips within two cycles. | A joint driven across its seam is switched off; a blocked joint stops and holds. | B09. ⚑ thresholds from the B5/VR12/VR14/X2 benches. ⚑ owner sign-off. |
| **B16** Collision stop on the board | A gravity model of the arm plus a residual check with 150 ms debounce; teleop scope by default, wider by setting. | Predicted versus measured servo load. | A V1 collision stop, which the V1 does not have today. | B14. ⚑ B6 bench, X11. ⚑ decision O10 (scope) and sign-off. |
| **B17** V1 teleop lag, Windows soak, O8 | Lag measured on the slowest laptop versus the OMX baseline; a long Windows soak; X3, X12. | If the lag is too high (O8), teleop moves onto the board. | Proves teleop through the PC, or replaces it. | B02, B09, B14. ⚑ benches. ⚑ O8. |
| **B18** Seam freeze | Board protocol 1 and IPC 1 frozen with the measured numbers. | Any later change must bump the version and keep version 1 readable. | Spec C builds against a fixed contract. | B10–B17. ⚑ all sign-offs. ⚑ the owner's answer on a firmware CI job (`OWNER-FW-CI`). |
| **B19** Documentation | Docs for the kit, the protocol and the firmware. | — | — | B18. |
| **PILOT-FW-1** | — | ⚑ The owner signs the first production image, runs one signed update on a HAT, and uploads it. | The firmware the app will ship. | B18. |

---

## Phase 4 — the native engine and window (spec C)

| Step | What we build | How it works | Effect | Needs |
|---|---|---|---|---|
| **C4-0R** Rail fixture | A recording of every message today's code puts on the command rail (programs, holds, home glide, boot home). | Runs today's real producers on a simulated clock; exact on Linux. | B13 can prove the arm link reproduces today's motion stream. | Nothing. **Can start now.** |
| **C4-00** `main` stops building the WSL product | `docker-publish.yml` loses its push trigger. A tag on `main` becomes a cloud-only release (a committed marker). `VERSION` → 3.0.0. Dependabot is split across the two branches. A test that freezes the cloud contract 2.41.x clients use, recorded from `v2.41.9`. | WP-A8's maintenance lines stay untouched; the release mode fails closed. | `main` is free for native work while the cloud keeps serving every 2.41.x PC and Pi. | ⚑ your merge (it deploys the cloud API). **Can start now.** |
| **C4-01** Native Python stack | Hash-locked package sets, a pinned interpreter (python-build-standalone ≥ 3.13.18), and a proof workflow: Linux on every PR, Windows as a standard user on native PRs. | Today's server test suite must pass on CPython 3.13 with numpy 2.x. | The server code is proven on the new stack from day one. | C4-00. B04's spike results. |
| **C4-02** Removals | Removes rosbag mode, local GPU inference, seven dead services, the old dataset-edit service, MyModels' download to the robot, the OMX joystick buttons, the phone camera. | Plus a test of everything left on the wire. | Fewer moving parts; three ROS-only imports gone. | C4-01. |
| **C4-03** Messages without ROS | Message classes built from today's `.msg`/`.srv` text at import. | — | The node imports its messages without ROS. | C4-02. |
| **C4-04** Compatibility runtime | A thin layer under rclpy's own scheduler files, used unchanged (IDEA-C1), plus differential tests against the real ROS image. | Same callback groups, timers and QoS behaviour as today. | Today's node runs without ROS. | C4-03. B04's S11. |
| **C4-05, C4-05b, C4-05c** Robot tier boots | The node as a process of the app; the recorder and Daten smoke tests on the new stack; the Daten sidecar loopback-only under the tier. | — | The robot software runs as part of the app, with no arm and no camera yet. | C4-04. |
| **C4-06** rosbridge subset and camera stream | A rosbridge replacement (only what React uses; login-protected; no call time limit, R14) and the MJPEG camera source. | Revision 8: it serves 2.41.9's stream reader (one URL shape, a per-attempt token, reconnects); a closed client frees its stream; no per-session cap that would loop. | Today's React talks to the engine as before and sees its cameras. | C4-05. |
| **C4-07** The station front | One loopback port per Windows account, a session cookie, refusal of foreign host names, relays to the tier and Daten. | Revision 8: the camera stream is relayed unbuffered and ends cleanly when the tier restarts. | The app's web server, safe against other accounts and web pages. | C4-06, C4-05c. B04's S12. |
| **C4-08a** `/api/system`, kit and user state | The System page contract (the Pi agent's) on Windows; kit state per PC; calibration folders per account. | — | Setup (arms, cameras, tower box, start and stop, factory reset) moves from the tkinter window to a React System page. | C4-07. ⚑ the two-account test on a school PC. |
| **C4-08b** React station mode | Six named React changes: station marker, navigation filter, login carve-out, start-up router, control-bridge address, System wording. | — | Today's interface works as the native app's UI. | C4-08a. |
| **C4-09** The arm bridge | Replaces the arm container: heartbeat, rail, state, home with today's decisions, events, activation, boot energise. | Nothing moves before activation; every board refusal is shown in German; every board latch ends a cloud run (revision 8: a board restart too, owner-confirmed 2026-12-07). | The engine drives the V1 through the arm link. | C4-0R, C4-05, C4-08a, B14, B08. ⚑ rig with the V1 and HAT. ⚑ boot sign-off. |
| **C4-10** Capture process | Tower and wrist cameras through MSMF as today, owned by the app session. | — | Cameras without usbipd or WSL. | C4-08a. B04's S16. ⚑ school PC. |
| **C4-11** Tower kit inventory | A test that every 2.41.x tower-kit piece (T1–T25) lives on in the native app; the admitted arm check across accounts. | Revision 8: carries 2.41.8's Kamera-Tafel on the table. | The camera tower, calibration and guard work on the native app. | C4-09, C4-10. ⚑ rig. |
| **C4-12** The host and the Phase 4 run | The window (pywebview + WebView2), supervision, session bootstrap, external links, single instance, close guard; a Playwright end-to-end run; an optional one-day C# host spike. | Revision 8: the Kamera-Tafel PDF link opens the bundled PDF. | **Phase 4 gate:** the app connects, shows the twin and cameras, activates the arm and runs the tower calibration. | C4-08b, C4-11. ⚑ school PC, rig. |
| **C4-13** Documentation | Documentation for Phase 4. | — | — | C4-12. |

## Phase 5 — recording, Daten and Cloud-Inferenz on the V1 (spec C)

| Step | What we build | Effect | Needs |
|---|---|---|---|
| **C5-01** The V1 records | The V1 becomes recordable, editable and trainable, with a leader; wrist and tower cameras; the recorded action is the unclamped leader reading; one observation rule (2.41.6's `GridSampler`). | A V1 records LeRobot datasets the LeRobot way. | C4-11, B17. ⚑ **O4: the lighter leader must exist (critical path)**. |
| **C5-02** Teleop as a state | Activation home → sync → teleop; today's gates re-keyed on "teleop is on"; link loss; a kit without a leader activates to HOME only. | Safe start and stop of teleop. | C5-01. ⚑ link-loss bench, sign-off. |
| **C5-03** Collision recovery | The board's collision event drives today's two-step recovery, gliding to the V1 HOME. | A collision is stopped and recovered as on the OMX today. | C5-02. ⚑ collision bench, O10, sign-off. |
| **C5-04** Orderly end | At close or „Stoppen": glide to a rest pose on the table, away from the tower, then torque off. | The arm never drops when the app closes. | C5-02. ⚑ RG-H1, rest-pose sign-off. |
| **C5-05, C5-06** Daten on Windows; token in memory | A Windows layer for Daten's file swaps; the Hugging Face token held only in memory. | Daten and uploads work on NTFS. | C4-11. ⚑ school PC. |
| **C5-07** Foreign model refused; the next row | The cloud stores a dataset's robot type and joint names; a model from another robot is refused; the V1's cloud tick sends the next row too (MD1). | No wrong-robot model ever moves the arm; smoother cloud runs. | C5-01. ⚑ cloud merge. |
| **C5-08, C5-09, C5-10** | Smoke tests on Windows as a standard user; V1 pictures for the Aufnahme page; the trial protocol. | **Phase 5 gate:** a full train-and-run trial on the V1 (`TRIAL-PASSED`). | ⚑ the render tool, the trial. |

## Phase 6 — Roboter Studio and the sandbox (spec C)

| Step | What we build | Effect | Needs |
|---|---|---|---|
| **C6-01** | Roboter Studio, jog, hand-guide and Vormachen proven against the arm bridge. | Roboter Studio on the native V1. | C5-02. ⚑ rig. |
| **C6-02** | Code RPC over Windows named pipes. | Python and Java programs reach the robot. | C6-01. |
| **C6-03** | The sandbox: broker, AppContainer, Job Object, trimmed JDK, self-test, per-PC fallback. | Student code contained on Windows. | C6-02. ⚑ sandbox sign-off, school PC. |
| **C6-04, C6-05** | Rule §2's four conditions re-proven on Windows; the end-to-end code test matrix; documentation. | **Phase 6 gate.** | ⚑ sign-off. |

## Phase 7 — the product (spec C)

| Step | What we build | Effect | Needs |
|---|---|---|---|
| **C7-01** Packaging | Two Inno installers (per-user and IT per-machine); one pinned interpreter; the firmware embedded; a Smart App Control check; a parity gate. | An installable product. | Phases 4–6, B18, PILOT-FW-1. ⚑ Inno licence, CI edit. |
| **C7-02** Updates | A signed update channel (Ed25519, two keys), app N/N−1, firmware updates from the app. | Self-updating PCs and boards. | C7-01. ⚑ update keys. |
| **C7-03** iPad as screen | A LAN mode switched on by IT, pairing, upkeep only on the PC. | An iPad as the station's screen. | ⚑ iPad, school LAN, policy. |
| **C7-04** Cloud-host build | The student app on a Railway service, for iPad Safari cloud work. | Cloud pages on an iPad. | ⚑ Railway service. |
| **C7-05** Upload-first notice | A notice to upload WSL-era data first; no import. | Nobody loses data at the switch. | C7-01. |
| **C7-06, C7-07** Removals | The WSL stack, then the OMX, removed from `main`. | One product. | ⚑ `TRIAL-PASSED`, ⚑ your go for removal. |
| **C7-08 … C7-11** | Engine clean-up (honest imports, lane table, the node split by function) and CLAUDE.md rewritten. | Maintainable code. | C7-07. |

---

## Order, and what waits on whom

1. **Now, without hardware:**
   - B01 → B07a → B07;
   - B06;
   - B04's code, and B03's build and tests;
   - C4-0R;
   - C4-00 (⚑ your merge);
   - then B08 on the soft board, and B13a → B13 once C4-0R exists.
2. **Your bench, Phase 1:** RG-H1 with the long hold, B2, B7, B9, the VR set, OMX-LAG, the diagnostic flash with B1/B3/S13c, and X7.
3. **School-PC and spike runs:** B04/B05. These unlock C4-01 → C4-02 → C4-03 → C4-04 → C4-05 → C4-06 → C4-07 → C4-08.
4. **Phases 2 and 3 on the bench:**
   - B09 (X1 first);
   - then B15, B14 → B10 → B11, B16, B17;
   - then B18 → PILOT-FW-1.
5. **Phase 4 on the rig:** C4-09, C4-10 → C4-11 → C4-12.
6. **Phase 5:** needs the leader (O4). It runs to the train-and-run trial.
7. **Phase 6**, then **Phase 7**, then removing WSL and the OMX.

**The longest chain:**
1. The Phase-1 bench.
2. B09.
3. B14, B16, B17.
4. B18 and PILOT-FW-1.
5. C7-01.
6. The removals.

**The lighter leader (O4) gates both recording and the trial**, so it sets the pace.

**What only you can provide:**
- the bench sessions with the V1, the HAT and the tower kit;
- the locked-down school PC;
- the update and signing keys (held offline);
- a sign-off per safety guard;
- decisions O4 (leader design), O8 (teleop on the board?), O10 (collision-stop scope) and O11 (only if a sandbox check fails);
- the merges that deploy the cloud (C4-00, C5-07);
- the firmware CI question;
- an iPad;
- the trial's pass;
- the go to remove WSL and the OMX.

Windows code signing waits for the legal entity; pilot builds ship unsigned by decision.
