import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ---------- C4-09 default/alternative ----------
d.rep("""- **Default / alternative.** Default: spec B's client is SPEC-B §8.3 and §8.9–§8.10 as settled on
  2026-11-25. If a method changes before B18, only `link_adapter.py` changes; `link_iface.py` is
  this package's. Nothing of this package waits for an answer of spec B any more (M18 and M19 are
  settled, main file §12.2).""",
"""- **Default / alternative.** Default: spec B's client is SPEC-B §8.2–§8.11 as its revision 4 states
  them (the seam terms of `scratch/fold-seam.md`, FINAL, 2026-11-28). If a method changes before B18,
  only `link_adapter.py` changes; `link_iface.py` is this package's. Nothing of this package waits
  for an answer of spec B (main file §12.2).""")

# ---------- C4-13 ----------
d.rep("""  dated narrative in `docs/CLAUDE-CHANGELOG.md`, and in `docs/KNOWN-ISSUES.md` the open gates
  (`RIG-V1-HAT`, `SCHOOL-PC`, the Windows budget of the tower guard, S11's bar).
- **dependsOn** C4-12 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/NATIVE-ARCHITECTURE.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md` · **files.mustNot** everything else""",
"""  dated narrative in `docs/CLAUDE-CHANGELOG.md`, and in `docs/KNOWN-ISSUES.md` the open gates
  (`RIG-V1-HAT`, `SCHOOL-PC`, the Windows budget of the tower guard, S11's bar). New in revision 4:
  **`docs/NATIVE-SCHOOL-PC.md`, the ONE record sheet of the gate `SCHOOL-PC`** — per PC: Windows
  edition (N or not), the Smart App Control state and the application-control state (owner R10:
  recorded BEFORE the install), WebView2, the window and `--selftest` on a clean image without the
  VC++ redistributable, the tower camera on the capture site's OpenCV, the tick jitter with the window
  minimised and on battery, a dataset swap under the school's own scanner, the sandbox self-test, and
  **the heartbeat soak**: the number of `link_lost` latches during a 45-minute lesson script, against
  a bar the OWNER writes into the sheet before the run (F-32; no number is set by this spec). Later
  packages add their rows to it.
- **dependsOn** C4-12 · **externalGates** —
- **layers** docs · **files.may** `CLAUDE.md`, `docs/NATIVE-ARCHITECTURE.md`, `docs/NATIVE-SCHOOL-PC.md`, `docs/CLAUDE-CHANGELOG.md`, `docs/KNOWN-ISSUES.md` · **files.mustNot** everything else""")

# ---------- C5-01 ----------
d.rep("""- **Summary.** `_V1_STUDIO`: `recordable`, `editable`, `trainable`, `inferable`, `has_leader` true,
  `follower_only` false, `display_name_de` „V1", a `help_de` without „Nur für Roboter Studio";
  `camera_roles=('scene','gripper')`.""",
"""- **Summary.** `_V1_STUDIO`: `recordable`, `editable`, `trainable`, `inferable`, `has_leader` true,
  `follower_only` false, `display_name_de` „V1", a `help_de` without „Nur für Roboter Studio";
  `camera_roles=('scene','gripper')`. **These are the PROFILE's flags: the V1 family can have a
  leader. Whether THIS kit has one is the arm link's verdict** (owner R6; C4-09, C5-02) — a kit
  without a leader starts, activates, runs programs and Cloud-Inferenz, and is refused only where a
  leader is needed.""")
d.rep("""  `init_ros_params` drops the `gripper` camera when `EDUBOTICS_WRIST_CAMERA != '1'`. START_RECORD is
  refused with `record_texts_de.TELEOP_OFF_START_DE` while teleop is off.""",
"""  `init_ros_params` drops the `gripper` camera when `EDUBOTICS_WRIST_CAMERA != '1'`. **The station's
  side of that setting (F-25):** `POST /api/system/wrist-camera {"enabled": bool}` (the PC's own window
  only; refused while the robot tier is up) stores `wrist_camera` in the kit state, and the station's
  `robot_profiles[].camera_roles` row is the profile's roles MINUS `gripper` while the setting is off —
  so the System page never offers a role the robot tier will not subscribe (RC-6's checkbox).
  START_RECORD is refused with `record_texts_de.TELEOP_OFF_START_DE` while teleop is off, and with
  `record_texts_de.LEADER_MISSING_START_DE` („Zum Aufnehmen brauchst du einen Leader-Arm. An diesem
  Roboter ist keiner angeschlossen.") while the teleop state says the kit has no leader (owner R6).""")
