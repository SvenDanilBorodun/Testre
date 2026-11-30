# SPEC C — Appendix 5: work packages of Phase 4 (engine step 1) and Phase 5 (recording, Daten, Cloud-Inferenz on the V1)

Belongs to `SPEC-C-native-app.md` (§4 there is the index; §4.1 defines the test command ids
T-NATIVE, T-SERVER, T-DEPSFREE, T-CLOUD, T-REACT, T-ESLINT, T-DIFF, T-WIN and the gate ids). Every
package is one commit. "Fails today" was checked on 2026-11-25 only where it says CONFIRMED; otherwise
the failing test is specified and the coder must run it red before writing the change.

Paths: `SRV` = `physical_ai_tools/physical_ai_server`, `PKG` = `SRV/physical_ai_server`,
`MGR` = `physical_ai_tools/physical_ai_manager`, `RAS` = `robotis_ai_setup`.

---

# Phase 4 — engine step 1

## C4-00 — `main` stops building and tagging the WSL product
- **Summary.** Make `main` unable to publish the WSL product: remove the `push` trigger of
  `.github/workflows/docker-publish.yml` (keep `workflow_call`, `workflow_dispatch`); make
  `release.yml::version-preflight` on `main` refuse every tag with the German-free message
  `no release is cut from main before C7-01 (WSL releases: branch release/2.41)`; leave W1, W2, W3 and
  `ci.yml` untouched. If spec A's branch cut already did this, the package is its test only.
- **dependsOn** — · **externalGates** `A-BRANCH-CUT` (2.41.1 shipped, `release/2.41` exists),
  `A-Q3-PIPELINE` (that branch has CI and a release path — spec A's Q3 — or no WSL fix can ship
  afterwards), `OWNER-CI-EDIT`
- **layers** CI/CD
- **files.may** `.github/workflows/docker-publish.yml`, `.github/workflows/release.yml`,
  `RAS/tests/test_main_does_not_ship_wsl.py` (new), `RAS/tests/test_deploy_approval_gate.py`
- **files.mustNot** `supabase-migrate.yml`, `railway-deploy-*.yml`, `publish-gui-version.yml`,
  `trainer-image.yml`, `ci.yml`, anything outside `.github/` and the two tests
- **testCommands** T-DEPSFREE (`-p "test_main_does_not_ship_wsl.py"`, `-p "test_deploy_approval_gate.py"`),
  `zizmor --min-severity low .github/workflows`
- **acceptance** (1) `docker-publish.yml` has no `push:` key under `on:`. (2) The simulated job graph of
  `release.yml` for a tag push on `main` ends in `version-preflight` failing and runs no deploy, build
  or upload job. (3) `ProductionJobsCannotBeSkippedSilently` still passes for W1, W2, W3, W6.
- **Failing test** `test_main_does_not_ship_wsl.py::test_docker_publish_has_no_push_trigger` and
  `::test_a_tag_on_main_stops_at_the_preflight` (reads the YAML with the evaluator of
  `test_deploy_approval_gate.py`). CONFIRMED red today by reading: `docker-publish.yml` "fires on
  `main` pushes" (CLAUDE.md Rule §6; the file has the trigger).
- **risk** high · **lenses** correctness, delivery, regression

