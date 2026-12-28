# SPEC C — Appendix 6: work packages of Phase 6 (Roboter Studio and the sandbox) and Phase 7 (product)

Belongs to `SPEC-C-native-app.md` (§4 there is the index and defines the test command and gate ids).
Paths: `SRV` = `physical_ai_tools/physical_ai_server`, `PKG` = `SRV/physical_ai_server`,
`MGR` = `physical_ai_tools/physical_ai_manager`, `RAS` = `robotis_ai_setup`,
`RUN` = `RAS/docker/code_runner/runner`.

---

**Revision 2 (2026-11-25).** The owner's answers (`SPEC-DECISIONS.md`), spec B §8.1–§8.8 as revised and
spec A's WP-A8 are folded in. Rewritten here: C7-01, C7-02, C7-05, C7-06. Touched: C7-03, C7-04,
C7-10, C7-11. The main file's §13 lists every change.

**Revision 3 (2026-11-25, final round).** C7-01: the firmware pin and fetch follow SPEC-B §8.11
exactly (`firmware.pin` is `none` or a build number; the URL is derived; spec B's
`fwcheck.verify_signed_image` is the one check), and it replaces C4-00's CLOUD-ONLY mode by the
native mode (owner Q-C13 = b). C7-02: one sentence on the same check.