d.rep("""  `RAS/gui/app/constants.py` and `RAS/pi_agent/constants.py` (the `v1_studio` rows, kept in lockstep),
  `MGR/src/components/Record/model/recordCopy.js` only if the sentence is shown from the page, the""",
"""  `RAS/gui/app/constants.py` and `RAS/pi_agent/constants.py` (the `v1_studio` rows, kept in lockstep),
  `native/engine/edubotics_station/system_api.py` (the `wrist-camera` route and the profile row),
  `kit_state.py`, `MGR/src/pages/SystemPage.js` (RC-6's „Handgelenk-Kamera" checkbox only),
  `native/tests/test_clock_jump.py` (the recorder's half),
  `MGR/src/components/Record/model/recordCopy.js` only if the sentence is shown from the page, the""")
d.rep("""(7) Teleop off → START answers `TELEOP_OFF_START_DE`; teleop turning off during a take
  ends the session by the existing source-stop rule naming the leader. (8) Two processes'
  `time.monotonic()` readings taken around one pipe round trip differ by less than the round trip,
  on every CI leg.""",
"""(7) Teleop off → START answers `TELEOP_OFF_START_DE`; a kit without a leader →
  `LEADER_MISSING_START_DE`; in both cases nothing is claimed and no dataset is created; teleop
  turning off during a take ends the session by the existing source-stop rule naming the leader. (8)
  Two processes' `time.monotonic()` readings taken around one pipe round trip differ by less than the
  round trip, on every CI leg. (9) `test_system_api_contract.py`: with `wrist_camera` off the station's
  profile row is `camera_roles: ["scene"]` and `POST /cameras/roles` refuses `gripper` in German; with
  it on, both roles; the route is refused from a lan session and while the robot tier is up. (10)
  `test_clock_jump.py` (this package's half): the monotonic clock jumps 60 s between two record ticks
  → the session ends like a stopped source (the saved episodes finalized, one German sentence), the
  sampler decides at most `MAX_SLOTS_PER_TICK` slots and gives the overdue ones up — no burst of
  frames, no burst of encoder work.""")

# ---------- C5-02 ----------
d.rep("""- **Summary.** The arm bridge publishes the latched `/edubotics/teleop_state`
  (`{"v":1,"teleop":bool,"reason":…,"seq":n}`), subscribed on the sensor node.""",
"""- **Summary.** The arm bridge publishes the latched `/edubotics/teleop_state`
  (`{"v":1,"teleop":bool,"leader":"ok"|"absent"|"lost","reason":…,"seq":n}`), subscribed on the sensor
  node. **A kit without a leader (owner R6, Rule §2; seam §8):** `teleop_prepare()` answers
  `leader_absent` at once — activation is then `home` only and ends `active` with teleop OFF (never
  `failed`); programs, jog, hand-guide and Cloud-Inferenz work as on any V1 with teleop off;
  `leader-enable` answers 409 with spec B's sentence for `leader_absent`; recording is refused
  (C5-01); a leader plugged in later (`leader_ok`) makes `leader-enable` available without a restart.""")
d.rep("""`leader-enable` is the student's action that runs sync + start. `on_teleop_state(LOST)` (the board's `teleop_lost` / `link_lost` latch) publishes one German notice;
  the bridge calls `clear_latch` only inside `leader-enable` or a new activate, never on its own.""",
"""`leader-enable` is the student's action that runs sync + start. `on_teleop_state(LOST, code)` — the
  board's `teleop_lost` / `link_lost` latch, a collision trip (`collision`, C5-03's flow) or the HAT's
  BOOT key (`stop_key`, owner R4) — publishes one German notice with the code's sentence;
  the bridge calls `clear_latch` only inside `leader-enable` or a new activate, never on its own.
  **The page side (RC-13, F-22):** `leader-enable` MOVES the follower (the sync glide) where today's
  click moves nothing, so `LeaderToggle.jsx` gets station wording that announces the glide with a
  countdown, drops the „Aktiviere den Roboter auf der Startseite …" toast and keys its overlay to the
  bridge's `busy` and the teleop state; **RC-15:** the Aufnahme page names a missing leader instead of
  telling the student to switch on a toggle that is hidden.""")
d.rep("""  `native/engine/edubotics_robot/texts_de.py`, `native/tests/test_teleop_gates.py`,
  `native/tests/test_sync_glide.py`, `native/tests/test_link_loss_flow.py`,
  `SRV/test/test_collision_workflow_gate_c1_high6.py`""",
"""  `native/engine/edubotics_robot/texts_de.py`, `native/tests/test_teleop_gates.py`,
  `native/tests/test_sync_glide.py`, `native/tests/test_link_loss_flow.py`,
  `SRV/test/test_collision_workflow_gate_c1_high6.py`, and exactly the React files of RC-13 and RC-15
  with their tests (`MGR/src/components/Workshop/LeaderToggle.jsx`,
  `MGR/src/components/Record/model/problems.js`, `recordCopy.js`)""")
