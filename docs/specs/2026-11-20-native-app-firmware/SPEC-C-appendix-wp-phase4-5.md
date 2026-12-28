# SPEC C — Appendix 5: work packages of Phase 4 (engine step 1) and Phase 5 (recording, Daten, Cloud-Inferenz on the V1)

Belongs to `SPEC-C-native-app.md` (§4 there is the index; §4.1 defines the test command ids
T-NATIVE, T-SERVER, T-DEPSFREE, T-CLOUD, T-REACT, T-ESLINT, T-DIFF, T-WIN and the gate ids). Every
package is one commit. "Fails today" was checked on 2026-11-25 only where it says CONFIRMED; otherwise
the failing test is specified and the coder must run it red before writing the change.

Paths: `SRV` = `physical_ai_tools/physical_ai_server`, `PKG` = `SRV/physical_ai_server`,
`MGR` = `physical_ai_tools/physical_ai_manager`, `RAS` = `robotis_ai_setup`.

**Revision 2 (2026-11-25).** The owner's answers (`SPEC-DECISIONS.md`), spec B §8.1–§8.8 as revised and
spec A's WP-A8 are folded in. New here: C4-0R and C4-05b. Rewritten: C4-00, C4-09, C5-01, C5-08,
C5-10. Touched: C4-01b, C4-04, C4-12, C5-02. The main file's §13 lists every change.

**Revision 3 (2026-11-25, final round).** Owner Q-C13 = (b): C4-00 is rewritten once more — `main`
gets a CLOUD-ONLY release mode instead of a refusal. Spec B's §8.6 (fixture shape confirmed), §8.9
(`heartbeat()` and `setpoint()` never block) and §8.10 (SETPOINT has no stream watchdog) are folded
into C4-0R and C4-09; a `setpoint_lost` latch now ENDS a cloud run (conductor's decision).

**Revision 4 (2026-11-28/29, review fold; the main file's §14 has one row per fix).** New: C4-05c (the
Daten sidecar's owner, F-1). Merged: C4-01b into C4-01 (owner R13: the proof runs on `main` from C4-01).
Rewritten: C4-01, C4-06 (acceptance), C4-08a, C4-10, C4-12, C5-04, C5-05 (default), C5-06, C5-07.
Touched: C4-00, C4-02, C4-03, C4-04, C4-05, C4-05b, C4-07, C4-08b, C4-09, C4-11, C5-01, C5-02, C5-03,
C5-08, C5-09, C5-10. Release numbers are written as they now are (`SPEC-DECISIONS.md` Q1-B): Phase 0 is
2.41.3 and `release/2.41` is cut from `v2.41.3` (superseded: Phase 0 is 2.41.5, shipped inside 2.41.6, and
`release/2.41` is cut from `v2.41.9`, `SPEC-DECISIONS.md` Q1-D, Q1-E and dataset D10). Seam terms are spec B's revision 4
(`scratch/fold-seam.md`, status FINAL after spec B's own check: its seven changed values and rules are
applied — the main file's §14.4). **After the independent check of the fold (main file §14.4):** the
proof workflow is written once in C4-01 and no later package edits it; C5-05 is re-scoped (logical
path, physical directory, the entry points, the generation-mode run on Linux); C4-08b and C4-11 are
risk `high`; C4-08a names the four stop budgets and their test; C4-09 gains the board-restart
sentence, the leaderless row rule, the ten `clear_latch` keys and „every latch in SETPOINT ends the
cloud run". **Owner decisions of 2026-11-29:** R17 (answers OQ-1) — one calibration folder per Windows
account inside the kit root, the newest admitted arm check of any account is used (C4-08a, C4-11,
C4-12, C4-01's one administrator step); R18 — every board latch during a cloud run ends it, now
owner-confirmed (C4-09).

**Revision 6 (2026-12-02, motion design; owner „Yes" to the staged plan of
`docs/specs/2026-12-02-smooth-motion/RESEARCH.md` revision 2, `SPEC-DECISIONS.md` MD1–MD14).** C4-09: the rail's
inference branch maps a 2-point message to one `setpoint(q = p₀, v_ff = (p₁ − p₀)/(t₁ − t₀), span = t₁ − t₀)` and a
1-point message to a rest frame `setpoint(p₀)`; acceptance 4 rewritten. (Revision 6 also had the bridge refuse a
slope beyond V_j before the board; revision 7 withdraws that, below.) C5-07: the V1's cloud tick sends the next row, read through a new public
`Schedule.next_row()` (critic M8 d), gated to `v1_studio` (the OMX keeps one point at 1.5/fps, MD12 — revision 10:
superseded by the owner's F9, every profile sends the next row). C5-01: the
executor stamp is deferred with its rule (MD9). C4-0R is unchanged: its `inference_point` entries are what today's
producers emit, the input of spec B's `traj` parity, which the V1's inference rows no longer take.

**Cut point, 2026-12-07 (`SPEC-DECISIONS.md` Q1-E).** `release/2.41` is cut from `v2.41.9`, not `v2.41.6`: C4-00's `A-BRANCH-CUT`, its legacy-client recording (`--tag v2.41.9`) and its test command are edited in place below; where revision 7's notes say „the cut is `v2.41.6`“, read `v2.41.9`.

**Revision 7 (2026-12-02/06, final verification; `VERIFY-C-2026-12-02.md`).** Every package re-checked against the code
at `7822a590` (release 2.41.6) and against spec B's revision 7 (`docs/spec-b-verify@35e37d53`). Changed here:
C4-0R (the fixture's floats are platform-bound: `pow`), C4-00 (the cut — since Q1-E `v2.41.9`; the test changes it breaks; the
Dependabot facts), C4-01 (the 3.12 leg, `torchvision`), C4-02 (it creates `edubotics_sources.py`; `torch` stays; two
wire-inventory rules), C4-04 (the timer and QoS rule; R14 under IDEA-C1), C4-05 (one bootstrap order; the import
path; `spawn_child`'s kill flag), C4-05b (16 scenarios), C4-06 (two MJPEG INTENTIONAL entries since revision 8; the connection cap),
C4-08a (`EDUBOTICS_RECORD_RULE`, the activation rollback, the stop budget derived from the rest glide), **C4-09** (spec
B revision 7's seam: the bridge no longer pre-refuses a slope — the arm link clamps like today's driver and sends a
rest frame instead of dropping a row; a malformed inference message ends the run — spec B's O-V2 = OQ-C5, answered „yes";
inference decided by the bridge's own state; the tower pull-in wait; the boot retry across ticks), C4-10 (2.41.6's
`capture_clock.py`; the phone camera retired; today's reopen logic), **C4-11** (the admission bounds refused every
real arm check — the stored mount is absolute and the droop limit is a warning, D42; T24's skip rule; T1…T25; the
inventory gets a completeness fence), C4-12 (pywebview's own handlers; WebView2's per-user bootstrap; the logoff
mechanism), C4-13, **C5-01** (written against 2.41.6: `GridSampler` shipped, only the `TakeIntegrity` half and the
construction site remain; acceptance 4 cannot hold at 3 s; the 256-deep subscriptions), C5-02, C5-04, **C5-05**
(`record_rule.py`'s directory fsync), C5-06, **C5-07** (`next_row()`'s property allows the blend; the start dedupe).

**Revision 7, owner answers 2026-12-06** (`SPEC-DECISIONS.md` „Final verification answers"; main file §12.3). Brought to
the answers: **C4-01** (ONE interpreter base, python-build-standalone ≥ 3.13.18, signed or not — OQ-C1), **C4-04**
(IDEA-C1 ADOPTED with its five conditions; the package builds and proves them), C4-08a (`EDUBOTICS_RECORD_RULE`
RETIRED as decided — OQ-C3), C4-09 (the malformed-message end is unconditional — OQ-C5), **C4-11** (a skipped arm
check acts KIT-WIDE: both kinds race, a camera-only winner is copied with its own marker — OQ-C4), C4-12 (an optional
one-day C# WebView2 host spike before it), C4-13 (the per-PC sheet: Smart App Control off — OQ-C2), C5-01 (no
`SlotSampler` change — OQ-C3), C5-04 (`REST_POSE` below the contract block — OQ-C6).

**Revision 8 (2026-12-07, verification against release 2.41.9, `VERIFY-BC-2026-12-07.md`).** C4-06: acceptance (1) seven INTENTIONAL entries (the
MJPEG source's two), (6) the URLs come from running React's `videoStreamUrl`, new (6b) React's reader parses the
stream, a closed client frees its stream and one session holds four streams; `native/tests/js/**` joins its
`files.may` (findings 6, 7). C4-07: new acceptance (13), the `/video/stream` relay (finding 7). C4-11: T25's four React
files and t06's `handheld_skip_spot` (finding 9). C4-12: `external_links.open_bundled` for the Kamera-Tafel PDF,
acceptance (8) and new (11) (findings 6, 8). C4-13: the minimised-window row of `NATIVE-SCHOOL-PC.md` (finding 14).
The revision-7 note's cut wording (finding 15). **C4-09 (finding 10, R18's reading, confirmed by the owner on
2026-12-07):** a board restart during a Cloud-Inferenz run (`boot` with a new `boot_id`, or `restart_hold`) ends the
run with `ARM_BOARD_RESTARTED_DE`; acceptance (4b) gains that case.

**Revision 9 (2026-12-11, after round 1).** C4-0R: built (`41d44ded`); acceptance (1) as built (the result decides the
mode; exactness is required only under `EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE=1`, which `ci.yml`'s python-tests job
sets; owner D5), the paths it reads come from `native/protocol/reference_paths.py` (owner D12), and an „As built"
paragraph. C4-00: MERGED (`9579b6b4`, 2026-12-11) with an „As built and merged" paragraph; item (d) is replaced (owner
D10b). C4-01: acceptance (3) names `test_chunk_engine_parity.py` as a test that must run, never skip (decision 19).
C4-06: the MJPEG source's rate rule (OD-CAM-5), acceptance (1), (6), (6b) and the new (6c). C4-09: a `boot` before the
bridge's first sample is an attach; every TRAJ the bridge sends goes through spec B's motion epoch (§8.12);
`superseded` is never shown; codes 74 and 126.

**Revision 10 (2026-12-11, the data-pipeline review and the owner's „take all recommendations" of that day;
`DATA-PIPELINE-REVIEW-SUMMARY.md`, `DECISIONS-R1.md`; main file revision 10).** New packages: **C4-10b** (capture
fidelity on OpenCV: cameras by device link, a time-based reopen, the camera's own JPEG with a frame check, read split
from derivation, the ingest fixes, „zu dunkel", q95 — owner N1, OD-CAM-3 (b), OD-CAM-4, OD-CAM-7), **C4-10c** (the raw
Media Foundation reader behind the same interface, the default only after the camera spikes — OD-CAM-3 (c), OD-CAM-4)
and **C5-00** (the native recorder on LeRobot 0.6.1 at CRF 21 `tune=psnr` `veryfast`, a resume keeps its dataset's
encoder profile, the cross-version fence; Rule §5 as amended — owner N3, N6, OD-CAM-1). Changed: C4-0R (the fleet's
F2 regenerates the fixture), C4-01 acceptance (3) (the decode goldens; `test_chunk_engine_parity.py` moves to C5-00's
reference environment), C4-05 acceptance (5) (exact decode goldens instead of R21's ±1 — owner N8, reviewer D's Q19 and
MINOR-3) and its gate, C4-09 (`rail.py` registers the rail for C6-01b), C4-11 (depends on C4-10b), C5-01 (the timing
column — N5 —, the per-episode checkpoint on the native stack — OD-B1 —, N6 re-checked, depends on C5-00), C5-02 (the
leader's stillness and at most two retries; the handover bound follows the register — N2), C5-03 (O10 decided — N7),
C5-05 (the device-name rule of `confine` — S9), C5-07 (the upload rule off the timer thread — OD-CAM-2, N8 — and the
OMX's one-point exception dropped: every profile's inference message is the two-row form — owner F9, 2026-12-11).

**Revision 11 (2026-12-12, the owner's decisions on the V1 leader (O4), the boards and the wrist camera (O5); main
file revision 11).** C4-10 and C4-10b: `O5` names the camera (the Innomaker U20CAM 720p on the owner's mount; the
software path still does not wait). C5-01: `O4` means the built leader past its benches; its mapping is decided (the
identity), so the dataset stamp carries no leader field. C5-02: the remedy of `torque_limit_ram` names the leader's
own supply (6 V on a barrel plug); spec B adds the `voltage` fingerprint code with the leader's first build; the
leader's holder at HOME keeps the sync glide short. C5-09: the leader's look differs from a V1; the V1's pictures
stand in until the leader's CAD exists.

---

# Phase 4 — engine step 1

## C4-0R — The rail-message fixture that spec B's driver-parity test reads
- **Summary.** Deliver `native/tests/fixtures/rail_messages_v1.json`: REAL V1 rail messages, that is,
  what today's producers hand to `/leader/joint_trajectory`, produced by running those producers and
  never typed by hand. Spec B's B13 names this file as an external gate
  (`test_native_armlink_traj.py::DriverParity`, SPEC-B §8.6) and reads it; spec B never edits it.
  This package has no dependency and no gate: it runs on today's `main`.
  Write the generator `native/tests/tools/make_rail_fixture.py` (numpy only; no ROS, no shim, no
  LeRobot). It imports `physical_ai_server.workflow.trajectory_builder` and
  `physical_ai_server.workflow.handlers.trajectory` from the checkout (both import and run without ROS
  and without LeRobot — CONFIRMED); it loads the node's `_trajectory_publisher`, `_hold_follower_at_measured_pose` and
  `_run_manual_home_glide` by AST out of `PKG/physical_ai_server.py` (the loader pattern of
  `SRV/test/test_manual_relock_home_glide.py`); `DataConverter.set_action_duration_from_fps` and
  `tensor_array2joint_msgs` by AST out of `PKG/data_processing/data_converter.py` (that module imports
  `cv_bridge` at its top until C4-05); the driver's `build_boot_home` with `HOME_JOINTS_RAD`,
  `GRIPPER_OPEN_RAD`, `LOOP_HZ`, `BOOT_HOME_DURATION_S` by AST out of
  `RAS/docker/open_manipulator/feetech_arm_node.py`. Message classes are plain stand-ins local to the
  tool. No clock and no random number: the tool replaces `trajectory_builder.time.sleep` and `.monotonic` by a fake
  clock that advances on each sleep (else `chunked_publish` busy-waits the summed spans). The manual home glide
  starts from a pose whose route is `direct`. **The output is NOT bit-equal across platforms (revision 7,
  CONFIRMED by a sweep):** the quintic's `s**k` (`trajectory_builder.quintic_blend`, the driver's `build_boot_home`)
  goes through the C library's `pow`, and macOS (Python 3.13.13) and glibc Linux (3.13.18) differ in the last bit
  for 5 598 of 2 882 396 sampled values — 746 of the sample counts n ∈ [2, 1200] are affected, none with n ≤ 72
  (today's six entries, n = 30/60/150, happen to match; the manual home glide, stretched to ≥ 3 s, reaches such n).
  So `--write` and the exact `--check` run on Linux x86-64 glibc (the `python-tests` job); Windows' CRT was not
  measured.
- **The file (schema fixed here; CONFIRMED by spec B, SPEC-B §8.6 "the fixture's shape": B13's reader
  takes exactly this and fails — never skips, never coerces — on any deviation).** A non-empty JSON
  ARRAY, one entry per message in the order the producers emitted them; each entry is an object with
  EXACTLY these five keys:
  - `producer` — string, one of the table below;
  - `joint_names` — list of strings as published;
  - `points` — list of `{"positions": [float, …], "time_from_start": {"sec": int, "nanosec": int}}` in
    published order; `sec` and `nanosec` exactly as `_trajectory_publisher` writes them
    (`sec = int(t)`, `nanosec = int((t − int(t))·1e9)`: a TRUNCATION, so 1/30 s is 33 333 333 ns);
  - `measured_q_at_receipt` — six finite radians in the order `joint1 … joint5, RL_joint`: the
    follower pose at the moment the message is received (the motion's start pose for its first
    chunk, the previous chunk's last point after that);
  - `torque_on` — bool.

  Velocities are not in the file (the driver ignores them). One entry per line
  (`json.dumps(entry, separators=(',', ':'))`), the array brackets on lines of their own. Beside it
  `rail_messages_v1.meta.json`: `{"v": 1, "generator": "make_rail_fixture.py", "producers": {name:
  count}, "sources": {repo path: sha256 of the file a producer was loaded from}}`; spec B's reader
  does not need it.
- **Producers** (each entry comes from the real function named; the inputs are literals in the tool):

  | `producer` | Real code driven | What it contributes |
  |---|---|---|
  | `workflow_chunk` | `build_segment` → `chunked_publish` → `_trajectory_publisher`, joint names = the V1's `total_joint_order` | 30-point chunks, first point at 0.033333333 s, last at 1.0 s, times re-based per chunk (CONFIRMED by my probe) |
  | `workflow_short` | the same for a move shorter than one chunk | one message with fewer than 30 points |
  | `replay_lead_in`, `replay_chunk` | `handlers/trajectory.resegment_trajectory` on a 25 fps Contract-B take built in the tool, then `chunked_publish` with exactly the arguments `handlers/trajectory.replay_trajectory` passes | the quintic lead-in and the linearly joined take, chunked as a real replay is (the function runs here: a 40-point take with a lead-in gives 84 waypoints, the first at 0.0333 s — CONFIRMED; the chunk sizes are whatever the real call produces, not a number of this spec) |
  | `manual_home_glide` | `_run_manual_home_glide` (AST, a fake `self` as in `test_manual_relock_home_glide.py`) from a pose with a direct route | the chunks of a leg stretched to `_MANUAL_HOME_PEAK_RAD_S` / `_MANUAL_HOME_MIN_DURATION_S` |
  | `hold_measured` | `_hold_follower_at_measured_pose` | ONE point at `_TORQUE_ON_HOLD_TIME_FROM_START_S` (0.05 s): the stop of an aborted glide, sent on the V1 too |
  | `inference_point` | `tensor_array2joint_msgs` at fps 30 and fps 15 | ONE point at `int(1.5e9 / fps)` ns: 0.05 s and 0.1 s (0.05 s CONFIRMED) |
  | `activation_home` | the driver's `build_boot_home` from a limp pose, handed to `_trajectory_publisher` — what C4-09's `home.py` will send | 150 points, 0.02 s … 3.0 s, smallest step 19 999 999 ns after the truncation (CONFIRMED): more than one 60-point board frame |
  | `workflow_chunk_while_limp` | one `workflow_chunk` entry with `torque_on: false` | the driver drops it and keeps what runs |

- **dependsOn** — · **externalGates** — (this file IS the external gate of spec B's B13)
- **layers** tests (native); the seam with spec B
- **files.may** `native/tests/tools/make_rail_fixture.py`, `native/tests/fixtures/rail_messages_v1.json`,
  `native/tests/fixtures/rail_messages_v1.meta.json`, `RAS/tests/test_native_rail_fixture.py`
- **files.mustNot** everything else; in particular `PKG/**`, `RAS/docker/**`, `native/armlink/**`,
  `native/protocol/**` (spec B's)
- **testCommands** T-DEPSFREE (`-p "test_native_rail_fixture.py"`);
  `python native/tests/tools/make_rail_fixture.py --check`
- **acceptance** (1) `--check` regenerates every entry in memory and finds it equal to the file. Revision 9 (as
  built, owner D5): it decides by the RESULT, never by the platform — `"mode": "exact"` when every float is
  bit-equal, wherever it runs, else `"ulp"`, where a float may differ by `max(2·math.ulp(max(|a|,|b|)), 1e-12 rad)`
  (two ulps alone refused honest differences near zero); under `EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE=1`, which
  `ci.yml`'s python-tests job sets (its one env line), a float that is not bit-equal fails the test, so CI reproduces
  the committed bytes bit for bit; `--write` runs only on Linux x86-64 glibc; integers (`sec`, `nanosec`), strings,
  booleans and the shape are compared exactly everywhere, and the file's text too when every float is bit-equal; `sources` in the meta file records the files as of the last `--write`, and
  `--check` compares the entries only (C4-02, C4-05 and C5-07 edit those files); `--write` is the only way the
  file changes. (2) Every entry has exactly
  the five keys, six finite `measured_q_at_receipt` values, an integer `sec` ≥ 0 and
  `0 ≤ nanosec < 10⁹`. (3) Every producer of the table occurs at least once; at least one message
  has more than 60 points, at least two have exactly one, and at least one has `torque_on: false`
  (the three kinds spec B's reader requires and names when one is missing); `torque_on` is a JSON
  boolean, `sec` and `nanosec` are JSON integers. (4) The driver's own `_trajectory_cb`,
  extracted by AST and run on each entry with `_torque_on = entry.torque_on` and `_last_positions =
  measured_q_at_receipt`, installs a trajectory for every `torque_on: true` entry and none for the
  `false` one. (5) The two `.py` files carry the EduBotics header.
- **Failing test** `RAS/tests/test_native_rail_fixture.py::test_the_fixture_is_what_the_producers_emit`
  (a `unittest` in spec B's naming, so today's `python-tests` job runs it with no CI edit). Red today:
  the file is absent. Feasibility CONFIRMED: `scratch/architect-C/probes/rail_fixture_probe.py`
  produced six such entries from the real `trajectory_builder`, the AST-loaded `_trajectory_publisher`
  and the driver's `build_boot_home`, with exactly the five keys.
- **Later owners of the tool's paths.** Revision 9 (owner D12, as built): the tool reads the driver, the node and the
  converter from `native/protocol/reference_paths.py`, the ONE registry of today's files the native code reads, so
  C7-06 (the driver file moves) and C7-10 (the node file is split) update that registry in their own commits and re-run
  `--check`.
- **As built (revision 9, `41d44ded`; the tool's module docstring is the normative text).** 17 real V1 messages from 9
  producers; `workflow_short` has 17 points (the velocity floor stretched the claw's close); the manual home glide
  starts from a pose with n = 106, so the off-Linux comparison meets real differences (5 of 3 102 floats differ on
  macOS, ≤ 2 ulp); a chunk holding any lead-in point is labelled `replay_lead_in`; the stand-ins are the bare V1 solver
  (not the calibrated arm model), `_load_workflow_calibration` → `{}`, stubbed stale and off checks, and a communicator
  that returns the last published pose; `hold_measured` comes from a real glide stopped after its first chunk; the test
  cross-checks the joint names against `v1_studio_config.yaml` (PyYAML, which CI installs). `files.may` grew by
  `ci.yml`'s one env line (owner D5). Bit-equal on Ubuntu 24.04 and Debian 12 amd64, also with
  `GLIBC_TUNABLES=glibc.cpu.hwcaps=-AVX2,-FMA`; that GitHub's runner reproduces the bytes is proven by the python-tests
  job at the round's merge, not by reading CPU flags.
- **Revision 10 — the fleet's F2 changes the producers' output (owner 2026-12-11, maintenance release 2.41.10; reviewer
  E's D2, OD-E1 (a); a Rule §2 note).** `trajectory_builder.chunked_publish` starts every chunk after the first with the
  previous chunk's last point at t = 0, so no executor applies a chunk's first point as a jump (reviewer E: on the
  board's 100 Hz executor the goal speed at a join falls from 3.68 to 0.92 rad/s, identical to one message). F2 is
  written on `main` first (the shared package) and cherry-picked to `release/2.41`; the commit on `main` that changes
  `chunked_publish` runs `make_rail_fixture.py --write` on Linux x86-64 glibc in the same commit, so `--check` and spec
  B's `DriverParity` read the new shape (`workflow_chunk` entries after the first then hold 31 points, the first at
  0 s; the replay and manual-glide chunks likewise; acceptance (3)'s kinds still occur). As built on
  `fix/dpr-motion-joins` (`d334791c`, `3e7cde4b`; not merged when this was written): seven messages now begin with
  the head — `workflow_chunk` 2, `replay_lead_in` 2, `replay_chunk` 2 and 3, `manual_home_glide` 2 to 4 (30 → 31,
  14 → 15, 16 → 17 points) —, a chunk whose first point is already at t ≤ 0 gets none, and `make_rail_fixture.py`
  strips the heads before it compares a replay with its lead-in (a 7-line edit of the tool, in F2's own commit); every
  other float is bit-identical. **The owner's F9 (2026-12-11) changes the `inference_point` entries the same way:**
  once `tensor_array2joint_msgs` sends `[row_e @ 0, row_{e+1} @ 1/fps]` on every profile, those entries are regenerated
  with `--write` in a COMPANION commit beside F9's, as F2's `3e7cde4b` was (the tool may need its producer's inputs
  adjusted, as F2's commit adjusted the head-stripping). `release/2.41` has no fixture (no `native/`).
  C6-01b's one-message mode adds a producer row (`workflow_whole`) to the same tool.
- **risk** medium (test data another spec's proof depends on; no product code) · **lenses** correctness, delivery

## C4-00 — `main` stops building the WSL product; a tag on `main` is a cloud-only release (owner Q-C1, Q-C13 = b)
- **As built and merged (revision 9).** PR #98, merged as `9579b6b4` on 2026-12-11 (head `402abbac`), deployed by W2
  the same day after the owner's approval (`/health`: commit `9579b6b4`, `schema_ok`, `version` 3.0.0; `/version` still
  advertises 2.41.9). Beyond the text below: (i) the cloud-only test drops the `'TRUE'` case — GitHub's `==` is
  case-insensitive, so no `if:` can tell it from `'true'`; the step itself refuses it
  (`ReleaseProductIsDecidedByTheMarker`). (ii) The legacy-client contract (owner D7; reviews CI-2, CI-3) records what the
  2.41.x CLIENTS send and read — routes, bodies, query parameters and their bounds, statuses, headers, CORS, rate
  limits, the inference protocol constants — over the UNION of every tag `v2.41.0`…`v2.41.9` (all record identically to
  `v2.41.9`; the server half from the newest tag); the three fixtures are sha256-pinned in the test; a
  `DELIBERATE_CHANGES` list (empty) names every allowed removal; the recorder's `--check` needs the tags, so it runs by
  hand (`DEPLOY.md` §0c: re-record before every 2.41.x W6). Still missed (review CI-R1; a follow-up before any change
  under `modal_inference/` or a migration touching the page's read tables): a rename of the prod inference app or its
  class (the robots' baked `CLOUD_BASE_URL`), a narrowed body-field bound, Realtime publication and read-policy
  changes. (iii) Dependabot (owner D8, D9; review CI-4): group names `npm-release`, `pip-release`, `docker-release`;
  `main` keeps a Docker entry for `physical_ai_tools/physical_ai_manager` with `exclude-paths: [Dockerfile,
  Dockerfile.opi]` (the teacher web deploys from `main`) and a pip entry for the frozen GUI and Pi folders with
  `open-pull-requests-limit: 0` and a bare `"*"` ignore; the github-actions entry ignores `supabase/setup-cli`'s
  semver-major (decision 2). (iv) `docker-publish.yml` gains the job `refuse-main-dispatch`, which fails a
  `workflow_dispatch` on `refs/heads/main` (owner D10a; a maintenance tag runs `release/2.41`'s own file and is never
  blocked). (v) The release-channel check runs only when `client_build == 'true'` (owner D10b), replacing item (d)
  below. (vi) A maintenance release refuses a VERSION whose major is ≥ 3 (review CI-7); `release/2.41`'s own
  `release.yml` got the same guard in PR #97 (`b2dfa5e5`). (vii) The fourth commit `0666699a`: the
  setup-cli major ignore of (iii) with `test_ci_supply_chain_pins.py::SupabaseCliPin`; W6 (`publish-gui-version.yml`)
  refuses any version whose major is not 2 before any request (decision 5's second barrier, tested under bash with
  3.0.1, 10.0.0, 1.9.9, 0.2.41 and 20.41.9; C7-01 takes it over in its permanent form, the main file's revision-9
  note); `DEPLOY.md` §2b (decision 19's Modal-inference parity step, proven against a local 2.38.0 image, 10 passed; a
  run on `physical-ai-server:2.41.9` is owed before the first real deploy); CLAUDE.md no longer says CI rebuilds the
  images on a push (O7, fenced in `test_main_cloud_only_release.py`). (viii) `402abbac` allowlists one gitleaks false positive (the fixture checksum's key name contains
  `api`).
- **Summary.** Starts only after spec A's WP-A8 is merged and `release/2.41` is cut (SPEC-A §12, steps
  8 and 11). From then on a WSL fix is a PR into `release/2.41`, and a 2.41.x tag there runs THAT
  branch's `release.yml` in maintenance mode. On `main` a tag becomes a CLOUD-ONLY release: it runs
  W1 (`supabase`), W2a (`trainer-image`), W2b (`trainer-image-var`), W2 (`cloud-api`) and W3
  (`teacher-web`) in today's order and builds NO client: W4 (`docker`), W5 (`installer`) and W5b
  (`pi-agent-tarball`) are skipped. The owner chose this over a refusal (Q-C13 = b, which pre-approves
  exactly this CI edit) so that the trainer image keeps a release path: a handler or lock edit
  still ships only with a tag, which rebuilds the trainer and redeploys the API together (CLAUDE.md
  Rule §3's coupling, unchanged).
- **The edits — beside WP-A8's lines, never inside them.**
  1. `.github/workflows/docker-publish.yml`: remove the whole `push:` trigger (today `branches:
     [main]` with FIVE path globs: `robotis_ai_setup/docker/**`, `open_manipulator/**`,
     `physical_ai_tools/**`, `tools/**` and the workflow file itself — CONFIRMED, P42); keep
     `workflow_call` and `workflow_dispatch`. WP-A8 does not touch this file.
  2. New file `.github/release-mode`, one line: `cloud-only`. This committed marker is the ONLY
     thing that says what a release from `main` builds. C7-01 changes it to `native`.
  3. `VERSION` on `main` becomes `3.0.0`, with the three fallback literals (the four-site rule,
     unchanged). Every cloud-only release is the next `3.0.N`. `release/2.41` stays on `2.41.x`, so
     the two tag lines can never meet.
  4. `.github/workflows/release.yml`, job `version-preflight`:
     - one new line under `outputs:` — `client_build: ${{ steps.product.outputs.client_build }}`
       (always `'true'` or `'false'` when the job succeeds);
     - ONE new step directly after WP-A8's step `id: mode` and before the channel check:
     ```yaml
           - name: Decide what this release builds (clients, or the cloud only)
             id: product
             env:
               MAINTENANCE: ${{ steps.mode.outputs.maintenance }}
               FILE_VERSION: ${{ steps.version.outputs.version }}
             run: |
               set -euo pipefail
               case "$MAINTENANCE" in
                 true)
                   echo "client_build=true" >> "$GITHUB_OUTPUT"
                   echo "Release product: clients (maintenance release from a release/* branch)."
                   exit 0 ;;
                 false) ;;
                 *)
                   echo "::error::The release mode is '${MAINTENANCE}', neither true nor false: nothing is released."
                   exit 1 ;;
               esac
               MARKER=.github/release-mode
               if [ ! -f "$MARKER" ]; then
                 echo "::error::${MARKER} is missing. What a release from main builds is never guessed: nothing is released."
                 exit 1
               fi
               MODE="$(tr -d '[:space:]' < "$MARKER")"
               if [ "$MODE" != "cloud-only" ]; then
                 echo "::error::${MARKER} holds '${MODE}'. This release.yml knows only 'cloud-only' (spec C, C4-00); nothing is released."
                 exit 1
               fi
               MAJOR="${FILE_VERSION%%.*}"
               if ! [ "$MAJOR" -ge 3 ] 2>/dev/null; then
                 echo "::error::A cloud-only release from main needs VERSION 3.0.0 or higher (found ${FILE_VERSION}): v2.x tags belong to release/2.41."
                 exit 1
               fi
               echo "client_build=false" >> "$GITHUB_OUTPUT"
               echo "Release product: cloud only (database, trainer image, cloud API, teacher web). No client is built."
     ```
     No `if:`, no `continue-on-error`, no `${{ }}` inside `run`.
  5. `release.yml`, job `docker`: ONE line appended at the end of its `if:` block, after the five
     lines WP-A8 wrote (which stay byte for byte, as do its `needs`):
     `&& needs.version-preflight.outputs.client_build == 'true'`. `installer` and `pi-agent-tarball`
     are not edited: they need `docker`, then `installer`, to have SUCCEEDED, so they skip with it.
     `next-step` is not edited either and is skipped with `installer`.
  6. `release.yml`, ONE new job `next-step-cloud` (so no line of WP-A8's `next-step` is touched):
     `needs: [version-preflight, teacher-web]`, `if: always() && needs.version-preflight.result ==
     'success' && needs.version-preflight.outputs.client_build == 'false' && needs.teacher-web.result
     == 'success'`, `permissions: {}`, `timeout-minutes: 2`, one step that writes the run summary:
     the tag is a cloud-only release from `main`; the database, the trainer image and its Railway
     variable, the cloud API and the teacher web were released; no Docker image, no installer and no
     Pi tarball was built and there is no GitHub Release for the tag; nothing is advertised to any
     PC or Pi, and `publish-gui-version` (W6) must NOT be run for it.
  Nothing else in `release.yml` changes. The cloud jobs need no edit at all: WP-A8's gates
  (`maintenance != 'true'`) already let them run for a commit on `main`.
  7. **`.github/dependabot.yml` (F-10; owner R15 pre-approves exactly this edit).** Dependabot is read
     from the default branch only, so `main`'s file serves both products:
     - the WSL product's entries get `target-branch: release/2.41` and keep their `ignore` lists —
       pip `/robotis_ai_setup/gui` and `/robotis_ai_setup/pi_agent`; docker
       `/physical_ai_tools/physical_ai_manager`, `/physical_ai_tools/physical_ai_server`,
       `/robotis_ai_setup/docker/code_runner`, `/robotis_ai_setup/docker/open_manipulator`,
       `/robotis_ai_setup/docker/physical_ai_server`, `/robotis_ai_setup/wsl_rootfs` — and those
       directories leave the entries that target `main` (version updates never bump frozen files there;
       today's pip and docker entries use grouped `directories:`, so this splits each into two entries).
       **Security updates are not covered (revision 7, GitHub's documentation, CONFIRMED by a reviewer's fetch):**
       they always use the default branch, and an entry's options no longer apply to them once it names
       `target-branch`; while `main` still holds the WSL manifests (until C7-06) a security pull request can
       therefore target a frozen file on `main` — the runbook closes such a pull request and the fix goes by hand
       into `release/2.41`;
     - on `main` stay: github-actions `/`, npm `/physical_ai_tools/physical_ai_manager` (also a second
       entry with `target-branch: release/2.41`), pip `/robotis_ai_setup/cloud_training_api`, docker
       `/robotis_ai_setup/cloud_training_api` and `/robotis_ai_setup/runpod_training`;
     - C4-01 adds pip `/native/packaging` (same `ignore` list as the Rule §5 pins, plus
       `opencv-python`, `pupil-apriltags`, `pywebview`); C7-06 removes every entry of a deleted directory.
     Stated limit (PLAUSIBLE, GitHub's documentation): Dependabot SECURITY updates are raised for the
     default branch only; `release/2.41` gets the monthly version-update pull requests, and a security
     fix there is a hand-made PR (`docs/KNOWN-ISSUES.md` says so).
  8. **The version-drift guard (F-10).** `RAS/cloud_training_api/app/main.py::_warn_optional_secrets`
     warns when Railway's `GUI_VERSION` differs from the in-tree `VERSION` (CONFIRMED; the file is
     staged into the image by W2). With `VERSION = 3.0.0` on `main` and `GUI_VERSION = 2.41.x` it would
     fire at every boot and hide a real one. Re-keyed: when the in-tree major is 3 or higher (the cloud's
     own line), the guard instead warns only when `GUI_VERSION` is not a WSL client version
     (`^2\.\d+\.\d+$`); below 3 it behaves as today. It deploys with this commit (W2 fires on the path).
  9. **The fence that keeps 2.41.x clients working lands HERE** (F-9; revision 3 had it in C7-06, after
     C5-07 and C7-02 had already changed two cloud answers). From this commit on every merge to `main`
     deploys the cloud while robots and Pis stay on `release/2.41`; `main`'s own lockstep tests compare
     `main`'s robot code with `main`'s cloud only. The fixtures are RECORDED FROM THE TAG the branch is
     cut from (`v2.41.9`) by `RAS/tests/tools/record_legacy_client_contract.py --tag v2.41.9`, which
     reads that tag's files with `git show <tag>:<path>` (no checkout, nothing written outside
     `RAS/tests/fixtures/legacy_client_241/`):
     - `cloud_api.json` — every cloud route a 2.41.x GUI, Pi agent and student build calls: method,
       path template (the tag's `_ANY_ORIGIN_BEARER_ROUTES`, `/version`, `/pi/tickets`,
       `/pi/tickets/redeem`), the request-body keys the client sends, and the RESPONSE keys with their
       JSON types as the tag's API answered them (its response models and literal answers, by AST);
       the OMX trajectory tag;
     - `cloud_inference.json` — one hello, one infer and one bye frame built by the tag's
       `cloud_protocol.py` (bytes as hex, with the decoded fields), the answer keys the tag's robot
       client reads, and the four anon `inference_session_*` RPCs with their argument names;
     - `supabase_reads.json` — the tag's `useSupabaseTrainings::LIVE_COLUMNS` and the columns of its
       Realtime channels.
     `RAS/tests/test_legacy_client_contract.py` (deps-free; today's `python-tests` runs it) holds
     `main` to them: every route is still declared and still on the any-origin list; no recorded
     response key is gone or changed its type (AST over `main`'s routes); `main`'s `cloud_protocol`
     decodes the three recorded frames to the recorded fields and `SERVER_ACCEPTS` holds their
     version; every recorded RPC name and argument exists in `main`'s migrations; the recorded column
     set is a subset of `supabase/request_role_allowlist.json`. `/version`'s recorded keys are also
     checked on the EXECUTED handler in `app/tests/test_legacy_version_keys.py`.
- **How the mode is decided and switched off.** Decided by the committed marker, read by the step
  above; never by a missing value: a missing or unknown marker, or a `maintenance` output that is
  neither `true` nor `false`, FAILS the preflight and nothing runs. Fail closed twice over: the
  client jobs are gated with `== 'true'`, so an output that is somehow empty builds no client
  (WP-A8's own direction is kept for the cloud jobs, `!= 'true'`: a production deploy is never
  skipped by a missing value). Switched off by C7-01, which sets the marker to `native`, makes the
  step accept exactly `native` (→ `client_build=true`), replaces the three client jobs by
  `native-build` and deletes `next-step-cloud`.
- **Version numbering and W6.** A cloud-only tag is `v3.0.N` (`N` counts cloud-only releases); the
  step refuses a `2.x` VERSION, so it cannot collide with `release/2.41`'s `v2.41.x`. It creates no
  GitHub Release (only W5 does), so W6 can never advertise it: W6 is not run for it (the runbook
  says so), and if it is started by mistake it stops before it changes anything — its first proof
  is that the release `v<version>` exists with both assets (`test_publish_gui_version.py`'s case
  „no such release", CONFIRMED). The fleet's advertised version stays whatever the last W6 set.
  Trainer images are tagged `edubotics-trainer:3.0.N`.
- **The conflict surface with WP-A8, named.** Shared FILE `release.yml`: the `outputs:` block of
  `version-preflight` (one added line), the step list (one step after `mode`), `docker`'s `if:` (one
  appended line), one new job. No line WP-A8 wrote is edited: its `fetch-depth: 0`,
  `outputs.maintenance`, the `mode` step, the `if:` of `supabase`, `trainer-image`,
  `trainer-image-var`, `cloud-api`, `docker`'s first five lines and `needs`, and `next-step`. Shared
  TEST file `RAS/tests/test_deploy_approval_gate.py`: WP-A8's functions stay; WP-A8's two `main`
  ARRIVALS („a release tag", „a dispatched release", which expect every job to run) are replaced by
  the cloud-only arrivals below — that is the behaviour the owner changed — and every arrival gains
  the stated output `needs.version-preflight.outputs.client_build` (the evaluator refuses an
  unstated name). A tag on `release/2.41` runs the `release.yml` of its OWN commit, which never has
  these edits.
- **What stops on `main` with this package** (stated so nobody finds out later):
  (a) `:latest` freezes at the last build before this commit (the fleet pins `IMAGE_TAG`).
  (b) `docker-publish.yml::smoke-test` no longer runs for `main`: the LeRobot-only server tests and
  the recorder, Daten and code smokes inside the ROS images. The LeRobot-only tests return with
  C4-01's proof runs, the recorder and Daten smokes with C4-05b, the code smoke with C6-04 (main
  file §12.1, K13).
  (c) A hand dispatch of `docker-publish.yml` or `release-installer.yml` on `main` would still build
  from `main`'s frozen WSL sources; the runbook forbids it (they are dispatched on `release/2.41`).
  (d) Revision 9 (owner D10b, as built): the channel check of `version-preflight` runs only when the release builds
  clients (`client_build == 'true'`), so an expired release token can never block a cloud-only release.
  Unchanged: W2 and W3 on a merge by path, W1 by the owner's button, W6 dispatched from `main` for
  2.41.x releases.
- **dependsOn** — · **externalGates** `A-BRANCH-CUT` (2.41.6 shipped — it carries Phase 0, 2.41.5 —, then 2.41.8 and 2.41.9; `release/2.41`
  cut from `v2.41.9` on 2026-12-07, Q1-E), `A-WP-A8` (WP-A8 shipped in 2.41.5, hence in `v2.41.6`, `v2.41.9` and on the branch; CONFIRMED:
  `release.yml`'s `mode` step, `outputs.maintenance` and `fetch-depth: 0` are in each of these tags),
  `OWNER-MERGE-CLOUD` (edit 8 changes one function of the cloud API: the merge deploys W2). The CI
  edits are approved: owner Q-C1 (stop building the WSL product), Q-C13 = (b) (the cloud-only mode)
  and R15 (the Dependabot file), for exactly the edits above; anything more is a new ask.
- **layers** CI/CD, docs (the runbook)
- **files.may** `.github/workflows/docker-publish.yml`, `.github/workflows/release.yml` (the output
  line, the step, the appended line, the new job), `.github/release-mode` (new), `VERSION`,
  `RAS/installer/robotis_ai_setup.iss` (`AppVersion` only), `RAS/gui/app/constants.py` and
  `RAS/pi_agent/constants.py` (the fallback literal only), `RAS/tests/test_deploy_approval_gate.py`,
  `RAS/tests/test_main_cloud_only_release.py` (new), `RAS/tests/test_ci_supply_chain_pins.py` only
  where a shape it pins moves, `.github/dependabot.yml`, `RAS/cloud_training_api/app/main.py` (the
  drift guard only), `RAS/cloud_training_api/app/tests/test_version_drift_guard.py` (new),
  `RAS/cloud_training_api/app/tests/test_legacy_version_keys.py` (new), `RAS/tests/test_legacy_client_contract.py` (new),
  `RAS/tests/tools/record_legacy_client_contract.py` (new), `RAS/tests/fixtures/legacy_client_241/**`
  (new, recorded), `docs/deploy/DEPLOY.md` (one section: „A cloud-only release from main"),
  `docs/KNOWN-ISSUES.md` (the Dependabot limit), `CLAUDE.md` (Rule §6: one paragraph)
- **files.mustNot** `supabase-migrate.yml`, `railway-deploy-*.yml`, `publish-gui-version.yml`,
  `trainer-image.yml`, `release-installer.yml`, `ci.yml`, `.github/scripts/refuse_rollback.sh`,
  `.github/zizmor.yml`, every line of `release.yml` that WP-A8 wrote, the steps „Read the VERSION
  file", „Assert the pushed tag matches the VERSION file" and the channel check, anything else
- **Test changes in `test_deploy_approval_gate.py`** (no existing assertion is weakened, except the one the
  owner reversed with Q-C13, named here — revision 7, CONFIRMED by reading the file at `7822a590`):
  - the module-level `MAINTENANCE_ARRIVAL` gains `'needs.version-preflight.outputs.client_build': 'true'` and both
    `RELEASE_ARRIVALS` entries gain `'false'` — without them the evaluator raises `UnknownName` once `docker`'s
    condition names `client_build` (`test_a_maintenance_tag_deploys_nothing_and_still_ships` and
    `release_call_problems` read those dicts);
  - `test_a_main_release_runs_every_job` becomes `test_a_main_tag_runs_exactly_the_cloud_only_jobs` (success exactly
    for `version-preflight, supabase, trainer-image, trainer-image-var, cloud-api, teacher-web, next-step-cloud`,
    skipped for `docker, installer, pi-agent-tarball, next-step`);
  - `_arrivals()['release.yml']` becomes (label, context, must_run, must_skip), each context stating
    `maintenance` and `client_build`:
    „a cloud-only tag on main" (`push`, `refs/tags/v3.0.1`, `'false'`, `'false'`) and „a dispatched
    cloud-only release" (`workflow_dispatch`, `refs/heads/main`, `'false'`, `'false'`): must_run
    `{version-preflight, supabase, trainer-image, trainer-image-var, cloud-api, teacher-web,
    next-step-cloud}`, must_skip `{docker, installer, pi-agent-tarball, next-step}`;
    WP-A8's „a maintenance tag" with `client_build: 'true'`: its must_run and must_skip as WP-A8
    wrote them, plus `next-step-cloud` in must_skip;
    „a main tag whose product output is empty" (`'false'`, `''`): must_run the five cloud jobs and
    `version-preflight`, must_skip `{docker, installer, pi-agent-tarball, next-step, next-step-cloud}`
    — the job graph itself is closed even where the preflight's own failure is not modelled.
  - `release_call_problems` keeps proving, for the two cloud-only arrivals, that W1 is called with
    no input that skips `apply-production`.
  - `test_the_review_mutations_turn_it_red` gains four mutations, each with a unique anchor and
    each turning `workflow_problems()` non-empty: „W4 runs in a cloud-only release" (remove the
    appended line of `docker`'s `if:`); „clients on an empty mode" (`client_build == 'true'` →
    `client_build != 'false'` in `docker`'s `if:`); „the cloud half skipped" (add
    `&& needs.version-preflight.outputs.client_build == 'true'` to `cloud-api`'s `if:`); „no
    cloud-only summary" (`== 'false'` → `== 'true'` in `next-step-cloud`'s `if:`). WP-A8's own
    mutations keep their anchors (the five lines of `docker`'s `if:` are untouched) and stay red.
  - New `test_a_cloud_only_release_cannot_run_w4_w5_w5b`: for `client_build` in `'false'`, `''`,
    `'TRUE'`, `'yes'`, `'cloud-only'` and for both events, with `maintenance: 'false'`, the simulation
    answers `skipped` for `docker`, `installer` and `pi-agent-tarball`; and structurally `docker`'s
    `if:` contains `needs.version-preflight.outputs.client_build == 'true'`, `installer` still
    requires `needs.docker.result == 'success'` and `pi-agent-tarball` `needs.installer.result ==
    'success'` (there is no second way in).
  - New executed class `ReleaseProductIsDecidedByTheMarker` (modelled on WP-A8's
    `ReleaseModeIsDecidedByAncestry`: the step's `run` extracted with `yaml.safe_load`, run under
    `bash -c` in a temporary directory with a temporary `GITHUB_OUTPUT`): `MAINTENANCE=true` →
    rc 0, exactly `client_build=true`, whatever the marker; `false` + marker `cloud-only` +
    `FILE_VERSION=3.0.1` → rc 0, exactly `client_build=false`; marker absent, empty, `native`,
    `cloud-only` followed by a second line, or `Cloud-Only` → rc 1, one `::error::` line, no output
    line; `MAINTENANCE` empty or `maybe` → rc 1; `FILE_VERSION=2.41.5` or `x.0.0` with the marker →
    rc 1. Structure: the step's `id` is `product`, it follows the step with `id: mode` directly, has
    no `if:` and no `continue-on-error`, and `outputs.client_build` is
    `${{ steps.product.outputs.client_build }}`.
- **testCommands** T-DEPSFREE (`-p "test_deploy_approval_gate.py"`, `-p "test_main_cloud_only_release.py"`,
  `-p "test_ci_supply_chain_pins.py"`, `-p "test_publish_gui_version.py"`, `-p "test_refuse_rollback.py"`,
  `-p "test_legacy_client_contract.py"`), T-CLOUD (`test_version_drift_guard.py`, `test_legacy_version_keys.py`),
  `python RAS/tests/tools/record_legacy_client_contract.py --tag v2.41.9 --check`,
  `zizmor --offline --no-progress --min-severity low .github/workflows/`,
  `python3 -c "import yaml,sys; [yaml.safe_load(open(f)) for f in sys.argv[1:]]" .github/workflows/release.yml .github/workflows/docker-publish.yml`
- **acceptance** (1) `docker-publish.yml` has no `push` key under `on:`. (2) In the simulation a tag
  and a dispatch on `main` run exactly `version-preflight`, `supabase`, `trainer-image`,
  `trainer-image-var`, `cloud-api`, `teacher-web`, `next-step-cloud` and skip `docker`, `installer`,
  `pi-agent-tarball`, `next-step`; a maintenance tag behaves exactly as WP-A8 specified.
  (3) `ProductionJobsCannotBeSkippedSilently`, `ReleaseModeIsDecidedByAncestry`,
  `test_every_cloud_job_names_the_maintenance_gate`, `CiRunsOnReleaseBranches`, `MigrationsAreManual`
  and `W6IsManual` pass; every review mutation, WP-A8's and the four new ones, stays red.
  (4) `test_main_cloud_only_release.py`: the marker file holds exactly `cloud-only`; `VERSION` and
  the three literals are equal and their major is at least 3; no job of `release.yml` other than
  `installer` and `pi-agent-tarball` (and the workflow `installer` calls) uses
  `softprops/action-gh-release`; `docs/deploy/DEPLOY.md` says that W6 is not run
  for a cloud-only tag and that a trainer handler or lock edit ships with such a tag. (5)
  `git diff` of `release.yml` against WP-A8's state shows only added lines. (6) zizmor reports no
  finding. (7) `test_legacy_client_contract.py` is green on this commit and RED on a branch that renames
  one `/version` key, drops one response key of a recorded route, removes a route from the any-origin
  list, changes one field of the recorded hello frame's decoding, or revokes one `LIVE_COLUMNS` grant
  (each mutation is a test of its own that patches a copy of the source). `--check` re-reads the tag
  and finds the fixtures equal. (8) `test_ci_supply_chain_pins.py`: every Dependabot entry of a
  WSL-only directory names `target-branch: release/2.41`; no entry that targets `main` names one of
  them; the `ignore` lists are unchanged. (9) With `VERSION = 3.0.0` and `GUI_VERSION = 2.41.6` the API
  boots without the drift WARNING; with `GUI_VERSION = 3.0.0` it warns; with `VERSION = 2.41.6` the
  guard behaves as today (three cases in `test_version_drift_guard.py`).
- **Failing tests** `ProductionJobsCannotBeSkippedSilently.test_no_production_run_is_skipped_softened_or_redirected`
  with the cloud-only arrivals (red on WP-A8's `release.yml`: `docker`, `installer` and
  `pi-agent-tarball` run for a `main` tag — that is today's behaviour, CONFIRMED by reading the
  job `if:`s), `test_a_cloud_only_release_cannot_run_w4_w5_w5b`,
  `ReleaseProductIsDecidedByTheMarker` (no such step),
  `test_main_cloud_only_release.py::test_docker_publish_has_no_push_trigger` (CONFIRMED red today), and
  `test_legacy_client_contract.py::test_every_recorded_route_is_still_served` (red: no fixture).
- **risk** high (the pipeline that writes production; a third release mode) · **lenses** correctness, delivery, regression

## C4-01 — The native Python stack: hash locks, the interpreter pin, the proof workflow on `main`, and the server suite green on it
- **Summary.**
  **The locks.** `native/packaging/requirements-engine.in` and its hash locks
  (`requirements-engine.win.lock` for cp313 `x86_64-pc-windows-msvc`, `requirements-engine.linux.lock`
  for CI), written by `.github/scripts/python_locks.sh write` (which gains the CPU torch index for the
  Linux lock). It is a CURATED `--no-deps` set — LeRobot 0.5.1's recorder, Daten and cloud-client
  closure and nothing else. Start from the versions of spec B's S7 spike lock
  (`native/spikes/windows/stack/spike-lock-cp313-win.txt`, spike-only) when its record exists; the
  product lock is this package's. Named in the `.in` file with their reason:
  - `pupil-apriltags==1.0.4.post11` in BOTH locks: `1.0.4` (CI's and the server image's pin) has no
    cp313 Windows wheel, `1.0.4.post11` has cp313 wheels for `win_amd64` and manylinux x86-64
    (CONFIRMED, P35). The Linux leg runs the real-detector tests (`EDUBOTICS_REQUIRE_PUPIL=1`) on that
    SAME version, so the product never ships a detector build CI did not test;
  - `opencv-python-headless` (the engine's only OpenCV; LeRobot 0.5.1 requires it `<4.14`);
  - EXCLUDED: `rerun-sdk`, `wandb`, `cmake`, `imageio-ffmpeg`, and `pynput` with its Linux build
    dependencies `evdev` and `python-xlib` (LeRobot requires `pynput`; nothing on the recorder, Daten
    or cloud-client import path imports it, and on Linux it would build `evdev` from source, which
    `--only-binary :all:` forbids).

  `native/packaging/requirements-capture.in` + `requirements-capture.win.lock` (the capture process's
  own site directory, installed by C4-10): exactly the WSL GUI's `opencv-python` and `numpy` pins at
  the cut — `5.0.0.93` and `2.4.6` today (CONFIRMED in `RAS/gui/requirements.lock`; a cp37-abi3
  `win_amd64` wheel exists, P35) — held equal to that file by a lockstep test while it exists.
  `native/packaging/requirements-test.in` + `requirements-test.lock` (hashed, both platforms): pytest,
  pytest-xdist, execnet, PyYAML, `pefile` (C7-01's import walk). **A proof job installs the engine
  lock and the test lock with `--require-hashes --only-binary :all:` and nothing else.**
  `native/packaging/make_dev_venv.sh`: the one command that builds a development venv with LeRobot
  0.5.1 on a workstation (`.venv-native`, Python 3.13, the `.in` files' pins for the host platform,
  `--no-deps`, unhashed) — what every "a venv with LeRobot 0.5.1" in this spec means; never used by CI
  or by a build.

  **The interpreter (F-7; owner R10, its interpreter half amended by OQ-C1 — revision 7, owner answers 2026-12-06).**
  `native/packaging/python.pin` names ONE base for every build, signed or not: python-build-standalone,
  `cpython-3.13.<n>+<date>-x86_64-pc-windows-msvc-install_only_stripped.tar.gz`, at the newest 3.13 security release
  it has published — **3.13.18 or later** (`cpython-3.13.18+20261201-…` today) —, with its URL (the project's GitHub
  release asset), version, file name, sha256 and the rule that verifies it (the archive's sha256 against the pin; the
  release's published checksum is read once when the pin moves, never at build time). It is unsigned upstream; a
  signed release signs it with every other PE (C7-01). It runs isolated (`-I`, and a `python313._pth` beside the
  executable). **`patch_policy`:** the pin moves with every CPython 3.13 security release python-build-standalone
  publishes, at the next app release (the checklist in (b) below), signed or not. Revision 4's two stages — python.org's
  PSF-signed embeddable 3.13.17 for every unsigned build, python-build-standalone from the first signed release — and
  the rule „signing off ⇔ stage `pilot`" are GONE (owner OQ-C1, 2026-12-06): **python.org's last 3.13 Windows binary
  is 3.13.17** — `ftp/python/3.13.18/` holds source archives only (CONFIRMED, P40) and 3.13 is security-only until 2029
  — so that base could never take a CPython security fix, and the PSF signature bought little while the wheels' 168 PE
  files are unsigned anyway (Smart App Control must be off, OQ-C2). **The case that forced the answer:**
  Python 3.13.18 (2026-10-25, „No installers", PEP 719) is an EXPEDITED security release: its `ssl` module distrusts compromised CA keys
  (CVE-2026-115557), and it updates Expat (CVE-2026-77214, CVE-2026-102633), hardens `tarfile` and stops reading
  Windows' `mimetypes` registry (CVE-2024-3220) — CONFIRMED on python.org on 2026-12-02; the embeddable 3.13.18 zip
  answers 404. python-build-standalone ships `cpython-3.13.18+20261201-x86_64-pc-windows-msvc-install_only_stripped`
  (a reviewer's GitHub API read; PLAUSIBLE until this package's first proof run stages it). What the base carries that
  the embeddable zip measured in P61 (no `AF_UNIX` in `_socket.pyd`; `vcruntime140.dll` / `vcruntime140_1.dll` beside
  the executable) is read from the staged tree by `test_stage_imports.py` (C7-01) and the C6-02 tests, never assumed.
  Kept from revision 4, base-independent:
  (a) `python.pin` states the `patch_policy`, and the main file lists the residual as risk K21;
  (b) the release checklist (`docs/deploy/NATIVE-RELEASE.md`, C7-02; and monthly while a pilot runs)
  lists every CPython 3.13 security release newer than the pinned one, rates each advisory against
  what the app reaches on a network path (`ssl` / the bundled OpenSSL, `http`, `urllib`, `email`,
  `zipfile` / `tarfile` on downloaded data, `asyncio`, `socket`) — the rating is written into
  `docs/KNOWN-ISSUES.md` — and moves the pin at the next app release; one rated exploitable before that release is
  an owner question about an out-of-cycle release (asked, never decided by an agent);
  (c) the one base is staged and proven by this package's workflow from day one, so a pin move is one line and a
  green proof run, never a layout migration inside a shipped product. CPython 3.14 is closed by the stack (numpy 2.2.x
  and torch 2.7.0 stop at cp313; LeRobot caps `numpy<2.3`) — and a LeRobot bump alone is not the path today: LeRobot
  0.6.1 and 0.7.0 (2026-11-05) still require `numpy<2.3` and `opencv-python-headless<4.14` (PyPI metadata, revision
  7); tracked in `docs/KNOWN-ISSUES.md`.

  **The proof workflow runs on `main` from this package (owner R13, which reverses Q-C8 and
  pre-approves exactly this CI edit).** ONE file, `.github/workflows/native-proof.yml` — no source
  file under `native/ci/` and no copy to hold equal:
  - `on:` `workflow_call` (from `ci.yml`), `workflow_dispatch` (no input: there is one base since OQ-C1, revision 7,
    owner answers 2026-12-06) and `push: branches: ["spike/c-**"]` (a proof run before a pull request exists; the file
    is on `main`, so a spike branch needs no extra commit);
  - `ci.yml` gains ONE job, `native-proof`, that calls it for every pull request and push `ci.yml`
    already runs for;
  - job `changes` (ubuntu, plain `git diff --name-only` against the merge base, no third-party action):
    outputs `windows`, `packaging`, `differential`;
  - job `native-linux` (ubuntu, **every** pull request): the engine and test locks on Python 3.13,
    then exactly two test roots, `SRV/test` and `native/tests` (the real-detector tests among them).
    When `changes.differential` is true, and on a dispatch, the job sets
    `EDUBOTICS_REFERENCE_CHECK=1`: C4-04's reference re-check, which pulls the pinned reference image,
    is a test under `native/tests` that runs only then;
  - job `native-windows` (`windows-2025`; **only** when the pull request or push touches `native/**`
    or `physical_ai_tools/physical_ai_server/**` — R13's two paths and nothing more —, and always on
    a dispatch and on a spike push): ONE administrator step first, `native/ci/prepare_windows_leg.ps1`
    (here it only creates the scratch directories; like every script it may be EXTENDED by later
    packages for what needs administrator rights before the standard-user run — C4-08a adds the
    two-account kit probe of owner R17 — and it writes its evidence as JSON that a test under
    `native/tests` reads); then `native/packaging/stage_base.ps1` stages the ONE base
    exactly as C7-01 will (the python-build-standalone archive verified against `python.pin`, the site directories
    filled with `pip --target` from the locks), and the same two test roots run with THAT
    interpreter, as a standard user through spec B's
    `native/spikes/windows/run_as_standard_user.ps1` (one run; revision 4's second run on a `signed` base is gone with
    the two stages, OQ-C1).

  **The file is written ONCE, here, and keeps exactly these three jobs** (R13 pre-approves exactly
  this edit; the independent check of revision 4 found that „later packages add their jobs" went
  beyond it). Later packages add TESTS and extend SCRIPTS, never the workflow: the smokes on the
  native stack (C4-05b, C5-08), the code end-to-end smoke (C6-04) and the reference re-check (C4-04)
  are tests under `native/tests/` that the two roots already collect (a marker selects the leg and
  the standard-user run); the capture and host site directories (C4-10, C4-12) are staged by
  `stage_base.ps1`. `test_native_proof_workflow.py` pins the job list, every job's step names, the
  path condition and the timeouts, so a later edit of the file cannot happen by accident — and it
  needs the owner (`OWNER-CI-EDIT`). A pull request that changes only `physical_ai_interfaces/**`, a
  smoke script or the workflow file does not start the Windows leg; the Linux leg, which collects the
  same tests, runs for every pull request.

  **Budget, named (R13).** `timeout-minutes`: `changes` 5, `native-linux` 60, `native-windows` 90 per
  base. Expected per run on the 2-vCPU runners of a private repository — ESTIMATES until measured:
  Linux about 30 runner-minutes, Windows about 50 (billed at GitHub's 2× Windows rate, so about 100
  billed minutes). A pull request that touches neither `native/**` nor the server therefore costs about
  30 billed minutes more than today; one that does, about 130. The first three runs' measured durations
  replace these numbers in `native/ci/README.md`. **What the legs will hold by the end of Phase 6, so
  that the owner sees the whole cost now** (ESTIMATES): the recorder and Daten smokes on the native
  stack, about 6 minutes on each leg (C4-05b, C5-08); the code end-to-end smoke as a standard user,
  about 4 on the Windows leg (C6-04); the reference re-check, about 10 on the Linux leg and only when
  the runtime, the rosbridge subset or the differential files changed (C4-04; most of it is the image
  pull). Each of those packages writes its measured minutes into `native/ci/README.md`. A leg that
  comes within 15 minutes of its timeout is a finding for the owner: splitting it into shards is a
  workflow edit (`OWNER-CI-EDIT`), not something a package does.

  Also here: the bridge test `RAS/tests/test_depsfree_native_suite.py` (runs `python -m pytest native/tests -m
  depsfree` in a child process, so today's `python-tests` job proves the dependency-free part too; built as
  that name, owner 2026-12-12: a `test_native_*` module runs in `native-tests`, which installs no pytest);
  the registry `native/tests/platform_skips.json` (test id → reason → the package that closes it) and
  `SRV/test/conftest.py` failing the run when the set of tests skipped for the platform differs from
  the registry; `test_tower_guard.py::test_runtime_budget_here` on Windows report-only; and the
  Dependabot entry for `/native/packaging` (R15).
- **dependsOn** C4-00 · **externalGates** `B-S7`, `B-S8` (inform, do not block), `B-STDUSER-HARNESS`,
  `PROOF-RUN`. The CI edit needs no further approval: owner R13, for exactly the new workflow file and
  the one job in `ci.yml`.
- **layers** native-packaging, CI/CD, 5 (recording stack pins), tests
- **files.may** `native/packaging/requirements-engine.in`, `requirements-capture.in`,
  `requirements-test.in`, `native/packaging/requirements-*.lock`, `native/packaging/python.pin`,
  `native/packaging/make_dev_venv.sh`, `native/ci/prepare_windows_leg.ps1` (new: the Windows leg's
  one administrator step), `native/packaging/stage_base.ps1` (new: the base interpreter
  and the engine's site directory; C4-10 and C4-12 add their site directories, C7-01's `build.ps1`
  calls it), `.github/scripts/python_locks.sh`,
  `.github/workflows/native-proof.yml` (new), `.github/workflows/ci.yml` (the ONE job `native-proof`),
  `.github/dependabot.yml` (the `/native/packaging` entry), `native/ci/README.md`,
  `native/ci/results/**`, `native/tests/conftest.py`, `native/tests/test_stack_lock.py`,
  `native/tests/platform_skips.json`, `SRV/test/conftest.py`, `RAS/tests/test_depsfree_native_suite.py`,
  `RAS/tests/test_native_proof_workflow.py`, `RAS/tests/test_lerobot_pin_lockstep.py`,
  `RAS/tests/test_python_hash_locks.py`, `RAS/tests/test_ci_supply_chain_pins.py`
- **files.mustNot** every other workflow and every other job of `ci.yml`; `PKG/**` (no source change
  here), `RAS/cloud_training_api/**`, `RAS/modal_*/**`, `native/spikes/**` (spec B's)
- **testCommands** T-NATIVE (`tests/test_stack_lock.py`), T-SERVER on the native lock, T-DEPSFREE
  (`-p "test_depsfree_native_suite.py"`, `-p "test_native_proof_workflow.py"`, `-p "test_lerobot_pin_lockstep.py"`,
  `-p "test_python_hash_locks.py"`, `-p "test_ci_supply_chain_pins.py"`),
  `bash .github/scripts/python_locks.sh check`, `zizmor --offline --no-progress --min-severity low .github/workflows/`, T-WIN
- **acceptance** (0) (revision 7) `native/tests` tests marked `depsfree` import and pass on the `python-tests`
  interpreter (Python 3.12, numpy 1.26.4), which hosts `test_depsfree_native_suite.py`. (1) The engine lock pins
  `lerobot==0.5.1` (no extras), a numpy 2.x inside LeRobot's
  `>=2.0,<2.3`, `torch==2.7.0` (CPU) and `torchvision==0.22.0` (CPU; `lerobot.datasets.lerobot_dataset` imports it,
  with `datasets`, `pandas` and `fsspec` — CONFIRMED in the 2.41.2 image), `pupil-apriltags==1.0.4.post11`, no
  `torchcodec`, and none of the
  excluded names; `test_stack_lock.py::test_the_recorder_closure_never_imports_an_excluded_package`
  imports the closure in a child interpreter and finds none of them in `sys.modules`. (2)
  `test_lerobot_pin_lockstep.py` reads the new site; the capture lock's two pins equal the WSL GUI
  lock's. (3) On ubuntu the server suite on the lock has 0 failures; every skip is in the registry or
  is an existing `importorskip`, except `test/test_chunk_engine_parity.py`, which must RUN (revision 9, decision
  19: it needs only LeRobot 0.5.1 and torch, both in the lock; since C4-00 nothing else runs it for `main`, whose
  `chunk_engine.py` the Modal inference app ships; `test_cloud_decode_parity.py` needs `cv_bridge` and keeps its
  skip — revision 10: its replacement is reviewer D's Q19 decode goldens, which RUN on this lock with exact hashes,
  C4-05 acceptance (5); and from C5-00 on, when the engine lock holds LeRobot 0.6.1, `test_chunk_engine_parity.py`
  runs in C5-00's LeRobot 0.5.1 reference environment, still never skipped); the real-detector tests ran (a skip fails) and report
  `pupil_apriltags` 1.0.4.post11. (4) On `windows-2025`, on the one base, every failure is a
  registry entry with `closes_by` (expected today: `data_processing/hub_sync` and its importers and the
  Daten sidecar → C5-05, AF_UNIX code-RPC tests → C6-02); the recorder closure imports on it. (5) No test file is
  edited to skip. (6) `test_native_proof_workflow.py`: the workflow's triggers are exactly `workflow_call`,
  `workflow_dispatch` and `push` to `spike/c-**`; `permissions: {contents: read}`; every `uses:` pinned
  to the SHA the repo already pins; `persist-credentials: false`; no `secrets.`; no `${{` inside
  `run:`; a timeout on every job; the file has exactly the three jobs `changes`, `native-linux` and
  `native-windows`, each with exactly the pinned list of step names; `native-linux` has no path
  condition and `native-windows` has exactly the one above (`native/**`, the server package);
  `ci.yml` gained exactly one job, which only calls this file. (7)
  `test_deploy_approval_gate.py` is green unchanged (the proof is no production workflow) and zizmor
  reports no finding. (8) (revision 7, owner answers 2026-12-06)
  `test_stack_lock.py::test_python_pin_names_one_current_base`: `python.pin` names exactly ONE
  base — a python-build-standalone release-asset URL ending `-x86_64-pc-windows-msvc-install_only_stripped.tar.gz`,
  version ≥ 3.13.18, a sha256 — plus its `patch_policy`; no `python.org` embeddable URL, no stage and no
  `active_stage` key. (9) The run's summary JSON (durations per job included) is copied to `native/ci/results/C4-01/`
  and the three measured durations are in `native/ci/README.md`.
- **Failing tests** `native/tests/test_stack_lock.py::test_every_entry_is_hashed_and_the_recorder_closure_imports`
  (imports `torch`, `av`, `pyarrow`, `cv2`, `pupil_apriltags`, `lerobot.datasets.lerobot_dataset`,
  `aiohttp`, `cryptography`; asserts `av.codec.Codec('libx264','w')`; red today: no lock) and
  `RAS/tests/test_native_proof_workflow.py::test_ci_calls_the_one_proof_workflow` (red: no file).
- **Evidence I have.** On this host the server suite on Python 3.12.13 / numpy 2.2.6 / OpenCV 4.13.0
  ran 4 217 passed, 53 failed, 13 skipped, 14 errors; **none of the failures is a numpy-2 or OpenCV
  result** (28 × missing `cryptography`, 15 × the host's LeRobot is 0.5.2 not 0.5.1, 20 × the owner's
  then uncommitted `test_autocal_service.py` work) — CONFIRMED, so numpy 2 is PLAUSIBLY clean; the
  proof run on the real lock decides. Wheels for every pin named above exist for cp313 `win_amd64`
  (CONFIRMED, P35).
- **risk** high · **lenses** correctness, delivery, regression

## C4-01b — (merged into C4-01 in revision 4)
Owner R13 (2026-11-28) reversed Q-C8: the proof workflow is on `main` from C4-01, as ONE workflow file
that `ci.yml` calls. There is no separate package, no source file under `native/ci/` and no copy to
hold equal; `OWNER-CI-REASK` is gone. The id is kept here only so that older references resolve.

## C4-02 — Remove what the owner removed
- **Summary.** Delete, in the server package, the interfaces and React: rosbag recording
  (`Communicator`'s rosbag client, probe and five methods, `handle_rosbag_recording`,
  `RosbagNotReadyException`, the rosbag path in `data_manager.py`); local GPU inference
  (`inference/inference_manager.py`, the START_INFERENCE branch of `user_interaction_callback`,
  `_eager_load_policy`, `_inference_timer_callback`, `_inference_policy_loading`); the services
  `/training/command`, `/training/get_training_info`, `/browse_file`, `/dataset/get_info`,
  `/get_saved_policies`, `/get_policy_list`, the old `/dataset/edit` and the topic `/training/status`;
  the seven unserved calibration `.srv` files plus the `.srv`/`.msg` files only those services used; the
  `download` mode of `/huggingface/control` (it answers one German refusal) and MyModels' robot
  download with its banner and toast, the dead `start_inference` case of `useRosServiceCaller.js`, and
  a guard around the one unguarded `navigator.clipboard` call (RC-11 as revision 4 completed it,
  F-15); the OMX joystick subscription and `handle_joystick_trigger`. **Create (revision 7)**
  `native/engine/edubotics_sources.py`, the table of repo paths of the arm-container and old-GUI files the native
  packages import (this package's acceptance 1 and C4-04's surface scan read it before C4-05 boots anything; C4-04,
  C4-05 and C4-10 extend it). Keep, untouched: the
  `'inference'` timer name, `operation_mode`, `on_inference`, `_preflight_contract`,
  `PHASE_INFERENCE_LOADING`, `set_action_duration_from_fps`, `TaskInfo.record_rosbag2`, the Training
  page's four robot-side list services, `chunk_engine.py` (it also ships to Modal).
- **dependsOn** C4-01 · **externalGates** —
- **layers** 5, 8, 6, interfaces
- **files.may** `PKG/physical_ai_server.py`, `PKG/communication/communicator.py`,
  `PKG/data_processing/data_manager.py`, `PKG/inference/inference_manager.py` (delete),
  `PKG/training/**` (only what the removed services used), `physical_ai_tools/physical_ai_interfaces/**`,
  `MGR/src/components/MyModels.js`, `MGR/src/hooks/useRosServiceCaller.js`,
  `MGR/src/hooks/useRosTopicSubscription.js`, their tests, `SRV/test/**` and `RAS/tests/**` for the
  removed surfaces (each deleted test named in the commit message with its reason),
  `native/tests/test_wire_inventory.py` (new), `MGR/src/__tests__/wireInventory.test.js` (new),
  `native/engine/edubotics_sources.py` (new, the table),
  `.github/scripts/enum_parity.py` (only if a removed type is named there)
- **files.mustNot** `PKG/inference/chunk_engine.py`, `PKG/inference/cloud_*.py`,
  `physical_ai_interfaces/msg/TaskInfo.msg`, `PKG/safety/**`, `PKG/workflow/**`, `PKG/daten/**`,
  every `RAS/docker/**` file (the frozen WSL files are deleted only by C7-06)
- **testCommands** T-SERVER, T-DEPSFREE, T-REACT, T-ESLINT, `python .github/scripts/enum_parity.py`,
  T-NATIVE (`tests/test_wire_inventory.py`)
- **acceptance** (1) `test_wire_inventory.py`: the set of service and topic names the package serves
  (AST over `_init_ros_service`, `Communicator.init_services`, `DatenService._wire_ros`, every
  `create_publisher`) equals the set React names (resolved from `MGR/src`, non-test), with these
  NAMED exceptions (F-17; without them the equality cannot hold on the real tree): **relative names are
  resolved first** (`create_publisher(Empty, 'heartbeat', …)` is `/heartbeat`, Appendix 1 A1 rule 6);
  **config-made topics** — the PUBLISHED ones only: the `leader` entries of `joint_topic_list` that
  `Communicator.init_publishers` creates (`/leader/joint_trajectory`); `camera_topic_list` and the follower entry
  are subscriptions — are read from `SRV/config/*.yaml`, not from literals; **names held in a module constant or
  built as constant + literal** (`cloud_contract.START_SERVICE`, `cloud_contract.STATE_TOPIC`, Daten's
  `C.STATE_TOPIC`, `calibration_service.STATE_TOPIC`, `calibration_service.PREVIEW_TOPIC + '/compressed'`) are
  resolved through the constant's literal assignment (AST); **stream topics** (revision 7): a topic the package
  publishes as `<t>/compressed` that React reaches only through `/video/stream?topic=<t>` counts as used when React
  names `<t>` as a stream topic — today `/edubotics/calibration_preview` (2.41.4; revision 8: React names it as
  `calibrationCopy.js::CALIBRATION_PREVIEW_TOPIC`, checks the robot's `handheld.preview.topic` against it in
  `calibrationModel.js` and streams it through `usePreviewStream.js` → `utils/mjpegStream.js::videoStreamUrl`; every
  stream topic reaches `videoStreamUrl` as a runtime value, so the resolver takes stream topics from named constants
  like this one); the React-side resolver reads only names passed to
  `ROSLIB.Topic` / `ROSLIB.Service` / `callService` plus stream topics, never every `'/…'` literal; **SEVEN names React uses are served by the arm
  and camera side, not by the package** (`/edubotics/activate`, `/edubotics/activation_state`,
  `/edubotics/scene_camera_profile`, `/edubotics/tower_state`, `/joint_states`,
  `/scene/image_raw/compressed`, `/gripper/image_raw/compressed` — CONFIRMED, P43; the test derives
  them from the files of `edubotics_sources.py` and fails when the set changes); and an allowlist that
  holds exactly `/huggingface/control` (kept, refuses download), `/leader/joint_trajectory`, and
  `/collision_flag` (published by the OMX collision monitor, named by React nowhere; it leaves the
  list with C7-07). The test passes on the real tree after this package's removals — a statement the
  coder proves by running it, not by narrowing it. (2) `grep -rn "rosbag\|InferenceManager" PKG` finds only the comment that
  explains `record_rosbag2`. (3) `import physical_ai_server.physical_ai_server` no longer imports
  `lerobot.policies` or `physical_ai_server.inference.inference_manager` at module scope (asserted with
  `sys.modules` in a child interpreter). `torch` stays: the recorder's `data_manager` → `lerobot.datasets.utils`
  and `data_converter` import it (revision 7, CONFIRMED in the 2.41.2 image: `inference_manager` alone pulls the 62
  `lerobot.policies` modules).
  (4) The server test count is reported before and after; every removed test is listed with the
  removed surface it tested.
- **Failing test** `native/tests/test_wire_inventory.py::test_served_equals_used`. Red today: five
  served services have no React literal (`/get_policy_list`, `/get_saved_policies`, `/browse_file`,
  `/dataset/edit`, `/dataset/get_info`) and two more are named only in hook functions no component calls
  (`/training/status`, subscribed but never published, does NOT make it red: its publisher counts as served —
  revision 7) (CONFIRMED: my scan found 31 service names
  and 20 topics in React; the node serves 35 endpoints).
- **risk** high · **lenses** correctness, delivery, regression

## C4-03 — Messages generated from the IDL text at import
- **Summary.** Write `native/engine/edubotics_idl/` (`parser.py`: the grammar the repo uses — primitives,
  unbounded arrays, nested types, constants, one default; `build.py`: classes with rclpy's attribute
  behaviour, strict JSON ⇄ message conversion with rosbridge's error texts) and the shim packages
  `native/engine/compat_ros/{std_msgs,std_srvs,sensor_msgs,trajectory_msgs,builtin_interfaces,geometry_msgs,nav_msgs,physical_ai_interfaces}`
  that build their classes at import from `physical_ai_tools/physical_ai_interfaces/{msg,srv}` and from
  the standard definitions copied as text into `native/engine/edubotics_idl/std/`. Nothing generated is
  checked in.
- **dependsOn** C4-02 · **externalGates** —
- **layers** native-engine, interfaces
- **files.may** `native/engine/edubotics_idl/**`, `native/engine/compat_ros/**` (not `rclpy/`),
  `native/tests/test_idl.py`, `native/tests/differential/scenarios/r20_message_field_types.py`,
  `native/tests/fixtures/rclpy_reference/r20_*.json`
- **files.mustNot** `physical_ai_tools/physical_ai_interfaces/**`, `PKG/**`
- **testCommands** T-NATIVE (`tests/test_idl.py`), `python .github/scripts/enum_parity.py`, T-DIFF (r20)
- **acceptance** (1) Every `.msg`/`.srv` in the interfaces package and every standard type of
  Appendix 1 A1 builds from `{}`. (2) `TaskInfo().private_mode is True`. (3) The wire constants equal
  what `enum_parity.py` reads from the text. (4) For the fields the package reads
  (`JointState.position/velocity/effort`, `CompressedImage.data`, `JointTrajectoryPoint.positions`),
  the Python type after assignment from a list, a tuple, a numpy array and `bytes` equals what real
  rclpy stores (scenario r20, recorded in the reference image). (5) JSON → message refuses a wrong
  type and an unknown field with the two texts of Appendix 1 A5 rows 3 and 4. (6) Assigning an
  attribute a message type does not have raises `AttributeError`, as rclpy's `__slots__` classes do
  (a misspelt field must fail in the engine as it fails under ROS); scenario r20 records it.
- **Failing test** `native/tests/test_idl.py::test_every_type_builds_from_empty` (red: no package).
- **risk** medium · **lenses** correctness, regression

## C4-04 — The compatibility runtime and its differential proof
- **IDEA-C1 is ADOPTED (revision 7, owner answers 2026-12-06; main file §15).** The executors, the callback groups and the
  futures are rclpy's own: `executors.py`, `callback_groups.py`, `task.py` and `waitable.py` VENDORED byte for byte
  into the shim `native/engine/compat_ros/rclpy/` from the reference image's rclpy release (7.1.4 today, Appendix 1
  A6), keeping their Apache-2.0 notice with no modification line while unchanged; a later rclpy bump is a deliberate
  re-vendor. This package writes only the thin layer beneath them and proves the five conditions (acceptance (a)–(e)
  below). **A condition that fails here comes back to the owner** — the coder stops and reports; no agent drops a
  condition, edits a vendored file, or falls back to a self-written scheduler on its own.
- **Summary.** Write `native/engine/edubotics_runtime/` — the THIN layer the four vendored files run on: context,
  node (with the collections and the settable `executor` property `executors.py` reads), the `_rclpy`-shaped wait set
  (`WaitSet(n_subs, n_gcs, n_timers, n_clients, n_services, n_events, ctx_handle)` and the methods main file §15 lists),
  timer handles, guard conditions (incl. `SignalHandlerGuardCondition`), publisher/subscription bus with QoS depth and
  latching, service/client handles, clock (`STEADY_TIME`), logger, parameters, `RCLError` / `InvalidHandle` /
  `TimerCancelledError` equivalents and the shutdown control channel, porting rcl's timer rules
  (`rcl/src/rcl/timer.c`) and the rmw queue rules line by line — and the shim `native/engine/compat_ros/rclpy/` (the
  vendored files plus the 25-module closure they import, main file §15). Write the scenario scripts r01 … r19 of
  Appendix 1 A3, the recorder `native/tests/differential/record_reference.sh`, the checked-in reference fixtures, and the
  reference re-check `native/tests/test_reference_drift.py` (Appendix 1 A6: it runs only with
  `EDUBOTICS_REFERENCE_CHECK=1`, which the Linux leg of C4-01's workflow sets when the pull request
  touched the runtime, the rosbridge subset or the differential files; the workflow is not edited).
  New in revision 4 (Appendix 1 A1
  rules 3, 5 and 6, A3 R14 and R22): the logger and its sink rule, relative-name resolution with
  scenario `r22_name_resolution`, the surface scan over the server package AND every file of
  `edubotics_sources.py`, `rclpy.impl.implementation_singleton` for `ros_shutdown.py`, the corrected
  shutdown scenario `r14_spin_ends_on_shutdown`, and `edubotics_proc/win_timing.py`.
- **dependsOn** C4-03 · **externalGates** `B-S11` (Windows timer primitive), `PROOF-RUN`
- **layers** native-engine, CI/CD
- **files.may** `native/engine/edubotics_runtime/**`, `native/engine/compat_ros/rclpy/**`,
  `native/tests/differential/**`, `native/tests/fixtures/rclpy_reference/**`,
  `native/tests/test_differential.py`, `native/tests/test_runtime_surface.py`,
  `native/tests/test_compat_isolated.py`, `native/tests/test_node_file_is_where_tests_expect.py`,
  `native/tests/fixtures/shim_callers.json`, `native/engine/edubotics_proc/__init__.py` and
  `win_timing.py`, `native/tests/test_win_timing.py`, `native/tests/test_reference_drift.py`,
  `native/ci/README.md` (the measured minutes), `native/tests/test_vendored_scheduler.py` (new)
- **files.mustNot** `PKG/**`, `SRV/test/**`, `RAS/docker/**` (`build-images.sh` and
  `image_source_parity.sh` are only READ by `test_compat_isolated.py`); the four vendored files' CONTENT (copied, never
  edited)
- **testCommands** T-DIFF, T-NATIVE
  (`tests/test_differential.py tests/test_runtime_surface.py tests/test_compat_isolated.py tests/test_vendored_scheduler.py`), T-WIN
- **acceptance** Every row of Appendix 1 A3 marked "differential" passes on ubuntu, `windows-2025` and
  macOS, r22 and the corrected r14 included (r14's reference side is judged by the package's own
  `ros_shutdown.ended_by_shutdown`: real rclpy may raise `RCLError` or `ExternalShutdownException` on a
  shutdown — a `SingleThreadedExecutor` waiting raises `ExternalShutdownException` 20 of 20 times, Appendix 1 R14,
  revision 7; with IDEA-C1 adopted — revision 7, owner answers 2026-12-06 — the runtime raises exactly where rclpy
  does and both sides are judged by `ended_by_shutdown` alone); the reference fixtures carry
  the image digest, the reference's rosbridge version AND its `ros-jazzy-rclpy` / `ros-jazzy-rcl` versions plus the
  sha256 of `rclpy/{executors,callback_groups,task,waitable}.py` (revision 7: the pinned amd64 base carries rclpy
  7.1.4 / rcl 9.2.7, CONFIRMED by `dpkg-query` in the 2.38.0 image; the Pi 7.1.11; `ros:jazzy-ros-base` 7.1.13 —
  three different schedulers);
  **the five conditions of IDEA-C1 (revision 7, owner answers 2026-12-06), each proven here:** (a) exactly the four
  files `executors.py`, `callback_groups.py`, `task.py` and `waitable.py` are vendored, byte-identical to the
  reference image's rclpy (`test_vendored_scheduler.py::test_the_four_files_are_rclpys`, against the sha256 the
  reference fixtures record);
  (b) that release is the A6 reference image's (7.1.4 today), and `test_reference_drift.py` fails when the reference
  image's files and the vendored ones part; (c) R14 is judged on BOTH sides by the package's own
  `ros_shutdown.ended_by_shutdown` alone (`r14_spin_ends_on_shutdown`; the vendored `SingleThreadedExecutor` raises
  like rclpy's, and `main()`, the sensor supervisor, the studio camera's loop and the smoke child already take that as
  the stop); (d) the thin layer's `WaitSet.wait` blocks UNTIMED and is woken by a per-context deadline thread that
  sleeps with `time.sleep` — R11's one wait site (`test_the_timer_path_paces_with_sleep_only` names both); (e) no test
  or document claims identical behaviour under contention: `r01_default_group` records `service_calls_done` and never
  compares it, and the load runs on `SCHOOL-PC` compare distributions (main file §15 step 4). A condition that cannot
  be met is reported to the owner, never relaxed in place; `test_runtime_surface.py` finds no attribute call on a
  shimmed name that the runtime lacks, over the server package and every file of `edubotics_sources.py`, and writes
  `shim_callers.json`; a logger call with a keyword option raises `TypeError`, a DEBUG record is dropped, 3 000
  records logged while `stderr` is not read block nobody and are reported as one overflow line; the Windows leg
  records the timer-grid jitter (p50, p99) of scenario `r11_timer_grid` into the job summary — the pass bar on Windows
  is spec B's S11 result, **not a number of this spec**. Three runtime-only extension points for C4-09 (Appendix 1
  A1 rule 4; not on the shim surface, unit-tested in `test_runtime_surface.py`; with IDEA-C1 they live OUTSIDE the
  four vendored files — in the thin `Node.executor` setter, which `add_node` calls, or in a subclass — and are proven
  over the vendored scheduler, revision 7, owner answers 2026-12-06):
  `cospin.register(node, with_node=name)` — the node is added to whichever executor `add_node`s the
  node called `name`, and removed with it; `context.find_node(name)`; `MultiThreadedExecutor.busy_workers()`.
  And `Publisher.publish` is safe and never blocks when called from a thread that is not an executor
  worker (`::test_publish_from_a_foreign_thread`: 10 000 publishes from a plain thread while a
  subscriber's executor is blocked return within 1 s in total and arrive in order).
- **Default / alternative (rewritten, F-16).** Default timer wait: one deadline thread (per context under the vendored
  scheduler, Appendix 1 R11; revision 7, owner answers 2026-12-06), `time.monotonic()` deadlines, and `time.sleep` as
  the ONLY pacing wait — on CPython 3.13 it already is a high-resolution waitable timer on Windows (PLAUSIBLE,
  CPython's documentation), so revision 3's "alternative" was the default. `timeBeginPeriod(1)` is NOT redundant:
  every wait that is not `time.sleep` (`Condition.wait(timeout)`, lock and socket timeouts — what an executor is made of)
  still follows the PROCESS's timer resolution. It and the power-throttling opt-out are per process,
  so `edubotics_proc/win_timing.py::apply()` is called at the start of the robot tier and of the
  capture process (the arm link sets its own, SPEC-B §8.2), and `test_win_timing.py` reads the
  effective state back (`GetProcessInformation(ProcessPowerThrottling)`, the timer resolution) on the
  Windows leg. **Revision 7 (CONFIRMED on Microsoft's „Quality of Service" page, 2026-12-02):** Windows classifies
  „processes which directly own a window (or are DESCENDANTS of window owning processes)" by the window's state —
  minimised or fully occluded → Low QoS (on battery the most efficient frequency and cores). The robot tier, the
  capture process and the arm link are descendants of the host window (host → station → children), so revision
  4's „none of the three owns a window" did not protect them. `win_timing.apply()` therefore sets
  `ProcessPowerThrottling` with `ControlMask = PROCESS_POWER_THROTTLING_EXECUTION_SPEED |
  PROCESS_POWER_THROTTLING_IGNORE_TIMER_RESOLUTION` and `StateMask = 0` (explicit HighQoS; timer-resolution requests
  always honoured; Microsoft's `SetProcessInformation` page), and `test_win_timing.py` reads BOTH bits back. Whether
  the timer-resolution waiver also follows descendants is not documented (PLAUSIBLE); `SCHOOL-PC` measures the tick
  jitter with the app's window minimised, fully occluded and idle on battery. The same two bits are a seam item for
  spec B's arm link (SPEC-B §8.2 names only „the opt-out").
  If S11 shows the bar is missed: a dedicated deadline thread per periodic lane that only sleeps, plus
  a raised priority class for the robot tier, behind the same `runtime/timer.py::_wait_until`.
- **Failing test** `native/tests/test_differential.py::test_r11_timer_grid` (red: no runtime). The
  reference half is CONFIRMED obtainable: my probe produced Appendix 1 A2 on real rclpy.
- **risk** high · **lenses** correctness, delivery, regression

## C4-05 — The robot tier boots: today's node on the runtime, no arm, no camera
- **Summary.** Write `native/engine/edubotics_robot/` (`__main__.py`, `bootstrap.py::install` — the one place
  that adds `native/engine/compat_ros` and the source table's paths to `sys.path` — and `control.py`, the
  robot tier's end of the duplex control channel, Appendix 4 B1.3) and the process helpers every later
  package uses, `native/engine/edubotics_proc/` (`spawn.py::spawn_child`, `channel.py` — JSON lines over
  an inherited pipe —, `jobs.py` — the kill-on-close Job Object; stdlib only). `python -I -m
  edubotics_robot --control <n>` runs in the environment its PARENT handed it — the forwarded
  `EDUBOTICS_*` names, `HF_HUB_DISABLE_TELEMETRY=1`, the calibration and data directories; it sets none
  of them itself after an import (F-20) and refuses to start, in English, when one is missing — applies
  `win_timing`, then calls the node file's UNCHANGED `main()`. Replace `cv_bridge` in `PKG/data_processing/data_converter.py` by the decode
  `inference/chunk_engine.py` already uses for the cloud path — exactly: `cv2.imdecode(…, IMREAD_COLOR)` then BGR →
  RGB (the decode inside `chunk_engine.decode_jpeg_rgb`, WITHOUT its image-size check, which refuses other sizes);
  the uint16 branch stays; the recorder's caller asks for `rgb8` (`data_manager.py`). Extend
  `native/engine/edubotics_sources.py` (C4-02 created it). **One bootstrap order (revision 7)** — C4-05c, C4-09 and
  C4-11 each add a step „before `main()`": `bootstrap.install()` → the arm-link `connect()` (C4-09; before the
  node's imports, the 120 s hello) → the Daten sidecar (C4-05c) → `admit_arm_check()` (C4-11) → the node file's
  import → `main()`; `test_bootstrap_order.py` holds that order, and each later package adds its step at its place.
  **The import path:** `python -I` ignores `PYTHONPATH`, the current directory and the user site, so
  `make_dev_venv.sh` writes ONE `.pth` naming `native/engine` (and `native/capture`, `native/host`) and
  `stage_base.ps1` lists the same directories in `python313._pth` (Appendix 1 A1 rule 1 still forbids any of
  them to name `compat_ros`, which only `bootstrap.install()` adds). `spawn_child(…, kill_on_close=True)`: the
  default puts the child into a kill-on-close Job; the host passes `False` for the station (C4-12 holds no such Job
  for it) and both cases are tested. And dump today's callback-group table
  (`native/tests/tools/dump_lane_table.py` → `native/tests/fixtures/lane_table_step1.json`: every
  `create_service` / `create_timer` / `create_subscription` / guard condition of the package with its
  group, by AST), the snapshot C7-09 is held to.
- **dependsOn** C4-04 · **externalGates** `PROOF-RUN`, `Q19-GOLDENS` (revision 10: the cloud v3.0.1 package's decode
  fixtures and goldens are on `main`)
- **layers** native-engine, 5
- **files.may** `native/engine/edubotics_robot/__init__.py`, `__main__.py`, `bootstrap.py`, `control.py`,
  `native/engine/edubotics_proc/spawn.py`, `channel.py`, `jobs.py`, `native/tests/test_spawn_child.py`,
  `native/engine/edubotics_sources.py`, `PKG/data_processing/data_converter.py`,
  `native/tests/test_robot_tier_boot.py`, `native/tests/test_bootstrap_order.py`,
  `native/tests/tools/dump_lane_table.py`, `native/tests/fixtures/lane_table_step1.json`,
  `native/tests/test_lane_snapshot.py`, `native/tests/test_decode_parity.py`, `native/tests/differential/scenarios/r21_decode_parity.py`,
  `native/tests/fixtures/rclpy_reference/r21_*.json`, `RAS/tests/test_data_manager_record_fsm.py` (its
  `cv_bridge` stub only)
- **files.mustNot** `PKG/physical_ai_server.py` (not one byte: `git diff --stat` must not list it),
  `PKG/communication/**`, `PKG/safety/**`, `PKG/timer/**`, `PKG/workflow/**`
- **testCommands** T-NATIVE (`tests/test_robot_tier_boot.py tests/test_bootstrap_order.py tests/test_decode_parity.py`), T-SERVER, T-DEPSFREE, T-DIFF (r14, r16, r21), T-WIN
- **acceptance** (1) The child sends the control event `ready` within its start budget (its two ports
  are `null` until C4-06 and C4-10 fill them) and its bus shows the three node names of R12. (2) `/heartbeat` at 1 Hz ± 0.15 s for 10 s; an idle `/task/status` tick
  carries `robot_type 'v1_studio'`, `robot_profile`, `capabilities_json`; `/edubotics/signal_status`
  is latched. (3) A boot whose `init_ros_params` raises (the test points the parameter loader at
  an unreadable YAML) leaves the node alive and degraded exactly as today (`communicator is None`, the
  German `[FEHLER]`, the 3 × 30 s retry), and the heartbeat still ticks. (4) `shutdown` on the control
  channel, and closing it (EOF: the parent is gone), both make `spin()` return and the `finally` block
  run once; the process exits 0 within 5 s when no recording is open. (5) Decode — revision 10 (owner N8, reviewer D's
  Q19 and MINOR-3): the engine's decode reproduces Q19's golden hashes EXACTLY — the sha256 of the decoded RGB uint8
  array plus its shape for each of Q19's committed product JPEGs (the Windows bridge's q80 4:2:0, the Pi's q95, the
  tower's outside frame at q80 and q95, one camera MJPEG at 4:2:2 without Huffman tables, one progressive), recorded
  once from the frozen 2.41.9 image's `cv_bridge` rgb8 — on the Linux leg and on T-WIN. Reviewer D measured
  bit-equality across libjpeg-turbo 2.1.5 and 3.0.3 on aarch64 and x86-64, so R21's „within 1 level" goes; a ±1
  tolerance comes back only for a platform proven to differ, named in `platform_skips.json` with its measurement. The
  fixtures and the hash table are Q19's (the cloud v3.0.1 package); this package reads them where Q19 commits them
  and adds `RAS/tests/fixtures/scene_split_1080p.jpg` and two 640 × 480 frames to its own cases. (6) `test_lane_snapshot.py`: the dumped table equals the checked-in snapshot, and it
  names the default group for the cloud start and stop services, `/task/command`, the inference
  timer, the two 25 Hz samplers and the collision one-shots (R1–R3). (7) `test_spawn_child.py`
  (F-14): a child started by `spawn_child` has a non-`None` `sys.stdout` and `sys.stderr` under a
  `pythonw` parent, its secret (first stdin line) is in neither its `argv` nor its environment, the
  control handle is the only inherited handle beyond the three standard ones, and on the Windows leg
  no visible console window exists for it (`EnumWindows` over the child's process id) and killing the
  parent ends it (the Job) when `kill_on_close` is true, and does not when it is false. An AST fence over `native/engine`, `native/capture`, `native/host` and
  `native/sandbox` finds no `subprocess.Popen(`, `subprocess.run(` or `multiprocessing.Process(` start
  site outside `edubotics_proc/spawn.py`.
- **Failing test** `native/tests/test_robot_tier_boot.py::test_heartbeat_and_identity`. Red today:
  `import physical_ai_server.physical_ai_server` fails without ROS (CONFIRMED:
  `ModuleNotFoundError: No module named 'physical_ai_interfaces'` in my import probe).
- **risk** high · **lenses** correctness, delivery, regression

## C4-05b — The recorder and Daten smokes on the native stack (Linux leg)
- **Summary.** C4-00 took the image smokes away from `main`; this package brings the two recorder
  smokes back on the native stack as soon as the runtime exists, BEFORE the packages that edit the
  recorder further (C5-01, C5-05, C5-06). `.github/scripts/record_fsm_smoke.py`: when
  `EDUBOTICS_SMOKE_RUNTIME=native` it installs the shim through `edubotics_robot.bootstrap.install()`,
  builds `TaskInfo` from the shim and runs two NEW shutdown scenarios in place of the two signal
  ones — `shutdown_control_after_two_episodes` (the parent writes `shutdown` on the control pipe) and
  `shutdown_parent_gone_after_two_episodes` (the parent closes the pipe) — with the same child
  set-up and the same on-disk assertions. Without the variable the script behaves exactly as today
  (the ROS images on `release/2.41` keep their SIGINT and SIGTERM scenarios; the script needs rclpy
  only in that child — CONFIRMED by reading). `.github/scripts/daten_smoke.py` imports LeRobot and
  the server package only (CONFIRMED) and runs unchanged. Both run in CI as a TEST,
  `native/tests/smokes/test_recorder_and_daten_smokes.py` (it starts each script in a child
  interpreter with `HF_HUB_OFFLINE=1` and asserts exit code 0 and the scenario list in the JSON line):
  it is under `native/tests`, so the Linux leg of C4-01's workflow collects it on every pull request
  and the workflow is not edited. The smoke's shutdown child already judges its spin's end with
  `ros_shutdown.ended_by_shutdown` (on `main` since `c34c142e`); the native scenarios keep that call —
  under the runtime it simply never sees an error.
- **dependsOn** C4-05 · **externalGates** `PROOF-RUN`
- **layers** CI/CD, 5
- **files.may** `.github/scripts/record_fsm_smoke.py`, `native/tests/smokes/test_recorder_and_daten_smokes.py`,
  `native/tests/test_smoke_modes.py`, `native/ci/README.md` (the measured minutes)
- **files.mustNot** `.github/scripts/daten_smoke.py` (it must pass as it is; a needed edit is a
  finding to report, not to make here), every existing scenario's assertions, `PKG/**`
- **testCommands** on the native lock: `EDUBOTICS_SMOKE_RUNTIME=native python .github/scripts/record_fsm_smoke.py`,
  `python .github/scripts/daten_smoke.py`; T-NATIVE (`tests/test_smoke_modes.py`); the Linux leg of T-WIN
- **acceptance** (1) Both smokes exit 0 on ubuntu with the native lock. (2) `test_smoke_modes.py`
  (AST): the scenario list without the variable equals today's; with it, today's list with exactly
  the two signal scenarios replaced by the two control scenarios (revision 7: „today's list" is 16 scenarios —
  2.41.6 added `grid_rule_take` and `record_rule_resume_refused`; the script imports
  `physical_ai_interfaces.msg.TaskInfo` and `data_manager` at module top, so the native switch must come before
  those imports; rclpy is still needed only in the shutdown child); no assertion of a kept scenario
  changed. (3) The two control scenarios load exactly the two saved episodes, leave no crash marker
  and no streaming temp file, and the next session resumes the dataset.
- **Failing test** `native/tests/test_smoke_modes.py::test_native_mode_swaps_exactly_the_two_shutdown_scenarios`.
- **risk** medium (tests; no product code, no workflow edit) · **lenses** correctness, regression, delivery

## C4-05c — The Daten sidecar under the robot tier (new in revision 4, F-1)
- **Summary.** Give the Daten sidecar an owner (Appendix 4 B1.1). Today the ROS launch file starts,
  niced, respawns and stops `python -m physical_ai_server.daten.http_server`, and that module binds
  `0.0.0.0:8095` with no argument to change it (CONFIRMED, P33); the native app has no launch file.
  (a) `PKG/daten/http_server.py`, four small, additive edits: `main()` parses `--host` (default
  `0.0.0.0`), `--port` (default `contract.HTTP_PORT`) and `--native` (read ONE line from stdin as the
  internal secret, print `READY <port>` as the first stdout line instead of today's line);
  `make_server(…, internal_secret=None)` — a NEW keyword beside the existing `secret=`, which stays
  the link-token HMAC secret and is untouched; `Sidecar.handle` compares the header
  `X-EduBotics-Internal` constant-time as its FIRST statement when a secret is set and answers 404
  JSON without it; and `Server` no longer sets `SO_REUSEADDR` on Windows, where that option lets
  another process bind the same address and port (`allow_reuse_address = True` today, CONFIRMED line
  408 — my finding N11) but `SO_EXCLUSIVEADDRUSE`. Without `--native` every byte of today's behaviour
  stays: `release/2.41`, the nginx blocks and the lockstep test are untouched.
  (b) `native/engine/edubotics_robot/sidecar.py::SidecarSupervisor`: started by `bootstrap` before the
  node's `main()`, a low-priority `spawn_child` with `--host 127.0.0.1 --port 0 --native`; it reads
  `READY <port>`, sends the control event `port {name: "daten", port}` to the station, respawns 2.0 s
  after an exit with the back-off (three exits inside 60 s → a 30 s pause and one German `[FEHLER]`
  line through the Protokoll), reports `port {…, port: null}` while none runs, and terminates the child
  (3 s, then kill) before the robot tier exits.
- **dependsOn** C4-05 · **externalGates** `PROOF-RUN`
- **layers** native-engine, 5 (Daten)
- **files.may** `PKG/daten/http_server.py` (ONLY the four edits above), `native/engine/edubotics_robot/sidecar.py`,
  `bootstrap.py` (the start and stop hook), `texts_de.py`, `native/tests/test_sidecar_lifecycle.py`,
  `SRV/test/test_daten_http_server_native.py`, `native/tests/platform_skips.json`
- **files.mustNot** `PKG/daten/contract.py` (`HTTP_PORT` stays 8095), `link_tokens.py`, `library.py`,
  `hub_reads.py`, `MGR/nginx*`, `RAS/tests/test_daten_contract_lockstep.py` and
  `RAS/tests/test_daten_sidecar_no_ros.py` (both must pass UNEDITED)
- **testCommands** T-NATIVE (`tests/test_sidecar_lifecycle.py`), T-SERVER
  (`test/test_daten_http_server_native.py test/test_daten_*.py`), T-DEPSFREE
  (`-p "test_daten_contract_lockstep.py"`, `-p "test_daten_sidecar_no_ros.py"`), T-WIN
- **acceptance** (1) Without `--native`, `main()` builds the server with host `0.0.0.0` and port 8095 and
  prints today's line byte for byte (asserted with an injected server class). (2) With `--host 127.0.0.1
  --port 0 --native`: the bound address is loopback, the port is not 8095, `READY <port>` is the first
  stdout line. (3) A request without the header, or with a wrong one, is answered 404 JSON and the
  link-token verifier was never called (a spy); with the header every existing sidecar route test
  passes unchanged. (4) On Windows (patched platform in the unit test, the real one on the Windows
  leg) the listening socket has `SO_EXCLUSIVEADDRUSE` and never `SO_REUSEADDR`; on POSIX it is as
  today. (5) Lifecycle on the real robot tier: the station's stand-in receives `port {daten, n}`;
  killing the sidecar gives `port {daten, null}` and, within 3 s, a new port; three kills inside 60 s
  give the pause and exactly one `[FEHLER]` line; `shutdown` of the tier leaves no sidecar process.
  (6) The sidecar inherits the `HF_*` variables — in Phase 4 these are `HF_HUB_DISABLE_TELEMETRY` and `HF_HOME`;
  `HF_HUB_DISABLE_IMPLICIT_TOKEN` joins with C5-06 (revision 7) —: a child interpreter started the same way reports
  `huggingface_hub.constants.HF_HUB_DISABLE_TELEMETRY is True`. (7) No listener of the robot tier or of
  the sidecar is bound to anything but `127.0.0.1` (the test connects through the machine's LAN address
  where the host has one and is refused). (8) Windows before C5-05: the sidecar cannot import
  (`daten.library` → `hub_sync` → `fcntl`); the supervisor then reports `port {daten, null, code:
  "sidecar_unavailable"}`, waits 30 s between tries instead of 2 s, and the gap is one
  `platform_skips.json` entry with `closes_by: C5-05`.
- **Failing test** `native/tests/test_sidecar_lifecycle.py::test_a_killed_sidecar_is_back_within_three_seconds`
  and `SRV/test/test_daten_http_server_native.py::test_no_header_is_refused_before_any_token_is_parsed`.
- **risk** high (a network listener of the server package; a new supervised child) · **lenses** correctness, delivery, regression

## C4-06 — The rosbridge subset and the MJPEG source inside the robot tier
- **Summary.** Write `native/engine/edubotics_robot/rosbridge.py` (Appendix 1 A5: `subscribe`,
  `unsubscribe`, `call_service`; per-client min/min merge; latched replay; every call awaited as a task
  with no pool bound and **no time limit — owner R14, an INTENTIONAL difference from the reference's
  5.0 s cut-off**; default filling; base64; NaN as `null`; both type spellings; every publishing op
  refused), `mjpeg.py` (`multipart/x-mixed-replace` passthrough of the newest JPEG; **`type=ros_compressed`
  serves the bus topic `<topic>/compressed`**, Appendix 4 B3 — React sends the bare topic; **revision 9, owner
  OD-CAM-5:** at most `max_fps` parts a second per stream, default 15, a URL `max_fps` of 1–30 overrides it and any
  other value falls back to 15; a part is the newest frame, never a queued older one and never re-encoded, sent when
  its arrival is at least `1/max_fps − T/2` after the last part of that stream, `T` the median of the stream's last
  30 inter-arrival times (`1/max_fps` before 5 are known), the first frame at once. The literal „at most one part
  per 66 ms" judders: 11.6 fps from a 30 fps camera and 9.4 fps from a 15 fps one, simulated; this rule gives 15.0
  (`DECISIONS-R1-OPEN.md` question 12). React sends no `max_fps`, so every view gets 15: the preview is a human's
  monitor, the recorder and the policy read the bus, and on a slow school PC the saved decode time belongs to the
  recording's encoder) and
  `internal_http.py` (aiohttp served from OUR exclusive socket on `127.0.0.1:0` —
  `edubotics_proc/net.py::listen_exclusive`, created here —, the internal secret header on every
  request; the port goes into the tier's `ready` event as `internal_port`). Write the transcript
  harness and the cases t01, t02 of Appendix 1 A7. **The reference is the amd64 image's rosbridge
  2.4.2 / web_video_server 2.1.1** (Appendix 1 A5, A6): the nine new rows 15–23 are RECORDED from it
  before they are asserted.
- **dependsOn** C4-05 · **externalGates** `PROOF-RUN`
- **layers** native-engine
- **files.may** `native/engine/edubotics_robot/rosbridge.py`, `mjpeg.py`, `internal_http.py`,
  `__main__.py` (the `ready` event's `internal_port`), `native/engine/edubotics_proc/net.py`,
  `native/tests/test_rosbridge_subset.py`, `native/tests/test_mjpeg_source.py`,
  `native/tests/test_exclusive_listener.py`, `native/tests/differential/rosbridge_transcript.py`,
  `native/tests/fixtures/rosbridge_reference/**`, `native/tests/characterisation/**`, `native/tests/js/**`
  (revision 8: the Node harnesses of acceptance 6 and 6b, beside `roslib_client.mjs`)
- **files.mustNot** `PKG/**`, `MGR/**`
- **testCommands** T-NATIVE (`tests/test_rosbridge_subset.py`), T-DIFF (rosbridge + t01, t02), and the
  roslib check `node native/tests/js/roslib_client.mjs` (the app's own `roslib` 1.4.1 from
  `MGR/node_modules` against the adapter: subscribe, call, unsubscribe)
- **acceptance** (1) All 23 rows of Appendix 1 A5; the differences from the reference are
  `INTENTIONAL` entries with their reason (Appendix 1 A7 lists them — revision 9: eight, A5's five plus the MJPEG
  source's three, `mjpeg_waits_for_first_frame`, `mjpeg_only_ros_compressed` and `mjpeg_max_fps`), row 15's naming owner R14 and its
  user-visible change.
  (2) `::test_a_six_second_call_answers_its_real_result` (the reference transcript holds the 5.0 s
  failure; the subset answers the handler's result at 6 s) and
  `::test_a_ninth_slow_call_does_not_delay_a_stop` (eight calls of 3 s in flight, a ninth call is
  answered within 100 ms). (3) `task_status_is_not_replayed`. (4) A client `publish` on
  `/leader/joint_trajectory` reaches no subscriber (asserted on the bus) and logs one WARNING. (5) A
  request without the internal secret is closed before the WebSocket upgrade. (6)
  `test_mjpeg_source.py::test_react_stream_url` (revision 8): the URLs are produced by running
  `MGR/src/utils/mjpegStream.js::videoStreamUrl` in Node (`native/tests/js/stream_urls.mjs`, never typed here) —
  `('/scene/image_raw', {quality: 70})`, `('/scene/image_raw/compressed', {quality: 70})` and
  `('/edubotics/calibration_preview')`, each with `&t=1-1` —; with frames published on `/scene/image_raw/compressed`
  the first two stream them byte for byte (revision 9: every part is a published frame, byte for byte; the frames
  are published at ≤ 15 a second here, so every one arrives); with frames published RELIABLE depth 1 on
  `/edubotics/calibration_preview/compressed` the third streams them, and a stream opened before the first frame
  waits for it; `topic=/scene/image_raw/compressed` typed by hand streams nothing; a percent-encoded topic is decoded
  once (kept for a hand-typed URL; React sends none since 2.41.9); any `type` but `ros_compressed` is 404.
  (6b) `test_mjpeg_source.py::test_the_react_reader_reads_it` (revision 8): the stream is parsed in Node by
  `MGR/src/utils/mjpegStream.js::createMjpegParser` with the boundary from the response's `Content-Type`
  (`boundaryFromContentType`) and yields every published frame byte for byte with 0 resyncs (published at ≤ 15 a second, revision 9);
  `::test_a_closed_client_frees_its_stream`: a client that closes its connection — also while the topic is silent and
  the handler waits for a first frame — leaves no stream task and no bus subscription after 1 s (aiohttp does not
  cancel a handler on a disconnect by default: the waiting loop watches the transport);
  `::test_four_streams_of_one_session`: four concurrent streams of one session all stream (no per-session cap below
  what one page holds: a cap that closes the oldest makes the reader reconnect it at once). (6c) `::test_the_rate_rule` (revision 9,
  OD-CAM-5): frames published at 30 a second with ±5 ms of jitter arrive at 15.0 ± 0.1 parts a second and never
  two parts closer than `1/15 − T/2`; at 15 a second every frame arrives; with `max_fps=30` every frame of a 30 a
  second topic arrives; `max_fps=0`, `31` or `x` behaves as 15; a part is always the newest frame at its sending
  time, never a queued older one. (7)
  `test_exclusive_listener.py`: `listen_exclusive` sets `SO_EXCLUSIVEADDRUSE` before `bind` and never `SO_REUSEADDR`
  on Windows (a recording socket in the unit test; on the Windows leg a second bind of the same port from the same
  account FAILS, also with `SO_REUSEADDR`); an AST fence over `native/engine` finds no `.bind(`, `create_server(`,
  `TCPSite(` or `start_server(` outside `net.py`. (8) t01 and t02 differ from the reference only by `INTENTIONAL`
  entries.
- **Failing test** `native/tests/test_rosbridge_subset.py::test_missing_service_answer_is_json_equal` (revision 7:
  not byte-equal — rosbridge 2.4.2 serialises with `ujson` 5.9.0, which escapes `/` as `\/`; the comparison is of
  the parsed value, keys in the order op, service, values, result, id) with the expected value CONFIRMED on real
  rosbridge:
  `{"op":"service_response","service":"/nope/service","values":"Service /nope/service does not exist","result":false,"id":"c1"}`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-07 — The station front: zones, sessions, static files, proxies
- **Summary.** Write `native/engine/edubotics_station/` front (`__main__.py`, `front.py`, `zones.py`,
  `session.py`, `ports.py`, `static.py`, `proxy.py`, `logging_redact.py`): Appendix 4 B2 and B3 for the
  LOCAL zone and the internal hops (the robot tier's port and the Daten sidecar's port, both reported
  on the control channel, both with the internal header). Revision 4 (F-11): the listener is our own
  exclusive socket on `127.0.0.1` only; the station REPORTS its bound port to its parent (`port`,
  then `ready`) and a stored port that cannot be bound is answered `bind_failed`, never left silently;
  `Host` must be exactly `127.0.0.1:<P>`; `PORT_BASE` / `PORT_SPAN` lie below 49152; `/__session`
  answers `no-referrer` and `no-store` and takes an encoded `next`. Static files are served from the
  build's `web-manifest.json` only (F-15). The lan zone's listener is NOT bound in this package (C7-03).
  **The engine's network trust (E2E-09, 2026-12-15) is in this package's scope and is built right after it as P17**
  (it touches the station's process start): every engine process that makes HTTPS calls calls
  `edubotics_proc/net_trust.py` first (`truststore`: the Windows certificate store, so a school's TLS-inspection
  certificate is trusted where Windows trusts it), and `edubotics_station/school_proxy.py` resolves the system proxy,
  PAC included, through WinHTTP, once per address the engine calls (the cloud API, the Hub and its storage, the Modal
  edge; Supabase is the page's alone), beside the station's start. The answer is the station's own
  `HTTPS_PROXY`/`NO_PROXY` (loopback always in `NO_PROXY`), which its children inherit; every aiohttp session that
  leaves the PC is handed its proxy (`cloud_client.proxy_for`), the station's hops never are, and none uses
  `trust_env`, which reads the account's netrc as well. The school-PC record's network row
  (session B) proves it on a real school network.
- **dependsOn** C4-06, C4-05c · **externalGates** `B-S12` (a second Windows account gets nothing —
  extended in the main file's §3.1 by "another account binds `0.0.0.0:P` and `[::]:P`, before and
  after the station"), `PROOF-RUN`
- **layers** native-engine
- **files.may** the eight files above, `native/tests/test_front_local_zone.py`,
  `native/tests/test_front_rebinding.py`, `native/tests/test_front_proxy.py`,
  `native/tests/test_front_no_token_in_logs.py`, `native/tests/test_stable_port.py`
- **files.mustNot** `MGR/nginx*.conf*` (they are the reference, read by the tests), `PKG/**`
- **testCommands** T-NATIVE (the five files), T-WIN
- **acceptance** (1) `Host: evil.example` and `Host: localhost:<P>` → connection closed, on every path
  (the cases of `RAS/tests/test_student_nginx_rebinding.py`, ported; only `127.0.0.1:<P>` is served). (2) No cookie → 401 on `/`, `/rosbridge`,
  `/video/stream`, `/daten-api/x`, `/api/system/status`; `/__session` with a used or wrong key → 403.
  (3) WebSocket upgrade with a foreign or absent `Origin` → 403 before the relay opens. (4) The four
  security headers on every response; the cache rules of B2. (5) A request whose path or `Referer`
  contains `/daten-api/` produces no log record that contains the token (35 request shapes, the
  T1-1 list of `datenNginx.test.js`). (6) `test_stable_port.py`: `stable_port(sid)` answers the same port on a second call; on an
  account's FIRST start (nothing stored) a taken port is skipped upwards and the result is stored;
  with a STORED port held by a foreign socket the station sends `bind_failed {port}`, binds nothing,
  stores nothing and serves nothing; only `rebind {new_port: true}` makes it take the next free port,
  store it and write one German Protokoll line; every port it can choose lies in `[1024, 49152)`.
  (7) The relay keeps a `/rosbridge` connection open across a robot-tier restart attempt only until
  the tier's socket closes, then closes the browser side with code 1012 so `rosConnectionManager`
  reconnects. (8) The station's first control events are `port {port}` and then `ready`, and the port
  it reports is the one its socket is bound to (`getsockname`). (9) `/__session`: the 303 carries
  `Referrer-Policy: no-referrer` and `Cache-Control: no-store`; `next` is percent-decoded once and
  must be a same-origin relative path (`//evil.example`, `http://evil.example/`, a backslash form and
  a missing `next` are 400). (10) `/daten-api/…` is relayed to the sidecar's reported port with the
  internal header and without the cookie; while no port is known the answer is 502
  `{"error":"sidecar_down"}`; a new `port` event moves the hop without a restart. (11) A path that is
  not in `web-manifest.json` is answered by the SPA fallback and never read from disk (`/../x`,
  `/static/..%2f..%2fsecret`). (12) The listener is created by `listen_exclusive` (C4-06's fence
  covers this package). (13) `test_front_proxy.py::test_video_stream_relay` (revision 8): `/video/stream` is relayed
  without buffering (a test source that sends one part and pauses 3 s: the client has that part within 100 ms); when
  the client closes, the hop to the robot tier closes within 1 s; when the robot tier stops or restarts, the client's
  response ends (EOF) within 1 s, so `useMjpegStream` reconnects — never a response that hangs.
- **Failing test** `native/tests/test_front_local_zone.py::test_every_path_needs_the_host_cookie`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-08a — The station's `/api/system`, the kit and user state, policy, and ownership of every child
- **Summary.** Write `native/engine/edubotics_station/system_api.py`, the keys of `settings.py` (the USER root's
  `settings.json`; C4-07 wrote the file's rules: `locked`, `read`, `store`, a damaged file is kept, one that cannot be
  read refuses the start; every writer goes through them), `kit_state.py` (the KIT root: `kit.json`, `owner.lock`, the channel rule and the
  kit-root trust check — Appendix 4 B6, owner R8), `native/engine/edubotics_proc/kit_calib.py` (owner
  R17, below), `policy.py` (`LanMode`, `UpdateMode`, the
  `DataRoot` template and its refusals), `supervisor.py`, `robot_env.py` (`FORWARDED`, `RETIRED`, and
  the values the station computes for a child: the three `HF_*` variables, `EDUBOTICS_CALIB_DIR` =
  this account's own calibration folder `<kit root>\calib\<sid>` (owner R17), `EDUBOTICS_DATA_ROOT`, `EDUBOTICS_SCENE_CAMERA_PROFILE` and
  `EDUBOTICS_WRIST_CAMERA` from the kit state), `protokoll.py` (the ring, `MARKERS`, the pumps of
  every child's `stdout` / `stderr` into ring and rotating log), `netcheck.py`, `texts_de.py`; record
  the contract fixture from the Pi agent (Appendix 4 B4).
  **The school's proxy (P17):** the supervisor calls `school_proxy.SCHOOL_PROXY.look_up()` before every start of the
  robot tier, waits in a worker thread for the event it answers with, at most 20 s (detection takes seconds, a script up
  to a minute; after that the tier starts with what is there), and only then copies the environment it hands the tier:
  a copy made while the variables change can fail. The event does not wait for the proxy's own answers. The System
  page's status shows the German lines of the last look-up („Proxy der Schule wird verwendet: …", what is to be done)
  until the next one.
  **The supervisor owns every child** (Appendix 4 B1): the capture process for the whole app session;
  the arm link and the robot tier as a PAIR per „Umgebung starten" (one fresh pre-connected pipe, the
  arm link first, the station's own copies closed — seam §1); the start order arm link → robot tier →
  on its `ready` the capture `bridge_start`, sent again after every robot-tier respawn; the stop order
  robot tier → capture `bridge_stop` → arm link; the robot-tier respawn after 2.0 s (R13 of
  Appendix 1) with the pair rule and the back-off, also after its exit 5 (its internal port is gone and it
  ended itself: `internal_http.InternalServer._watch`); ONE kill-on-close Job Object for its children;
  `<user root>\run\station.lock` (pid, creation time, image path), which this package WRITES at
  start and removes at exit, so that the next HOST can find and end a station that survived a killed
  host (C4-12 owns that: one owner, one test — the station never ends another process); EOF on the
  host's control channel = an orderly stop of everything. **The budget chain is four named constants
  of `supervisor.py`, held in order by `native/tests/test_stop_budget.py`** (created here): the
  node's finalize 30 s (`recording_shutdown.SHUTDOWN_FINALIZE_WAIT_S`, imported, never copied) <
  `ROBOT_TIER_STOP_BUDGET_S` = 40 s (then the tier is killed; revision 7: from C5-04 on it is DERIVED,
  `SHUTDOWN_FINALIZE_WAIT_S + REST_GLIDE_BUDGET_S + 5`, where `REST_GLIDE_BUDGET_S` is the planner's longest rest
  route at `_MANUAL_HOME_PEAK_RAD_S` plus the arrival verify — a V1 leg lasts `max(3 s, Δq·15/8 / 1.0 rad/s)`, about
  5.9 s, two or three legs via HOME — so a finalize of 30 s plus the glide is never killed mid-glide; it stays
  < 120 s) < `STATION_STOP_BUDGET_S` = 120 s (the
  station's whole orderly stop: tier, capture bridge, arm link) < `STATION_PARENT_GONE_BUDGET_S` =
  130 s (after EOF from the host the station must be gone; 10 s over its own stop). `session_end` =
  no glide, a 4 s finalize budget, no torque change. The arm link and the capture process are started through two
  small adapters that this package gives FAKE implementations for tests; the real ones arrive with
  C4-09 and C4-10.
  **One calibration folder per Windows account (owner R17, 2026-11-29; Appendix 4 B6 has the whole
  rule).** `edubotics_proc/kit_calib.py` (stdlib and `ctypes` only; a small seam for the three things
  it asks the file system — owner SID, DACL, reparse point — with a POSIX twin for tests) holds:
  the two SDDL constants `KIT_ROOT_SDDL` and `KIT_CALIB_SDDL` and `apply_installer_acl(kit_root)`
  (also as `python -I -m edubotics_proc.kit_calib --apply-installer-acl <kit root>`, which the
  per-machine installer runs elevated, C7-01; this package's tests call it on a temp root);
  `ensure_own_folder(kit_root)` — creates `calib\<sid>\` for the running account with its owner set
  explicitly to the token's USER SID, re-judges it, repairs its own folder's loosened ACL, and falls
  back to `<sid>.2` … `<sid>.9` when the name is held by a folder it does not own; and
  `folder_verdict(path)` — `ok`, or the reason a folder is not trusted: `name`, `reparse`,
  `owner_unreadable`, `owner_mismatch`, `dacl` (any ACE that grants a right to create, write, delete
  or change permissions or the owner to a SID other than the folder's owner, Administrators or SYSTEM;
  the inherit-only CREATOR OWNER entry is the one generic entry it accepts; a NULL DACL or an ACE
  type it does not know is `dacl` too). **The station creates the folder at the account's first
  „Umgebung starten" that holds the kit** — not at app start, and never the host — and hands it to
  the robot tier as `EDUBOTICS_CALIB_DIR`; when no own folder can be had it refuses the start with
  `KIT_CALIB_FOLDER_BLOCKED_DE`. In the per-user install the same code runs under
  `%LOCALAPPDATA%\EduBoticsStation\kit\`. Which arm check the kit then USES is C4-11's.
  **`hardware_ready` and `arms_identified`** are defined as in Appendix 4 B4 (owner R6: a follower
  that is found, provisioned and compatible, and the kit lock held — never a leader); in this package
  they come from the fake adapter's verdict.
- **dependsOn** C4-07 · **externalGates** `PROOF-RUN` and `SCHOOL-PC` (owner R17: the two-account ACL probe on the Windows leg; the school's account types)
- **layers** native-engine
- **files.may** the files above, `native/tests/tools/record_system_contract.py`,
  `native/tests/fixtures/system_api_contract.json`, `native/tests/system_contract_intentional.py`,
  `native/tests/test_system_api_contract.py`, `native/tests/test_station_lifecycle.py`,
  `native/tests/test_supervisor.py`, `native/tests/test_session_end.py`,
  `native/tests/test_kit_state.py`, `native/tests/test_robot_env.py`, `native/tests/test_policy.py`,
  `native/tests/test_stop_budget.py`, `native/engine/edubotics_proc/kit_calib.py`,
  `native/tests/test_kit_calib_folders.py`, `native/tests/test_kit_acl_two_accounts.py`,
  `native/ci/prepare_windows_leg.ps1` (the two-account probe only),
  `native/tests/test_texts_de.py`, `.github/scripts/german_detail_lint.py` (one scope),
  `RAS/tests/test_scene_profile_value_table.py`
- **files.mustNot** `RAS/pi_agent/**` (read only), `MGR/**`, `PKG/**`
- **testCommands** T-NATIVE (the eleven test files), T-WIN (the two-account probe), T-DEPSFREE (`-p "test_scene_profile_value_table.py"`),
  `python .github/scripts/german_detail_lint.py`
- **acceptance** (1) Key-set and type equality with the fixture for every route of B4, differences
  only in `system_contract_intentional.py`. (2) Nothing but `POST /environment/start` starts a robot
  tier; the station writes `station.lock` (pid, creation time, image path) before it binds its port
  and removes it at an orderly exit, and it never ends another process (ending a stale station is
  the HOST's, C4-12); `test_stop_budget.py` holds the four budgets in order. (3) **`test_hardware_ready_needs_no_leader`**:
  with the verdict `follower='ok', leader='absent'` (`leader_absent`) `hardware_ready` is true and
  `arms_identified` is `{follower: <label>, leader: null, both: false}`; a follower that is not
  provisioned, `app_too_old`, or a kit lock held by another account make it false, each with its
  German sentence; `environment/start` while it is false → 409 with that `message`; while a start is
  in flight → 503 within the bounded wait (the Pi's `_LIFECYCLE_LOCK_WAIT_S` rule), never a blocked
  request. (4) `test_robot_env.py`: every `EDUBOTICS_*` name the server package reads is in
  `FORWARDED` or `RETIRED`; `RETIRED` names the compose-only keys with the reason — revision 7:
  `EDUBOTICS_RECORD_RULE` (2.41.6, read through `record_rule.ENV_VAR`, so the scan resolves the constant) is RETIRED
  with the reason „the native app records `grid` only" (owner OQ-C3 = no; revision 7, owner answers 2026-12-06), and
  `EDUBOTICS_REQUIRE_ACTIVATION` is RETIRED by name (owner Q-C6; read only by arm-container files, so the package
  scan alone would never force it): `::test_the_activation_rollback_is_retired_and_ignored` — set to `0` in the
  station's environment, it is absent from the robot tier's and one log line names it; the `HF_*`
  variables, the calibration directory and the data root are in the environment of the robot tier,
  the sidecar and the capture process, and no module under `native/engine/edubotics_robot` assigns
  one of them. (5) Three robot-tier exits inside 60 s stop the respawn and put a German `[FEHLER]` line
  into the Protokoll. (6) `test_station_lifecycle.py`: the start and stop orders above;
  **`test_capture_follows_a_respawned_robot_tier`** (the second `bridge_start` carries the NEW ingest
  port and preamble); the arm link and the robot tier are restarted as a pair with a new pipe, and
  after the station closed its copies a fake peer's death is seen by the survivor within 1 s.
  (7) `test_kit_state.py`: the kit root is `%ProgramData%\EduBoticsStation\kit` when the app runs from
  under `%ProgramFiles%` and `%LOCALAPPDATA%\EduBoticsStation\kit` otherwise (both injected); a machine
  kit root that is a reparse point, or whose owner is neither Administrators nor SYSTEM, is refused in
  German and never created; **`test_a_second_account_sees_the_kit_s_arm_check`** (two user roots, one
  kit root, two accounts through the security seam: the second account's station reads the first
  one's `kit.json`, hands ITS OWN folder `calib\<sid B>` to its robot tier, and — with C4-11's
  selection — that folder then holds a marked copy of the first account's arm check, attributed to
  the first account); **`test_a_second_account_is_told_who_holds_the_kit`**
  (`owner.lock` held → `KIT_IN_USE_DE` naming the account, `hardware_ready` false, `/status` still
  answers). (7b) **`test_kit_calib_folders.py`** (owner R17; every platform, through the seam):
  `ensure_own_folder` creates `calib\<sid>\` only at the first `environment/start`, owned by the
  account; a folder of that name owned by another account is `owner_mismatch`, is never read or
  written, and the station uses `<sid>.2`; with `.2` … `.9` taken too the start answers 409
  `KIT_CALIB_FOLDER_BLOCKED_DE`; each verdict of `folder_verdict` has a case (a non-SID name, a
  reparse point, an unreadable owner, an owner that is not the name's SID, an ACE granting Users
  write, a NULL DACL); an own folder with a loosened ACL is repaired and then `ok`; a folder whose
  owner SID resolves to no name is `ok`. **`test_kit_acl_two_accounts.py`** (the Windows leg; it
  reads the JSON `prepare_windows_leg.ps1` wrote as administrator: a temp kit root with
  `apply_installer_acl`, two local standard users A and B, each action tried as that user): A creates
  its folder and an arm check in it; B reads A's file; B can NOT create a file in A's folder, nor
  overwrite, rename or delete A's file or folder, nor create a file directly in `calib\`, nor change
  the DACL or the owner of A's folder, nor delete or rename `kit\` or `calib\`; B CAN create its own
  folder; both folders read back with their creator as owner and `folder_verdict` `ok`; after A
  grants Users write on its own folder the verdict is `dacl`. Skipped off the Windows leg with one
  `platform_skips.json` entry; `SCHOOL-PC` repeats it with the school's account types.
  (8) `test_policy.py`: a `DataRoot` without `%USERNAME%` or `%USERSID%`, on a network share,
  on a volume that is not NTFS (the volume query is injected), or under one of the WSL product's
  folders is refused in German at start; the WebView profile path ignores `DataRoot`; an install under
  `%ProgramFiles%` reads `update_mode: "managed"` even with the key absent; no code path opens the
  policy key for writing (AST). (9) `test_supervisor.py`: every child is started through
  `spawn_child`; on the Windows leg killing the station ends its children within 2 s (the Job); a host
  channel that reaches EOF makes the station stop its children in the stop order and exit within the
  budget, and a fake robot tier that holds a recording open receives `shutdown` and is given its 40 s.
  (10) `test_session_end.py`: `shutdown {reason: session_end}` sends the tier `session_end {budget_s:
  4}`, calls nothing on the fake arm link and exits within 6 s. (Revision 7: the mechanism is the HOST's — only it
  owns a window; the station and the tier are windowless and get neither `CTRL_LOGOFF_EVENT` (Microsoft: „received
  only by services") nor `WM_QUERYENDSESSION`. The host holds the logoff in its `WM_QUERYENDSESSION` /
  `SessionEnding` handler with `ShutdownBlockReasonCreate`, at most 5 s, while the station sends `session_end`;
  whether the children survive that window is a Windows-leg measurement — a real logoff during a recording ends
  with a finalized dataset or with the crash marker at the next start, both accepted.) (11) The Protokoll ring holds marker
  lines only, the log files everything; a line that names a `/daten-api/` or `/pair/` path reaches
  neither. (12) `POST /scan-arms` while the robot tier is up → 409 `SCAN_WHILE_RUNNING_DE`; `force`
  keeps the Pi's meaning. (13) `POST /factory-reset` is refused from a lan session (`local_only`),
  and in the local zone deletes the user root's `datasets`, `hf`, `run`, `settings.json` and the kit
  state, and answers no `setup_code`.
- **Failing tests** `native/tests/test_system_api_contract.py::test_status_keys_and_types` and
  `::test_hardware_ready_needs_no_leader`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-08b — React: station mode (RC-1 … RC-6)
- **Summary.** The six named React changes of Appendix 4 B5, rows RC-1 to RC-6 as revision 4 completed
  them (F-15: the startup-gate ROUTER, the marker retry, the System page's `pi`-only texts, the
  leaderless arm pill of owner R6), and nothing else.
- **dependsOn** C4-08a · **externalGates** —
- **layers** 6
- **files.may** exactly the files named in RC-1 … RC-6 and their test files
- **files.mustNot** every other file under `MGR/src`; `MGR/nginx*`; `MGR/Dockerfile*`
- **testCommands** T-REACT, T-ESLINT
- **acceptance** (1) With marker `{"pi":false,"station":"windows"}` on a loopback page: the System tab
  is in the nav, the System page renders without a login, `piAuth` stays `off`, `robotIsRemote()` is
  false, `rsControlBase` answers `/api/system`. (2) With `{"pi":true,"station":"windows"}` or on a
  non-loopback host: today's Pi behaviour, byte for byte (the existing Pi tests are untouched and
  green). (3) Without a marker on a loopback page: today's Windows behaviour (existing tests green).
  (4) The teacher web build's snapshot tests are unchanged. (5) `SystemPage` snapshot for
  `host_kind: 'pi'` equals today's. (6) **Station marker, loopback page, robot tier down: no
  full-screen gate** — the System tab is reachable and „Umgebung starten" clickable
  (`stationWording.test.jsx`; red today: `StartupGateRouter` routes on `piMode`, so a station page gets
  `StartupGateImpl`, CONFIRMED). (7) A marker fetch that times out on `http://127.0.0.1:5173/` retries
  and never selects `http://localhost:8769`; a 404 there resolves at once as today. (8) For
  `host_kind: 'windows'` the page shows neither the „Etikett am Gerät" card, nor the `dialout` /
  `video` help, nor the „Einrichtungscode" sentence. (9) With `arms_identified.leader` null and
  `hardware_ready` true the pill reads „Follower erkannt, kein Leader" with its line, and „Umgebung
  starten" is enabled.
- **Failing test** `MGR/src/utils/__tests__/piMode.station.test.js::a station marker on a loopback page shows the System tab and starts no robot login`.
  Red today: `fetchPiMarker` returns a boolean and the nav filter is `piMode || !n.piOnly` (CONFIRMED).
- **risk** high (RC-1 changes how Pi mode is decided and RC-3 the login gate) · **lenses** correctness, delivery, regression

## C4-09 — The arm bridge: the arm link in place of the arm container
- **Summary.** Write `native/engine/edubotics_robot/arm_bridge/` against spec B's seam contract as its
  revision 4 states it (SPEC-B §8.2–§8.11; the terms used below are `scratch/fold-seam.md`'s, status
  FINAL; `edubotics_armlink.client.ArmLinkClient`).
  - `link_iface.py` (the interface the bridge uses, frozen here), `link_adapter.py` (the ONLY module
    that imports `edubotics_armlink`), `fake_link.py` (an in-process fake of the interface).
  - **Hosting.** The bridge is one runtime node of its own, `edubotics_arm_bridge`, created by
    `bootstrap` BEFORE the node file's `main()` runs (so its rail subscription exists first, R9d) and
    registered with `edubotics_runtime.cospin.register(node, with_node='physical_ai_server')`: when
    `main()` adds the server node to its `MultiThreadedExecutor(num_threads=8)`, the runtime adds the
    bridge node to the SAME executor. Callback groups: `hb` (MutuallyExclusive: the heartbeat timer
    alone), `rail` (MutuallyExclusive: the rail subscription alone, so messages reach the link in
    publish order), `svc` (Reentrant: torque, home, activate), `tick` (MutuallyExclusive: the 20 Hz
    mode watch and the 1 Hz state re-publishes).
  - `heartbeat.py` — **SPEC-B §8.5, exactly.** A timer of period `HB_PERIOD_S = 0.05` (20 Hz) in
    `hb`. Its callback reads the server node's `_sensor_alive_mono` (the node found through
    `edubotics_runtime.context.find_node('physical_ai_server')`), computes `sensor_age_s =
    time.monotonic() − _sensor_alive_mono` and calls `client.heartbeat(sensor_age_s)` only when it is
    below `HB_SENSOR_FRESH_S = 0.25`. No server node yet, a `None` stamp or an older one: it sends
    NOTHING. One tick sends at most one heartbeat (a late tick never sends the missed ones). Never
    from another group, never from a thread that is not an executor worker.
    `signal_status.INGEST_ALIVE_S` (1.0 s) is NOT this bound. `client.heartbeat()` itself never
    blocks and never raises (SPEC-B §8.9: one latest-wins slot, a writer thread owns the pipe); it
    answers `True` (handed over) or `False` (the arm link is gone). The adapter adds NO drop layer of
    its own and only counts the `False` answers.
  - `state.py` — `on_follower` runs on the client's reader thread and only maps, builds and
    publishes (the runtime's `publish` is a non-blocking enqueue): `t = clock.map(arrival_mono_ns /
    1e9, board_us / 1e6)` with ONE unchanged `capture_timeline.ClockMap` instance (SPEC-B §8.7).
    **It is replaced by a fresh instance exactly by spec B's rule (seam §2):** (a) a sample whose
    `boot_id` (random per board boot, in every `FollowerSample`) differs from the previous sample's,
    (b) a sample whose `board_us` is lower than the previous sample's, (c) `on_link_state` reporting
    the follower leave `ok` and return. The arm link delivers `on_event(boot)` before the first sample
    of a new `boot_id`; the bridge does not key the reset on the event. **A read in which a servo did
    not answer never arrives** (seam §3: a sample with a non-zero `missed_mask` is not delivered as
    `on_follower`, so no frozen angle reaches the engine; the recorder simply sees a follower gap); the
    bridge reads the arm link's count (`Health.partial_samples`, `client.stats()['partial_samples']`)
    and puts it into the station's `/status.arm.partial_samples` and, when it rose, into one English
    log line per 10 s. It publishes `/joint_states` (names `joint1 … joint5, RL_joint`,
    position, velocity, `load_frac` as effort) with `header.stamp = t`: seconds of the ENGINE's
    `time.monotonic()`, not wall time. (The only reader of that stamp in the server package is
    `Communicator`; React's `jointStateInterpolator.js` absorbs any constant offset — both CONFIRMED.)
  - `rail.py` — the bridge's subscriber of `/leader/joint_trajectory` (group `rail`; RELIABLE, VOLATILE, depth 10, like
    the driver's `traj_qos`; until C5-01 moves the V1's leader source to `/leader/action`, `Communicator.init_subscribers`
    also subscribes this topic through the V1 config's `leader:/leader/joint_trajectory` — revision 7). Outside inference
    every message is handed over UNCHANGED as one `traj(joint_names, points, mode='replace',
    purpose='program')` with `joint_names` as published and `points = [(sec + nanosec·1e-9,
    positions), …]`: no clamp, no fill, no reorder, no time shift, no validation — acceptance,
    filling from the measured pose, clamping and the board mapping are the arm link's (§8.6). Revision 10 (owner N4):
    C6-01b registers this rail's publisher with `trajectory_builder.register_rail` so that a move is ONE message and
    „Stopp" sends `stop('path')`; until then each message arrives as today's chunks (with the fleet's F2 once it is on
    `main`).
    Inference: **decided by the bridge's own state, not by `on_inference` read when a message arrives**
    (revision 7): a message that arrives while the bridge is not in its setpoint state and `on_inference` is true
    switches the board to `mode('setpoint')` (the run's first message); every message that arrives while the bridge
    is in its setpoint state is ONE setpoint (which never blocks, §8.9) — or, once `on_inference` is false and
    before the watch tick's `mode('hold')`, is DROPPED silently (a last tick message delivered after
    `_end_inference`; as a `traj` it would be refused `bad_mode` with a spurious notice, or executed after HOLD); a
    message while neither holds is a `traj` (above).
    **Revision 6 (owner MD1, 2026-12-02; research §1.7):** a 2-point message — the V1's cloud tick
    publishes `[row_e @ 0, row_{e+1} @ 1/fps]` when the next row is queued (C5-07) — becomes
    `setpoint(q_rad = p₀, v_ff = (p₁ − p₀)/span_s, span_s = t₁ − t₀)` (rad, rad/s and s in follower order;
    spec B's client converts to ticks, ticks/s and µs) with `tᵢ = sec + nanosec·1e-9` as
    `tensor_array2joint_msgs` encodes them (integer nanoseconds), and the board interpolates the row forward from
    its arrival stamp (SPEC-B §8.3, appendix protocol §5.4); a 1-point message becomes `setpoint(q_rad = p₀)`, a
    rest frame (the tick had no next row, and today's one-point message is exactly this). **Revision 7 (spec B
    revision 7, seam item S1; SPEC-B §8.3 / B13, CONFIRMED in its text):** the bridge judges NO slope and NO span
    and does not clamp `q`: it hands every row to `setpoint()` unchanged. Spec B's arm link clamps `q` and its
    successor exactly like today's driver (`feetech_arm_node.py::_write_targets`: `JOINT_LIMITS_RAD`, then
    `rad_to_command_tick`), and a slope the board's R1–R4 would refuse — beyond V_j, a span outside 5–100 ms (a model
    recorded below 10 fps: the recorder allows 1–60), an extrapolation that would leave `W_j` — goes out as a
    rest frame at the clamped `q`, counted `sp_slope_dropped`: a row is never dropped, only its interpolation (that is
    today's one-point behaviour, Q10). (Revision 6 had the bridge refuse such a slope before the board with
    „nothing is sent": every row of a model recorded below 10 fps would have been lost, and the bridge would have
    copied spec B's V_j table, which MD8's teachers' limit can tighten at run time.) **S4:** when
    `client.stats()['sp_slope_dropped']` rose, one English log line per 10 s names the count, like
    `partial_samples`. A displayed `setpoint_refused` (117; after revision 7 only a corrupt frame, rate-limited
    1/s by the board) during a run goes through the one sentence path at most once per 5 s; the run goes on (the
    board keeps its previous frame). **A malformed inference message (seam item S2; spec B's O-V2 = OQ-C5, answered
    „yes" — revision 7, owner answers 2026-12-06):** more than two points, two points whose first is not at 0, or a
    non-increasing time step sends nothing and ends the run once through the same one-shot as `setpoint_lost`
    (below) — the one `_end_inference` — with `CLOUD_BAD_ACTION_DE`; no producer emits one, it is a malformed chunk,
    which Rule §2 already ends. A one-point message stays a rest frame. **`q` and `v_ff` are built
    BY NAME (F-18):** `setpoint` takes the six values in the follower
    order `joint1 … joint5, RL_joint`, so the bridge maps `positions` through the message's own
    `joint_names`; a message that does not name exactly those six joints, or carries a non-finite
    value, sends nothing and ends the run through the same one-shot as `setpoint_lost` (below) with
    `CLOUD_BAD_ACTION_DE` („Die Cloud-Inferenz wurde beendet, weil eine Aktion nicht zu diesem Roboter
    passt. Bitte starte die Inferenz neu.") — never a positional guess. The board STAYS in `setpoint`
    for the whole run: SETPOINT has no stream watchdog
    (SPEC-B §8.10) — while heartbeats arrive it holds the last goal through any gap, so
    Cloud-Inferenz's empty-queue holds of up to 15 s (`stall_end_s`) need nothing from the bridge.
    `on_inference` turning false calls `mode('hold')` at the next 20 Hz watch tick. There is no idle
    timer and no mode dance. One bridge-internal lock serialises the two mode changes and the
    setpoints; it is held only around link calls, is no node lock and takes none.
    **A `setpoint_lost` latch ENDS the cloud run** (decided by the conductor on SPEC-B §8.10's open
    point and confirmed by the owner on 2026-11-25, `SPEC-DECISIONS.md` M18; the board latched
    because heartbeats stopped for 1.0 s, so the engine was blind): the
    event, and likewise `armlink_gone` (code 69) during a run, makes the bridge create ONE one-shot
    timer on the server node WITHOUT a callback group — the default group, so the end is serialised
    with the cloud tick and `/task/command` (R1, R2) — whose callback calls the node's one idempotent
    teardown `_end_inference(texts_de.CLOUD_ARM_LINK_LOST_DE, end_reason='robot_error')` and cancels
    itself. `CLOUD_ARM_LINK_LOST_DE` is C's own sentence: „Die Cloud-Inferenz wurde beendet, weil die
    Verbindung zum Roboterarm länger als eine Sekunde unterbrochen war. Der Arm hält seine Stellung.
    Bitte drücke auf der Startseite „Roboter aktivieren“ und starte dann die Inferenz neu." (corrected on
    2026-12-25: a run that is started before that ends at its first action,
    `D-20261225-an-interrupted-motion-is-over`). Nothing continues silently: after the latch the bridge sends no
    setpoint and no `mode`, and it NEVER calls `clear_latch` on its own. The event also sets the
    activation state to `failed` with spec B's sentence for the latch, exactly as a lost board does:
    the latch is cleared only inside a new `/edubotics/activate` (and C5-02's `leader-enable`), i.e.
    by a student's press. A cloud start before that meets the board's `latched` refusal at its first
    `mode('setpoint')`, and the bridge ends that run the same way with the refusal's `sentence_de`.
    **Every other latch the board sets during a run ends it the same way** (spec B's revision 4,
    final: a latch set in SETPOINT — `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`,
    `bus_fault`, `stop_key` — puts the board into HOLD in that cycle and refuses every later setpoint
    `latched`): the same one-shot, the same `_end_inference(…, end_reason='robot_error')`, with spec
    B's sentence for THAT code in place of `CLOUD_ARM_LINK_LOST_DE`. A run never goes on feeding
    setpoints to a board that refuses them. **Confirmed by the owner on 2026-11-29 (`SPEC-DECISIONS.md`
    R18):** every latch the board sets during a cloud run — `setpoint_lost`, `collision`,
    `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `stop_key`, `idle_torque_off` —
    ends it at once through the one `_end_inference` with the latch's German sentence; the student
    activates again. **A board restart during a run ends it the same way** (revision 8, `VERIFY-BC-2026-12-07.md`
    finding 10 — R18: `RESTART_HOLD` is a latch the board sets during the run, and the board that restarted holds in
    HOLD and refuses every later setpoint with rule 5; confirmed by the owner on 2026-12-07): the `boot` event (a new
    `boot_id`) or a `restart_hold` latch seen while `_cloud_run` is open triggers the same one-shot
    `_end_inference(texts_de.ARM_BOARD_RESTARTED_DE, end_reason='robot_error')`.
    **Revision 9 (spec B §8.12).** Every TRAJ the bridge sends — the activation home, the sync glide, the manual
    home glide, a Roboter-Studio rail message — goes through the arm link's rail and so through the board client's
    motion epoch: a later STOP, TORQUE_OFF, MODE or JUMP from any producer ends a rail message in flight
    `superseded`, which has no code and no sentence and is never shown; a message that ends early for any other
    reason is `traj_aborted` (126, spec B's sentence, displayed). `arm_spec_missing` (74) and `schema_mismatch`
    reach `/status` as link verdicts with spec B's sentences.
    A rail message has no reply channel, so a refusal is handled by its code: `torque_off` → one
    English log line at most every 5 s (the driver's rate), nothing shown; `empty_trajectory` →
    nothing; `non_finite`, `unknown_joints`, `time_range`, `bus_fault`, `latched`, `bad_mode` → one
    entry on the latched `/edubotics/arm_events` and the code's `sentence_de` as a `/task/status`
    notice, at most one per code per 5 s. The same holds for the refusals spec B's revision 4 added:
    `link_stale` (a rail message before the session's first heartbeat or 1.0 s after the last) and
    `traj_too_large` (a rail message over 1 MiB of IPC payload: refused before it is sent, the running
    trajectory continues).
  - `torque.py` (`/v1/set_torque` + the legacy alias: `True` → `energise()`, `False` →
    `torque_off()`; the answer's `message` is the result's `sentence_de`), `home.py` (`/v1/home` +
    `/edubotics/home_arm`; Appendix 2 T13; the glide it plans is sent as `traj(…, purpose='home')`),
    `tower_state.py` (T14), `activation.py` (`/edubotics/activate`, `/edubotics/activation_state`,
    the profile statement T6; in this package the sequence is `home` only, and nothing starts it but
    the student's press: the `EDUBOTICS_REQUIRE_ACTIVATION=0` rollback does not exist in the native
    app, owner Q-C6. **A kit without a leader is an ordinary kit (owner R6):** the arm link's verdict
    `follower='ok', leader='absent'` (`leader_absent`) is no error, activation ends `active` after
    `home`, and `has_leader` — in the station's `/roboter-studio/status` and `/status.arm.leader` —
    is that verdict, kept current by `leader_ok` / `leader_lost`), `events.py` (`on_event`, `on_link_state`, `on_teleop_state`: every code spec B
    marks as displayed reaches the page with spec B's `sentence_de`, unchanged, through ONE generic
    path — a `/task/status` notice, the latched `/edubotics/arm_events`, and for link and leader
    verdicts the arm rows of the station's `/status`; the bridge holds no per-code table and no
    sentence for a code of spec B. Two things are the bridge's own: the link verdict
    `leader='absent'` is shown as a state WITHOUT a sentence (owner R6: a kit without a leader is
    not a fault; acceptance 10), and the non-displayed event `boot` sets the activation state to
    `failed` with C's own `ARM_BOARD_RESTARTED_DE`, acceptance 9). **Revision 9:** only a `boot` that arrives AFTER
    the bridge's first follower sample is a restart; a `boot` before it — the first session's, which spec B's client
    now delivers too (review AL-12), made from HELLO_ACK with `board_us` 0 when the board's own frame was lost — is
    the bridge ATTACHING to a board: it shows nothing and fails no activation (else every app start would say „…
    neu gestartet").
  **The boot energise and its retry (F-18; seam §9).** The bridge energises by itself — motionless,
  the board seeds `Goal = Present` — once at robot-tier start, from its first `tick` after the executor
  spins, and once more each time the board's probe heals (`kernel_state` leaves `PROVISION_FAULT` or
  `BUS_SILENT` into `LIMP`) until the student's first activation. A refusal follows the driver's rule:
  the retryable codes `read`, `read_after_energise`, `not_probed` and `busy` are tried
  `BOOT_ENERGISE_ATTEMPTS` = 3 times `BOOT_ENERGISE_RETRY_S` = 1.0 s apart (the driver's
  `BOOT_TORQUE_ON_ATTEMPTS` / `…_RETRY_S`); the physical codes `edge` and `wrongway` are shown at once
  and never retried (their sentence asks to move the joint); `provision_fault` (with its sub-code's
  sentence) and `bad_mode` wait for the probe. A refusal that stands is shown where the student looks:
  the follower row of the System page (`/status.arm.follower`) and the activation state's `reason`,
  with spec B's sentence unchanged; **`/edubotics/activate` is refused with that sentence until an
  energise has succeeded** (it tries one itself first). After an `idle_torque_off` latch the bridge
  does NOT energise by itself: the student's activation does. **Revision 7:** the three tries are spread across
  `tick` callbacks (the next try at the first tick ≥ 1.0 s later), never slept inside one tick: a sleep there
  would hold the 20 Hz mode watch for up to about 9 s (3 × the 2.0 s request bound + 2 × 1.0 s);
  `thread_budget.py` lists the `tick` group (one link request, ≤ 2.0 s) beside the heartbeat, setpoint, rail and
  service entries. `/status.arm.partial_samples` is `client.stats()['partial_samples']` (cumulative), never
  `Health.partial_samples` (a per-frame difference).
  **The arm link's process and pipe are the station's (seam §1).** The station creates one
  pre-connected duplex pipe, starts the arm link first (`python -I -m edubotics_armlink --ipc-handle
  <int> …`), then the robot tier with the other end (its number in the tier's `argv`:
  `ArmLinkClient.from_handle(<int>)`), and closes its own copies; there is no pipe name and no authkey.
  **`bootstrap` calls `connect()` when it creates the bridge, BEFORE it imports the node file**: the
  arm link waits `IPC_HELLO_WAIT_S` = 120 s for the FIRST `I_HELLO`, counted from its own start
  (spec B's final value; a frame once begun has 2 s), and the node's imports (torch, LeRobot) can
  take tens of seconds on a slow school PC. An arm link that exits with code 4 (no first hello in
  time, or a begun frame not completed) is a failed start of the PAIR: the station restarts both with
  the supervisor's back-off and one German line; `connect(timeout_s=5.0)` bounds only the tier's own
  wait for the answer.
  One client per arm-link process. `native/engine/edubotics_station/arm_fallback.py` is the station's
  OWN short-lived client (`ArmLinkClient.from_connection`, a NEW arm-link process each time), used
  only while no robot tier holds the arm: for discovery — `connect`, the link verdict,
  `firmware_info`, `shutdown` — and for owner R7's end with a dead or hung tier — the station first
  ends the running arm-link process (it holds both COM ports), then: `connect`, ONE follower sample,
  `feetech_geometry.limp_fall_direction` on it, and, after the page's answer, `torque_off()`,
  `shutdown()` (the flow around it is C5-04's).
- **Thread budget (SPEC-B §8.5: the heartbeat group must never be starved for 0.95 s).** The main
  executor keeps the node's 8 workers. No worker is reserved and the heartbeat has no priority: a
  heartbeat that flowed while every other worker is stuck would prove nothing. The budget is fenced
  instead:
  (a) `native/engine/edubotics_robot/thread_budget.py` holds ONE table: every callback group of the
  robot tier (C4-05's lane snapshot plus the bridge's four) with its kind, `worst_block_s` and the
  reason; and a list of SCENARIOS, the sets of callbacks that can legitimately block at the same
  time under the node's mode arbitration, each with two browser clients — „program start"
  (`/workflow/start` in the default group across `_set_follower_torque(True)`, about 5.2 s; the
  torque service in `svc`; two `/get_registered_hf_user` waits of 8 s in `_hf_cb_group`),
  „recording" (a record tick across the 1 s discard, a `/task/command`, the rail callback, two HF
  waits), „manual" (a jog drive, the hand-guide exit waiting for `_manual_lock`, the rail callback,
  the torque service, two HF waits). The bridge's own entries follow SPEC-B §8.9: the `hb` callback
  never waits (`heartbeat()` returns in microseconds), a setpoint never waits, and a request method
  (`traj`, `energise`, `mode`, `stop`, …) waits at most `REQUEST_TIMEOUT_S` = 2.0 s — the
  `worst_block_s` of the `rail` callback and of each `svc` callback's link call.
  `test_heartbeat_budget.py::test_the_table_is_complete_and_no_scenario_takes_more_than_six_workers`
  fails when a group of the snapshot is missing from the table, when a group with `worst_block_s ≥
  0.2` is in no scenario, or when a scenario blocks more than 6 of the 8 workers.
  (b) `::test_no_scenario_starves_the_heartbeat` runs every scenario on the real runtime — each
  member a callback in its real kind of group sleeping its `worst_block_s` (capped at 6 s), all
  started together — with the bridge's heartbeat against the fake link: the largest gap between two
  heartbeats is at most 0.5 s (about half of spec B's bound; the measured maximum is recorded per CI
  leg). `::test_a_saturated_executor_sends_no_heartbeat` blocks all 8 workers for 1.5 s and asserts
  the OPPOSITE: no heartbeat during the block (the proof is honest) and exactly one within 0.1 s
  after it (no burst).
  (c) `::test_no_gil_hold_reaches_the_bound`: a probe thread (sleep 10 ms, record the overshoot) runs
  beside each named CPU-heavy operation executed for real — the tower guard's `dense_leg` over the
  800-leg set, one arm-check solve on the synthetic kit, `_ik_precheck` and `json.loads` on a
  256 KiB program, the rosbridge encoding of one 1280 × 960 base64 frame — and its largest overshoot
  is below 0.3 s on the Linux and macOS legs; on `windows-2025` it is recorded, and the slow
  laptop's number is `SCHOOL-PC`'s (no bar is invented for it).
  In the product the heartbeat callback measures its own lateness: a gap above 0.5 s writes ONE
  English WARN line with `executor.busy_workers()`.
- **dependsOn** C4-0R (acceptance 3 reads its fixture), C4-05, C4-08a · **externalGates** `B-ARMLINK-API` (spec B's B14 merged: dev IPC),
  `B-SOFTBOARD` (B08), `OWNER-SIGNOFF-BOOT` (PLAN §2.4 "Boot", "Energise": given in principle, signed
  after the rig run), `RIG-V1-HAT` (real proof), `B-S13` (CH343 without admin, no reset on open; main file §3.1 —
  revision 7 adds it here, where §3.1 already placed it). The frozen protocol (`B-PROTOCOL-FREEZE`, B18) is
  needed before C7-01, not before this package.
- **layers** native-engine, 3 (arm bring-up)
- **files.may** `native/engine/edubotics_robot/arm_bridge/**`, `native/engine/edubotics_robot/bootstrap.py`,
  `thread_budget.py`, `texts_de.py`, `native/engine/edubotics_station/armlink_adapter.py`,
  `arm_fallback.py`, `supervisor.py`, `system_api.py` (the arm rows of `/status`, `hardware_ready` /
  `arms_identified` from the real verdict, `POST /scan-arms` and `/roboter-studio/status` only),
  `native/tests/test_arm_fallback.py`, `native/tests/test_clock_jump.py`,
  `native/tests/test_arm_bridge_*.py`, `native/tests/test_heartbeat_budget.py`,
  `native/tests/test_activation_bridge.py`, `native/tests/test_tower_state_bridge.py`,
  `native/tests/test_no_devboard_import.py`
- **files.mustNot** `RAS/docker/open_manipulator/*.py` (imported as libraries, not edited), `PKG/**`,
  `native/armlink/**`, `native/protocol/**`, `native/firmware/**`, `native/devboard/**` (spec B's),
  `native/tests/fixtures/rail_messages_v1.json` (C4-0R's; read only)
- **testCommands** T-NATIVE (`tests/test_arm_bridge_*.py tests/test_heartbeat_budget.py tests/test_activation_bridge.py tests/test_tower_state_bridge.py tests/test_no_devboard_import.py`),
  T-DEPSFREE (`-p "test_feetech_*.py"`, `-p "test_tower_state_topic.py"`, `-p "test_activation_agent.py"`,
  `-p "test_native_armlink_*.py"`)
- **acceptance** (1) `test_activation_bridge.py::test_nothing_is_sent_before_activate`: before
  `/edubotics/activate` the link sees `connect`, heartbeats and the boot
  energise and nothing else — and `::test_no_setting_starts_a_motion_at_start`: that holds for every
  key of `settings.json`, of `kit.json` and of the policy, and for every `EDUBOTICS_*` name
  (`EDUBOTICS_REQUIRE_ACTIVATION=0` among them), each varied in turn; `connect` is seen BEFORE the
  node module is imported (an import hook
  records the order: the 120 s the arm link waits for the first hello must never depend on the
  node's imports); `energise()` is sent from the bridge's first `tick` after the executor
  spins (a heartbeat already flows), never from `bootstrap`.
  **`test_activation_bridge.py::test_a_refused_boot_energise_retries_three_times_and_is_shown`**: a
  fake link that answers `read` three times sees exactly three calls 1.0 s apart and then none until
  the probe heals; `/status.arm.follower.message` and the activation state's `reason` carry spec B's
  sentence; `/edubotics/activate` is refused with it; `edge` and `wrongway` are called ONCE and shown
  at once; a healed probe (`kernel_state` → `LIMP`) triggers exactly one more energise; after an
  `idle_torque_off` latch no energise is sent until `/edubotics/activate`. (2) Under `tower_v1` both home-glide
  decisions judge the reading AFTER the energise's pull-in (2.41.0's fix, commit `f891703f`, R-3: `run_home` calls
  `self._reading_after_pull_in(current)` before both decisions; `home.py` calls
  `feetech_arm_node.FeetechArmNode._reading_after_pull_in` UNBOUND with an adapter whose `_read_positions_once()`
  is one arm-link read — the method uses nothing else of `self`, so nothing is re-implemented):
  `test_arm_bridge_home.py::test_the_tower_judges_the_reading_after_the_pull_in` — the claw 30 ticks below its
  window and pulled in over 0.2 s by the fake link is judged `clear`, never `unjudgeable`; 450 ticks out is judged at
  once. A home glide the floor or
  tower decision refuses calls no link method, leaves torque on and answers the driver's German
  sentence unchanged. (3) For EVERY entry of `native/tests/fixtures/rail_messages_v1.json` published
  on the rail outside inference, the fake link records exactly one `traj` whose `joint_names` equal
  the entry's and whose points equal `(sec + nanosec·1e-9, positions)` of the entry: nothing added,
  dropped or reordered. (4) During inference each message is exactly one `setpoint`
  (`test_arm_bridge_rail.py::test_one_point_is_one_setpoint`: a 1-point message → `setpoint(p₀)`, a rest frame);
  revision 6: `::test_two_points_are_one_setpoint_with_its_slope` — a 2-point message `[p₀ @ 0, p₁ @ 1/30 s]`
  yields ONE setpoint with `q_rad = p₀`, `v_ff = (p₁ − p₀)/span_s` and `span_s` = the two points' time difference as
  `tensor_array2joint_msgs` encodes `1/fps` (integer nanoseconds; the cloud tick never goes through
  `_trajectory_publisher`), by name, and against spec B's soft board with the real client the written goals follow
  `q + v_ff·min(age, span)`; revision 7 (seam S1): `::test_a_model_at_5_fps_still_moves_the_arm` — 2-point
  messages 200 ms apart reach the soft board as rest frames at `p₀` (the goal follows the rows, `sp_slope_dropped`
  rises, the bridge itself called `setpoint` with the slope unchanged); `::test_a_joint_beyond_its_limit_is_clamped`
  — one joint 0.01 rad beyond its limit: the other five follow, that joint's goal is its limit tick;
  `::test_a_late_tick_message_after_the_end_is_dropped` — a message delivered after `_end_inference` and before the
  watch tick's `mode('hold')` reaches the link as nothing (no `setpoint`, no `traj`);
  `::test_a_malformed_inference_message_ends_the_run_once` (OQ-C5) — three points, a first point at
  0.01 s among two, and two points with `t₁ ≤ t₀` each send nothing and end the run once with
  `CLOUD_BAD_ACTION_DE`; a 15 s gap
  between two messages produces, against spec B's soft board with heartbeats flowing, no
  `setpoint_lost` event, unchanged goal registers during the gap, and NO `mode` call between the
  run's `mode('setpoint')` and its closing `mode('hold')`. (4b) With a cloud run open (a node whose
  `_cloud_run` is set and `on_inference` is true), a `setpoint_lost` event from the link — and,
  separately, `armlink_gone` — ends the run within 1 s: `_end_inference` ran exactly once, inside a
  default-group callback of the server node, with `CLOUD_ARM_LINK_LOST_DE` and `end_reason=
  'robot_error'`; `/task/status` READY carries the sentence; the link saw no `clear_latch`, no
  `setpoint` and no `mode` after the event; a second event ends nothing (idempotent); the
  activation state is `failed`. The same case, parametrised over the events `stop_key`,
  `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault`, `collision`, `idle_torque_off`
  (owner R18's list) and a soft-board reset with a fresh `boot_id` (`restart_hold`; revision 8, finding 10), ends the
  run once with spec B's sentence for that code — the reset with `ARM_BOARD_RESTARTED_DE`
  (`test_arm_bridge_rail.py::test_any_latch_in_setpoint_ends_the_cloud_run_once`).
  A cloud start while the latch stands ends at once with the board's
  `latched` sentence and sends no setpoint; a following `/edubotics/activate` sends `clear_latch` for
  the set latches before its home glide, and a cloud run after it works. (4c)
  Killing the arm-link process: `heartbeat()` answers `False`, the bridge calls no further link
  method, `/status` shows spec B's sentence for `armlink_gone`, and the station restarts the arm
  link and the robot tier as a pair (a new arm-link process needs a new pipe pair and a new client,
  seam §1), with the supervisor's back-off. (4d) **`test_arm_bridge_rail.py::test_a_setpoint_is_built_by_name`**:
  a one-point message whose `joint_names` are in another order gives the setpoint in follower order;
  a message naming five joints, a seventh name or an OMX name sends no setpoint and ends the run once
  with `CLOUD_BAD_ACTION_DE`. (5) A refused `energise()` answers `success
  False` with the result's `sentence_de`, byte for byte, and `_last_torque_reason()` carries it.
  (6) `test_arm_bridge_heartbeat.py`, the fake link recording thread and time: no heartbeat before
  the server node exists, none while `_sensor_alive_mono` is `None` or 0.25 s old or older, 20 ± 2
  per second otherwise, each from an executor worker, each carrying `sensor_age_s`; and an AST check
  that `PhysicalAIServer._sensor_loop` still assigns `self._sensor_alive_mono` before `spin_once`
  (the private name this bridge reads). (7) `/joint_states` stamps are the mapped engine-monotonic
  time: non-decreasing, never later than `time.monotonic()` at publish; the `ClockMap` is replaced on
  a changed `boot_id`, on a `board_us` that went back and on the follower leaving `ok` and returning —
  one case each — and on nothing else (a `boot` EVENT alone replaces nothing). A link that withholds
  samples (the arm link never delivers one with a non-zero `missed_mask`) shows as a gap, and the
  count it reports reaches `/status.arm.partial_samples`. (8) `/edubotics/tower_state` is never re-judged
  while the follower sample's mode says a trajectory executes. (9) `on_link_state` reporting the
  board lost or `armlink_gone`, or any latch in STATE's `latch_mask` other than `COLLISION` —
  `link_lost`, `teleop_lost`, `setpoint_lost`, `tracking_stop`, `runaway`, `servo_torque_lost`,
  **`restart_hold`** (a board that restarted and adopted a held arm, seam §2), **`stop_key`** (the
  HAT's BOOT key was pressed: stop and hold, owner R4) and **`idle_torque_off`** (five minutes
  without a heartbeat: the board switched torque off, owner R5) — sets the activation state to
  `failed` with the code's sentence and requires a new activate, which is the only place (with
  C5-02's `leader-enable`) that calls `clear_latch` — with exactly the keys of the latches that are
  set, out of spec B's ten (`collision`, `link_lost`, `teleop_lost`, `setpoint_lost`,
  `tracking_stop`, `runaway`, `servo_torque_lost`, `restart_hold`, `stop_key`, `idle_torque_off`),
  never `collision`, which is C5-03's; `bus_fault` has no key and clears itself. A `clear_latch`
  refused `stop_key_held` (the key is still pressed) fails that activation with spec B's sentence
  and nothing moves. **The event `boot` is not displayed and has no sentence of spec B's**: a board
  that restarted while the app runs (revision 9: a `boot` AFTER the bridge's first follower sample; one before it is
  an attach and changes nothing, `test_arm_bridge_events.py::test_boot_before_the_first_sample_is_an_attach`) sets
  the activation state to `failed` with C's OWN
  `texts_de.ARM_BOARD_RESTARTED_DE` („Die Steuerplatine des Roboterarms wurde neu gestartet. Bitte
  aktiviere den Roboter erneut."); when that boot adopted a held arm, the `restart_hold` latch that
  follows replaces the reason with spec B's sentence
  (`test_arm_bridge_events.py::test_boot_alone_shows_only_our_sentence`). (10) `test_arm_bridge_events.py` iterates EVERY code of
  `edubotics_boardproto.codes` that spec B marks as displayed, the `fp_code` sub-codes 200–219
  included (218 `torque_limit_ram` among them): the sentence the page receives equals
  `texts_de.sentence(code, **params)` byte for byte on each surface (notice, `/edubotics/arm_events`,
  the `/status` arm rows), and none of the codes spec B marks as NOT displayed (`empty_trajectory`,
  `traj_done`, `stop_done`, `probe_result`, `boot`, `leader_ok`, `ipc_overflow`, the probe sub-code
  `ok`) reaches a surface. ONE exception, owner R6: `leader_absent` as a LINK VERDICT
  (`on_link_state(leader='absent')`) is a state, not a fault — the leader row reads `{state:
  "absent", code: "leader_absent", message: ""}` and no notice is published; as the ANSWER of
  `teleop_prepare()`, `teleop_on()` or `leader-enable` it is shown with spec B's sentence like any
  refusal. (11) `app_too_old` →
  `hardware_ready: false` with the code's sentence; `firmware_too_old` → the update offer of C7-02;
  nothing ever downgrades. (12) `test_no_devboard_import.py`: no module under `native/engine`,
  `native/capture`, `native/host`, `native/sandbox` imports `edubotics_devboard` or `native/bench`
  outside `native/tests`. (13) One end-to-end test runs the bridge against spec B's soft board
  (`edubotics_devboard.softboard`) on the Linux and macOS legs. (14) The three budget tests above.
  (15) **A kit without a leader (owner R6):**
  `test_activation_bridge.py::test_a_kit_without_a_leader_activates_to_home` — with `leader='absent'`
  the activation runs `home` and ends `active`; `/status.arm.leader` reads `{state: "absent", code:
  "leader_absent", message: ""}`, `hardware_ready` is true and `/roboter-studio/status.has_leader` is
  false; a later `leader_ok` flips `has_leader` to true without a restart. (16)
  `test_arm_fallback.py`: the station's short-lived client gets its own arm-link process and pipe
  pair, never shares one with a robot tier (starting it while a tier holds the arm is refused in
  code), reads one sample and answers `limp_fall_direction`'s `forward` / `back` / `unknown`, calls
  `torque_off()` only on the explicit second call, and always ends with `shutdown()`. (17)
  `test_clock_jump.py` (this package's half): the monotonic clock jumps 60 s between two heartbeat
  ticks → exactly ONE heartbeat is sent for the late tick, none for the missed ones, and the latch the
  board reports afterwards makes the activation state `failed`.
- **Failing tests** `native/tests/test_arm_bridge_home.py::test_a_refused_glide_calls_no_link_method_and_keeps_torque`
  (input: joints from `RAS/tests/fixtures/v1_limp_starts_b.json` that the driver's check refuses),
  `native/tests/test_arm_bridge_heartbeat.py::test_no_heartbeat_once_the_sensor_stamp_is_a_quarter_second_old`,
  and `native/tests/test_arm_bridge_rail.py::test_a_setpoint_lost_latch_ends_the_cloud_run_once_in_german`
  (input: the fake link raises the event `setpoint_lost` 0.2 s into an open cloud run; asserts
  acceptance 4b; red until the bridge exists — and a bridge that only logs the event, or that clears
  the latch and goes on, fails it).
- **Default / alternative.** Default: spec B's client is SPEC-B §8.2–§8.11 as its revision 4 states
  them (the seam terms of `scratch/fold-seam.md`, FINAL, 2026-11-28). If a method changes before B18,
  only `link_adapter.py` changes; `link_iface.py` is this package's. Nothing of this package waits
  for an answer of spec B (main file §12.2). The node's `_end_inference` is a private name this bridge calls: an
  AST check in `test_arm_bridge_rail.py` holds its signature (`reason_de`, `end_reason`, `publish`).
- **risk** high · **lenses** correctness, delivery, regression

## C4-10 — The capture process (the whole app session) and its ingest
- **Summary.** Write `native/capture/edubotics_capture/` (`__main__.py`, `ops.py` — the control
  channel's `scan`, `preview_start/stop`, `probe`, `bridge_start`, `bridge_stop` —, `previews.py`,
  `bridge.py`) and `native/engine/edubotics_robot/capture_ingest.py::NativeCameraIngest`
  (Appendix 2 T4). Add the `CONNECT_PREAMBLE` constant to `camera_bridge._ConnectMixin._connect`.
  Replace C4-08a's fake capture adapter by the real one. What revision 4 fixed (F-2, Appendix 4 B1.2):
  (a) **The capture process has its own site directory with the FULL `opencv-python`**
  (`requirements-capture.win.lock`: the WSL GUI's `opencv-python` and `numpy` pins at the cut, today
  `5.0.0.93` / `2.4.6`). `opencv-python-headless` is built with `-DWITH_MSMF=OFF` and
  `win_camera.open_scene_capture` opens `cv2.CAP_MSMF`, so revision 3's default (one headless OpenCV
  for every process) could not capture one frame. The engine keeps the headless wheel; no process
  imports both.
  (b) **It lives for the whole app session**, because scan, preview and the tower probe run before
  „Umgebung starten" and a camera opens for one process only. Its BRIDGE runs between `bridge_start
  {ingest_port, preamble, roles, profile}` — sent by the station AFTER the robot tier's `ready`, and
  again after every robot-tier respawn — and `bridge_stop`. Previews stop before a probe and before
  the bridge claims a device; a probe restarts the previews it stopped.
  (c) **The probe is release 2.41.2's, passed through** (Appendix 2 T3): the station answers
  `probe_scene_camera`'s returned reason unchanged and puts its `log` line into the Protokoll.
  (c2) **Revision 7 — what 2.41.6 added and what today's code already does.** `camera_bridge.py` imports
  `capture_clock` (2.41.6: `from . import capture_clock, constants, scene_split, win_camera`): every wire
  `capture_ns` is `capture_clock.capture_clock_ns()` — the high-resolution counter plus ONE epoch offset taken at the
  module's import, stamped right after `cap.read()` in `_CaptureWorker.run`, `_SceneCaptureWorker.run` and `._note`
  (`tests/test_capture_clock.py::TheStampSites`) — never `time.time_ns()`. It lives in the capture site beside
  `camera_bridge` (`edubotics_sources.py` lists it); a capture-process restart takes a new offset, which the
  recorder's `ClockMap` absorbs like any source restart. Today `_CaptureWorker.run` already REOPENS a camera after
  `_MAX_READ_FAILURES` (10) failed reads and retries a failed open every 2 s, and `_SceneCaptureWorker` reopens by its
  verifier's back-off; what no worker survives is a `cap.read()` that HANGS (IDEA-C3's item 3 is narrowed to that).
  The phone camera is retired (Appendix 3): the capture process never starts `phone_camera.py` or
  `_ExternalSenderWorker`, and the ingest drops camera id 2. `bridge_start` refuses an `ingest_port` outside
  1–65535 (`CameraBridge.__init__` turns a falsy port into 5557 silently). The bridge's own `log` lines
  (`SCENE_STREAMING_DE`, `_SCENE_FAULT_DE`, `OLDER_IMAGE_DE`) reach the Protokoll ring like the probe line (today
  `gui_app.py` passes `log=self._log`). The scene-camera profile reaches the process in the `bridge_start` payload
  (per bridge), never as an environment variable (Appendix 2 T5 is corrected to say so).
  (d) An `ImportError` of `cv2` (a Windows N edition without the Media Feature Pack) is caught: the
  process stays up, reports `state {ok: false, code: "media_feature_pack"}`, and the station shows
  `CAPTURE_NO_MEDIA_DE` („Auf diesem PC können keine Kameras geöffnet werden: Windows fehlt das
  „Media Feature Pack“. Bitte die IT bitten, es zu installieren.") in `/status.capture` and as the
  503 of the camera routes; simulator and cloud pages keep working. The IT sheet names it (C7-03).
- **dependsOn** C4-08a · **externalGates** `B-S16` (now a CONFIRMATION, not a decision: Media
  Foundation is in the full wheel on a standard-user Windows 11), `PROOF-RUN`, `O5` (wrist camera
  hardware; the software path does not wait; revision 11: the Innomaker U20CAM 720p on the owner's mount), `SCHOOL-PC` (a real tower camera streams on the capture
  site's OpenCV; the N-edition sentence)
- **layers** native-capture, native-engine, 2 (one constant in the old GUI's bridge)
- **files.may** `native/capture/edubotics_capture/**`, `native/engine/edubotics_robot/capture_ingest.py`,
  `__main__.py` (the `ready` event's `ingest_port`), `native/engine/edubotics_station/capture_adapter.py`,
  `system_api.py` (the camera routes and `POST /scene-camera-profile`), `texts_de.py`,
  `RAS/gui/app/camera_bridge.py` (the preamble only),
  `native/tests/test_capture_*.py`, `native/tests/test_system_scene_profile.py`,
  `RAS/tests/test_scene_capture_owner_guard.py` (scan root),
  `native/tests/test_station_lifecycle.py` (ONLY the case
  `test_capture_follows_a_respawned_robot_tier`, re-pointed from C4-08a's fake to the real process),
  `native/packaging/stage_base.ps1` (the capture site directory; the workflow is not edited)
- **files.mustNot** `RAS/gui/app/scene_split.py`, `RAS/docker/open_manipulator/scene_split.py`,
  `RAS/docker/open_manipulator/camera_ingest_node.py`, `RAS/gui/app/win_camera.py`; any copy of a probe
  sentence anywhere under `native/`
- **testCommands** T-NATIVE (`tests/test_capture_*.py tests/test_system_scene_profile.py`), T-DEPSFREE
  (`-p "test_camera_*.py"`, `-p "test_scene_*.py"`), T-WIN
- **acceptance** (1) With `CONNECT_PREAMBLE == b''` the old bridge sends byte-identical streams
  (`test_camera_bridge_d21.py` unchanged and green). (2) The ingest publishes nothing for a connection
  without the preamble, binds only `127.0.0.1` through `listen_exclusive` (it never runs the base
  class's `SO_REUSEADDR` line, `camera_ingest_node.py::CameraIngestNode._serve_forever`'s
  `setsockopt(SOL_SOCKET, SO_REUSEADDR, 1)` — CONFIRMED there, my finding N11),
  and its port is the `ingest_port` of the tier's `ready` event. (3) Under `tower_v1` an id-1 frame
  that is not 640 × 480 is dropped (G7b) and ids 16/17 appear on their topics. (4)
  `test_system_scene_profile.py::test_every_probe_reason_reaches_the_page_unchanged` (Appendix 2 T3:
  every reason, the two with a rate, a probe that raises); a refusal stores `legacy`; the report line
  is in the Protokoll ring; ticking the box while the robot tier is up is refused 409 („Bitte zuerst
  die Umgebung stoppen.") because the bridge holds the camera; unticking is stored for the next start.
  (5) `test_capture_handover.py`, with fake devices that fail a second open: a preview is stopped
  before the probe opens its device and started again afterwards; every preview is stopped before the
  bridge opens a device; no device is ever open twice. (6) Killing the capture process makes the
  station restart it and, while the robot tier is up, send `bridge_start` again; the recorder sees a
  source stop, not a crash. (7) `test_station_lifecycle.py::test_capture_follows_a_respawned_robot_tier`
  now with the real process: after a robot-tier respawn the bridge connects to the NEW ingest port
  with the NEW preamble. (8) `test_capture_sites.py`, on the Windows leg, run with the staged
  interpreter and each site: in the capture site `cv2.videoio_registry.isBackendBuiltIn(cv2.CAP_MSMF)` is true and in the
  engine's false (measured 2026-12-24: `getBackends()`, this text's question before, contains it in both) and `cv2.__version__` is the lock's, and `RAS/tests/test_capture_clock.py`, `test_win_camera.py`,
  `test_scene_capture_worker.py` and `test_camera_bridge*.py` pass there (revision 7); each site directory holds
  exactly one
  distribution that provides `cv2` (`importlib.metadata`), `opencv-python` there,
  `opencv-python-headless` in the engine's; `tests/test_scene_split.py`, `test_camera_bridge*.py` and
  `test_scene_capture_worker.py` are green in the capture site. (9) With `cv2` made unimportable the
  process stays up and every camera route answers 503 with `CAPTURE_NO_MEDIA_DE`.
- **Decided, no alternative left.** Two OpenCV providers in two site directories. If `B-S16`'s
  confirmation fails on the runner or on `SCHOOL-PC`, that is a finding for the owner; `win_camera`'s
  existing `EDUBOTICS_CAMERA_BACKEND=dshow` (forwarded to the capture process) stays the diagnostic
  rollback it is today, never a silent fallback. C4-08a's `robot_env.py` does the forwarding (`CAPTURE_VARIABLES`, to that process
  alone), and `test_robot_env.py` scans `native/capture/**` as well: a variable read there joins one of its tables.
- **Failing tests** `native/tests/test_capture_ingest.py::test_a_connection_without_the_preamble_publishes_nothing`
  and `native/tests/test_capture_handover.py::test_the_previews_stop_before_the_bridge_claims_a_device`.
- **risk** high · **lenses** correctness, delivery, regression

- **As built (2026-12-24), where it differs; the reasons are in `docs/changelog/2026-12-24-native-capture.md` and the rules in
  `.claude/rules/native-capture.md`.** The preamble is never sent: both ends prove that they know it (a hook `greet` in
  `_ConnectMixin`, `None` for the old GUI, instead of `CONNECT_PREAMBLE`). The preview's pictures come over an inherited pipe.
  `getBackends()` proves nothing. C4-10b: `mf_devices.py` lies in the capture package; a camera is its link AND its time of
  arrival, `kit.json`'s entry has both and how sure it is (`arrived`, `sure`); the only camera of its model is found again in
  any socket, two of one model only by proof, and are asked for otherwise, also when both links are there again; no role is
  changed while the environment runs; `CAPTURE_JPEG_QUALITY` is 95, because C5-00 landed first; the first picture's wait is
  10 s and two failed reads; an open's bound is 120 s.

## C4-10b — Capture fidelity on OpenCV: cameras by device link, a time-based reopen, the camera's own JPEG with a frame check, read split from derivation, the ingest fixes (revision 10)
- **Why (owner N1, 2026-12-11; reviewer A's MA-1, MA-3, MA-4, mi-1, mi-2, mi-3, mi-6 and the delegated OD-CAM-3 (b),
  OD-CAM-4, OD-CAM-7, `VERIFY-DATA-A-cameras.md`; the earlier design `CAMERA-DESIGN-2026-12-07.md` §4.2 with A's
  corrections).** C4-10 carries today's capture code into the capture process unchanged, so the wrist camera would
  ride the uncontrolled path: an OpenCV index as its identity (a replug can bring the OTHER camera back in its role,
  MA-1), a reopen only after 10 failed reads of up to 10 s each (≈ 100 s, MA-4), three JPEG generations and no
  integrity check (mi-3). This package makes the capture faithful while it stays on OpenCV MSMF (OD-CAM-3's rung (b));
  the raw Media Foundation reader is C4-10c.
- **Summary.** Every new behaviour is switched on by the capture process's arguments; with the WSL GUI's arguments
  (the defaults) `camera_bridge.py` and `win_camera.py` behave byte for byte as today, and their tests stay unedited.
  (0) **The seam (fix round, M2).** Every capture worker gets its frames from a SOURCE: `CameraBridge(…,
  open_source=None)` hands each worker `open_source(device, role) -> Source`, where `Source.read()` returns `(ok, jpeg,
  bgr)` (exactly one of the two set when `ok`), `Source.mode` is `win_camera.SceneMode` (the format read back, size,
  rate, passthrough) and `Source.release()` closes it. `open_source=None` is today's OpenCV path through
  `win_camera.open_capture` / `open_scene_capture`, byte for byte (the WSL GUI's default). The capture process passes
  `backend.open_source(name)` from new `native/capture/edubotics_capture/backend.py`, whose `opencv` implementation
  is items (a) and (c) below and opens only through `win_camera`'s functions (it sets no capture property itself;
  guard G10's scan root covers `native/capture/edubotics_capture`); `bridge.py` has the ONE call site,
  `open_source=backend.open_source(CAPTURE_BACKEND)` with `CAPTURE_BACKEND` `opencv`. Items (b) and (d)–(f) live in
  the workers, so they hold for every source, C4-10c's reader included; every acceptance below drives the bridge
  through a fake `open_source`.
  (a) **Identity by device link (MA-1).** New `RAS/gui/app/mf_devices.py` (ctypes, stdlib only; Windows; a fake list
  for the tests elsewhere) enumerates with `MFEnumDeviceSources(MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_GUID)` — the
  exact list whose positions OpenCV's MSMF index means (`DeviceList::read`, read by the camera design) — and returns
  each device's symbolic link and friendly name. A role is bound to a symbolic link, never to an index: before every
  open the worker enumerates, maps its link to the index, opens, and enumerates again; a list that changed in between
  means close and retry. A lost camera is never reopened by index: its worker reports `lost` with
  `CAPTURE_LOST_DE` and polls the enumeration once a second for ITS link. `kit.json`'s `camera_roles` and
  `/cameras/scan`'s `path` carry the link (Appendix 4's camera row, C4-08a); the System page shows the scan's `name`,
  which becomes „<friendly name> (<USB location>)" — the USB location from the existing PnP details, matched by the
  link's instance path — so React does not change. **When a link does not come back (fix round, M3).** A webcam
  without a USB serial number takes its instance path — and so its link — from the PORT, so replugged into another
  port it returns under a NEW link. The kit state keeps, per role, the link AND the camera's VID, PID (read from the
  link, `vid_xxxx&pid_xxxx`) and friendly name. When a role's link has been absent for `LINK_REBIND_S` 2.0 s and
  devices appear that no role holds, the role is rebound ONLY when exactly one of them matches its stored VID, PID
  and friendly name; the station then stores the new link and writes one Protokoll line, `CAPTURE_REBOUND_DE`. With
  no match the worker keeps polling (`lost`); with two or more (two identical webcams replugged) nothing is opened
  in that role and `CAPTURE_REASSIGN_DE` asks the student to assign the roles again on the System page. So a camera
  is never shown in another camera's role.
  (b) **A time-based reopen (MA-4).** Beside `_MAX_READ_FAILURES` (10 failed reads), a worker whose reads delivered no
  accepted frame for `SILENCE_REOPEN_S` = 3.0 s closes the device and reopens it by its link. The 3 s clock starts
  only after a source's FIRST accepted frame; until then the first-frame wait is `FIRST_FRAME_WAIT_S` 10 s for every
  camera (the tower verifier's value: Media Foundation starts a stream at its first read, release 2.41.2). The silence is judged when
  a read returns, and one MSMF read of a silent camera can still block up to OpenCV's 10 s (`reader->Wait(10000)`), so
  the worst case is ≈ 10 s plus the reopen, never ≈ 100 s; a read that never returns is the station's restart of the
  capture process (Appendix 4 B1.2). The tower's `CaptureVerifier` keeps its own retries.
  (c) **The camera's own JPEG, checked (OD-CAM-3 (b), mi-3).** Every camera opens with `CAP_PROP_CONVERT_RGB` 0 first
  and its format is read back (today only the tower does, `win_camera._scene_mode`; under `gui/app` `win_camera.py`
  stays the only module that sets a capture property, guard G10). MJPG at the recorded size (640 × 480 for every role
  but the tower) → the camera's own bytes are sent (passthrough). MJPG at another size → decode,
  `crop_to_target_aspect`, resize, re-encode. Not MJPG → `CAP_PROP_CONVERT_RGB` 1, the decoded frame, re-encode, and
  `CAPTURE_UNCOMPRESSED_DE` in `/status.capture` and the Protokoll; whether such a camera may RECORD is S-CAM-1's call
  (reviewer A's HC-1), until then it records with the warning. Every frame that is sent — passthrough or re-encoded —
  first passes `scene_split.jpeg_complete` and the SOF size check (both pure, ≈ 1 µs); a refused frame is dropped and
  counted in the camera's state (`dropped`), never sent. **The re-encode quality is a parameter here, 80 for now:**
  `CameraBridge` takes `jpeg_quality` (default `constants.CAMERA_JPEG_QUALITY`, 80, so the WSL GUI is unchanged) and
  the capture process passes its own constant `CAPTURE_JPEG_QUALITY`, 80 in this package. OD-CAM-7 ties q95 to the
  record profile — q95 only together with CRF ≤ 23 (reviewer A: +1.1 dB after CRF 21 at 2.1× the bytes per frame,
  +0.04 dB at CRF 30) — so C5-00 sets it to 95 in the commit that brings CRF 21, and the tower's outside frame then
  names the Pi's derivation, `profile_id(95)` = `8b7f72cb250c` (D58 judges the profile NAME, so no resume is refused
  by the changed id).
  (d) **Read split from derivation.** A camera's read thread only reads, stamps and checks; the tower's half-decode and
  any re-encode run on a worker that takes the newest item of a one-slot mailbox, so a slow derivation drops frames
  visibly (counted, `fps` falls) instead of letting MSMF's 3-deep queue overflow and flush silently.
  (e) **The wire stamp stays.** `capture_clock.capture_clock_ns()` right after the read, on the read thread, unchanged
  (reviewer A's p7: the MF sample time would make 2.4–15 % of slots choose differently from inference). The MF sample
  time (`CAP_PROP_POS_MSEC`) is logged once a second as a diagnostic (HC-2), never sent.
  (f) **Too dark (OD-CAM-4, the part OpenCV allows).** Once a second the newest frame of each recorded camera is decoded
  at one eighth in grey (`IMREAD_REDUCED_GRAYSCALE_8`); a mean below `DARK_LUMA` for 3 s in a row sets `dark: true` and
  shows `CAPTURE_TOO_DARK_DE` once; 3 s above clears it. `DARK_LUMA` is 40 of 255, an ASSUMPTION until HC-8 (S-CAM-9)
  sets it by this rule: the highest mean luma at which HC-8 saw the far-edge tags lost or the frame rate below 29 fps
  (auto-exposure priority 1, the OpenCV path), rounded up to the next multiple of 5. `dark` is carried in the
  capture process's own per-camera `state` on its control channel (C4-10), for every camera id 0 and 1 included,
  and reaches `/status.capture` and the Protokoll; it is NOT a key of the tower's state message (`STATE_KEYS` live in
  `scene_split.py`, which this package does not touch), and the Aufnahme page shows nothing new here (no React
  change; a banner is a later RC row). OpenCV exposes neither the auto-exposure priority nor the power-line frequency (reviewer A, PROVEN), so the
  constant frame rate and the 50 Hz anti-flicker come with C4-10c's reader; until then the Aufnahme page's amber
  slow-camera banner stays as it is.
  (g) **The ingest (mi-1, mi-2).** `NativeCameraIngest._client_handler` (C4-10) sets no idle timeout on a camera
  connection (TCP keepalive instead): today's `conn.settimeout(5.0)` loses the first frame after 6 s of silence and
  breaks the pipe on the second (reviewer A's p4), and a tower's first frame may take `FIRST_FRAME_WAIT_S` 10 s. It
  checks EVERY image payload before it publishes — `jpeg_complete` and the SOF size the id expects (ids 0 and 1:
  640 × 480; id 16: 1920 × 1080; id 17 is the JSON state, judged as today) — and drops a refused one through
  `_drop_frame`'s rate-limited warning. It carries both fixes itself, whether or not the fleet's 2.41.10 fix of
  `camera_ingest_node.py` has reached `main`.
  (h) `win_camera.open_capture`'s comment on `CAP_PROP_BUFFERSIZE` 1 is corrected: MSMF ignores it (mi-6).
  **German sentences** (held in the capture package like the probe sentences; the station passes them through, T3's
  rule), `{role}` being „Turm-Kamera", „Handgelenk-Kamera" or „Szenen-Kamera": `CAPTURE_ABSENT_DE` „Die {role} ist
  nicht angeschlossen. Bitte das USB-Kabel prüfen.", `CAPTURE_IN_USE_DE` „Die {role} wird gerade von einem anderen
  Programm benutzt (zum Beispiel Teams oder die Kamera-App). Bitte dieses Programm schließen.", `CAPTURE_LOST_DE` „Die
  {role} ist ausgefallen — sie wird neu verbunden, sobald sie wieder da ist.", `CAPTURE_UNCOMPRESSED_DE` „Die {role}
  liefert kein komprimiertes Bild (MJPG) — die Bildrate kann sinken.", `CAPTURE_TOO_DARK_DE` „Die {role} sieht zu
  wenig Licht. Bitte den Raum heller machen.", `CAPTURE_REBOUND_DE` „Die {role} steckt jetzt an einem anderen Anschluss
  und wurde wieder zugeordnet.", `CAPTURE_REASSIGN_DE` „Die {role} wurde an einem anderen Anschluss eingesteckt. Bitte
  auf der System-Seite die Kamera-Rollen neu zuordnen." The privacy cause keeps `win_camera.camera_privacy_blocked`'s sentence;
  a USB-bandwidth sentence waits for S-CAM-4's signal.
- **dependsOn** C4-10 · **externalGates** `PROOF-RUN` (the Windows leg), `SCHOOL-PC` (reviewer A's HC-1, HC-4, HC-5 and
  HC-8 as spec B's S-CAM rows: they confirm with real cameras; the software does not wait), `O5` (the wrist camera
  hardware; the software path does not wait; revision 11: the Innomaker U20CAM 720p on the owner's mount)
- **layers** native-capture, native-engine, 2 (the capture modules under `RAS/gui/app/`: since 3.0.0 `main` builds no
  WSL GUI, so on `main` only the native capture process runs them; `release/2.41` is not touched)
- **files.may** `RAS/gui/app/camera_bridge.py`, `RAS/gui/app/win_camera.py`, `RAS/gui/app/mf_devices.py` (new),
  `native/capture/edubotics_capture/**`, `native/engine/edubotics_robot/capture_ingest.py`,
  `native/engine/edubotics_station/capture_adapter.py`, `kit_state.py` (the role key), `system_api.py` (the camera
  routes' `path` and `name`), `RAS/tests/test_mf_devices.py` (new), `RAS/tests/test_win_camera.py` (new cases only),
  `native/tests/test_capture_*.py`
- **files.mustNot** `RAS/gui/app/scene_split.py` and its twin, `RAS/gui/app/capture_clock.py`, `RAS/gui/app/gui_app.py`,
  `RAS/gui/app/constants.py`, `RAS/docker/open_manipulator/camera_ingest_node.py` (the fleet's file), every existing
  `RAS/tests/test_camera_bridge*.py` and `test_scene_capture_worker.py` (they must pass unedited), `MGR/**`
- **testCommands** T-DEPSFREE (`-p "test_camera_*.py"`, `-p "test_win_camera.py"`, `-p "test_mf_devices.py"`,
  `-p "test_scene_*.py"`), T-NATIVE (`tests/test_capture_*.py`), T-WIN
- **acceptance** (1) With the defaults `test_camera_bridge*.py`, `test_scene_capture_worker.py`,
  `test_scene_capture_owner_guard.py` and `test_capture_clock.py` pass unedited. (2)
  `test_capture_fidelity.py::test_a_640x480_mjpg_frame_reaches_the_bus_unchanged`: with a fake MJPG source of
  640 × 480 the bytes on the ingest's topic equal the source's bytes. (3)
  `::test_a_cut_or_wrong_size_jpeg_never_reaches_the_bus`: a cut JPEG (no end-of-image after the scan) and a 1280 × 720
  JPEG from a 640 × 480 role are never published, each counted (`dropped` on the capture side); 8 bytes of `GARBAGE!`
  sent to the ingest as an id-0 frame on a connection that opened with the valid preamble are never published
  (reviewer A's p4; without the preamble the connection publishes nothing anyway, C4-10). (4)
  `test_mf_devices.py::test_a_replug_in_another_order_never_binds_a_role_to_another_link` (a fake MF list): roles on
  links A and B; A unplugged (B moves to index 0) and replugged on another port (A now at index 1): A's worker never
  opens index 0 while A is absent, reports `lost` with `CAPTURE_LOST_DE`, and reopens A by its link; a list that
  changes between the two enumerations around an open causes a close and a retry. (4b) Fix round, the changed link:
  A replugged into another port returns under a NEW link and is the only unbound device with A's VID, PID and
  friendly name → A's role is rebound to the new link, the kit state holds it, one `CAPTURE_REBOUND_DE` line; two
  identical cameras both replugged into swapped ports → neither role is rebound, nothing is opened in either, and
  `CAPTURE_REASSIGN_DE` is shown for each. (4c) A camera whose first frame comes 8 s after the open is not reopened
  (the 3 s clock starts at the first frame). (5)
  `test_capture_fidelity.py::test_a_silent_camera_is_reopened_after_three_seconds`: a fake `VideoCapture` whose
  `read()` fails at once → reopen 3.0 s ± one read after the last accepted frame; one whose `read()` sleeps 10 s and
  fails → reopen when that read returns, never after ten such reads. (6) `::test_a_slow_derivation_never_delays_the_stamps`
  (fake clock): a 40 ms derivation per tower frame at 30 fps — the read thread's stamps keep the source's spacing
  ± 1 ms, the derivation drops frames and counts them, `fps` falls. (7) `::test_the_stamp_is_the_after_read_clock`:
  every wire `capture_ns` is `capture_clock_ns()` taken after the read; `CAP_PROP_POS_MSEC` never reaches the wire;
  `TheStampSites`' fence (scan root `native/capture/edubotics_capture`) stays green. (8) `::test_too_dark`: frames of
  mean luma 20 for 3 s → `dark: true` and `CAPTURE_TOO_DARK_DE` once; luma 120 for 3 s → cleared. (9)
  `test_capture_ingest.py::test_no_idle_cut`: a sender silent for 12 s that then sends two frames — both published,
  no reconnect. (10) On the Windows leg `mf_devices.enumerate()` runs as a standard user without raising and its order
  equals OpenCV's MSMF index order for every device present (none on a runner: an empty list). (11) The capture
  process passes `CAPTURE_JPEG_QUALITY` 80 in this package and the tower state's `profile_id` is today's; with
  `jpeg_quality=95` it is `8b7f72cb250c` (C5-00 switches it).
- **Failing tests** `native/tests/test_capture_fidelity.py::test_a_640x480_mjpg_frame_reaches_the_bus_unchanged` (red
  today: a 640 × 480 frame is decoded and re-encoded at q80) and
  `RAS/tests/test_mf_devices.py::test_a_replug_in_another_order_never_binds_a_role_to_another_link` (red today: the
  module is absent and a role is an index).
- **risk** high · **lenses** correctness, delivery, regression

## C4-10c — The raw Media Foundation reader behind the same interface (revision 10)
**Conditional (owner Q7, 2026-12-15):** built only if a camera row of session B or the pilot fails under
OpenCV-MSMF; until then no package depends on it and C7-01 ships OpenCV, the default it already is.
- **Why (OD-CAM-3 (c) and OD-CAM-4, delegated to reviewer A and standing with the owner's decisions of 2026-12-11).**
  OpenCV refuses a FOURCC on MSMF, ignores `BUFFERSIZE`, picks a camera mode by size and rate alone, and exposes
  neither the auto-exposure priority nor the power-line frequency (PROVEN by reviewer A); OBS, Chromium and GStreamer
  all own their capture path (SOURCED).
- **Summary.** `native/capture/edubotics_capture/mf_reader.py` (ctypes COM, stdlib only; reviewer A estimates 700–1000
  lines): an `IMFSourceReader` on the device that C4-10b's `mf_devices.py` finds by its symbolic link; the native MJPG
  type chosen explicitly by subtype, size and rate (640 × 480 at 30 fps for every role but the tower, 1920 × 1080 at 30
  for the tower); compressed samples read without the video processor (the camera's own JPEG); its own queue and
  timeout; HRESULT causes mapped to C4-10b's sentences (`E_ACCESSDENIED` → the privacy sentence, a device another
  process holds → `CAPTURE_IN_USE_DE`, a removed device → `CAPTURE_LOST_DE`). On the source it sets OD-CAM-4's
  controls: the auto-exposure priority 0 (`KSPROPERTY_CAMERACONTROL_AUTO_EXPOSURE_PRIORITY` through `IKsControl`, a
  constant frame rate in a dim room) and the power-line frequency 50 Hz (`IAMVideoProcAmp`), each read back and logged;
  a camera that refuses a control streams anyway and the refusal is recorded in its state. The reader hands the same
  items to everything after the read as C4-10b's OpenCV path (the bytes, the after-read `capture_clock` stamp, the
  checks), so the derivation worker, the senders and the ingest are unchanged; the MF sample time is HC-2's diagnostic,
  never the wire stamp. **Its read is bounded** (fix round, m6): `READ_TIMEOUT_S` 3.0 s per sample after the first
  (= C4-10b's `SILENCE_REOPEN_S`, so a silent camera costs at most 3 s before the reopen, never MSMF's 10 s) and
  `FIRST_SAMPLE_TIMEOUT_S` 10.0 s before it; a timeout is a failed read, which C4-10b's rules judge. The reader is
  C4-10b's `Source` (its seam): C4-10b's `backend.py` gains `mf`, and `CAPTURE_BACKEND` (`opencv` | `mf`) chooses per
  process at `bridge.py`'s one call site. **The default stays
  `opencv` until reviewer A's HC-1, HC-2, HC-4, HC-5 and HC-8 pass on `SCHOOL-PC`**; then a one-line commit makes `mf`
  the default and the owner is told. If `mf` fails a spike, PyAV's `dshow` input (explicit MJPG, the camera's packets,
  the device by name — present in the av 15.1.0 Windows wheel, PROVEN by reviewer A) is the next rung behind the same
  interface, built only then. With the reader, the darkness warning may also read the gain at its ceiling; the
  Aufnahme page's amber slow-camera banner stays (it judges delivered rates, which a faulty camera still lowers).
- **dependsOn** C4-10b · **externalGates** `PROOF-RUN` (the Windows leg), `SCHOOL-PC` (HC-1, HC-2, HC-4, HC-5, HC-8 decide
  the default; the package merges with `opencv` as the default)
- **layers** native-capture
- **files.may** `native/capture/edubotics_capture/mf_reader.py`, `native/capture/edubotics_capture/backend.py` (the
  `mf` entry), `native/capture/edubotics_capture/bridge.py` (the one call site's `CAPTURE_BACKEND`),
  `native/tests/test_capture_mf_*.py`
- **files.mustNot** `RAS/gui/app/**` (C4-10b's), the wire format, `capture_clock.py`, spec B's spike harness
- **testCommands** T-NATIVE (`tests/test_capture_mf_*.py`), T-WIN
- **acceptance** (1) Off Windows the module imports and its pure parts — choosing the type from a list of native types,
  the HRESULT → sentence table, the control read-back record — pass with fakes. (2) On the Windows leg, with no camera,
  opening an unknown link answers `CAPTURE_ABSENT_DE` without raising. (3)
  `test_capture_mf_parity.py::test_the_reader_delivers_what_the_opencv_path_delivers`: from one fake source the OpenCV
  path and the reader deliver the same items to the senders (bytes, check verdicts, counters), both stamped after the
  read; a fake sample source that stops after its first sample makes the reader report a failed read after 3.0 s,
  never later. (4) With a fake `IKsControl` / `IAMVideoProcAmp` that accept, the priority reads back 0 and the power line 50 Hz,
  both logged; with ones that refuse, the camera streams and the refusal is in its state. (5) With `CAPTURE_BACKEND`
  unset the process uses `opencv`.
- **Failing test** `native/tests/test_capture_mf_parity.py::test_the_reader_delivers_what_the_opencv_path_delivers`
  (red today: no reader).
- **risk** high · **lenses** correctness, delivery, regression

## C4-11 — The tower kit is whole: inventory gate
- **BUILT: C4-11a (the choice of the calibration, 2026-12-24) and C4-11b (the inventory and the end-to-end run, 2026-12-25).** Where
  C4-11b differs from the summary, it says „(Built: …)“ there.
- **Summary.** Tests only, plus the glue they expose as missing: `native/tests/test_tower_kit_inventory.py`
  asserts, for every row T1 … T25 of Appendix 2, that the piece is live where its row says — revision 7: the table
  is data inside the test and each row has a CHECKER KIND, because one check type does not fit eight rows: `tier`
  (topic with its QoS, service answers, symbol imported from the stated file), `capture` (T1–T3: imported in the
  capture site, C4-10's tests green there), `station` (T5, T17's station half), `react` (T16, T17's page half: the
  named vitest files; revision 8: T25's `calibration/TablePlanView.jsx`, `SpotPictogram.jsx`, `KameraTafelLink.jsx`
  and `usePreviewStream.js`, carried by C4-11 — `KameraTafelLink`'s host half by C4-12), `files` (T22: every file
  exists and each sheet's `_hash8()` equals `contract_hash()[:8]`),
  `not_carried` (T21) — and its `carried_by` exactly as the rows say (T8's rest pose → C5-04, T11's
  `EDUBOTICS_ARM_TRIM` forwarding → C6-01, T16's Playwright step and T17's close guard → C4-12, T17's rest-pose
  question → C5-04, T18 and T19 → C5-05, T23 → C6-02). (Built: the kinds are what a fact is about, one row has several, and
  they come from things that ran: `kit_tier.note_what_runs` notes every function that began in the tier's process, so „live“
  means that it ran in a lesson. Of the carried ones only C5-04's are left, Appendix 2.) **A completeness fence,
  `::test_no_tower_piece_is_unlisted`,** fails when any of these is named by no row: (a) a file under
  `PKG/workflow/autocal/`, `PKG/workflow/{scene_fixture,fixture_guard,arm_cells,arm_model,studio_camera,calibration_preview,home_planner}.py`,
  `RAS/gui/app/{scene_split,camera_bridge,capture_clock,win_camera,tower_stop_dialog}.py`,
  `RAS/docker/open_manipulator/{scene_split,camera_ingest_node,activation_agent,feetech_geometry}.py`,
  `MGR/src/components/Workshop/calibration/*`, `MGR/src/components/TowerHint/*`, `MGR/src/hooks/useTowerState.js`;
  (b) a string literal matching `^/(edubotics/(scene_camera|tower|home_glide|calibration)|studio|calibration)/` in
  `PKG` or `RAS/docker/open_manipulator`; (c) a module-level name of `feetech_arm_node.py` or `feetech_geometry.py`
  containing `tower`, `boot_home` or `limp` (case-insensitive) — a hand-written list alone would have missed
  2.41.6's `capture_clock.py` and the driver's pull-in wait (both found by this verification). (Built: (a) is every file of the
  product whose name has a word of the kit, by one list for files and for the wire, and the kit's own folders whole, so a file in a new place is seen as well;
  (b) as written here found 4 of the 15 names and none under `/edubotics`, for it wants a slash where the names have a `_`: the
  names come from the wire inventory's manifest and from the sources, by the words of the kit; (d) is new: what a piece of the
  kit imports of our own, which is how `capture_clock.py` came.)
  `native/tests/test_tower_kit_e2e.py` runs, against the robot tier with the fake link and
  detection-level frames from `SRV/test/autocal_sim.py::mat_check_frames` (Built: with whole pictures of a drawn kit through
  the camera ingest and the real detector, `tools/kit_tier.py`, and with a whole arm check of twenty poses), the sequence statement
  `tower_v1` → `/calibration/start mat_check` → state `needs_arm_check/none`, then with a stored arm
  check → `ok`, then a real `/workflow/start` passes `program_start_gate`, and under `legacy` is
  refused with `camera_not_tower`. Adds transcript case t06 (revision 8: it also sends `/calibration/start
  handheld_skip_spot` without a run and expects `HANDHELD_NOT_RUNNING_DE`). (Built: recorded on GitHub's Linux, the reference
  answers it as the tier does.)
  **Glue this package adds: which stored calibration a start takes (Appendix 4 B6; finding N6; owner R17, OQ-1; owner
  OQ-C4: a skipped arm check acts KIT-WIDE). BUILT as C4-11a, 2026-12-24; what follows is the rule as built. The rule of
  revisions 4 and 7 differed in five points, named where they stood.**
  `native/engine/edubotics_robot/kit_state.py::admit_arm_check(control)`, called by `bootstrap` before the node file's
  import, over `edubotics_proc/kit_calib.py` (`survey`, `originals`, `select`, `fingerprint`). `autocal/store.py::read`
  checks schema, fixture id, contract hash, profile and image size but NO parameter (CONFIRMED, P41), and the stored
  calibration is the arm model's and the tower guard's input. The rule:
  1. **Candidates** are the records of BOTH kinds in every TRUSTED folder under `kit\calib\` (`folder_verdict`, C4-08a):
     `calibration\arm_check.json` and `calibration\camera_only.json`; each a regular file of at most 256 KiB that is no
     reparse point, belongs to its folder's owner (or to Administrators or SYSTEM: Windows gives the files of an elevated
     app to that group, and nobody else can give it one) and whose list lets nobody else write. Folder, `calibration` and
     file are judged and read each through ONE handle, the two folders held without delete sharing meanwhile. A record
     whose `fingerprint` (the sha256 of the canonical JSON without `target_removed`) stands among the `copies` of its folder's
     `seen.json`, with another folder as its source, is a COPY and never a candidate. A file with a note beside it that its
     step has failed (`.<name>.<16 hex>.void`) is none either.
  2. **Admission**: the REAL `Store` answers `ok` over the very bytes that will be used; every value is of the kind today's
     product writes there; and every gate holds that let the measurement be written, computed again from the record:
     `arm_check.gate_readings` for an arm check (ALL of `judge`'s gates; the stored `mount` is the absolute frame, so its
     deviation from `mount_nominal` is rebuilt; the droop has no upper bound, D42), and for a camera-only record all of
     `camera_only.run`'s but the worst single tag, which it does not keep. (Changed: revision 7 listed the gates by name;
     `PP_MAX_PX`, `ASPECT_TOL` and `K_MAX` are gone since 2.41.14, and it held the lens against the tower to be live only.)
     The lens of a camera-only record is judged by the gate it had passed: `lens_band_gates` for `handheld`,
     `arm_check_lens_gates` for `arm_check` and for `camera_only`, whose lens may have come from an arm check. The tower's
     two tags, which place it for the guard, lie no further from its place on the plate than the signed distance the guard
     keeps from a calibrated arm (`TOWER_RESIDUAL_SERVER_M`) and than `MAT_YAW_MAX_RAD`, which the product itself does not
     ask. No bound is a literal. (Changed: there is no rule about a last-write time.)
  3. **The newest original of EITHER kind of ANY account is in force when it is admitted, else NONE, and no clock says which
     one that is.** (Changed on 2026-12-24, D-20261224-the-newest-calibration-or-none: revisions 4 and 7 let the newest
     ADMITTED one win, so an older one held, or came back, when the newest was damaged, outside a gate or could not be
     brought in. Somebody had measured again, perhaps because the arm or the tower had been changed: the arm then drove by
     old numbers and the tower guard kept 14.5 mm where 29.0 are signed for an arm nobody has measured. An arm check takes
     four minutes.) A file that is a whole JSON document is what it says it is, always. Of any
     other (cut off, empty, zeros) only the lists can say what lay there last, as of a folder that cannot be read; where they do
     not, it is ignored and named, so nobody loses a lesson over rubbish. Nothing is read out of what is left in it.
     (Changed on 2026-12-25: a date to the second that two of them shared had made a sound arm check a damaged copy.) One that
     nobody can use never wins against one that is fit by a date alone: a new arm check ends it for every account. Where only
     a date or that preference decided, the page does not call it the newest. (Changed:
     revision 4 took the last-write time and refused one more than 300 s ahead. A clock that is behind brings an old
     calibration back in silence, one that is corrected throws a day's good ones away, and `Store.set_target_removed`
     itself renews the time of an old one.) The kit has one holder at a time, so what an account had SEEN orders them:
     at each start it writes the fingerprints of all records that lie there into `calibration\seen.json` of its own
     folder, in the order it first saw them, its own new ones first; a record is newer than what stands before it in its
     account's list, and one that stands in no list yet is newer than all of it. Two that claim each other prove
     nothing. The list also names the folders that could not be read at that start: that a record of theirs is not in it
     says nothing; an account with a damaged list, or whose last start could write none, had been blind to everybody. A file
     in a folder without any list was put there by somebody and knows nothing. Where neither knows the other: the document's
     `created_utc`, then the camera-only record, then the smaller folder name. A record the store has written whole beside
     its place, and could not put there before the session ended (Windows refuses it while any program has the old file
     open), counts from that moment, for every account; its own account's next start puts it in its place. The own folder
     then holds the newest one, or none that counts:
     - another account's is brought in beside everything; then `seen.json` = `{"v": 1, "seen": […], "holds": {"fingerprint",
       "folder"} | null, "code", "copies", "unread", "late", "blind", "dates", "proven"}` is written; then what is older goes:
       what this account measured itself is set aside, never deleted, as `<kind>.superseded-<16 hex>.json` or, unfit,
       `<kind>.rejected-<16 hex>.json`, the digits being its content's, a copy is deleted; then the newest takes its place.
       The next start comes to the same from between any two steps. Where a step cannot be done nothing older counts: the
       store is told so (`store.remember`), the page says what is to be done, and the next start that can puts it right.
       (Changed: one file instead of two markers, and no time in a name.)
     - one that nobody can use stays where it lies, for it is what tells every account that there is something newer.
     - the newest is of ANOTHER CONTRACT: it is put in place, so that the node answers `needs_arm_check/contract_changed`
       and not `…/none`.
     - none: the node answers `needs_arm_check/none` until a new arm check or skip.
     **All of this is for one arm** (added 2026-12-25; owner, D-20261224-notice-another-arm). Every arm check and skip of
     the native app carries `board`, the number of the V1's board (HELLO's `mac`, twelve hex digits), as it was when the
     measurement BEGAN: a cable that is moved while the result is worked out gives the other arm nothing. The start waits up
     to 10 s for the board to say who it is (`ArmBridge.wait_for_the_board`) and chooses among this arm's records; another
     arm's are neither older nor newer. What this account measured with another arm gets the name `<kind>.arm-<16 hex>.json`
     where its place is needed, is read under it at every start, and is in force again without a new check when its arm is
     back. The store compares for every reader (`store.connected`, status `other_arm`): arm model, tower guard and start gate
     take their no-arm-check paths at once, also in the middle of a session. The node answers `needs_arm_check/other_arm`
     only then, when the cable was moved while the environment ran (corrected 2026-12-25). After a START with an arm nobody
     measured nothing lies in the store's place: the start says why (`store.none_because`), and the node answers
     `needs_arm_check/new_arm`, or `…/not_taken` where the newest could not be read or brought in (C4-11b). The list keeps a word
     for each arm (`kit_calib.List.others`), so another arm at the PC makes nobody forget which one of this arm was the newest. Until a board has said its number, and for one that has none, nothing is compared: the
     newest of all is taken. A record without a number does not count once the board has said one; no such record was ever
     made by a released native app. A damaged file nobody can tell the arm of counts for each. An image of a PC with its
     `calib` folder is the same case: every record in it names the first PC's arm. Neither the simulator nor the OMX nor
     today's product knows a number: no key, no comparison.
     Only what gives no answer at all decides nothing. While this account's own folder cannot be read, what lies there
     holds, if it is fit and no other account's list calls it old. For another account's folder that cannot be read this
     account's copy stands in, and without one the lists of all accounts: they still say that there is something newer. **Why the other kind never stays beside the winner:**
     `Store.read_baseline` prefers an arm check, and `Store.read` answers any `arm_check.json`, so an older one left there
     would hand the arm model, the tower guard and the arrival trim the calibration the newer skip found stale. With a
     camera-only winner they take their no-arm-check paths on EVERY account, exactly as after a skip of its own.
  4. **Attribution**: the tier sends the event `arm_check` `{present, kind, created_utc, folder, code, changed,
     unread}` right after the choice, before `ready`, and again when this account measured. (Changed: it does not ride
     `ready`: a tier that ends before it was up has told it all the same.) The station (`edubotics_station/calibration.py`)
     turns it into `/status.kit.arm_check` = `{present, kind, created_utc, account, sid_tail, own, code, message}` and one
     German `[WARNUNG]` line for what changed; `code` is a key of `texts_de.CALIBRATION_DE`, `message` its German sentence for
     the page, made from what is in force at the end of the start. Until a tier ran, the station looks itself
     with the same `select`, read-only and only while it holds the robot. (Changed: it can judge by the contract's hash
     alone, since it loads neither numpy nor the server package.) While another account has the robot the key is `null`.
  A new arm check or skip of this account is written by the store into the own folder: its fingerprint is
  another one than `holds`', so it IS an original the moment it exists. `Store.set_target_removed` changes only the
  volatile key, so a copy stays a copy. Never candidates, never copied and never moved: `arm_check.before_skip.json`,
  `mat_check_last.json`, what was set aside, and a pending hand-held lens `intrinsics_handheld.json`, which stays its
  account's. Under `PKG` these changed (2026-12-24, on the conductor's word): `autocal/store.py` replaces a file only while
  the process reads none; `autocal/service.py` gives the arm check's and the lens step's thread a minute for a file another
  program has, and refuses a cancel from then on (one sentence in `texts_de.py`); `data_processing/hf_token_crypto.py` puts
  the robot's public key in its place later when Windows refuses it. On POSIX the same operations in the same order.
- **dependsOn** C4-09, C4-10, C4-10b (revision 10: T2's and T4's rows are carried by C4-10 and C4-10b) · **externalGates** `RIG-V1-HAT` + the kit (the arm check itself)
- **layers** native-engine, 9
- **files.may** `native/tests/test_tower_kit_inventory.py`, `native/tests/test_tower_kit_e2e.py`,
  `native/tests/test_stop_flow.py` (C5-04 writes it, with `tier_dead`), `native/tests/characterisation/t06_*`,
  `native/engine/edubotics_robot/kit_state.py`, `bootstrap.py` (the one call),
  `native/engine/edubotics_proc/kit_calib.py`, `native/engine/edubotics_station/calibration.py`,
  `native/tests/test_kit_admit.py`, `test_kit_admit_windows.py`, `test_station_calibration.py`,
  `native/engine/edubotics_station/system_api.py` (`GET /status`'s `kit` key, and its running-tier keys if the e2e shows a gap)
- **files.mustNot** `PKG/scene_provenance.py`; `PKG/workflow/**` but `autocal/`, where C4-11b did what C4-11a had left
- **testCommands** T-NATIVE (the three files), T-SERVER (`test/test_autocal_*.py test/test_tower_guard.py test/test_scene_*.py test/test_studio_camera*.py`)
- **acceptance** 25 inventory rows pass or are marked `carried_by: <later package>` exactly as
  Appendix 2 says (the list in the summary); no row is absent; `::test_no_tower_piece_is_unlisted` is green and
  turns red when one of its sources gains an unlisted name (a mutation case per source).
  **The choice of the calibration (C4-11a, BUILT 2026-12-24)**, in `native/tests/test_kit_admit.py` over records of the real
  `arm_check.run` and `camera_only.run`: an arm check and a skip reach every other account byte for byte and under their
  maker's name; an older arm check never undoes a skip and a newer one ends it; an interrupted skip or arm check completes;
  a copy is never a candidate; a list or a mark somebody writes takes only his own record in or out; every real record
  is admitted, a drooping one too, and one beyond any gate, with any value of another kind or in any text no product
  writes is not, and nothing older then either, until somebody measures; four accounts live a year at random beside an oracle that knows the true order; the power goes between
  any two steps; held, refused and hanging files; a full disk; 300 accounts. The station's half is
  `test_station_calibration.py`, the real Windows `test_kit_admit_windows.py` and the two-account probe.
- **Failing test** `native/tests/test_tower_kit_inventory.py::test_every_piece_is_live` (red until
  C4-09 and C4-10 are in).
- **risk** high (revision 4, independent check: `admit_arm_check` decides which stored calibration the arm model and the tower guard are given — main file K22) · **lenses** correctness, delivery, regression

## C4-12 — The host: window, session bootstrap, supervision, close guard; the Phase 4 end-to-end run
- **Built in two halves (the conductor, 2026-12-25).** C4-12a: the host, the station's half of it, RC-8, acceptance 1 to 7 and 10 to 13, with
  stand-ins for the robot's children. C4-12b, after C4-11: acceptance 8, the Playwright run, acceptance 9 with a real recording, and everything
  that needs the tower's kit.
- **C4-12b as built (2026-12-25; `.claude/rules/native-phase4-lessons.md`).** „The fake link“ of acceptance 6, 8 and 9 is spec B's soft board
  with its simulated servos behind the real arm link, and the arm is asked, not the page. The V1 records since C5-01, from a simulated
  leader on a line of its own; the page has no switch for it before C5-02, so acceptance 6 and 9 borrow that from `native/tests/tools/lesson_leader.py`;
  `test_phase4_doubles.py` is red on the day it comes.
  „This keeps React unchanged“ held for C4-12a; the lessons found sentences that were not true, and those changed (Appendix 2, T16 and T17).
- **The window is our own, with WebView2 through its COM interface (`docs/decisions/D-20261225-window-through-com.md`; the C# trial the owner approved
  ran as one of three candidates, run 51690425697).** Where this package's text said pywebview, `webview2_native.py`, `load_html`, `requirements-host`
  or `edubotics-host:` links, C4-12a corrected it below; the rules are `.claude/rules/native-host.md`.
- **From C4-08b (2026-12-24): what the station still has to write into the page it serves.** `index.html` is one file for
  the Pi, today's Windows page and the teacher web as well, so it changes only on its way out of the station
  (`edubotics_station/static.py`), never in the file. (1) `crossorigin="use-credentials"` on `<link rel="manifest">`: without
  it each load costs one 401 and one line in the log (`docs/KNOWN-ISSUES.md`, the station's front, (1)). (2) Who serves the
  page, as a data block (`<script type="application/json">`, which no Content Security Policy counts as a script), read by
  `utils/piMode.js` before it asks for the marker: then no page of the station can take itself for another host's, nor wait
  for the answer. (3) A page whose marker is never answered shows „System wird gestartet...“ for ever: the crash page has to
  come before that.
- **Summary.** Write `native/host/edubotics_host/` and RC-8, and the Playwright run
  `native/tests/e2e/phase4.spec.mjs`. Revision 4 names the host's channel and its failure modes
  (F-14), the port rule (F-11) and the ends of a session (F-13):
  - `machine.py` (every state, pure), `host.py` (does what it asks), `__main__.py` — starts the station
    through `spawn_child`, reads its control events
    (`port`, `bind_failed`, `ready`, `session_ready`, `close`, `update`; Appendix 4 B1.3), restarts it with back-off.
    **It gives a start 60 s** to say `ready`: the station's own waits for a file or a port
    somebody holds add up to 25 s (`settings.PATIENCE_S` five times: the lock's file, the lock, the read, a damaged
    file's new name, the store). **Past that it asks and ends nothing** (corrected 2026-12-25): a station that is only slow still opens its page.
    **It navigates only to `http://127.0.0.1:<the port the station reported>`** — never to `localhost`,
    never to a stored or computed port. On `bind_failed` it shows `PORT_TAKEN_DE` (Appendix 4 B2) with
    „Erneut versuchen" and „Mit neuem Anschluss starten" and sends `rebind {new_port: true}` only for
    the second. The host holds NO kill-on-close job for the station. **A station that
    `<user root>\run\station.lock` names (pid, creation time and image path must all match) is waited for at start, and
    ended only after its own last resort is over** (corrected 2026-12-25: „it ends, at start, a station“ cost the recording of a student who
    closes, thinks better of it and clicks again, or whose window was killed). A second click while the first window closes waits the same way.
    **A station that died is started again only after the window has left it** (C4-07, 2026-12-22): the host
    closes its page and shows a panel of its own, so the student sees what happens. A `bind_failed` that answers such
    a restart is not the user's question yet: the host sends `rebind {new_port: false}` again for 15 s and
    shows `PORT_TAKEN_DE` only then. That is a precaution, not a known case: Microsoft's page on exclusive
    ports says a port may stay refused while a connection of its last owner is open, but on the Windows leg
    the next station had it at the first try, 0.55 s after its start, with the window's connection still open
    (run 51045558720, `test_stable_port.py::test_a_killed_station_leaves_its_port_to_the_next`: `held_open` =
    `port`). **Exit code 5** is such an end, too: the station's listener ended and nobody could reach it.
    **Exit code 4** of the station is for the user: the last line of its
    stderr is the German sentence (`edubotics_station/settings.py::UNREADABLE_DE`: the account's settings
    cannot be read); the host shows it with „Erneut versuchen" and starts nothing by itself.
  - `app_window.py`, with `webview2_com.py` and `webview2_api.py` — a Win32 window with one WebView2 control, the persistent non-roaming
    profile `%LOCALAPPDATA%\EduBoticsStation\webview` (never under a `DataRoot`, Appendix 4 B6;
    per account as before — owner R17 changes nothing here). The host creates and writes NOTHING
    under the kit root: the account's calibration folder `kit\calib\<sid>\` is the station's to
    create, at the first „Umgebung starten" (C4-08a). **Its panels are Windows' own controls** (a crash, a port that is taken, a
    browser that is missing), never HTML and never links of a page.
    A runtime that is missing is `WEBVIEW2_MISSING_DE`'s sentence („EduBotics braucht die „Microsoft Edge WebView2 Runtime“. Sie fehlt auf
    diesem PC oder ist gesperrt. Bitte die IT bitten, sie zu installieren."); one that is too old, one that says nothing and a profile folder
    that cannot be used have sentences of their own. WebView2 is a part of Windows 11; where it is missing or broken the
    per-user INSTALLER runs Microsoft's ~2 MB Evergreen bootstrapper without elevation
    (`MicrosoftEdgeWebview2Setup.exe /silent /install`, C7-01): the host downloads nothing.
    Every rule is set before the page gets its address, and a rule that cannot be set costs the page (`HOST_SHELL_UNLOCKED_DE`'s sentence:
    „EduBotics kann das Fenster auf diesem PC nicht sicher öffnen. Bitte EduBotics neu installieren oder die IT ansprechen."): the page goes to its
    own origin alone, and a document it asks for elsewhere is answered in the window before the request leaves (a navigation that is only
    cancelled has already sent it: run 51690425697, all three candidates); what it loads without going anywhere (a picture, a script, a
    socket, a frame) is refused by the `Content-Security-Policy` the station gives the page (`static.PAGE_POLICY`); `NewWindowRequested` is handled and its URL goes to
    `external_links`; no permission, no external program, no download from elsewhere, no web message and no host object; dev tools, browser keys,
    context menu, autofill, password store, swipe and pinch are off; SmartScreen is off (it sends addresses to Microsoft, and the window has one
    address); crash dumps are never sent and few are kept. `ProcessFailed`: a dead renderer and a dead browser process both get a new control.
  - `external_links.py` — the one way a link leaves the app: `https://` only, a host, no credentials,
    printable ASCII, ≤ 2048 characters (the rules of the cloud's `legal_links`), then the default
    browser. No page content can make the shell open another kind of URI — and ONE same-origin exception
    (revision 8): a URL whose origin is the station's own and whose path is exactly
    `/kamera_tafel.pdf` (2.41.8's `KameraTafelLink.jsx`, the student build's one same-origin `target="_blank"` link)
    is opened from the installed stage `app-<version>\web\kamera_tafel.pdf` with the default application
    (`os.startfile`), never through a browser (the system browser has no session cookie and the station answers it
    401). Any other same-origin new-window URL is refused and logged in English.
  - `session.py` — mints the one-time key per station start and hands it to the station on stdin;
    **mints the `fresh` nonce ONCE per app start** and sends it along until the page has shown that it scrubbed, then never again in that start
    (corrected 2026-12-25: `bootScrub`'s latch lies in `sessionStorage`, which a new control does not have, so the SAME nonce would sign the
    student out as well as a new one); navigates to
    `/__session?k=<key>&next=%2F%3F_v%3D<version>%26fresh%3D<nonce>` (encoded).
    **One key per station start leaves no way back when WebView2's browser process dies alone** (C4-07,
    2026-12-22). Microsoft on `BrowserProcessExited`: „The WebView automatically moves to the Closed state.
    The app has to recreate a new WebView to recover from this failure." The window's cookie has no expiry, so
    it ends with that process; the key is spent; and a restart of the station would end the running robot
    environment, a recording included (B1.3), because of a broken window. Therefore, over the control channel
    as it is (one JSON object a line, B1.3):
    - **host → station `new_session {key}`**, `key` a fresh one-time key of the same shape (256 bits,
      `internal_zone.SECRET_PATTERN`), never in `argv` or a log;
    - **station → host `session_ready {}`** once that key, and only that key, opens a session: the old cookie
      and an unspent old key are refused from then on (`HostSession` is replaced, not extended), and open
      relays of the old session are closed. The robot tier, its children and the port stay. A key of another
      shape changes nothing and is answered by nothing;
    - **the host** closes the old control, shows „Das Fenster von EduBotics wird neu geöffnet …" in its own window, sends `new_session`, and on
      `session_ready` opens a new control on the same profile. It is not the user's close: nothing is asked and no `shutdown` is sent. Without an
      answer in 30 s it says that EduBotics does not answer, with „Erneut versuchen", which restarts the station; at the third such end within
      10 minutes the button opens the page again and leaves the station alone (corrected 2026-12-25: a broken window is no reason to end a running
      robot);
    - **the student** sees that page for a few seconds and then the Startseite, still signed in (the sign-in
      and the drafts are in the profile on disk); the robot, a running program and a recording go on.
    The station's half is written here, with the host that uses it. The channel needs no change for it: a
    station that does not know the event skips it and logs its name only
    (`test_stable_port.py::test_a_message_that_is_no_event_changes_nothing`).
  - `single_instance.py` — a `Local\` mutex named for the station (`EduBoticsStation-…`, never a name
    the WSL product's GUI uses): a second launch focuses the existing window. AND
    `<user root>\run\host.lock`, opened without sharing: a second launch from ANOTHER Windows session
    of the same account (RDP beside the console) passes the mutex, fails the lock, says so in German
    and exits.
  - The X (`machine.py`, `app_window.py`): raises `edubotics:close-requested` as a cancelable event and reads whether the page took it. Not taken, or
    nothing said for 5 s: the question in the window's own controls, with „Seite neu laden". It exits when the station
    sends `close` and has ended, or 145 s later. **What nobody has told the window counts as the dangerous side** (after C4-12a's second check): the
    arm an earlier start left is read from `owner.lock` (`KitState.arm_left_s`) at the start and after every end of a station, no saved recording is
    promised, and every sentence of the window has its condition (`native/tests/tools/host_world.py`). The logoff (`app_window.py`, `host.py`): a yes to `WM_QUERYENDSESSION` at once, and in
    `WM_ENDSESSION` `shutdown {reason: session_end}`, then at most 5 s for the station (Appendix 4 B1.4). A setup program's Restart Manager is told no.
  - `texts_de.py`.
  - `native/packaging/stage_host.py` + `webview2.pin`: Microsoft's loader (195 KB, signed) with its licence and the window's icon into the stage's
    `host\`, and `webview2_api.py` out of Microsoft's description, held to their C header. No package, so no lock of the host's own.
- **dependsOn** C4-08b, C4-11 · **externalGates** `PROOF-RUN`, `SCHOOL-PC` (WebView2 on a locked-down
  PC; the VC++ runtime and the window on a clean Windows 11), `RIG-V1-HAT` (the gate's real half)
- **layers** native-host, native-packaging, 6
- **files.may** `native/host/edubotics_host/**`, `native/packaging/stage_host.py`, `webview2.pin`,
  `import_roots.py`, `native/engine/edubotics_proc/identity.py`, `awake_clock.py`, `MGR/src/components/StationCloseGuard.jsx` + its test, `MGR/src/StudentApp.js`
  (the mount only), `native/tests/test_host_*.py`, `native/tests/e2e/**`
- **files.mustNot** `RAS/gui/**`, `native/engine/edubotics_station/**` except `system_api.py`'s `POST /host/close` and
  `new_session` (`__main__.py`, `front.py`, `session.py`; with `native/tests/test_front_local_zone.py` and
  `test_stable_port.py`)
- **testCommands** T-NATIVE (`tests/test_host_*.py`), T-REACT, `npx playwright test native/tests/e2e/phase4.spec.mjs`
  (Chromium, against the station with the fake link and synthetic cameras), T-WIN
- **acceptance** (1) A second launch focuses the first window and exits; with the mutex bypassed in the
  test, the lock file refuses it. (2) Killing the station shows the crash page within 3 s and the app
  is usable again after the restart without a manual reload, **with the same `fresh` nonce** (the
  student is still signed in). (3) The one-time key is never in a log, never in `argv` of any process
  (asserted by listing the children's command lines).
  (4) The page is opened only at the port the station reported, at `http://127.0.0.1:` and never at `localhost`; on `bind_failed` nothing is
  opened until a button is pressed, and only „Mit neuem Anschluss starten“ sends `rebind {new_port: true}`: in every state there is
  (`test_host_machine.py::test_every_state_there_is`) and over the real station
  (`test_host_supervisor.py::test_a_port_somebody_else_has_is_the_student_s_question`). (5)
  `test_host_window.py`: every setting and rule is set before the one navigation there is; the page has no `pywebview`, no web message and no host
  object; a navigation or a frame elsewhere is held AND leaves no request, no Referer and no cookie at another server (the control without the
  rule shows that each would: `test_host_on_windows.py`); a `window.open('https://example.org/')` reaches `external_links` and opens no window;
  it refuses `file:`, `ms-settings:`, `http:`, a URL with credentials and one of 3 000
  characters; a dead process gets a new control; with any rule made to fail no URL is ever given to the browser. (6) `test_host_supervisor.py`: every child of the
  tree was started by `spawn_child`; on the Windows leg **no visible console window** exists for any
  process of the tree, and
  **`::test_killing_the_host_leaves_no_process_and_frees_the_port`** — with a recording running on the
  fake link, the host is killed; within `STATION_PARENT_GONE_BUDGET_S` no process of the tree is
  alive, port `P` can be bound again, and the saved episodes load (C4-12b). A station made to ignore EOF is
  ended by the next start through `station.lock`, after `machine.LAST_ONE_S`. (7) `test_host_window.py`, `test_host_supervisor.py`, `test_host_on_windows.py::test_a_logoff`: the session-ending
  event sends `shutdown {reason: session_end}` and the host is gone within 6 s whether or not the
  station answers. (8) Playwright: login (against a stub cloud), System page → „Umgebung starten", the
  Startseite twin moves with the fake link's joints, both camera tiles show frames (each reader's `<img>` holds a
  `blob:` source within 8 s; the URLs are `videoStreamUrl`'s, Appendix 4 B3 — revision 8), „Roboter aktivieren"
  reaches `active`, the calibration panel reaches `ok`
  with the synthetic kit. (9) Closing the window with a running recording finalizes it (the saved
  episodes load) before the processes exit. (10) The host has no package and so no lock; Microsoft's loader and description
  are taken only out of the archive `webview2.pin` names by its hash (`stage_host.py`). (11) `test_host_links.py::test_of_our_own_only_the_tafel_and_never_by_its_address`
  (the staged path, never the address) and
  `::test_every_link_of_the_page_that_wants_a_window_is_known` (a scan of `MGR/src`, non-test, finds every `target="_blank"`; each
  href is `https://…`, a value built from `legal_links` or the Hub, or in `external_links.BUNDLED`) (revision 8).
  This keeps React unchanged (PLAN §2.5). (12) A dead browser process:
  `test_host_machine.py::test_a_page_that_breaks_comes_back_and_the_station_stays`,
  `test_host_supervisor.py::test_a_window_whose_browser_died_opens_again_on_the_same_station` (a key never used before, no page before
  `session_ready`, the word `fresh` not sent again, the station's pid and its environment unchanged),
  `test_host_on_windows.py::test_a_browser_that_dies_costs_the_page_and_not_the_robot`,
  `test_front_local_zone.py::test_a_new_session_replaces_the_old_one` (the old cookie is 401,
  the unspent old key 403, an open `/rosbridge` of the old session closed, the tier's port kept) and
  `test_stable_port.py::test_the_host_asks_for_a_new_session_over_the_channel`; the key is in no log line. (13)
  `test_host_machine.py::test_a_dead_station_comes_back_without_a_question` (a panel before
  the new start; `bind_failed` twice, then `port`: no question was shown), `::test_a_slow_start_is_no_dead_station` and
  `::test_exit_4_shows_the_stations_own_sentence`.
- **Failing tests** (written first) `native/tests/test_host_machine.py`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-12c — The window in a process of its own
- **Why** (`docs/decisions/D-20261225-window-in-its-own-process.md`; proposed by C4-12a's checker, judged by its builder). The window and the owner of the
  station share one process. A mistake in the glue (`webview2_com.py`), a fault of Microsoft's loader, or a security product that puts its code into our process
  ends both, and with them the lesson: in order, by the station itself, but the recording and the robot stop, and the arm is let go within 300 s. In a process of its own the
  same crash is what a dead browser is already: a window that comes back while the robot goes on.
- **Its place.** After C4-12b and C5-04, which both change `host.py`, and before C7-01, whose launcher waits for a process and reads its exit code: that process stays the HOST.
- **Summary.** The nine calls `host.py`'s docstring lists and the events the window tells its listener go over the pipe there is (`edubotics_proc.channel`, JSON lines), the window
  started by `spawn_child`, WITH a kill-on-close job: it has nothing to save. That job also holds it to normal priority, and `jobs.hold_to`, which C4-12b needs
  because nobody starts the browser there, goes. One new file for the window's `__main__`, one class in the host that has the nine calls and writes them on
  the pipe; `app_window.py` and the glue stay as they are. `machine.py` gets one event, „the window is gone“, which counts among the broken pages (`WINDOWS_MAX`
  in `WINDOWS_WITHIN_S`, then the student's word, for which a box is left, since no panel is). The one-time key goes over the pipe, never in `argv`. The answer to a second start
  (`SHOWN` / `CLOSING`) is given by the window, so it is told when the host begins to close. The mutex and `host.lock` stay the host's. A window whose message loop hangs can be ended and
  opened again, which nobody can do today. A C# window would then be the swap of one program.
- **What it costs, measured 2026-12-25 on a Mac:** a Python with only the window and the channel starts in 32 ms and takes 13 MB (an empty one: 13 ms, 7 MB); an order there and back 0.01 ms, 0.3 ms
  at worst. On a school PC with a scanner a second start of `pythonw` is unmeasured; it stands before the first panel.
- **dependsOn** C4-12, C5-04 · **externalGates** `PROOF-RUN`, `SCHOOL-PC` (a real logoff; the focus)
- **layers** native-host
- **files.may** `native/host/edubotics_host/**`, `native/tests/test_host_*.py`, `native/tests/tools/fake_window.py`, `fake_webview2.py`, `host_windows_rig.py`
- **files.mustNot** `native/engine/edubotics_station/**`, `MGR/**`: the station and the page see no difference
- **testCommands** T-NATIVE (`tests/test_host_*.py`), T-WIN
- **acceptance** (1) On the Windows leg the window's process is killed while an environment runs: the page is back, still signed in, with a key never used before; the station's process, the robot tier
  and the port are the same; three such deaths in ten minutes ask the student. (2) The one contract test holds the real window, the stand-in and the window behind the pipe to the same nine calls.
  (3) The walk has the new event in every state, the question, the closing and the logoff among them, and `World.truth` holds: with no window there is no sentence, and the arm is spoken of as soon as there is one.
  (4) The host killed: no window is left. No key in any command line or log.
  **The four things it makes worse, each with its proof:**
  (5) *The logoff.* The host has no window then, so Windows asks it nothing and may end it („applications without a visible window … are automatically terminated if they do not respond … within 5 seconds“,
  Microsoft, shutdown changes for Windows Vista). The window stays first in the order (`SetProcessShutdownParameters` 0x300; processes are ended „from high dwLevel values to low“) and holds
  `WM_ENDSESSION` until the host has said that the station is gone, `LOGOFF_S` at the longest: `test_a_logoff`'s four moments stay green, with the seconds of C4-12a (3.0 and 4.1) not exceeded by more than 0.5 s.
  (6) *The X.* A host that hangs answers no X: the window has a bound of its own (at least twice the measured worst answer), then says in its own words that EduBotics does not answer and what is so of the arm
  (unknown counts as held), and closing it ends the host and leaves the station its orderly end.
  (7) *Focus.* At the first start the window is in front, with the keyboard in the page, though the host and not the icon started it; after a crash it may only blink in the taskbar, and a click on the icon
  brings it to the front. Both looked at on a school PC.
  (8) *The start.* From the click to the first panel on the Windows leg at most 0.5 s (C4-12a: 0.13 to 0.15 s); written down for a school PC with its scanner on.
- **Failing test** (written first) `test_host_machine.py`'s walk with the new event.
- **risk** high · **lenses** correctness, delivery

## C4-13 — Phase 4 documentation
- **Summary.** Add the section „Native app (in progress)" to CLAUDE.md (Appendix 3 C5's interim rule),
  `docs/NATIVE-ARCHITECTURE.md` (process tree, zones, how to run the station from a checkout), the
  dated narrative in `docs/CLAUDE-CHANGELOG.md`, and in `docs/KNOWN-ISSUES.md` the open gates
  (`RIG-V1-HAT`, `SCHOOL-PC`, the Windows budget of the tower guard, S11's bar). New in revision 4:
  **`docs/NATIVE-SCHOOL-PC.md`, the ONE record sheet of the gate `SCHOOL-PC`** — per PC: Windows
  edition (N or not), the Smart App Control state and the application-control state (owner R10:
  recorded BEFORE the install; owner OQ-C2, revision 7, owner answers 2026-12-06: Smart App Control must be OFF, and
  the sheet says that switching it on stops EduBotics until a signed release exists), WebView2, the window and
  `--selftest` on a clean image without the VC++ redistributable, the tower camera on the capture site's OpenCV, the
  tick jitter with the window minimised and on battery, a dataset swap under the school's own scanner, the sandbox
  self-test, and **the heartbeat soak**: the number of `link_lost`, `teleop_lost` and `setpoint_lost` latches and of
  the bridge's „heartbeat gap > 0.5 s" WARN lines during a 45-minute lesson script (revision 7: `link_lost` alone
  latches only while the arm moves), against a bar the OWNER writes into the sheet before the run (F-32; no number is
  set by this spec); and (revision 8) minimise the window 1 minute, restore it: the pictures run within 8 s; the
  Protokoll shows the reader paused while hidden (or not — record which). Later packages add their rows to it.
- **dependsOn** C4-12 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/NATIVE-ARCHITECTURE.md`, `docs/NATIVE-SCHOOL-PC.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md` · **files.mustNot** everything else
- **testCommands** T-DEPSFREE (`-p "test_no_icon_glyphs.py"`), `python .github/scripts/german_detail_lint.py`
- **acceptance** Every sentence of CLAUDE.md that Phase 4 made false for `main` is named in the new
  section with the branch it still holds on; symbols, not line numbers.
- **risk** low · **lenses** combined

---

# Phase 5 — recording, Daten, Cloud-Inferenz on the V1

## C5-00 — The native recorder on LeRobot 0.6.1: CRF 21 `tune=psnr` `veryfast`, a resume keeps its dataset's profile, the cross-version fence (revision 10)
- **Why (owner N3 and N6, 2026-12-11; reviewer C's delegated OD-CAM-1, reviewer B's OD-B4, `VERIFY-DATA-C-training.md`
  §6, `VERIFY-DATA-B-recording.md` §3 and §5).** LeRobot 0.5.1 writes every training image at h264 CRF 30, hard-coded in a
  private static method (`LeRobotDataset._build_streaming_encoder`, PROVEN read by reviewer C; Rule §5 forbids using a
  private symbol), and that codec is the largest train-versus-run gap of the pipeline: on the simulated ACT policy the
  image-gap reading falls from 0.00699 (about 2.7 frames of staleness) to 0.00257 (about one frame) at CRF 21
  `tune=psnr` `veryfast`, while the encoder needs less CPU (2.7 against 4.1 ms per frame), training decodes about 10 %
  slower per sample and real recordings grow ×1.2–2.0. Reviewer C proved that the training side need not move: the 0.5.1
  trainer trains a dataset written by LeRobot 0.6.1 at that profile (4 CPU steps, exit 0, loss 77 → 36), the worker's
  `_regenerate_train_config` reproduces the 29-key contract on it, and the API's preflight and feature rules accept it.
  No V1 dataset exists yet (`v1_studio` is not `recordable`), so the profile costs no migration if it lands before
  C5-01's first recording.
- **Summary.** Only the NATIVE ENGINE LOCK moves to `lerobot[dataset]==0.6.1` (corrected 2026-12-22 by gate
  `B-S7-061`: without that extra 0.6.1 has no `datasets`, `pandas` or `av` and cannot record; `deepdiff`, `psutil` and
  `pyserial`, which 0.5.1 brought in by itself, are named beside it); the training lock, the Modal inference
  app and `release/2.41`'s images stay on 0.5.1. The code is the paused port's (`docs/plans/2026-11-15-lerobot-061-av1/`,
  paused by the owner on 2026-11-16 during WP1): **WP1** (the server package runs on both 0.5.1 and 0.6.1: the wrapper's
  `encoder_kwargs` and `resume` classmethod, `data_manager.py`'s two import fallbacks and its resume through the wrapper,
  `dataset_card.py`'s `DatasetInfo`, `inference_manager.py`'s `predict_action` import, `record_fsm_smoke.py`'s
  frame-drop scenario; WP1's 0.5.1 fixture) and **WP3** (the recording encoder is ours: `record_profiles.py`; a dataset
  keeps its codec), rebased onto `main`. The port's RESUME note puts its resume refusal after D58's; with 2.41.6's
  record rule the order is **D14 → D58 → record rule → the codec refusal → D4** (and, when C5-01's deferred executor
  stamp is built, its refusal after the codec's). Three deliberate differences from the port:
  (1) `record_profiles.RECORD_PROFILES['h264']` has `preset 'veryfast'` (the port had none; OD-CAM-1), so the V1 records
  h264 yuv420p, `g` 2, CRF 21, `tune=psnr`, `preset=veryfast`, exactly what `lerobot-record
  --dataset.rgb_encoder.vcodec=h264 --dataset.rgb_encoder.crf=21 --dataset.rgb_encoder.preset=veryfast` writes.
  (2) **A resume keeps its DATASET's encoder profile (N6, OD-B4).** LeRobot 0.6.1's `resume()` encodes with the
  CALLER's encoder, default AV1 (reviewer B, read in 0.6.1), so the wrapper's `resume` always passes the profile read
  from the dataset's own `info.json` — and a dataset whose `info.json` names no encoder parameters (every dataset
  0.5.1 wrote) resumes with `record_profiles.RECORD_PROFILES['h264-crf30']`, 0.5.1's hard-coded CRF 30, `g` 2
  (fix round, m9); nothing is refused for a different CRF, preset or tune (reviewer B proved a CRF-30
  and a CRF-21 session concatenate bit-exactly through LeRobot, and Daten's engine rolls its files on an extradata
  change). The one refusal kept from the port's OD-7 is a codec this engine cannot encode, before
  `LeRobotDatasetWrapper` is built, with `record_texts_de.RESUME_CODEC_DE`. A Daten merge follows LeRobot's own rule
  (codec, pixel format, size and fps equal — today's `video` merge check, `v3_surgery._VIDEO_INFO_KEYS`).
  `CAMERA-DESIGN-2026-12-07.md` §4.3's „refuse a resume and a merge across encoder profiles like D58" is overruled.
  Every resume the recorder makes passes that profile: a Start on an existing dataset AND the fleet's per-episode
  checkpoint (F1, `finalize()` then `resume()` after each committed episode; C5-01 (ii)).
  (3) No WP2 (the five pins, the images, the training contract stay on 0.5.1), no WP6 and no WP7: the training and
  inference half waits for a 0.7.x port, gated on upstream PR #4692 (the epoch reset that makes 0.6.1's resume
  non-identical) and a GPU measurement of the spawned, persistent DataLoader (reviewer C).
  **The fence (owner N3: „a CI fence: 0.5.1 trains a 0.6.1-written fixture").** `native/tests/tools/make_v1_dataset_fixture.py`
  writes, with the native recorder on the engine lock, a small V1 dataset — two cameras, two episodes, 25 frames,
  at most 2 MB, the profile above — into `native/tests/fixtures/v1_dataset_061/`; `--check` regenerates it and compares
  its `meta/` and its decoded frames (never the MP4 bytes: an x264 build may differ). Two halves: (a)
  `RAS/cloud_training_api/app/tests/test_native_recorder_dataset.py` (python-tests, no CI edit): `dataset_preflight`'s
  content rules, `artifact_validation.dataset_policy_features` and `act_feature_rules` accept the fixture read from
  disk; (b) `native/tests/fence/test_lerobot051_trains_native_dataset.py`, run in a second, hash-locked environment
  (`native/packaging/requirements-reference-lerobot051.linux.lock`: LeRobot 0.5.1 without extras, `torch==2.7.0` and
  `torchvision==0.22.0` CPU, and the training lock's versions of the rest where they exist for CPU) on the proof
  workflow's Linux leg: the worker's own command line (as `training_handler` builds it; ACT, batch 2, 4 steps, CPU)
  exits 0 with a finite loss on the fixture, and `training_handler._regenerate_train_config` reproduces the dataset's
  training contract. `test/test_chunk_engine_parity.py` moves into that environment too (C4-01 acceptance (3): it pins
  `chunk_engine.py` against the Modal app's 0.5.1, and the engine environment no longer has 0.5.1). The fence's one step
  in `native-proof.yml` is a workflow edit: gate `OWNER-CI-EDIT` (approved in substance by N3; the edit is shown with
  the package, main file §7). **The reference lock is a hash lock like every other** (fix round, M6): its input
  `native/packaging/requirements-reference-lerobot051.in` is compiled by ONE new call in
  `.github/scripts/python_locks.sh` (`uv pip compile --generate-hashes` for CPython 3.12 manylinux x86-64 — the
  trainer's interpreter minor, `python:3.12.14-slim` — with the CPU torch index), `test_python_hash_locks.py`'s
  `LOCKS` gains the entry (so `test_the_calls` holds the script and the table equal), `ci.yml::python-locks` checks it
  like the others, and the fence step installs it with `--require-hashes --only-binary :all:` on a 3.12 interpreter.
  `test_lerobot_pin_lockstep.py` holds its `lerobot`, `torch` and `torchvision` versions equal to
  `modal_training/training-lock.txt`'s, the local version label aside (`2.7.0+cpu` against `2.7.0+cu126`).
  **q95 comes with this profile (OD-CAM-7, fix round m7):** the capture process's `CAPTURE_JPEG_QUALITY` (C4-10b) moves
  from 80 to 95 in THIS commit, so the tower's outside frame names `profile_id` `8b7f72cb250c`, and a native test
  holds `CAPTURE_JPEG_QUALITY == (95 if record_profiles.RECORD_PROFILES[record_profiles.DEFAULT_PROFILE]['crf'] <= 23
  else 80)`; a revert of this package takes both back together.
  **Rule §5 as amended (owner N3, 2026-12-11; the CLAUDE.md text lands in THIS commit), with its convergence trigger
  (E2E-21, 2026-12-15), which the amendment carries verbatim:** „When a LeRobot release contains the resume-order fix
  (PR #4692 or an equivalent, proven by `runpod_training/proof`'s resume comparison), ONE PR moves every pin site and
  the training lock to that version.“ Rule §5 gains: „The native
  app's engine lock may name a newer LeRobot than the training, inference and WSL sites (today 0.6.1, for the recorder
  and Daten), only while it writes datasets of codebase `v3.0` and the cross-version fence passes: the 0.5.1 trainer
  trains, and the API's preflight accepts, a dataset the native recorder wrote (`native/tests/fence/`,
  `cloud_training_api/app/tests/test_native_recorder_dataset.py`)." `test_lerobot_pin_lockstep.py` holds the five sites
  and the training lock at 0.5.1 and the engine lock at the version its new constant `NATIVE_RECORDER_LEROBOT` names,
  and fails when either fence file is missing.
  **Accepted, not changed (OD-CAM-6, reviewer D):** the 0.5.1 trainer decodes through PyAV's direct yuv420p → rgb24
  conversion, which darkens the channels by about 1.1–1.8 levels (1/11 of the noise floor in the proxy); no
  compensation; re-measured with the 0.7.x port.
- **dependsOn** C4-05b · **externalGates** `B-S7-061` (spec B's S7 re-run on GitHub's Windows image with THIS lock —
  reviewer C's §8 item 6: LeRobot 0.6.1's ranges on cp313 `win_amd64` are an ASSUMPTION until then; spec B's harness
  runs it on a `spike/stack-*` branch), `OWNER-CI-EDIT` (the fence's step), `PROOF-RUN`
- **layers** 5 (the recorder and Daten on the new lock), native-engine (the lock), native-capture (one constant,
  `CAPTURE_JPEG_QUALITY`), 7 (one API test), CI (one step), `CLAUDE.md` (Rule §5's sentence)
- **files.may** `native/packaging/requirements-engine.*.lock` and their inputs,
  `native/packaging/requirements-reference-lerobot051.linux.lock` and its input,
  `PKG/data_processing/lerobot_dataset_wrapper.py`, `PKG/data_processing/data_manager.py` (WP1's two imports and the
  resume call, WP3's two hunks, the codec refusal's place in the resume order — not the FSM),
  `PKG/data_processing/dataset_card.py`, `PKG/data_processing/record_profiles.py` (new),
  `PKG/data_processing/record_texts_de.py` (`RESUME_CODEC_DE`), `PKG/inference/inference_manager.py` (WP1's import),
  the server tests the port's WP1 and WP3 name (`test_lerobot_version_tolerance.py`, `test_host_lerobot.py`,
  `test_record_profiles.py`, `test_lerobot_dataset_wrapper.py`, `test/host_lerobot.py`), `SRV/test/test_resume_refusal_order.py`
  and `SRV/test/test_merge_across_profiles.py` (new),
  `.github/scripts/record_fsm_smoke.py` (WP1 step 5; the native smokes run it), `native/tests/tools/make_v1_dataset_fixture.py`,
  `native/tests/fixtures/v1_dataset_061/**`, `native/tests/fence/**`, `native/tests/test_stack_lock.py`,
  `RAS/tests/test_lerobot_pin_lockstep.py`, `RAS/cloud_training_api/app/tests/test_native_recorder_dataset.py`,
  `.github/workflows/native-proof.yml` (the fence's step only; `OWNER-CI-EDIT`), `CLAUDE.md` (Rule §5's sentence only),
  fix round: `native/packaging/requirements-reference-lerobot051.in`, `.github/scripts/python_locks.sh` (the one call),
  `RAS/tests/test_python_hash_locks.py` (the `LOCKS` entry), `native/capture/edubotics_capture/bridge.py`
  (`CAPTURE_JPEG_QUALITY` only), `native/tests/test_capture_quality_follows_profile.py`
- **files.mustNot** `RAS/modal_training/**` (the training lock and the worker), `RAS/runpod_training/**`,
  `RAS/modal_inference/**`, `RAS/docker/**`, `PKG/communication/capture_timeline.py`, `daten/**` beyond what WP1 names,
  every file of `release/2.41`
- **testCommands** T-NATIVE (`tests/test_stack_lock.py tests/fence/`), T-SERVER on the engine lock, the fence in the
  reference environment, T-CLOUD (`-p "test_native_recorder_dataset.py"`), T-DEPSFREE (`-p "test_lerobot_pin_lockstep.py"`,
  `-p "test_python_hash_locks.py"`), `bash .github/scripts/python_locks.sh check`, C4-05b's recorder and Daten smokes on
  the engine lock
- **acceptance** (1) The engine lock pins `lerobot==0.6.1`, asked for with its `dataset` extra, and no `torchcodec`; the recorder closure
  imports none of C4-01's excluded packages (`test_stack_lock.py`). (2) The server suite on the engine lock has 0
  failures, every skip in the registry or an existing `importorskip`; the port's tier-H tests pass there, and the same
  files pass on 0.5.1 in the reference environment (WP1's both-versions promise, the port's tier I). (3) A dataset the
  C4-05b recorder smoke writes on the engine lock has `codebase_version` `v3.0`, and per camera `video.codec` h264,
  `video.pix_fmt` yuv420p, and the encoder's CRF 21, `g` 2, `preset` veryfast and `tune` psnr read from each MP4's x264
  options SEI (x264 writes its settings into the first access unit; read with PyAV) — and, where 0.6.1 writes them,
  equal in `info.json`.
  (4) N6: WP1's 0.5.1 fixture (CRF 30; its `info.json` names no encoder parameters) resumed on the engine lock gains
  episodes whose MP4s' x264 options SEI reads `crf=30.0` — its own profile — and LeRobot loads every episode; a dataset of a codec this engine cannot encode is refused with `RESUME_CODEC_DE` and
  zero calls of `LeRobotDatasetWrapper.__init__`, `.resume`, `LeRobotDataset.resume` and
  `LeRobotDatasetMetadata.__init__` (the D58 test's counting); a CRF-21 and a CRF-30 dataset merge in Daten, `verify`
  passes and LeRobot loads the result (`test_merge_across_profiles.py`). (5) The fence: halves (a) and (b) green; `make_v1_dataset_fixture.py --check`
  green — `meta/` compared exactly (apart from the file sizes the MP4s give), the decoded frames with a tolerance,
  because x264 builds differ: per frame and channel a mean absolute difference ≤ 2 levels against the committed
  fixture's decode. (6) `SRV/test/test_resume_refusal_order.py`: one dataset per refusal — D14, D58, record rule, codec, D4 — is
  refused by exactly its own rule in that order, each with zero LeRobot calls. (7) `test_lerobot_pin_lockstep.py` is
  green with the engine lock at 0.6.1, and red when either fence file is deleted or any of the five sites or the
  training lock names 0.6.1 (both proved by mutation inside the test), and red when the reference lock's `lerobot`,
  `torch` or `torchvision` differs from the training lock's (the local label aside); `test_python_hash_locks.py` is
  green with the reference lock in `LOCKS` and `python_locks.sh check` finds it current. (8) Rule §5 carries the
  sentence above. (8b) `test_capture_quality_follows_profile.py`: `CAPTURE_JPEG_QUALITY` is 95 with the CRF-21
  default profile and would be 80 with `h264-crf30` as the default. (9)
  The disk floors are re-derived for the V1's two cameras at the new byte rate (reviewer B: today's real pair rate
  0.206 MB/s, ×1.2–2.0) against the 1 MB/s the floors plan with; the numbers go into C5-01's notes, and the floors
  (3 GB, 1 GB) change only if the arithmetic breaks them (none expected).
- **Failing tests** `native/tests/fence/test_lerobot051_trains_native_dataset.py::test_the_051_trainer_trains_what_the_native_recorder_wrote`
  (red today: no fixture, no reference environment) and `SRV/test/test_record_profiles.py::test_the_h264_profile_is_crf21_psnr_veryfast`
  (red today: no `record_profiles.py`).
- **risk** high · **lenses** correctness, delivery, regression

## C5-01 — The V1 records: profile flags, the wrist camera role, the recorded action, source-stamped arm data
- **Shipped before this package (release 2.41.6, `v2.41.6` = `f7237491`; owner D1–D13; main file §15 IDEA-C2;
  revision 7, CONFIRMED by reading the code at `7822a590`).** The recorder already decides every frame by
  `capture_timeline.observation_at` through `GridSampler` (`EDUBOTICS_RECORD_RULE`, default `grid`; `phase` =
  `SlotSampler`, the rollback of today's product). `GridSampler(fps, cameras, leader_stamped=False)` already takes
  `leader_stamped` and applies its first two effects (the leader read with `_newest_le`, its gap timeline on the raw
  times; `test_grid_sampler.py::test_a_stamped_leader_is_taken_by_its_own_time`). A `grid` session stamps its dataset
  (`record_rule.write_stamp`, `meta/edubotics_record_rule.json`); a resume across rules is refused after D14 and D58
  and before D4 (`DataManager.check_lerobot_dataset`); Daten's ninth merge check is `record_rule`; inference has no
  pairing step. **Left for this package:** the flag at the node's construction site and `TakeIntegrity`'s gap-rule
  half (below). `SlotSampler` is NOT touched: the native app records `grid` only (owner OQ-C3 = no; revision 7, owner
  answers 2026-12-06), and 2.41.6's N5 removes it later.
- **Deferred: the executor stamp (owner MD9, 2026-12-02; research §5 „Datasets", critic M8 c).** A dataset should
  not be resumed across executor configurations, but no V1 dataset can exist until a leader ships (O4, R6), so this
  package does not build the stamp now (main file §5, with that trigger). When it is built, the rule is decided: the
  stamp carries the **motion parameters only** — the register table per mode, `BP_TRACKER` on or off, the hash of the
  per-joint limit table, the generator rule's version — and **never the firmware build** (a build in the stamp would
  refuse every resume after any firmware update); a resume across two different stamps is refused like D3 and D58,
  and Daten gains a **tenth** merge check like `scene_camera` (the ninth, `record_rule`, shipped in 2.41.6; MD9's
  „ninth" predates it — a count, not a change of the decision); its resume refusal sits after the record-rule refusal
  and before D4 (today D14 → D58 → record rule → D4). **Seam (spec B revision 7, S3):** the stamp also carries
  `firmware_info().features` bit 0 (the board's compiled `BP_TRACKER`) and the effective teachers' limit
  `tracker_scale_pct` (spec B §8.3 `config_tighten`, owner question O-V5 of spec B), both inside its limit-table hash.
- **Summary.** `_V1_STUDIO`: `recordable`, `editable`, `trainable`, `has_leader` true (`inferable` is set by C5-07,
  together with the other-robot refusal — revision 7),
  `follower_only` false, `display_name_de` „V1", a `help_de` without „Nur für Roboter Studio";
  `camera_roles=('scene','gripper')`. **These are the PROFILE's flags: the V1 family can have a
  leader. Whether THIS kit has one is the arm link's verdict** (owner R6; C4-09, C5-02) — a kit
  without a leader starts, activates, runs programs and Cloud-Inferenz, and is refused only where a
  leader is needed. `config/v1_studio_config.yaml`: the `gripper` camera and
  observation, and two new list parameters: `leader_action_topic: [/leader/action]` and
  `engine_stamped_sources: [follower, leader]` (read by `init_ros_params` like the existing ones;
  absent in the OMX config = today's behaviour).
  **The leader source.** When the config names `leader_action_topic`, `Communicator`'s LEADER SOURCE
  subscribes there (a `JointTrajectory` with a header), while `joint_publishers` keeps publishing
  the command rail.
  **The clocks (SPEC-B §8.7; `ClockMap` and `SourceHistory` are NOT edited).** For a source kind
  listed in `engine_stamped_sources`, the message's header stamp IS the sample's time on the
  engine's `time.monotonic()` clock; the arm bridge put it there — for the follower from the
  unchanged `ClockMap` fed the arm link's `arrival_mono_ns` and `board_us` (C4-09's `state.py`), for
  the leader action `(request_mono_ns + arrival_mono_ns) / 2`. `Communicator` appends such a message
  as `_append_history(source, t, 0.0, msg)` with `t = _stamp_seconds(msg)`: the history's arrival AND
  time are the sample's own time (with stamp 0 the unchanged `ClockMap` answers its arrival
  argument). The engine's receipt time is used for neither. A stamp that is 0, not finite, or more
  than `ENGINE_STAMP_FUTURE_TOL_S = 0.005` ahead of `time.monotonic()` is not trusted: that message
  takes today's path (arrival = receipt, stamp 0) and a counter rises, reported in the take's
  English `capture take` line. `_note_arrival` and `_follower_last_arrival_mono` keep the engine's
  RECEIPT time: the source-stop rule and the stale-readback rule judge delivery, as today.
  **The sampler (revision 7: written against 2.41.6).** `GridSampler(fps, cameras, leader_stamped=False)` exists
  and does effects 1 and 2 (the leader read with `_newest_le`, not `_newest_le_backdated` — its times are real,
  back-dating would move them; its gap timeline on the plain times). Add the third:
  `TakeIntegrity(cameras, fps, gap_threshold_s=SOURCE_GAP_S, *, leader_stamped=False)` — KEYWORD-only, because the
  third positional parameter is `gap_threshold_s`. With `True`, `gap_source` counts a leader gap WITHOUT the
  follower-delivery discount: that discount exists because a server stall delays an UNSTAMPED leader, while a stamped
  leader's gap is a real hole — and with an engine-stamped follower its `follower_arrival` IS the sample timeline, so
  the discount would swallow a real leader hole (CONFIRMED by a probe with the real module, revision 7: a 0.30 s
  leader hole plus a 0.15 s follower hole → `gap_source() → None` today). Neither sampler is edited (OQ-C3; revision
  7, owner answers 2026-12-06):
  `GridSampler(fps, cameras, leader_stamped=False)` already takes the keyword, so
  `test_grid_sampler.py::test_grid_sampler_overrides_only_the_rule` passes unedited. The node passes
  `leader_stamped = 'leader' in engine_stamped_sources` to `GridSampler` and to `TakeIntegrity` at its one
  construction site (`init_robot_control_parameters_from_user_task`, today
  `(GridSampler if rule == 'grid' else SlotSampler)(self._record_fps, cameras)` and
  `TakeIntegrity(cameras, self._record_fps)`); the `SlotSampler` branch stays as it is — on the native app the rule is
  always `grid`, because `EDUBOTICS_RECORD_RULE` is RETIRED (C4-08a), and today's `phase` tests keep running it.
  `init_ros_params` refuses a config that lists `follower` but not `leader` in `engine_stamped_sources` while a leader
  source exists.
  **Subscription depth (revision 7).** The subscriptions of the sources in `engine_stamped_sources` are created with
  depth `JOINT_HISTORY_LEN` (256), not `SENSOR_QOS_DEPTH` (32): the runtime keeps only the newest `depth` messages of
  a subscription whose executor is blocked (Appendix 1 R9a), and 32 is 0.32 s of a 100 Hz source — a backlog the
  board's stamps would otherwise preserve is cut before the callback.
  **The arm bridge** publishes `/leader/action` from `on_leader` (the client's reader thread,
  non-blocking): a one-point `JointTrajectory`, `joint_names` the six V1 names, `positions` = spec
  B's `LeaderSample.action_rad` — the mapped leader reading BEFORE any clamp — and `header.stamp =
  (request_mono_ns + arrival_mono_ns) // 2` nanoseconds as `sec` / `nanosec`; only while
  `on_teleop_state` says `ON`, never in `PREPARED`, where samples already flow.
  `init_ros_params` drops the `gripper` camera when `EDUBOTICS_WRIST_CAMERA != '1'`. **The station's
  side of that setting (F-25):** `POST /api/system/wrist-camera {"enabled": bool}` (the PC's own window
  only; refused while the robot tier is up) stores `wrist_camera` in the kit state, and the station's
  `robot_profiles[].camera_roles` row is the profile's roles MINUS `gripper` while the setting is off —
  so the System page never offers a role the robot tier will not subscribe (RC-6's checkbox).
  START_RECORD is refused with `record_texts_de.TELEOP_OFF_START_DE` while teleop is off, and with
  `record_texts_de.LEADER_MISSING_START_DE` („Zum Aufnehmen brauchst du einen Leader-Arm. An diesem
  Roboter ist keiner angeschlossen.") while the teleop state says the kit has no leader (owner R6).
  **Revision 10 (owner N5, N6 and OD-B1, 2026-12-11; reviewer B's OD-B3, OD-B4 and OD-B1).**
  (i) **The timing column (N5).** Every frame of a V1 dataset carries ONE float32 feature `edubotics.timing`, outside
  the `observation.*` and `action` names, so LeRobot's `dataset_to_policy_features` and the API's
  `artifact_validation.dataset_policy_features` skip it (reviewer B, read) and ACT trains as without it; the key
  matches `v3_surgery.FEATURE_KEY_RE`. Its values per frame: `slot_s` (the slot instant `g` minus the take's run entry),
  `state_age_s` and `action_age_s` (`g` minus the chosen follower and leader sample's time), then for every camera in
  the profile's `camera_roles` order `image_age_s` (`g` minus the chosen frame's time) and `repeat` (1.0 when that
  camera's chosen frame is the one chosen for the previous slot, else 0.0); the names in `info.json`'s
  `features['edubotics.timing']['names']`. The node computes it in `_record_decided_slots` from the slot decision (it
  names each chosen sample, whose `t` the history holds); `GridSampler` and `SlotSampler` are not edited (OQ-C3). It is
  written only where the robot config names `record_timing_column: true` (`v1_studio_config.yaml`); an OMX dataset gets
  no such column (a feature change: D4 would refuse resuming every old OMX dataset). Seven floats with the wrist camera,
  five without — the camera set differs then anyway, so D4 already tells the two apart. The training contract and the
  fence see it from the first V1 dataset (C5-00's fixture is regenerated with it).
  (ii) **The per-episode checkpoint on the native stack (OD-B1).** The fleet's F1 (2.41.10: after every committed
  episode `finalize()`, then `resume()` through LeRobot's public API, so a hard end keeps every committed episode;
  Daten's „Reparieren"; the crash marker then means „a take may be lost", judged by `integrity`) is written on `main`
  first, in the shared `DataManager`, the wrapper and `library.dataset_state` (gate `F1-MAIN`). This package proves it
  on the native stack, whose resume (C5-00) passes the dataset's own encoder (N6).
- **dependsOn** C4-11, C5-00 (revision 10) · **externalGates** `F1-MAIN` (revision 10: the fleet's per-episode checkpoint on `main`), `B-BENCH-TELEOPLAG` (O8; its bar is set against the OMX
  teleop-lag baseline, which still exists), `B-S11-XPROC` (spec B's S11 proves on Windows that two
  processes' `time.monotonic_ns()` are one clock — the premise of every stamp above), `B-S11`, `O4`
  (mapping; revision 11: decided by the owner on 2026-12-12 — the identity in calibrated joint space, nothing stored
  per kit — so the gate is the built leader of `LEADER-DESIGN-O4.md` past its benches; the dataset stamp carries NO
  leader field: the action is defined in follower radians and every leader shares one map, and a future non-identity
  map would put its hash into MD9's stamp), `O5-geometry`, `B-S13`
- **layers** 5, native-engine, 2/3 (the two thin registries until C7-06)
- **files.may** `PKG/robot_profiles.py`, `SRV/config/v1_studio_config.yaml`,
  `PKG/communication/communicator.py`, `PKG/communication/capture_timeline.py` (ONLY `TakeIntegrity`'s
  `leader_stamped` keyword and its gap rule; `SlotSampler` and `GridSampler` are not edited — OQ-C3),
  `PKG/physical_ai_server.py` (`init_ros_params`' parameter list, the two constructor calls, the START_RECORD refusal;
  revision 10: `_record_decided_slots`' timing hand-over), `PKG/data_processing/data_manager.py` (revision 10: the
  `edubotics.timing` feature of a dataset whose config names `record_timing_column`, and the frame's value — not the
  FSM), `SRV/test/test_record_timing_column.py`, `native/tests/smokes/**` (the hard-end scenario),
  `native/tests/fixtures/v1_dataset_061/**` (regenerated),
  `PKG/data_processing/record_texts_de.py`, `native/engine/edubotics_robot/arm_bridge/leader_action.py`,
  `RAS/gui/app/constants.py` and `RAS/pi_agent/constants.py` (the `v1_studio` rows, kept in lockstep),
  `native/engine/edubotics_station/system_api.py` (the `wrist-camera` route and the profile row),
  `kit_state.py`, `MGR/src/pages/SystemPage.js` (RC-6's „Handgelenk-Kamera" checkbox only),
  `native/tests/test_clock_jump.py` (the recorder's half), `native/tests/characterisation/t04_*`, the
  tests of all of them, `SRV/test/test_board_stamps_keep_spacing.py`,
  `SRV/test/test_recorded_action_is_the_leader_reading.py`, `native/tests/test_leader_action.py`,
  `native/tests/test_two_process_clock.py`
- **files.mustNot** `capture_timeline.py::SlotSampler` and `::GridSampler` (OQ-C3), `::ClockMap` and `::SourceHistory`
  (a test hashes the two class bodies against today's text), `SRV/config/omx_f_config.yaml`, `PKG/safety/**`,
  `PKG/workflow/**`, `PKG/data_processing/data_manager.py`'s FSM
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_robot_profile_lockstep.py"`, `-p "test_record_r5_lockstep.py"`),
  T-NATIVE (`tests/test_leader_action.py tests/test_two_process_clock.py`), T-REACT
- **acceptance** (1) With the OMX config nothing changes: the golden record tests,
  `test_capture_timeline.py`, `test_grid_sampler.py`, `test_inference_observation_rule.py`,
  `test_record_slot_tick.py` and every `test_record_rule*.py` (server and `RAS/tests`) pass unedited, and the
  samplers' default arguments reproduce today's decisions on the existing fixtures. (2)
  `test_board_stamps_keep_spacing.py`: 100 Hz follower messages whose stamps are 10 ms apart, published through the
  runtime while the sensor executor is blocked for 0.3, 0.8, 1.5 and 3.0 s, sit in the history 10 ± 1 ms apart; on
  today's path the 0.8, 1.5 and 3.0 s cases collapse (the negative control; 0.3 s stays inside `ClockMap.MAX_LAG_S`).
  (3) A take recorded from the fake link stores, for every frame, `action == mapped leader reading` at the newest
  leader sample at or before the frame's slot instant `g` (the decision's `r` under the default `grid` rule) — also
  when the link reports that the SENT goal was clamped (the fake clamps joint 3; the dataset must not show the
  clamp). (4) Stalls of the RECORD TICK alone (`_record_cb_group` blocked, sensor delivery on time) of 0.5, 1.0 and
  2.0 s produce no `gap_source()` verdict and lose only the slots `CATCHUP_MAX_S` gives up; a whole-robot-tier stall
  of 0.3 s produces neither. A stall longer than a ring's span (`CAMERA_HISTORY_LEN` 64 ≈ 2.1 s at 30 Hz,
  `JOINT_HISTORY_LEN` 256 = 2.56 s at 100 Hz), or a whole-tier stall that the capture sender's latest-frame-wins rule
  turns into missing frames, is a real loss and re-records, as today (revision 7: the spec's earlier „3.0 s, no
  re-record" cannot hold — probes with the real module give `('camera','scene')` at 3.0 s whatever the stamps); a
  REAL leader hole of 0.3 s (the fake link sends no leader
  sample) re-records the take, also while follower samples are missing for 0.15 s at the same time.
  (5) A stamped leader sample is never moved: with jittered stamps (two samples 1.5 ms apart) the
  chosen action's time equals the sample's stamp. (6) A stamp 20 ms in the future is not used and
  is counted. (6b) Every stamping process (engine, arm link, capture) runs CPython ≥ 3.13; on the Windows leg
  `time.get_clock_info('monotonic').resolution <= 1e-6` (3.13 moved `monotonic` to QPC; 3.12 had 15.6 ms). (7) Teleop off → START answers `TELEOP_OFF_START_DE`; a kit without a leader →
  `LEADER_MISSING_START_DE`; in both cases nothing is claimed and no dataset is created; teleop
  turning off during a take ends the session by the existing source-stop rule naming the leader. (8)
  Two processes' `time.monotonic()` readings taken around one pipe round trip differ by less than the
  round trip, on every CI leg. (9) `test_system_api_contract.py`: with `wrist_camera` off the station's
  profile row is `camera_roles: ["scene"]` and `POST /cameras/roles` refuses `gripper` in German; with
  it on, both roles; the route is refused from a lan session and while the robot tier is up. (10)
  `test_clock_jump.py` (this package's half): the monotonic clock jumps 60 s between two record ticks
  → the session ends like a stopped source (the saved episodes finalized, one German sentence), the
  sampler decides at most `MAX_SLOTS_PER_TICK` slots and gives the overdue ones up — no burst of
  frames, no burst of encoder work. (11) Revision 10, `SRV/test/test_record_timing_column.py`: a take from the fake
  link (two cameras, one at 29.5 fps so it repeats) stores `edubotics.timing` on every frame, seven floats, `slot_s`
  rising by 1/fps (float32), every `image_age_s` equal to the decision's `g − t` within float32 precision, `repeat`
  1.0 exactly on the frames the decision repeated; the OMX config writes no such feature and the golden record tests
  pass unedited; the Daten smoke's delete, split and merge on a dataset with the column pass `verify`. (12) Revision
  10, the hard end (reviewer B's H1 on the fake stack, through C4-05b's smoke harness on C5-00's lock): record two
  episodes and finish; Start the same name and record two more; SIGKILL the robot tier during the third take → after
  a restart all four saved episodes load and decode in LeRobot, and a Start resumes the same name. (13) Revision 10:
  C5-00's fence fixture, regenerated with the column, still passes both halves of the fence; a resumed V1 dataset
  keeps its profile (N6).
- **Failing tests** `SRV/test/test_board_stamps_keep_spacing.py::test_a_three_second_engine_stall_keeps_the_spacing`
  — CONFIRMED red on today's path by my probe with the real `SourceHistory`: after stalls of 0.8,
  1.5 and 3.0 s the burst's smallest spacing is 0.005 ms, and it stays 9.998–10.003 ms when the
  history is fed the sample's own time (`scratch/architect-C/probes/board_stamp_probe.py`). And
  `SRV/test/test_recorded_action_is_the_leader_reading.py::test_a_clamped_goal_is_not_what_is_recorded`
  (red today: the V1's leader source IS the rail, `v1_studio_config.yaml`
  `leader:/leader/joint_trajectory`, CONFIRMED). Why `leader_stamped` exists: the same probe shows
  today's `_backdated` moving 32 of 400 correctly stamped leader samples by up to 8.5 ms.
- **Default / alternative.** Default: relay in the arm link, leader samples stamped by the arm link.
  If the teleop-lag bench fails and the owner's fallback applies (leader on the HAT's bus, teleop on
  the board): `/leader/action` is fed from the board's state frame and its stamp goes through the
  follower's mapping (board time); nothing above `leader_action.py` changes. If `B-S11-XPROC` fails
  on Windows: `arm_bridge/clock_offset.py` (then a file of this package) estimates the offset
  between the two processes per connection with an IPC round-trip bracket and adds it before the
  mapping; the estimate's bound joins the teleop-lag record.
- **risk** high · **lenses** correctness, delivery, regression

## C5-02 — Teleop is a state: activation `home → sync → teleop`, the gates re-keyed, link loss
**The gap in the leader's rows (B11, 2026-12-27) is known, tested, and has no rule.** When the rows pause and come again the follower
goes to the new one at once: 33° after 0.3 s, 72° after 0.8 s (simulated); from 1 s on the board ends the teleoperation. The owner
decided „executed as is" (PLAN §2.4), and a limit would end a lesson at every short stand-still. What counts is the arm link's own gap,
for it reads the leader in a process of its own at high priority, and the robot tier's stand-stills are not in it: 10 ms apart, 27 ms at
most for 99 of 100, 30 ms at the longest beside other suites on a Mac; not measured on a school PC. The owner says before a release
with teleoperation whether it stays so. `teleop_on()` names the `stops` of the reading the activation judged, like every order
(appendix protocol §2), and `stopped_since` there is a start that was overtaken, not a fault of the leader.
**„Leader prüfen“ (E2E-20, 2026-12-15; owner O4 Q3, `LEADER-DESIGN-O4.md` §6.6) is in this package:** a read-only
check on the System page with the leader in its printed holder: PREPARE's reads (the fingerprint and one sample;
no motion, nothing written), the mapped pose compared with HOME at 0.05 rad per joint, B11's provisioning record
as data; the three German sentences of §6.6. No calibration step for students.
- **Summary.** The arm bridge publishes the latched `/edubotics/teleop_state`
  (`{"v":1,"teleop":bool,"leader":"ok"|"absent"|"lost","reason":…,"seq":n}`), subscribed on the sensor
  node (the ONE added subscription is created in `CollisionMonitorMixin._init_collision_monitor`,
  before that method's `collision_enabled` early return — CONFIRMED there, line 307 — and only for a
  profile whose config names `leader_action_topic`). **A kit without a leader (owner R6, Rule §2; seam §8):** `teleop_prepare()` answers
  `leader_absent` at once — activation is then `home` only and ends `active` with teleop OFF (never
  `failed`); programs, jog, hand-guide and Cloud-Inferenz work as on any V1 with teleop off;
  `leader-enable` answers 409 with spec B's sentence for `leader_absent`; recording is refused
  (C5-01); a leader plugged in later (`leader_ok`) makes `leader-enable` available without a restart.
  `CollisionMonitorMixin.leader_appears_active()` answers that state for a profile whose config names
  `leader_action_topic`, and today's freshness rule otherwise — so the five node call sites and the
  trip gate change by ONE predicate. Activation becomes `home → sync → teleop`. The sync glide is a
  NODE operation, because the planner, the arm model and the tower guard live there: a new mixin
  `PKG/guarded_glide.py::GuardedGlideMixin` gives the node `run_guarded_glide(target_full, label_de)`,
  which is the manual home glide (`_run_manual_home_glide` / `_plan_manual_home_legs`) with the target
  as a parameter: the same transient manual claim under `_mode_lock`, the same floor-checked ladder
  (`home_planner.plan_floor_checked_home_route(ctx, q_start, target, …, tower=…)`, CONFIRMED to take an
  arbitrary target), the same tower rung, slow peak velocity, stop handling and German refusals. It is
  NOT a service (rosbridge cannot reach it); the arm bridge, which runs in the same process, calls it
  with `teleop_prepare()`'s `leader_action_q` as the target — all six joints, the claw included,
  because spec B's `teleop_on()` refuses unless every one of the six is within the handover bound (spec B B14's C1:
  0.30 rad while every register cell is 50, 0.10 rad at `Acceleration` 254 without the tracker) and the PREPARE is
  at most 10 s old. **Revision 10 (owner N2; reviewer E's C2):** the glide is planned only from a STILL leader —
  every joint of `TeleopPrep.leader_speed_rad_s` at most `LEADER_STILL_RAD_S` 0.05 rad/s; otherwise the bridge shows
  `LEADER_HOLD_STILL_DE` („Bitte den Leader-Arm ruhig halten.") and prepares again, for at most
  `LEADER_STILL_WAIT_S` 5 s, then activation fails with „Bitte den Leader-Arm ruhig halten und erneut aktivieren."
  Both values are ASSUMPTIONS (fix round): spec B's X12 records the PREPARE estimate for the real leader at rest on
  the table and held still by a student's hand, and the owner signs the bar and the wait from it (the estimator reads
  up to 0.036 rad/s for uniform ±2-tick noise and up to 0.075 for Gaussian σ 2 ticks, so 0.05 may be too tight).
  After the glide it prepares again and calls `teleop_on()`; a `teleop_not_synced` (the leader moved meanwhile)
  repeats PREPARE + glide + `teleop_on()` at most TWICE more (`SYNC_RETRIES` 2; revision 9 had one), each with
  `LEADER_HOLD_STILL_DE`, then activation fails with the same sentence. `/api/system/roboter-studio/leader-disable` calls `teleop_off()` at once;
  `leader-enable` is the student's action that runs sync + start. `on_teleop_state(LOST, code)` —
  whatever latch ended the mode: the board's `teleop_lost` / `link_lost`, a collision trip
  (`collision`, C5-03's flow), the HAT's BOOT key (`stop_key`, owner R4), or `tracking_stop`,
  `runaway`, `servo_torque_lost`, `bus_fault` (spec B's revision 4, final: EVERY latch set in TELEOP
  ends it and is reported as `LOST` with that code) — publishes one German notice with the code's
  sentence;
  the bridge calls `clear_latch` only inside `leader-enable` or a new activate, never on its own.
  **The page side (RC-13, F-22):** `leader-enable` MOVES the follower (the sync glide) where today's
  click moves nothing, so `LeaderToggle.jsx` gets station wording that announces the glide with a
  countdown, drops the „Aktiviere den Roboter auf der Startseite …" toast and keys its overlay to the
  bridge's `busy` and the teleop state; **RC-15:** the Aufnahme page names a missing leader instead of
  telling the student to switch on a toggle that is hidden.
- **dependsOn** C5-01 · **externalGates** `B-BENCH-LINKLOSS`, `OWNER-SIGNOFF-TELEOP-GATES`
  (PLAN §2.4: link loss in teleop, resume rule, sync glide guarded — each in principle, conditional on
  its bench), `RIG-V1-HAT`
- **layers** native-engine, 5, 8, 9 (the gates' consumers)
- **files.may** `PKG/safety/collision_monitor.py` (`leader_appears_active`, and the one subscription in `_init_collision_monitor`; nothing else),
  `PKG/guarded_glide.py` (new), `PKG/physical_ai_server.py` (ONLY: the mixin in the class bases, and
  `_plan_manual_home_legs` gaining an optional `target` whose default reproduces today's call),
  `native/engine/edubotics_robot/arm_bridge/teleop.py`, `activation.py`, `sync_glide.py`,
  `native/engine/edubotics_station/system_api.py` (the three roboter-studio routes),
  `native/engine/edubotics_robot/texts_de.py`, `native/tests/test_teleop_gates.py`,
  `native/tests/test_sync_glide.py`, `native/tests/test_link_loss_flow.py`,
  `SRV/test/test_collision_workflow_gate_c1_high6.py`, and exactly the React files of RC-13 and RC-15
  with their tests (`MGR/src/components/Workshop/LeaderToggle.jsx`,
  `MGR/src/components/Record/model/problems.js`, `recordCopy.js`)
- **files.mustNot** the five leader-gate call sites in `PKG/physical_ai_server.py` (`_cloud_leader_active`,
  `_manual_leader_blocks`, `workshop_record_callback`'s `start_leader`, `_leader_teach_sample`,
  `_launch_workflow`; a test asserts their text is unchanged), `PKG/workflow/home_planner.py`,
  `PKG/workflow/fixture_guard.py`, every other file under `MGR/**`
- **testCommands** T-NATIVE (the three files), T-SERVER, T-REACT, T-ESLINT
- **acceptance** With teleop on, each of these answers its existing German refusal and sends nothing
  to the link: a real `/workflow/start`; `/edubotics/cloud_inference/start` (a RUNNING cloud run is
  ended within 1.0 s plus one tick period of teleop turning on — the check runs on the first tick at least 1.0 s
  after the previous one, `run.last_leader_check`); `/workshop/jog` (incl. mode `home`); `/workshop/hand_guide`
  on; `/workshop/record` `start`; `/workshop/replay`. `start_leader` REQUIRES teleop on. NOT gated,
  each asserted: a simulator `/workflow/start`, `hand_guide` off, `/workshop/capture_pose`,
  `/workshop/mark_destination`. A sync glide the tower guard or the floor refuses moves nothing, and
  activation ends `failed` with the planner's German sentence. `teleop_on()` is never called without a
  PREPARE of the same attempt; a `teleop_not_synced`, `teleop_prepare_stale` or `leader_out_of_range`
  answer ends the attempt with the code's sentence;
  teleop state `LOST` is never left except through `leader-enable` or a new activate.
  **`test_teleop_gates.py::test_a_kit_without_a_leader_activates_to_home_and_runs_a_program`** (owner
  R6): with `leader_absent` the activation sends exactly the home glide and ends `active`, the teleop
  state reads `teleop: false, leader: "absent"`, a real `/workflow/start`, a jog, hand-guide on and a
  Cloud-Inferenz start are NOT refused by the leader gates and reach the link, `leader-enable` answers
  409 with spec B's sentence and calls no `teleop_on`, START_RECORD answers
  `LEADER_MISSING_START_DE`; a later `leader_ok` makes `leader-enable` run sync + start.
  `LeaderToggle.station.test.jsx` (RC-13): in station mode the reconnect dialog names the glide and
  counts down, „Abbrechen" sends nothing, no Startseite toast is shown, the overlay clears when the
  bridge stops answering `busy` and shows a refusal's `message`; the Pi and Windows renders are
  byte-equal to today's (snapshot). `problems.test.js` (RC-15): `bridge.hasLeader === false` →
  `leaderMissing`; `followerOnly` with a leader → today's `leaderOff`.
  **A leader that is not limp is shown, never repaired** (SPEC-B §8.4; the leader is provisioned
  with `Max_Torque_Limit = 0`, owner Q-B2, and the arm link checks it before every PREPARE): a
  `teleop_prepare()` refused with `leader_fingerprint` (`fp_code` 209 `max_torque` or 218
  `torque_limit_ram`) or `leader_torqued` ends activation `failed` and answers `leader-enable` 409,
  both with exactly spec B's sentence from `texts_de.sentence(code, **params)`, parameters filled by
  spec B (for 218 it names the servo and asks to switch the leader's own supply off and on again — revision 11: 6 V on
  a barrel plug, owner 2026-12-12; spec B's sentence names it so —,
  SPEC-B appendix protocol §4.3); the same sentence stands in the leader row of the System page's
  `/status` (C4-09's generic path). The engine sends nothing to
  the leader, offers no retry loop and adds no sentence of its own
  (`test_teleop_gates.py::test_a_leader_that_is_not_limp_fails_activation_with_spec_b_s_sentence`,
  parametrised over the three codes).
  Revision 11 (owner, 2026-12-12; `LEADER-DESIGN-O4.md` §4.2, §9.2): with the leader's first build spec B adds the
  `fp_code` `voltage` (a leader servo's `Present_Voltage` outside 5.0–8.4 V: the follower's 12 V supply on the leader,
  or a dying 6 V one), shown exactly like the codes above with its own spec-B sentence; the parametrisation gains it
  then. The leader's printed holder keeps it at HOME when not in use, so after the home glide the sync glide is
  usually near zero.
  Revision 10: `test_sync_glide.py::test_a_moving_leader_is_waited_for_and_retried_twice` — a leader moving at
  0.2 rad/s for 1 s and then still gets one glide after the wait, with the hint shown; three `teleop_not_synced`
  answers give exactly three glides (one plus two retries), then `failed` with the sentence; a leader that keeps
  moving for 5 s fails activation without a glide.
- **Failing test** `native/tests/test_teleop_gates.py::test_a_real_program_is_refused_while_teleop_is_on`.
  Red today: on the V1 `leader_appears_active()` is always False (the subscription is never created,
  `_init_collision_monitor`'s early return, CONFIRMED).
- **risk** high · **lenses** correctness, delivery, regression

## C5-03 — The V1 collision stop's engine half: the two-step recovery
- **Summary.** For a profile with `collision_source='board'` (new `ArmProfile` field; `v1_studio`
  only), `CollisionMonitorMixin` arms no detector and no `/collision_flag`; instead the arm bridge's
  collision event (spec B's names, seam §5: the event `collision`, code 110, and the latch
  `COLLISION`; the board already froze the source and relaxed in place, went to HOLD with no second
  latch, and the arm link reports `on_teleop_state(LOST, 'collision')`) enters the EXISTING flow at `_trigger_collision_stop`'s consequences: discard
  the running episode, bump the record generation, `COLLISION(7)`, the CollisionModal; `HOME_FOLLOWER`
  calls `clear_latch({'collision'})` and glides to the V1 HOME (`safe_home_arm_rad` = HOME, owner Q16) through the floor-and-tower ladder;
  `RESUME_TELEOP` runs C5-02's sync + start; `FORCE_RESUME_TELEOP` keeps its meaning. Joint names,
  the safe home and the tolerance come from the profile, never from the OMX constants.
  **When the recovery glide is REFUSED (F-24).** On the V1 step 1 is planned through the
  floor-and-tower ladder (the OMX glide was unguarded), so an arm that stopped beside the tower can be
  refused. Then: `HOME_FOLLOWER` answers `success False` with the planner's own German sentence
  (`home_planner`'s `TowerRefusal` / `FloorRefusal` text), nothing moves, torque stays on, the latch
  stays, the stage stays `stopped` — the modal shows a refused call's `message` as its hint and, after
  the second refused attempt, offers „Trotzdem fortsetzen (Notentriegelung)" (both CONFIRMED in
  `CollisionModal.js`, which is NOT edited). `FORCE_RESUME_TELEOP` is unchanged in meaning: it clears
  the `collision` latch and resumes teleop from the follower's CURRENT pose — the student first brings
  the limp leader to the follower's pose (the modal's own instruction); within the handover bound (spec B B14's C1)
  on all six joints `teleop_on()` needs no glide, and the student drives the follower clear by teleop; farther
  away the sync glide is planned and, if refused too, answers its sentence and the modal stays.
  **A `collision` after teleop is already LOST (spec B B16, 2026-12-14; seam §5).** The board judges HOLD after a
  mode's end until the arm rests, so a contact that persists after `on_teleop_state(LOST, 'stop_key')` (or
  `teleop_lost`, `bus_fault`) trips there: the event `collision` arrives with both latches set. This flow accepts it
  in that state and its recovery clears both keys (`clear_latch({'collision', 'stop_key'})` or with `teleop_lost`;
  `bus_fault` clears itself).
- **dependsOn** C5-02 · **externalGates** `B-BENCH-COLLISION`, `O10` (decided 2026-12-11, owner N7 with M5 = (a):
  {TELEOP, PROGRAM}, every moving arm motion (each joint once it rests: `SPEC-DECISIONS.md` N7), compiled into the board once X11 passes on all 180 legs — this package
  does not wait for X11),
  `OWNER-SIGNOFF-COLLISION`
- **layers** native-engine, 5 (safety path)
- **files.may** `PKG/safety/collision_monitor.py`, `PKG/robot_profiles.py` (the one field),
  `native/engine/edubotics_robot/arm_bridge/collision.py`, `SRV/test/test_board_collision_fsm.py`,
  `native/tests/test_collision_bridge.py`
- **files.mustNot** `PKG/safety/collision_detector.py`, the OMX branches' behaviour (their tests
  `RAS/tests/test_collision_*.py` and `SRV/test/test_collision_workflow_gate_c1_high6.py` must pass
  unedited), `MGR/src/components/CollisionModal.js`
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_collision_*.py"`), T-NATIVE (`tests/test_collision_bridge.py`)
- **acceptance** (1) A board stop during a recording take discards exactly that take and the session
  resumes on the same dataset after recovery (the existing seamless-resume assertions, on the V1
  path). (2) The one-shot timers of the recovery are created with no `callback_group=` (R2). (3) Revision 10
  (owner N7, O10 decided; scope M5 = (a)): a board `collision` event that arrives while any moving arm motion owns
  the arm — a program, the jog, a replay of a recorded take (a hand-guided contact take included), the manual home
  glide, the activation or the sync glide; all are rail messages, so all are the board's PROGRAM (MOVING/STOPPING)
  once its compiled scope holds PROGRAM (spec B B16); a cloud run is SETPOINT, never in scope — is routed to the
  arm-fault path (C4-09's `events.py`; C6-01's `ArmFaultMixin` then ends
  the owner in German with spec B's `collision` sentence and every later arm motion is refused `latched` until a new
  activation, C6-01 acceptance (9); an activation or sync glide ends that activation `failed` with the sentence, C4-09's
  latch rule and C5-02's `leader-enable` answer), never into the modal flow, whose step 2 is teleop's (`CollisionModal.js` is not
  edited): `test_board_collision_fsm.py::test_a_collision_outside_teleop_is_an_arm_fault_not_the_modal` — on a soft
  board compiled with `COLLISION_SCOPE_COMPILED = ('teleop', 'program')`, a trip during a fake program, a jog, a
  replay, the manual home glide, the activation glide and the sync glide (parametrised) reaches `events.py`'s fault
  path, `COLLISION(7)` is not published and no take is discarded. (4) Nothing here changes a
  sample (the trip discards). (5) `test_board_collision_fsm.py::test_a_refused_recovery_glide_keeps_the_modal_and_force_resume_syncs_from_the_current_pose`
  (F-24): with a start pose the tower rung refuses, `HOME_FOLLOWER` answers the planner's sentence
  and the link sees no `traj`, no `torque_off` and no `clear_latch`; `FORCE_RESUME_TELEOP` with the
  leader within the handover bound (0.30 rad while every register cell is 50; revision 10) sends `clear_latch({'collision'})` and `teleop_on()` and no `traj`; with the
  leader far and the sync glide refused it answers that sentence and clears nothing.
- **Default / alternative.** Revision 10 (owner N7, scope M5 = (a)): the scope is the board's compiled constant —
  `{TELEOP}` until X11 has shown 0 false trips on all 180 legs of every moving arm motion, `{TELEOP, PROGRAM}` in the
  first build after it (spec B B16; PROGRAM covers every rail message); the bridge sends no `collision_scope_add`, and a trip outside TELEOP takes acceptance (3)'s arm-fault path.
  SETPOINT stays out (O10's second half; main file §5's row with its trigger).
- **Failing test** `SRV/test/test_board_collision_fsm.py::test_a_board_stop_discards_the_take_and_opens_the_modal`.
- **risk** high · **lenses** correctness, delivery, regression

## C5-04 — The orderly end: glide to the rest pose, then torque off; and the end with a dead robot tier
- **From C4-12b (2026-12-25): the sentences that change with it.** Until here „Stoppen“, the reset and the X leave the arm's power as it is, and
  the page says so: `towerHintCopy.js::STATION_STOP_BACK_DE`, `STATION_STOP_UNKNOWN_DE`, `STATION_STOP_FORWARD_DE`,
  `armFallsCopy.js::STATION_RESET_DE`, `StationCloseGuard.jsx::CLOSE_DE`. Once the torque goes off at the press they are wrong. The lessons'
  `stops` (`native/tests/e2e/phase4.spec.mjs`) asks the servos for it and is red then; `everySentenceIsTrue.test.jsx` has each sentence's
  condition (`letGo`, `motorsOff`).
- **Summary.**
  **The rest pose (owner R9, F-23; its placement amended by OQ-C6 — revision 7, owner answers 2026-12-06).** Add
  `REST_POSE = {'v1': (…)}` BELOW the fixture contract block in `scene_fixture.py`, in a section of its own after
  2.41.4's `HANDHELD_BOARD` and with a comment of the same kind („NOT part of the contract block above and not in
  CONTRACT_NAMES …"); `CONTRACT_NAMES` is NOT changed and no `CONTRACT_UNHASHED_NAMES` is needed. So the block and its
  text pin (`CONTRACT_BLOCK_SHA256`) stay byte for byte, `contract_hash()` — computed from `CONTRACT_NAMES` only —
  does NOT change, every stored arm check stays valid, the 8-hex line on every printed sheet stays true, and nothing is
  re-exported: `export_scene_fixture.py` renders `contract_values()`, so `sceneFixture.json` is untouched, and the
  driver mirror in `feetech_geometry.py` gets nothing (no native path reads a rest pose there). A rest pose is a
  planner TARGET, not calibration geometry. `test_scene_fixture.py` passes UNEDITED — the block pin,
  `test_contract_names_are_every_assignment_of_the_block_in_order`, `test_the_module_carries_exactly_the_blocks_values`
  and `::test_contract_hash_is_stable_and_pinned` (`CONTRACT_HASH = '0087eb45…'`) — CONFIRMED by probe P66 (main
  file §11: 26 passed with a placeholder `REST_POSE` below `HANDHELD_BOARD`, `contract_hash()` unchanged, the name in
  neither `CONTRACT_NAMES` nor `contract_values()`); the new
  `test_rest_pose_route.py::test_the_rest_pose_is_outside_the_contract` asserts the last two, as
  `test_autocal_handheld.py` does for the board. Revision 4's placement as the block's last
  assignment (a block re-pin, `CONTRACT_UNHASHED_NAMES` and two test rewrites; P39) is withdrawn.
  **The healthy end.** `POST /environment/stop` and `POST /host/close` ask the robot tier for the
  orderly end (`orderly_end {force}` on the control channel): end what runs (recording finalized
  without upload, cloud bye, program stop), then, when the arm is torqued and activated, call C5-02's
  `run_guarded_glide(REST_POSE, …)` (the floor-checked ladder with the tower rung), verify arrival,
  torque off. When the plan is refused: answer 409 `rest_glide_refused` with the fall direction — revision 7: only
  for a fall `back` or `unknown`; for `forward` the tier torques off without asking (today's rule, and the
  dead-tier path's, Appendix 4 B1.4) —; the page shows the existing tower question and re-sends with
  `force: true`, which torques off without the glide. Before the glide the tier checks the time left of
  `ROBOT_TIER_STOP_BUDGET_S` against the planned glide plus the arrival verify; when it does not fit (a finalize
  that took most of its 30 s), the answer is the same 409 (the question, `force` → torque off) — never a glide the
  supervisor kills half-way (C4-08a derives the budget from `REST_GLIDE_BUDGET_S`). A limp arm is never glided.
  **The end with a dead or hung robot tier (owner R7, Rule §2; F-13; Appendix 4 B1.4).** The orderly
  end above is a NODE operation, and the robot tier is the arm link's one client — so when the tier is
  gone or does not answer inside `ROBOT_TIER_STOP_BUDGET_S` (40 s), nothing could switch the torque
  off and the arm stayed energised with the app closed. Now the STATION ends it: it kills the tier,
  ends the running arm-link process (the board holds), and through C4-09's `arm_fallback` — a
  short-lived arm-link process paired with the station itself — reads one follower sample and
  computes `limp_fall_direction`. `forward` → `torque_off()` at once (today's rule: a forward fall
  asks nothing); `back` or `unknown`, and a sample that cannot be read → 409 `tier_dead` with `fall`;
  the page shows the same tower question and re-sends `force: true`; only then `torque_off()`. Nothing
  is glided (no planner without the node). The same path answers `POST /environment/stop` when no tier
  runs and the arm is still torqued. Not acted on by the app: an arm left torqued with NO „Stoppen"
  at all (a killed app, a logoff) — the board holds it and switches torque off by itself 300 s after
  the last heartbeat (owner R5, spec B); the user guide says so.
- **dependsOn** C5-02 · **externalGates** `O7/RG-H1` (HOME decides the pose), `OWNER-SIGNOFF-REST-POSE`
  (the VALUE; where it sits is decided, R9 and OQ-C6), `RIG-V1-HAT` (the glide, and R7's end on
  a real board: RG-H1's long-hold extension records how the V1 falls)
- **layers** 9 (fixture contract), native-engine, 6 (RC-6's two 409 branches, RC-8's)
- **files.may** `PKG/workflow/scene_fixture.py` (ONLY the new section below the contract block: `REST_POSE` and its
  comment), `native/engine/edubotics_robot/orderly_end.py`, `native/engine/edubotics_station/system_api.py`,
  `supervisor.py` (the dead-tier path), `texts_de.py`, `MGR/src/components/StationCloseGuard.jsx`,
  `MGR/src/pages/SystemPage.js` (the two 409 branches), their tests, `native/tests/test_orderly_end.py`,
  `native/tests/test_stop_flow.py`, `native/tests/test_stop_budget.py` (C4-08a's file: the orderly
  end's order and its place inside `STATION_STOP_BUDGET_S` are added), `SRV/test/test_rest_pose_route.py`
- **files.mustNot** the contract block, `CONTRACT_NAMES` and every value it names, `SRV/test/test_scene_fixture.py`
  (OQ-C6), `PKG/workflow/fixture_guard.py`, `home_planner.py`, `arm_cells.py`, any `TOWER_*` constant,
  `MGR/src/components/Workshop/fixture/sceneFixture.json`, `classroom_kit/**`,
  `RAS/docker/open_manipulator/feetech_geometry.py`, `tools/export_scene_fixture.py`
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_scene_fixture_lockstep.py"`, `-p "test_scene_mat_generator.py"`),
  T-NATIVE (`tests/test_orderly_end.py tests/test_stop_flow.py`), T-REACT
- **acceptance** (1) `test_rest_pose_route.py`: from HOME, from the observation pose and from every
  corner of the printed zone at hover height the ladder finds a route to `REST_POSE` that the tower
  guard passes with the uncalibrated residual, and at `REST_POSE` `limp_fall_direction` is not `back`.
  (2) A refused plan moves nothing and changes no torque until `force`. (3) **`contract_hash()` is
  unchanged** — equal to the value pinned before this package (`0087eb45…` today) —, the block's
  sha256 is UNCHANGED and `test_scene_fixture.py` passes unedited (OQ-C6), `sceneFixture.json` and every file under
  `classroom_kit/` are byte-identical, `tests/test_scene_fixture_lockstep.py` passes unedited, and an arm check stored
  before this package still reads `ok`. (4) Stop order and budgets hold
  (`native/tests/test_stop_budget.py`).
  (5) **`test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question`**: with a
  robot tier that ignores `orderly_end` and `shutdown`, `POST /environment/stop` kills it after the
  budget, the running arm-link process is ended BEFORE the short-lived one starts, and the answer is —
  for a sample that falls `forward` — 200 after exactly one `torque_off()`; for `back` and `unknown`
  409 `tier_dead` with no torque call, then 200 and one `torque_off()` after `force: true`; the
  short-lived client always ends with `shutdown()`; a tier that already exited takes the same path
  without the wait. (6) `POST /host/close` takes the same paths and the station sends `close` only
  after the torque is off or the user declined (the app then closes with the arm held, and the page
  said so: `ARM_STAYS_HELD_DE`, „Der Arm bleibt unter Spannung und hält seine Stellung. Nach fünf
  Minuten ohne die App schaltet er sich von selbst ab und sinkt dann ab.").
- **The value is NOT in this spec.** It is derived in this package by search under the constraints of
  acceptance (1) and confirmed on the rig; the owner signs the number.
- **Failing tests** `SRV/test/test_rest_pose_route.py::test_every_start_reaches_the_rest_pose_clear_of_the_tower`
  and `native/tests/test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question`.
- **risk** high · **lenses** correctness, delivery, regression

## C5-05 — Daten and the recorder on Windows: the portability layer
- **Summary.** Add `PKG/utils/platform_compat.py` (stdlib only): `lock_file`, `fsync_dir`,
  `replace_with_retry`, `rename_dir_with_retry`, `spawn_low_priority`, `kill_tree`, `parent_alive`,
  `runtime_dir`, `is_reparse_point`, `link_or_copy`, `data_root`. Use it at exactly the sites of
  research/03 §7.6 that I re-found in the code: `hub_sync.py` (module-top `import fcntl`,
  `stage_lock`, `swap_in`, `recover`), `daten/download_worker.py` (the cleaner script's `fcntl` and
  `/proc`), `daten/node_service.py` (`os.killpg`, the `nice` command prefix, `start_new_session`),
  `data_processing/edit_worker.py` (`nice`), `daten/link_tokens.py` (`os.link`, `SECRET_DIR`),
  `daten/contract.py` (`SECRET_DIR`, `CLIP_TMP_DIR` become functions of `runtime_dir`),
  `scene_provenance.py` (the unguarded directory open; `O_NOFOLLOW`), `record_rule.py` (revision 7: 2.41.6's stamp
  has the same unguarded `os.open(meta, os.O_RDONLY)` + `os.fsync` in `_write_into_meta`, reached by `write_stamp` at
  EVERY new `grid` dataset — a raised write ends the Start with `record_rule_stamp_failed_de` — and by `copy_stamp`
  in every Daten `_build`; on Windows it would refuse every new recording; through the same portability helper,
  `O_NOFOLLOW` as in `scene_provenance.py`), `dataset_paths.py` (the three
  roots honour `EDUBOTICS_DATA_ROOT`), `inference/cloud_contract.py::ACTIVE_MARKER_PATH`,
  `physical_ai_server.py::_init_code_rpc`'s directory and the four `EDUBOTICS_CALIB_DIR` defaults.
  **Revision 10 (spike S9, run 1; fixed in `c8386b6d`, PR #108):** on Windows `dataset_paths.confine` accepted
  `<dataset>\NUL` and `<dataset>\CON`, device names that resolve below the root but open the null device and the
  console; it now refuses a component below the root whose base name is a Windows device name (CPython 3.13's
  `os.path.isreserved` table), on Windows only (elsewhere a task named „Con" keeps recording under `…/con`). This
  package keeps that rule and its cases in `test_dataset_path_confinement.py`; a generation directory's name
  (`<name>.gen-<n>`) and a trash name never form a device name (a test).
  **Two Windows traps named (F-19, both CONFIRMED in the code, P45):** `daten/download_worker.py`
  line 90 probes its parent with `os.kill(pid, 0)` — on Windows signal 0 is `CTRL_C_EVENT`, so that
  call does not ask, it SENDS (PLAUSIBLE, Python's documentation): `parent_alive` opens the process and
  waits on its handle instead; `daten/node_service.py` line 915 moves a dataset to the trash with
  `os.rename`, which fails onto an existing name on Windows: unique trash names through
  `rename_dir_with_retry`.
  **How a dataset is swapped on Windows (F-19: revision 3's default and alternative are exchanged).**
  NTFS refuses to rename a DIRECTORY while any file inside it is open, whatever the share flags, and
  `hub_sync.swap_in` is a two-step directory swap (`target.rename(bak)`, `tmp.rename(target)` —
  CONFIRMED); our own readers can be quiesced by protocol, a virus scanner's, the indexer's and
  Explorer's cannot (PLAUSIBLE, Microsoft's file-system documents as read by the reviewer's agent),
  and between the two renames the dataset's name does not exist. So on Windows there is NO directory
  rename: a dataset `<name>` is a pointer file `<name>.current` (one line: the generation number) and
  generation directories `<name>.gen-<n>`; an edit or a download builds its output DIRECTLY in
  `<name>.gen-<n+1>` and then replaces the pointer file atomically (`replace_with_retry`); readers
  that hold the old generation open keep it; `recover` shrinks to "an unreferenced generation is
  removed, best effort, rename-free, finished at the next start".
  **Two kinds of path, and where each is made (revision 4, independent check: revision 4's first
  text named the rule and not its reach).** The LOGICAL path `<root>/<ns>/<name>` is a dataset's
  identity: the library's id, the lease key, and the stem of every sibling file. The PHYSICAL
  directory is `dataset_paths.dataset_dir(logical)` — on POSIX the logical path itself, byte for
  byte; on Windows `<name>.gen-<n>` as the pointer names it (for a name without a pointer: the
  generation a new dataset will be created in). A dataset id or name becomes a directory at exactly
  these ENTRY POINTS, found in the code (CONFIRMED, main file P51), and each calls `dataset_dir`:
  `daten/library.py` (`safe_child(safe_child(root, ns), name)`, the Daten sidecar's and the
  library's one resolver), `daten/node_service.py` (the same expression, every Daten job's path),
  `data_processing/data_manager.py` (the recorder's `_save_path`, and the old download's
  `save_dir`), and `physical_ai_server.py::control_hf_server_callback`'s `upload` `local_dir` (resolved through
  `dataset_dir`, or refused while generations are on; `DatenService.send_control_upload` passes it to the HF
  worker) — revision 7: three entry points after C4-02, which deletes `/dataset/get_info` and so
  `communicator.py`'s `GetDatasetInfo` site, and makes the old download's `save_dir` unreachable. Everything
  downstream of an entry point is handed the physical directory and opens files in it as today
  (LeRobot, `v3_surgery`, the upload, the hints: unchanged). The reverse direction has ONE function
  too, `dataset_paths.logical_path(directory)` (it strips a generation suffix; POSIX: identity),
  used by the six sibling helpers of `dataset_sync` (`folder_id`, `record_path`, `record_next_path`,
  `session_marker_path`, `lock_path`, `journal_path`) and by the lease registry's key — so
  `<name>.sync.json`, `.session.json`, the lock and the journal keep exactly their names.
  `dataset_sync.listed_names` lists logical names and hides generations and pointers; an edit's
  output directory (`data_editor_v3`, `hub_sync.swap_in`, the split's journal) is the next
  generation instead of `<name>.tmp_edit` plus a swap. That these are ALL the entry points is
  PLAUSIBLE from the grep, not proven by it; the proof is behavioural (acceptance 6): **the
  generation layout can be switched on for POSIX by a test seam** — the module attribute
  `platform_compat.DATASET_GENERATIONS` (`os.name == 'nt'` by default; set by tests and by the two
  smokes' `--generations` flag, never by an environment variable) — and the server suite's Daten
  tests and both smokes run a second time with it on the LINUX leg, where a reader that still
  joins `<root>/<name>` itself finds nothing and fails. The sidecar needs no "lease notice"
  (revision 3 named a control line that does not exist): it resolves the pointer per request.
  `replace_with_retry` / `rename_dir_with_retry` retry exactly the Windows errors 5
  (`ERROR_ACCESS_DENIED`), 32 (`ERROR_SHARING_VIOLATION`) and 33 (`ERROR_LOCK_VIOLATION`), for at most
  `REPLACE_RETRY_S` = 5.0 s, never inside the record tick, and then fail with
  `record_texts_de.DATASET_FILE_BUSY_DE` („Eine Datei des Datensatzes wird gerade von einem anderen
  Programm benutzt, zum Beispiel vom Virenscanner. Bitte in ein paar Sekunden erneut versuchen.").
- **dependsOn** C4-11 · **externalGates** `B-S10` (as the main file's §3.1 now requires it: real-time
  protection ON, a foreign process holding one mp4 and one parquet open, at least 200 swaps),
  `B-S9` (long paths), `PROOF-RUN`, `SCHOOL-PC` (the same swap test under the school's own scanner)
- **layers** 5 (Daten, recorder), native-engine
- **files.may** `PKG/utils/platform_compat.py` and the files named above, their tests,
  `SRV/test/test_platform_compat.py`, `native/tests/platform_skips.json` (entries removed),
  `RAS/tests/test_daten_contract_lockstep.py`; and, ONLY for the dataset-directory resolution
  described above (each changed line named in the commit message): `PKG/daten/library.py` (the two
  path sites and the listing), `PKG/data_processing/data_manager.py` (`_save_path` and the
  download's `save_dir`; no line of the recording FSM), `PKG/physical_ai_server.py`
  (`control_hf_server_callback`'s `local_dir` only), `PKG/record_rule.py` (`_write_into_meta`'s directory open
  only), `PKG/data_processing/dataset_sync.py` (the six sibling helpers and
  `listed_names`), `PKG/data_processing/data_editor_v3.py` (where an edit's output directory is
  made and promoted); `SRV/test/test_dataset_generations.py` (new),
  `.github/scripts/record_fsm_smoke.py` and `daten_smoke.py` (the `--generations` flag only),
  `native/tests/smokes/test_recorder_and_daten_smokes.py` (the second, generation-mode run),
  `native/tests/characterisation/t05_*`
- **files.mustNot** `PKG/data_processing/v3_surgery.py`'s engine, `dataset_sync.decide`, the upload's
  gate order in `hub_sync.upload`
- **testCommands** T-SERVER (ubuntu AND windows legs), T-DEPSFREE, `python .github/scripts/daten_smoke.py` on both legs
- **acceptance** (1) On Linux and macOS every changed function behaves as before (the existing Daten
  tests pass unedited; `stage_lock` still uses `flock`). (2) On Windows: `import
  physical_ai_server.daten.library` works; `write_stamp` writes the stamp; a download and an edit
  start (no `FileNotFoundError: 'nice'`); `kill_tree` ends a worker and its children;
  `daten_smoke.py` passes with a second process holding one mp4 of the dataset open during the swap.
  (3) The data root is `<user root>\datasets`, never under a roaming folder, on a local NTFS volume
  (C4-08a's policy check; the robot tier refuses to start on another one), and a dataset name whose
  longest file path would exceed 240 characters is refused at START in German. (4) The Daten smoke
  on Windows, with a second PROCESS holding one mp4 AND one parquet of the dataset open without
  delete sharing for the whole run: delete, split, merge, „Beide behalten" and a sync download each
  finish, the reader keeps reading its generation, the pointer names the new one, and after the
  reader exits the old generation is gone at the next start. (5) `test_platform_compat.py`:
  `replace_with_retry` retries 5, 32 and 33 and nothing else, gives up after `REPLACE_RETRY_S` with
  the German sentence, and is called from no function on the record tick's path (AST);
  `parent_alive` never calls `os.kill` on Windows; a trash name that exists does not fail the delete;
  `listed_names` lists a generation-stored dataset once, under its logical name. (6) **The reach is
  proven by behaviour, on Linux:** `SRV/test/test_dataset_generations.py` starts a child interpreter
  that sets `platform_compat.DATASET_GENERATIONS = True` before anything else is imported and runs
  the server suite's Daten files in it (`SRV/test/test_daten_*.py`, `test_v3_surgery_*.py`,
  unedited); and `record_fsm_smoke.py --generations` and `daten_smoke.py --generations` exit 0 with
  the real writer — the recorder
  resumes a dataset across two sessions, the sidecar serves a clip, an edit, a sync download and a
  „Beide behalten" each leave exactly one referenced generation, and the sibling files carry the
  LOGICAL name (`test_dataset_generations.py` asserts no file named `*.gen-*.sync.json`,
  `*.gen-*.session.json` or `.*.gen-*.lock` ever exists). Beside it an AST fence: in the package no
  dataset directory is built by joining the dataset root and a name outside `dataset_paths.py` and
  the entry points named above. (7) With the seam OFF (every POSIX product run) the on-disk layout of
  a recorded, edited and synced dataset is byte-identical to today's (the existing smokes, unedited
  flags).
- **Size.** This is the largest package of Phase 5 (it changes how a dataset is addressed on one
  platform); if the generation-mode run on Linux is not green within the package, the coder stops
  and reports — no partial switch ships.
- **Default / alternative.** Default on Windows: generation directories and the pointer file. The
  CI proof cannot decide it — GitHub's Windows image runs with real-time protection DISABLED
  (PLAUSIBLE: its `Configure-WindowsDefender.ps1`, fetched by the round-2 reviewer) — so a green
  `windows-2025` run is necessary, not sufficient: the proof is S10 as extended plus the `SCHOOL-PC`
  row. Alternative, only if generations turn out to break a LeRobot assumption the smokes expose:
  the two-step swap with our readers quiesced and the bounded retry, with its residual (a foreign
  open handle fails the edit with the sentence) written into `docs/KNOWN-ISSUES.md` — an owner
  information, not a silent switch. A third shape is named so that spike S10 can judge it (it would
  need NO entry-point change): the dataset's name stays a directory JUNCTION that points at the
  current generation and is re-pointed on a swap. It is not the default because nothing here proves
  that a junction can be re-pointed while files of its old target are open, and because the code's
  posture towards reparse points inside the data root is refusal; S10 records what Windows does.
- **As built (2026-12-22; where it differs from the text above, this holds).** The generations, the pointer and the
  marks lie INSIDE the dataset's folder, not beside it: `<root>/<ns>/<name>/gen-<8 hex>/`, `<name>/current`,
  `<name>/gen-<8 hex>.incomplete`, `<name>/gen-<8 hex>.deleted`, as LevelDB and Delta Lake keep theirs. The reason: a copy by
  hand or a backup carries the whole dataset; the names `x.gen-3` and `x.current` no longer clash with a student's or
  the Hub's; the file system folds upper and lower case itself; and nothing had shipped, while a later change would
  need a migration. So the dataset's path is the same on every platform and is what every function is handed;
  `dataset_paths.live_dir` answers the folder with its files, and there is no `logical_path` back. A generation has
  no number: its name is drawn at random and is its identity, so that two PCs' contents never share one when a folder is
  copied over another, and a mark or a sync record counts for its own content alone. The mark (not in the text above)
  says that a content is not whole; it carries the pointer's text and becomes the pointer in ONE rename, which commits
  the edit. The swap's note names what it replaced, and nothing else is ever removed. A new dataset has its pointer
  before its first frame. A split is
  never rolled forward. The retry also counts CPython's bare EACCES of a refused `open`, and a file just written is
  waited for up to 60 s; a thread waits only where it was given the time, never in the group of `/task/command`. A file
  that is there and cannot be read is never an answer; Daten shows such a dataset as `unreadable` (`datenContract.js`,
  `cardModel.js`, `useDatenSession.js`, `DatenPage.jsx` and `PlayerView.jsx`, five files this package did not name).
  The recorder opens the folder it asked for at the Start. The rules: `.claude/rules/dataset-generations.md`.
- **Failing test** `SRV/test/test_platform_compat.py::test_hub_sync_imports_without_fcntl` — CONFIRMED
  red today: with `fcntl` unimportable, `hub_sync`, `daten.hub_reads`, `daten.library` and
  `daten.node_service` fail to import (my simulation); and
  `SRV/test/test_scene_provenance.py::test_write_stamp_on_a_platform_without_directory_fsync`.
- **risk** high · **lenses** correctness, delivery, regression

## C5-06 — The Hugging Face token lives in memory
- **Summary.** `hf_token_store` gets backends: the file slot (today, kept for POSIX test runs) and a
  memory slot owned by the robot-tier process, selected by `EDUBOTICS_HF_TOKEN_SLOT=memory`. The public
  token key file goes to `<user root>\run\robot-key\` (`hf_token_crypto.KEY_FILE_DIR` resolves through
  `platform_compat.runtime_dir`). What revision 4 adds (F-20):
  **The guard variable changes what a call without a token does.** With
  `HF_HUB_DISABLE_IMPLICIT_TOKEN` set, `token=None` sends NO token (PLAUSIBLE: `huggingface_hub`
  1.23.0 `utils/_headers.py`, fetched by the round-2 reviewer) — and the package has module-level hub
  calls that pass none: `snapshot_download(` in `hub_sync.py` (the D14 sync download and „Beide
  behalten"'s base) and in `data_manager.py`, `upload_large_folder(` in `data_manager.py` (the model
  upload), and bare `HfApi()` sites — 15 lines in `data_manager.py` (8 `HfApi()`, 4 `.whoami(`, one each
  `snapshot_download(`, `create_repo(`, `upload_large_folder(`), 5 in `hub_sync.py`, 2 in `daten/hub_reads.py`, 1 in
  `daten/download_worker.py` — the last two already build `HfApi(token=token)` (re-counted by grep at `7822a590`,
  unchanged since `c34c142e`; P44's „13" counted differently); `hub_reads._json_at`'s `build_hf_headers(` joins the
  fence list. A fence that only
  forbids `HfApi(` would stay green while a PRIVATE dataset's sync answers 401/404 and the recorder
  reports the dataset missing. So:
  (a) **every hub call passes an explicit token** — the string from `hf_token_store.current()`, or
  `token=False` where it must be anonymous. One factory builds every client
  (`hf_token_store.hub_api()`), one helper wraps the module-level functions
  (`hf_token_store.hub_call(fn, …)` adds `token=`);
  (b) **the three variables are in the environment the STATION hands the robot tier** (C4-08a), never
  assigned after an import — `huggingface_hub.constants` reads them once;
  (c) **the token is PUSHED over channels that already exist**, not pulled over a new listener: the
  robot tier sends the current value at spawn and on every change — to the HF worker as a message on
  its request queue, to the download worker and the sidecar as a line on their stdin (the download
  worker keeps its rule: it requires the request's fingerprint and ends itself with `token_changed`);
  no `authkey`, no new socket or pipe name;
  (d) **LeRobot's own tokenless call sites are proven unreachable** (PLAUSIBLE that there are four —
  `get_safe_version`, `LeRobotDatasetMetadata`, `LeRobotDataset.__init__`, `push_to_hub` —, read in the
  wheel by the reviewer's agent): on the recorder, resume and Daten paths, with the hub unreachable
  and the variable set, the count of `list_repo_refs` and `snapshot_download` calls made THROUGH
  LeRobot is zero.
- **dependsOn** C5-05 · **externalGates** —
- **layers** 5, native-engine
- **files.may** `PKG/data_processing/hf_token_store.py`, `hf_api_worker.py`, `hub_sync.py` and
  `data_manager.py` (their hub call sites only), `PKG/daten/hub_reads.py`, `download_worker.py`,
  `http_server.py` (the token lines on stdin, `--native` only), `PKG/data_processing/hf_token_crypto.py`
  (`KEY_FILE_DIR` resolution), `native/engine/edubotics_robot/bootstrap.py`, `sidecar.py`,
  `SRV/test/test_hf_token_memory.py`, `SRV/test/test_hub_calls_carry_a_token.py`,
  `.github/scripts/daten_smoke.py` (ONE added scenario), transcript t03
- **files.mustNot** the wire (`SetHFUser.srv`, the state topic's keys), `hf_token_crypto`'s envelope,
  every other scenario of the Daten smoke
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_hf_*.py"`), T-NATIVE (t03),
  `python .github/scripts/daten_smoke.py` (both legs)
- **acceptance** (1) With the memory slot no file anywhere under the user root, the kit root or
  `%TEMP%` contains the token after a set, an upload and a download (the test greps the trees). (2) A
  child that was not pushed a token has none: its hub calls pass `token=False` and never fall back.
  (3) `test_hub_calls_carry_a_token.py` (AST over the package): every call of `HfApi(`,
  `snapshot_download(`, `hf_hub_download(`, `upload_large_folder(`, `upload_folder(`, `create_repo(`
  and `whoami(` passes `token=` explicitly; no call anywhere passes `token=True`; `HfApi(` appears
  only inside `hub_api()`. (4) In the node, the HF worker, the download worker and the sidecar
  `huggingface_hub.constants.HF_HUB_DISABLE_IMPLICIT_TOKEN is True` (each reports it; a child
  interpreter test), and no module under `native/engine/edubotics_robot` assigns the variable. (5)
  The Daten smoke's new scenario „sync a PRIVATE dataset with the memory slot", against a fake hub
  that answers 401 to every request without the right `Authorization`: the sync download and the
  following upload succeed, and the fake hub saw no anonymous request for that repository. (6) The
  LeRobot count of (d) is zero on the record, resume, edit and download paths. (7) The file slot's
  behaviour is unchanged (`test_hf_token_node_wiring.py` passes unedited). (8) After the robot tier
  exits the token is gone (a new tier reports `stored: false`); a token change reaches a running HF
  worker and sidecar within 1 s and ends a running download with `token_changed`, as today.
- **As built (2026-12-22).** The slot is chosen by `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` itself, not by a second
  variable. Every hub call goes through one client (`hf_token_store.hub_api()`), so there is no `hub_call`;
  `upload_large_folder` takes no `token=`, so acceptance (3) is held for the client that makes the call. The Hugging
  Face worker gets the token with each request and holds none between two; the download worker gets it once and is
  ended by its supervisor when it changes. Reasons: `docs/changelog/2026-12-22-token-in-memory.md`; the rules:
  `.claude/rules/hf-token.md`; what C4-08a must hand over: `docs/KNOWN-ISSUES.md`.
- **Failing tests** `SRV/test/test_hf_token_memory.py::test_no_file_holds_the_token` and
  `SRV/test/test_hub_calls_carry_a_token.py::test_every_hub_entry_point_passes_a_token` (CONFIRMED red
  today: the sites above pass none).
- **risk** high · **lenses** correctness, delivery, regression

## C5-07 — A model from another robot is refused; the V1's cloud tick sends the next row (revision 6)
- **Revision 6 (owner MD1/MD12, 2026-12-02; research §1.7, §5, critic M8 d): the cloud tick sends the next row on
  the V1.** `PKG/inference/cloud_schedule.py::Schedule` gains a public `next_row()`: a COPY of the plan's row for the
  next timestep (`queue[e]` read after this tick's `step()`), or `None` — what the next tick pops UNLESS a chunk is
  adopted at its start, which may blend that row (0.3·old + 0.7·new) or, after a hold, supply one where `next_row()`
  had none (revision 7: revision 6's „the row the NEXT tick will execute" cannot hold over a blended adoption —
  CONFIRMED by a probe with the real `Schedule`; the board's interpolation toward a row that is then blended is
  corrected by the next tick's own frame, which replaces it). It is pure: it reads the same plan the tick's own pop
  uses and changes nothing (the research's `sim/pipelines2.py::ScheduleNR.next_row`).
  `_cloud_inference_tick_body`, on `v1_studio` only (keyed on the
  profile id, never on the width; revision 10, owner F9: on every profile, below), publishes `[row_e @ 0, row_{e+1} @ 1/fps]` when `next_row()` answers a row, else
  `[row_e @ 0]`, through the `tensor_array2joint_msgs` path and `communicator.publish_action` as today (local
  inference's call is unchanged); C4-09's bridge turns that into one setpoint with its slope, or a rest frame — at
  ANY fps: below 10 fps the span exceeds the board's 100 ms (R2) and spec B's arm link sends the row as a rest frame
  (revision 7, seam S1; the tick does not judge the span). The
  tick never reads `Schedule.queue`. On every other profile the message is byte for byte
  today's one point at `int(1.5e9 / fps)` ns (MD12: no OMX work before the native app). **Revision 10 — superseded by
  the owner's F9 (2026-12-11, a Rule §2 sign-off without a measurement gate: „Drive the arm during inference exactly
  as during recording."; `DECISIONS-R1.md`):** the exception is dropped — `omx_full` and `omx_follower` send the same
  `[row_e @ 0, row_{e+1} @ 1/fps]` through `next_row()` (one point when no next row is queued), so every profile's
  tick is the one form and nothing keys on the profile; MD12 no longer covers inference motion. Reviewer D measured
  the OMX's JTC interpolating the two points at its 100 Hz to 0.2–0.3 mrad from the demonstration against 78–182 mrad
  with today's one point restarted from the measured pose (D's MAJOR-1, models); the trial's H-D1 checks the result
  (inference lag minus teleop lag ≤ 20 ms expected), it decides nothing (OD-D1 closed). The owner's decision keeps one
  door open: the two-point form stands „unless the builder proves another form closer to teleop", so this package's
  tests pin the RULE — the OMX's message is exactly what the V1's is, row-based through `next_row()` — and the
  two-point shape only through the V1's existing assertions, which a proven closer form would change for every
  profile together. The fleet gets the same form in maintenance release 2.41.10, being built (in progress, not yet a
  commit when this was written) in the shared package on `main` first (`fix/dpr-motion-joins`): whichever of
  F9 and this package reaches `main` first carries `Schedule.next_row()` and the two-point `tensor_array2joint_msgs`,
  and the other rebases onto it; local inference's call (GPU-gated, no shipped target) follows F9, this package does
  not touch it. Unchanged: adoption, the
  0.3·old + 0.7·new blend (O9), alignment by `obs_e`, the hold, the stall end, the blind cap, the end rules (M18,
  R18); nothing is buffered beyond one row (PLAN §2.5 as amended).
- **Summary.** A V1 model and an OMX model are both six wide and, with the wrist camera, name the same
  cameras, so `_preflight_contract` cannot tell them apart; only the training DATASET's robot type and
  joint names can. Revision 3 read them from Hugging Face at reserve time and started "as today" when
  the read failed — exactly when the dataset was deleted or made private after training, and for every
  training made before this change, all of which are OMX (F-21). Now **the cloud stores the answer
  when it has it, and the V1 refuses what it cannot know**:
  - `POST /trainings/start`: `dataset_preflight` already downloads and parses `meta/info.json` at the
    pinned revision (CONFIRMED: `preflight_dataset` returns the parsed dict with `features`); the route
    stores `dataset_robot_type` (`info["robot_type"]`) and `dataset_joint_names`
    (`features["action"]["names"]`) in `training_params` — JSON, no migration. Revision 7: they are stored AFTER the
    start's dedupe compare (`_find_recent_duplicate` runs before the dataset check, where `dataset_revision` is
    added), so `_find_recent_duplicate._canonical` drops `dataset_robot_type` and `dataset_joint_names` like
    `dataset_revision` — else every repeated start inside `DEDUPE_WINDOW` would compare unequal and reserve hours a
    second time (CONFIRMED by reading `routes/training.py::start_training`). A continuation inherits both
    (`start_continuation_safe` passes `training_params` whole).
  - The publish (`hf_publish.py`, which writes `edubotics_model_meta.json` itself — today
    `dataset_repo_id`, `dataset_fps`, `policy_type`, CONFIRMED) adds the two as additive keys.
  - `POST /inference/sessions` answers two additive keys, `dataset_robot_type` and
    `dataset_joint_names`, **from the training's ROW** — no network, no cache, a private or deleted
    dataset included. Only for a row created before this change it falls back to the anonymous read of
    `meta/info.json` at the pinned revision (the pattern of `inference_sessions.dataset_scene_profile`:
    capped body — `inference_sessions.CONFIG_MAX_BYTES` (65 536), not the scene stamp's 4 096, which an `info.json`
    exceeds —, run inside the scene lookup's task so both share `SCENE_LOOKUP_WAIT_S`, never fails a reserve) and answers `null` when that read gives nothing.
  - `StartCloudInference.srv` gains `string model_robot_type` and `string[] model_joint_names`; the
    page keeps and sends them (RC-10).
  - The node, before the mode claim: on `v1_studio` a start is refused unless `model_robot_type`
    equals the robot's `data_robot_type` AND the joint-name lists are equal — so an UNKNOWN model is
    refused there too, with `cloud_texts_de.OTHER_ROBOT_UNKNOWN_DE` („Für dieses Modell ist nicht
    bekannt, mit welchem Roboter es trainiert wurde. Es kann nur ein älteres OMX-Modell sein und läuft
    auf diesem Roboter nicht."), a known other robot with `cloud_texts_de.OTHER_ROBOT_DE`. On any other
    profile the old rule holds (refuse on proof only); after C7-07 there is none. The page disables
    Start with the same reasons.
  - **Revision 10 — the upload bytes (OD-CAM-2 as reviewer D decided it; owner N8; D's MINOR-1).** Each camera's JPEG
    is sent as the recorder has it; only a JPEG over `UPLOAD_JPEG_MAX_BYTES` (96 000 bytes; the review named „96 kB"
    without a unit base, decided here) is re-encoded once at quality 90 with 4:2:0 subsampling, and the re-encoded
    one is sent only when it is smaller — never „always q90", which grows a Windows q80 frame by 38–45 % and adds a
    lossy generation. The re-encode runs on the `CloudClient` thread right before the POST, never in
    `_cloud_inference_tick_body` before that tick's action publish (on a Pi 10–20 ms per camera, ASSUMED, which would
    delay the action by up to a period): the tick hands the messages' bytes over as today and the client fits them
    (`PKG/inference/upload_budget.py::fit_jpeg`, pure, numpy and cv2). The bytes sent and the number re-encoded go
    into the run's English log line. The served, tighten-only `ready.limits.upload_jpeg_max_bytes` is not built here
    (a protocol key and a Modal deploy; main file §5's row with its trigger).
- **dependsOn** C5-01 · **externalGates** `OWNER-MERGE-CLOUD` (a merge to `main` deploys W2)
- **layers** 7, 8, 6, interfaces
- **files.may** `RAS/cloud_training_api/app/routes/training.py` (the two keys into `training_params`),
  `app/services/hf_publish.py` (the two meta keys), `app/services/inference_sessions.py`,
  `app/routes/inference.py`, `app/tests/test_inference_dataset_robot.py`,
  `app/tests/test_platform_token_scope.py`, `app/tests/test_hf_publish*.py` (the meta's key set),
  `physical_ai_tools/physical_ai_interfaces/srv/StartCloudInference.srv`,
  `PKG/physical_ai_server.py` (`start_cloud_inference_callback`; revision 6: `_cloud_inference_tick_body`),
  `PKG/robot_profiles.py` (revision 7: the `v1_studio` profile's `inferable` flag moves HERE from C5-01, so no
  commit between the two merges lets an OMX model start on a V1 before the other-robot refusal exists),
  `PKG/inference/cloud_texts_de.py`, `PKG/inference/cloud_contract.py`, revision 6: `PKG/inference/cloud_schedule.py`
  (`Schedule.next_row` only) and `PKG/data_processing/data_converter.py` (`tensor_array2joint_msgs`: an optional next
  row, the one-point default unchanged — revision 10, owner F9: the next row on every profile; whichever of F9 and this
  package lands on `main` first makes the change), the files of RC-10, `RAS/tests/test_cloud_inference_lockstep.py`,
  `RAS/tests/test_managed_training_lockstep.py` (only if it pins the meta's key set),
  `SRV/test/test_cloud_inference_node.py`, `SRV/test/test_cloud_schedule.py`, revision 10:
  `PKG/inference/upload_budget.py` (new), `PKG/inference/cloud_client.py` (the fit before the POST only),
  `SRV/test/test_upload_budget.py`
- **files.mustNot** `RAS/modal_inference/**` (no Modal deploy), `RAS/modal_training/**` and the trainer
  image (the worker is untouched: the API writes the meta), any migration, `cloud_protocol.py`
- **testCommands** T-CLOUD, T-SERVER, T-DEPSFREE (`-p "test_cloud_inference_lockstep.py"`,
  `-p "test_legacy_client_contract.py"`), T-REACT
- **acceptance** (1) An OMX-trained model (`robot_type omx_f`, names ending `gripper_joint_1`) on a V1
  is refused in German at the page and at the node; nothing is claimed, no client is started. (2)
  `test_inference_dataset_robot.py`: a row with stored values is answered WITHOUT any HTTP call (the
  transport is a stub that fails the test when used); a row from before the change whose dataset is
  unreadable answers `null`, sends no `Authorization` header and never delays the reserve beyond the
  scene lookup's bound; a start with that `null` is REFUSED on `v1_studio` with
  `OTHER_ROBOT_UNKNOWN_DE`. (3) A new training's row carries both values and its published
  `edubotics_model_meta.json` both keys; the three old keys are byte-identical; a repeated identical start within
  `DEDUPE_WINDOW` answers the first row (`replay: true`, revision 7). (4) The reserve's two
  keys and the start's two keys are additive: `test_legacy_client_contract.py` (C4-00) stays green —
  a 2.41.x page ignores them and a 2.41.x node is never sent them. (5) Revision 6:
  `test_cloud_schedule.py::test_next_row_is_the_plan_the_next_tick_pops_or_blends` — over the existing schedule
  fixtures (adoption, a blended overlap, a hold, an empty queue), with `next_row()` called after tick k's `step()`:
  (P1) if tick k+1 adopts nothing (empty, stale, failed or pre-hold chunks) and does not end, its action is
  bit-equal to `next_row()` (`None` ⇔ `None`); (P2) if tick k+1 adopts a chunk `(obs_e, rows)` covering timestep
  `e`, its action is `rows[e − obs_e]` when `next_row()` was `None`, else `((1 − w)·next_row() + w·rows[e −
  obs_e]).astype(float32)`; (P3) a scripted run gives identical `StepResult`s with and without `next_row()` calls,
  and the returned array does not alias `queue`;
  `test_cloud_inference_node.py::test_the_v1_tick_sends_the_next_row` — on `v1_studio` a tick with a queued next row
  publishes two points (`row_e` at 0, `row_{e+1}` at `int(1e9/fps)` ns as `tensor_array2joint_msgs` builds them; the
  cloud tick reaches the rail through `communicator.publish_action`, never `_trajectory_publisher`), a tick
  without one publishes one point; revision 10 (owner F9): `::test_the_omx_tick_sends_the_next_row_too` replaces
  `::test_the_omx_tick_is_unchanged` — on `omx_full` and `omx_follower` the tick publishes exactly what the V1's tick
  publishes for the same plan (today the two points; one point without a next row), through the same
  `tensor_array2joint_msgs` path — the test compares the OMX with the V1, so a form proven closer to teleop changes
  both without editing it; an AST check that the tick's code
  (`_cloud_inference_tick_body`) never reads `queue` of the schedule (critic M8 d). (6) Revision 10,
  `test_upload_budget.py`: a 60 kB JPEG is sent byte-identical; a 100 kB q95 JPEG is sent re-encoded — smaller, the
  same SOF size, 4:2:0; a 100 kB JPEG whose re-encode is larger is sent unchanged; no encoder is called from
  `_cloud_inference_tick_body` (AST over the node file); with a 20 ms fake encoder in the client the tick publishes
  its action no later than without it.
- **Failing tests** `SRV/test/test_cloud_inference_node.py::test_a_model_of_another_robot_is_refused_before_the_claim`
  and `::test_an_unknown_model_is_refused_on_the_v1`; revision 6: `::test_the_v1_tick_sends_the_next_row` and
  `SRV/test/test_cloud_schedule.py::test_next_row_is_the_plan_the_next_tick_pops_or_blends` (red today: no `next_row`, one point
  on every profile; revision 10: if the fleet's F9 reaches `main` first these two are green already, and the first two
  stay this package's red tests).
- **risk** high · **lenses** correctness, delivery, regression

## C5-08 — The recorder and Daten smokes on Windows, as a standard user
- **Summary.** The native modes of both smokes exist since C4-05b (Linux), as the test
  `native/tests/smokes/test_recorder_and_daten_smokes.py`. This package removes that test's Windows
  entry from `platform_skips.json`, so the Windows leg of C4-01's workflow — which already runs
  `native/tests` as a local standard user through spec B's
  `native/spikes/windows/run_as_standard_user.ps1` — runs `record_fsm_smoke.py`
  (`EDUBOTICS_SMOKE_RUNTIME=native`) and `daten_smoke.py` there, now that the portability layer
  (C5-05) and the memory token (C5-06) make them runnable. The workflow is not edited. It also runs
  the stop-budget test (created by C4-08a) on Windows.
- **dependsOn** C4-05b, C5-05, C5-06 · **externalGates** `B-STDUSER-HARNESS`, `PROOF-RUN`
- **layers** CI/CD, 5
- **files.may** `native/ci/run_as_standard_user.ps1` (only if spec B delivers none),
  `native/tests/smokes/test_recorder_and_daten_smokes.py`, `native/tests/platform_skips.json`,
  `native/tests/test_stop_budget.py`, `native/ci/README.md` (the measured minutes);
  `.github/scripts/record_fsm_smoke.py` and `daten_smoke.py` ONLY for a Windows path or process
  primitive the run proves necessary (each such line named in the commit message)
- **files.mustNot** the scenarios' assertions (none is loosened; a scenario may only gain a platform
  twin), `PKG/**`
- **testCommands** T-WIN; on ubuntu the two commands of C4-05b
- **acceptance** Both smokes exit 0 as a non-admin user on `windows-2025`; the test fails when the
  process token is elevated (it asserts `IsUserAnAdmin() == False` first); the shutdown twins load
  exactly the two saved episodes and leave no crash marker; `test_stop_budget.py` holds the chain of
  C4-08a on Windows too (node 30 s < `ROBOT_TIER_STOP_BUDGET_S` 40 s < `STATION_STOP_BUDGET_S` 120 s
  < `STATION_PARENT_GONE_BUDGET_S` 130 s).
- **Failing test** `native/tests/smokes/test_recorder_and_daten_smokes.py` on the Windows leg (red
  until C5-05; its `platform_skips.json` entry names this package).
- **risk** medium · **lenses** correctness, delivery, regression

## C5-09 — V1 pictures for the Aufnahme page and the collision modal (RC-9)
- **Summary.** Render the three V1 strips and the V1 leader glyph with the existing renderer, register
  them in `robotAssets.js`.
- **dependsOn** C5-01 · **externalGates** `O4` (the leader's look, if it differs from a V1 — revision 11: it does, a
  lighter copy with the same geometry, thin links and a spring counterbalance, `LEADER-DESIGN-O4.md`; its glyph needs
  the leader's meshes, so the V1's pictures stand in until the leader's CAD exists),
  `OWNER-RENDER-TOOL` (CLAUDE.md names the untracked renderer `tools/frontend-harness/render-robot-pictures.sh`;
  it is ABSENT from this checkout, CONFIRMED — the owner provides it, and this package commits it under
  `tools/frontend-harness/` so the pictures are reproducible)
- **layers** 6 · **files.may** RC-9's files, `tools/frontend-harness/**` · **files.mustNot** every other `MGR/src` file
- **testCommands** T-REACT, T-ESLINT
- **acceptance** `phasePicture('v1_studio', 'warmup'|'reset'|'collision')` answer strips whose files
  are pinned by size and sha256; an unknown profile still draws none.
- **A named release condition, not a build dependency (F-4).** The app runs without these pictures
  (the Aufnahme overlays and the collision modal then draw no robot for the V1), so C7-01 does not
  depend on this package; `docs/deploy/NATIVE-RELEASE.md` (C7-02) lists "C5-09 merged, or waived by the
  owner in writing" among the conditions of the first pilot release.
- **Failing test** `icons/__tests__/robotAssets.test.js::the V1 has its three phase pictures`.
- **risk** low · **lenses** combined

## C5-10 — Phase 5 documentation and the trial protocol
- **Summary.** Update the interim CLAUDE.md section, the changelog and known issues; write
  `docs/NATIVE-TRIAL.md`, the protocol of the gate `TRIAL-PASSED`: record → train → Cloud-Inferenz on
  the V1. There is NO measured OMX train-and-run baseline (owner, spec B's Q-B4: skipped, no paid OMX
  trials); the V1's success bar is the owner's judgement at the gate. So the document fixes what is
  RECORDED, not what passes: the task and its set-up (objects, positions, lighting, the camera
  profile), the number of recorded episodes and who recorded them, the training's id, steps and
  hours, the number of Cloud-Inferenz trials, a written rule for counting one trial as a success
  (decided by the owner before the trials), the raw per-trial table, every refusal or stop with its
  German sentence, and a signature block: the owner's decision (passed / not passed), the date and
  his reasons in his words. The one comparison that still has a baseline is teleop lag (spec B's OMX
  teleop-lag baseline); the document cites that record and does not restate its number.
- **dependsOn** C5-08 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `docs/NATIVE-TRIAL.md`, `docs/NATIVE-SCHOOL-PC.md` (Phase 5's rows: the dataset swap under the school's scanner, the heartbeat soak)
- **testCommands** `python .github/scripts/german_detail_lint.py`
- **acceptance** The trial document contains no pass number and no reference to an OMX success rate;
  it says in one sentence that the bar is the owner's judgement (`SPEC-DECISIONS.md`, Q-B4) and that
  this amends PLAN §5's "Pass bars" for this gate; `docs/KNOWN-ISSUES.md` lists `TRIAL-PASSED` as
  open with the same sentence.
- **risk** low · **lenses** combined

