"""Revision 2 of SPEC-C Appendix 5 (work packages Phase 4 and 5)."""
from _p import Doc

d = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ── header note ──────────────────────────────────────────────────────────────
d.rep(
    r'''Paths: `SRV` = `physical_ai_tools/physical_ai_server`, `PKG` = `SRV/physical_ai_server`,
`MGR` = `physical_ai_tools/physical_ai_manager`, `RAS` = `robotis_ai_setup`.
''',
    r'''Paths: `SRV` = `physical_ai_tools/physical_ai_server`, `PKG` = `SRV/physical_ai_server`,
`MGR` = `physical_ai_tools/physical_ai_manager`, `RAS` = `robotis_ai_setup`.

**Revision 2 (2026-11-25).** The owner's answers (`SPEC-DECISIONS.md`), spec B §8.1–§8.8 as revised and
spec A's WP-A8 are folded in. New here: C4-0R and C4-05b. Rewritten: C4-00, C4-09, C5-01, C5-08,
C5-10. Touched: C4-01b, C4-04, C4-12, C5-02. The main file's §13 lists every change.
''')

# ── C4-0R (new, first) ───────────────────────────────────────────────────────
C4_0R = r'''## C4-0R — The rail-message fixture that spec B's driver-parity test reads
- **Summary.** Deliver `native/tests/fixtures/rail_messages_v1.json`: REAL V1 rail messages, that is,
  what today's producers hand to `/leader/joint_trajectory`, produced by running those producers and
  never typed by hand. Spec B's B13 names this file as an external gate
  (`test_native_armlink_traj.py::DriverParity`, SPEC-B §8.6) and reads it; spec B never edits it.
  This package has no dependency and no gate: it runs on today's `main`.
  Write the generator `native/tests/tools/make_rail_fixture.py` (numpy only; no ROS, no shim, no
  LeRobot). It loads `PKG/workflow/trajectory_builder.py` and `PKG/workflow/handlers/trajectory.py` by
  path; the node's `_trajectory_publisher`, `_hold_follower_at_measured_pose` and
  `_run_manual_home_glide` by AST out of `PKG/physical_ai_server.py` (the loader pattern of
  `SRV/test/test_manual_relock_home_glide.py`); `DataConverter.set_action_duration_from_fps` and
  `tensor_array2joint_msgs` by AST out of `PKG/data_processing/data_converter.py` (that module imports
  `cv_bridge` at its top until C4-05); the driver's `build_boot_home` with `HOME_JOINTS_RAD`,
  `GRIPPER_OPEN_RAD`, `LOOP_HZ`, `BOOT_HOME_DURATION_S` by AST out of
  `RAS/docker/open_manipulator/feetech_arm_node.py`. Message classes are plain stand-ins local to the
  tool. No clock and no random number; and no input on which a producer evaluates a transcendental
  function on the way to the message (the manual home glide starts from a pose whose route is
  `direct`), so the output is equal on every platform.
- **The file (schema fixed here, from SPEC-B §8.6).** A JSON ARRAY, one entry per message; each entry
  is an object with EXACTLY these five keys:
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
  | `replay_lead_in`, `replay_chunk` | `handlers/trajectory.resegment_trajectory` on a 25 fps Contract-B take built in the tool → `chunked_publish(fps=25)` | a quintic lead-in, then 25-point chunks from 0.04 s to 1.0 s and a shorter tail (shape CONFIRMED with `build_linear_segment`) |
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
- **acceptance** (1) `--check` regenerates every entry in memory and finds it equal to the file
  (floats compared exactly); `--write` is the only way the file changes. (2) Every entry has exactly
  the five keys, six finite `measured_q_at_receipt` values, an integer `sec` ≥ 0 and
  `0 ≤ nanosec < 10⁹`. (3) Every producer of the table occurs at least once; at least one message
  has more than 60 points and at least two have exactly one. (4) The driver's own `_trajectory_cb`,
  extracted by AST and run on each entry with `_torque_on = entry.torque_on` and `_last_positions =
  measured_q_at_receipt`, installs a trajectory for every `torque_on: true` entry and none for the
  `false` one. (5) The two `.py` files carry the EduBotics header.
- **Failing test** `RAS/tests/test_native_rail_fixture.py::test_the_fixture_is_what_the_producers_emit`
  (a `unittest` in spec B's naming, so today's `python-tests` job runs it with no CI edit). Red today:
  the file is absent. Feasibility CONFIRMED: `scratch/architect-C/probes/rail_fixture_probe.py`
  produced six such entries from the real `trajectory_builder`, the AST-loaded `_trajectory_publisher`
  and the driver's `build_boot_home`, with exactly the five keys.
- **Later owners of the tool's paths.** C7-06 (the driver file moves) and C7-10 (the node file is
  split) update the tool's path constants in their own commits and re-run `--check`.
- **risk** medium (test data another spec's proof depends on; no product code) · **lenses** correctness, delivery
'''
d.insert_before('## C4-00 — ', C4_0R)

