# SPEC C — The native app (PLAN Phases 4–7)

Date 2026-11-25. Architect C. Base `main` @ `66382d27`. Proposed build branch `feat/native-c-app` (from
`66382d27`; not created by me). Decisions file: `PLAN.md` (the owner-agreed plan) + `VERIFICATION.md` §7
(owner answers Q0–Q32). They override `FINDINGS.md`, `BRIEF.md`, the research reports and `CLAUDE.md`;
the CODE overrides all of them (§10).

**Timing override (owner, 2026-11-25).** PLAN §8 wanted this spec written after spec B's Phase-1
results. It is written now. So every decision that depends on a spec-B result has a DEFAULT (the
expected result), an ALTERNATIVE (if it fails) and an `externalGates` entry on the affected packages
(§3.1). No number that spec B will measure is invented here; such numbers are named as gates.

**Claim labels.** CONFIRMED = I observed it on 2026-11-25 (§11 lists command and observation).
PLAUSIBLE = argued from code or a document. ASSUMPTION = taken as given, a named gate proves it.
Nothing in this spec ran on Windows, on an iPad or on a robot.

**Appendices (part of the spec):**

| File | Holds |
|---|---|
| `SPEC-C-appendix-compat-runtime.md` (Appendix 1) | The compatibility runtime; R1–R19 each with its implementation and differential test; reference numbers measured on real rclpy and real rosbridge; the rosbridge subset's contract; characterisation transcripts |
| `SPEC-C-appendix-tower-kit.md` (Appendix 2) | Every 2.41.0 tower-kit piece: today's home, native home, carrying package, tests |
| `SPEC-C-appendix-invariants.md` (Appendix 3) | Every CLAUDE.md invariant kept / changed / retired with its owner decision; unfenced invariants; the CLAUDE.md rewrite plan per section |
| `SPEC-C-appendix-system-api.md` (Appendix 4) | Process tree, trust zones, the station's paths, the `/api/system` contract route by route, every named React change (RC-1 … RC-12), settings and policy |
| `SPEC-C-appendix-wp-phase4-5.md` (Appendix 5) | Work packages C4-00 … C5-10 in full |
| `SPEC-C-appendix-wp-phase6-7.md` (Appendix 6) | Work packages C6-01 … C7-11 in full |

---

## 1. Scope

