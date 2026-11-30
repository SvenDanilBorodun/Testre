# SPEC C — Appendix 6: work packages of Phase 6 (Roboter Studio and the sandbox) and Phase 7 (product)

Belongs to `SPEC-C-native-app.md` (§4 there is the index and defines the test command and gate ids).
Paths: `SRV` = `physical_ai_tools/physical_ai_server`, `PKG` = `SRV/physical_ai_server`,
`MGR` = `physical_ai_tools/physical_ai_manager`, `RAS` = `robotis_ai_setup`,
`RUN` = `RAS/docker/code_runner/runner`.

---

# Phase 6 — Roboter Studio and the sandbox

## C6-01 — Roboter Studio and the manual modes on the arm bridge
- **Summary.** Prove, and close the gaps of, every arm-moving Roboter-Studio path against the arm
  bridge: Blockly and code programs, jog, the manual home glide, hand-guide, manual record, replay,
  capture pose, Vormachen in hand and in leader mode. New code is only the CONSEQUENCE of a board
  event: a mixin `PKG/arm_faults.py::ArmFaultMixin.on_arm_fault(code, text_de)` that ends what owns
  the arm in German — a running program through `WorkflowManager.stop()` plus an `error` status with
  the sentence, a manual drive through `_manual_stop_event` plus `_publish_manual_notice`, a cloud run
  through `_end_inference(text, end_reason='robot_error')` — and is called by `arm_bridge/events.py`.
  Today a refused trajectory only logs in the driver and the program "finishes green"; from here it
  fails loud.
- **dependsOn** C5-02 · **externalGates** `B-ARMLINK-API`, `RIG-V1-HAT`
- **layers** 9, native-engine
- **files.may** `PKG/arm_faults.py` (new), `PKG/physical_ai_server.py` (the mixin in the class bases
  only), `native/engine/edubotics_robot/arm_bridge/events.py`, `native/engine/edubotics_robot/texts_de.py`,
  `native/tests/test_studio_on_bridge.py`, `native/tests/test_manual_on_bridge.py`,
  `native/tests/characterisation/t07_*`, `SRV/test/test_arm_faults.py`
- **files.mustNot** `PKG/workflow/**`, the manual arbiter (`_mode_lock`, `_recompute_on_manual_locked`,
  `_manual_exit_gen`), `motion._hold_motion_lock`, every lock order
- **testCommands** T-NATIVE (the two files, t07), T-SERVER (whole suite; it contains `test/test_code_*.py` and the `rig_emulation` cases)
- **acceptance** (1) A Blockly program (`home`, `bewege zu`, `Greife`, `ablegen bei`) on the fake
  link: the link receives trajectories whose waypoints equal the ones `_trajectory_publisher`
  published (count and values), and nothing else. (2) Hand-guide on → exactly one `torque(False)`; no
  goal reaches the link while limp (the fake link fails the test on one); hand-guide off →
  `torque(True)` and NO pre-hold message (`_follower_rail_is_ros2_control()` stays False for the V1).
  (3) A torque refusal's German reason appears in the service answer through `_last_torque_reason()`.
  (4) A board abort in the middle of a program ends the run with phase `error` and the sentence; the
  next start works. (5) Leader-mode Vormachen: `start_leader` with teleop on records the follower at
  25 Hz; teleop turning off discards the take with `leader_lost`. (6) The manual home glide's tower
  refusal and `/edubotics/home_glide_state` behave as in the node's existing tests.