# ── C4-00 (rewritten) ────────────────────────────────────────────────────────
C4_00 = r'''## C4-00 — `main` stops building and tagging the WSL product (owner Q-C1: yes)
- **Summary.** Starts only after spec A's WP-A8 is merged and `release/2.41` is cut (SPEC-A §12, steps
  8 and 11). From then on a WSL fix is a PR into `release/2.41`, and a 2.41.x tag there runs THAT
  branch's `release.yml` in maintenance mode. This package makes `main` unable to publish the WSL
  product, with two edits that sit BESIDE WP-A8's and change none of them:
  1. `.github/workflows/docker-publish.yml`: remove the whole `push:` trigger (today `branches:
     [main]` with the paths `robotis_ai_setup/docker/**`, `open_manipulator/**`,
     `physical_ai_tools/**`, `tools/**` — CONFIRMED); keep `workflow_call` and `workflow_dispatch`.
     WP-A8 does not touch this file.
  2. `.github/workflows/release.yml`, job `version-preflight`: ONE new step, directly after WP-A8's
     step `id: mode` („Decide the release mode") and before the channel check:
     ```yaml
           - name: Refuse a release from main (the WSL product ships from release/2.41)
             id: refuse-main
             env:
               MAINTENANCE: ${{ steps.mode.outputs.maintenance }}
             run: |
               set -euo pipefail
               if [ "$MAINTENANCE" = "true" ]; then
                 echo "Maintenance release from a release/* branch: allowed."
                 exit 0
               fi
               echo "::error::No release is cut from main until the native build exists (spec C, C7-01). A 2.41.x fix is tagged on release/2.41."
               exit 1
     ```
     No `if:`, no `continue-on-error`, no `${{ }}` inside `run`. Every line WP-A8 wrote stays byte
     for byte: the checkout's `fetch-depth: 0`, `outputs.maintenance`, the `mode` step, and the `if:`
     of `supabase`, `trainer-image`, `trainer-image-var`, `cloud-api`, `docker` and `next-step`.
- **Why the two compose — the conflict surface, named.** Shared FILE: `release.yml`, job
  `version-preflight` only; WP-A8 is on `main` first and this package is built on top of it. Shared
  TEST file: `RAS/tests/test_deploy_approval_gate.py`, whose arrivals WP-A8 rewrites; this package
  does not edit it unless a shape it pins moves (expected: untouched — its job-graph simulation
  evaluates `if:` expressions, never a step's exit code, so a `main` tag still simulates as "every
  job runs", and WP-A8's `ProductionJobsCannotBeSkippedSilently`, `ReleaseModeIsDecidedByAncestry`,
  `test_every_cloud_job_names_the_maintenance_gate` and `CiRunsOnReleaseBranches` stay green as they
  are). No shared line. A tag on `release/2.41` runs the `release.yml` of ITS OWN commit, which never
  holds the new step; the step lets `maintenance=true` pass anyway, so the file stays correct should
  it ever run for a release-branch commit. W6 (`publish-gui-version.yml`) is still dispatched from
  `main` for a 2.41.x release and is not touched.
- **What stops on `main` with this package** (stated so nobody finds out later):
  (a) `:latest` freezes at the last build before this commit. The fleet pins `IMAGE_TAG` through
  `versions.env`; only a development checkout without it reads `latest`.
  (b) `docker-publish.yml::smoke-test` no longer runs for `main`: the LeRobot-only server tests and
  the recorder, Daten and code smokes inside the ROS images. `python-tests`' server suite stays. The
  LeRobot-only tests return with C4-01's proof runs, the recorder and Daten smokes with C4-05b, the
  code smoke with C6-04 (main file §12.1, K13).
  (c) NO path sets the Railway variable `RUNPOD_TRAINER_IMAGE` any more: the job that does
  (`trainer-image-var`) exists only in `release.yml` (CONFIRMED by grep), which `main` now refuses
  and which maintenance mode skips. Until C7-01 gives `main` a release again,
  `robotis_ai_setup/modal_training/training_handler.py`, `modal_training/training-lock.txt` and the
  two generated hash files under `cloud_training_api/app/services/` must not change on `main`: a
  merge would make W2 deploy an API that refuses the trainer image production runs (CLAUDE.md Rule
  §3). Acceptance 4 fences it. The emergency path stays the owner's manual one (dispatch
  `trainer-image.yml`, set the variable by hand with `--skip-deploys`, then W2); the fence's failure
  message says so. Question Q-C13 in the main file offers the alternative.
  (d) Unchanged: the cloud API and the teacher web deploy from `main` by their path-filtered pushes
  (W2, W3), the database by the owner's „Run workflow" of W1.
- **dependsOn** — · **externalGates** `A-BRANCH-CUT` (2.41.1 shipped, `release/2.41` exists), `A-WP-A8`
  (spec A's WP-A8 is merged on `main`, hence in `v2.41.1` and on the branch; without it no WSL fix
  could ship afterwards). The CI edit itself is approved by the owner's answer to Q-C1
  (`SPEC-DECISIONS.md`, 2026-11-25), which I read as covering exactly the two edits above; anything
  more is a new ask.
- **layers** CI/CD
- **files.may** `.github/workflows/docker-publish.yml`, `.github/workflows/release.yml` (the one step),
  `RAS/tests/test_main_does_not_ship_wsl.py` (new); `RAS/tests/test_deploy_approval_gate.py` and
  `RAS/tests/test_ci_supply_chain_pins.py` only where a shape they pin moves (expected: untouched)
- **files.mustNot** `supabase-migrate.yml`, `railway-deploy-*.yml`, `publish-gui-version.yml`,
  `trainer-image.yml`, `release-installer.yml`, `ci.yml`, `.github/scripts/refuse_rollback.sh`,
  `.github/zizmor.yml`, every line of `release.yml` outside the new step, anything outside `.github/`
  and the tests named
- **testCommands** T-DEPSFREE (`-p "test_main_does_not_ship_wsl.py"`, `-p "test_deploy_approval_gate.py"`,
  `-p "test_ci_supply_chain_pins.py"`, `-p "test_publish_gui_version.py"`),
  `zizmor --offline --no-progress --min-severity low .github/workflows/`
- **acceptance** (1) `docker-publish.yml` has no `push` key under `on:`. (2) Executed, in the manner
  of WP-A8's `ReleaseModeIsDecidedByAncestry`: the new step's `run`, extracted with `yaml.safe_load`
  and run under `bash -c`, exits 1 with one `::error::` line for `MAINTENANCE=false` and for an
  empty value, and exits 0 for `true`; structurally it sits directly after the step with `id: mode`,
  has no `if:` and no `continue-on-error`, and reads the output only through `env:`. (3) Every
  pre-existing test of `test_deploy_approval_gate.py`, WP-A8's included, passes unedited (or that
  file's diff is one pinned count). (4) `test_trainer_inputs_are_frozen_while_main_cannot_tag`: while
  `release.yml` contains the step `refuse-main`, the sha256 of the four trainer inputs equal the
  values recorded in the test at this commit; its failure message names the consequence and the
  manual path. C7-01 removes the step and this test together. (5) zizmor reports no finding.
- **Failing test** `test_main_does_not_ship_wsl.py::test_docker_publish_has_no_push_trigger`
  (CONFIRMED red today: the trigger exists) and `::test_a_tag_on_main_is_refused_after_the_mode_step`
  (red until WP-A8's `mode` step and this step exist).
- **risk** high · **lenses** correctness, delivery, regression
'''
d.section('## C4-00 — ', C4_00)