## C4-01 — The native Python stack: one hash lock, the proof workflow, and the server suite green on it
- **Summary.** Add the engine's dependency set as `native/packaging/requirements-engine.in` and its
  hash locks (`requirements-engine.win.lock` for cp313 `x86_64-pc-windows-msvc`,
  `requirements-engine.linux.lock` for CI), written by `.github/scripts/python_locks.sh write`. Start
  from the versions of spec B's S7 spike lock (`native/spikes/windows/stack/spike-lock-cp313-win.txt`,
  spike-only) when its record exists; the product lock is this package's. Write the proof workflow as
  a FILE THAT IS NOT A WORKFLOW ON `main`: `native/ci/native-proof.yml` (trigger exactly
  `push: branches: ["spike/c-**"]`; jobs `native-linux` on ubuntu and `native-windows` on
  `windows-2025`, each installing ONLY the lock with `--require-hashes --only-binary :all:` on Python
  3.13 and running `SRV/test` and `native/tests`; the Windows job runs the tests as a standard user
  through spec B's `native/spikes/windows/run_as_standard_user.ps1`). Add the bridge test
  `RAS/tests/test_native_c_suite.py`, which runs `python -m pytest native/tests -m depsfree` in a
  child process, so today's `python-tests` job proves the dependency-free part of every later package
  with NO edit of `ci.yml`. Add the registry `native/tests/platform_skips.json` (test id → reason →
  the package that closes it) and make `SRV/test/conftest.py` fail the run when the set of tests
  skipped for the platform differs from the registry. Run
  `test_tower_guard.py::test_runtime_budget_here` on Windows report-only.
- **dependsOn** C4-00 · **externalGates** `B-S7`, `B-S8` (informs, does not block), `B-STDUSER-HARNESS`, `SPIKE-RUN`
- **layers** native-packaging, 5 (recording stack pins), tests
- **files.may** `native/packaging/requirements-engine.in`, `native/packaging/requirements-engine.*.lock`,
  `.github/scripts/python_locks.sh`, `native/ci/native-proof.yml`, `native/ci/README.md`,
  `native/ci/results/**`, `native/tests/conftest.py`, `native/tests/test_stack_lock.py`,
  `native/tests/test_native_proof_workflow.py`, `native/tests/platform_skips.json`,
  `SRV/test/conftest.py`, `RAS/tests/test_native_c_suite.py`, `RAS/tests/test_lerobot_pin_lockstep.py`,
  `RAS/tests/test_python_hash_locks.py`, `RAS/tests/test_ci_supply_chain_pins.py`
- **files.mustNot** `.github/workflows/**` (nothing under it), `PKG/**` (no source change here),
  `RAS/cloud_training_api/**`, `RAS/modal_*/**`, `native/spikes/**` (spec B's)
- **testCommands** T-NATIVE (`tests/test_stack_lock.py tests/test_native_proof_workflow.py`), T-SERVER on
  the native lock, T-DEPSFREE (`-p "test_native_c_suite.py"`, `-p "test_lerobot_pin_lockstep.py"`,
  `-p "test_python_hash_locks.py"`), `bash .github/scripts/python_locks.sh check`, T-WIN
- **acceptance** (1) The lock pins `lerobot==0.5.1` (no extras), a numpy 2.x inside LeRobot's
  `>=2.0,<2.3`, `torch==2.7.0` (CPU), no `torchcodec`, no `rerun-sdk`, `wandb`, `cmake`,
  `imageio-ffmpeg`. (2) `test_lerobot_pin_lockstep.py` reads the new site. (3) On ubuntu the server
  suite on the lock has 0 failures; every skip is in the registry or is an existing `importorskip`.
  (4) On `windows-2025` every failure is a registry entry with `closes_by` (expected today:
  `data_processing/hub_sync` and its importers → C5-05, AF_UNIX code-RPC tests → C6-02). (5) No test
  file is edited to skip. (6) `test_native_proof_workflow.py` holds the workflow file to the rules
  spec B set for its spike workflow: trigger exactly the spike branches, `permissions: {contents: read}`,
  every `uses:` pinned to the SHA the repo already pins, `persist-credentials: false`, no `secrets.`,
  no `${{` inside `run:`, a timeout on every job. (7) The run's summary JSON is copied to
  `native/ci/results/C4-01/` by the build session.
- **Failing test** `native/tests/test_stack_lock.py::test_every_entry_is_hashed_and_the_recorder_closure_imports`
  (imports `torch`, `av`, `pyarrow`, `cv2`, `pupil_apriltags`, `lerobot.datasets.lerobot_dataset`,
  `aiohttp`, `cryptography`; asserts `av.codec.Codec('libx264','w')`). Red today: the file and lock do
  not exist.
- **Evidence I have.** On this host the server suite on Python 3.12.13 / numpy 2.2.6 / OpenCV 4.13.0
  ran 4 217 passed, 53 failed, 13 skipped, 14 errors; **none of the failures is a numpy-2 or OpenCV
  result** (28 × missing `cryptography`, 15 × the host's LeRobot is 0.5.2 not 0.5.1, 20 × the owner's
  uncommitted `test_autocal_service.py` work) — CONFIRMED, so numpy 2 is PLAUSIBLY clean; the proof
  run on the real lock decides.
- **risk** high · **lenses** correctness, delivery, regression

## C4-01b — The proof workflow runs on `main`
- **Summary.** Only after the owner's answer to question Q-C8: add `.github/workflows/native-proof.yml`
  (`on: workflow_call`, otherwise a byte-equal copy of `native/ci/native-proof.yml`'s jobs) and ONE
  job in `ci.yml`, `native-proof`, that calls it. From then on every package that changes
  `native/ci/native-proof.yml` changes the copy in the same commit (a test compares them).
- **dependsOn** C4-01 · **externalGates** `OWNER-CI-EDIT`
- **layers** CI/CD
- **files.may** `.github/workflows/native-proof.yml`, `.github/workflows/ci.yml` (the one job),
  `RAS/tests/test_native_proof_copy.py`, `RAS/tests/test_ci_supply_chain_pins.py`
- **files.mustNot** every other workflow; every other job of `ci.yml`
- **testCommands** T-DEPSFREE (`-p "test_native_proof_copy.py"`), `zizmor --min-severity low .github/workflows`
- **acceptance** The two files' `jobs:` blocks are byte-equal; `ci.yml` gained exactly one job; a pull
  request to `main` runs `native-linux` and `native-windows`; no secret is referenced.
- **Failing test** `RAS/tests/test_native_proof_copy.py::test_the_workflow_on_main_equals_its_source`.
- **risk** high · **lenses** correctness, delivery, regression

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
  download (RC-11); the OMX joystick subscription and `handle_joystick_trigger`. Keep, untouched: the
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
  `.github/scripts/enum_parity.py` (only if a removed type is named there)
- **files.mustNot** `PKG/inference/chunk_engine.py`, `PKG/inference/cloud_*.py`,
  `physical_ai_interfaces/msg/TaskInfo.msg`, `PKG/safety/**`, `PKG/workflow/**`, `PKG/daten/**`,
  every `RAS/docker/**` file (the frozen WSL files are deleted only by C7-06)
- **testCommands** T-SERVER, T-DEPSFREE, T-REACT, T-ESLINT, `python .github/scripts/enum_parity.py`,
  T-NATIVE (`tests/test_wire_inventory.py`)
- **acceptance** (1) `test_wire_inventory.py`: the set of service and topic names the package serves
  (AST over `_init_ros_service`, `Communicator.init_services`, `DatenService._wire_ros`, every
  `create_publisher`) equals the set React names (resolved from `MGR/src`, non-test) plus the arm-side
  six plus an allowlist that holds exactly `/huggingface/control` (kept, refuses download) and
  `/leader/joint_trajectory`. (2) `grep -rn "rosbag\|InferenceManager" PKG` finds only the comment that
  explains `record_rosbag2`. (3) `import physical_ai_server.physical_ai_server` no longer imports
  `torch` or `lerobot.policies` at module scope (asserted with `sys.modules` in a child interpreter).
  (4) The server test count is reported before and after; every removed test is listed with the
  removed surface it tested.
- **Failing test** `native/tests/test_wire_inventory.py::test_served_equals_used`. Red today: five
  served services have no React literal (`/get_policy_list`, `/get_saved_policies`, `/browse_file`,
  `/dataset/edit`, `/dataset/get_info`), two more are named only in hook functions no component calls,
  and `/training/status` is subscribed but never published (CONFIRMED: my scan found 31 service names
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
  type and an unknown field with the two texts of Appendix 1 A5 rows 3 and 4.
- **Failing test** `native/tests/test_idl.py::test_every_type_builds_from_empty` (red: no package).
- **risk** medium · **lenses** correctness, regression

## C4-04 — The compatibility runtime and its differential proof
- **Summary.** Write `native/engine/edubotics_runtime/` (context, node, callback groups, single- and
  multi-threaded executors, timer, guard condition, publisher/subscription bus with QoS depth and
  latching, service/client with futures, clock, logger, parameters, the shutdown control channel) and
  the shim `native/engine/compat_ros/rclpy/`. Write the scenario scripts r01 … r19 of Appendix 1 A3, the
  recorder `native/tests/differential/record_reference.sh`, the checked-in reference fixtures, and the
  job `compat-differential` in `native/ci/native-proof.yml`.
- **dependsOn** C4-03 · **externalGates** `B-S11` (Windows timer primitive), `SPIKE-RUN`
- **layers** native-engine, CI/CD
- **files.may** `native/engine/edubotics_runtime/**`, `native/engine/compat_ros/rclpy/**`,
  `native/tests/differential/**`, `native/tests/fixtures/rclpy_reference/**`,
  `native/tests/test_differential.py`, `native/tests/test_runtime_surface.py`,
  `native/tests/test_compat_isolated.py`, `native/tests/test_node_file_is_where_tests_expect.py`,
  `native/ci/native-proof.yml` (job `compat-differential`; plus its copy if C4-01b has landed)
- **files.mustNot** `PKG/**`, `SRV/test/**`, `RAS/docker/**` (`build-images.sh` and
  `image_source_parity.sh` are only READ by `test_compat_isolated.py`)
- **testCommands** T-DIFF, T-NATIVE (`tests/test_differential.py tests/test_runtime_surface.py tests/test_compat_isolated.py`), T-WIN
- **acceptance** Every row of Appendix 1 A3 marked "differential" passes on ubuntu, `windows-2025` and
  macOS; the reference fixtures carry the image digest; `test_runtime_surface.py` finds no attribute
  call on a shimmed name that the runtime lacks; the Windows leg records the timer-grid jitter (p50,
  p99) of scenario `r11_timer_grid` into the job summary — the pass bar on Windows is spec B's S11
  result, **not a number of this spec**.
- **Default / alternative.** Default timer wait: one scheduler thread per executor, `time.monotonic()`
  deadlines, `time.sleep` slices, `timeBeginPeriod(1)` and the power-throttling opt-out set by the
  robot tier at start. If S11 shows the bar is missed: a high-resolution waitable timer through
  `ctypes` behind the same `runtime/timer.py::_wait_until`.
- **Failing test** `native/tests/test_differential.py::test_r11_timer_grid` (red: no runtime). The
  reference half is CONFIRMED obtainable: my probe produced Appendix 1 A2 on real rclpy.
- **risk** high · **lenses** correctness, delivery, regression

## C4-05 — The robot tier boots: today's node on the runtime, no arm, no camera
- **Summary.** Write `native/engine/edubotics_robot/` (`__main__.py`, `bootstrap.py::install` — the one place
  that adds `native/engine/compat_ros` and the source table's paths to `sys.path` — and `control.py`, the
  reader of the parent's control pipe). `python -m edubotics_robot` sets the forwarded environment,
  `HF_HUB_DISABLE_TELEMETRY=1`, the calibration and data directories, then calls the node file's
  UNCHANGED `main()`. Replace `cv_bridge` in `PKG/data_processing/data_converter.py` by the decode
  `inference/chunk_engine.py` already uses for the cloud path. Add `native/engine/edubotics_sources.py` (the
  table of repo paths the native packages import from) and dump today's callback-group table
  (`native/tests/tools/dump_lane_table.py` → `native/tests/fixtures/lane_table_step1.json`: every
  `create_service` / `create_timer` / `create_subscription` / guard condition of the package with its
  group, by AST), the snapshot C7-09 is held to.
- **dependsOn** C4-04 · **externalGates** `SPIKE-RUN`
- **layers** native-engine, 5
- **files.may** `native/engine/edubotics_robot/__init__.py`, `__main__.py`, `bootstrap.py`, `control.py`,
  `native/engine/edubotics_sources.py`, `PKG/data_processing/data_converter.py`,
  `native/tests/test_robot_tier_boot.py`, `native/tests/test_bootstrap_order.py`,
  `native/tests/tools/dump_lane_table.py`, `native/tests/fixtures/lane_table_step1.json`,
  `native/tests/test_lane_snapshot.py`, `native/tests/test_decode_parity.py`, `native/tests/differential/scenarios/r21_decode_parity.py`,
  `native/tests/fixtures/rclpy_reference/r21_*.json`, `RAS/tests/test_data_manager_record_fsm.py` (its
  `cv_bridge` stub only)
- **files.mustNot** `PKG/physical_ai_server.py` (not one byte: `git diff --stat` must not list it),
  `PKG/communication/**`, `PKG/safety/**`, `PKG/timer/**`, `PKG/workflow/**`
- **testCommands** T-NATIVE (`tests/test_robot_tier_boot.py tests/test_bootstrap_order.py tests/test_decode_parity.py`), T-SERVER, T-DEPSFREE, T-DIFF (r14, r16, r21), T-WIN
- **acceptance** (1) The child answers `READY` on stdout within its start budget and its bus shows the
  three node names of R12. (2) `/heartbeat` at 1 Hz ± 0.15 s for 10 s; an idle `/task/status` tick
  carries `robot_type 'v1_studio'`, `robot_profile`, `capabilities_json`; `/edubotics/signal_status`
  is latched. (3) A boot whose `init_ros_params` raises (the test points the parameter loader at
  an unreadable YAML) leaves the node alive and degraded exactly as today (`communicator is None`, the
  German `[FEHLER]`, the 3 × 30 s retry), and the heartbeat still ticks. (4) `shutdown` on the control
  pipe, and closing the pipe, both make `spin()` return and the `finally` block run once; the process
  exits 0 within 5 s when no recording is open. (5) Decode: bit-equal to the reference image's
  `cv_bridge` result where both sides run the same OpenCV build, else every pixel within 1 level and
  the channel order exact (fixture JPEGs: `RAS/tests/fixtures/scene_split_1080p.jpg` and two 640 × 480
  frames). (6) `test_lane_snapshot.py`: the dumped table equals the checked-in snapshot, and it
  names the default group for the cloud start and stop services, `/task/command`, the inference
  timer, the two 25 Hz samplers and the collision one-shots (R1–R3).
- **Failing test** `native/tests/test_robot_tier_boot.py::test_heartbeat_and_identity`. Red today:
  `import physical_ai_server.physical_ai_server` fails without ROS (CONFIRMED:
  `ModuleNotFoundError: No module named 'physical_ai_interfaces'` in my import probe).
- **risk** high · **lenses** correctness, delivery, regression

## C4-06 — The rosbridge subset and the MJPEG source inside the robot tier
- **Summary.** Write `native/engine/edubotics_robot/rosbridge.py` (Appendix 1 A5: `subscribe`,
  `unsubscribe`, `call_service`; per-client min/min merge; latched replay; concurrent calls; default
  filling; base64; every publishing op refused), `mjpeg.py` (`multipart/x-mixed-replace` passthrough
  of the newest JPEG of a topic) and `internal_http.py` (aiohttp on `127.0.0.1:0`, the internal secret
  header on every request). Write the transcript harness and the cases t01, t02 of Appendix 1 A7.
- **dependsOn** C4-05 · **externalGates** `SPIKE-RUN`
- **layers** native-engine
- **files.may** `native/engine/edubotics_robot/rosbridge.py`, `mjpeg.py`, `internal_http.py`,
  `native/tests/test_rosbridge_subset.py`, `native/tests/differential/rosbridge_transcript.py`,
  `native/tests/fixtures/rosbridge_reference/**`, `native/tests/characterisation/**`
- **files.mustNot** `PKG/**`, `MGR/**`
- **testCommands** T-NATIVE (`tests/test_rosbridge_subset.py`), T-DIFF (rosbridge + t01, t02), and the
  roslib check `node native/tests/js/roslib_client.mjs` (the app's own `roslib` 1.4.1 from
  `MGR/node_modules` against the adapter: subscribe, call, unsubscribe)
- **acceptance** All 14 rows of Appendix 1 A5; `task_status_is_not_replayed`; a client `publish` on
  `/leader/joint_trajectory` reaches no subscriber (asserted on the bus) and logs one WARNING; a
  request without the internal secret is closed before the WebSocket upgrade; t01 and t02 differ from
  the reference only by `INTENTIONAL` entries.
- **Failing test** `native/tests/test_rosbridge_subset.py::test_missing_service_answer_is_byte_equal`
  with the expected value CONFIRMED on real rosbridge:
  `{"op":"service_response","service":"/nope/service","values":"Service /nope/service does not exist","result":false,"id":"c1"}`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-07 — The station front: zones, sessions, static files, proxies
- **Summary.** Write `native/engine/edubotics_station/` front (`__main__.py`, `front.py`, `zones.py`,
  `session.py`, `ports.py`, `static.py`, `proxy.py`, `logging_redact.py`): Appendix 4 B2 and B3 for the
  LOCAL zone and the internal hop. The lan zone's listener is NOT bound in this package (C7-03).
- **dependsOn** C4-06 · **externalGates** `B-S12` (a second Windows account gets nothing), `SPIKE-RUN`
- **layers** native-engine
- **files.may** the eight files above, `native/tests/test_front_local_zone.py`,
  `native/tests/test_front_rebinding.py`, `native/tests/test_front_proxy.py`,
  `native/tests/test_front_no_token_in_logs.py`, `native/tests/test_stable_port.py`
- **files.mustNot** `MGR/nginx*.conf*` (they are the reference, read by the tests), `PKG/**`
- **testCommands** T-NATIVE (the five files), T-WIN
- **acceptance** (1) `Host: evil.example` → connection closed, on every path (the cases of
  `RAS/tests/test_student_nginx_rebinding.py`, ported). (2) No cookie → 401 on `/`, `/rosbridge`,
  `/video/stream`, `/daten-api/x`, `/api/system/status`; `/__session` with a used or wrong key → 403.
  (3) WebSocket upgrade with a foreign or absent `Origin` → 403 before the relay opens. (4) The four
  security headers on every response; the cache rules of B2. (5) A request whose path or `Referer`
  contains `/daten-api/` produces no log record that contains the token (35 request shapes, the
  T1-1 list of `datenNginx.test.js`). (6) `stable_port(sid)` returns the same port on a second call
  and the next free one when the first is taken; the chosen port is persisted. (7) The relay keeps a
  `/rosbridge` connection open across a robot-tier restart attempt only until the tier's socket
  closes, then closes the browser side with code 1012 so `rosConnectionManager` reconnects.
- **Failing test** `native/tests/test_front_local_zone.py::test_every_path_needs_the_host_cookie`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-08a — The station's `/api/system`, settings, and ownership of the robot tier
- **Summary.** Write `native/engine/edubotics_station/system_api.py`, `settings.py`, `policy.py`,
  `supervisor.py` (start order arm link → capture → robot tier; stop order robot tier → arm link →
  capture; robot-tier respawn after 2.0 s, R13), `robot_env.py` (`FORWARDED`, `RETIRED`),
  `protokoll.py`, `netcheck.py`, `texts_de.py`; record the contract fixture from the Pi agent
  (Appendix 4 B4). The arm link and the capture process are started through two small adapters that
  this package gives FAKE implementations for tests; the real ones arrive with C4-09 and C4-10.
- **dependsOn** C4-07 · **externalGates** —
- **layers** native-engine
- **files.may** the files above, `native/tests/tools/record_system_contract.py`,
  `native/tests/fixtures/system_api_contract.json`, `native/tests/system_contract_intentional.py`,
  `native/tests/test_system_api_contract.py`, `native/tests/test_station_lifecycle.py`,
  `native/tests/test_robot_env.py`, `native/tests/test_policy.py`, `native/tests/test_texts_de.py`,
  `.github/scripts/german_detail_lint.py` (one scope), `RAS/tests/test_scene_profile_value_table.py`
- **files.mustNot** `RAS/pi_agent/**` (read only), `MGR/**`
- **testCommands** T-NATIVE (the five test files), T-DEPSFREE (`-p "test_scene_profile_value_table.py"`),
  `python .github/scripts/german_detail_lint.py`
- **acceptance** (1) Key-set and type equality with the fixture for every route of B4, differences
  only in `system_contract_intentional.py`. (2) The station stops a robot tier it finds running at its
  own start and nothing but `POST /environment/start` starts one. (3) `environment/start` while
  `hardware_ready` is false → 409 with a German `message`; while a start is in flight → 503 within
  the bounded wait (the Pi's `_LIFECYCLE_LOCK_WAIT_S` rule), never a blocked request. (4)
  `test_robot_env.py`: every `EDUBOTICS_*` name the server package reads is in `FORWARDED` or
  `RETIRED`; `RETIRED` names the compose-only keys with the reason. (5) Three robot-tier exits inside
  60 s stop the respawn and put a German `[FEHLER]` line into the Protokoll.
- **Failing test** `native/tests/test_system_api_contract.py::test_status_keys_and_types`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-08b — React: station mode (RC-1 … RC-6)
- **Summary.** The six named React changes of Appendix 4 B5, rows RC-1 to RC-6, and nothing else.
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
  `host_kind: 'pi'` equals today's.
- **Failing test** `MGR/src/utils/__tests__/piMode.station.test.js::a station marker on a loopback page shows the System tab and starts no robot login`.
  Red today: `fetchPiMarker` returns a boolean and the nav filter is `piMode || !n.piOnly` (CONFIRMED).
- **risk** medium · **lenses** correctness, regression

## C4-09 — The arm bridge: the arm link in place of the arm container
- **Summary.** Write `native/engine/edubotics_robot/arm_bridge/` against spec B's seam contract
  (`SPEC-B` §8; `edubotics_armlink.client.ArmLinkClient`): `link_iface.py` (the interface the bridge
  uses, frozen here), `link_adapter.py` (the ONLY module that imports `edubotics_armlink`),
  `fake_link.py` (an in-process fake of the interface for unit tests), `heartbeat.py` (calls
  `client.heartbeat()` at 20 Hz from a runtime timer in its own callback group on the node's MAIN
  executor, and only while the sensor loop's liveness stamp is younger than 1 s — an executor-driven
  loop, never a free-running thread), `state.py` (`on_follower` → `/joint_states`: names
  `joint1 … joint5, RL_joint`, position, velocity, `load_frac` as effort, header stamp = epoch time
  mapped from `board_us`), `rail.py` (the one subscriber of `/leader/joint_trajectory`: while the node's
  `on_inference` is true the board is in mode `setpoint` and every message's last point is one
  `setpoint(q)`; otherwise every message is one `traj(points, mode='replace')` with the message's own
  `time_from_start` values), `torque.py` (`/v1/set_torque` + the legacy alias: `True` → `energise()`,
  `False` → `torque_off()`; the answer's `message` is the result's `sentence_de`), `home.py` (`/v1/home`
  + `/edubotics/home_arm`; Appendix 2 T13), `tower_state.py` (T14), `activation.py`
  (`/edubotics/activate`, `/edubotics/activation_state`, the profile statement T6; in this package the
  sequence is `home` only), `events.py` (`on_event`, `on_link_state` → one German notice on
  `/task/status` and the latched `/edubotics/arm_events`). Wire it into `bootstrap` BEFORE the node is
  constructed. The STATION starts the arm-link process (`python -I -m edubotics_armlink --ipc <address>
  …`, the authkey on its first stdin line) and hands address and key to the robot tier on the robot
  tier's stdin; a scan with the robot tier down uses a short-lived arm-link process of its own
  (`connect`, `firmware_info`, `shutdown`), because the arm link serves one client at a time.
- **dependsOn** C4-05, C4-08a · **externalGates** `B-ARMLINK-API` (spec B's B14 merged: dev IPC),
  `B-SOFTBOARD` (B08), `OWNER-SIGNOFF-BOOT` (PLAN §2.4 "Boot", "Energise"; the dropped
  `EDUBOTICS_REQUIRE_ACTIVATION=0` rollback, question Q-C6), `RIG-V1-HAT` (real proof). The frozen
  protocol (`B-PROTOCOL-FREEZE`, B18) is needed before C7-01, not before this package.
- **layers** native-engine, 3 (arm bring-up)
- **files.may** `native/engine/edubotics_robot/arm_bridge/**`, `native/engine/edubotics_robot/bootstrap.py`,
  `native/engine/edubotics_robot/texts_de.py`, `native/engine/edubotics_station/armlink_adapter.py`,
  `supervisor.py`, `native/tests/test_arm_bridge_*.py`, `native/tests/test_activation_bridge.py`,
  `native/tests/test_tower_state_bridge.py`, `native/tests/test_no_devboard_import.py`
- **files.mustNot** `RAS/docker/open_manipulator/*.py` (imported as libraries, not edited), `PKG/**`,
  `native/armlink/**`, `native/protocol/**`, `native/firmware/**`, `native/devboard/**` (spec B's)
- **testCommands** T-NATIVE (`tests/test_arm_bridge_*.py tests/test_activation_bridge.py tests/test_tower_state_bridge.py tests/test_no_devboard_import.py`),
  T-DEPSFREE (`-p "test_feetech_*.py"`, `-p "test_tower_state_topic.py"`, `-p "test_activation_agent.py"`,
  `-p "test_native_armlink_*.py"`)
- **acceptance** (1) Before `/edubotics/activate` the link sees `connect`, `heartbeat` and one
  `energise()` and nothing else; `energise()` is sent from the bridge's first timer tick after the
  executor spins (a heartbeat already flows), never from `bootstrap`. (2) A home glide the floor or tower decision
  refuses calls no link method, leaves torque on and answers the driver's German sentence unchanged.
  (3) Outside inference an n-point rail message is exactly one `traj` whose `(t, q)` equal the
  message's; during inference each message is exactly one `setpoint`. (4) A refused `energise()`
  answers `success False` with the result's `sentence_de`, byte for byte, and `_last_torque_reason()`
  carries it. (5) `/joint_states` stamps are epoch seconds, strictly increasing. (6)
  `/edubotics/tower_state` is never re-judged while the follower sample's mode says a trajectory
  executes. (7) `on_link_state` reporting the board lost, or an event that says the firmware
  restarted, sets the activation state to `failed` with the code's sentence and requires a new
  activate. (8) `app_too_old` → `hardware_ready: false` with the code's sentence; `firmware_too_old`
  → the update offer of C7-02; nothing ever downgrades. (9) No heartbeat is sent while the sensor
  loop's stamp is older than 1 s, and none from any thread that is not an executor thread (the fake
  link records the calling thread). (10) `test_no_devboard_import.py`: no module under
  `native/engine`, `native/capture`, `native/host`, `native/sandbox` imports `edubotics_devboard` or
  `native/bench` outside `native/tests`. (11) One end-to-end test runs the bridge against spec B's
  soft board (`edubotics_devboard.softboard`) on the Linux and macOS legs.
- **Failing test** `native/tests/test_arm_bridge_home.py::test_a_refused_glide_calls_no_link_method_and_keeps_torque`
  (input: joints from `RAS/tests/fixtures/v1_limp_starts_b.json` that the driver's check refuses).
- **Default / alternative.** Default: spec B's client is §8.3 of spec B as written on 2026-11-25. If a
  method changes before B18, only `link_adapter.py` changes; `link_iface.py` is this package's.
- **risk** high · **lenses** correctness, delivery, regression

## C4-10 — The capture process and its ingest
- **Summary.** Write `native/capture/edubotics_capture/` (`__main__.py`: builds `camera_bridge.CameraBridge`
  from the roles the station passes, runs `scene_split.selftest()` first, serves the station's
  enumeration, preview and probe requests on its control pipe) and
  `native/engine/edubotics_robot/capture_ingest.py::NativeCameraIngest` (Appendix 2 T4). Add the
  `CONNECT_PREAMBLE` constant to `camera_bridge._ConnectMixin._connect`. Replace C4-08a's fake capture
  adapter by the real one.
- **dependsOn** C4-08a · **externalGates** `B-S16` (MSMF in `opencv-python-headless`), `SPIKE-RUN`,
  `O5` (wrist camera hardware; software path does not wait)
- **layers** native-capture, native-engine, 2 (one constant in the old GUI's bridge)
- **files.may** `native/capture/edubotics_capture/**`, `native/engine/edubotics_robot/capture_ingest.py`,
  `native/engine/edubotics_station/capture_adapter.py`, `RAS/gui/app/camera_bridge.py` (the preamble only),
  `native/tests/test_capture_*.py`, `native/tests/test_system_scene_profile.py`,
  `RAS/tests/test_scene_capture_owner_guard.py` (scan root)
- **files.mustNot** `RAS/gui/app/scene_split.py`, `RAS/docker/open_manipulator/scene_split.py`,
  `RAS/docker/open_manipulator/camera_ingest_node.py`, `RAS/gui/app/win_camera.py`
- **testCommands** T-NATIVE (`tests/test_capture_*.py tests/test_system_scene_profile.py`), T-DEPSFREE
  (`-p "test_camera_*.py"`, `-p "test_scene_*.py"`), T-WIN
- **acceptance** (1) With `CONNECT_PREAMBLE == b''` the old bridge sends byte-identical streams
  (`test_camera_bridge_d21.py` unchanged and green). (2) The ingest publishes nothing for a connection
  without the preamble and binds only `127.0.0.1`. (3) Under `tower_v1` an id-1 frame that is not
  640 × 480 is dropped (G7b) and ids 16/17 appear on their topics. (4) Ticking the tower box runs the
  probe; a refusal stores `legacy` and answers `SCENE_PROBE_REFUSED_DE`. (5) Killing the capture
  process makes the station restart it, and the recorder sees a source stop, not a crash.
- **Default / alternative.** Default: one OpenCV provider (`opencv-python-headless`) for every
  process. If S16 shows the headless wheel has no MSMF backend: the capture process alone gets
  `opencv-python` in its own site directory (`{app}\site-capture`); no process ever imports both.
- **Failing test** `native/tests/test_capture_ingest.py::test_a_connection_without_the_preamble_publishes_nothing`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-11 — The tower kit is whole: inventory gate
- **Summary.** Tests only, plus the glue they expose as missing: `native/tests/test_tower_kit_inventory.py`
  asserts, for every row T1 … T23 of Appendix 2, that the piece is reachable in a running robot tier
  (topic exists with its QoS, service answers, symbol imported from the stated file);
  `native/tests/test_tower_kit_e2e.py` runs, against the robot tier with the fake link and
  detection-level frames from `SRV/test/autocal_sim.py::mat_check_frames`, the sequence statement
  `tower_v1` → `/calibration/start mat_check` → state `needs_arm_check/none`, then with a stored arm
  check → `ok`, then a real `/workflow/start` passes `program_start_gate`, and under `legacy` is
  refused with `camera_not_tower`. Adds transcript case t06.
- **dependsOn** C4-09, C4-10 · **externalGates** `RIG-V1-HAT` + the kit (the arm check itself)
- **layers** native-engine, 9
- **files.may** `native/tests/test_tower_kit_inventory.py`, `native/tests/test_tower_kit_e2e.py`,
  `native/tests/test_stop_flow.py`, `native/tests/characterisation/t06_*`,
  `native/engine/edubotics_station/system_api.py` (only `GET /status`'s running-tier keys if the e2e shows a gap)
- **files.mustNot** `PKG/workflow/**`, `PKG/scene_provenance.py`
- **testCommands** T-NATIVE (the three files), T-SERVER (`test/test_autocal_*.py test/test_tower_guard.py test/test_scene_*.py test/test_studio_camera*.py`)
- **acceptance** 23 inventory rows pass or are marked `carried_by: <later package>` exactly as
  Appendix 2 says (T18 → C5-05, T19 → C5-05, T8's rest pose → C5-04, T23 → C6-02); no row is absent.
- **Failing test** `native/tests/test_tower_kit_inventory.py::test_every_piece_is_live` (red until
  C4-09 and C4-10 are in).
- **risk** medium · **lenses** correctness, regression

## C4-12 — The host: window, session bootstrap, supervision, close guard; the Phase 4 end-to-end run
- **Summary.** Write `native/host/edubotics_host/` (`__main__.py`, `window.py` — pywebview `edgechromium`,
  persistent non-roaming profile under `<data root>\webview`, `private_mode=False`; `supervisor.py` —
  starts the station, restarts it with back-off, shows the German crash page from a local file while
  it is down; `session.py` — mints the one-time key, navigates to `/__session?k=…&next=/?_v=<version>&fresh=<nonce>`;
  `single_instance.py` — the `Local\` mutex, focus the existing window; `close_guard.py` — cancels the
  window's close, raises `edubotics:close-requested`, falls back to a native German message box when
  the page does not answer within 5 s; `texts_de.py`) and RC-8. Add the Playwright run
  `native/tests/e2e/phase4.spec.mjs`.
- **dependsOn** C4-08b, C4-11 · **externalGates** `SPIKE-RUN`, `SCHOOL-PC` (WebView2 on a locked-down PC),
  `RIG-V1-HAT` (the gate's real half)
- **layers** native-host, 6
- **files.may** `native/host/edubotics_host/**`, `MGR/src/components/StationCloseGuard.jsx` + its test,
  `MGR/src/StudentApp.js` (the mount only), `native/tests/test_host_*.py`, `native/tests/e2e/**`
- **files.mustNot** `RAS/gui/**`, `native/engine/edubotics_station/**` except `system_api.py`'s `POST /host/close`
- **testCommands** T-NATIVE (`tests/test_host_*.py`), T-REACT, `npx playwright test native/tests/e2e/phase4.spec.mjs` (Chromium, against the station with the fake link and synthetic cameras), T-WIN
- **acceptance** (1) A second launch focuses the first window and exits. (2) Killing the station shows
  the crash page within 3 s and the app is usable again after the restart without a manual reload.
  (3) The one-time key is never in a log, never in `argv` of any process (asserted by listing the
  children's command lines). (4) Playwright: login (against a stub cloud), System page → „Umgebung
  starten", the Startseite twin moves with the fake link's joints, both camera tiles show frames,
  „Roboter aktivieren" reaches `active`, the calibration panel reaches `ok` with the synthetic kit.
  (5) Closing the window with a running recording finalizes it (the saved episodes load) before the
  processes exit.
- **Failing test** `native/tests/test_host_session.py::test_the_key_is_single_use_and_never_on_a_command_line`.
- **risk** high · **lenses** correctness, delivery, regression

## C4-13 — Phase 4 documentation
- **Summary.** Add the section „Native app (in progress)" to CLAUDE.md (Appendix 3 C5's interim rule),
  `docs/NATIVE-ARCHITECTURE.md` (process tree, zones, how to run the station from a checkout), the
  dated narrative in `docs/CLAUDE-CHANGELOG.md`, and in `docs/KNOWN-ISSUES.md` the open gates
  (`RIG-V1-HAT`, `SCHOOL-PC`, the Windows budget of the tower guard, S11's bar).
- **dependsOn** C4-12 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/NATIVE-ARCHITECTURE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md` · **files.mustNot** everything else
- **testCommands** T-DEPSFREE (`-p "test_no_icon_glyphs.py"`), `python .github/scripts/german_detail_lint.py`
- **acceptance** Every sentence of CLAUDE.md that Phase 4 made false for `main` is named in the new
  section with the branch it still holds on; symbols, not line numbers.
- **risk** low · **lenses** combined

---

# Phase 5 — recording, Daten, Cloud-Inferenz on the V1

## C5-01 — The V1 records: profile flags, the wrist camera role, the recorded action, per-source clocks
- **Summary.** `_V1_STUDIO`: `recordable`, `editable`, `trainable`, `inferable`, `has_leader` true,
  `follower_only` false, `display_name_de` „V1", a `help_de` without „Nur für Roboter Studio";
  `camera_roles=('scene','gripper')`. `config/v1_studio_config.yaml`: the `gripper` camera and
  observation, and a new key `leader_action_topic: /leader/action`. `Communicator`: when the profile's
  config names `leader_action_topic`, the LEADER SOURCE subscribes there and takes the message's
  header stamp (stamp 0 keeps today's arrival rule), while `joint_publishers` keeps publishing the
  command rail. `capture_timeline`: `SourceHistory`/`ClockMap` take `max_lag_s` per source; the
  follower and the leader-action sources of a profile with `leader_action_topic` get `None` (no lag
  clamp). The arm bridge publishes `/leader/action` (spec B's `LeaderSample.action_rad`, the mapped leader
  reading BEFORE any clamp, as a one-point `JointTrajectory` stamped with the sample's
  `arrival_mono_ns` converted to epoch time) only while `on_teleop_state` says `ON` — never in
  `PREPARED`, where samples already flow.
  `init_ros_params` drops the `gripper` camera when `EDUBOTICS_WRIST_CAMERA != '1'`. START_RECORD is
  refused with `record_texts_de.TELEOP_OFF_START_DE` while teleop is off.
- **dependsOn** C4-11 · **externalGates** `B-BENCH-TELEOPLAG` (O8), `B-BENCH-STALL`, `O4` (mapping),
  `O5-geometry`, `B-S11`, `B-S13`
- **layers** 5, native-engine, 2/3 (the two thin registries until C7-06)
- **files.may** `PKG/robot_profiles.py`, `SRV/config/v1_studio_config.yaml`,
  `PKG/communication/communicator.py`, `PKG/communication/capture_timeline.py`,
  `PKG/physical_ai_server.py` (`init_ros_params`, the START_RECORD refusal),
  `PKG/data_processing/record_texts_de.py`, `native/engine/edubotics_robot/arm_bridge/leader_action.py`,
  `RAS/gui/app/constants.py` and `RAS/pi_agent/constants.py` (the `v1_studio` rows, kept in lockstep),
  `MGR/src/components/Record/model/recordCopy.js` only if the sentence is shown from the page, the
  tests of all of them, `native/tests/test_leader_action.py`, `native/tests/test_two_process_clock.py`
- **files.mustNot** `SRV/config/omx_f_config.yaml`, `PKG/safety/**`, `PKG/workflow/**`,
  `PKG/data_processing/data_manager.py`'s FSM
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_robot_profile_lockstep.py"`, `-p "test_record_r5_lockstep.py"`),
  T-NATIVE (`tests/test_leader_action.py tests/test_two_process_clock.py`), T-REACT
- **acceptance** (1) With the OMX config nothing changes: the golden record tests and
  `test_capture_timeline*.py` pass unedited. (2) A take recorded from the fake link stores, for every
  frame, `action == mapped leader reading` at the newest leader sample at or before the frame's
  observation instant — also when the link reports that the SENT goal was clamped (the fake clamps
  joint 3; the dataset must not show the clamp). (3) Injected engine stalls of 0.5 s and 1.0 s
  between two frames produce no `Signalaussetzer` re-record and no lost slot beyond the existing
  `CATCHUP_MAX_S` rule. (4) Teleop off → START answers `TELEOP_OFF_START_DE`; teleop turning off
  during a take ends the session by the existing source-stop rule naming the leader. (5) Two
  processes' `time.monotonic()` readings taken around one pipe round trip differ by less than the
  round trip (the assumption of Appendix 3 C4 item 4), on every CI leg.
- **Failing test** `SRV/test/test_recorded_action_is_the_leader_reading.py::test_a_clamped_goal_is_not_what_is_recorded`
  (new; drives `Communicator` + `SlotSampler` with a leader-action history and a rail history that
  differ). Red today: the V1's leader source IS the rail (`v1_studio_config.yaml`
  `leader:/leader/joint_trajectory`, CONFIRMED).
- **Default / alternative.** Default: relay in the arm link, leader samples stamped on the PC. If the
  teleop-lag bench fails and the owner's fallback applies (leader on the HAT's bus, teleop on the
  board): `/leader/action` is fed from the board's state frame (the mapped leader field) with the
  BOARD stamp, one clock domain; nothing above `leader_action.py` changes.
- **risk** high · **lenses** correctness, delivery, regression

## C5-02 — Teleop is a state: activation `home → sync → teleop`, the gates re-keyed, link loss
- **Summary.** The arm bridge publishes the latched `/edubotics/teleop_state`
  (`{"v":1,"teleop":bool,"reason":…,"seq":n}`), subscribed on the sensor node.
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
  because spec B's `teleop_on()` refuses unless every one of the six is within 0.30 rad and the
  PREPARE is at most 10 s old. After the glide it prepares again; a leader that moved meanwhile gets
  ONE more glide, then activation fails with „Bitte den Leader-Arm ruhig halten und erneut aktivieren."
  Only then `teleop_on()`. `/api/system/roboter-studio/leader-disable` calls `teleop_off()` at once;
  `leader-enable` is the student's action that runs sync + start. `on_teleop_state(LOST)` (the board's `teleop_lost` / `link_lost` latch) publishes one German notice;
  the bridge calls `clear_latch` only inside `leader-enable` or a new activate, never on its own.
- **dependsOn** C5-01 · **externalGates** `B-BENCH-LINKLOSS`, `OWNER-SIGNOFF-TELEOP-GATES`
  (PLAN §2.4: link loss in teleop, resume rule, sync glide guarded — each in principle, conditional on
  its bench), `RIG-V1-HAT`
- **layers** native-engine, 5, 8, 9 (the gates' consumers)
- **files.may** `PKG/safety/collision_monitor.py` (`leader_appears_active` only),
  `PKG/guarded_glide.py` (new), `PKG/physical_ai_server.py` (ONLY: the mixin in the class bases, and
  `_plan_manual_home_legs` gaining an optional `target` whose default reproduces today's call),
  `native/engine/edubotics_robot/arm_bridge/teleop.py`, `activation.py`, `sync_glide.py`,
  `native/engine/edubotics_station/system_api.py` (the three roboter-studio routes),
  `native/engine/edubotics_robot/texts_de.py`, `native/tests/test_teleop_gates.py`,
  `native/tests/test_sync_glide.py`, `native/tests/test_link_loss_flow.py`,
  `SRV/test/test_collision_workflow_gate_c1_high6.py`
- **files.mustNot** the five leader-gate call sites in `PKG/physical_ai_server.py` (`_cloud_leader_active`,
  `_manual_leader_blocks`, `workshop_record_callback`'s `start_leader`, `_leader_teach_sample`,
  `_launch_workflow`; a test asserts their text is unchanged), `PKG/workflow/home_planner.py`,
  `PKG/workflow/fixture_guard.py`, `MGR/**`
- **testCommands** T-NATIVE (the three files), T-SERVER, T-REACT
- **acceptance** With teleop on, each of these answers its existing German refusal and sends nothing
  to the link: a real `/workflow/start`; `/edubotics/cloud_inference/start` (a RUNNING cloud run is
  ended within 1 s of teleop turning on); `/workshop/jog` (incl. mode `home`); `/workshop/hand_guide`
  on; `/workshop/record` `start`; `/workshop/replay`. `start_leader` REQUIRES teleop on. NOT gated,
  each asserted: a simulator `/workflow/start`, `hand_guide` off, `/workshop/capture_pose`,
  `/workshop/mark_destination`. A sync glide the tower guard or the floor refuses moves nothing, and
  activation ends `failed` with the planner's German sentence. `teleop_on()` is never called without a
  PREPARE of the same attempt; a `teleop_not_synced` answer ends the attempt with the code's sentence;
  teleop state `LOST` is never left except through `leader-enable` or a new activate.
- **Failing test** `native/tests/test_teleop_gates.py::test_a_real_program_is_refused_while_teleop_is_on`.
  Red today: on the V1 `leader_appears_active()` is always False (the subscription is never created,
  `_init_collision_monitor`'s early return, CONFIRMED).
- **risk** high · **lenses** correctness, delivery, regression

## C5-03 — The V1 collision stop's engine half: the two-step recovery
- **Summary.** For a profile with `collision_source='board'` (new `ArmProfile` field; `v1_studio`
  only), `CollisionMonitorMixin` arms no detector and no `/collision_flag`; instead the arm bridge's
  collision event (spec B: the `COLLISION_HOLD` latch, the board already froze the source and relaxed
  in place) enters the EXISTING flow at `_trigger_collision_stop`'s consequences: discard
  the running episode, bump the record generation, `COLLISION(7)`, the CollisionModal; `HOME_FOLLOWER`
  calls `clear_latch({'collision'})` and glides to the V1 HOME (`safe_home_arm_rad` = HOME, owner Q16) through the floor-and-tower ladder;
  `RESUME_TELEOP` runs C5-02's sync + start; `FORCE_RESUME_TELEOP` keeps its meaning. Joint names,
  the safe home and the tolerance come from the profile, never from the OMX constants.
- **dependsOn** C5-02 · **externalGates** `B-BENCH-COLLISION`, `O10`, `OWNER-SIGNOFF-COLLISION`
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
  path). (2) The one-shot timers of the recovery are created with no `callback_group=` (R2). (3) With
  O10 = "teleop and recording only" (the default this package builds): a board `collision_stop` event
  that arrives while a program, a manual drive or a cloud run owns the arm is treated as an arm fault
  (C4-09's `events.py`: the run ends in German), never as the modal flow. (4) Nothing here changes a
  sample (the trip discards).
- **Default / alternative.** Default scope: the board's compiled `{TELEOP}`. If the owner widens O10:
  the bridge sends `config_tighten('collision_scope_add', …)` at robot-tier start, the same event
  enters the modal flow in the widened modes and step 2 becomes „Fortsetzen" without teleop; the
  change is confined to `collision.py`'s mode table and needs a new sign-off.
- **Failing test** `SRV/test/test_board_collision_fsm.py::test_a_board_stop_discards_the_take_and_opens_the_modal`.
- **risk** high · **lenses** correctness, delivery, regression

## C5-04 — The orderly end: glide to the rest pose, then torque off
- **Summary.** Add `REST_POSE` per arm to the fixture contract block (`scene_fixture.py`), update its
  sha256 pin, re-export `sceneFixture.json`, mirror it in `feetech_geometry.py`. `POST
  /environment/stop` and `POST /host/close` ask the robot tier for the orderly end: end what runs
  (recording finalized without upload, cloud bye, program stop), then, when the arm is torqued and
  activated, call C5-02's `run_guarded_glide(REST_POSE, …)` (the floor-checked ladder with the tower
  rung), verify arrival, torque off. When the plan is refused: answer 409 `rest_glide_refused` with the fall
  direction; the page shows the existing tower question and re-sends with `force: true`, which torques
  off without the glide. A limp arm is never glided.
- **dependsOn** C5-02 · **externalGates** `O7/RG-H1` (HOME decides the pose), `OWNER-SIGNOFF-REST-POSE`
  (the value and the contract change), `RIG-V1-HAT`
- **layers** 9 (fixture contract), native-engine, 6 (`sceneFixture.json`, RC-8's refusal branch)
- **files.may** `PKG/workflow/scene_fixture.py`, `SRV/test/test_scene_fixture.py`,
  `MGR/src/components/Workshop/fixture/sceneFixture.json`, `RAS/docker/open_manipulator/feetech_geometry.py`
  (the mirror literal), `native/engine/edubotics_robot/orderly_end.py`, `native/engine/edubotics_station/system_api.py`,
  `MGR/src/components/StationCloseGuard.jsx`, `MGR/src/pages/SystemPage.js` (the 409 branch),
  `classroom_kit/*.pdf` (regenerated: the hash line), `native/tests/test_orderly_end.py`,
  `SRV/test/test_rest_pose_route.py`
- **files.mustNot** `PKG/workflow/fixture_guard.py`, `home_planner.py`, `arm_cells.py`, any `TOWER_*`
  constant
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_scene_fixture_lockstep.py"`), T-NATIVE (`tests/test_orderly_end.py`), T-REACT
- **acceptance** (1) `test_rest_pose_route.py`: from HOME, from the observation pose and from every
  corner of the printed zone at hover height the ladder finds a route to `REST_POSE` that the tower
  guard passes with the uncalibrated residual, and at `REST_POSE` `limp_fall_direction` is not `back`.
  (2) A refused plan moves nothing and changes no torque until `force`. (3) `contract_hash()` changed
  exactly once; a stored arm check from before answers `needs_arm_check/contract_changed`. (4) Stop
  order and budgets hold (`native/tests/test_stop_budget.py`).
- **The value is NOT in this spec.** It is derived in this package by search under the constraints of
  acceptance (1) and confirmed on the rig; the owner signs the number.
- **Failing test** `SRV/test/test_rest_pose_route.py::test_every_start_reaches_the_rest_pose_clear_of_the_tower`.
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
  `scene_provenance.py` (the unguarded directory open; `O_NOFOLLOW`), `dataset_paths.py` (the three
  roots honour `EDUBOTICS_DATA_ROOT`), `inference/cloud_contract.py::ACTIVE_MARKER_PATH`,
  `physical_ai_server.py::_init_code_rpc`'s directory and the four `EDUBOTICS_CALIB_DIR` defaults.
  The sidecar closes its readers of a dataset before a swap of that dataset (a lease notice on its
  control line) and the swap retries with back-off.
- **dependsOn** C4-11 · **externalGates** `B-S10`, `B-S9` (long paths), `SPIKE-RUN`
- **layers** 5 (Daten, recorder), native-engine
- **files.may** `PKG/utils/platform_compat.py` and the files named above, their tests,
  `SRV/test/test_platform_compat.py`, `native/tests/platform_skips.json` (entries removed),
  `RAS/tests/test_daten_contract_lockstep.py`
- **files.mustNot** `PKG/data_processing/v3_surgery.py`'s engine, `dataset_sync.decide`, the upload's
  gate order in `hub_sync.upload`
- **testCommands** T-SERVER (ubuntu AND windows legs), T-DEPSFREE, `python .github/scripts/daten_smoke.py` on both legs
- **acceptance** (1) On Linux and macOS every changed function behaves as before (the existing Daten
  tests pass unedited; `stage_lock` still uses `flock`). (2) On Windows: `import
  physical_ai_server.daten.library` works; `write_stamp` writes the stamp; a download and an edit
  start (no `FileNotFoundError: 'nice'`); `kill_tree` ends a worker and its children;
  `daten_smoke.py` passes with a second process holding one mp4 of the dataset open during the swap.
  (3) The data root is `<data root>\datasets`, never under a roaming folder, and a dataset name whose
  longest file path would exceed 240 characters is refused at START in German.
- **Default / alternative.** Default: quiesce the sidecar's readers + retry. If S10 shows a swap still
  fails under a real-time scanner: generation directories (`<name>.gen-<n>` plus an atomically
  replaced pointer file), confined to `hub_sync.swap_in` / `recover` and `dataset_paths`.
- **Failing test** `SRV/test/test_platform_compat.py::test_hub_sync_imports_without_fcntl` — CONFIRMED
  red today: with `fcntl` unimportable, `hub_sync`, `daten.hub_reads`, `daten.library` and
  `daten.node_service` fail to import (my simulation); and
  `SRV/test/test_scene_provenance.py::test_write_stamp_on_a_platform_without_directory_fsync`.
- **risk** high · **lenses** correctness, delivery, regression

## C5-06 — The Hugging Face token lives in memory
- **Summary.** `hf_token_store` gets backends: the file slot (today, kept for POSIX test runs) and a
  memory slot owned by the robot-tier process, selected by `EDUBOTICS_HF_TOKEN_SLOT=memory`. Children
  (the HF worker, the download worker, the sidecar) read through `hf_token_store.read()`, which in a
  child asks the robot tier over a `multiprocessing.connection` channel with an `authkey` handed to
  the child at spawn. One factory, `hf_token_store.hub_api()`, builds every `HfApi`; the robot tier
  sets `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` and `HF_HOME=<data root>\hf`. The public token key file goes
  to `<data root>\run\robot-key\`.
- **dependsOn** C5-05 · **externalGates** —
- **layers** 5, native-engine
- **files.may** `PKG/data_processing/hf_token_store.py`, `hf_api_worker.py`, `hub_sync.py` (the
  `HfApi()` line), `data_manager.py` (its `HfApi()` lines), `PKG/daten/hub_reads.py`,
  `download_worker.py`, `PKG/data_processing/hf_token_crypto.py` (`KEY_FILE_DIR` resolution),
  `native/engine/edubotics_robot/bootstrap.py`, `SRV/test/test_hf_token_memory.py`, transcript t03
- **files.mustNot** the wire (`SetHFUser.srv`, the state topic's keys), `hf_token_crypto`'s envelope
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_hf_*.py"`), T-NATIVE (t03)
- **acceptance** (1) With the memory slot no file anywhere under the data root or `%TEMP%` contains
  the token after a set, an upload and a download (the test greps the tree). (2) A child that holds no
  `authkey` gets no token. (3) AST fence: no `HfApi(` call in the package outside `hub_api()` and the
  two that pass an explicit `token=`. (4) The file slot's behaviour is unchanged
  (`test_hf_token_node_wiring.py` passes unedited). (5) After the robot tier exits the token is gone
  (a new tier reports `stored: false`).
- **Failing test** `SRV/test/test_hf_token_memory.py::test_no_file_holds_the_token`.
- **risk** high · **lenses** correctness, delivery, regression

## C5-07 — A model from another robot is refused
- **Summary.** Cloud API: `POST /inference/sessions` answers two additive keys, `dataset_robot_type`
  and `dataset_joint_names`, read anonymously from the training dataset's `meta/info.json` at its
  pinned revision by the pattern of `inference_sessions.dataset_scene_profile` (capped body, bounded
  wait, definite answers cached, never fails a reserve; `null` when unknown).
  `StartCloudInference.srv` gains `string model_robot_type` and `string[] model_joint_names`. The page
  keeps and sends them and disables Start with the reason (RC-10). The node refuses the start, before
  the mode claim, when both are known and `model_robot_type != data_robot_type` or the joint name
  lists differ, with `cloud_texts_de.OTHER_ROBOT_DE`.
- **dependsOn** C5-01 · **externalGates** `OWNER-MERGE-CLOUD` (a merge to `main` deploys W2)
- **layers** 7, 8, 6, interfaces
- **files.may** `RAS/cloud_training_api/app/services/inference_sessions.py`, `app/routes/inference.py`,
  `app/tests/test_inference_dataset_robot.py`, `app/tests/test_platform_token_scope.py`,
  `physical_ai_tools/physical_ai_interfaces/srv/StartCloudInference.srv`,
  `PKG/physical_ai_server.py` (`start_cloud_inference_callback`), `PKG/inference/cloud_texts_de.py`,
  `PKG/inference/cloud_contract.py`, the files of RC-10, `RAS/tests/test_cloud_inference_lockstep.py`,
  `SRV/test/test_cloud_inference_node.py`
- **files.mustNot** `RAS/modal_inference/**` (no Modal deploy), any migration, `cloud_protocol.py`
- **testCommands** T-CLOUD, T-SERVER, T-DEPSFREE (`-p "test_cloud_inference_lockstep.py"`), T-REACT
- **acceptance** (1) An OMX-trained model (`robot_type omx_f`, names ending `gripper_joint_1`) on a V1
  is refused in German at the page and at the node; nothing is claimed, no client is started. (2)
  Unknown on either side starts as today (refuse on proof). (3) An older page (no fields) and an older
  API (no keys) both keep working. (4) The lookup sends no `Authorization` header and never delays the
  reserve beyond the existing scene lookup's bound.
- **Failing test** `SRV/test/test_cloud_inference_node.py::test_a_model_of_another_robot_is_refused_before_the_claim`.
- **risk** high · **lenses** correctness, delivery, regression

## C5-08 — The recorder and Daten smokes on Windows, as a standard user
- **Summary.** Make `.github/scripts/record_fsm_smoke.py` and `daten_smoke.py` run on the native stack:
  `TaskInfo` from the shim; the two shutdown scenarios gain native twins
  (`shutdown_control_after_two_episodes`, `shutdown_parent_gone_after_two_episodes`) while the SIGINT /
  SIGTERM ones stay for a ROS image. Add the job `native-smokes-windows` to `native/ci/native-proof.yml`: it runs both smokes as a local
  standard user through spec B's `native/spikes/windows/run_as_standard_user.ps1`.
- **dependsOn** C5-05, C5-06 · **externalGates** `B-STDUSER-HARNESS`, `SPIKE-RUN`
- **layers** CI/CD, 5
- **files.may** `.github/scripts/record_fsm_smoke.py`, `.github/scripts/daten_smoke.py`,
  `native/ci/run_as_standard_user.ps1` (only if spec B delivers none),
  `native/ci/native-proof.yml` (plus its copy if C4-01b has landed), `native/tests/test_stop_budget.py`
- **files.mustNot** the scenarios' assertions (none is loosened; a scenario may only gain a platform
  twin), `PKG/**`
- **testCommands** T-WIN (`native-smokes-windows`), and on ubuntu `python .github/scripts/record_fsm_smoke.py`, `python .github/scripts/daten_smoke.py` with the native lock
- **acceptance** Both smokes exit 0 as a non-admin user on `windows-2025`; the job fails when the
  process token is elevated (it asserts `IsUserAnAdmin() == False` first); the shutdown twins load
  exactly the two saved episodes and leave no crash marker.
- **Failing test** the job itself (red until C5-05).
- **risk** medium · **lenses** correctness, delivery, regression

## C5-09 — V1 pictures for the Aufnahme page and the collision modal (RC-9)
- **Summary.** Render the three V1 strips and the V1 leader glyph with the existing renderer, register
  them in `robotAssets.js`.
- **dependsOn** C5-01 · **externalGates** `O4` (the leader's look, if it differs from a V1),
  `OWNER-RENDER-TOOL` (CLAUDE.md names the untracked renderer `tools/frontend-harness/render-robot-pictures.sh`;
  it is ABSENT from this checkout, CONFIRMED — the owner provides it, and this package commits it under
  `tools/frontend-harness/` so the pictures are reproducible)
- **layers** 6 · **files.may** RC-9's files, `tools/frontend-harness/**` · **files.mustNot** every other `MGR/src` file
- **testCommands** T-REACT, T-ESLINT
- **acceptance** `phasePicture('v1_studio', 'warmup'|'reset'|'collision')` answer strips whose files
  are pinned by size and sha256; an unknown profile still draws none.
- **Failing test** `icons/__tests__/robotAssets.test.js::the V1 has its three phase pictures`.
- **risk** low · **lenses** combined

## C5-10 — Phase 5 documentation and the trial protocol
- **Summary.** Update the interim CLAUDE.md section, the changelog and known issues; write
  `docs/NATIVE-TRIAL.md`: the record → train → Cloud-Inferenz trial (task, episode count, how success
  is counted, the OMX baseline's source — spec B — and the table the owner signs).
- **dependsOn** C5-08 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `docs/NATIVE-TRIAL.md`
- **testCommands** `python .github/scripts/german_detail_lint.py`
- **acceptance** The trial document names no pass number of its own; it names where the baseline
  comes from and who approves (PLAN §5 "Pass bars").
- **risk** low · **lenses** combined