- **Failing test** `native/tests/test_studio_on_bridge.py::test_a_board_abort_fails_the_program_in_german`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-02 — The code RPC over named pipes on Windows
- **Summary.** Add `PKG/workflow/code_transport.py` (stdlib only): `listen(address, security)` and
  `connect(address)` return objects with exactly the socket subset the code uses (`recv`, `sendall`,
  `settimeout`, `close`); AF_UNIX on POSIX (today's behaviour), named pipes on Windows through
  `ctypes` (`CreateNamedPipeW` with an explicit security descriptor and
  `FILE_FLAG_FIRST_PIPE_INSTANCE`, overlapped I/O for the timeouts). `code_rpc.CodeRpcServer` and
  `code_program.CodeProgram._connect_control` use it. `robot_api.py` renders both stubs with the
  second transport (Python: `CODE_RPC_PIPE`; Java: `RandomAccessFile` on the pipe path) and the four
  generated files are re-rendered. `runner_limits.STUDENT_ENV_NAMES` gains the Windows names.
- **dependsOn** C6-01 · **externalGates** `B-S4`, `SPIKE-RUN`
- **layers** 9, runner
- **files.may** `PKG/workflow/code_transport.py`, `code_rpc.py`, `code_program.py`, `robot_api.py`,
  `RUN/lib/robot.py`, `RUN/java/edubotics/Robot.java`, `Greifobjekt.java`, `RpcClient.java`
  (generated), `RUN/runner_limits.py`, `SRV/test/test_code_transport.py`,
  `SRV/test/test_robot_api_generated.py`, `RAS/tests/test_code_runner_limits_lockstep.py`,
  `native/tests/platform_skips.json`
- **files.mustNot** `robot_api.RPC_LIMITS` and every bound, `code_rpc._validate_call`,
  `RunSession.charge_call`, `RUN/java/edubotics/EduJson.java`, `Launcher.java`
- **testCommands** T-SERVER (ubuntu and windows), T-DEPSFREE (`-p "test_code_runner_*.py"`), javac compile of the Java tree (`EDUBOTICS_REQUIRE_JAVAC=1`)
- **acceptance** (1) On POSIX nothing changes: `test_code_rpc*.py`, `test_code_program_stop.py`
  unedited and green. (2) On Windows the same files run through pipes and are removed from the skip
  registry; `CODE_STOP_DEADLINE_S` (derived, not a literal) holds in
  `test_code_program_stop.py`. (3) The generated stubs are byte-equal to the renderer's output. (4) A
  half-written frame followed by silence ends in `ReadAbandoned` within the same timeout as on a
  socket.
- **Default / alternative.** Default: named pipes. If S4 shows pipe timeouts cannot be made to hold
  the deadline: loopback TCP bound to `127.0.0.1:0` with the run token as the first frame AND the
  AppContainer's loopback exemption for that one port — which needs the owner (it weakens "no
  network") and is therefore an O11 question, not a silent fallback.
- **Failing test** `SRV/test/test_code_transport.py::test_settimeout_and_partial_reads_behave_like_a_socket`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-03 — The Windows sandbox: broker, AppContainer, Job Object, trimmed JDK
- **Summary.** Write `native/sandbox/edubotics_sandbox/` — `broker.py` (the supervisor's control protocol,
  reusing `RUN/supervisor.py`'s frames, `Run`, `_LinePump`, `validate_start`, `parse_javac_output` by
  import), `win_spawn.py` (per-user AppContainer profile; a per-run directory the container SID may
  modify; the student process created suspended with the container's security capabilities, an
  explicit handle list and a Job Object: memory, active-process and CPU-rate limits,
  kill-on-job-close, no breakaway; then resumed), `win_limits.py` (the values of `runner_limits`
  mapped; a run-directory size watchdog replaces `RLIMIT_FSIZE`), kill = `TerminateJobObject`. Move
  the POSIX-only imports inside their POSIX functions (CONFIRMED today: `RUN/runner_limits.py` has
  `import resource` at module top, and `supervisor.py` imports `runner_limits`, so neither imports on
  Windows). Add `native/packaging/jlink.ps1` (a runtime with `java.base`, `java.compiler`,
  `jdk.compiler`). Spec B's spike code under `native/spikes/windows/sandbox/` (`appcontainer.py`,
  `pipes.py`, `job.py`) is the starting point; it is COPIED into the product package and reviewed —
  the product never imports `native/spikes`.
- **dependsOn** C6-02 · **externalGates** `B-S1`, `B-S2`, `B-S3`, `B-S5`, `B-SJ`, `O11` (only if a
  spike failed), `OWNER-SIGNOFF-SANDBOX`, `SPIKE-RUN`, `SCHOOL-PC`
- **layers** native-sandbox, runner
- **files.may** `native/sandbox/edubotics_sandbox/**`, `RUN/supervisor.py`, `RUN/runner_limits.py`,
  `RUN/sandbox_exec.py` (import placement and path overrides only), `native/packaging/jlink.ps1`,
  `native/engine/edubotics_station/supervisor.py` (start the broker with the robot tier),
  `native/tests/test_sandbox_*.py`, `RAS/tests/test_code_runner_*.py` (only where a moved import is asserted)
- **files.mustNot** `RUN/student_main.py`, `RUN/lib/edubotics_debug.py`, the Docker sandbox keys and
  `RAS/tests/test_code_runner_sandbox.py` (the container sandbox stays whole until C7-06)