**In:** PLAN §6 Phases 4–7 and §8 row C. Engine step 1 (compatibility runtime, messages built from
the IDL, the arm-link client in place of the arm container, the rosbridge subset behind a session,
the capture process with the tower split and the wrist camera, the whole 2.41.0 tower kit, the System
page on the Pi agent's contract, the pywebview host with supervision) → recording, Daten and
Cloud-Inferenz on the V1 (profile flags, the teleop gates, the recorded action, the cross-robot
refusal, the Windows portability layer, the token in memory) → Roboter Studio and the sandbox →
product (two installers, signing hook, updater, N / N−1, the iPad screen mode, the cloud-host build,
data import, removal of the OMX and the WSL stack, engine step 2).

**Out (spec B's):** everything below the seam — the board protocol, the firmware, provisioning, the
arm-link process and its client library, the soft board and bus simulator, every bench and Windows
spike. **Out (spec A's):** today's WSL installer, 2.41.1, cutting `release/2.41`.

**The cut inside "the engine".** PLAN §1 draws one engine box. This spec builds it as two processes,
a **station** (HTTP front, `/api/system`, sessions; always up) and a **robot tier** (today's node on
the runtime, rosbridge subset, arm bridge, capture ingest; up only between „Umgebung starten" and
„Stoppen"). Reasons, each from the code (Appendix 4 B1): a node crash is healed by a respawn without a
page reload today; a fresh node process per start is what gives every "per boot" invariant; the System
page must work with the robot tier down. The host still supervises ONE child (the station), as PLAN
§2.5 says.

## 2. Architecture in one page

```
native/                                   (spec B: protocol/ firmware/ armlink/ devboard/ bench/ spikes/)
  engine/
    edubotics_idl/        parser + class builder for .msg/.srv text                          C4-03
    compat_ros/           shim packages NAMED rclpy, std_msgs, …, physical_ai_interfaces     C4-03, C4-04
    edubotics_runtime/    the rclpy-shaped runtime (Appendix 1)                              C4-04
    edubotics_robot/      robot tier: bootstrap, control, rosbridge, mjpeg, internal_http,
                          capture_ingest, orderly_end, texts_de, arm_bridge/                 C4-05 … C5-04
    edubotics_station/    station: front, zones, session, ports, static, proxy, system_api,
                          settings, policy, supervisor, robot_env, robot_login, wsl_import   C4-07 … C7-05
    edubotics_sources.py  the table of repo paths the native packages import from            C4-05
  capture/edubotics_capture/     the capture process                                         C4-10
  host/edubotics_host/           window, supervisor, session bootstrap, updater, close guard C4-12, C7-02
  sandbox/edubotics_sandbox/     broker, AppContainer + Job backend                          C6-03
  packaging/                     locks, build.ps1, launcher, installer, sign.ps1, parity     C4-01, C7-01
  ci/native-proof.yml            the proof workflow's SOURCE (not a workflow on main)        C4-01
  tests/                         pytest; differential/, characterisation/, e2e/, fixtures/
```

The engine's LOGIC stays where it is: `physical_ai_tools/physical_ai_server/physical_ai_server/` runs
unchanged on the runtime. Files of the arm container and the old GUI that the native app needs
(`feetech_arm_node.py`'s decisions, `feetech_geometry.py`, `scene_split.py`, `camera_ingest_node.py`,
`activation_agent.py`'s pure functions, `camera_bridge.py`, `win_camera.py`, the runner tree) are
IMPORTED from where they are through `edubotics_sources.py` until C7-06 moves them with `git mv`. No
third copy of a twin is ever made.

Data flow of one recording frame: capture process → `>BIQ` over loopback TCP with a preamble secret →
`NativeCameraIngest` → bus topic → sensor node → `Communicator` history → `SlotSampler`; arm link →
`on_follower` / `on_leader` → `/joint_states` and `/leader/action` on the bus → the same histories.
One command: node → `/leader/joint_trajectory` on the bus → `arm_bridge/rail.py` → `traj()` or
`setpoint()`. One browser message: WebView2 → station (cookie, Host, Origin) → relay → rosbridge subset
→ bus.

## 3. Spec B: what this spec depends on, and what it requires

### 3.1 Results this spec waits for (`bDependencies`)

| Result (spec B) | Default assumption | If it fails | Gated packages |
|---|---|---|---|
| Arm-link client API and dev IPC (B14), soft board (B08) | spec B §8.3 as written on 2026-11-25 | only `arm_bridge/link_adapter.py` changes; `link_iface.py` is C's | C4-09, C5-01 … C5-04, C6-01 |
| Seam freeze: protocol 1, IPC 1 (B18) | append-only afterwards | regenerate; N / N−1 rule applies | C7-01, C7-02 |
| S1–S5, S-J (sandbox) | AppContainer + Job + named pipes pass as a standard user | confirm the failure, then the owner decides O11 (Blockly only, WASM, …): C6-02 … C6-04 are replaced, never silently weakened | C6-02, C6-03, C6-04, C7-01 (JDK) |
| S7 (stack imports and records), S8 (size) | the curated cp313 lock works on the embeddable CPython; **CONFIRMED today only that it RESOLVES** (97 packages, numpy 2.2.6, opencv-python-headless 4.13.0.92, no torchcodec) | a missing wheel → another version inside LeRobot's range; the embeddable layout breaks DLL loading → the full python.org layout | C4-01, C7-01 |
| S16 (MSMF in the headless OpenCV wheel) | one OpenCV provider for every process | the capture process alone gets `opencv-python` in its own site directory | C4-10 |
| S10 (Daten with a concurrent reader), S9 (paths) | quiesce the sidecar's readers + retry is enough | generation directories + a pointer file, inside `hub_sync.swap_in` / `recover` | C5-05 |
| S11 (timer jitter) | `time.sleep` ticker + `timeBeginPeriod(1)` + throttling opt-out meets the bar spec B records | a high-resolution waitable timer behind `runtime/timer.py::_wait_until` | C4-04, C5-01 |
| S12 (a second Windows account) | 401, no data | fix in `zones.py` before anything else ships | C4-07 |
| S13 (CH343 without admin, no reset on open) | both ports open for a standard user | (a) driver policy → an IT-sheet line; (b) reset on open → the firmware-restart event already forces a new activation (C4-09) | C4-09, C7-01 |
| S14 (WSL export) | `tar` over `wsl.exe` works for the owning account | upload-first only | C7-05 |
| Standard-user harness (`native/spikes/windows/run_as_standard_user.ps1`, B04) | reused | C writes `native/ci/run_as_standard_user.ps1` | C4-01, C5-08, C6-04 |
| Link-loss bench (B4) | the board stops and holds after about 1 s; teleop `LOST` | only C's sentences and waits change | C5-02 |
| Stall-smoothness bench | a far goal is executed as is (owner Q10); no lag clamp on board sources | the owner decides; C5-01's `max_lag_s` returns to 0.5 | C5-01 |
| Teleop-lag bench, O8 | relay in the arm link; leader samples stamped on the PC | owner's fallback: leader on the HAT's bus → `/leader/action` from the board's state frame with the board stamp | C5-01, C5-02 |
| Collision bench (B6) + O10 | scope = teleop and recording (the board's compiled `{TELEOP}`) | widened by `config_tighten('collision_scope_add', …)`; C5-03's mode table grows; new sign-off | C5-03 |
| O4 (leader mapping) | spec B's `mapping.py` delivers `action_rad`; opaque to the engine | a calibration step on the System page — not in this spec | C5-01, C5-09 |
| O5 (wrist camera), RG-H1 / O7 (HOME) | role `gripper`, 640 × 480; HOME as today | guard-model or contract change = ask-first, not pre-approved | C5-01, C5-04 |
| Firmware image + `firmware_update` (B10) | one image embedded, allowlisted by sha256 | no update UI in the first release | C7-01, C7-02 |

### 3.2 Interface requirements on spec B (what the engine needs from the arm link)

Derived from the node's consumers, not from spec B's text. R-n marks a requirement; "met" refers to
spec B §8 as read on 2026-11-25 (§12.2 lists every mismatch).

1. **R-1 State stream.** Follower position, velocity, signed load fraction, per-servo status, torque
   mask, mode / command source, latch mask, board time (64-bit µs) and PC arrival (monotonic ns), in
   order, no duplicates, at the rate spec B measures; nothing lost across an engine stall of 2 s
   (`SOURCE_STOPPED_S`). *Met* (`on_follower`).
2. **R-2 The recorded action.** For every relayed leader sample: the mapped reading BEFORE any clamp
   and its PC arrival time, delivered also when the sent goal was clamped. *Met* (`on_leader.action_rad`).
3. **R-3 Monotonic time comparable across processes.** `arrival_mono_ns` and the engine's
   `time.monotonic_ns()` are one clock. *Not stated by spec B; assumed by both.* Fenced by C5-01's
   two-process test.
4. **R-4 Trajectory with today's semantics.** A message of n points with the points' own
   `time_from_start` (the first is usually > 0) replaces what runs. *Open:* spec B says "t from 0,
   strictly increasing" (§12.2 M2).
5. **R-5 Setpoints** for inference, one per tick, never buffered. *Met* (`mode('setpoint')`, `setpoint`).
6. **R-6 Torque** on with `Goal = Present` seeding, off always; a refusal carries a code and the
   German sentence. *Met* (`energise`, `torque_off`, `Result.sentence_de`).
7. **R-7 Teleop is a state** the engine can read and must be able to trust for every gate; start
   needs a fresh snapshot for planning; it never resumes by itself. *Met* (`teleop_prepare`,
   `teleop_on`, `on_teleop_state`).
8. **R-8 Events** for every stop the board decides (collision, tracking stop, runaway torque-off,
   link loss, firmware restart, trajectory refused / done), each with a code and sentence. *Met in
   kind* (`on_event`, latches, `clear_latch`); the exact code list is spec B's appendix.
9. **R-9 Discovery verdicts** for the System page: follower found / not provisioned / unconverted,
   leader found / missing, port busy, app too old, firmware too old. *Met* (`on_link_state`,
   `firmware_info`).
10. **R-10 A fake for tests** behind the same client API on Linux, macOS and Windows. *Met on POSIX*
    (soft board through `cc`); on Windows C uses its own `fake_link.py`.
11. **R-11 One starter, one client.** The station starts the process; the robot tier is the client;
    a scan with the robot tier down uses its own short-lived process. *Compatible* with "one client at
    a time; restart = new process + new authkey".
12. **R-12 The heartbeat rule must not trip on the node's legitimate blocking.** The default callback
    group blocks for seconds by design (R1–R3). C's heartbeat is a 20 Hz timer in its own group on the
    main executor, conditional on the sensor loop's liveness. *Needs spec B's confirmation* (§12.2 M4).

## 4. Work packages

### 4.1 Test command and gate ids

| Id | Command (from the repo root unless a `cd` is shown) |
|---|---|
| T-NATIVE | `python -m pytest native/tests -q -p no:cacheprovider` (+ the paths a package names); interpreter = Python 3.13 with `native/packaging/requirements-engine.*.lock` installed; the dependency-free subset also runs as `cd robotis_ai_setup && python -m unittest discover -s tests -p "test_native_c_suite.py"` |
| T-SERVER | `cd physical_ai_tools/physical_ai_server && python -m pytest test/ -q -n auto --dist loadfile -p no:cacheprovider` |
| T-DEPSFREE | `cd robotis_ai_setup && python -m unittest discover -s tests` (or `-p "<file>"`) |
| T-CLOUD | `cd robotis_ai_setup/cloud_training_api && SUPABASE_URL=http://ci.test SUPABASE_SERVICE_ROLE_KEY=ci_test MODAL_TOKEN_ID=ci_test MODAL_TOKEN_SECRET=ci_test EDUBOTICS_HF_TOKEN_KEY=AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA= python -m unittest discover -s app/tests` |
| T-REACT | `cd physical_ai_tools/physical_ai_manager && npm test` (the whole suite) |
| T-ESLINT | `cd physical_ai_tools/physical_ai_manager && npx eslint --ext .js,.jsx --max-warnings 0 src/` |
| T-DIFF | `bash native/tests/differential/record_reference.sh --check` (needs Docker; pulls the pinned reference image) then `python -m pytest native/tests/test_differential.py -q` |
| T-WIN | the `native-windows` leg (and the named job) of `native/ci/native-proof.yml`: on `main` once C4-01b has landed, otherwise on a branch `spike/c-<package>-<yyyymmdd>-<n>` = the package head + ONE commit that copies the file to `.github/workflows/` (message `spike: enable the native proof workflow (never merge)`). Pushed by the build session (owner pre-approved spike pushes; no merge, tag or deploy); the run's summary is copied to `native/ci/results/<package>/` |

| Gate id | Meaning |
|---|---|
| `A-BRANCH-CUT`, `A-Q3-PIPELINE`, `A-RELEASE-241-GREEN` | spec A: 2.41.1 shipped and `release/2.41` cut; that branch has CI and a release path (spec A's Q3); a 2.41.x tag there builds without `main` |
| `B-…` | the spec-B results of §3.1 (`B-S1` … `B-S16`, `B-SJ`, `B-ARMLINK-API`, `B-SOFTBOARD`, `B-PROTOCOL-FREEZE`, `B-STDUSER-HARNESS`, `B-BENCH-LINKLOSS`, `B-BENCH-STALL`, `B-BENCH-TELEOPLAG`, `B-BENCH-COLLISION`, `B-FIRMWARE-ARTIFACT`, `B-FIRMWARE-UPDATE`) |
| `O4`, `O5`, `O5-geometry`, `O7/RG-H1`, `O10`, `O11` | PLAN §4 open points |
| `OWNER-SIGNOFF-*` | a Rule §2 sign-off the owner gave in principle, conditional on its bench (PLAN §2.4): `BOOT`, `TELEOP-GATES`, `COLLISION`, `REST-POSE`, `SANDBOX` |
| `OWNER-CI-EDIT`, `OWNER-MERGE-CLOUD`, `OWNER-UPDATE-KEY`, `OWNER-POLICY`, `OWNER-RAILWAY-SERVICE`, `OWNER-INSTALLER-TECH`, `OWNER-LICENCE-REVIEW`, `OWNER-IMPORT-SCOPE`, `OWNER-RENDER-TOOL`, `OWNER-GO-REMOVAL` | owner decisions or actions of §7 and §12.3 |
| `SPIKE-RUN` | a T-WIN run on a spike branch (build session pushes) |
| `RIG-V1-HAT`, `SCHOOL-PC`, `SCHOOL-LAN`, `IPAD` | needs the converted V1 with the HAT and the tower kit; a locked-down school PC with a standard account; a school network; an iPad 9 and a USB-C iPad |
| `TRIAL-PASSED` | PLAN §5: record → train → Cloud-Inferenz on the V1, success rate against the OMX baseline, approved by the owner (`docs/NATIVE-TRIAL.md`, C5-10) |

### 4.2 Index (full text in Appendices 5 and 6)

Proof column: **M** this macOS host can prove it; **L** today's `python-tests` through the bridge test;
**W** a Windows proof run; **R** rig; **S** school PC; **I** iPad; **O** owner sign-off or action.

| Id | Title | dependsOn | externalGates | risk | Proof |
|---|---|---|---|---|---|
| C4-00 | `main` stops building and tagging the WSL product | — | `A-BRANCH-CUT`, `A-Q3-PIPELINE`, `OWNER-CI-EDIT` | high | M, O |
| C4-01 | Native Python stack: hash lock, proof workflow, server suite green on it | C4-00 | `B-S7`, `B-S8`, `B-STDUSER-HARNESS`, `SPIKE-RUN` | high | W (+M for the shape tests) |
| C4-01b | The proof workflow runs on `main` | C4-01 | `OWNER-CI-EDIT` | high | M, O |
| C4-02 | Remove what the owner removed | C4-01 | — | high | M, L |
| C4-03 | Messages built from the IDL text at import | C4-02 | — | medium | M, L |
| C4-04 | The compatibility runtime and its differential proof | C4-03 | `B-S11`, `SPIKE-RUN` | high | M (Docker), L, W |
| C4-05 | The robot tier boots: today's node on the runtime | C4-04 | `SPIKE-RUN` | high | M (a venv with LeRobot 0.5.1), W |
| C4-06 | The rosbridge subset and the MJPEG source | C4-05 | `SPIKE-RUN` | high | M (Docker), W |
| C4-07 | The station front: zones, sessions, static files, proxies | C4-06 | `B-S12`, `SPIKE-RUN` | high | M, L, W |
| C4-08a | The station's `/api/system`, settings, ownership of the robot tier | C4-07 | — | high | M, L |
| C4-08b | React: station mode (RC-1 … RC-6) | C4-08a | — | medium | M |
| C4-09 | The arm bridge | C4-05, C4-08a | `B-ARMLINK-API`, `B-SOFTBOARD`, `OWNER-SIGNOFF-BOOT`, `RIG-V1-HAT` | high | M (fake + soft board), R, O |
| C4-10 | The capture process and its ingest | C4-08a | `B-S16`, `SPIKE-RUN`, `O5` | high | M (fakes), W, S |
| C4-11 | The tower kit is whole: inventory gate | C4-09, C4-10 | `RIG-V1-HAT` | medium | M, R |
| C4-12 | The host; the Phase 4 end-to-end run | C4-08b, C4-11 | `SPIKE-RUN`, `SCHOOL-PC`, `RIG-V1-HAT` | high | W, M (logic + Playwright), S, R |
| C4-13 | Phase 4 documentation | C4-12 | — | low | M |
| C5-01 | The V1 records: flags, wrist camera, recorded action, clocks | C4-11 | `B-BENCH-TELEOPLAG`, `B-BENCH-STALL`, `O4`, `O5-geometry`, `B-S11`, `B-S13` | high | M (sim), R |
| C5-02 | Teleop is a state: `home → sync → teleop`, gates, link loss | C5-01 | `B-BENCH-LINKLOSS`, `OWNER-SIGNOFF-TELEOP-GATES`, `RIG-V1-HAT` | high | M (sim), R, O |
| C5-03 | The collision stop's engine half | C5-02 | `B-BENCH-COLLISION`, `O10`, `OWNER-SIGNOFF-COLLISION` | high | M (sim), R, O |
| C5-04 | The orderly end: rest pose, then torque off | C5-02 | `O7/RG-H1`, `OWNER-SIGNOFF-REST-POSE`, `RIG-V1-HAT` | high | M (planner proof), R, O |
| C5-05 | Daten and the recorder on Windows: portability layer | C4-11 | `B-S10`, `B-S9`, `SPIKE-RUN` | high | M (POSIX unchanged), W |
| C5-06 | The Hugging Face token lives in memory | C5-05 | — | high | M, W |
| C5-07 | A model from another robot is refused | C5-01 | `OWNER-MERGE-CLOUD` | high | M, L |
| C5-08 | Recorder and Daten smokes on Windows as a standard user | C5-05, C5-06 | `B-STDUSER-HARNESS`, `SPIKE-RUN` | medium | W |
| C5-09 | V1 pictures (RC-9) | C5-01 | `O4`, `OWNER-RENDER-TOOL` | low | M |
| C5-10 | Phase 5 documentation and the trial protocol | C5-08 | — | low | M |
| C6-01 | Roboter Studio and the manual modes on the arm bridge | C5-02 | `B-ARMLINK-API`, `RIG-V1-HAT` | high | M (sim), R |
| C6-02 | The code RPC over named pipes on Windows | C6-01 | `B-S4`, `SPIKE-RUN` | high | M (POSIX), W |
| C6-03 | The Windows sandbox: broker, AppContainer, Job, JDK | C6-02 | `B-S1`, `B-S2`, `B-S3`, `B-S5`, `B-SJ`, `O11`, `OWNER-SIGNOFF-SANDBOX`, `SPIKE-RUN`, `SCHOOL-PC` | high | W, S, O |
| C6-04 | Rule §2's four conditions re-proven; code smoke on Windows | C6-03 | `B-STDUSER-HARNESS`, `OWNER-SIGNOFF-SANDBOX`, `SPIKE-RUN` | high | W, O |
| C6-05 | Phase 6 documentation | C6-04 | — | low | M |
| C7-01 | Packaging: one build, two installers, signing hook, parity gate | C5-07, C5-08, C6-04 | `B-PROTOCOL-FREEZE`, `B-S7`, `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT`, `OWNER-CI-EDIT`, `OWNER-INSTALLER-TECH`, `OWNER-LICENCE-REVIEW`, `SCHOOL-PC` | high | W, S, O |
| C7-02 | Update channel, N / N−1, firmware updates | C7-01 | `OWNER-MERGE-CLOUD`, `OWNER-CI-EDIT`, `OWNER-UPDATE-KEY`, `B-FIRMWARE-UPDATE`, `SCHOOL-PC` | high | M (cloud, logic), W, S, O |
| C7-03 | iPad as the station's screen: the lan zone | C7-01 | `IPAD`, `SCHOOL-LAN`, `OWNER-POLICY` | high | M (logic), I, O |
| C7-04 | The cloud-host build (RC-12) | C4-08b | `OWNER-CI-EDIT`, `OWNER-RAILWAY-SERVICE`, `IPAD` | medium | M, I, O |
| C7-05 | Data import from the old product | C7-01 | `B-S14`, `OWNER-IMPORT-SCOPE`, `SCHOOL-PC` | medium | M (fake `wsl`), S |
| C7-06 | Remove the WSL stack from `main` | C7-02, C7-05 | `TRIAL-PASSED`, `OWNER-GO-REMOVAL`, `A-RELEASE-241-GREEN`, `OWNER-CI-EDIT` | high | M, L, W, O |
| C7-07 | Remove the OMX from the engine and the student build | C7-06 | `TRIAL-PASSED`, `OWNER-GO-REMOVAL` | high | M, L |
| C7-08 | Engine step 2a: honest imports | C7-07 | — | high | M, L, W |
| C7-09 | Engine step 2b: the lane table | C7-08 | — | high | M, L, W |
| C7-10 | Engine step 2c: the node file by function | C7-09 | — | high | M, L |
| C7-11 | Documentation: CLAUDE.md rewritten | C7-10 | — | medium | M |

Lenses: every `high` package gets `correctness, delivery, regression`; `medium` the lenses its
appendix entry names; `low` gets `combined`.

**Phase exit gates (PLAN §6), mapped.** Phase 4: C4-12's Playwright run (CI half) + the same sequence
on the rig (`RIG-V1-HAT`). Phase 5: C5-08 (smokes) + `TRIAL-PASSED`. Phase 6: C6-04 +
`OWNER-SIGNOFF-SANDBOX`. Phase 7: C7-01's install as a standard user on a clean Windows 11
(`SCHOOL-PC`) + C7-03's checklist (`IPAD`).

**The removal order (hard requirement).** C7-06 and C7-07 run only after `TRIAL-PASSED` and
`OWNER-GO-REMOVAL`, after the import (C7-05) and the update channel (C7-02) exist, and after
`release/2.41` is proven able to build and release without `main` (`A-RELEASE-241-GREEN`). Today's
fleet is kept working by three fences that exist BEFORE anything is deleted: C4-00 (main cannot ship a
WSL build by accident), `test_legacy_client_contract.py` (C7-06: the cloud keeps every request a
2.41.x client makes), and C7-02's test that the old `/version` keys are byte-identical.

## 5. What this round does not do (and the trigger that brings it in)

| Not done | Trigger |
|---|---|
| A typed engine API instead of the rosbridge subset | owner decision after C7-10 (PLAN §2.5 "a typed interface later") |
| Removing `/huggingface/control` entirely (only its `download` mode goes) | `test_wire_inventory.py` shows no caller after C4-02 → step 2 |
| A faster on-screen stop (`stop('path')` on „Stopp") | bench shows the ≤ 1 s chunk tail is too long; needs a Rule §2 note (it changes when the arm stops) |
| Catching callback exceptions instead of exit → respawn | owner decision; it changes crash behaviour (Appendix 1 A3) |
| Changing the tower guard's arm model, `V1_LINK_BOXES`, any `TOWER_*` constant for the wrist camera | O5 delivers a camera that leaves box 5 → ask-first |
| Touch fixes for the iPad (O2) | the checklist of C7-03 → the owner picks |
| The iPad remote app, Bluetooth | PLAN tracks beside the phases; O1 |
| A V1 engine on the Orange Pi; any Pi change | never (PLAN §2.3: frozen) |
| MSI packaging | a pilot school's IT requires it (question Q-C2) |
| Windows code signing beyond the hook | the legal entity exists (PLAN §2.2) |
| TLS on the lan zone | owner reverses Q23 |
| A persisted erasure queue, the student export button, other open cloud work | unrelated; `docs/KNOWN-ISSUES.md` |
| Removing the OMX entries from the fixture contract block | never without re-checking every kit (it changes `contract_hash()`) |
| A second OpenCV provider | S16 fails |
| numpy / Python moves for the WSL images | `release/2.41` only |

## 6. Invariants and their fences

The full disposition is Appendix 3. The ones a coder is most likely to break, with the fence:

| Invariant | Fence |
|---|---|
| The node file is not edited in step 1 (path, method names, text) except where a package names the exact lines | `native/tests/test_node_file_is_where_tests_expect.py` (C4-04); `git diff --stat` in C4-05's acceptance |
| The shim never reaches a ROS image and is on `sys.path` only through `bootstrap.install()` | `native/tests/test_compat_isolated.py` |
| No rosbridge client can publish, advertise or serve | `test_rosbridge_subset.py` (Appendix 1 A5 row 10, CONFIRMED hole in real rosbridge) |
| `/task/status` is never latched | transcript case `task_status_is_not_replayed` |
| The default group's mutual exclusion (R1–R3) | differential r01–r03 + `test_lane_snapshot.py` |
| Nothing moves before `/edubotics/activate`; a refused glide leaves torque on | `test_activation_bridge.py`, `test_arm_bridge_home.py` |
| Teleop on refuses exactly the PLAN §2.4 set, and only that set | `test_teleop_gates.py` |
| The recorded action is the mapped leader reading before any clamp | `test_recorded_action_is_the_leader_reading.py` |
| A stop finalizes a running recording inside the budget chain | `native/tests/test_stop_budget.py`, the smoke's shutdown twins |
| Every tower-kit piece is live | `test_tower_kit_inventory.py` (Appendix 2) |
| The local zone is unreachable for another Windows account; the zones never accept each other's cookie | `test_front_local_zone.py`, `test_front_lan_zone.py`, gate `B-S12` |
| The token is in no file | `test_hf_token_memory.py` |
| The four conditions of the second execution path | C6-04 |
| `edubotics_devboard`, `native/bench`, `native/spikes` never ship | `test_no_devboard_import.py`, `app_source_parity.py` |
| The installed app is the repo | `app_source_parity.py` |
| The cloud keeps serving 2.41.x clients | `test_legacy_client_contract.py`, `test_version_native_keys.py` |

**Unfenced today, relied on here** (each gets its fence in the package named; Appendix 3 C4): the
non-latched `/task/status`; the node file's path as a test contract; `feetech_arm_node.py` importable
as a library; cross-process monotonic time; the default group's exclusion as a safety property.
**Still unfenced after this spec:** the Windows budget of the tower guard (no number exists; C4-01
only records it); real camera capture on Windows (GitHub runners have no camera; `SCHOOL-PC` / rig);
the lan zone's plain HTTP (accepted by the owner).

## 7. Ask-first items (CLAUDE.md "When to ask the user") this work touches

| Item | Where | Pre-approved by PLAN / VERIFICATION? |
|---|---|---|
| Editing CI/CD config | C4-00, C4-01b, C7-01, C7-02, C7-04, C7-06 | **No.** Spike-branch proof runs are pre-approved (PLAN, proof status paragraph); a workflow on `main` is not. Raised as Q-C8 (and it is spec B's Q-B1). Nothing before C4-01b needs it except C4-00 |
| `git push` | T-WIN runs | Pre-approved for `spike/*` branches only, by the build session; never by a coder or by me |
| Safety paths: the activation gate (dropping the `=0` rollback) | C4-09 | In principle (P§2.4 "Boot", "Energise"); the dropped rollback is **not** stated → Q-C6 |
| Safety paths: collision gating, the two HOME families and the V1's HOME as recovery pose | C5-03 | In principle (P§2.4, Q16), conditional on the collision bench and O10. Not blanket |
| Safety paths: the leader gates (HIGH-6, the manual block, the cloud refusal) re-keyed | C5-02 | Yes (P§2.4 "Teleop on blocks …", Q31), conditional on the link-loss bench |
| Safety paths: the fixture contract (the rest pose) and every constant the guards read | C5-04 | The rest pose joining the contract: yes (P§2.4 "Orderly end"). Its VALUE and the resulting `contract_hash()` change: owner signs (`OWNER-SIGNOFF-REST-POSE`) |
| Safety paths: the tower guard's model for the wrist camera | not touched | **Not pre-approved**; gate `O5-geometry` |
| Safety paths: the second execution path's sandbox | C6-02 … C6-04 | In principle (P§2.4 "Student-code sandbox"), conditional on S1–S5; a failure goes to O11 |
| The manual-mode arbiter / lock order, the motion-lock policy | not changed | C5-02's glide takes the EXISTING transient manual claim; no new lock, no new order |
| Renaming files other layers reference; env var names | C4-08a (`robot_env.py`), C5-05 (`EDUBOTICS_DATA_ROOT`), C7-06 (moves) | Implied by P§1 (no compose); each move is listed in its package |
| A merge to `main` that deploys the cloud API (W2 fires on the path) | C5-07, C7-02 | **Owner action** (`docs/deploy/MERGE-CHECKLIST.md`); both changes are additive, no migration |
| Production secrets | C7-02 (the update manifest's Ed25519 key) | **No** → Q-C4. Spec B's keys are its Q-B3 |
| Changing `GUI_RELEASE_REPO` / the update channel | C7-02 adds variables, changes none | The new workflow is production: owner starts it |
| Writing the policy key and a firewall rule | C7-03 (the per-machine installer, run by IT) | Yes in substance (P§2.3 "switched on only by IT policy … the per-machine installer, which also adds the inbound firewall rule") |
| Railway: a new service | C7-04 | **No** → `OWNER-RAILWAY-SERVICE` |
| `wsl --unregister`, volume deletion | never; C7-05 is fenced against it | — |
| Stopping a student's training; RunPod; Modal deploys; migrations | not touched | — |
| Reintroducing a software inference guard | none | — |

No package before C4-09 needs a sign-off that does not exist yet, except `OWNER-CI-EDIT` for C4-00.

## 8. What this machine cannot prove

Host: macOS arm64, Docker available, `python3` 3.13.13 (not 3.14.5 as the matrix says), conda env
`lerobot` (Python 3.12.13, numpy 2.2.6, OpenCV 4.13.0, **LeRobot 0.5.2 not 0.5.1, no `cryptography`,
no `pytest-xdist`, no `pupil_apriltags`**), no `pwsh`, no Windows, no robot, no iPad.

| Cannot be proven here | Packages whose real proof is elsewhere |
|---|---|
| Anything on Windows: pywebview / WebView2, AppContainer, Job Objects, named pipes with security descriptors, MSMF, `LockFileEx`, timer jitter, installers, the firewall rule | C4-01, C4-04 (timer leg), C4-07 (S12), C4-10, C4-12, C5-05, C5-08, C6-02, C6-03, C6-04, C7-01, C7-02, C7-03 → `SPIKE-RUN`, `SCHOOL-PC` |
| The server suite on CI's pinned stacks (1.26.4 leg; the native lock) | every package that edits the server package → CI |
| LeRobot-dependent tests at 0.5.1 | C4-05, C5-01, C5-08 → the native lock (a fresh venv on this host would do; I did not build one) |
| The real detector tests (`pupil_apriltags`) | C4-11 → CI (`EDUBOTICS_REQUIRE_PUPIL=1`) |
| The reference image (amd64, 7 GB) | C4-04 … C4-06 record against it in CI; here I used `ros:jazzy-ros-base` (arm64) |
| Anything on the arm: timing, teleop, collision, the rest pose, the arm check on the native app | C4-09, C4-11, C5-01 … C5-04, C6-01 → `RIG-V1-HAT` |
| Camera capture on real hardware | C4-10 → `SCHOOL-PC` / rig |
| A locked-down school PC (AppLocker, frozen PCs, device policies) | C4-12, C6-03, C7-01, C7-05 → `SCHOOL-PC` |
| iPad Safari | C7-03, C7-04 → `IPAD` |
| The cloud suite on CI's pins (here 7 failures on Python 3.13 without FastAPI) | C5-07, C7-02 → CI |

## 9. Rollback

| Phase | What a single variable, setting or revert does |
|---|---|
| 4–6 | Nothing built here ships to a school from `main` before C7-01; rollback is `git revert` of the package. C4-00's revert restores the `docker-publish` trigger. The WSL product is untouched on `release/2.41` |
| 5 | `wrist_camera = false` (settings) returns to one camera; `EDUBOTICS_ARM_TRIM=0` and `EDUBOTICS_HOME_FLOOR_TOL_M=0` keep working (they are in `robot_env.FORWARDED`). The cloud reserve's two keys are additive: revert + W2 |
| 6 | The sandbox has no off switch (a code run without it would break Rule §2 condition 4); the rollback is "no code runs" — the station does not start the broker, and the node refuses in German (`runner_down`), Blockly keeps working |
| 7 | Per-user install: run the previous installer. An advertised version: start `publish-native-version` with the previous version. `LanMode = 0` closes the lan zone. `UpdateMode = managed` stops self-updates. A firmware is never rolled back by the app (owner Q25): spec B's roll-forward rule |
| 7 removal | `git revert` of C7-06 / C7-07 restores the trees; the WSL product never depended on `main` after C4-00 |

## 10. Code-truth corrections (documents vs. the code; the code wins)

1. **PLAN §3 item 6 / VERIFICATION §4.6** ("a page from a non-loopback host is a Pi, so the engine
   serves the Pi agent's contract") covers the iPad only. The PC's own window is a LOOPBACK page: the
   System tab is `piOnly` (`StudentApp.js`: `.filter((n) => piMode || !n.piOnly)`), and Pi mode cannot
   simply be switched on for it — `features/piAuth/piAuth.js::ensurePiSession` would demand a cloud
   ticket before any rosbridge connection (offline recording gone) and
   `utils/robotLocality.js::robotIsRemote` would flip. Hence RC-1's station mode. CONFIRMED by reading.
2. **PLAN §6 Phase 4 gate** ("the React build connects …") cannot be met by an unchanged build for the
   same reason; RC-1 … RC-6 are its precondition.
3. **research/01 §10** ("today's node … runs with import-level changes only") is not literally true:
   three module-top imports stop it — `communication/communicator.py` imports `rosbag_recorder.srv`,
   `data_processing/data_converter.py` imports `cv_bridge`, and `physical_ai_server.py` imports
   `InferenceManager` (torch and `lerobot.policies` at import). C4-02 and C4-05 remove them first.
   CONFIRMED (`grep`).
4. **research/01 §2.8** (prototype "latched `/task/status`"): both publishers are VOLATILE
   (`Communicator.init_publishers`; VERIFICATION §6 A4). CONFIRMED by reading.
5. **research/03 §3.1** ("`roboter_studio_control.py`: drop with the OMX"): `LeaderToggle.jsx`,
   `useRsBridgeStatus.js` and the preview leader gate use that JSON contract, and with a V1 leader it
   is the teleop switch. It is served same-origin (Appendix 4 B4).
6. **VERIFICATION §6 C2** is right and narrower than it reads: only
   `scene_provenance._write_into_meta` opens a directory unguarded; the same pattern in
   `workflow/autocal/store.py` and `hf_token_crypto.write_key_file` is already inside `except OSError`.
   CONFIRMED by reading; the Windows failure itself is PLAUSIBLE.
7. **VERIFICATION §6 C3** CONFIRMED by simulation (`fcntl` made unimportable): `hub_sync`,
   `daten.hub_reads`, `daten.library`, `daten.node_service` fail to import. A naive scan also flags
   `lerobot_dataset_wrapper` and `inference_manager` — a false positive (pyserial's POSIX backend).
8. **CLAUDE.md, v1_studio section** says the boot-home floor decision is
   `feetech_arm_node.boot_home_floor_decision` — correct; **research/01 §4.2 item 7** lists it under
   "stdlib geometry". All of `boot_home_floor_decision`, `boot_home_tower_decision`,
   `boot_home_resend_refusal`, `tower_glide_state`, `tower_fall`, `tower_state_payload`,
   `build_boot_home`, `boot_home_verify_decision` are module-level in `feetech_arm_node.py`, whose top
   imports rclpy; the engine imports that file as a library under the shim. CONFIRMED.
9. **CLAUDE.md, React section** ("rendered by the untracked `tools/frontend-harness/render-robot-pictures.sh`"):
   that directory does not exist in this checkout. C5-09 is gated on the owner providing it. CONFIRMED (`ls`).
10. **The test matrix handed to me** (2026-09-20): `python3` is 3.13.13 here, not 3.14.5; the `lerobot`
    env has no `pytest-xdist` (the server suite ran serially, 22 min 52 s), carries LeRobot 0.5.2 and
    no `cryptography`. CONFIRMED.
11. **CLAUDE.md "Common commands"** (gui suite "Ran 3390 … errors=5"): here `Ran 3218`, `errors=10`
    (nine `No module named 'yaml'`), `skipped=92` — environmental.
12. **`RUN/runner_limits.py`** imports `resource` at module top and `supervisor.py` imports it, so the
    supervisor's reusable parts cannot be imported on Windows as they are (research/03 §6 treats the
    supervisor as a design, not as importable code). CONFIRMED.
13. **research/03 §8.1** proposes that the capture process serves `/video/stream` so frames never
    transit the recorder's process. They transit it anyway (the recorder needs them); the robot tier
    serves MJPEG from the newest frame it already holds. Design choice, stated so nobody builds both.
14. **spec B §8.4** says each source keeps today's `ClockMap` with `MAX_LAG_S 0.5`. With that clamp a
    backlog older than 0.5 s loses its spacing (`capture_timeline.ClockMap`, CONFIRMED constant);
    C5-01 lifts it for the two board sources and proves no spurious gap re-record.

## 11. Probes run (all under `docs/plans/2026-11-20-native-app-firmware/scratch/architect-C/`)

| # | Command | Observed |
|---|---|---|
| P1 | `git rev-parse HEAD`, `git status --porcelain` at start | `66382d27…`, clean |
| P2 | `find PKG -name '*.py' \| wc -l`; `wc -l physical_ai_server.py`; `grep -rlE '^\s*(import rclpy\|from rclpy)'` | 111 files, 61 088 lines; node 8 542 lines; 8 rclpy importers, 7 message importers |
| P3 | `probes/win_import_blockers.py` (POSIX-only stdlib made unimportable, every module imported) | 95 import; blocked by `fcntl`: `hub_sync`, `daten.hub_reads`, `daten.library`, `daten.node_service` (+ two false positives through pyserial) |
| P4 | `docker run ros:jazzy-ros-base` + `apt install ros-jazzy-rosbridge-server`; `probes/rosbridge_reference_client.py` | rosbridge 2.7.1; the 14 rows of Appendix 1 A5, incl. `"Service /nope/service does not exist"` verbatim and a client `publish` reaching a ROS subscriber |
| P5 | `probes/rclpy_semantics_reference.py` in the same container | Appendix 1 A2 (group concurrency 1 / 2 / 8; timer catch-up once then the original grid; guard coalescing; latched replay; exception leaves `spin`) |
| P6 | per-API `grep -rE` counts over the package | Appendix 1 A1 item 3 |
| P7 | a Python scan of `MGR/src` (non-test) for the server's and the arm container's names | 31 service names, 20 topics named by React; not named: `/get_policy_list`, `/get_saved_policies`, `/browse_file`, `/dataset/edit`, `/dataset/get_info` |
| P8 | `grep -ln "'physical_ai_server.py'" test/*.py` | 41 files |
| P9 | T-SERVER serially in the `lerobot` env (`--continue-on-collection-errors`) | 4 217 passed, 53 failed, 13 skipped, 14 errors, 1 372 s. Causes: `cryptography` missing (28), LeRobot 0.5.2 (15 incl. the collection error), the owner's uncommitted `test_autocal_service.py` (20). No numpy-2 or OpenCV failure |
| P10 | T-DEPSFREE with `python3` 3.13.13 | Ran 3 218, errors=10 (PyYAML missing: 8 modules + 2 tests), skipped=92 |
| P11 | pi_agent suite | Ran 769, OK (skipped=1) |
| P12 | T-CLOUD with `python3` 3.13.13 | Ran 1 374, failures=7, skipped=28 (4 need FastAPI in a child interpreter; 3 others not triaged: `test_two_instances_claim_one_row_once`, two `CkptBad` tests) — not CI's stack |
| P13 | T-REACT, T-ESLINT | 349 files, 5 991 passed, 2 expected fail; eslint exit 0 |
| P14 | `python3 -m unittest discover -s tests -p "test_scene_split.py"` | Ran 80, OK on OpenCV 4.13.0 / numpy 2.4.6 |
| P15 | `uv pip compile` of the engine's direct pins for `x86_64-pc-windows-msvc`, Python 3.13, `--only-binary :all:` | resolves: 97 packages; numpy 2.2.6, opencv-python-headless 4.13.0.92, torch 2.7.0, torchvision 0.22.0, av 15.1.0, pyarrow 25.0.0, huggingface-hub 1.23.0, pupil-apriltags 1.0.4.post11; no torchcodec; rerun-sdk, wandb, cmake, imageio-ffmpeg present in the full closure |
| P16 | reads: `piMode.js`, `pageHost.js`, `robotLocality.js`, `piAuth.js`, `authGate.js`, `StudentApp.js`, `SystemPage.js`, `nginx.conf`, `agent.py` router and `handle_status`, `pi_tickets.py`, `routes/version.py`, `inference_sessions.py`, `v1_studio_config.yaml`, `robot_profiles.py`, `communicator.py`, `collision_monitor.py`, `scene_provenance.py`, `hub_sync.py`, `camera_bridge.py`, `camera_ingest_node.py`, `feetech_arm_node.py`, `activation_agent.py`, `runner_limits.py`, `supervisor.py`, `ci.yml::python-tests`, the bringup launch | the facts tagged CONFIRMED in the appendices |
| P17 | `ls tools/frontend-harness` | absent |
| P18 | `git status --porcelain` during and at the end | see the tree check at the end of §12 |

Not probed (stated so nobody assumes it): the released 2.41.0 server image; anything on Windows;
LeRobot 0.5.1 in a fresh venv; spec B's client (it does not exist as code yet); rclpy's ready-entity
order.

## 12. Open risks, seam mismatches, owner questions

### 12.1 Open risks

| # | Risk | Severity | Handling |
|---|---|---|---|
| K1 | One of R1–R19 is reproduced "almost": the runtime passes its scenarios and the node still behaves differently under load | High | characterisation transcripts against the real stack (Appendix 1 A7), added per area; the rig run of every phase gate |
| K2 | The compat runtime's Windows timer misses the on-time rule (`ON_TIME_TICK_PERIODS` 1.5 at 30 fps = 50 ms) | High | S11's bar; the runtime records jitter on every Windows run; alternative primitive named |
| K3 | GIL load in the robot tier (node + rosbridge JSON + base64 camera frames + MJPEG + ingest) on a slow laptop | High | measured in C4-12's run and on `SCHOOL-PC`; alternative: MJPEG and the camera liveness subscriptions served by the capture process |
| K4 | `main` and `release/2.41` drift in shared server code; a fix is applied to one only | Medium | spec A's cherry-pick rule; `test_legacy_client_contract.py` guards only the cloud contract |
| K5 | The station is a new network-facing program (lan zone) written by us | High | it ports `pi_auth.py` rather than re-inventing it; lockstep test; the listener exists only under an admin-written policy |
| K6 | A node crash loop (respawn every 2 s) hammers the arm link with reconnects | Medium | supervisor back-off after 3 exits in 60 s (C4-08a) |
| K7 | Two React "modes" already exist (Pi, Windows) and this adds station and cloud; a wrong branch shows the wrong surface | Medium | RC-1's four-marker × two-host truth table; the Pi snapshot must equal today's |
| K8 | GPL components in a proprietary installer (x264 inside the PyAV wheel; the JDK is GPLv2 + Classpath Exception) | Medium (legal) | `OWNER-LICENCE-REVIEW` before any non-pilot distribution; the notices are generated in C7-01 |
| K9 | The owner's working tree changed under this spec (see the tree check); line numbers in my notes may be stale | Low | the spec cites symbols; every "files.may" names files, not lines |
| K10 | `CLAUDE.md` is edited by spec B's B19 and by C4-13 / C5-10 / C6-05 / C7-11 | Low | the later package rebases; each touches its own section |
| K11 | The rest pose cannot be found (no pose is both tower-clear from every start and stable when limp) | Medium | then the orderly end is "the tower question, then torque off" for every stop — today's behaviour — and the owner is told; C5-04 says so in its record |
| K12 | The lock's four unused heavy packages (rerun-sdk, wandb, cmake, imageio-ffmpeg; CONFIRMED in the closure) | Low | C4-01's curated `--no-deps` lock leaves them out; `test_stack_lock.py` asserts it |

### 12.2 Seam mismatches with spec B (read 2026-11-25, 08:40; B was still being written)

| # | Mismatch | Proposed resolution |
|---|---|---|
| M1 | Test location: B's D-B2 puts every `native/` test into `robotis_ai_setup/tests/test_native_*.py`; C's tests are pytest under `native/tests/` | Both stand. C's ONE bridge file follows B's naming (`test_native_c_suite.py`) so today's job runs C's dependency-free tests too. No file overlaps |
| M2 | `traj` points: B says "t from 0, strictly increasing"; today's rail messages start at a `time_from_start` > 0 and are what `feetech_arm_node` accepts | B's client must accept exactly what the driver's subscriber accepts. C delivers a fixture of real rail messages (`native/tests/fixtures/rail_messages_v1.json`, recorded from `_trajectory_publisher` in C4-09) for B's `DriverParity` test |
| M3 | `setpoint()` only in mode `setpoint` | Adopted: the bridge enters that mode with the node's `on_inference` and uses `traj` for everything else, a one-point message included |
| M4 | Heartbeat: B wants it "from the engine's control loop, not a free-running thread" | C's rule (R-12): a 20 Hz timer in its own group on the main executor, conditional on the sensor loop's liveness. The default group cannot be the source: it blocks for seconds by design. B to confirm, else the board's link watchdog trips during a normal `/workflow/start` |
| M5 | Proximity for `teleop_on`: B checks all six joints, the claw included; PLAN and today's code speak of the arm | Adopted: the sync glide's target includes the mapped leader claw value |
| M6 | German sentences: B owns every code's sentence; my first draft built them from the driver's functions | Adopted B's: `Result.sentence_de` passes through unchanged. B's lockstep test reads `feetech_arm_node.py`, which C7-06 moves: C7-06 updates that test's path in the same commit |
| M7 | Spike workflow: B's file triggers on `spike/**` and selects jobs by branch-name prefix | C's branches are `spike/c-…` and copy only C's file, so B's jobs never run there; B's `test_native_spikes_workflow.py` is about B's file alone |
| M8 | Runner: B uses `windows-2025` | Adopted |
| M9 | `ClockMap` lag clamp (§10 item 14) | C's change, inside C5-01; no B file involved |
| M10 | Who starts the arm link, and scans with the robot tier down | R-11: the station starts it; a scan uses a short-lived process. B's "one client" rule allows it |
| M11 | Firmware update: B makes consent and "arm laid down" the engine's | Adopted in C7-02 |
| M12 | `CLAUDE.md` and the ask-first list are edited by both specs' documentation packages | K10 |

Spec A: no conflict in files. A's Q3 (CI and a release path for `release/2.41`) must be answered and
built before C4-00 removes `main`'s WSL build, or nobody can ship a WSL fix; that is gate `A-Q3-PIPELINE`.
Of spec B I read the main file's §0–§2, B04, B05, B13–B19 and §4–§10, §13; I did not read its two
appendices in full (the code table and the IPC message list are taken as spec B's). Of spec A I read
only the branch cut and Q3.

### 12.3 Owner questions (genuine forks; everything else is decided above)

| Id | Question | Options | Recommendation | Why |
|---|---|---|---|---|
| Q-C1 | After `release/2.41` is cut: does `main` stop publishing WSL images and refuse tags until the native release exists (C4-00)? | (a) yes, as soon as spec A's Q3 pipeline exists; (b) keep `main` building the WSL product until C7-06 | (a) | With (b) every change to the shared server package must keep the ROS images building and passing their smokes for a year; with (a) `main` is free and the fleet is served by the branch the plan names |
| Q-C2 | Installer technology for the per-machine channel | (a) Inno Setup for both channels from one script; (b) a WiX MSI for the per-machine channel | (a) now | The toolchain, the German wizard and the licence wiring exist; Intune, GPO start-up scripts and opsi install a silent EXE. Trigger for (b): a pilot school's IT asks for MSI |
| Q-C3 | What does "data import from WSL" bring over? | (a) `v1_studio` datasets and the arm check into the app; every other dataset as a backup folder the app does not list; (b) everything into the app's data root; (c) no copy, an upload-first instruction only | (a) | The native app is V1-only: an OMX dataset can be neither resumed (the D4 robot-type refusal) nor fetched (`hub_reads.refusal_of` → `other_robot`, CONFIRMED); whether a LOCAL one would still be listed I did not trace. They must not be lost, and they should not sit in the V1 app's library |
| Q-C4 | The update manifest's signature | (a) Ed25519, the private key created and held by the owner, the manifest signed by hand before `publish-native-version`; (b) the same key as a GitHub secret; (c) no signature for the pilot (hash and release-repository pin only, as today) | (a) | Today hash and URL come from the same API; a signature under a key that never touches CI closes that. It needs no legal entity |
| Q-C6 | The activation gate's rollback `EDUBOTICS_REQUIRE_ACTIVATION=0` (the arm homes at start) | (a) not carried into the native app; (b) carried as a setting | (a) | It existed to roll back to the pre-gate entrypoint, which is gone; a setting that makes an arm move unattended is a hazard. Rule §2 path, so it is yours to confirm |
| Q-C7 | Maintenance on a lan (iPad) session | (a) teacher or admin only, as on the Pi (SA-12); (b) any role, like the PC's own window | (a) | You decided "any role, without a claim step" for ACCESS; a factory reset from a student's iPad is a different thing |
| Q-C8 | CI for the native product on `main` (the same question as spec B's Q-B1) | (a) proof runs on spike branches until you say otherwise, then ONE workflow file called from `ci.yml` (C4-01b); (b) add it now | (a), and decide (b) before C4-12 | Spike runs are pre-approved; a job on `main` is an ask-first CI edit. Without it, merges to `main` are protected only by today's job (the bridge test) |
| Q-C9 | The cloud-host build's home | (a) a second Railway service from this repository, created by you; (b) served by the teacher-web service under a path | (a) | (b) would put the student app and the teacher web under one CSP and one deploy gate |
| Q-C10 | GPL components in the installer (x264 inside PyAV; the JDK) | (a) a licence review before any non-pilot distribution; (b) before the first pilot installer | (a) | The robot images ship the same wheel today, and the installer already carries a written source offer; the pilot is small |
| Q-C12 | `robotis_ai_setup/pi_agent/` on `main` | (a) deleted with the WSL stack in C7-06 (the Pi lives on `release/2.41`); (b) kept on `main` | (a) | The Pi is frozen; a second, drifting copy on `main` would be read as live code. The station's robot login is a port with a lockstep test until then |

### 12.4 Tree check

`git status --porcelain` was empty at the start. During my run FOUR, then SIX tracked files became
modified by someone else (the owner's working tree): `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`,
`docs/KNOWN-ISSUES.md`, `physical_ai_tools/physical_ai_server/physical_ai_server/physical_ai_server.py`,
`…/workflow/autocal/service.py`, `…/test/test_autocal_service.py` (an arm-check rest-window fix in
flight). I modified no tracked file, staged nothing, committed nothing, switched no branch. Everything
I wrote is under `docs/plans/2026-11-20-native-app-firmware/` (gitignored): this spec, its six
appendices and `scratch/architect-C/`. One local container (`edu-archC-ros`) and the pulled image
`ros:jazzy-ros-base` were created for the probes; the container is removed at the end.