# ── C4-01b ───────────────────────────────────────────────────────────────────
d.rep(
    r'''- **Summary.** Only after the owner's answer to question Q-C8: add `.github/workflows/native-proof.yml`''',
    r'''- **Summary.** Not now: Q-C8 is decided (conductor, 2026-11-25, the same as spec B's Q-B1) as "no
  `ci.yml` change now, proof runs on `spike/c-*` branches"; the owner is asked again before C4-12
  (gate `OWNER-CI-REASK` there). Only after a yes: add `.github/workflows/native-proof.yml`''')

# ── C4-04: the runtime's extension points for the arm bridge ─────────────────
d.rep(
    r'''  p99) of scenario `r11_timer_grid` into the job summary — the pass bar on Windows is spec B's S11
  result, **not a number of this spec**.''',
    r'''  p99) of scenario `r11_timer_grid` into the job summary — the pass bar on Windows is spec B's S11
  result, **not a number of this spec**. Three runtime-only extension points for C4-09 (Appendix 1
  A1 rule 4; not on the shim surface, unit-tested in `test_runtime_surface.py`):
  `cospin.register(node, with_node=name)` — the node is added to whichever executor `add_node`s the
  node called `name`, and removed with it; `context.find_node(name)`; `MultiThreadedExecutor.busy_workers()`.
  And `Publisher.publish` is safe and never blocks when called from a thread that is not an executor
  worker (`::test_publish_from_a_foreign_thread`: 10 000 publishes from a plain thread while a
  subscriber's executor is blocked return within 1 s in total and arrive in order).''')