- **testCommands** T-NATIVE (`tests/test_sandbox_*.py`), T-DEPSFREE (`-p "test_code_runner_*.py"`), T-WIN (as a standard user)
- **acceptance** The matrix is exactly spec B's S1 and S5 tables (B05), now against the PRODUCT
  code. From INSIDE a student process on `windows-2025`, running as a non-admin user, each of
  these is refused (one test each, `native/tests/test_sandbox_escape_matrix.py`; plus
  `create_global_object`, `enumerate_pipes`, `dpapi_unprotect_user_blob`, `shellexecute_runas`): TCP connect to the
  station's port; TCP connect to a public host; reading a file in the user's Documents; `OpenProcess`
  on the broker and on the robot tier; writing outside the run directory; creating a process that
  breaks away from the job; opening the broker's control pipe; opening the data pipe of another run.
  And each of these works: the data pipe with the run's token; `import socket, ctypes, subprocess`;
  `sys.monitoring`; `javac` with its real message on a broken `Main.java`; the Java smoke. A program
  that allocates past the memory limit, forks past the process limit, or fills the run directory is
  ended and the run reports the existing German sentence (`memory`, `killed`). The broker dying kills
  every student process.
- **Default / alternative.** Default: the broker is a child of the station inside the app's job, the
  student job nested. If S3 shows nesting fails: the broker is created with breakaway and owns its own
  kill-on-close job whose handle the station holds.
- **Failing test** `native/tests/test_sandbox_escape_matrix.py::test_a_student_process_cannot_reach_loopback`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-04 — Rule §2's four conditions re-proven; the code end-to-end smoke on Windows
- **Summary.** Give `.github/scripts/code_e2e_smoke.py` a native mode (robot tier + broker instead of
  two containers), add the job `native-code-e2e-windows` (standard user) to `native/ci/native-proof.yml`, and write
  `docs/NATIVE-SANDBOX-SIGNOFF.md`: for each of the four conditions the test ids, the spike results of
  spec B it rests on, the residuals against the container (research/03 §6.4) and a signature line.
- **dependsOn** C6-03 · **externalGates** `B-STDUSER-HARNESS`, `OWNER-SIGNOFF-SANDBOX`, `SPIKE-RUN`
- **layers** CI/CD, 9, docs
- **files.may** `.github/scripts/code_e2e_smoke.py`, `native/ci/native-proof.yml` (plus its copy if C4-01b has landed),
  `RAS/tests/test_code_e2e_smoke_wiring.py`, `docs/NATIVE-SANDBOX-SIGNOFF.md`,
  `native/tests/test_four_conditions.py`
- **files.mustNot** the smoke's assertions for the container mode, `PKG/workflow/**`
- **testCommands** T-WIN (`native-code-e2e-windows`), T-NATIVE (`tests/test_four_conditions.py`), T-DEPSFREE (`-p "test_code_e2e_smoke_wiring.py"`)
- **acceptance** Condition 1: a raw-pipe flood from inside the sandbox is answered `rate` beyond
  `RPC_LIMITS`, charged before validation. Condition 2: a student process that ignores every signal
  and never reads is gone within the derived `CODE_STOP_DEADLINE_S` (the test measures and prints it).
  Condition 3: the hostile-frame table of `test_code_rpc*.py` sent from a raw pipe client. Condition 4:
  the student process's token carries the AppContainer SID and Low integrity and is not the broker's.
  The smoke's Java/Python fault matrix, every Methoden example in both languages in the simulator and
  the Python put-back case pass.
- **Failing test** the job (red until C6-03) and `native/tests/test_four_conditions.py::test_condition_4_token`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-05 — Phase 6 documentation
- **Summary / files / acceptance** as C4-13, for Phase 6: the interim CLAUDE.md section, changelog,
  known issues (sandbox residuals, `SCHOOL-PC` results).
- **dependsOn** C6-04 · **risk** low · **lenses** combined · **testCommands** `python .github/scripts/german_detail_lint.py`

---

# Phase 7 — product