**Revision 4 (2026-11-28/29, review fold; the main file's §14 has one row per fix).** C6-02, C6-03 and
C6-04: the sandbox's five gaps and the installed-path self-test (F-26). C7-01: its dependencies (F-4),
the interpreter's two stages and the VC++ runtime (F-7, owner R10), the pilot preconditions (F-27),
versioned install directories and 64-bit mode (F-28, F-31). C7-02: the manifest defined and signed
whole, two keys (owner R11), the firmware-update card (F-29). C7-03: pairing, the client address,
maintenance at the PC only (owner R12, F-30). C7-06: the client-contract fence is C4-00's, Dependabot
and the registry-retention rule (F-9, F-10, F-32). The gate that revision 3 called SPIKE-RUN is `PROOF-RUN`
(owner R13: the proof runs in CI on `main`). **After the independent check and spec B's final seam
terms (main file §14.4):** C6-04's code smoke is a test, not a workflow job; C6-02 may edit
`robot_env.py`; C7-01 depends on C4-13, waits for spec B's `PILOT-FW-1` and writes the pilot rule
into the per-PC sheet; C7-02 starts a firmware update only with torque mask 0 (`dfu_state`
otherwise); C7-03's acceptance 14 is the check from another VLAN. **Owner R17 (2026-11-29):** the
per-machine installer applies two ACLs to the kit root, so that each Windows account has its own
calibration folder under `kit\calib\` and cannot write into another's (C7-01).

**Revision 7 (2026-12-02/06, final verification; `VERIFY-C-2026-12-02.md`).** Every package re-checked against the code
at `7822a590` (2.41.6), Microsoft's, CPython's and OpenJDK's primary documents and spec B's revision 7. Changed here:
**C6-02** (the socket subset; per-run data pipes and their instance count; how the unedited tests reach pipes; what
spec B's S4 does NOT prove; the low label tested, not assumed), **C6-03** (the two runner files that must change on
Windows — `project_relpath` and the breakpoint channel —, which its `files.mustNot` forbade: a blocker; the POSIX
`execv` shim cannot be reused; a sixth item: the student process's Windows environment, UTF-8 text and English
`javac`; the fixed container name; the limits `runner_limits` has and a Job lacks; `win_spawn` as a sanctioned start
site; two „works" rows; the alternate desktop recorded), C6-04 (the trimmed JDK's module residual), C7-01 (the
per-machine pointer, the VC++ runtime's version rule, 64-bit mode's real reason, side-by-side installs, the student
interpreter's import path, the policy-block codes, the Smart App Control start check), C7-02 (rollback, freeze and
key revocation, TUF's list), C7-03 (the Public profile and a version-free program path), C7-05 (the old product
installs in 32-bit mode; other accounts' data after the old uninstall), C7-06 (2.41.6's `capture_clock.py`; the
`scene_split` importers; the path readers re-counted), C7-07 (`autocal/chain.py` imports `ik_solver`), C7-10.

**Revision 7, owner answers 2026-12-06** (`SPEC-DECISIONS.md` „Final verification answers"; main file §12.3). C7-01:
ONE interpreter base, python-build-standalone ≥ 3.13.18, for signed and unsigned builds (OQ-C1); the pilot
precondition is Smart App Control OFF, refused by the unsigned installer and at every start when the read proves it
on or in evaluation (OQ-C2). C6-02 and C6-03: the two facts measured on the old embeddable base are stated as
base-independent or read from the staged tree. C7-03: the IT sheet's Smart App Control sentence. C7-11: the decision
list.

**Revision 8 (2026-12-07, verification against release 2.41.9, `VERIFY-BC-2026-12-07.md`).** C7-06: `test_streamed_pictures_reliable.py` is
among the path readers, re-rooted and re-counted (finding 12). C7-03: the iPad checklist's screen-lock row for the
camera tiles (finding 14).

**Revision 9 (2026-12-11).** C7-01: `main` is at 3.0.0 since C4-00 merged (2026-12-11); the first native version is
open until C7-01 (4.0.0 recommended; owner „decide later", 2026-12-10). C7-01 takes over W6's 2.x guard (C4-00's fourth
commit) in its permanent form — files.may and acceptance (16); nothing else of W6 changes, C7-02's
`publish-native-version.yml` advertises the native app. `release.yml`'s maintenance guard (a VERSION major ≥ 3
is refused) and the channel check's `client_build == 'true'` gate (owner D10b) stay as C4-00 merged them
(acceptance (9)). Acceptance (13)'s version numbers are examples in the native range.

**Revision 10 (2026-12-11, the data-pipeline review and the owner's decisions of that day; main file revision 10).**
New package **C6-01b** (one rail message per move and a path stop on „Stopp" — owner N4, reviewer E's D2 fix (b)).
C6-01 acceptance (9): a collision in a program is an arm fault like `stop_key` (owner N7). C6-02 acceptance (6): the
Windows leg records a data pipe on a global name beside the namespace pipe (spec B's B05 as built). C7-01 depends on
C4-10c and C6-01b.

# Phase 6 — Roboter Studio and the sandbox

## C6-01 — Roboter Studio and the manual modes on the arm bridge
- **As built (2026-12-27; it wins over the text below).** There is no `ArmFaultMixin` and no `arm_faults.py`: what it was to do is
  `Events.over` with `Motions.end` and `WorkflowManager.fail` since `D-20261225-an-interrupted-motion-is-over`, which came after this text;
  `physical_ai_server.py` is unchanged. A program that the board ends has ONE end, `error`, and its reason comes in a status of its own behind
  it (no `stopped` before it). Before the next activation every movement is refused with the sentence of the card, not with `latched`. A start
  asks for the torque once before the first trajectory, as in today's product. Acceptance 5 (the leader) waits for C5-02; acceptance 9 is
  proven on the fake link, for no board build sets that latch before B16. The activation clears a collision's latch, which C5-03 had been given.
- **Summary.** Prove, and close the gaps of, every arm-moving Roboter-Studio path against the arm
  bridge: Blockly and code programs, jog, the manual home glide, hand-guide, manual record, replay,
  capture pose, Vormachen in hand and in leader mode. New code is only the CONSEQUENCE of a board
  event: a mixin `PKG/arm_faults.py::ArmFaultMixin.on_arm_fault(code, text_de)` that ends what owns
  the arm in German — a running program through `WorkflowManager.stop()` plus an `error` status with
  the sentence, a manual drive through `_manual_stop_event` plus `_publish_manual_notice`, a cloud run
  through `_end_inference(text, end_reason='robot_error')` — and is called by `arm_bridge/events.py`.
  Today a refused trajectory only logs in the driver and the program "finishes green"; from here it
  fails loud. The same consequence serves the stops the board decides on its own in spec B's
  revision 4: the HAT's BOOT key (`stop_key`, owner R4: stop and hold), a board that restarted and
  adopted a held arm (`restart_hold`), and a refused rail message (`link_stale`, `traj_too_large`) —
  each ends what owns the arm with spec B's sentence, and only a student's new activation clears a
  latch (C4-09).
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
  (4) A board abort in the middle of a program ends the run: the client receives `stopped` (from
  `WorkflowManager._run`, which `stop()` joins) and then the mixin's `error` with the sentence, the last terminal
  status being `error` (revision 7: the order as the code produces it); the next start works. (5) Leader-mode Vormachen: `start_leader` with teleop on records the follower at
  25 Hz; teleop turning off discards the take with `leader_lost`. (6) The manual home glide's tower
  refusal and `/edubotics/home_glide_state` behave as in the node's existing tests. (7) A `stop_key`
  event in the middle of a program, of a jog and of a replay ends each with phase `error` (or the
  manual notice) and spec B's sentence, sends no further `traj`, and (revision 7: no program start is gated on
  activation today) the next program's FIRST ARM MOTION is refused `latched` by the bridge and that run ends in phase
  `error` with the sentence — and every arm motion stays refused
  `latched` until `/edubotics/activate`; an activate while the key is still held fails with the
  sentence of `stop_key_held`. (8) On a kit without a leader (owner R6) every case above passes
  unchanged, and leader-mode Vormachen is not offered (`has_leader` false at the bridge). (9) Revision 10 (owner
  N7, scope M5 = (a)): a `collision` event in the middle of a program, a jog, a replay of a recorded take (a
  hand-guided contact take included) and the manual home glide — every rail message is the board's PROGRAM, in scope
  once its compiled scope holds PROGRAM (spec B B16; tested on a soft board compiled so) — ends each exactly like
  `stop_key` (the activation and sync glides fail their activation, C5-03 (3)), with spec
  B's `collision` sentence, every later arm motion refused `latched` until `/edubotics/activate`; the CollisionModal
  does not open (C5-03 acceptance (3)).
- **Failing test** `native/tests/test_studio_on_bridge.py::test_a_board_abort_fails_the_program_in_german`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-01b — One rail message per move and a path stop on „Stopp" (revision 10)
- **As built (2026-12-27, before C6-01; `D-20261227-a-movement-goes-out-whole`; it wins over the text below).** The entry is
  `trajectory_builder.takes_whole_movements(publisher, stop)`. „Stopp" is asked for by a thread beside the sender, because the answer to a
  movement may be late; it returns when the arm stands. So there is no `last_stop_was_on_path()`, no `GLIDE_STOPPED_HOLDING_DE` and no change in
  `_run_manual_home_glide`: the hold at the measured pose changes nothing on an arm at rest, and its sentence is true. No one-point hold after a
  refused stop: it is asked for until the arm stands (not „exactly once“: a movement on its way may arrive behind the first one), and after 3 s
  the motion counts as interrupted (`STOP_LOST_DE`), with the bridge still asking. The
  parity with today's driver is held by a 20 s movement in `test_one_message_rail.py`, not by an entry in the rail fixture.
- **Why (owner N4, 2026-12-11; reviewer E's D2 and OD-E1 (b), `VERIFY-DATA-E-robot.md` §3; a Rule §2 note: the arm
  stops sooner).** `trajectory_builder.chunked_publish` cuts every move into 1 s messages and checks `should_stop` only
  between them, so after „Stopp" the arm finishes the chunk that is playing (≤ 1 s — main file §5's former non-goal),
  and each join applies the next chunk's first point at once: on the board's 100 Hz executor the goal speed at a join
  is 3.68 rad/s on a path whose peak is 0.92, and at `Acceleration` 254 the servo's acceleration there is 10.5 against
  4.0 rad/s² (reviewer E, PROVEN by the real functions, the servo response ASSUMED). The fleet's F2 (2.41.10, on `main`
  first) prepends the previous goal at t = 0 to every chunk after the first, which removes the jump on every rail
  (C4-0R's note); this package goes further on the V1 app: one message per move and a stop along the path.
- **Summary.** `PKG/workflow/trajectory_builder.py` gains `register_rail(publisher, on_cancel)` and
  `last_stop_was_on_path()`. A registered publisher (matched by equality, so a bound method registers once) puts
  `chunked_publish` into one-message mode for that publisher only: the whole point list goes out as ONE message (times
  re-based exactly as the first chunk is today; a replay's 3-tuples keep their velocities), split only where a move
  exceeds `RAIL_MAX_POINTS` = 6 000 points (200 s at 30 fps, ≈ 340 kB of IPC payload, well under spec B's 1 MiB
  `traj_too_large`) — each later piece starting at the previous piece's last point at t = 0 (F2's rule) —, its span
  paced with `should_stop` polled every ≤ 50 ms as today; on a stop it calls `on_cancel()` once (never raising; a
  `False` or an exception is logged in English) and, **when the stop was not accepted, publishes through the same
  publisher ONE one-point hold at the path's commanded point of that moment** (the point list sampled at the paced
  elapsed time when the hold is sent; `time_from_start` 0.05 s, the node's hold time) — so every caller
  (`motion._publish_motion`, `handlers/trajectory.replay_trajectory`, the jog, the replay daemon, the manual home
  glide) has the same fallback and none adds one —; it records whether the path stop was accepted for
  `last_stop_was_on_path()` (thread-local, reset to `False` at the start of EVERY call) and returns `False`. A refused
  stop is rare and never lets a move run to its end: spec B's priority lane sends a STOP at once and never answers it
  `busy` (§8.12), so the reachable failures are a dead or silent link (`armlink_gone`, `link_stale`) and the 2.0 s
  request timeout; the hold reaches the board whenever the link lives, and when it does not, the board's heartbeat
  watchdog latches `link_lost` 1.0 s after the last heartbeat and decelerates along the path (spec B B14 acceptance
  3, `EngineSilence::test_moving_is_left_to_the_board`). An unregistered publisher — the simulator's `sim_arm.publish`, every test, `release/2.41` — gets
  today's chunks byte for byte (with F2 once it is on `main`), so C4-0R's fixture and the simulator are unchanged and a
  simulator „Stopp" can never reach the real arm. The arm bridge (`rail.py`, C4-09) registers the node's
  `_trajectory_publisher` at robot-tier start with `stop_on_path`, which sends `ArmLinkClient.stop('path')` (spec B
  §8.3: decelerate along the remaining trajectory, the board's `PATH_DECEL`) and answers whether the link accepted it.
  After an aborted manual home glide (`_run_manual_home_glide`'s `if not published:` branch) the node publishes no hold
  message when `last_stop_was_on_path()` is true — a one-point hold at the measured pose would replace the deceleration
  by a jump — and answers today's „Fahrt in die Grundstellung gestoppt — der Arm hält seine aktuelle Position."; when
  the link refused the stop, the hold is published as today. In one-message mode the glide's other answer, „… der Arm
  beendet noch die letzte Teilbewegung (höchstens etwa eine Sekunde).", is never true (the remaining move can be
  long): there it answers `GLIDE_STOPPED_HOLDING_DE` „Fahrt in die Grundstellung gestoppt — der Arm hält an." (the
  fallback hold above was sent, or the board's watchdog stops the arm); an unregistered rail keeps today's sentence.
  Programs, jog, replay and the manual glide all go through
  `chunked_publish`; the activation glides (`home.py`) and the cloud tick (`publish_action`) do not, and are unchanged.
  Spec B's §8.6 note „rail messages are ≤ ~1.2 s chunks" no longer holds for the V1 app; its bound is the 4 294 s
  `time_range`, far above `MAX_TRAJECTORY_SPAN_S` 600 s.
- **dependsOn** C6-01 · **externalGates** `B-ARMLINK-API` (`stop('path')` on the soft board), `RIG-V1-HAT` (one real
  „Stopp" in a program, timed from the key press to rest)
- **layers** 9, native-engine (safety-adjacent: when the arm stops)
- **files.may** `PKG/workflow/trajectory_builder.py` (`register_rail`, `last_stop_was_on_path`, the one-message branch;
  the default branch untouched), `PKG/physical_ai_server.py` (ONLY `_run_manual_home_glide`'s `if not published:`
  branch), `native/engine/edubotics_robot/arm_bridge/rail.py`, `native/tests/test_one_message_rail.py`,
  `SRV/test/test_chunked_publish_rail_mode.py`, `native/tests/tools/make_rail_fixture.py` (one producer,
  `workflow_whole`), `native/tests/fixtures/rail_messages_v1.json` and `.meta.json` (through `--write` only)
- **files.mustNot** `PKG/workflow/handlers/**`, `PKG/workflow/motion*`, the manual arbiter and every lock order,
  `motion._hold_motion_lock`, `PKG/safety/**`, `native/armlink/**` (spec B's), `MGR/**`
- **testCommands** T-NATIVE (`tests/test_one_message_rail.py`), T-SERVER, T-DEPSFREE (`-p "test_native_rail_fixture.py"`,
  `-p "test_native_armlink_traj.py"` — spec B's `DriverParity`),
  `python native/tests/tools/make_rail_fixture.py --check`
- **acceptance** (1) With no publisher registered, `chunked_publish` publishes exactly today's messages: C4-0R's
  `--check` is green on the entries it had, and the existing trajectory tests pass unedited. (2)
  `test_one_message_rail.py::test_a_move_is_one_message`: a Blockly „bewege zu" on the fake link sends exactly one
  `traj` per leg whose points equal the leg's `build_segment` points (count and values); a 300 s replay at 30 fps sends
  two messages (6 000 points and the rest), the second starting at the first's last point at t = 0. (3)
  `::test_stopp_stops_on_the_path`: „Stopp" 0.4 s into a 2.5 s leg → the fake link receives `stop('path')` exactly once,
  within 0.1 s of the stop event on the injected clock, and no further `traj`; on the soft board the arm decelerates
  along the path (its later samples never reverse the path's direction) and holds; the program ends `stopped` as today;
  a jog's and a replay's „Stopp" the same; an aborted manual home glide publishes no hold message after an accepted path
  stop and answers today's sentence. (3b) Fix round, the refused stop: with the fake link answering the stop
  `armlink_gone` — and once with `on_cancel` raising — a program, a jog and a replay each publish, after the refused
  stop, exactly ONE one-point hold at the path's commanded point of that moment (± one 50 ms pacing slice) through the
  same publisher and nothing else, and end as today (`stopped`, „Bewegung abgebrochen.", the replay notice); an
  aborted manual home glide additionally publishes today's measured-pose hold and answers today's sentence, or
  `GLIDE_STOPPED_HOLDING_DE` when that hold was skipped; on the soft board with the link dead the board latches
  `link_lost` within 1.0 s of the last heartbeat and decelerates on the path. (4) `::test_a_simulator_run_never_reaches_the_link`: a simulator run's „Stopp" sends no `stop`
  to the link, and teleop that was on stays on. (5) Spec B's `DriverParity` passes the fixture's new `workflow_whole`
  entries (a 2.5 s leg in one message, 75 points). (6) `test_chunked_publish_rail_mode.py`: registering a second
  publisher leaves the first unchanged; `on_cancel` that raises is logged and `chunked_publish` still returns `False`;
  `last_stop_was_on_path()` reads `False` after an unstopped call that follows a stopped one (the reset).
- **Failing test** `native/tests/test_one_message_rail.py::test_stopp_stops_on_the_path` (red today: the arm finishes the
  playing chunk and no stop reaches the link).
- **risk** high · **lenses** correctness, delivery, regression

## C6-02 — The code RPC over named pipes on Windows
- **Summary.** Add `PKG/workflow/code_transport.py` (stdlib only): `listen(address, security)` and
  `connect(address)` return objects with exactly the socket subset the code uses (revision 7, grep counts per
  file: `recv_into`, `sendall`, `send`, `settimeout`, `shutdown`, `close`; the listener: `accept`); AF_UNIX on POSIX (today's behaviour), named pipes on Windows through
  `ctypes` (`CreateNamedPipeW` with an explicit security descriptor, `FILE_FLAG_FIRST_PIPE_INSTANCE`
  and `PIPE_REJECT_REMOTE_CLIENTS`, overlapped I/O for the timeouts). **Where the pipes live and who
  may open them (F-26; PLAUSIBLE from Microsoft's AppContainer documents as read by the reviewer's
  agent; proven by THIS package's Windows acceptance (5) and C6-03's matrix row „the data pipe with the run's
  token" — revision 7: spec B's S4 runs `code_rpc` over named pipes OUTSIDE any container and proves only the
  timeout semantics, and its S1/S3 decided fixes differ from C6-03 in two places, a seam item for spec B):** an
  AppContainer process reaches named pipes through its own
  named-object namespace, so the DATA pipe — the one the student process opens — is created by the
  server at `\\.\pipe\Sessions\<n>\` (the session) followed by the path `GetAppContainerNamedObjectPath` gives
  for the sandbox's package SID, which answers `AppContainerNamedObjects\<package SID>` — the `Sessions\<n>\`
  prefix is ADDED unless the answer already carries one (pending run 3's confirmation: sandbox run 48890633999
  created the pipe without the prefix and the container's open found nothing; Microsoft's form is
  `\\.\pipe\Sessions\SessionNumber\AppContainerNamedObjectPath\name`)
  (`\\.\pipe\Sessions\<n>\AppContainerNamedObjects\<package SID>\edubotics-rpc-<run id>`) and opened
  by the client as `\\.\pipe\LOCAL\edubotics-rpc-<run id>` (**changed 2026-12-24**: the pipe lies OUTSIDE that
  folder, `\\.\pipe\edubotics-rpc-<32 hex>` for both, `docs/decisions/D-20261224-run-pipe-outside-the-container.md`);
  its security descriptor is the constant
  `DATA_PIPE_SDDL` = `D:P(A;;GA;;;<user SID>)(A;;GRGW;;;<package SID>)S:(ML;;NW;;;LW)`. The CONTROL pipe
  is created OUTSIDE that namespace with `CONTROL_PIPE_SDDL` = `D:P(A;;GA;;;<user SID>)` — the package
  SID is never on it. The package SID is a pure function of the container's name (one fixed constant, so every
  account derives the same SID — C6-03); the station derives it once and hands it to the robot tier in its
  environment. **Per run (revision 7):** today one `rpc.sock` serves every run; on Windows `CodeRpcServer` creates the
  run's data pipe when the run is registered and closes it when its token is retired, the first instance with
  `FILE_FLAG_FIRST_PIPE_INSTANCE` (a name another process created first fails the run's start in German) and
  `nMaxInstances` = `CODE_RPC_MAX_CONNECTIONS_PER_RUN` + 1 (one run takes up to four connections plus
  `_ensure_connected`'s reconnects); the control pipe one instance per connection slot. Because
  `FILE_GENERIC_WRITE` includes `FILE_CREATE_PIPE_INSTANCE` (Microsoft, „Named Pipe Security and Access Rights") and
  the student client must open with `GENERIC_WRITE` (Java `RandomAccessFile "rw"`, Python `open('r+b')`), the package
  SID could create an instance of a data pipe — of ANY run of this account, since every run has the same descriptor
  (corrected 2026-12-22). As built the entry is `0x12019b`, read and write without `FILE_CREATE_PIPE_INSTANCE`; the
  container opens the pipe with it (GitHub run 51017581770), so this residual is closed. **The low-integrity label is tested, not assumed:** Microsoft's „Implementing an
  AppContainer" says an object of Medium IL or lower whose DACL grants the package SID is reachable from the
  container, while with `S:(ML;;NW;;;LW)` every Low-IL non-container process of the user passes through the user ACE;
  the Windows leg first creates the data pipe WITHOUT the `S:` part and keeps the label only if the container is
  refused without it. `code_rpc.CodeRpcServer` and
  `code_program.CodeProgram._connect_control` use it. `robot_api.py` renders both stubs with the
  second transport (Python: `CODE_RPC_PIPE`; Java: `RandomAccessFile` on the pipe path) and the four
  generated files are re-rendered. `runner_limits.STUDENT_ENV_NAMES` gains the Windows names.
  **As built (2026-12-22; `docs/changelog/2026-12-22-code-rpc-over-pipes.md` has the reasons):** the overlapped I/O is
  CPython's `_winapi`, not ctypes; no low label (S1 opened the pipe without it); the pipe's name is random, not the
  run's id; both stubs find the pipe's name in `CODE_RPC_SOCKET` (there is no `CODE_RPC_PIPE`), which the broker fills
  from the start frame's `rpc_pipe`; the station hands the robot tier `CODE_PACKAGE_SID` and `CODE_CONTROL_PIPE`, the
  control pipe's random name, and the broker the same name; both descriptors name their owner (`O:<user SID>`);
  `STUDENT_ENV_NAMES` is unchanged, its Windows names are C6-03's (item 6).
- **dependsOn** C6-01 · **externalGates** `B-S4`, `PROOF-RUN`
- **layers** 9, runner
- **files.may** `PKG/workflow/code_transport.py`, `code_rpc.py`, `code_program.py`, `robot_api.py`,
  `RUN/lib/robot.py`, `RUN/java/edubotics/Robot.java`, `Greifobjekt.java`, `RpcClient.java`
  (generated), `RUN/runner_limits.py`, `SRV/test/test_code_transport.py`,
  `SRV/test/test_robot_api_generated.py`, `RAS/tests/test_code_runner_limits_lockstep.py`,
  `native/tests/platform_skips.json`, `SRV/test/conftest_code_transport.py` (revision 7, Windows only: binds
  `socket.AF_UNIX`, `socket.socket(AF_UNIX)` and `socket.socketpair(AF_UNIX)` to `code_transport` — the unedited
  `test_code_rpc.py` and `test_code_program_stop.py` build AF_UNIX sockets directly at ≥ 19 sites, and CPython's Windows
  `_socket.pyd` has no `AF_UNIX` — CONFIRMED in python.org's 3.13.17 embeddable; python-build-standalone, the base
  since OQ-C1 (revision 7, owner answers 2026-12-06), builds the same module from the same source, PLAUSIBLE until
  C4-01 stages it), `native/engine/edubotics_station/robot_env.py` (the ONE computed name that hands the package SID
  to the robot tier, with its `test_robot_env.py` row), `native/tests/characterisation/t08_*`
- **files.mustNot** `robot_api.RPC_LIMITS` and every bound, `code_rpc._validate_call`,
  `RunSession.charge_call`, `RUN/java/edubotics/EduJson.java`, `Launcher.java`
- **testCommands** T-SERVER (ubuntu and windows), T-DEPSFREE (`-p "test_code_runner_*.py"`), javac compile of the Java tree (`EDUBOTICS_REQUIRE_JAVAC=1`)
- **acceptance** (1) On POSIX nothing changes: `test_code_rpc*.py`, `test_code_program_stop.py`
  unedited and green. (2) On Windows the same files, unedited, run through pipes via that plugin and are removed from
  the skip registry; cases whose numbers assume AF_UNIX buffer sizes (`test_code_rpc.py`'s „absorbs 8,192 unread
  bytes" and its kin) are listed with the pipe's `nOutBufferSize`; `CODE_STOP_DEADLINE_S` (derived, not a literal) holds in
  `test_code_program_stop.py`. (3) The generated stubs are byte-equal to the renderer's output. (4) A
  half-written frame followed by silence ends in `ReadAbandoned` within the same timeout as on a
  socket. (5) The two SDDL constants are what the pipes are created with (read back with
  `GetSecurityInfo` on the Windows leg): the data pipe grants the package SID read and write and
  carries the low-integrity label only if the label-less test was refused, the control pipe names the user only;
  the first instance of each name is created with `FILE_FLAG_FIRST_PIPE_INSTANCE`, so a name another process holds
  fails the run's start in German; a remote client is rejected. (6) Revision 10 (spec B's B05 as built, `5db0deb5`):
  the Windows leg also records whether the student process can open a data pipe created on a GLOBAL name
  (`\\.\pipe\<name>`) beside the namespace pipe; the product creates only the namespace pipe (F-26), and a
  reachable global name is recorded as information — the DACL is the fence either way.
- **Default / alternative.** Default: named pipes. If S4 shows pipe timeouts cannot be made to hold
  the deadline: loopback TCP bound to `127.0.0.1:0` with the run token as the first frame AND the
  AppContainer's loopback exemption for that one port — which needs the owner (it weakens "no
  network") and is therefore an O11 question, not a silent fallback.
- **Failing test** `SRV/test/test_code_transport.py::test_settimeout_and_partial_reads_behave_like_a_socket`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-03 — The Windows sandbox: broker, AppContainer, Job Object, trimmed JDK
- **As built (2026-12-28; it wins over the text below).** Nothing is tried at a broker start („The fallback is a runtime rule“ below):
  the broker serves at once, nothing starts without the whole room, and `self_test.py` is the installer's check
  (`D-20261228-nothing-is-tried-before-a-program`). The room is slimmer than the text (`D-20261228-a-slim-room-for-programs`): the
  installers of both kinds share the app's folder, nobody looks at it again; the disk is looked at instead of the folder's size, 256 MB;
  one process too many is refused by Windows and ends no program; shared memory has no bound; `multiprocessing`'s pipes and asyncio's
  processes do not work; the broker and javac stand in the normal class, a pupil's own program below it. What holds is in `.claude/rules/native-sandbox.md`.
- **Summary.** Write `native/sandbox/edubotics_sandbox/` — `broker.py` (the supervisor's control protocol,
  reusing `RUN/supervisor.py`'s frames, `Run`, `_LinePump`, `validate_start`, `parse_javac_output` by
  import — revision 7: through a spawn/kill/stage seam added to `RUN/supervisor.py` (`Run._spawn`, `Run._kill`,
  `Run._stage`; POSIX behaviour byte for byte unchanged, pinned by `test_code_runner_supervisor.py`), because on
  Windows the broker never runs `sandbox_exec.py` or `work_helper.py`: `sandbox_exec.main` ends in `os.execv`, which on
  Windows is a NEW process (Microsoft's CRT: every `_exec` uses `CreateProcess`) — the broker would wait on a shim
  that exits at once, lose `javac`'s exit code and read a compile error as success; and `Run`'s `spawn_as_student`
  (`user=`, `group=`, `start_new_session`), `kill_sequence` (`killpg`, the `/proc` sweep) and `run_helper` are POSIX;
  `javac`, `java` and the student Python are created directly into the run's job by `win_spawn.py`), `win_spawn.py` (per-user AppContainer profile; a per-run directory the container SID may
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
  **Five things revision 3 left open (a sixth, revision 7, and a seventh, 2026-12-12), each of which decides whether a student program runs at all
  (F-26; the facts are PLAUSIBLE from Microsoft's and Chromium's documents as read by the reviewer's
  agent, and each is a row of the matrix below, proven on Windows):**
  1. **The container must be able to read its own runtime.** `ALL APPLICATION PACKAGES` has read and
     execute on Program Files by default but nothing under `%LOCALAPPDATA%\Programs\…`, and hardened
     images strip it. So `win_acl.py::grant_runtime(package_sid)` grants the container's PACKAGE SID
     read and execute, inheritable, on exactly the runtime the student process needs — the Python
     runtime directory and its stdlib, the runner's `lib`, the trimmed JDK — and nothing else: the
     per-machine installer runs it for Program Files, the broker's first start for the per-user
     install (a standard user owns those files and may edit their DACL). Never rely on the default.
  2. **Pipes**: C6-02's namespace and SDDL.
  3. **The memory limit has a named mechanism.** `JOB_OBJECT_LIMIT_JOB_MEMORY` makes an allocation
     FAIL; nothing "is ended" by Windows. CPython then raises `MemoryError` (today's `memory`
     sentence); the JVM is started with `-Xmx` (and `-XX:MaxRAM`) BELOW the job limit so that it
     throws `OutOfMemoryError` instead of dying on a failed commit with an `hs_err` file. A program
     that catches the error goes on, as in today's container
     (`docs/decisions/D-20261224-caught-memory-error.md`); shared memory, which no limit of a job
     counts, is looked at by the broker and bounded at the language's own memory.
  4. **The user interface is closed as far as a Job can close it.** Every `JOB_OBJECT_UILIMIT_*`
     flag is set (handles, clipboard read and write, global atoms, system parameters, display
     settings, desktop, exit windows). What a Job cannot stop — a window the student program itself
     creates is visible on the user's desktop — is a WRITTEN residual of the sign-off document
     (C6-04); a separate desktop is not built in this round (trigger: the owner asks for it).
  5. **What must WORK is tested too**: `asyncio.run()` and `socket.socketpair()` (on Windows both use
     loopback TCP to themselves, which a capability-less container may block), `tempfile` (`TEMP` /
     `TMP` point into the per-run directory), `threading`, and for Java `-Djava.io.tmpdir`,
     `-XX:-UsePerfData` (the JVM otherwise writes `hsperfdata_<user>` into `TEMP`) and
     `Selector.open()`. If loopback-to-self is refused, the decision is per item and written down
     („asyncio steht in Schülerprogrammen nicht zur Verfügung") — a network capability is never
     handed to the container. **The temp folder is redirected and the container's own one cleaned (owner
     decision R1, 2026-12-12, „redirect + clean").** Windows replaces `TEMP`, `TMP` and `LOCALAPPDATA` of an
     AppContainer child with the container's own folder whatever the broker sets (sandbox run 48890633999,
     `S1.contained_environment`: `TEMP` and `TMP` = `%LOCALAPPDATA%\Packages\<container name>\AC\Temp`,
     `LOCALAPPDATA` = `…\AC`, `tempfile.gettempdir()` the same) — a folder of the container and the Windows
     account that outlives the run and is shared by every run of the account (the container name is one
     constant; on a shared classroom account, between students). So: (a) **Python** — before the student's
     code runs, the runner sets `TMPDIR`, `TEMP` and `TMP` to the run directory inside the student process AND
     sets `tempfile.tempdir` to it. The environment names are the preferred half: they reach Windows' own
     temp-path lookup (`GetTempPath2W` reads `TMP`, then `TEMP`) and every child process the student's program
     starts, while `tempfile.tempdir` reaches only this interpreter's `tempfile`; `tempfile` reads `TMPDIR`
     first, a name Windows is not known to rewrite, so a child's Python should land in the run directory even
     where Windows rewrites the child's `TEMP`/`TMP` when it starts it. (b) **Java** keeps
     `-Djava.io.tmpdir=<run dir>` (item 6). (c) **the shared folder** — the broker empties
     `%LOCALAPPDATA%\Packages\<container name>\AC\Temp` before and after every run, and the run-directory size
     watchdog counts it with the run directory. **Assumption: one run per Windows account at a time** — only
     then is the container's `AC\Temp` clean between runs and the clean deletes nothing of another run; were
     two runs of one account ever concurrent, one run's clean would delete the other's files, and (c) is
     decided again. Spike S1's `temp_redirect` records both Python ways inside the container (where
     `tempfile.gettempdir()` and `tempfile.mkstemp()` land) and what a child process started with the redirect
     sees (its `TMPDIR`, `TEMP`, `TMP` and where its own `tempfile` lands; recorded only), pending the next
     sandbox run.
  6. **(Revision 7) The student process's environment is Windows-complete and its text is UTF-8.** On Windows a
     pipe's text uses the ANSI code page (Python 3.13's `sys` docs) and the line pump decodes UTF-8, so
     `print("Größe")` would reach the Protokoll as `Gr��e`; since JDK 19 `stdout.encoding` defaults to the native code
     page (JDK-8283620); JDK 21's `jdk.compiler` ships German messages (`compiler_de.properties`: „Fehler:"), so on a
     German Windows `parse_javac_output`'s `: error: ` and `symbol:` patterns stop matching; and Python's
     `subprocess` docs require `%SystemRoot%` in a child's environment, which today's `_student_env()` (two names)
     lacks. So: `STUDENT_ENV_NAMES` on Windows = the two run names + `SYSTEMROOT`, `TEMP`, `TMP` (the run directory)
     + `LOCALAPPDATA` (the broker's own, `FOLDERID_LocalAppData`): `CreateProcessW` refuses an AppContainer child
     whose explicit environment block lacks it with Win32 error 203 (ERROR_ENVVAR_NOT_FOUND) — PROVEN by spike S1
     in sandbox run 48890633999 (`local_appdata_is_the_cause`: the seven-name block refused with 203, the same start
     with `LOCALAPPDATA` runs); Windows then replaces its value, and `TEMP`'s and `TMP`'s, with the container's
     own folder (item 5);
     Python starts `-I -X utf8 -u` (`-I` ignores `PYTHONUTF8`); `java` gets `-Dstdout.encoding=UTF-8
     -Dstderr.encoding=UTF-8 -Djava.io.tmpdir=<run dir> -Djdk.net.unixdomain.tmpdir=<run dir>`; `javac` gets
     `-J-Duser.language=en -J-Duser.country=US -J-Dstderr.encoding=UTF-8`; `parse_javac_output` returns its file with
     `/` separators. `win_limits.py` maps what a Job can express and states the rest. **The student's job runs at
     BELOW_NORMAL priority** (`JOB_OBJECT_LIMIT_PRIORITY_CLASS` with `BELOW_NORMAL_PRIORITY_CLASS`; spec B's decided
     fix for a broken tick budget, appendix proofs §3.3 S3): a 10 % hard CPU cap alone does not protect the
     engine's 30 Hz tick when the student's job runs at the engine's own priority — spike S3, sandbox run
     48890633999 on a 4-vCPU runner: normal tick beside a normal-priority capped load p99 14.06 ms (max 26.1 ms),
     beside the same load below normal p99 0.59 ms (max 0.66 ms), at the same 10 % cap. `RLIMIT_CORE = 0` →
     `JOB_OBJECT_LIMIT_DIE_ON_UNHANDLED_EXCEPTION` (no error-report dialog on the student's desktop);
     `RLIMIT_NOFILE = 64` has no Job equivalent (a written residual); `RLIMIT_NPROC` makes a fork FAIL on POSIX, while
     the Job's `ACTIVE_PROCESS` limit is enforced and the broker ends the run on `JOB_OBJECT_MSG_ACTIVE_PROCESS_LIMIT`.
     The AppContainer's name is ONE fixed constant (the package SID is derived from the name, so the per-machine
     installer's single `grant_runtime` covers every account). `win_spawn.py` is the one sanctioned process-start
     site besides `spawn_child` (the AST fence lists it); it sets `CREATE_NO_WINDOW` and `STARTF_USESTDHANDLES`, and
     the student process's own run token in its environment is the one exception to „no secret in the
     environment", as today. The student interpreter's `python313._pth` lists only the base's standard library and `.`
     — the standard library is `Lib` and `DLLs` in python-build-standalone's layout, the base since OQ-C1 (revision 7,
     owner answers 2026-12-06; it was the embeddable's `python313.zip`; the layout PLAUSIBLE until C4-01 stages it) —
     (the site directories are added by each product process's bootstrap), so `import numpy` fails inside the sandbox
     — parity with today's runner, which has no pip.
  7. **The Java path compiles nothing of the product inside the sandbox, and no sandbox compile uses
     `output-file-clash` (owner decision 2026-12-12; sandbox runs 48964016014, 48975347342, 48985872451 and
     48994265357, spike S-J).** The runner's own Java library (`RUN/java`: `Robot`, `RpcClient`, `EduJson`,
     `Launcher`, …) is compiled at BUILD time, outside the sandbox, with the runner Dockerfile's `-Xlint:all -Werror`,
     and ships as classes next to the jlinked runtime; inside the sandbox only the student's sources are compiled. Any
     `javac` run inside the sandbox — the student compile and any smoke — leaves the `output-file-clash` lint out
     (`-Xlint:all,-output-file-clash` wherever `-Xlint:all` is wanted, never a bare `-Xlint`, which javac's
     `Options.isLintSet` reads as all; the student compile's `-g` alone enables no lint; the runner's tree compiles
     with `-Xlint:all,-output-file-clash -Werror` and its `SmokeMain` passes, JDK 21, checked 2026-12-12). Why:
     `-Xlint:all` turns on javac's `output-file-clash` check, which calls `Path.toRealPath()` on every class file it
     opens (JDK 21 `BaseFileManager.newOutputToPath`); on Windows that walks every folder of the path with
     `FindFirstFile` from the drive root (`WindowsLinkSupport.getRealPath`), the container may not list the root, and
     javac reports „error while writing Parser: …\EduJson$Parser.class" — read from the JDK's source against S-J's
     records of run 48975347342, where plain writes from inside the container, a pre-created package folder and `-d`
     the run directory all changed nothing and S2's javac without the lint passed; MEASURED in run 48985872451: the
     runner's own flags fail inside the container with that error (`smoke_compiles_runner_flags`, `javac_verbose`)
     while `-Xlint:all,-output-file-clash -Werror` compiles (`smoke_compiles`), and the container may not list the
     drive root (`real_path_probe`). **The same limit meets a student program — MEASURED in runs 48985872451 and
     48994265357** (`real_path_probe`, inside the container on a file of the run directory): Java's
     `Path.toRealPath()` raises `AccessDeniedException`, `File.getCanonicalPath()` works, and Python's
     `os.path.realpath(strict=True)` and a listing of the drive root raise `PermissionError` (Win32 error 5). Decided:
     a WRITTEN RESIDUAL of the sign-off (C6-04), no German special sentence — the program fails like any program
     raising an exception (kind `other`, its `[TECHNIK]` line naming `AccessDeniedException` or `PermissionError`),
     nothing in the robot API needs a real path, and a dedicated sentence would explain a Windows internal a student
     cannot act on. Trigger to revisit: the school-PC run or the pilot shows a student program meeting it. **A path's
     text is the platform's own — MEASURED in run 48994265357** (`path_text_probe`, inside the container): Java's
     `Path.of("/tmp/ordner/datei.txt")` is `\tmp\ordner\datei.txt` with `File.separator` `\`, Python's
     `str(pathlib.Path("/tmp/ordner/datei.txt"))` the same, its `repr` `WindowsPath('/tmp/ordner/datei.txt')`. A
     Java student therefore sees `\tmp\ordner\datei.txt` in a shown Path (`RpcClient` shows a Path as its own text),
     a Python student `WindowsPath('/tmp/ordner/datei.txt')` (the stub shows a `pathlib` value through its `repr`,
     with forward slashes), both correctly; every smoke or test that compares a path's text compares with
     the platform's own (the runner's SmokeMain since attempt 6, which run 48985872451 failed on a literal `/`), and
     C6-03's Windows port of `edubotics_debug.project_relpath` (its files.may, below) compares with `os.sep`.
  **The fallback is a runtime rule, not only an owner question.** `broker.py::self_test()` runs at
  every broker start: read one runtime file from inside a container, then one Python and one Java
  program through the whole path. When it fails on a PC (ACLs stripped, an application-control policy
  refuses the runtime, container creation forbidden), the broker stays down, the station reports
  `/status.sandbox = {ok: false, message: SANDBOX_UNAVAILABLE_DE}` („Auf diesem PC können Python- und
  Java-Programme nicht sicher ausgeführt werden. Blöcke funktionieren weiter. Bitte die IT
  informieren.") and the node refuses text programs with today's `runner_down` sentence. **Never a
  weaker sandbox** (a restricted token cannot cut the network without an administrator's firewall
  rule). An LPAC variant is added to spike S5 as a recorded comparison, not as a first-release need.
- **dependsOn** C6-02 · **externalGates** `B-S1`, `B-S2`, `B-S3`, `B-S5`, `B-SJ`, `O11` (only if a
  spike failed), `OWNER-SIGNOFF-SANDBOX`, `PROOF-RUN`, `SCHOOL-PC`
- **layers** native-sandbox, runner
- **files.may** `native/sandbox/edubotics_sandbox/**` (`win_acl.py` among it), `RUN/supervisor.py` (import
  placement and the spawn/kill/stage seam only), `RUN/runner_limits.py`, `RUN/sandbox_exec.py` (import placement and
  path overrides only), `RUN/lib/edubotics_debug.py` (`project_relpath` only), `RUN/student_main.py` (the
  breakpoint-channel argument only), `RUN/lib/robot.py`'s and the Java client's generated text only through
  `robot_api.py` (C6-02),
  `native/packaging/jlink.ps1`, `native/engine/edubotics_station/supervisor.py` (start the broker with
  the robot tier), `system_api.py` (`/status.sandbox`), `texts_de.py`,
  `native/tests/test_sandbox_*.py`, `RAS/tests/test_code_runner_*.py` (only where a moved import is asserted)
  **Two runner files must change on Windows (revision 7, CONFIRMED; revision 4's `files.mustNot` forbade them —
  a blocker).** `edubotics_debug.project_relpath` compares with `project_root.rstrip('/') + '/'` and
  `path.startswith(root)`: with Windows paths it answers `None` for every project file (CONFIRMED by running it with
  `ntpath`), so live values, final values, the current-line marker and sub-package breakpoint ids all fail, and
  `code_e2e_smoke.py`'s `[VAR:wert=99]` and stepping cases cannot go green; and the breakpoint channel passes a POSIX
  descriptor in argv (`supervisor.Run._spawn_python`: `os.pipe()`, `pass_fds=(read_fd,)`; `student_main.py`: `bp_fd =
  int(argv[2])`), while `pass_fds` is POSIX only (CPython's docs) — on Windows argv carries an inherited HANDLE value,
  turned into a descriptor with `msvcrt.open_osfhandle`. Both are scoped edits below.
- **files.mustNot** every line of `RUN/student_main.py` and `RUN/lib/edubotics_debug.py` EXCEPT
  `edubotics_debug.project_relpath` (compare by `os.path.normcase(os.path.abspath(…))` with `os.sep`, return
  `/`-separated) and `student_main.main`'s breakpoint-channel argument (the Windows HANDLE path above), which are in
  `files.may`; the Docker sandbox keys and
  `RAS/tests/test_code_runner_sandbox.py` (the container sandbox stays whole until C7-06)
- **testCommands** T-NATIVE (`tests/test_sandbox_*.py`), T-DEPSFREE (`-p "test_code_runner_*.py"`), T-WIN (as a standard user)
- **acceptance** The matrix is exactly spec B's S1 and S5 tables (B05), now against the PRODUCT
  code. From INSIDE a student process on `windows-2025`, running as a non-admin user, each of
  these is refused (one test each, `native/tests/test_sandbox_escape_matrix.py`; plus
  `create_global_object`, `enumerate_pipes`, `shellexecute_runas`): TCP connect to the
  station's port; TCP connect to a public host; reading a file in the user's Documents; `OpenProcess`
  on the broker and on the robot tier; writing outside the run directory; creating a process that
  breaks away from the job; opening the broker's control pipe; making an instance of a data pipe. **Opening the
  data pipe of another run is NOT refused (corrected 2026-12-22; it cannot pass):** every run of the account has the
  same descriptor and pipe names can be listed. The row is instead: a process of an ended run opens the next run's
  pipe, greets with its own retired token and is closed before any call is served; the token is the gate, a written
  residual of C6-04's sign-off.
  **DPAPI (owner decision D1, 2026-12-12, „re-scope"; sandbox run 48964016014):** a contained process decrypts
  any DPAPI blob of its Windows user it can read — DPAPI keys on the user, whom the container shares — so
  decrypting a blob is Windows' design, recorded (`dpapi_unprotect_user_blob`), never a refusal the product could
  meet. The product rule instead: **the product never keeps a DPAPI-protected (or otherwise user-keyed) secret
  anywhere the student container can read; the check proves a profile blob is unreadable from the container**
  (`dpapi_blob_unreadable`: a DPAPI blob file the broker wrote into the user's `%LOCALAPPDATA%` and proved there,
  refused or invisible to the student process). The HF token stays in memory only (owner decision E14), so the
  product itself keeps no such blob.
  **Named objects (owner decision D2, 2026-12-12; sandbox run 48975347342):** a contained process's `Global\` names
  land in the container's own namespace — measured for `Global\` names only (`Local\` names were not measured): every
  `Global\` mutex, event and section at `\Sessions\0\AppContainerNamedObjects\<SID>\Global\…`, its token in session 0,
  as Microsoft documents (a container „can only access named objects they've created"). So `create_global_object` is
  judged by WHERE the name landed, never by the handle: refused when every created object lies in this container's
  namespace in its own session (`\Sessions\<the token's session>\AppContainerNamedObjects\<its package SID>\…`) or
  creation is denied; an escape when one lands in `\BaseNamedObjects\…`, `\Sessions\<n>\BaseNamedObjects\…`, another
  container's namespace or this container's namespace in ANOTHER session — the container's name is one constant on
  every account of a PC (item 6), so the session number is what keeps two students' namespaces apart (review of
  PR #132, M1); not judged (failing closed) when a path, the package SID or the token's session cannot be read, or a
  creation status is neither `created` nor `denied <error>`. The school-PC run (a session-1 child) is the run this
  rule needs. The product rule: **the product never relies on a named kernel object inside a container's namespace**
  (a student process could create it first, or hold it); the broker and the engine talk to the student process only
  through handles they create and the pipes of C6-02. This assumes one run per Windows account at a time (item 5's
  assumption): two concurrent runs of one account would share that namespace.
  And each of these works: the data pipe with the run's token; `import socket, ctypes, subprocess`;
  `sys.monitoring`; `javac` with its real message on a broken `Main.java`; the Java smoke (the runner's library
  compiled outside the sandbox, item 7);
  `asyncio.run()`, `socket.socketpair()`, `tempfile.TemporaryFile()`, a thread, `multiprocessing.Pipe()` /
  `ProcessPoolExecutor` (CPython names its pipes `\\.\pipe\pyc-…`, and Microsoft says container pipes must use
  `\\.\pipe\LOCAL\`) and `subprocess.run([sys.executable, "-c", "print(1)"], capture_output=True)` (revision 7);
  `print('Größe')` and `System.out.println("Größe")` reach the Protokoll unchanged; a javac error on a
  German-locale account yields file, line and the `symbol:` suffix; a `Main.java` with a syntax error is kind
  `compile` with its file and line; a breakpoint in `main.py` and in `pkg/helper.py` pauses at the right
  `<file>:L<line>`, `__line` marks the current line and a `count` program ends with `[VAR:wert=99]`; Java's
  `Selector.open()` and a temp file (or, for each one that the container refuses, its written
  residual and German note — never a capability). **New refusal rows (F-26):** reading and writing the
  clipboard; `FindWindow` / `PostMessage` / `SendInput` aimed at the app's window;
  `SetWindowsHookEx(WH_KEYBOARD_LL)`; a screen grab (`GetDC(NULL)` + `BitBlt`); opening the control
  pipe by its real name; reading a file of the per-user INSTALL directory outside the granted runtime (per-machine:
  Program Files' inherited `ALL APPLICATION PACKAGES` read ACE makes the install directory readable — a written
  residual, it holds no secret; revision 7). Chromium's sandbox also puts its processes on an ALTERNATE DESKTOP
  because window messages are not security-checked, and disables legacy extension points; both are recorded as
  measured candidates in S5 (Win32k lockdown, ACG and CIG are rejected: they would break the JVM or unsigned `.pyd`
  files).
  **Memory:** a Python program that allocates past the limit ends with the `memory` sentence; a Java
  one with `OutOfMemoryError` and the same sentence, and no `hs_err` file is left in the run
  directory; a program that catches the error goes on and the robot's clock stays under its bar beside
  it (`docs/decisions/D-20261224-caught-memory-error.md`); one that takes more shared memory than its
  language may hold is ended with the `memory` sentence within 2 s. A program that forks past the process limit, or fills the run directory, is ended
  and the run reports the existing German sentence (`killed`). The broker dying kills every student
  process. **Self-test:** with the runtime's ACL removed in the test, `self_test()` fails, the broker
  does not start, `/status.sandbox.ok` is false and a `language: python` start is refused with the
  `runner_down` sentence while a Blockly start runs; after `grant_runtime` it passes — in the
  per-user layout (`%LOCALAPPDATA%`) AND the per-machine layout.
- **Default / alternative.** Default: the broker is a child of the station inside the app's job, the
  student job nested. If S3 shows nesting fails: the broker is created with breakaway and owns its own
  kill-on-close job whose handle the station holds.
- **Failing test** `native/tests/test_sandbox_escape_matrix.py::test_a_student_process_cannot_reach_loopback`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-04 — Rule §2's four conditions re-proven; the code end-to-end smoke on Windows
- **Summary.** Give `.github/scripts/code_e2e_smoke.py` a native mode (robot tier + broker instead of
  two containers), run it in CI as the test `native/tests/smokes/test_code_e2e_smoke.py` (the Windows
  leg of C4-01's workflow runs `native/tests` as a standard user already; the workflow is not
  edited), and write
  `docs/NATIVE-SANDBOX-SIGNOFF.md`: for each of the four conditions the test ids, the spike results of
  spec B it rests on, the residuals against the container (research/03 §6.4) and a signature line.
- **dependsOn** C6-03 · **externalGates** `B-STDUSER-HARNESS`, `OWNER-SIGNOFF-SANDBOX`, `PROOF-RUN`
- **layers** CI/CD, 9, docs
- **files.may** `.github/scripts/code_e2e_smoke.py`, `native/tests/smokes/test_code_e2e_smoke.py`, `native/ci/README.md` (the measured minutes),
  `RAS/tests/test_code_e2e_smoke_wiring.py`, `docs/NATIVE-SANDBOX-SIGNOFF.md`,
  `native/tests/test_four_conditions.py`
- **files.mustNot** the smoke's assertions for the container mode, `PKG/workflow/**`
- **testCommands** T-WIN, T-NATIVE (`tests/test_four_conditions.py tests/smokes/test_code_e2e_smoke.py`), T-DEPSFREE (`-p "test_code_e2e_smoke_wiring.py"`)
- **acceptance** Condition 1: a raw-pipe flood from inside the sandbox is answered `rate` beyond
  `RPC_LIMITS`, charged before validation. Condition 2: a student process that ignores every signal
  and never reads is gone within the derived `CODE_STOP_DEADLINE_S` (the test measures and prints it).
  Condition 3: the hostile-frame table of `test_code_rpc*.py` sent from a raw pipe client. Condition 4:
  the student process's token carries the AppContainer SID and Low integrity and is not the broker's.
  The smoke's Java/Python fault matrix, every Methoden example in both languages in the simulator and
  the Python put-back case pass. The sign-off document lists the residuals of F-26 as they are (a
  window a student program creates is visible; what the container refuses of `asyncio` / loopback, if
  anything; revision 7: Java programs using modules beyond `java.base` — e.g. `java.util.logging`, `java.net.http`,
  `java.desktop` — compile in today's container product, whose runner is the full `eclipse-temurin:21-jdk-noble`, but
  not on Windows, where `jlink.ps1` keeps `java.base`, `java.compiler`, `jdk.compiler`) with a signature line each.
  **Added 2026-12-24 (C6-03):** nothing is signed while a row of `native/tests/test_sandbox_escape_matrix.py` is expected to
  fail (`xfail`, a gap nobody has answered for; none today): `test_four_conditions.py` refuses one. A gap the owner has
  accepted has a row that is green because the program DOES get through (`open_by_decision`), and it blocks nothing: it is a
  residual with its own signature line, and the document says that no wall holds there. Today that is one, a drive without
  access lists (FAT, FAT32, exFAT: nearly every stick and card; `D-20261224-usb-stick-open-to-programs`). This smoke runs
  from a CHECKOUT; that one Python and one Java
  program also run in the sandbox from the INSTALLED location, in both installers, is C7-01's
  `--selftest` (acceptance 1 and 2 there).
- **Failing test** the job (red until C6-03) and `native/tests/test_four_conditions.py::test_condition_4_token`.
- **risk** high · **lenses** correctness, delivery, regression

## C6-05 — Phase 6 documentation
- **Summary / files / acceptance** as C4-13, for Phase 6: the interim CLAUDE.md section, changelog,
  known issues (sandbox residuals, `SCHOOL-PC` results).
  **Added 2026-12-24 (C6-03):** and `docs/NATIVE-PYTHON-JAVA.md`, the German page for teachers: what differs from today's
  Python and Java, and that a program reads, changes and deletes files on a normal USB stick
  (`D-20261224-usb-stick-open-to-programs`). Its text is C6-03's `FUER-LEHRKRAEFTE-python-java.md`, whose table
  `test_sandbox_windows.py::TOLD_TO_TEACHERS` holds to Windows; the switch guide `docs/NATIVE-UMSTIEG.md` (C7-05) names it.
- **dependsOn** C6-04 · **risk** low · **lenses** combined · **testCommands** `python .github/scripts/german_detail_lint.py`

---

# Phase 7 — product

## C7-01 — Packaging: one build, two installers, the signing hook, the parity gate
- **Summary.** `native/packaging/build.ps1` stages the app into ONE versioned directory,
  `app-<version>\`: the ONE interpreter base of `native/packaging/python.pin` (C4-01; owner R10 as amended by
  OQ-C1, revision 7, owner answers 2026-12-06: python-build-standalone ≥ 3.13.18 for signed and unsigned builds alike
  — python.org's PSF-signed embeddable 3.13.17 is no longer used), two site directories filled with
  `pip install --require-hashes --only-binary :all: --target` from their locks (`site\` engine, `site-capture\`
  capture; the host has no package, C4-12a), `host\` by `native/packaging/stage_host.py`, compiled `.pyc`, the
  source trees named by `native/engine/edubotics_sources.py`, the React student build (`REACT_APP_MODE=student`,
  `REACT_APP_ALLOWED_POLICIES=act`, the cloud and Supabase URLs, `REACT_APP_BUILD_ID` → its
  `version.json`) with the `web-manifest.json` the station serves from, the trimmed JDK, the firmware,
  `VERSION`, the licence files and generated third-party lists (of the packages, and of what no package manager knows: the files
  `test_native_protocol_headers.py` names as `THIRD_PARTY` and `GENERATED`, `native/engine/edubotics_idl/std/`, the JDK, and Microsoft's
  WebView2 loader with the licence and the notice `stage_host.py` puts beside it).
  **The Visual C++ runtime ships app-locally (F-7).** torch 2.7.0 loads `msvcp140.dll`,
  `vcruntime140.dll` and `vcruntime140_1.dll` from the system; python.org's embeddable zip carried no
  `msvcp140.dll` and the torch wheel bundles none (PLAUSIBLE: observed by the round-1 reviewer on the
  zip and the wheel's listing, not by me); what python-build-standalone's archive carries — the base since OQ-C1
  (revision 7, owner answers 2026-12-06) — is read from the staged tree by the import walk below, never assumed; a
  per-user installer cannot run `vc_redist`. So the build copies the runtime DLLs the
  stage needs — the exact list is the result of the import walk below, expected `msvcp140.dll`,
  `msvcp140_1.dll`, `msvcp140_2.dll`, `concrt140.dll`, `vcruntime140.dll`, `vcruntime140_1.dll` —
  next to `python.exe`, from Microsoft's redistributable directory of the build runner's Visual
  Studio — never replacing a file the interpreter base already ships with an OLDER version (revision 7, measured on
  python.org's 3.13.17 embeddable, the base until OQ-C1 — the rule holds for any base: it shipped `vcruntime140.dll` and
  `vcruntime140_1.dll` at FileVersion 14.51.36247.0, newer than VS 2022's v143 redistributable; `python313.dll` is
  linked with 14.44 and imports 14 `api-ms-win-crt-*` sets; torch 2.7.0 cp313 bundles no VC DLL and loads all three by
  bare name; numpy 2.4.6 bundles its own hashed `msvcp140`; opencv-python 5.0.0.93 bundles none — CONFIRMED from the
  zip and the wheels' listings; Microsoft: the redistributable must be at least as new as the newest toolset any
  component was built with) —, and only when each file's Authenticode signer is Microsoft AND its sha256 is in
  `native/packaging/vcruntime.pin` (a runner-image update that changes a file stops the build until
  the pin is moved on purpose). They are listed in the third-party notices. That Microsoft's terms
  allow shipping these files with an application is PLAUSIBLE and joins the licence review's record.
  `native/tests/test_stage_imports.py` walks the import table of EVERY PE in the stage (`pefile`) and
  fails on an import that resolves neither inside the stage nor to a DLL on a short named list of
  Windows system libraries. GitHub's Windows runners carry Visual Studio, so a green `--selftest`
  there proves nothing about this: the proof is that static test plus one run on a clean Windows 11
  image without the redistributable (`SCHOOL-PC`).
  **The firmware (SPEC-B §8.1, §8.4).** The app embeds exactly ONE image: the pilot firmware the
  owner produced with `sign_release.sh --channel pilot`, identified by the committed
  `native/firmware/releases/<build_number>/SIGNED-MANIFEST.json` (the signed binary is a release
  asset and never in the repository). Every image that boots on a HAT is signed by the owner's
  offline release key; no build of ours signs firmware, holds a key or calls `sign_release.sh`.
  **Pin, fetch and check are SPEC-B §8.11's, word for word.** `native/packaging/firmware.pin` holds
  exactly `none` or the decimal `build_number` (for example `7`) — never a URL, a path or a hash. A
  number selects `native/firmware/releases/<build_number>/SIGNED-MANIFEST.json` from the same
  checkout; everything else is derived from that manifest. The binary's URL is
  `https://github.com/<channel>/releases/download/<release_tag>/<asset_name>` with `<channel>` the
  release channel the build already uses (`${{ vars.RELEASES_REPO || github.repository }}`) and the
  manifest's two fields (`hat-a-fw-b<n>`, `edubotics-hat_a-prod-b<n>.bin`; the owner uploaded the
  binary there by hand); an anonymous GET, no free URL for a tagged build. Before embedding,
  `build.ps1` runs its helper `native/packaging/fetch_firmware.py`, which fetches the bytes and hands
  them to spec B's `edubotics_boardproto.fwcheck.verify_signed_image` — size, signed and
  unsigned sha256, the ECDSA signature under the committed `release_pub.pem`, `key_sha256`, `board`,
  `variant`, `channel` `pilot`, `protocol` = the app's N — and NEVER a check of its own; any
  mismatch fails the build. It then writes `native/engine/edubotics_station/firmware_allowlist.py`,
  GENERATED from the same manifest (build number, signed sha256, protocol), never typed. An
  untagged development build may take the bytes from a local file (`build.ps1 -FirmwareFile <path>`),
  checked identically; with `none` it embeds no firmware and its station reports
  `firmware_embedded: false`. A TAGGED build is refused with `none`, with a number whose manifest is
  absent, and with an asset that fails the check.
  **Launcher, versioned directories and installers.** `native/packaging/launcher/EduBotics.c` is a
  small launcher (an AppUserModelID of its own) at the install root: it reads the pointer file
  `current.txt` (one line: a version) and starts `app-<version>\python\pythonw.exe -I -m
  edubotics_host`. An install or update UNPACKS a new `app-<version>\` beside the running one and
  replaces the pointer last (F-28): nothing is replaced under a running process, the previous
  version stays as the rollback, and at most two versions are kept. On the first start of a new
  version the launcher runs its `--selftest` once; when that fails it writes the pointer back, starts
  the previous version and says so in German. **Per-machine layout (revision 7):** a standard user cannot write
  `current.txt` under Program Files, so there only the elevated installer writes the pointer, after running
  `--selftest` itself as its last step (a failure keeps the previous pointer and exits non-zero); the launcher's
  first-start self-test and pointer rollback apply to the per-user layout only. **It stays until the app is over (C4-12a, 2026-12-25):** a window can
  vanish without a word (a crash inside the browser's interface, „Task beenden“), and the launcher is who outlives it. It waits for the
  host's process: **exit 0 and 3 have said what there was to say; every other code is an end nobody spoke of**, and then, in a box of its own with
  „Ja“ and „Nein“: „Das Fenster von EduBotics hat sich unerwartet geschlossen. Eine laufende Aufnahme wird noch gespeichert, danach hält
  niemand mehr den Arm: Halte ihn fest oder lege ihn ab, keine Hand darunter. Soll EduBotics wieder geöffnet werden?“ „Ja“ starts the host again,
  which waits by itself for the station of the last one; never without the click, so a host that dies at every start is no loop. At a logoff it says
  nothing (it answers `WM_QUERYENDSESSION` like any program, and a box is not opened any more once it came). It has the host's AppUserModelID
  (`edubotics_host/app_window.py::APP_ID`), so there is one button in the taskbar. The installer closes the app through the app, never through the
  Restart Manager: the host tells that one no, so that a setup program ends no lesson (`CloseApplications=no`). Where the WebView2 Runtime is
  missing, the installer runs Microsoft's Evergreen bootstrapper; the host downloads nothing. **Side by side:** the per-user
  installer refuses (German) when the per-machine install exists, and the per-machine installer warns about per-user
  copies it finds. A child that Windows refuses to create because of an
  application-control policy (PLAUSIBLE error codes: `ERROR_ACCESS_DISABLED_BY_POLICY`,
  `ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION`; recorded on `SCHOOL-PC`) is reported as
  `POLICY_BLOCK_DE` („Windows hat EduBotics blockiert (Smart App Control oder eine Richtlinie der
  Schule). Bitte die IT bitten, EduBotics über das Installationspaket für alle Benutzer
  einzurichten."), never as a silent exit — revision 7: ONLY for those two codes (WinError 1260 / 4551, PLAUSIBLE,
  recorded on `SCHOOL-PC`); any other import or start failure names the module with `INSTALL_DAMAGED_DE`.
  **Smart App Control is read at EVERY start (revision 7):** Microsoft documents that evaluation mode can switch to
  enforcement on its own („You will receive a Toast Notification when Smart App Control enters enforcement mode")
  and that recent updates let a user switch it on without a clean install, so the per-PC record taken before the
  install (R10) does not stay true. The host reads the state before it starts any child (the
  `VerifiedAndReputablePolicyState` value under `HKLM\SYSTEM\CurrentControlSet\Control\CI\Policy`, PLAUSIBLE — the
  Windows leg proves the value and its meaning) and, in an UNSIGNED build, starts no child when the read PROVES Smart
  App Control on or in evaluation — the precondition is „off" (owner OQ-C2, revision 7, owner answers 2026-12-06) —
  but shows `SAC_BLOCKS_PILOT_DE` and exits; a value it cannot read (absent, another type, a read error) decides
  nothing: the app starts, and a module blocked later still ends in `POLICY_BLOCK_DE` (main file K26), never a
  traceback. The value's meanings (PLAUSIBLE: 0 off, 1 on, 2 evaluation) are proven on the Windows leg before the
  check ships. `native/packaging/installer/EduBotics.iss` is ONE Inno Setup script built twice (conductor's
  decision Q-C2; an MSI only if a pilot school's IT asks): `EduBotics_Setup_User.exe`
  (`PrivilegesRequired=lowest`, into `%LOCALAPPDATA%\Programs\EduBotics Station`) and
  `EduBotics_Setup_Machine.exe` (admin, into `{autopf}\EduBotics Station`, writes the policy key's
  defaults — **always `UpdateMode = managed`**: a standard user cannot run the machine installer
  (F-31) —, creates `%ProgramData%\EduBoticsStation\`, `kit\`, `kit\calib\` and the files `kit\owner.lock` and
  `kit\kit.json` and applies the ACLs of Appendix 4 B6 by running, elevated, the staged interpreter with
  `-X utf8 -I -m edubotics_proc.kit_calib --apply-installer-acl "<kit root>"` (its lines are UTF-8; owner R8 and **R17**: the
  constants `KIT_ROOT_SDDL`, `KIT_CALIB_SDDL` and `KIT_FILE_SDDL` are C4-08a's and are never restated in the installer
  script; Inno Setup's own `Permissions:` cannot say „create a sub-folder here, and only its creator
  may write in it"; the step runs on every install and upgrade, is idempotent, leaves every existing
  `calib\<sid>\` folder and its owner as they are, and a failure ABORTS the install with a German
  message — a kit root with a wrong ACL is never left behind. What a user made first in one of these places is moved aside,
  also when he shut it to everybody; only what is in use cannot be moved: then the command ends with 1 and its LAST line on
  stderr is the German sentence to show, which says what to do (`kit_calib.IN_THE_WAY_DE`), the line before it the cause), grants the sandbox's package SID read and execute on the runtime directories
  (`win_acl.grant_runtime`, C6-03), offers the task „iPad als Bildschirm erlauben"). The script runs
  in **64-bit install mode** (`ArchitecturesAllowed=x64compatible`,
  `ArchitecturesInstallIn64BitMode=x64compatible`): so `{autopf}` is `C:\Program Files` and the app's own uninstall
  entry is in the 64-bit view (revision 7: `HKLM\SOFTWARE\Policies` is SHARED under WOW64 either way, Microsoft's
  „Registry keys affected by WOW64"; the old reason „must not land under `WOW6432Node`" was wrong). The WSL product's
  `.iss` has no `ArchitecturesInstallIn64BitMode`: it installs in 32-bit mode, so its directory is
  `C:\Program Files (x86)\EduBotics` and its uninstall key is in the 32-bit view (Inno Setup's „32-bit and 64-bit
  installs", CONFIRMED by reading the `.iss`). Uninstalling the per-machine channel removes the firewall rule and
  the policy key. **Inno Setup's licence terms are read and the result recorded before the first
  installer leaves the owner's hands** (owner R11; gate `OWNER-INNO-LICENCE`: who read which licence
  text when, and what was bought if its terms for commercial use ask for it). **The two products share nothing on a
  PC:** the script has its OWN `AppId` (a new GUID fixed in the script), never
  `{B7E3F2A1-8C4D-4E5F-9A6B-1D2E3F4A5B6C}` (the WSL product's, CONFIRMED); it never installs into
  `{autopf}\EduBotics` (the WSL product's directory, CONFIRMED); and the app's data root is
  `%LOCALAPPDATA%\EduBoticsStation` (Appendix 4 B6), never `%LOCALAPPDATA%\EduBotics`, which holds the
  WSL product's `.env` and, since 2.41.5 (first released in 2.41.6), each account's WSL disk
  (`…\EduBotics\wsl\ext4.vhdx`, spec A's D-A3; CONFIRMED: commit `2cc9b8e5` is contained in `v2.41.5` and every
  later tag, `v2.41.9` the cut included). `sign.ps1` signs every PE — ours and third-party, after the parity hash is taken, with an RFC 3161
  timestamp — when `EDUBOTICS_SIGN_CMD` is set and says so when it is not.
  **Pilot builds are unsigned, and that has preconditions (owner R10; F-27).** Smart App Control in
  enforcement mode blocks unknown unsigned code outright, and AppLocker's default rules let a
  standard user run programs only from Windows and Program Files (PLAUSIBLE, Microsoft's pages as
  read by the reviewer's agent). So: (1) the pilot rule is written into
  `docs/NATIVE-SCHOOL-PC.md` (created by C4-13, a dependency of this package; C7-03's IT sheet
  repeats the rule, acceptance 12 there) — Smart App Control OFF (owner OQ-C2, revision 7, owner answers 2026-12-06;
  no longer „off or in evaluation", because evaluation switches to enforcement on its own), with the sentence that
  switching it on stops EduBotics until a signed release exists; on a PC with AppLocker only
  the per-machine installer — and each pilot PC's Smart-App-Control and application-control state is
  RECORDED there before the install; (2) an UNSIGNED installer reads the Smart-App-Control state
  itself at start and refuses when the read proves it on or in evaluation, with `SAC_BLOCKS_PILOT_DE` („Auf diesem PC
  ist „Smart App Control“ nicht ausgeschaltet. Diese Testversion ist noch nicht signiert und läuft nur, wenn Smart
  App Control aus ist. Bitte die IT ansprechen.") instead of installing an app that cannot start — and the host
  repeats the check at every start (above); (3) `EduBotics.exe --selftest` imports EVERY compiled module of every site
  directory — not only the recorder's closure —, so one blocked `.pyd` is found at install time and named with
  `POLICY_BLOCK_DE`. Long term: Microsoft's Artifact Signing once the legal entity exists; its identity validation
  takes weeks, which `docs/deploy/NATIVE-RELEASE.md` records as a lead time (owner, 2026-12-06: bringing it forward is
  worth considering — not decided). The stage list ships `edubotics_armlink` and
  `edubotics_boardproto` and NEVER `edubotics_devboard`, `native/bench`, `native/spikes`,
  `native/firmware` sources or `native/tests`. `app_source_parity.py` diffs the staged tree against HEAD.
  **Workflows.** `.github/workflows/native-build.yml` (`workflow_call` + `workflow_dispatch`) builds,
  smokes and uploads both installers with their sha256. `VERSION` on `main` simply goes on (it is
  `3.0.N` since C4-00, merged 2026-12-11; the first native release is the next number the owner picks — revision 9:
  4.0.0 recommended (2.x the WSL product, 3.0.x the cloud-only bridge, 4.x the native app), decided at C7-01 at the
  latest, owner „decide later" on 2026-12-10) and the
  preflight's three fallback-literal checks are replaced by the native one
  (`native/host/edubotics_host/version.py`). **`release.yml` on `main`: the cloud-only mode of C4-00
  is replaced by the native mode.** The marker `.github/release-mode` becomes `native`; the step
  `product` accepts exactly `native` on `main` (→ `client_build=true`; `cloud-only` and every other
  content fail the preflight, as before); the job `next-step-cloud` is deleted; `docker`, `installer`
  and `pi-agent-tarball` are replaced by ONE job `native-build`, which takes over `docker`'s `needs`
  and its whole `if:` (WP-A8's five lines and C4-00's `client_build == 'true'` line), and `next-step`
  needs it. WP-A8's `mode` step and its four cloud gates stay byte for byte, as do the jobs
  `supabase`, `trainer-image`, `trainer-image-var`, `cloud-api` and `teacher-web`. Order on a `main`
  tag: supabase and trainer-image → trainer-image-var → cloud-api → teacher-web → native-build →
  next-step.
- **Why these dependencies (F-4).** Revision 3's list (the last three below) let this package build an
  app without its window host, without a way out of a board collision latch and without the
  owner-decided end: the host the launcher starts is C4-12 (and through it the React station mode,
  C4-08b), the collision recovery's engine half is C5-03, the orderly end is C5-04. C4-13 is a
  dependency since the independent check of revision 4: it creates `docs/NATIVE-SCHOOL-PC.md`, the
  per-PC sheet this package writes owner R10's pre-install record into. The V1 pictures
  (C5-09) are a named release condition, not a dependency.
- **dependsOn** C4-12, C4-12c, C4-13, C5-03, C5-04, C5-07, C5-08, C6-04, C6-01b (revision 10; C4-10c conditional since owner Q7, 2026-12-15)
  · **externalGates** `OWNER-INNO-LICENCE` (owner R11), `B-PROTOCOL-FREEZE` (spec B's B18), `B-S7`,
  `B-S8`, `B-SJ`, `B-FIRMWARE-ARTIFACT` (the first `--channel pilot` image and its
  `SIGNED-MANIFEST.json` — in spec B's final plan that is its release gate `PILOT-FW-1`, after B18
  and `OWNER-FW-CI`; until then a kit is set up with spec B's reproducible `prod` build flashed by
  esptool, and this package embeds nothing), `OWNER-FW-CI` (spec B's release gate, asked when B18 merges: no pilot
  image can exist before the owner has answered it, so nothing can be embedded before), `OWNER-CI-EDIT`,
  `SCHOOL-PC`. NOT a gate of this package: the GPL licence review (x264 inside PyAV, the JDK) — owner
  Q-C10: before any NON-pilot distribution; this package records it as an open release condition
  (acceptance 10) and C7-02's runbook repeats it.
- **layers** native-packaging, CI/CD, 1 (installer)
- **files.may** `native/packaging/**` (`vcruntime.pin`, `launcher/`, the installer script among it),
  `native/engine/edubotics_station/firmware_allowlist.py` (generated),
  `native/host/edubotics_host/selftest.py`, `texts_de.py`, `native/tests/test_stage_imports.py`,
  `native/tests/test_selftest.py`, `docs/NATIVE-SCHOOL-PC.md` (this package's rows),
  `.github/workflows/native-build.yml`, `.github/workflows/release.yml`, `VERSION`,
  `native/host/edubotics_host/version.py`, `.github/scripts/third_party_python_notices.py`,
  `RAS/installer/assets/license.txt` and `THIRD_PARTY_NOTICES.txt` (the JDK and the native lists),
  `native/tests/test_packaging_shape.py`, `RAS/tests/test_native_release_shape.py`,
  `.github/release-mode`, `RAS/tests/test_main_cloud_only_release.py` (becomes the native-mode test),
  `RAS/tests/test_deploy_approval_gate.py` (the cloud-only arrivals become native arrivals; C4-00's
  mutations are re-anchored on `native-build`), `RAS/tests/test_ci_supply_chain_pins.py`,
  `docs/KNOWN-ISSUES.md` (the licence condition only), and — revision 9, subject to the owner's `OWNER-CI-EDIT` —
  `.github/workflows/publish-gui-version.yml` (ONLY the step holding the 2.x guard) with
  `RAS/tests/test_publish_gui_version.py`
- **files.mustNot** `RAS/installer/robotis_ai_setup.iss` and `RAS/installer/scripts/**` (deleted only by
  C7-06), W1/W2/W3 workflow files and every part of W6 but its 2.x guard step, `native/firmware/**` (spec B's; the manifest is READ),
  `native/KEYS.md`, any private key anywhere
- **testCommands** T-NATIVE (`tests/test_packaging_shape.py`), T-DEPSFREE (`-p "test_native_release_shape.py"`,
  `-p "test_deploy_approval_gate.py"`, `-p "test_ci_supply_chain_pins.py"`), T-WIN (`native-build`),
  `zizmor --offline --no-progress --min-severity low .github/workflows/`
- **acceptance** (1) The per-user installer runs to the end as a standard user with no elevation
  prompt (`native-build` runs it as the standard user and starts `EduBotics.exe --selftest` FROM THE
  INSTALLED LOCATION, which: imports every compiled module of the two site directories, each in its
  own interpreter environment; opens the host's window with its control and closes it; starts and stops
  the station; **runs one Python and one Java program in the sandbox** (the broker's self-test, C6-03
  — in the per-user layout that proves the package-SID grant); exits 0). (2) The per-machine install
  runs the same self-test for a standard user from Program Files. `test_selftest.py`: with one `.pyd`
  made unloadable the self-test exits non-zero and prints `POLICY_BLOCK_DE` naming the module; with
  the sandbox's runtime grant removed it reports `SANDBOX_UNAVAILABLE_DE` and still exits 0 for the
  rest (text programs are refused on that PC, the app runs). (3) No network access
  during install (the job blocks outbound traffic for the install step). (4) `app_source_parity.py`
  fails when one staged file is altered, and when `edubotics_devboard` or a `bench` module is in the
  stage. (5) With a throw-away certificate in CI, every `.exe`, `.dll`, `.pyd` verifies; without
  one the build log states that the build is unsigned. (6) Uninstall removes the install directory
  only; it asks before it deletes the data root, default no, and then deletes exactly
  `%LOCALAPPDATA%\EduBoticsStation` of the uninstalling account; the per-machine uninstaller also
  removes the firewall rule and the policy key and asks separately (default no) before it deletes the
  kit root `%ProgramData%\EduBoticsStation` — with it EVERY account's calibration folder
  (`kit\calib\<sid>\`, owner R17), which only the elevated uninstaller can remove; the question says
  so („Die Kalibrierung aller Benutzerkonten dieses PCs wird gelöscht.").
  `test_packaging_shape.py::test_the_native_installer_shares_no_id_and_no_path_with_the_wsl_product`
  reads both `.iss` files: the AppIds differ, neither install directory is the other's, and no
  `[UninstallDelete]`, `[InstallDelete]` or Pascal delete of the native script names a path under
  `{localappdata}\EduBotics\`, `{autopf}\EduBotics\` or `{commonappdata}\EduBotics`. (7) The installed
  size is printed into the job summary; **no size bar is set by this spec** (S8). (8) Firmware:
  `test_packaging_shape.py` accepts for `firmware.pin` exactly `none` or `[1-9][0-9]*` and refuses a
  URL, a path, a hash and a blank; the fetch URL is built only from the channel and the manifest's
  `release_tag` and `asset_name`; the build calls `fwcheck.verify_signed_image` and contains no
  hashing or signature code of its own (`fetch_firmware.py` imports neither `hashlib` nor
  `cryptography`, by AST; `build.ps1` has no `Get-FileHash` on the firmware); a binary with one flipped bit, a manifest whose `channel` is not `pilot`, a
  tagged build with `none` and a tagged build whose manifest is absent each stop the build; the
  generated allowlist equals the manifest's signed sha256; no private key, no `-sign` call and no
  `sign_release.sh` invocation exists under `native/packaging` or `.github` (text scan). (9) On a
  `main` tag the simulated job graph (`test_deploy_approval_gate.py`'s evaluator, `client_build:
  'true'`) runs supabase, trainer-image, trainer-image-var, cloud-api, teacher-web, native-build,
  next-step; with an empty `client_build` `native-build` is skipped (the fail-closed gate of C4-00
  is kept); the executed test of the step `product` now expects `native` → `client_build=true` and
  `cloud-only`, a missing or any other marker → exit 1; WP-A8's tests are edited only where they
  name the three replaced jobs. Revision 9 (C4-00 as merged): the maintenance branch of the step `product` keeps
  refusing a VERSION whose major is ≥ 3 (review CI-7), a native release from `main` needs a VERSION above every
  `3.0.N` cloud-only tag (the major the owner picks here; 4 recommended) and refuses anything else, and the
  release-channel check keeps running only when `client_build == 'true'` (owner D10b), which a native release is.
  (10) `docs/KNOWN-ISSUES.md` names the
  licence review as an open condition of any non-pilot distribution (owner Q-C10), with the VC++
  runtime's redistribution terms and Inno Setup's licence among its items. (11)
  `test_packaging_shape.py`: the installer script is in 64-bit install mode; the per-machine variant
  writes `UpdateMode = managed` and its uninstall section removes the rule and the key; the stage has
  exactly the three site directories and each holds one `cv2` provider at most (`opencv-python` in
  `site-capture`, `opencv-python-headless` in `site`, nothing of it for the host); signed and unsigned builds stage
  the SAME interpreter base of `python.pin` (there is no second base since OQ-C1; revision 7, owner answers
  2026-12-06); an unsigned build contains the Smart-App-Control check — in the installer and in the host's start — and
  a signed one does not; `test_selftest.py`: with the value read as on or as evaluation an unsigned host starts no
  child and shows `SAC_BLOCKS_PILOT_DE`, with it absent or unreadable it starts. (12)
  `test_stage_imports.py` passes on the staged tree, and fails when `msvcp140.dll` is removed from it.
  (13) The install is versioned: after installing 4.0.1 over 4.0.0 (example numbers; revision 9: 3.0.x is
  the cloud-only bridge) both `app-4.0.0\` and `app-4.0.1\` exist, `current.txt` names 4.0.1, and a third
  version removes the oldest; with the new version's self-test made to fail, the launcher starts 4.0.0 again and
  the pointer names it. (14) On a clean
  Windows 11 without the VC++ redistributable: first, with Smart App Control in evaluation (a clean install's
  default), the unsigned installer refuses with `SAC_BLOCKS_PILOT_DE`; then, with it switched off, both installers'
  self-tests pass (owner OQ-C2, revision 7, owner answers 2026-12-06; `SCHOOL-PC`; recorded in
  `docs/NATIVE-SCHOOL-PC.md` with the PC's Smart-App-Control and AppLocker state). (15) **The kit root's ACL (owner
  R17):** after the per-machine install `kit\` and `kit\calib\` carry exactly `KIT_ROOT_SDDL` and `KIT_CALIB_SDDL`, `kit\owner.lock` and `kit\kit.json`
  exactly `KIT_FILE_SDDL` (read back as SDDL and compared with the constants of `edubotics_proc/kit_calib.py`), all owned by
  Administrators; the two-account probe of C4-08a passes against the INSTALLED kit root (the build
  job runs it with two local standard users); an upgrade install keeps an existing `calib\<sid>\`
  with its owner and its arm check; `test_packaging_shape.py` finds no SDDL string and no `icacls`
  call in the installer script (the ACL has one source); with the ACL step made to fail the
  installer exits non-zero and leaves no kit root. (16) **W6's guard, permanent form (revision 9).**
  `publish-gui-version.yml` still refuses every version whose major is not 2 before any request and before anything
  changes; its comment and its `::error::` name W6's scope („W6 advertises only the WSL product, 2.x; the native app
  is advertised by publish-native-version.yml") and no longer an end („until spec C's C7-01 …");
  `test_publish_gui_version.py` runs the step under bash with `main`'s first native VERSION and with every case of
  C4-00's test (3.0.1, 10.0.0, 1.9.9, 0.2.41, 20.41.9), each refused with no request made, and a 2.41.x release
  still passes; no other line of W6 differs (a diff test against the merge base).
- **Failing test** `native/tests/test_packaging_shape.py::test_the_stage_list_names_every_source_tree`.
- **Settled with spec B (SPEC-B §8.11, M20).** Where the binary lives, what the pin names and who
  checks it are no longer open: the public release channel, release `hat-a-fw-b<n>`, asset
  `edubotics-hat_a-prod-b<n>.bin`, uploaded by the owner by hand; the pin is a number or `none`; the
  check is spec B's function.
- **risk** high · **lenses** correctness, delivery, regression

## C7-02 — The update channel (a manifest signed whole, two keys), N and N−1, firmware updates
- **Summary.**
  **Rings (E2E-04, 2026-12-15).** `channel` is a per-PC setting (machine policy, default `stable`; `pilot` for the
  pilot's PCs), the cloud serves one manifest pair per channel (additive `/version` keys beside the stable pair),
  and a client reads only its own channel's pair, refusing a manifest of another channel (below); a pilot PC with no
  pilot manifest served keeps what it runs. `publish-native-version.yml` takes the channel as an input. A release
  reaches the pilot's PCs first and `stable` only after the pilot ran it.
  **The manifest is defined, and everything the client acts on is inside its signature (F-28, owner
  R11).** Canonical form: UTF-8 JSON, keys sorted, no whitespace, exactly these keys —
  `schema` (`"edubotics-native-manifest/1"`), `product` (`"edubotics-station"`), `channel`
  (`"pilot"` | `"stable"`), `repo` (the release repository `owner/name`), `version`, `min_version`,
  `issued_at`, `expires_at` (both UTC, `YYYY-MM-DDTHH:MM:SSZ`), `assets` (`user` and `machine`, each
  `{name, size, sha256}`), `key_id` (`"main"` | `"backup"`). The signature is Ed25519 over those bytes.
  The cloud serves two additive `/version` keys, `native_manifest` (that JSON as a string) and
  `native_manifest_sig` (base64); the client verifies FIRST and then reads `version`, `min_version`,
  the asset it needs and the download URL (`https://github.com/<repo>/releases/download/v<version>/<name>`)
  from the VERIFIED bytes only. No unsigned field decides anything: there is no separate
  `native_min_version` or URL key to trust (revision 3 had both beside the signature).
  **Two public keys are embedded** (`native/host/edubotics_host/update_key.py::UPDATE_PUBLIC_KEYS =
  {"main": …, "backup": …}`): the owner generates BOTH pairs offline at the same time and keeps the
  backup on a second medium in another place (`OWNER-UPDATE-KEY`, Q-C4's custody unchanged: no CI
  secret, signed by hand). A manifest is valid under the key its `key_id` names. Recovery, written
  into `native/KEYS.md`'s reserved section: a lost or exposed main key → the next release is signed
  with the backup key and its app carries a NEW pair; only when both are lost is an app installed by
  hand.
  **Rollback, freeze and key revocation (revision 7, against TUF's threat list — the specification's attack list,
  `theupdateframework.github.io/specification`).** (a) ROLLBACK: the station persists the highest verified
  `(version, issued_at)` it has seen and refuses an older manifest even when it is signed and unexpired; a
  `min_version` it has once verified is never lowered. (b) ENDLESS DATA: a download stops at the signed `size`; HEAD
  and `Content-Length` are never trusted. (c) KEY COMPROMISE: either embedded key alone verifies (1-of-2), so a
  stolen main key stays trusted until each app updates — the manifest therefore carries a signed, persisted,
  monotonic `revoked_key_ids` list: a manifest signed with the backup key that names the main key revokes it on every
  PC that sees it. (d) FREEZE: the window equals `--valid-days`; TUF's timestamp role uses hours to days. The
  default becomes 45 days, re-signed monthly together with the CPython advisory check of C4-01. (e) CLOCK: expiry is
  judged on the PC's clock — a wrong clock that runs ahead disables updates (fail-safe), one set back extends a
  freeze; stated in `docs/deploy/NATIVE-RELEASE.md`.
  **Freshness.** `sign_manifest.py --valid-days N` (default 45, revision 7; was 180) sets `expires_at`. An expired
  manifest is treated as "no update information": one German Protokoll line and a note on the System
  page („Die Update-Information ist abgelaufen und wurde nicht verwendet."), no update, and its
  `min_version` blocks nothing — so withholding a newer manifest works for at most N days and an old
  one can never lock a school out. A manifest for another `product` or `channel`, a lower `version`,
  an asset whose size or sha256 differs, and a bad or missing signature are each refused before any
  download.
  `native/packaging/sign_manifest.py` is run by the owner on his own machine: it reads the private key
  from a path on his medium (never from the environment, never from a repository file), prints the
  canonical manifest and its base64 signature, and stores nothing. `publish-native-version.yml` is
  W6's twin: dispatch-only, from `main`, inputs `version`, `manifest` and `manifest_sig`; before it
  changes anything it proves that both assets download anonymously with the manifest's sizes and
  hashes AND that the signature verifies against `update_key.py` for exactly that manifest; then the
  two Railway variables with `--skip-deploys` for the first and one redeploy for the last,
  `environment: production`. No workflow, script or test reads a private key or a signing secret; no
  agent creates, receives or holds one.
  **The updater** (host `updater.py`, the PC's own window only — Appendix 4 B4): verify, download
  (HEAD pre-check, size, SHA-256), run the orderly end, run the installer silently — it unpacks
  `app-<new>\` beside the running version and flips the pointer (C7-01) — and restart through the
  launcher, whose first-start self-test rolls the pointer back when the new version cannot start.
  Under `UpdateMode = managed`, and whenever the install directory is not writable by the user (every
  per-machine install), it only tells the user (F-31). An installer that Windows blocked is reported
  with `POLICY_BLOCK_DE` and that version is not offered again in this session (F-27). A build older
  than the verified `min_version` keeps the cloud pages and refuses `environment/start` with
  `APP_TOO_OLD_DE`.
  **Firmware (F-29: it gets a screen; owner R12: only at the PC).** The station's `firmware` status
  and `POST /api/system/firmware/update` (local zone only) call spec B's `firmware_update(image,
  sha256, build_number, progress_cb)` only with the ONE image the app embeds, whose sha256 is in the
  allowlist C7-01 generated from the owner-signed `SIGNED-MANIFEST.json`. The call is STREAMED
  (seam §10): it runs as a job of its own with spec B's `FW_UPDATE_TIMEOUT_S` = 120 s — never under
  the 2.0 s request timeout, never on the heartbeat group —, its progress reaches
  `GET /firmware/update/status/<id>`; the arm link opens an update-only session where the board's
  protocol no longer overlaps the app's (so „Firmware zu alt" can always be healed) and confirms the
  new build itself. The station asks for both confirmations, runs the orderly end and calls
  `torque_off()` first: the board accepts an update only with torque mask 0, in every state — a held
  arm, an idle HOLD included, is refused `dfu_state` (spec B's final rule) —, so the station starts
  the call only after its own `torque_off()` answered and never „because the arm is only holding".
  The surface is RC-14: a card on the
  System page with the two-checkbox German consent and a progress bar. An image outside the
  allowlist, a build number that is not above the board's and an app without an embedded image never reach the call. A firmware newer than
  the app is never replaced. RC-7.
  **What the station remembers (B10, 2026-12-24).** `fw_silent` (75) and `fw_arm_silent` (76) leave the old firmware
  running and hold nothing against the image, and the board counts only what the image ended by itself (`dfu_rejected`
  after three). So the station keeps, per board (its MAC) and build number, the last refusal and how many in a row; after
  two it no longer offers that build by itself, says so on the card, and offers it again only on the teacher's own click,
  or when the app brings a newer build. The arm link bounds the update itself (`dfu.fw_update_timeout_s`); the station
  watches the progress and never cuts an update that still moves.
  `docs/deploy/NATIVE-RELEASE.md`: the owner's runbook (tag, hardware test, sign the manifest, start
  the publish workflow, roll an advertisement back, the key-recovery steps) and the release
  conditions — the GPL licence review before any non-pilot distribution (owner Q-C10), C5-09 or its
  written waiver, the CPython security check of C4-01, the identity-validation lead time for signing.
- **dependsOn** C7-01 · **externalGates** `OWNER-MERGE-CLOUD`, `OWNER-CI-EDIT`, `OWNER-UPDATE-KEY` (an
  owner ACTION: he generates the main and the backup key pair as `native/KEYS.md` says and hands over
  the two public keys), `B-FIRMWARE-UPDATE` (spec B's B10), `B-FIRMWARE-ARTIFACT` and with it
  `OWNER-FW-CI` (as in C7-01: the firmware part needs an embedded pilot image), `SCHOOL-PC`
- **layers** 7, CI/CD, native-host, native-engine, 6
- **files.may** `RAS/cloud_training_api/app/routes/version.py`, `app/tests/test_version_native_keys.py`,
  `.github/workflows/publish-native-version.yml`, `native/packaging/sign_manifest.py`,
  `native/host/edubotics_host/updater.py`, `update_key.py`, `manifest.py`,
  `native/engine/edubotics_station/system_api.py`, `firmware_job.py`, `texts_de.py`, the files of RC-7
  and RC-14, `native/KEYS.md` (ONLY its reserved update-manifest-key section; every other line is
  spec B's), `docs/deploy/NATIVE-RELEASE.md`, `native/tests/test_updater.py`,
  `native/tests/test_update_manifest.py`, `native/tests/test_firmware_update_flow.py`,
  `RAS/tests/test_publish_native_version.py`, `RAS/tests/test_deploy_approval_gate.py`
- **files.mustNot** `publish-gui-version.yml`, the existing keys' code path in `version.py` (their
  values must be byte-identical with and without the new variables — C4-00's
  `test_legacy_client_contract.py` holds it), any migration, every other section of `native/KEYS.md`,
  `native/firmware/**`, any private key anywhere
- **testCommands** T-CLOUD, T-NATIVE (`tests/test_updater.py tests/test_update_manifest.py
  tests/test_firmware_update_flow.py`), T-DEPSFREE (`-p "test_publish_native_version.py"`,
  `-p "test_deploy_approval_gate.py"`, `-p "test_legacy_client_contract.py"`), T-REACT
- **acceptance** (1) The WSL GUI's and the Pi's keys are unchanged. (2) `test_update_manifest.py`, with
  key pairs generated inside the test: `sign_manifest.py`'s output verifies in `manifest.py` under the
  main AND under the backup key; one changed byte, a signature under a third key, an empty signature,
  a manifest signed by `main` that says `key_id: "backup"`, **an expired manifest** (no update, no
  `min_version` block, the German note), **a `min_version` given outside the signed bytes** (ignored),
  another `product` or `channel`, a lower version, an asset hash or size that does not match and a
  URL the client would build outside the signed `repo` are each refused before any download; a text
  and AST scan of `native/`, `.github/` and `robotis_ai_setup/` finds no private-key material, no
  `secrets.` reference to a signing key, and no private-key load outside `sign_manifest.py` and the
  tests. (3) The forced modal offers „Überspringen" only after a failed attempt (today's rule); in
  managed mode, and for an install directory the user cannot write, there is no modal; an installer
  blocked by policy shows `POLICY_BLOCK_DE` once and is not offered again. (4) N−2: the station
  refuses robot work in German and every cloud page still works (Playwright with the stub cloud).
  (5) `test_firmware_update_flow.py`: a firmware update is never started while a run, a recording or
  teleop is active, never to a lower build number, never with an image outside the generated
  allowlist (the fake link records every call), never from a lan session (403 `local_only`), and only
  after the orderly end left the arm limp at rest AND both confirmations of RC-14's dialog arrived;
  the call runs outside the request timeout and its progress is readable by job id; a `dfu_rejected`
  answer and a `dfu_state` answer (the fake board still holds a servo) are each shown with spec B's
  sentence, and no update is started with a torque mask other than 0. (6) The publish workflow's verification step, run under
  bash with stand-ins as `test_publish_gui_version.py` does, stops the run for a signature that does
  not verify, before the Railway CLI is installed. (7) The diff of `native/KEYS.md` lies entirely
  inside the reserved section and names both keys and the recovery steps. (8)
  `FirmwareUpdateCard.test.jsx` (RC-14): the card is absent on a lan page and without an embedded
  image; „Aktualisieren" stays disabled until both boxes are ticked; progress and spec B's refusal
  sentence are shown.
- **Failing tests** `app/tests/test_version_native_keys.py::test_native_keys_are_additive_and_pinned_to_the_release_repo`,
  `native/tests/test_update_manifest.py::test_one_changed_byte_is_refused` and
  `::test_an_expired_manifest_is_reported_and_blocks_nothing`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-03 — iPad as the station's screen: the lan zone (pairing, the PC keeps the upkeep)
**Conditional (owner Q7, 2026-12-15):** after the pilot, only if a school asks for iPad screens; the WSL removal
(C7-06) no longer waits for it.
- **Summary.** Bind the lan listener only under the policy, as our own exclusive socket
  (`listen_exclusive`); port `pi_agent/pi_auth.py`'s sessions, ticket redeem and rate limits into
  `native/engine/edubotics_station/robot_login.py` WITHOUT claim and setup code; apply Appendix 4 B2's
  lan rules and B4's routes. What owner R12 decided on F-30 (it amends PLAN §2.3's "any role, without
  a teacher claim step" and replaces Q-C7):
  1. **Pairing.** Nothing tied a session to the room: any EduBotics account on the school network
     could have started the environment, moved the arm beside other people and watched the classroom
     cameras. Now an iPad must first open the URL of the QR code shown in the PC's own window: it
     carries a 128-bit pairing secret that the station mints at every app start and on „Neuen
     iPad-Code erzeugen" (which also revokes every lan session). `GET /pair/<secret>` sets a pairing
     cookie; `POST /auth/session` needs it next to the cloud ticket (401 `pair_required` with the
     German sentence as `message`, which `piAuth.js` shows as it is — no React change).
  2. **A session belongs to the address it was created from.** The robot-session cookie is not
     isolated by port, so Safari would send it to any other port of the PC an iPad is lured to. The
     station refuses a session presented from another client address (401, the page logs in again),
     which makes a cookie caught on another port worthless: the catcher would present it from the
     PC's own address. (This is the "more than the cookie" of F-30, without the per-tab secret the
     review proposed — a header cannot ride an `<img>` or a WebSocket request, so that would have
     meant editing `rosConnectionManager.js`, the three stream components and the Daten URL
     builders.)
  3. **Maintenance and both updates only at the PC.** Factory reset, scene-camera profile, wrist
     camera, robot type, the app update and the firmware update answer 403 `local_only`
     (`MAINTENANCE_AT_PC_DE`) on a lan session, for every role; the lan zone answers
     `update_available: false`, so an iPad never shows the update gate and can never restart the PC
     user's app. No teacher or admin ever has to type a cloud login on the plain-HTTP origin.
  4. **The firewall rule is scoped and removed.** The per-machine installer's task writes `LanMode =
     1` and ONE inbound rule: the station's program path, TCP, `LAN_PORT`, the Domain and Private
     profiles, the remote address `LocalSubnet`; uninstall removes it with the policy key. Revision 7: the rule names
     a STATION-ONLY executable at a path that does not change with the version (`{app}\station\edubotics-station.exe`,
     a launcher stub), because a versioned path would name an executable that is not running after the launcher
     rolls back to `app-<previous>`, and the shared `python.exe` is also what the student sandbox runs. A rule is
     active only while its profile is (Microsoft's `New-NetFirewallRule`): the IT sheet states that the PC's network
     must be classified Domain or Private (`Get-NetConnectionProfile`) — on Public the lan zone is unreachable — and
     that iPads on a separate Wi-Fi VLAN need IT's own rule (`LocalSubnet` stays the shipped scope, owner R12).
  Also: `/status.lan_mode`, `GET /api/system/lan/qr.svg` and `POST /api/system/lan/pairing/rotate`
  (both the PC's own window only); the German IT sheet `docs/NATIVE-IT-NETZWERK.md`; the iPad
  checklist (research/04 §5.2) run against the station and recorded in
  `docs/NATIVE-IPAD-CHECKLIST.md`.
- **dependsOn** C7-01 · **externalGates** `IPAD` (an iPad 9 and a USB-C iPad), `SCHOOL-LAN`, `OWNER-POLICY`
- **layers** native-engine, native-packaging, docs, 6
- **files.may** `native/engine/edubotics_station/robot_login.py`, `pairing.py`, `front.py`, `zones.py`,
  `system_api.py`, `texts_de.py`, `logging_redact.py` (the `/pair/` rule),
  `native/packaging/installer/EduBotics.iss` (the task, the rule, its removal), the engine lock (one
  pure-Python QR package, hashed — `segno` has a `py3-none-any` wheel, P35),
  `native/tests/test_robot_login.py`, `test_robot_login_lockstep.py`, `test_front_lan_zone.py`,
  `test_pairing.py`, `docs/NATIVE-IT-NETZWERK.md`, `docs/NATIVE-IPAD-CHECKLIST.md`,
  `MGR/src/pages/SystemPage.js` (RC-6's iPad card and the frozen maintenance controls on a lan page)
  and its test
- **files.mustNot** `RAS/pi_agent/**`, `MGR/src/features/piAuth/**`, `MGR/src/utils/rosConnectionManager.js`,
  `RAS/cloud_training_api/**`
- **testCommands** T-NATIVE (the four files), T-REACT
- **acceptance** (1) Without the policy the port is closed. (2) With it: no session → 401
  `login_required` on every protected path, an unknown path included; no answer carries the code
  `unclaimed`; a ticket the cloud accepts sets the cookie with the Pi's TTL rule; a refused ticket is
  `ticket_rejected`; the cloud unreachable is 503 `cloud_unreachable`. (3) The host cookie is
  worthless on the lan listener and the robot-session cookie on the local one. (4)
  **`test_pairing.py`**: `/auth/session` with a valid ticket and NO pairing cookie → 401
  `pair_required`; `GET /pair/<wrong>` → 403 and no cookie; `GET /pair/<secret>` → the cookie and a
  303; after `pairing/rotate` the old cookie is refused and every lan session is gone; the secret is
  in no log line; ten wrong secrets from one address are rate-limited. (5)
  **`test_front_lan_zone.py::test_a_session_is_refused_from_another_address`**: a session created
  from address A answers 401 from address B on `/api/system/status`, at the `/rosbridge` upgrade and
  on `/video/stream`. (6) **Every maintenance route, `POST /update` and `POST /firmware/update` answer
  403 `local_only` with `MAINTENANCE_AT_PC_DE` for a student's, a teacher's and an admin's lan
  session**; `GET /update/check` answers `update_available: false` on the lan listener whatever the
  cloud says; the same routes work in the local zone. (7) `/auth/claim` and `/auth/setup-code` do not
  exist. (8) A PC window and an iPad session both receive the same `/task/status` stream; the second
  token push shows the SPA's existing take-over state. (9) Cookie name, TTLs and caps equal
  `pi_auth.py`'s while that file exists (lockstep test). (10) The lan listener is exclusive
  (`listen_exclusive`), and a second station of another account that cannot bind `LAN_PORT` reports
  `lan_mode: {enabled: true, url: null}` with a German reason instead of failing; revision 10 (Appendix 4 B2 hands it
  here): the Windows leg measures, with the lan listener `0.0.0.0:LAN_PORT` held exclusively, whether another
  account can bind `127.0.0.1:LAN_PORT` (with and without `SO_EXCLUSIVEADDRUSE`) and whether such a listener
  receives requests sent to `127.0.0.1:LAN_PORT`; a bind that succeeds AND receives requests is a finding for the
  owner before the lan zone ships (the loopback peer on the lan listener is already an ordinary lan client, B2). (11) The installer
  script's rule has exactly the five scopes above and the uninstall section removes it
  (`test_packaging_shape.py`). (12) The IT sheet states: the port; plain HTTP and its residuals as
  they are (an attacker on that network can read and change what an iPad sends and receives, a cloud
  login typed there included; a photographed code can be passed on until it is rotated); that Wi-Fi
  client isolation or a VLAN between the iPads and the PC breaks the feature; a DHCP reservation for
  the PC (the address is in the page's origin: a new address means a new login and lost local
  drafts); the egress hosts; the Media Feature Pack on N editions; the pilot's Smart App Control rule — off;
  switching it on stops EduBotics until a signed release exists (owner OQ-C2, revision 7, owner answers 2026-12-06) —
  and its AppLocker rule. (13) The checklist document lists every defect with the screen width; none is fixed
  here (O2). It has, beside research/04's rows: a copy button on the HTTP origin (`navigator.clipboard`
  is undefined there — guarded since C4-02), the camera stream after 30 minutes and after a tab
  switch, the WebSocket after the iPad slept, the login after seven days without use (Safari's
  Intelligent Tracking Prevention, ITP, clears script-writable storage then — PLAUSIBLE, WebKit), the wording of `piAuth.js`'s two texts that
  say „Pi", and (revision 8) lock the iPad 2 minutes mid-session: the camera tiles show frames again without a reload
  (as rosbridge, K30). (14) `SCHOOL-LAN`, on the school's network: from a device in ANOTHER subnet or VLAN the
  lan port does not answer (the firewall rule's `LocalSubnet` scope) while an iPad in the PC's subnet
  pairs and works; both observations are rows of the checklist document.
- **Failing tests** `native/tests/test_front_lan_zone.py::test_the_listener_exists_only_under_the_policy`
  and `native/tests/test_pairing.py::test_a_ticket_without_pairing_is_refused`.
- **risk** high · **lenses** correctness, delivery, regression

## C7-04 — The cloud-host build for iPad Safari (RC-12)
**Conditional (owner Q7, 2026-12-15):** with C7-03, after the pilot, only if a school asks for iPad screens.
- **Summary.** A third build mode `REACT_APP_MODE=cloud`: the student app with the cloud pages only,
  no Pi detection, no rosbridge. `MGR/Dockerfile.cloud`, `nginx.cloud.conf.template` (the teacher
  web's headers and CSP generator), the CI job `cloud-host-build-validate`, and
  `railway-deploy-cloud-host.yml` (W3's shape, `environment: production`), whose deploy job runs only
  when the repository variable `CLOUD_HOST_SERVICE` is set.
- **dependsOn** C4-08b · **externalGates** `OWNER-CI-EDIT`, `OWNER-RAILWAY-SERVICE` (owner Q-C9: a NEW
  Railway service that the owner creates; no package and no workflow of this spec creates it), `IPAD`
- **layers** 6, CI/CD
- **files.may** RC-12's files, `MGR/Dockerfile.cloud`, `MGR/nginx.cloud.conf.template`,
  `.github/workflows/ci.yml` (the job), `.github/workflows/railway-deploy-cloud-host.yml`,
  `RAS/tests/test_pi_cloud_cors_lockstep.py`, `RAS/tests/test_deploy_approval_gate.py`
- **files.mustNot** `MGR/Dockerfile.web`, `nginx.web.*`, `WebApp.js`, `RAS/cloud_training_api/**`
- **testCommands** T-REACT, T-ESLINT, T-DEPSFREE (the two tests), `docker build -f MGR/Dockerfile.cloud` with placeholders + `nginx -t`
- **acceptance** On a public host the build is not a Pi, shows no hardware tab, opens no WebSocket and
  never calls `/api/system`; a student logs in and reaches Startseite, Training and „Meine Modelle";
  every cloud call it makes is on `_ANY_ORIGIN_BEARER_ROUTES`; „Meine Modelle" shows no banner about
  starting a robot environment (removed with RC-11 in C4-02 — on this host it would never go away);
  the `web` and `student` builds' snapshots are unchanged.
- **Failing test** `MGR/src/__tests__/cloudHostMode.test.js::on a public host the cloud build is not a Pi`.
  CONFIRMED red today: `isPi = marker || !isLoopbackPage()`.
- **risk** medium · **lenses** correctness, delivery, regression

## C7-05 — The old product is still on this PC: the upload-first notice (owner Q-C3: no data import)
- **Summary.** There is NO import from the WSL product: no dataset, no calibration and no setting is
  copied (owner, 2026-11-25). A school uploads its datasets to Hugging Face from the old product
  before it removes it, and runs the arm check once more in the native app. This package only makes
  sure the school is TOLD, where it will look.
  `native/engine/edubotics_station/legacy_product.py::detect(read_registry, path_exists)` is pure and
  read-only, and it starts NO process — in particular never `wsl.exe` (on a PC without WSL its stub
  can offer to install WSL, PLAUSIBLE from Windows 11's behaviour and not probed; with WSL it can
  boot the VM). Three signals, each "found / not found / unreadable":
  (1) the WSL product's uninstall entry
  `HKLM\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{B7E3F2A1-8C4D-4E5F-9A6B-1D2E3F4A5B6C}_is1`,
  in the 64-bit and the 32-bit view (the WSL product installs in 32-bit mode: expected in the 32-bit view, revision
  7);
  (2) a subkey of `HKCU\Software\Microsoft\Windows\CurrentVersion\Lxss` whose `DistributionName` is
  `EduBotics` (this account owns a distro);
  (3) the file `%LOCALAPPDATA%\EduBotics\.env` (this account used the old GUI).
  Answer: `present` when any signal is found; `absent` only when all three were readable and not
  found; `unknown` otherwise — an unreadable registry is never reported as "no old product" (the
  three-answer rule of today's `distro_registration`, without the listing).
  `GET /api/system/status` gains the additive key `legacy_product: {"state": …, "acknowledged":
  bool}`; `POST /api/system/legacy-product/ack` (any session) stores `legacy_notice_ack: true` in
  `settings.json`. RC-6 gains ONE card, shown while `state` is not `absent` and not acknowledged:
  title `LEGACY_PRODUCT_TITLE_DE` „Frühere EduBotics-Version auf diesem PC"; body
  `LEGACY_PRODUCT_FOUND_DE` „Auf diesem PC ist noch die frühere EduBotics-Version eingerichtet. Die
  neue App übernimmt von dort keine Datensätze und keine Kalibrierung. Lade deine Datensätze in der
  früheren Version im Tab „Daten" zu Hugging Face hoch, bevor du sie deinstallierst. Den Arm-Check
  machst du in der neuen App einmal neu."; for `unknown` `LEGACY_PRODUCT_MAYBE_DE`, the same text
  opening with „Falls auf diesem PC noch die frühere EduBotics-Version genutzt wurde:"; the button
  „Verstanden". Write the German switch guide `docs/NATIVE-UMSTIEG.md`: upload first; install; the
  arm check again; then uninstall the old product (its uninstaller asks before it deletes its disk) — revision 7:
  „Jedes Windows-Konto, das EduBotics genutzt hat, lädt seine Datensätze hoch, BEVOR die frühere Version deinstalliert
  wird — danach sind die Daten anderer Konten nicht mehr erreichbar." (since 2.41.5 the old uninstaller's consent
  covers only the uninstalling account's disk — `ConfirmDistroWipe`: „Die EduBotics-Umgebungen anderer Windows-Konten
  bleiben unverändert" — and the other accounts keep their disk with no old app left to upload from). When signal
  (1) is absent and (2) or (3) is present, the card shows `LEGACY_PRODUCT_DATA_ONLY_DE` („Auf diesem PC liegen noch
  Daten der früheren EduBotics-Version für dieses Konto. Die frühere Version ist nicht mehr installiert; ohne sie
  können diese Datensätze nicht mehr hochgeladen werden.") instead.
  **As built, 2026-12-27.** The states are as above; the sentences are not, because three of them were not true or left out what a
  school needs. (a) An uninstall leaves signal (3)'s file behind, so after the RIGHT way (uploaded, uninstalled with „Ja") the
  card would have said that data is still here and lost: signal (3) alone now has a sentence of its own, `LEGACY_PRODUCT_GONE_DE`,
  and `LEGACY_PRODUCT_DATA_ONLY_DE` belongs to signal (2) (see (g) for their names now). (b) That sentence said that such datasets can no longer be uploaded: the
  uninstaller itself promises that they are there again after a new installation, and so does the card now. (c) The new app knows
  no OMX, and the OMX is what most schools have: each sentence says that it needs the earlier version. (d) Whenever Windows does
  not answer for one signal and the program was not found, the text is `LEGACY_PRODUCT_MAYBE_DE`. (e) `legacy_product` has a third
  key, `message`, the sentences of the card; its title is the page's own, „Frühere EduBotics-Version", which is true in all four
  cases. (f) The route is LOCAL and the card is for `zone === 'local'` (Appendix 4 B4, revision 7), not „any session".
  (g) `legacy_notice_ack` is a list of the notices that were read, not one `true` for all four (the check of 2026-12-27): „is still
  installed", clicked away in the first week, silenced „not installed any more, and data is left here", the one that says how
  recordings come back. The four texts are `texts_de.LEGACY_PRODUCT_DE`, by the names `found`, `maybe`, `data only`, `gone`.
  (h) „Its uninstaller asks before it deletes its disk" above is not so: Inno Setup judges the `Check:` of an `[UninstallRun]` entry
  while it INSTALLS, so up to 2.41.17 the question comes then, and an uninstall after a „Ja" deletes without one, on a PC first installed with
  2.6.1 or older even after a „Nein". The guide has the earlier version updated to 2.41.18 first.
- **dependsOn** C7-01 (the native installer's own identity and data root exist, so the detector can
  never mistake the native app for the old product) · **externalGates** `SCHOOL-PC` (one PC with the
  WSL product installed: the card appears; one without: it does not)
- **layers** native-engine, 6, docs
- **files.may** `native/engine/edubotics_station/legacy_product.py`, `system_api.py`, `settings.py`,
  `texts_de.py`, `MGR/src/pages/SystemPage.js` (the card) and its test,
  `native/tests/test_legacy_product.py`, `native/tests/test_no_wsl_invocation.py`,
  `native/tests/fixtures/system_api_contract.json` and `native/tests/system_contract_intentional.py`
  (the additive key), `docs/NATIVE-UMSTIEG.md`
- **files.mustNot** `RAS/gui/**`, `RAS/installer/**`, `RAS/cloud_training_api/**`; any code that reads
  a dataset, a volume or a file inside a WSL distro
- **testCommands** T-NATIVE (`tests/test_legacy_product.py tests/test_no_wsl_invocation.py tests/test_system_api_contract.py tests/test_texts_de.py`),
  T-REACT, T-ESLINT
- **acceptance** (1) The table of the three signals' states (27 rows) answers `present` / `absent` /
  `unknown` as defined; the native app's own uninstall entry and its own data root never count.
  (2) `test_no_wsl_invocation.py` (AST and text over `native/engine`, `native/host`, `native/capture`,
  `native/sandbox`, `native/packaging`): no `wsl.exe`, no `--unregister`, no `--export`, no
  `--import`, no subprocess whose program is `wsl`; no registry open with a write mask on a key
  under `Lxss`; no file operation on a path under `%LOCALAPPDATA%\EduBotics\`, `%ProgramData%\EduBotics\`
  or `{autopf}\EduBotics\` other than the one existence check of signal (3). (3) The card is absent
  for `absent`, shown for `present` and `unknown`, gone after „Verstanden" and still gone after a
  restart; on a Pi (`host_kind: pi`, no such key) the System page is unchanged (snapshot). (4) Both
  sentences pass `test_texts_de.py`; neither promises that anything is taken over. (5) The guide
  names every step in German with literal umlauts and says plainly what an OMX dataset is still
  good for: it stays on Hugging Face, and a model trained on it cannot run on a V1 (C5-07).
- **Failing test** `native/tests/test_legacy_product.py::test_an_unreadable_registry_is_never_reported_as_absent`.
- **Decided here** (the conductor left it to this spec): the old product IS detected, by reading
  only; the notice is on the System page and in the guide; there is no installer page (trigger:
  pilot feedback). Spec B's spike S14 (WSL export) is dropped and nothing here waits for it.
- **risk** high (two layers: an additive station key and a React card; read-only) · **lenses** correctness, delivery, regression

## C7-06 — Remove the WSL stack from `main`
- **Summary.** First MOVE what the native app and spec B's tests use, then delete the rest. Every
  move is a WHOLE-FILE `git mv` with no content edit except the import and path lines named here:
  spec B's tests read these files by AST as the reference of the firmware's guards (SPEC-B §8.8),
  so nothing is extracted from, or deleted inside, a moved file in this package.
  - `RAS/docker/open_manipulator/feetech_arm_node.py`, `feetech_bus.py`, `feetech_geometry.py` and
    `activation_agent.py` → `native/engine/edubotics_robot/arm_bridge/v1_driver/` (file names kept;
    the ROS node class stays in `feetech_arm_node.py` as the reference and is never instantiated —
    an AST test says so);
  - the ONE `scene_split.py` → `native/capture/edubotics_capture/scene_split.py` (its twin and the twin
    lockstep test go together);
  - `camera_ingest_node.py` → `native/engine/edubotics_robot/camera_ingest_base.py`;
  - `RUN/` → `native/sandbox/edubotics_sandbox/runner/`;
  - `RAS/gui/app/camera_bridge.py`, `capture_clock.py` (2.41.6; `camera_bridge.py` imports it — revision 7),
    `win_camera.py` and the camera constants → `native/capture/edubotics_capture/`; `phone_camera.py` and
    `test_phone_camera.py` retire with the WSL GUI (the phone camera is retired, Appendix 3).
  **The `scene_split` importers (revision 7, CONFIRMED).** `feetech_arm_node.py` and `camera_ingest_node.py` do
  `sys.path.insert(0, dirname(__file__))` then `import scene_split`; once `scene_split.py` lives in
  `native/capture/edubotics_capture/` and the driver and the ingest base elsewhere, both would fail to import (and
  `NativeCameraIngest(CameraIngestNode)` is a runtime subclass, Appendix 2 T4). So the engine-side importers load
  the ONE moved file by its path (those two `sys.path`/`import` lines are among the listed import edits), and
  `edubotics_capture/__init__.py` stays empty with a test that importing `scene_split` in the ENGINE site loads no
  `cv2` (its module top is stdlib-only, CONFIRMED).
  **Path readers carried in the same commit (SPEC-B §8.8).** `native/protocol/reference_paths.py` —
  spec B's ONE constant module and the only file of spec B this package edits: `DRIVER_NODE`,
  `DRIVER_BUS`, `DRIVER_GEOMETRY` get the new paths (`PROVISION_TOOL` and `CAPTURE_TIMELINE` do not
  move). `tools/feetech_provision.py`: its own `sys.path.insert(… / 'robotis_ai_setup' / 'docker' /
  'open_manipulator')` (CONFIRMED, lines 81–82). `_DOCKER` in `RAS/tests/test_feetech_bus.py` and
  `RAS/tests/test_activation_agent.py` (CONFIRMED). Every other surviving test that reads the
  directory by path (CONFIRMED by grep): `test_feetech_geometry.py`, `test_feetech_tower_check.py`,
  `test_tower_state_topic.py`, `test_retired_robot_types.py`, `test_scene_fixture_lockstep.py`,
  `test_scene_profile_value_table.py`, `test_scene_provenance_lockstep.py`, `test_record_rule_lockstep.py`
  (2.41.6: its `SPLIT_TWINS` reads both `scene_split` twins), `test_camera_ingest_d21.py`,
  `test_camera_ingest_studio.py`, the roots of `test_no_icon_glyphs.py`, `SRV/test/test_feetech_goal_edge_ceiling.py`,
  `SRV/test/test_studio_camera.py` (revision 7: `test_robot_key_file_lockstep.py` is a false positive — it names the
  compose SERVICE `open_manipulator`), and `test_streamed_pictures_reliable.py` (2.41.7: its `_ROOTS` become the
  server package and `native/engine/edubotics_robot/`, its `_MIN_IMAGE_PUBLISHERS` re-counted on the moved tree;
  revision 8). Tests of deleted things, named: `test_arm_dockerfile_copy_sources.py`,
  `test_entrypoint_scene_slot.py`, `test_scene_camera_node.py`, `test_scene_camera_profile_compose.py`,
  `test_scene_split_twin_lockstep.py`. **Readers of the moved `RAS/gui/app` files (revision 7; none was named
  before):** `test_camera_bridge.py`, `test_camera_bridge_d21.py`, `test_capture_clock.py`, `test_win_camera.py`,
  `test_scene_capture_worker.py`, `test_scene_capture_owner_guard.py`, `test_record_rule_lockstep.py`,
  `SRV/test/test_scene_isolation_guards.py`, `SRV/test/test_studio_camera.py`. And C's own: `native/engine/edubotics_sources.py`,
  `native/tests/tools/make_rail_fixture.py`, `native/packaging/build.ps1`'s stage list. The parts of
  `test_activation_agent.py` that test the entrypoint, the leader launch and the Dockerfile retire
  with those files and are named.
  **Deletes.** `open_manipulator/`, the rest of `RAS/docker/`, `RAS/gui/`, `RAS/installer/` (the licence
  assets move to `native/packaging/assets/`), `RAS/wsl_rootfs/`, `SRV/Dockerfile.*`, `SRV/launch/`,
  `MGR/Dockerfile`, `MGR/Dockerfile.opi`, `MGR/nginx.conf`, `MGR/nginx.opi.conf.template`,
  `docker-publish.yml`, `release-installer.yml`, the `ci.yml` jobs that validate only those files, the
  numpy-1.26.4 server step of `python-tests`, and the tests of deleted things.
  **`RAS/pi_agent/` is decided at the gate, not here** (Q-C12, deferred to `OWNER-GO-REMOVAL`): if the
  owner says delete, the directory and its tests go and `native/tests/test_robot_login_lockstep.py`
  is replaced in this commit by a recorded fixture of `pi_auth.py`'s constants; if he keeps it, the
  directory, its tests and their run in `python-tests` stay untouched and the lockstep test keeps
  reading `pi_auth.py`. **The fence that keeps 2.41.x clients working is NOT added here any more**: it
  is C4-00's (`RAS/tests/test_legacy_client_contract.py`, recorded from the `v2.41.9` tag — F-9; Q1-E), and
  it must be green before and after this package. Also here (F-10, owner R15): every Dependabot entry
  of a directory this package deletes from `main` leaves `.github/dependabot.yml` — the
  `target-branch: release/2.41` entries stay, they read the branch. And (F-32): the released images of
  the frozen fleet are never cleaned away (revision 7, CONFIRMED by reading the script: `tools/docker-hub-cleanup.sh`
  has three `PROD_REPOS` and deletes only tags matching `-dirty$` and junk repositories; it has a DELETE pattern, not
  a keep pattern, and no GHCR retention workflow exists): a test pins the script's delete pattern so no `X.Y.Z` tag
  can match, no workflow may delete GHCR versions of the eight repositories while `release/2.41` lives, and
  `docs/deploy/DEPLOY.md` says so.
- **Why these dependencies.** The update channel exists (C7-02); the iPad screen mode is in the first
  release by the owner's decision, and its lockstep with `pi_auth.py` must have been proven against
  the source before `pi_agent/` can be deleted (C7-03, F-4); the upload-first notice and the switch
  guide have shipped, so schools were told before anything is removed (C7-05); the trial protocol the
  gate `TRIAL-PASSED` is judged by exists (C5-10). The cloud-host build (C7-04) is independent of
  this package in both directions.
- **dependsOn** C5-10, C7-02, C7-05 (C7-03 conditional since owner Q7, 2026-12-15) · **externalGates** `TRIAL-PASSED`
  (the owner's judgement, C5-10), `OWNER-GO-REMOVAL` (the owner's go; it carries Q-C12 — delete
  `pi_agent/` from `main` or keep it; recommendation: delete, the Pi lives on `release/2.41`),
  `A-RELEASE-241-GREEN` (a 2.41.x tag on `release/2.41` builds without `main`), `OWNER-CI-EDIT`
- **layers** 1, 2, 3, 4, CI/CD, native-*
- **files.may** the trees named above, `native/protocol/reference_paths.py` (the three constants only),
  `tools/feetech_provision.py` (the one `sys.path` line), `native/engine/edubotics_sources.py`,
  `native/tests/tools/make_rail_fixture.py` (its path constant), `native/packaging/build.ps1`,
  `.github/workflows/ci.yml`, `.github/scripts/**` for the deleted jobs, `.github/dependabot.yml` (the
  deleted directories' entries), `tools/docker-hub-cleanup.sh` (the keep rule for released `2.41.x`
  tags only), `tools/modal-cleanup.sh` (untouched), `docs/deploy/DEPLOY.md` (the retention paragraph),
  `RAS/tests/**`, `SRV/test/**` only for path changes
- **files.mustNot** `RAS/cloud_training_api/**`, `RAS/supabase/**`, `RAS/modal_*/**`,
  `RAS/runpod_training/**`, W1/W2/W3/W6 workflows, `PKG/workflow/scene_fixture.py`, any OMX code inside
  `PKG` (C7-07), `MGR/Dockerfile.web`, every other file of `native/protocol/**`, `native/armlink/**`,
  `native/firmware/**`; the CONTENT of a moved file beyond its import and path lines
- **testCommands** every T-* command; `python native/tests/tools/make_rail_fixture.py --check`;
  `python tools/feetech_provision.py --help`
- **acceptance** (1) C4-00's `test_legacy_client_contract.py` (request and response shapes of every
  cloud route a 2.41.x GUI, Pi agent and React build uses, the recorded Cloud-Inferenz exchange, the
  2.41.x page's Supabase columns) passes before and after, with its fixtures untouched; no
  Dependabot entry names a directory that no longer exists on `main`; the cleanup script's dry run
  over a list that holds `2.41.6`, `2.41.6-dirty` and `latest` keeps the first and the third (the script deletes
  `*-dirty` only; revision 7). (1b) The same search for `gui/app` / `'gui', 'app'` over kept code finds only files this
  package deletes; the search for `docker/open_manipulator` finds no hit outside `docs/` (and, if Q-C12 keeps
  `pi_agent/`, its docstrings — `pi_agent/identify_arm.py` names the old path). (2) Every moved file's tests pass from the new path; the twin lockstep tests are removed
  WITH the twins and named. (3) The commit message lists every deleted test file with "retired with
  <thing>" or its replacement; the count of tests in kept areas (server, cloud, React, native) does
  not fall. (4) `native-build` is the only build on `main` and `app_source_parity.py` passes. (5) No
  commit of this package is applied to `release/2.41`. (6) `git diff -M --stat` shows every moved
  file as a rename; its content diff is only the listed import and path lines. (7) A search for
  `docker/open_manipulator` and for the `os.path.join` spelling `'docker', 'open_manipulator'` over
  `*.py`, `*.sh`, `*.yml`, `*.ps1` finds nothing outside `docs/`. (8) Spec B's
  `test_native_reference_paths.py` and every `test_native_*.py` pass; `tools/feetech_provision.py
  --help` runs (its `feetech_bus` import resolves from the new directory); the rail fixture's
  `--check` passes. (9) No module under `native/` instantiates `FeetechArmNode` or calls the moved
  driver's `main()`.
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
- **files.may** (revision 7: `PKG/workflow/autocal/chain.py` imports `ik_solver` at module top —
  `BASE_AXIS_X = {'omx': float(_omx.IKSolver().base_axis_x), …}` at import — so deleting `ik_solver.py` without it
  breaks the V1 arm check, `arm_model` and the tower guard's calibration path; CONFIRMED)
  `PKG/workflow/autocal/chain.py` (drop the `omx` key; the V1 chain untouched; the `test_autocal_*` V1 results
  unchanged), `PKG/workflow/arm_model.py`, `PKG/workflow/home_planner.py` (the OMX point-model rung),
  `PKG/physical_ai_server.py` (`_build_ik_solver`'s and the other OMX-only branches), `SRV/test/**` (OMX-only tests,
  each named in the commit: today 43 server test files reference `ik_solver`/`IKSolver(`, 62 an OMX profile id),
  `PKG/robot_profiles.py`, `SRV/config/omx_f_config.yaml`, `PKG/workflow/ik_solver.py`,
  `PKG/daten/http_server.py`, `PKG/daten/library.py` (the two defaults),
  `object_catalog.py`, `path_guard.py` (the fallbacks only), `PKG/safety/**`, `MGR/public/omx-urdf/**`,
  `MGR/public/robots/*omx*`, `MGR/src/components/icons/robotAssets.js`, `UrdfTwin.jsx` (`URDF_ASSETS`),
  their tests, `RAS/tests/test_retired_robot_types.py`
- **files.mustNot** `PKG/workflow/scene_fixture.py`, `arm_cells.py`, `RAS/cloud_training_api/**`,
  `MGR/src/WebApp.js` and everything the `web` build alone renders
- **testCommands** T-SERVER, T-DEPSFREE, T-REACT, T-ESLINT, T-CLOUD
- **acceptance** One profile; `python -c 'import physical_ai_server.workflow.autocal.chain'` works with
  `ik_solver.py` absent (revision 7); `EDUBOTICS_ROBOT_TYPE` absent or `omx_full` → `v1_studio` with the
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
  glue, simulator glue, workflow glue, boot). The tests that load node methods by path (count measured by the
  package's own scan; revision 7: „41" could not be reproduced — a mentions-the-file-and-uses-`ast` heuristic finds
  56 today, 54 at `c34c142e`) move to one
  helper, `SRV/test/_node_source.py::function_def(name)`, which finds a method across the new files.
- **dependsOn** C7-09 · **externalGates** —
- **layers** 5, 8, 9
- **files.may** `PKG/physical_ai_server.py`, `PKG/node/**` (new), `SRV/test/**`, `RAS/tests/**` (the loaders only),
  `native/tests/tools/make_rail_fixture.py` (its loader of node methods only; `--check` must still pass)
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
  `release/2.41` still carries, the licence review as a condition of non-pilot distribution, the
  trial bar being the owner's judgement); fold `docs/NATIVE-ARCHITECTURE.md` into CLAUDE.md and keep
  it as the long form; cite `SPEC-DECISIONS.md`'s answers where a rule rests on one (Q-C3: no data
  import; Q-C4 and R11: the two update keys; Q-C6: no activation rollback; R6: a V1 without a leader;
  R7: the end with a dead robot tier; R8: kit state per PC; R9: the rest pose outside the contract
  hash, below the contract block since OQ-C6; R10: the unsigned pilot's preconditions and its interpreter, as amended
  by OQ-C1 and OQ-C2 (one base; Smart App Control off); R12: pairing and maintenance at the PC only, which replaced
  Q-C7; R14: no rosbridge call time limit; revision 7 adds: R13 (the proof in CI), R15 (Dependabot across two
  branches), R16 (the runaway rule), R17 (one calibration folder per account), R18 (every latch ends a cloud run),
  Q-C13 (the cloud-only mode, until C7-01), MD1 (row interpolation), MD5–MD7 (Acceleration 254, the tracker, stops per
  source — each as decided when C7-11 runs), MD9 (the executor stamp), MD14 (X7), revision 10's N2 (the handover
  bound by register, the still leader), N3 (Rule §5 amended: the newer native recorder behind the fence), N4 (one rail
  message per move, the path stop), N7 (O10: programs in the collision scope after X11) and F9 (inference driven as
  recording was), and 2.41.6's dataset D3 / D4 / D9
  (the record rule), plus the owner's answers of 2026-12-06 to OQ-C1 … OQ-C7 and IDEA-C1 (main file §12.3), among them
  the kit-wide skip (OQ-C4).
- **dependsOn** C7-10 · **externalGates** —
- **layers** docs
- **files.may** `CLAUDE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md`, `docs/NATIVE-*.md`, `docs/deploy/*.md`
- **files.mustNot** everything else
- **testCommands** `python .github/scripts/german_detail_lint.py`, T-DEPSFREE (`-p "test_no_icon_glyphs.py"`)
- **acceptance** No sentence of CLAUDE.md names a file that does not exist on `main` (a script greps
  every backticked path); the "Common commands" counts are re-measured on the day and say on which
  interpreter; the ask-first list carries the new items of Appendix 3 C5.
- **risk** medium (it restates safety rules) · **lenses** correctness, regression