# ── C4-05b (new) ─────────────────────────────────────────────────────────────
C4_05B = r'''## C4-05b — The recorder and Daten smokes on the native stack (Linux leg)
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
  the server package only (CONFIRMED) and runs unchanged. Add the job `native-smokes-linux` to
  `native/ci/native-proof.yml` (ubuntu, the native lock, `HF_HUB_OFFLINE=1`).
- **dependsOn** C4-05 · **externalGates** `SPIKE-RUN` (a `spike/c-…` run until C4-01b has landed)
- **layers** CI/CD, 5
- **files.may** `.github/scripts/record_fsm_smoke.py`, `native/ci/native-proof.yml` (plus its copy if
  C4-01b has landed), `native/tests/test_smoke_modes.py`
- **files.mustNot** `.github/scripts/daten_smoke.py` (it must pass as it is; a needed edit is a
  finding to report, not to make here), every existing scenario's assertions, `PKG/**`
- **testCommands** on the native lock: `EDUBOTICS_SMOKE_RUNTIME=native python .github/scripts/record_fsm_smoke.py`,
  `python .github/scripts/daten_smoke.py`; T-NATIVE (`tests/test_smoke_modes.py`); the Linux leg of T-WIN
- **acceptance** (1) Both smokes exit 0 on ubuntu with the native lock. (2) `test_smoke_modes.py`
  (AST): the scenario list without the variable equals today's; with it, today's list with exactly
  the two signal scenarios replaced by the two control scenarios; no assertion of a kept scenario
  changed. (3) The two control scenarios load exactly the two saved episodes, leave no crash marker
  and no streaming temp file, and the next session resumes the dataset.
- **Failing test** `native/tests/test_smoke_modes.py::test_native_mode_swaps_exactly_the_two_shutdown_scenarios`.
- **risk** medium (tests and a CI definition; no product code) · **lenses** correctness, regression, delivery
'''
d.insert_before('## C4-06 — ', C4_05B)