## C7-01 — Packaging: one build, two installers, the signing hook, the parity gate
- **Summary.** `native/packaging/build.ps1` stages the app: the embeddable CPython 3.13 (URL and
  sha256 pinned in `native/packaging/python.pin`), `site\` from the lock
  (`pip install --require-hashes --only-binary :all: --target`), compiled `.pyc`, the source trees
  named by `native/engine/edubotics_sources.py`, the React student build, the trimmed JDK, spec B's firmware
  file, `VERSION`, the licence files and generated third-party lists. `native/packaging/launcher/EduBotics.c`
  is a small launcher (`pythonw -I -m edubotics_host`, an AppUserModelID). `native/packaging/installer/EduBotics.iss`
  is ONE Inno Setup script built twice: `EduBotics_Setup_User.exe` (`PrivilegesRequired=lowest`, into
  `%LOCALAPPDATA%\Programs\EduBotics`) and `EduBotics_Setup_Machine.exe` (admin, Program Files, writes
  the policy key's defaults, offers the task „iPad als Bildschirm erlauben"). `sign.ps1` signs every
  PE when `EDUBOTICS_SIGN_CMD` is set and says so when it is not (pilot builds are unsigned, owner
  PLAN §2.2). The stage list ships `edubotics_armlink` and `edubotics_boardproto` and NEVER
  `edubotics_devboard`, `native/bench`, `native/spikes`, `native/firmware` sources or `native/tests`. `app_source_parity.py` diffs the staged tree against HEAD. `.github/workflows/native-build.yml`
  (`workflow_call` + `workflow_dispatch`) builds, smokes and uploads both installers with their sha256.
  `VERSION` on `main` becomes the native version; `release.yml` on `main` is rewritten to the order
  supabase → cloud-api → teacher-web → native-build → next-step.
- **dependsOn** C5-07, C5-08, C6-04 · **externalGates** `B-PROTOCOL-FREEZE` (spec B's B18), `B-S7`, `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT`, `OWNER-CI-EDIT`,
  `OWNER-INSTALLER-TECH`, `OWNER-LICENCE-REVIEW`, `SCHOOL-PC`
- **layers** native-packaging, CI/CD, 1 (installer)
- **files.may** `native/packaging/**`, `.github/workflows/native-build.yml`, `.github/workflows/release.yml`,
  `VERSION`, `native/host/edubotics_host/version.py`, `.github/scripts/third_party_python_notices.py`,
  `RAS/installer/assets/license.txt` and `THIRD_PARTY_NOTICES.txt` (the JDK and the native lists),
  `native/tests/test_packaging_shape.py`, `RAS/tests/test_native_release_shape.py`,
  `RAS/tests/test_deploy_approval_gate.py`, `RAS/tests/test_ci_supply_chain_pins.py`
- **files.mustNot** `RAS/installer/robotis_ai_setup.iss` and `RAS/installer/scripts/**` (deleted only by
  C7-06), W1/W2/W3/W6 workflow files
- **testCommands** T-NATIVE (`tests/test_packaging_shape.py`), T-DEPSFREE (the three tests), T-WIN (`native-build`), `zizmor --min-severity low .github/workflows`
- **acceptance** (1) The per-user installer runs to the end as a standard user with no elevation
  prompt (`native-build` runs it as the standard user and starts `EduBotics.exe --selftest`, which
  imports the recorder closure, starts and stops the station, and exits 0). (2) The per-machine
  install runs the same self-test for a standard user from Program Files. (3) No network access during
  install (the job blocks outbound traffic for the install step). (4) `app_source_parity.py` fails
  when one staged file is altered, and when `edubotics_devboard` or a `bench` module is in the stage. (5) With a throw-away certificate in CI, every `.exe`, `.dll`,
  `.pyd` verifies; without one the build log states that the build is unsigned. (6) Uninstall asks
  before it deletes the data root, default no. (7) The installed size is printed into the job summary;
  **no size bar is set by this spec** (S8).
- **Failing test** `native/tests/test_packaging_shape.py::test_the_stage_list_names_every_source_tree`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-02 — The update channel, N and N−1, firmware updates
- **Summary.** Cloud API: `/version` gains additive keys for the native app (`native_version`,
  `native_min_version`, `native_user_url`, `native_user_sha256`, `native_machine_url`,
  `native_machine_sha256`, `native_manifest_sig`), URLs derived only from `GUI_RELEASE_REPO`, the tag
  and two fixed asset names (SA-01's rule). `publish-native-version.yml` is W6's twin: dispatch-only,
  from `main`, proves both assets download anonymously with the given hashes, sets the Railway
  variables with `--skip-deploys` and the version last, `environment: production`. Host
  `updater.py`: verifies the Ed25519 signature over the canonical manifest with the public key
  compiled into the host, downloads (HEAD pre-check, Content-Length, SHA-256), and for a per-user
  install runs the orderly end, the installer silently, and restarts; under `UpdateMode = managed` it
  only tells the user. A build older than `native_min_version` keeps the cloud pages and refuses
  `environment/start` with `APP_TOO_OLD_DE`. The station's `firmware` status and
  `POST /api/system/firmware/update` (maintenance) call spec B's
  `firmware_update(image, sha256, build_number, progress_cb)` only with the ONE image the app embeds,
  whose sha256 is in the app's compiled allowlist; a firmware newer than the app is never replaced. RC-7.
- **dependsOn** C7-01 · **externalGates** `OWNER-MERGE-CLOUD`, `OWNER-CI-EDIT`, `OWNER-UPDATE-KEY`,
  `B-FIRMWARE-UPDATE`, `SCHOOL-PC`
- **layers** 7, CI/CD, native-host, native-engine, 6
- **files.may** `RAS/cloud_training_api/app/routes/version.py`, `app/tests/test_version_native_keys.py`,
  `.github/workflows/publish-native-version.yml`, `native/host/edubotics_host/updater.py`, `update_key.py`,
  `native/engine/edubotics_station/system_api.py`, `texts_de.py`, RC-7's files, `native/tests/test_updater.py`,
  `RAS/tests/test_publish_native_version.py`, `RAS/tests/test_deploy_approval_gate.py`
- **files.mustNot** `publish-gui-version.yml`, the existing keys' code path in `version.py` (their
  values must be byte-identical with and without the new variables), any migration
- **testCommands** T-CLOUD, T-NATIVE (`tests/test_updater.py`), T-DEPSFREE (the two tests), T-REACT
- **acceptance** (1) The WSL GUI's and the Pi's keys are unchanged. (2) A manifest with a wrong
  signature, a hash that does not match, a URL outside the release repository, or an older version is
  refused before any download is executed. (3) The forced modal offers „Überspringen" only after a
  failed attempt (today's rule); in managed mode there is no modal. (4) N−2: the station refuses
  robot work in German and every cloud page still works (Playwright with the stub cloud). (5) A
  firmware update is never started while a run, a recording or teleop is active, never to a lower
  build number, and only after the orderly end left the arm limp at rest AND the user confirmed the
  German dialog (spec B: consent and „arm laid down" are the engine's).
- **Failing test** `app/tests/test_version_native_keys.py::test_native_keys_are_additive_and_pinned_to_the_release_repo`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-03 — iPad as the station's screen: the lan zone
- **Summary.** Bind the lan listener only under the policy; port `pi_agent/pi_auth.py`'s sessions,
  ticket redeem and rate limits into `native/engine/edubotics_station/robot_login.py` WITHOUT claim and setup
  code; apply Appendix 4 B2's lan rules and B4's `auth/*` and `robot-key` routes; answer
  `/status.lan_mode` and `GET /api/system/lan/qr.svg`; the per-machine installer's task writes
  `LanMode = 1` and the inbound firewall rule for `LAN_PORT`; write the German IT sheet
  `docs/NATIVE-IT-NETZWERK.md` (the port, plain HTTP stated, the egress hosts). Run the iPad checklist
  (research/04 §5.2) against the station and record it in `docs/NATIVE-IPAD-CHECKLIST.md`.
- **dependsOn** C7-01 · **externalGates** `IPAD` (an iPad 9 and a USB-C iPad), `SCHOOL-LAN`, `OWNER-POLICY`
- **layers** native-engine, native-packaging, docs
- **files.may** `native/engine/edubotics_station/robot_login.py`, `front.py`, `zones.py`, `system_api.py`,
  `native/packaging/installer/EduBotics.iss` (the task), the lock (one pure-Python QR package, hashed),
  `native/tests/test_robot_login.py`, `test_robot_login_lockstep.py`, `test_front_lan_zone.py`,
  `docs/NATIVE-IT-NETZWERK.md`, `docs/NATIVE-IPAD-CHECKLIST.md`, RC-6's iPad card
- **files.mustNot** `RAS/pi_agent/**`, `MGR/src/features/piAuth/**`, `RAS/cloud_training_api/**`
- **testCommands** T-NATIVE (the three files), T-REACT
- **acceptance** (1) Without the policy the port is closed. (2) With it: no session → 401
  `login_required` on every protected path, an unknown path included; a ticket the cloud accepts sets
  the cookie with the Pi's TTL rule; a refused ticket is `ticket_rejected`; the cloud unreachable is
  503 `cloud_unreachable`. (3) The host cookie is worthless on the lan listener and the robot-session
  cookie on the local one. (4) Maintenance routes need a teacher or an admin. (5) `/auth/claim` and
  `/auth/setup-code` do not exist. (6) A PC window and an iPad session both receive the same
  `/task/status` stream; the second token push shows the SPA's existing take-over state. (7) Cookie
  name, TTLs and caps equal `pi_auth.py`'s while that file exists (lockstep test). (8) The checklist
  document lists every defect with the screen width; none is fixed here (O2).
- **Failing test** `native/tests/test_front_lan_zone.py::test_the_listener_exists_only_under_the_policy`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-04 — The cloud-host build for iPad Safari (RC-12)
- **Summary.** A third build mode `REACT_APP_MODE=cloud`: the student app with the cloud pages only,
  no Pi detection, no rosbridge. `MGR/Dockerfile.cloud`, `nginx.cloud.conf.template` (the teacher
  web's headers and CSP generator), the CI job `cloud-host-build-validate`, and
  `railway-deploy-cloud-host.yml` (W3's shape, `environment: production`), whose deploy job runs only
  when the repository variable `CLOUD_HOST_SERVICE` is set.
- **dependsOn** C4-08b · **externalGates** `OWNER-CI-EDIT`, `OWNER-RAILWAY-SERVICE`, `IPAD`
- **layers** 6, CI/CD
- **files.may** RC-12's files, `MGR/Dockerfile.cloud`, `MGR/nginx.cloud.conf.template`,
  `.github/workflows/ci.yml` (the job), `.github/workflows/railway-deploy-cloud-host.yml`,
  `RAS/tests/test_pi_cloud_cors_lockstep.py`, `RAS/tests/test_deploy_approval_gate.py`
- **files.mustNot** `MGR/Dockerfile.web`, `nginx.web.*`, `WebApp.js`, `RAS/cloud_training_api/**`
- **testCommands** T-REACT, T-ESLINT, T-DEPSFREE (the two tests), `docker build -f MGR/Dockerfile.cloud` with placeholders + `nginx -t`
- **acceptance** On a public host the build is not a Pi, shows no hardware tab, opens no WebSocket and
  never calls `/api/system`; a student logs in and reaches Startseite, Training and „Meine Modelle";
  every cloud call it makes is on `_ANY_ORIGIN_BEARER_ROUTES`; the `web` and `student` builds'
  snapshots are unchanged.
- **Failing test** `MGR/src/__tests__/cloudHostMode.test.js::on a public host the cloud build is not a Pi`.
  CONFIRMED red today: `isPi = marker || !isLoopbackPage()`.
- **risk** medium · **lenses** correctness, delivery, regression

## C7-05 — Data import from the old product, and living beside it
- **Summary.** `native/engine/edubotics_station/wsl_import.py` and the routes `POST /api/system/import/scan`
  and `/import/run` (local zone, maintenance): find the `EduBotics` distro with the three-answer rule
  of `RAS/gui/app/wsl_bridge.py::distro_registration` (registered / absent / unresponsive), list its
  datasets with size, robot type and whether a sync record exists, stream a chosen dataset out with
  `tar`, check it with `v3_surgery.integrity`, and place it. Copy `calibration/arm_check.json`. Detect
  the old product running (its relay on port 80, an arm that usbipd holds) and say so in German. Add
  the System page card through RC-6's file.
- **dependsOn** C7-01 · **externalGates** `B-S14`, `OWNER-IMPORT-SCOPE`, `SCHOOL-PC`
- **layers** native-engine, 6
- **files.may** `native/engine/edubotics_station/wsl_import.py`, `system_api.py`, `texts_de.py`,
  `MGR/src/pages/SystemPage.js` (the card), `native/tests/test_wsl_import.py`, `native/tests/fake_wsl/**`
- **files.mustNot** `RAS/gui/**`, `RAS/installer/**`
- **testCommands** T-NATIVE (`tests/test_wsl_import.py`), T-REACT
- **acceptance** With a fake `wsl` on the PATH: absent → no card; unresponsive → the German sentence
  and nothing imported; registered → the list; a dataset that fails the integrity check is left in
  the import folder and named; nothing inside the distro is ever written or deleted, and no code path
  contains `--unregister` (AST fence).
- **Default (pending the owner's answer).** `v1_studio` datasets and the arm check go into the app;
  every other dataset is copied to `<data root>\import\` as a backup the app does not list.
- **Failing test** `native/tests/test_wsl_import.py::test_an_unresponsive_wsl_is_never_reported_as_no_data`.
- **risk** medium · **lenses** correctness, delivery, regression

## C7-06 — Remove the WSL stack from `main`
- **Summary.** First MOVE (`git mv`) what the native app uses, then delete the rest. Moves:
  `RAS/docker/open_manipulator/feetech_geometry.py` and the module-level decisions and German builders
  of `feetech_arm_node.py` → `native/engine/edubotics_robot/arm_bridge/v1_decisions.py` (the node class and
  the bus loops are deleted); the ONE `scene_split.py` → `native/capture/edubotics_capture/scene_split.py`;
  `camera_ingest_node.py` → `native/engine/edubotics_robot/camera_ingest_base.py`; the pure functions and
  sentences of `activation_agent.py` → `arm_bridge/activation_core.py`; `RUN/` →
  `native/sandbox/edubotics_sandbox/runner/`; `RAS/gui/app/camera_bridge.py`, `win_camera.py` and the camera
  constants → `native/capture/edubotics_capture/`. Deletes: `open_manipulator/`, `RAS/docker/`, `RAS/gui/`,
  `RAS/installer/` (the licence assets move to `native/packaging/assets/`), `RAS/wsl_rootfs/`,
  `RAS/pi_agent/`, `SRV/Dockerfile.*`, `SRV/launch/`, `MGR/Dockerfile`, `MGR/Dockerfile.opi`,
  `MGR/nginx.conf`, `MGR/nginx.opi.conf.template`, `docker-publish.yml`, `release-installer.yml`, the
  `ci.yml` jobs that validate only those files, the numpy-1.26.4 server step of `python-tests`, and
  the tests of deleted things. Adds `RAS/tests/test_legacy_client_contract.py`.
- **dependsOn** C7-05, C7-02 · **externalGates** `TRIAL-PASSED`, `OWNER-GO-REMOVAL`, `A-RELEASE-241-GREEN`
  (a 2.41.x tag on `release/2.41` builds without `main`), `OWNER-CI-EDIT`
- **layers** 1, 2, 3, 4, CI/CD, native-*
- **files.may** the trees named above, `native/engine/edubotics_sources.py`, `native/packaging/build.ps1`,
  `.github/workflows/ci.yml`, `.github/scripts/**` for the deleted jobs, `tools/docker-hub-cleanup.sh`,
  `tools/modal-cleanup.sh` (untouched), `RAS/tests/**`, `SRV/test/**` only for path changes
- **files.mustNot** `RAS/cloud_training_api/**`, `RAS/supabase/**`, `RAS/modal_*/**`,
  `RAS/runpod_training/**`, W1/W2/W3/W6 workflows, `PKG/workflow/scene_fixture.py`, any OMX code inside
  `PKG` (C7-07), `MGR/Dockerfile.web`
- **testCommands** every T-* command
- **acceptance** (1) `test_legacy_client_contract.py` (JSON fixtures of every request a 2.41.x GUI, Pi
  agent and React build makes to the cloud: `/version`'s old keys, `/pi/tickets`,
  `/pi/tickets/redeem`, the 40 any-origin bearer routes, the OMX trajectory tag) passes before and
  after. (2) Every moved file's tests pass from the new path; the twin lockstep tests are removed
  WITH the twins and named. (3) The commit message lists every deleted test file with "retired with
  <thing>" or its replacement; the count of tests in kept areas (server, cloud, React, native) does
  not fall. (4) `native-build` is the only build on `main` and `app_source_parity.py` passes. (5) No
  commit of this package is applied to `release/2.41`.
- **Failing test** `RAS/tests/test_main_tree_shape.py::test_no_wsl_stack_on_main`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-07 — Remove the OMX from the engine and the student build
- **Summary.** Delete the two OMX profiles (the default of `robot_profiles.resolve` becomes
  `v1_studio`; a stored OMX id resolves to it with a `[WARNUNG]`, like the retired types),
  `config/omx_f_config.yaml`, `workflow/ik_solver.py`, the OMX catalog and ladder constants, the
  `'omx_f'` fallbacks of `daten/http_server.py::_rig_robot_type` and `daten/library.py::Library.__init__`
  (they become `v1_studio`; VERIFICATION §6 C12), the OMX
  detector (`safety/collision_detector.py`) and every OMX branch of `collision_monitor.py`
  (`/collision_flag`, gpio, `reboot_dxl`), the OMX rows of the React asset tables and
  `public/omx-urdf/`. **Not removed:** the OMX entries inside the fixture contract block (removing
  them changes `contract_hash()` and would void every kit's arm check); the cloud's `omx_f` trajectory
  tag and every OMX rule of the cloud API (it serves the 2.41 fleet); the legacy tags in
  `DESTINATION_ROBOT_TYPES`.
- **dependsOn** C7-06 · **externalGates** `TRIAL-PASSED`, `OWNER-GO-REMOVAL`
- **layers** 5, 9, 6
- **files.may** `PKG/robot_profiles.py`, `SRV/config/omx_f_config.yaml`, `PKG/workflow/ik_solver.py`,
  `PKG/daten/http_server.py`, `PKG/daten/library.py` (the two defaults),
  `object_catalog.py`, `path_guard.py` (the fallbacks only), `PKG/safety/**`, `MGR/public/omx-urdf/**`,
  `MGR/public/robots/*omx*`, `MGR/src/components/icons/robotAssets.js`, `UrdfTwin.jsx` (`URDF_ASSETS`),
  their tests, `RAS/tests/test_retired_robot_types.py`
- **files.mustNot** `PKG/workflow/scene_fixture.py`, `arm_cells.py`, `RAS/cloud_training_api/**`,
  `MGR/src/WebApp.js` and everything the `web` build alone renders
- **testCommands** T-SERVER, T-DEPSFREE, T-REACT, T-ESLINT, T-CLOUD
- **acceptance** One profile; `EDUBOTICS_ROBOT_TYPE` absent or `omx_full` → `v1_studio` with the
  warning; the server test count change is listed (OMX goldens retired, named); the cloud suite and
  the teacher web's tests are untouched and green; `test/test_scene_fixture.py`'s block sha256 is
  unchanged.
- **Failing test** `SRV/test/test_robot_profiles.py::test_v1_is_the_only_profile_and_the_default`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-08 — Engine step 2a: honest imports
- **Summary.** Delete `native/engine/compat_ros`. Every `import rclpy…`, `from std_msgs…`,
  `from physical_ai_interfaces…` in the server package and the moved native files becomes an import
  from `edubotics_runtime` and `edubotics_msgs` (the same classes). The differential scenarios keep
  importing through `native/tests/differential/ros_names.py`, which resolves to real rclpy in the
  reference image and to the runtime elsewhere. Test stubs (`RAS/tests/ros_stubs.py`, the `_stub`
  helpers) are updated mechanically.
- **dependsOn** C7-07 · **externalGates** —
- **layers** native-engine, 5, 9
- **files.may** `PKG/**` (import lines only), `native/**`, `SRV/test/**` and `RAS/tests/**` (stubs only)
- **files.mustNot** any behaviour: `git diff` outside import lines, stubs and the deleted shim is a defect
- **testCommands** every T-* command, T-DIFF
- **acceptance** No module named `rclpy`, `std_msgs`, … is importable in the app; all transcripts and
  differential properties unchanged; the server test count unchanged.
- **Failing test** `native/tests/test_no_ros_names.py::test_the_app_has_no_module_named_like_ros`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-09 — Engine step 2b: the lane table
- **Summary.** `PKG/lanes.py` holds ONE table: every service, timer, subscription and guard condition
  of the node with its lane (`default`, `record`, `collision`, `preempt`, `hf`, one lane per ticker).
  The node registers through it instead of passing group objects. A test compares the table with
  `native/tests/fixtures/lane_table_step1.json`, the snapshot C4-05 dumped from today's groups by AST.
- **dependsOn** C7-08 · **externalGates** —
- **layers** native-engine, 5, 9
- **files.may** `PKG/lanes.py`, `PKG/physical_ai_server.py`, `communication/communicator.py`,
  `safety/collision_monitor.py`, `daten/node_service.py`, `timer/timer_manager.py`,
  `native/engine/edubotics_runtime/**`, `native/tests/test_lane_table.py`
- **files.mustNot** callback bodies
- **testCommands** every T-* command, T-DIFF
- **acceptance** The lane of every callback equals the snapshot's group; the runtime's scenario
  properties and all transcripts unchanged; R1–R6 scenarios pass against the lane API.
- **Failing test** `native/tests/test_lane_table.py::test_every_callback_keeps_its_lane`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-10 — Engine step 2c: the node file by function
- **Summary.** Split `PKG/physical_ai_server.py` into mixin modules along research/01 §3.4's function
  table (manual control, record tick and commands, cloud inference, HF worker and token, calibration
  glue, simulator glue, workflow glue, boot). The 41 tests that load node methods by path move to one
  helper, `SRV/test/_node_source.py::function_def(name)`, which finds a method across the new files.
- **dependsOn** C7-09 · **externalGates** —
- **layers** 5, 8, 9
- **files.may** `PKG/physical_ai_server.py`, `PKG/node/**` (new), `SRV/test/**`, `RAS/tests/**` (the loaders only)
- **files.mustNot** any method body; any constant's value
- **testCommands** every T-* command
- **acceptance** Every method's source text is byte-equal before and after (a script hashes each
  `FunctionDef` segment and compares the multiset); the server test count unchanged; transcripts
  unchanged.
- **Failing test** `SRV/test/test_node_split.py::test_every_method_text_is_unchanged`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-11 — Documentation: CLAUDE.md rewritten for the native product
- **Summary.** Execute Appendix 3 C5 section by section: present tense, symbols not line numbers;
  remove the interim section; correct every entry of the main file's §10 (code-truth corrections);
  write the dated narrative into `docs/CLAUDE-CHANGELOG.md`; rewrite `docs/KNOWN-ISSUES.md`'s living
  status (open rig gates, sandbox residuals, unsigned pilot builds, the lan zone's plain HTTP, what
  `release/2.41` still carries); fold `docs/NATIVE-ARCHITECTURE.md` into CLAUDE.md and keep it as the
  long form.
- **dependsOn** C7-10 · **externalGates** —
- **layers** docs
- **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `docs/NATIVE-*.md`, `docs/deploy/*.md`
- **files.mustNot** everything else
- **testCommands** `python .github/scripts/german_detail_lint.py`, T-DEPSFREE (`-p "test_no_icon_glyphs.py"`)
- **acceptance** No sentence of CLAUDE.md names a file that does not exist on `main` (a script greps
  every backticked path); the "Common commands" counts are re-measured on the day and say on which
  interpreter; the ask-first list carries the four new items of Appendix 3 C5.
- **risk** medium (it restates safety rules) · **lenses** correctness, regression