d.rep("""  `_launch_workflow`; a test asserts their text is unchanged), `PKG/workflow/home_planner.py`,
  `PKG/workflow/fixture_guard.py`, `MGR/**`
- **testCommands** T-NATIVE (the three files), T-SERVER, T-REACT""",
"""  `_launch_workflow`; a test asserts their text is unchanged), `PKG/workflow/home_planner.py`,
  `PKG/workflow/fixture_guard.py`, every other file under `MGR/**`
- **testCommands** T-NATIVE (the three files), T-SERVER, T-REACT, T-ESLINT""")
d.rep("""  PREPARE of the same attempt; a `teleop_not_synced` answer ends the attempt with the code's sentence;
  teleop state `LOST` is never left except through `leader-enable` or a new activate.""",
"""  PREPARE of the same attempt; a `teleop_not_synced`, `teleop_prepare_stale` or `leader_out_of_range`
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
  `leaderMissing`; `followerOnly` with a leader → today's `leaderOff`.""")

# ---------- C5-03 ----------
d.rep("""only), `CollisionMonitorMixin` arms no detector and no `/collision_flag`; instead the arm bridge's
  collision event (spec B: the `COLLISION_HOLD` latch, the board already froze the source and relaxed
  in place) enters the EXISTING flow""",
"""only), `CollisionMonitorMixin` arms no detector and no `/collision_flag`; instead the arm bridge's
  collision event (spec B's names, seam §5: the event `collision`, code 110, and the latch
  `COLLISION`; the board already froze the source and relaxed in place, went to HOLD with no second
  latch, and the arm link reports `on_teleop_state(LOST, 'collision')`) enters the EXISTING flow""")
d.rep("""  `RESUME_TELEOP` runs C5-02's sync + start; `FORCE_RESUME_TELEOP` keeps its meaning. Joint names,
  the safe home and the tolerance come from the profile, never from the OMX constants.""",
"""  `RESUME_TELEOP` runs C5-02's sync + start; `FORCE_RESUME_TELEOP` keeps its meaning. Joint names,
  the safe home and the tolerance come from the profile, never from the OMX constants.
  **When the recovery glide is REFUSED (F-24).** On the V1 step 1 is planned through the
  floor-and-tower ladder (the OMX glide was unguarded), so an arm that stopped beside the tower can be
  refused. Then: `HOME_FOLLOWER` answers `success False` with the planner's own German sentence
  (`home_planner`'s `TowerRefusal` / `FloorRefusal` text), nothing moves, torque stays on, the latch
  stays, the stage stays `stopped` — the modal shows a refused call's `message` as its hint and, after
  the second refused attempt, offers „Trotzdem fortsetzen (Notentriegelung)" (both CONFIRMED in
  `CollisionModal.js`, which is NOT edited). `FORCE_RESUME_TELEOP` is unchanged in meaning: it clears
  the `collision` latch and resumes teleop from the follower's CURRENT pose — the student first brings
  the limp leader to the follower's pose (the modal's own instruction); within 0.30 rad on all six
  joints `teleop_on()` needs no glide, and the student drives the follower clear by teleop; farther
  away the sync glide is planned and, if refused too, answers its sentence and the modal stays.""")
d.rep("""(3) With
  O10 = "teleop and recording only" (the default this package builds): a board `collision_stop` event
  that arrives while a program, a manual drive or a cloud run owns the arm is treated as an arm fault""",
"""(3) With
  O10 = "teleop and recording only" (the default this package builds): a board `collision` event
  that arrives while a program, a manual drive or a cloud run owns the arm is treated as an arm fault""")
d.rep("""(4) Nothing here changes a
  sample (the trip discards).
- **Default / alternative.** Default scope: the board's compiled `{TELEOP}`. If the owner widens O10:
  the bridge sends `config_tighten('collision_scope_add', …)` at robot-tier start, the same event""",
"""(4) Nothing here changes a
  sample (the trip discards). (5) `test_board_collision_fsm.py::test_a_refused_recovery_glide_keeps_the_modal_and_force_resume_syncs_from_the_current_pose`
  (F-24): with a start pose the tower rung refuses, `HOME_FOLLOWER` answers the planner's sentence
  and the link sees no `traj`, no `torque_off` and no `clear_latch`; `FORCE_RESUME_TELEOP` with the
  leader within 0.30 rad sends `clear_latch({'collision'})` and `teleop_on()` and no `traj`; with the
  leader far and the sync glide refused it answers that sentence and clears nothing.
- **Default / alternative.** Default scope: the board's compiled `{TELEOP}`. If the owner widens O10:
  the bridge sends `config_tighten('collision_scope_add', …)` ONCE per `ArmLinkClient`, at robot-tier
  start — the arm link itself re-applies every CONFIG the client set after every board boot, before it
  forwards the next sample (seam §4), so the bridge does not send it again on `boot` —, the same event""")