# ── C4-09 (rewritten) ────────────────────────────────────────────────────────
C4_09 = r'''## C4-09 — The arm bridge: the arm link in place of the arm container
- **Summary.** Write `native/engine/edubotics_robot/arm_bridge/` against spec B's seam contract as
  revised on 2026-11-25 (SPEC-B §8.2–§8.8; `edubotics_armlink.client.ArmLinkClient`).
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
    `signal_status.INGEST_ALIVE_S` (1.0 s) is NOT this bound. The adapter's `heartbeat` waits for no
    reply and never blocks: a heartbeat it cannot write at once is dropped and counted.
  - `state.py` — `on_follower` runs on the client's reader thread and only maps, builds and
    publishes (the runtime's `publish` is a non-blocking enqueue): `t = clock.map(arrival_mono_ns /
    1e9, board_us / 1e6)` with ONE unchanged `capture_timeline.ClockMap` instance (SPEC-B §8.7),
    replaced by a fresh instance when `on_event` reports `boot` or `on_link_state` reports a
    reconnect (the same thread). It publishes `/joint_states` (names `joint1 … joint5, RL_joint`,
    position, velocity, `load_frac` as effort) with `header.stamp = t`: seconds of the ENGINE's
    `time.monotonic()`, not wall time. (The only reader of that stamp in the server package is
    `Communicator`; React's `jointStateInterpolator.js` absorbs any constant offset — both CONFIRMED.)
  - `rail.py` — the one subscriber of `/leader/joint_trajectory` (group `rail`). Outside inference
    every message is handed over UNCHANGED as one `traj(joint_names, points, mode='replace',
    purpose='program')` with `joint_names` as published and `points = [(sec + nanosec·1e-9,
    positions), …]`: no clamp, no fill, no reorder, no time shift, no validation — acceptance,
    filling from the measured pose, clamping and the board mapping are the arm link's (§8.6).
    Inference (the server node's `on_inference` is true): the FIRST message of a run switches the
    board to `mode('setpoint')`, and every message's last point is one `setpoint(q)`. The board's
    stream watchdog latches `setpoint_lost` after 1.0 s without a setpoint, while Cloud-Inferenz may
    legitimately send nothing for up to 15 s (`stall_end_s`); so the 20 Hz mode watch calls
    `mode('hold')` once no message arrived for `SETPOINT_IDLE_HOLD_S = 0.5` (the arm holds its last
    commanded goal), the next message re-enters `setpoint` first, and `on_inference` turning false
    calls `mode('hold')` at the next watch tick. One bridge-internal lock serialises mode changes
    and setpoints; it is held only around link calls, is no node lock and takes none.
    A rail message has no reply channel, so a refusal is handled by its code: `torque_off` → one
    English log line at most every 5 s (the driver's rate), nothing shown; `empty_trajectory` →
    nothing; `non_finite`, `unknown_joints`, `time_range`, `bus_fault`, `latched`, `bad_mode` → one
    entry on the latched `/edubotics/arm_events` and the code's `sentence_de` as a `/task/status`
    notice, at most one per code per 5 s.
  - `torque.py` (`/v1/set_torque` + the legacy alias: `True` → `energise()`, `False` →
    `torque_off()`; the answer's `message` is the result's `sentence_de`), `home.py` (`/v1/home` +
    `/edubotics/home_arm`; Appendix 2 T13; the glide it plans is sent as `traj(…, purpose='home')`),
    `tower_state.py` (T14), `activation.py` (`/edubotics/activate`, `/edubotics/activation_state`,
    the profile statement T6; in this package the sequence is `home` only, and nothing starts it but
    the student's press: the `EDUBOTICS_REQUIRE_ACTIVATION=0` rollback does not exist in the native
    app, owner Q-C6), `events.py` (`on_event`, `on_link_state`, `on_teleop_state`: every code spec B
    marks as displayed reaches the page with spec B's `sentence_de`, unchanged, through ONE generic
    path — a `/task/status` notice, the latched `/edubotics/arm_events`, and for link and leader
    verdicts the arm rows of the station's `/status`; the bridge holds no per-code table and no
    sentence for a code of spec B).
  The STATION starts the arm-link process (`python -I -m edubotics_armlink --ipc <address> …`, the
  authkey on its first stdin line) and hands address and key to the robot tier on the robot tier's
  stdin; a scan with the robot tier down uses a short-lived arm-link process of its own (`connect`,
  `firmware_info`, `shutdown`), because the arm link serves one client at a time.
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
  the torque service, two HF waits).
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
- **dependsOn** C4-05, C4-08a · **externalGates** `B-ARMLINK-API` (spec B's B14 merged: dev IPC),
  `B-SOFTBOARD` (B08), `OWNER-SIGNOFF-BOOT` (PLAN §2.4 "Boot", "Energise": given in principle, signed
  after the rig run), `RIG-V1-HAT` (real proof). The frozen protocol (`B-PROTOCOL-FREEZE`, B18) is
  needed before C7-01, not before this package.
- **layers** native-engine, 3 (arm bring-up)
- **files.may** `native/engine/edubotics_robot/arm_bridge/**`, `native/engine/edubotics_robot/bootstrap.py`,
  `thread_budget.py`, `texts_de.py`, `native/engine/edubotics_station/armlink_adapter.py`,
  `supervisor.py`, `system_api.py` (the arm rows of `/status` and `POST /scan-arms` only),
  `native/tests/test_arm_bridge_*.py`, `native/tests/test_heartbeat_budget.py`,
  `native/tests/test_activation_bridge.py`, `native/tests/test_tower_state_bridge.py`,
  `native/tests/test_no_devboard_import.py`
- **files.mustNot** `RAS/docker/open_manipulator/*.py` (imported as libraries, not edited), `PKG/**`,
  `native/armlink/**`, `native/protocol/**`, `native/firmware/**`, `native/devboard/**` (spec B's),
  `native/tests/fixtures/rail_messages_v1.json` (C4-0R's; read only)
- **testCommands** T-NATIVE (`tests/test_arm_bridge_*.py tests/test_heartbeat_budget.py tests/test_activation_bridge.py tests/test_tower_state_bridge.py tests/test_no_devboard_import.py`),
  T-DEPSFREE (`-p "test_feetech_*.py"`, `-p "test_tower_state_topic.py"`, `-p "test_activation_agent.py"`,
  `-p "test_native_armlink_*.py"`)
- **acceptance** (1) Before `/edubotics/activate` the link sees `connect`, heartbeats and one
  `energise()` and nothing else; `energise()` is sent from the bridge's first `tick` after the
  executor spins (a heartbeat already flows), never from `bootstrap`. (2) A home glide the floor or
  tower decision refuses calls no link method, leaves torque on and answers the driver's German
  sentence unchanged. (3) For EVERY entry of `native/tests/fixtures/rail_messages_v1.json` published
  on the rail outside inference, the fake link records exactly one `traj` whose `joint_names` equal
  the entry's and whose points equal `(sec + nanosec·1e-9, positions)` of the entry: nothing added,
  dropped or reordered. (4) During inference each message is exactly one `setpoint`; a 15 s gap
  between two messages produces, against spec B's soft board, no `setpoint_lost` event, unchanged
  goal registers during the gap, and exactly one `mode('hold')` / `mode('setpoint')` pair;
  `SETPOINT_IDLE_HOLD_S + 2 × 0.05 < 1.0` is asserted. (5) A refused `energise()` answers `success
  False` with the result's `sentence_de`, byte for byte, and `_last_torque_reason()` carries it.
  (6) `test_arm_bridge_heartbeat.py`, the fake link recording thread and time: no heartbeat before
  the server node exists, none while `_sensor_alive_mono` is `None` or 0.25 s old or older, 20 ± 2
  per second otherwise, each from an executor worker, each carrying `sensor_age_s`; and an AST check
  that `PhysicalAIServer._sensor_loop` still assigns `self._sensor_alive_mono` before `spin_once`
  (the private name this bridge reads). (7) `/joint_states` stamps are the mapped engine-monotonic
  time: non-decreasing, never later than `time.monotonic()` at publish, and after a simulated `boot`
  event the next stamp comes from a fresh `ClockMap`. (8) `/edubotics/tower_state` is never re-judged
  while the follower sample's mode says a trajectory executes. (9) `on_link_state` reporting the
  board lost, or the event `boot`, sets the activation state to `failed` with the code's sentence
  and requires a new activate. (10) `test_arm_bridge_events.py` iterates EVERY code of
  `edubotics_boardproto.codes` that spec B marks as displayed, the `fp_code` sub-codes 200–219
  included (218 `torque_limit_ram` among them): the sentence the page receives equals
  `texts_de.sentence(code, **params)` byte for byte on each surface (notice, `/edubotics/arm_events`,
  the `/status` arm rows), and `empty_trajectory` reaches no surface. (11) `app_too_old` →
  `hardware_ready: false` with the code's sentence; `firmware_too_old` → the update offer of C7-02;
  nothing ever downgrades. (12) `test_no_devboard_import.py`: no module under `native/engine`,
  `native/capture`, `native/host`, `native/sandbox` imports `edubotics_devboard` or `native/bench`
  outside `native/tests`. (13) One end-to-end test runs the bridge against spec B's soft board
  (`edubotics_devboard.softboard`) on the Linux and macOS legs. (14) The three budget tests above.
- **Failing tests** `native/tests/test_arm_bridge_home.py::test_a_refused_glide_calls_no_link_method_and_keeps_torque`
  (input: joints from `RAS/tests/fixtures/v1_limp_starts_b.json` that the driver's check refuses) and
  `native/tests/test_arm_bridge_heartbeat.py::test_no_heartbeat_once_the_sensor_stamp_is_a_quarter_second_old`.
- **Default / alternative.** Default: spec B's client is SPEC-B §8.3 as revised on 2026-11-25. If a
  method changes before B18, only `link_adapter.py` changes; `link_iface.py` is this package's. Two
  points still need spec B's word (main file §12.2, M18 and M19): that `mode('hold')` from SETPOINT
  keeps the last commanded goal and that re-entering needs no latch clear (alternative: spec B gives
  SETPOINT a stream-less hold, and `SETPOINT_IDLE_HOLD_S` goes), and that `heartbeat()` returns
  without waiting for the arm-link process.
- **risk** high · **lenses** correctness, delivery, regression
'''
d.section('## C4-09 — ', C4_09)

# ── C4-12 ────────────────────────────────────────────────────────────────────
d.rep(
    r'''- **dependsOn** C4-08b, C4-11 · **externalGates** `SPIKE-RUN`, `SCHOOL-PC` (WebView2 on a locked-down PC),
  `RIG-V1-HAT` (the gate's real half)''',
    r'''- **dependsOn** C4-08b, C4-11 · **externalGates** `SPIKE-RUN`, `SCHOOL-PC` (WebView2 on a locked-down PC),
  `RIG-V1-HAT` (the gate's real half), `OWNER-CI-REASK` (Q-C8: the conductor puts the CI question to
  the owner again before this package starts; either answer lets it proceed — yes: C4-01b lands
  first and T-WIN runs on `main`; no: spike runs as before)''')
d.rep(
    r'''`single_instance.py` — the `Local\` mutex, focus the existing window;''',
    r'''`single_instance.py` — a `Local\` mutex named for the station (`EduBoticsStation-…`, never a name
  the WSL product's GUI uses), focus the existing window;''')
d.rep(
    r'''  persistent non-roaming profile under `<data root>\webview`, `private_mode=False`;''',
    r'''  persistent non-roaming profile under `<data root>\webview` (`<data root>` is
  `%LOCALAPPDATA%\EduBoticsStation`, Appendix 4 B6 — not the WSL product's folder), `private_mode=False`;''')