# ---------- C5-04 (rewritten) ----------
d.replace_section('C5-04', r"""## C5-04 — The orderly end: glide to the rest pose, then torque off; and the end with a dead robot tier
- **Summary.**
  **The rest pose (owner R9, F-23).** Add `REST_POSE = {'v1': (…)}` as the LAST assignment of the
  fixture contract BLOCK in `scene_fixture.py` and add `CONTRACT_UNHASHED_NAMES = ('REST_POSE',)`
  directly below `CONTRACT_NAMES`, **which is not changed**: the block's text pin
  (`CONTRACT_BLOCK_SHA256`) changes once and is updated; `contract_hash()` — computed from
  `CONTRACT_NAMES` only — does NOT change (CONFIRMED by running it on an in-memory variant, P39). So
  every stored arm check stays valid, the 8-hex line on every printed sheet stays true, and nothing is
  re-exported: `export_scene_fixture.py` renders `contract_values()`, so `sceneFixture.json` is
  untouched, and the driver mirror in `feetech_geometry.py` gets nothing (no native path reads a rest
  pose there). A rest pose is a planner TARGET, not calibration geometry. Two existing tests encode
  "every assignment of the block is a contract name" and are rewritten here, not weakened:
  `test_contract_names_are_every_assignment_of_the_block_in_order` → the block's assignments in order
  equal `CONTRACT_NAMES + CONTRACT_UNHASHED_NAMES`; `test_the_module_carries_exactly_the_blocks_values`
  → the same union; a new `test_the_rest_pose_does_not_move_the_contract_hash` pins `contract_hash()`
  to today's value.
  **The healthy end.** `POST /environment/stop` and `POST /host/close` ask the robot tier for the
  orderly end (`orderly_end {force}` on the control channel): end what runs (recording finalized
  without upload, cloud bye, program stop), then, when the arm is torqued and activated, call C5-02's
  `run_guarded_glide(REST_POSE, …)` (the floor-checked ladder with the tower rung), verify arrival,
  torque off. When the plan is refused: answer 409 `rest_glide_refused` with the fall direction; the
  page shows the existing tower question and re-sends with `force: true`, which torques off without
  the glide. A limp arm is never glided.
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
  (the VALUE; that it sits outside the hash is decided, R9), `RIG-V1-HAT` (the glide, and R7's end on
  a real board: RG-H1's long-hold extension records how the V1 falls)
- **layers** 9 (fixture contract), native-engine, 6 (RC-6's two 409 branches, RC-8's)
- **files.may** `PKG/workflow/scene_fixture.py` (the block's last assignment, `CONTRACT_UNHASHED_NAMES`),
  `SRV/test/test_scene_fixture.py` (the block pin and the three tests named above),
  `native/engine/edubotics_robot/orderly_end.py`, `native/engine/edubotics_station/system_api.py`,
  `supervisor.py` (the dead-tier path), `texts_de.py`, `MGR/src/components/StationCloseGuard.jsx`,
  `MGR/src/pages/SystemPage.js` (the two 409 branches), their tests, `native/tests/test_orderly_end.py`,
  `native/tests/test_stop_flow.py`, `SRV/test/test_rest_pose_route.py`
- **files.mustNot** `CONTRACT_NAMES` and every value it names, `PKG/workflow/fixture_guard.py`,
  `home_planner.py`, `arm_cells.py`, any `TOWER_*` constant,
  `MGR/src/components/Workshop/fixture/sceneFixture.json`, `classroom_kit/**`,
  `RAS/docker/open_manipulator/feetech_geometry.py`, `tools/export_scene_fixture.py`
- **testCommands** T-SERVER, T-DEPSFREE (`-p "test_scene_fixture_lockstep.py"`, `-p "test_scene_mat_generator.py"`),
  T-NATIVE (`tests/test_orderly_end.py tests/test_stop_flow.py`), T-REACT
- **acceptance** (1) `test_rest_pose_route.py`: from HOME, from the observation pose and from every
  corner of the printed zone at hover height the ladder finds a route to `REST_POSE` that the tower
  guard passes with the uncalibrated residual, and at `REST_POSE` `limp_fall_direction` is not `back`.
  (2) A refused plan moves nothing and changes no torque until `force`. (3) **`contract_hash()` is
  unchanged** — equal to the value pinned before this package (`0087eb45…` today) —, the block's
  sha256 changed exactly once, `sceneFixture.json` and every file under `classroom_kit/` are
  byte-identical, `tests/test_scene_fixture_lockstep.py` passes unedited, and an arm check stored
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
""")
d.save()