# ── C5-01 (rewritten) ────────────────────────────────────────────────────────
C5_01 = r'''## C5-01 — The V1 records: profile flags, the wrist camera role, the recorded action, source-stamped arm data
- **Summary.** `_V1_STUDIO`: `recordable`, `editable`, `trainable`, `inferable`, `has_leader` true,
  `follower_only` false, `display_name_de` „V1", a `help_de` without „Nur für Roboter Studio";
  `camera_roles=('scene','gripper')`. `config/v1_studio_config.yaml`: the `gripper` camera and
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
  **The sampler.** `SlotSampler(fps, cameras, leader_stamped=False)` and `TakeIntegrity(cameras, fps,
  leader_stamped=False)`. With `True` the leader is read with `_newest_le` instead of
  `_newest_le_backdated` (its times are real; back-dating would move them), its gap timeline uses
  the plain times, and `gap_source` counts a leader gap WITHOUT the follower-delivery discount: that
  discount exists because a server stall delays an UNSTAMPED leader, while a stamped leader's gap is
  a real hole. The node passes `leader_stamped = 'leader' in engine_stamped_sources` at its one
  construction site (`init_robot_control_parameters_from_user_task`).
  **The arm bridge** publishes `/leader/action` from `on_leader` (the client's reader thread,
  non-blocking): a one-point `JointTrajectory`, `joint_names` the six V1 names, `positions` = spec
  B's `LeaderSample.action_rad` — the mapped leader reading BEFORE any clamp — and `header.stamp =
  (request_mono_ns + arrival_mono_ns) // 2` nanoseconds as `sec` / `nanosec`; only while
  `on_teleop_state` says `ON`, never in `PREPARED`, where samples already flow.
  `init_ros_params` drops the `gripper` camera when `EDUBOTICS_WRIST_CAMERA != '1'`. START_RECORD is
  refused with `record_texts_de.TELEOP_OFF_START_DE` while teleop is off.
- **dependsOn** C4-11 · **externalGates** `B-BENCH-TELEOPLAG` (O8; its bar is set against the OMX
  teleop-lag baseline, which still exists), `B-S11-XPROC` (spec B's S11 proves on Windows that two
  processes' `time.monotonic_ns()` are one clock — the premise of every stamp above), `B-S11`, `O4`
  (mapping), `O5-geometry`, `B-S13`
- **layers** 5, native-engine, 2/3 (the two thin registries until C7-06)
- **files.may** `PKG/robot_profiles.py`, `SRV/config/v1_studio_config.yaml`,
  `PKG/communication/communicator.py`, `PKG/communication/capture_timeline.py` (ONLY `SlotSampler` and
  `TakeIntegrity`: the `leader_stamped` parameter and its three effects), `PKG/physical_ai_server.py`
  (`init_ros_params`' parameter list, the two constructor calls, the START_RECORD refusal),
  `PKG/data_processing/record_texts_de.py`, `native/engine/edubotics_robot/arm_bridge/leader_action.py`,
  `RAS/gui/app/constants.py` and `RAS/pi_agent/constants.py` (the `v1_studio` rows, kept in lockstep),
  `MGR/src/components/Record/model/recordCopy.js` only if the sentence is shown from the page, the
  tests of all of them, `SRV/test/test_board_stamps_keep_spacing.py`,
  `SRV/test/test_recorded_action_is_the_leader_reading.py`, `native/tests/test_leader_action.py`,
  `native/tests/test_two_process_clock.py`
- **files.mustNot** `capture_timeline.py::ClockMap` and `::SourceHistory` (a test hashes the two class
  bodies against today's text), `SRV/config/omx_f_config.yaml`, `PKG/safety/**`, `PKG/workflow/**`,
  `PKG/data_processing/data_manager.py`'s FSM
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_robot_profile_lockstep.py"`, `-p "test_record_r5_lockstep.py"`),
  T-NATIVE (`tests/test_leader_action.py tests/test_two_process_clock.py`), T-REACT
- **acceptance** (1) With the OMX config nothing changes: the golden record tests and
  `test_capture_timeline*.py` pass unedited, and the sampler's default arguments reproduce today's
  decisions on the existing fixtures. (2) `test_board_stamps_keep_spacing.py`: 100 Hz follower
  messages whose stamps are 10 ms apart, delivered to the real follower callback in ONE burst after
  simulated engine stalls of 0.3, 0.8, 1.5 and 3.0 s, sit in the history 10 ± 1 ms apart; the same
  messages on today's path collapse (the test's negative control). (3) A take recorded from the
  fake link stores, for every frame, `action == mapped leader reading` at the newest leader sample
  at or before the frame's observation instant — also when the link reports that the SENT goal was
  clamped (the fake clamps joint 3; the dataset must not show the clamp). (4) Engine stalls of 0.5,
  1.0 and 3.0 s between two frames produce no `Signalaussetzer` re-record and no lost slot beyond
  the existing `CATCHUP_MAX_S` rule; a REAL leader hole of 0.3 s (the fake link sends no leader
  sample) re-records the take, also while follower samples are missing for 0.15 s at the same time.
  (5) A stamped leader sample is never moved: with jittered stamps (two samples 1.5 ms apart) the
  chosen action's time equals the sample's stamp. (6) A stamp 20 ms in the future is not used and
  is counted. (7) Teleop off → START answers `TELEOP_OFF_START_DE`; teleop turning off during a take
  ends the session by the existing source-stop rule naming the leader. (8) Two processes'
  `time.monotonic()` readings taken around one pipe round trip differ by less than the round trip,
  on every CI leg.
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
'''
d.section('## C5-01 — ', C5_01)

# ── C5-02: the leader's limp check surfaces here ─────────────────────────────
d.rep(
    r'''  PREPARE of the same attempt; a `teleop_not_synced` answer ends the attempt with the code's sentence;
  teleop state `LOST` is never left except through `leader-enable` or a new activate.''',
    r'''  PREPARE of the same attempt; a `teleop_not_synced` answer ends the attempt with the code's sentence;
  teleop state `LOST` is never left except through `leader-enable` or a new activate.
  **A leader that is not limp is shown, never repaired** (SPEC-B §8.4; the leader is provisioned
  with `Max_Torque_Limit = 0`, owner Q-B2, and the arm link checks it before every PREPARE): a
  `teleop_prepare()` refused with `leader_fingerprint` (`fp_code` 209 `max_torque` or 218
  `torque_limit_ram`) or `leader_torqued` ends activation `failed` and answers `leader-enable` 409,
  both with exactly spec B's sentence from `texts_de.sentence(code, **params)`, parameters filled by
  spec B (for 218 it names the servo and asks to switch the leader's 12 V supply off and on again,
  SPEC-B appendix protocol §4.3); the same sentence stands in the leader row of the System page's
  `/status` (C4-09's generic path). The engine sends nothing to
  the leader, offers no retry loop and adds no sentence of its own
  (`test_teleop_gates.py::test_a_leader_that_is_not_limp_fails_activation_with_spec_b_s_sentence`,
  parametrised over the three codes).''')

# ── C5-08 (rewritten) ────────────────────────────────────────────────────────
C5_08 = r'''## C5-08 — The recorder and Daten smokes on Windows, as a standard user
- **Summary.** The native modes of both smokes exist since C4-05b (Linux). Add the job
  `native-smokes-windows` to `native/ci/native-proof.yml`: it runs `record_fsm_smoke.py`
  (`EDUBOTICS_SMOKE_RUNTIME=native`) and `daten_smoke.py` as a local standard user through spec B's
  `native/spikes/windows/run_as_standard_user.ps1`, now that the portability layer (C5-05) and the
  memory token (C5-06) make them runnable there. Add the stop-budget test.
- **dependsOn** C4-05b, C5-05, C5-06 · **externalGates** `B-STDUSER-HARNESS`, `SPIKE-RUN`
- **layers** CI/CD, 5
- **files.may** `native/ci/run_as_standard_user.ps1` (only if spec B delivers none),
  `native/ci/native-proof.yml` (plus its copy if C4-01b has landed), `native/tests/test_stop_budget.py`;
  `.github/scripts/record_fsm_smoke.py` and `daten_smoke.py` ONLY for a Windows path or process
  primitive the run proves necessary (each such line named in the commit message)
- **files.mustNot** the scenarios' assertions (none is loosened; a scenario may only gain a platform
  twin), `PKG/**`
- **testCommands** T-WIN (`native-smokes-windows`); on ubuntu the two commands of C4-05b
- **acceptance** Both smokes exit 0 as a non-admin user on `windows-2025`; the job fails when the
  process token is elevated (it asserts `IsUserAnAdmin() == False` first); the shutdown twins load
  exactly the two saved episodes and leave no crash marker; `test_stop_budget.py` holds node 30 s <
  robot-tier kill 40 s < station stop 120 s.
- **Failing test** the job itself (red until C5-05).
- **risk** medium · **lenses** correctness, delivery, regression
'''
d.section('## C5-08 — ', C5_08)

# ── C5-10 (rewritten) ────────────────────────────────────────────────────────
C5_10 = r'''## C5-10 — Phase 5 documentation and the trial protocol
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
- **layers** docs · **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `docs/NATIVE-TRIAL.md`
- **testCommands** `python .github/scripts/german_detail_lint.py`
- **acceptance** The trial document contains no pass number and no reference to an OMX success rate;
  it says in one sentence that the bar is the owner's judgement (`SPEC-DECISIONS.md`, Q-B4) and that
  this amends PLAN §5's "Pass bars" for this gate; `docs/KNOWN-ISSUES.md` lists `TRIAL-PASSED` as
  open with the same sentence.
- **risk** low · **lenses** combined
'''
d.section('## C5-10 — ', C5_10, end_pattern=r'\n(?=## |# |---\n)|\Z')

d.save()
