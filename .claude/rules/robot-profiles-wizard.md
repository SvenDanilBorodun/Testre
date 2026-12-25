---
paths:
  - "physical_ai_tools/physical_ai_server/physical_ai_server/robot_profiles.py"
  - "physical_ai_tools/physical_ai_server/config/**"
  - "robotis_ai_setup/gui/app/constants.py"
  - "robotis_ai_setup/gui/app/device_manager.py"
  - "robotis_ai_setup/pi_agent/constants.py"
  - "robotis_ai_setup/pi_agent/identify_arm.py"
  - "robotis_ai_setup/pi_agent/config_generator.py"
  - "physical_ai_tools/physical_ai_manager/src/pages/SystemPage.js"
  - "physical_ai_tools/physical_ai_manager/src/components/UrdfTwin.jsx"
  - "physical_ai_tools/physical_ai_manager/src/components/Workshop/teach/zielTouch.js"
  - "physical_ai_tools/physical_ai_manager/src/components/icons/robotAssets.js"
  - "physical_ai_tools/physical_ai_manager/src/components/sucher/RobotIcon.jsx"
  - "physical_ai_tools/physical_ai_manager/src/features/tasks/taskSlice.js"
  - "physical_ai_tools/physical_ai_manager/src/utils/homeHealth.js"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/physical_ai_server.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/arm_cells.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/fixture_guard.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/handlers/motion.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/handlers/trajectory.py"
  - "physical_ai_tools/physical_ai_server/physical_ai_server/workflow/sim_arm.py"
  - "physical_ai_tools/physical_ai_server/test/test_boot_init.py"
  - "physical_ai_tools/physical_ai_server/test/test_robot_profiles.py"
  - "robotis_ai_setup/docker/open_manipulator/activation_agent.py"
  - "robotis_ai_setup/docker/open_manipulator/entrypoint_omx.sh"
  - "robotis_ai_setup/docker/open_manipulator/feetech_arm_node.py"
  - "robotis_ai_setup/docker/open_manipulator/feetech_geometry.py"
  - "robotis_ai_setup/docker/open_manipulator/identify_arm.py"
  - "robotis_ai_setup/gui/app/config_generator.py"
  - "robotis_ai_setup/gui/app/gui_app.py"
  - "robotis_ai_setup/pi_agent/agent.py"
  - "robotis_ai_setup/pi_agent/docker_manager.py"
  - "robotis_ai_setup/pi_agent/tests/test_constants.py"
  - "robotis_ai_setup/tests/test_arm_family_conflict_twin_lockstep.py"
  - "robotis_ai_setup/tests/test_arm_scan_twin_lockstep.py"
  - "robotis_ai_setup/tests/test_gui_camera_roles.py"
  - "robotis_ai_setup/tests/test_gui_profile_help.py"
  - "robotis_ai_setup/tests/test_gui_robot_type.py"
  - "robotis_ai_setup/tests/test_robot_profile_lockstep.py"
  - "tools/export_arm_cells.py"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "physical_ai_tools/physical_ai_server/test/test_cloud_inference_node.py"
---

# robot-profiles-wizard

_Robot types and the ArmProfile registry, adding a robot type, the profile-aware setup wizard. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## Critical architectural choices (don't undo silently)

### Robot type + the ArmProfile registry

- **Robot type is a setup-time, hardset decision: `EDUBOTICS_ROBOT_TYPE` + the ArmProfile registry.** The old React robot-type picker is gone; re-adding one is a regression (`SetRobotType.srv`/`GetRobotTypeList.srv` deleted). On both platforms the `follower_only=None` derive runs BEFORE the leader-null guard (`pi_agent/config_generator.py` carries an explicit "ORDER IS LOAD-BEARING" comment); reversed, both follower-only profiles raise „Der Leader-Arm muss konfiguriert sein" on every start. Both generators raise the byte-identical German `ValueError` on a contradictory explicit `follower_only=False` for a leader-less profile. Only the Pi validates the id at the emit site (`resolve_robot_type` → unknown becomes `DEFAULT_ROBOT_PROFILE`); Windows emits `robot_type` verbatim and fails open to `follower_only=False`.

  Two Pi/Windows divergences that may not be harmonised: (a) on the both-arms branch the Pi emits `EDUBOTICS_FOLLOWER_ONLY=0` explicitly where the GUI omits it and leans on compose's `${…:-0}` (the Pi leader toggle reads that key back as its rollback anchor, `pi_agent/docker_manager.py::set_leader_mode`'s `prev_val`); (b) the Pi's `upsert_env_var(…, quote=False)` exists for ONE key, `EDUBOTICS_ROBOT_TYPE` (`agent.py::handle_set_robot_type` its only production caller), because `entrypoint_omx.sh` matches it as a bare `case` literal. `quote=False` callers must pass a `resolve_robot_type()` value.

  The server resolves the profile ONCE (`robot_profiles.py::resolve`; unknown/absent → `omx_full` = one-variable rollback). `physical_ai_server.py::_init_robot_profile` (the last statement of `__init__`) sets `self.operation_mode='collection'` first and outside its try (missing it = AttributeError → 2 s respawn crash-loop), boot-calls `init_ros_params` try/except-degraded (on failure the node stays alive with `communicator=None`, a German `[FEHLER]` and a bounded re-init retry, 3 × 30 s); `_init_robot_profile` stays LAST. `self.robot_type` stays `omx_f` for both OMX profiles (dataset repo naming unchanged). The profile carries the kinematics seam (`build_ik()` consumed by `_build_ik_solver`; HOME/gripper/joint-names/urdf id mirrored from the still-authoritative `motion.py`/`sim_arm.py` constants, locked by a no-drift test).

  **What belongs to the kit and not to the robot type is asked of `robot_profiles.of_this_kit`** (spec C, C5-01), by the node and by the native station alike: a V1's camera on the wrist is a setting (`wrist_camera_is_a_setting`; `EDUBOTICS_WRIST_CAMERA`, on with `1` alone), and without it the role `gripper` is in no list, no topic is subscribed and the page offers none. Whether a V1 has a leader is NOT in the profile: `has_leader` says that this type can have one, the arm link says whether one is there.

  Capabilities ride `TaskStatus.robot_profile` + `capabilities_json`: six required booleans `recordable`/`editable`/`trainable`/`inferable`/`roboter_studio`/`has_leader`, plus kinematics keys, the three identity keys `display_de`/`help_de`/`camera_roles`, `code_languages` and `cloud_inference` (= `inferable`: a cloud run IS an inference run on the same rail) (19 keys on the OMX profiles, 21 on the V1: every profile exports its measured `reach_inner_m`/`reach_outer_m` (OMX 0.10/0.25, the minimum over bearings at the rig's grasp height, never widened from IK; V1 0.10/0.34) and `reach_sector_deg` (OMX (-100, 100) since 2.41.0, the Roboter-Studio joint-1 window the camera tower needs; V1 (-90, 90)), the V1 also `sim_close_threshold_rad` and `tool_tip_tracks_gripper`; `help_de` omitted when empty; `tool_tip_tracks_gripper` sent only when true). The identity keys are what React names a robot by; putting them here rather than in a JS table is deliberate (the registry already exists three times). `test_robot_profiles.py::test_german_identity_matches_the_gui_registry` fences `display_de`/`help_de` against `gui/app/constants.py`. Adding a key is safe on an old client (`isValidCapabilities` checks only the six booleans). There is no steady idle status; hence the React `setTaskInfo` gate and the `phase===READY && !running` editability signal.

  **Adding a robot type** = (1) a server `config/<type>_config.yaml` (glob-shipped; selection key nested `physical_ai_server: → ros__parameters: → <robot_type>:`, equal to the profile's `data_robot_type`); (2) a `ROBOT_PROFILES` entry in `robot_profiles.py` (literal kwargs only; the lockstep test ast-parses it); (3) the two thin descriptors `gui/app/constants.py::ROBOT_PROFILES` and `pi_agent/constants.py::ROBOT_PROFILES` (`display_de` mandatory; `scan_requires_leader == not follower_only`); (4) React assets (a URDF directory under `public/`: `omx-urdf/`, `v1-urdf/` (generated + checksummed), plus a `URDF_ASSETS` row in `UrdfTwin`, a `zielTouch.js::ZIEL_TOUCH_TCP_Z_M` row (read from the fixture contract), the robot pictures (`icons/robotAssets.js`, `sucher/RobotIcon.jsx`) and the glyph cell); (5) forwarding any new env on the compose lists; (6) new launch/xacro joining the overlay chain, or (Feetech) the arm's literals in the plain-COPY driver `feetech_arm_node.py` + a `feetech_geometry.SPECS` row + the `entrypoint_omx.sh` family `case` + `activation_agent.py::FEETECH_ROBOT_TYPES` + the container prober's `FEETECH_SERVO_COUNT`; (7) the family in both `_ARM_MARKERS` copies and both `ARM_USB_IDS` copies (byte-equal, asserted by `pi_agent/tests/test_constants.py`), plus, for a Feetech arm, `_FAMILY_PROTOCOL` and `_FAMILY_SERVO_COUNT` in both scan twins; (8) for real-robot Roboter Studio, the tower kit: an `ARM_*` entry in the fixture contract (zone and cut, joint-1 window, observation pose, link masses, pinned arm-check poses, target tags; the spec first), the tower guard's tables (`arm_cells.py` via `tools/export_arm_cells.py`, `fixture_guard.R_J_M`, the droop axis), its `arm_model` kind, the observation pose on the profile and the kit prints. `v1_studio` is the worked example of every step.

  **The registry exists three times (server authoritative + Windows + Pi); `tests/test_robot_profile_lockstep.py` is the one test fencing all three.** `test_robot_profile_lockstep.py::NATIVE_ONLY` names where the V1's rows differ on purpose: `main`'s server is the native app's, where a V1 records with a leader and may have a wrist camera, while the two older products keep it follower-only with one camera (their generators would refuse every V1 without a leader). The DOF generalisation stays although every shipped arm has five arm joints: every workflow/jog/replay/sim site derives `n = num_arm_joints` (gripper index `n`, Contract-B width `n+2`) through the motion ctx accessors, `ik.num_joints()` and the node's `_profile_n()`; OMX stays bit-identical (golden fixtures `test/fixtures/dof_golden.json`, tolerance 1e-9; `EDUBOTICS_REGEN_GOLDEN=1` regenerates), with TWO deliberate regenerations: the jog's drive_to vector, which stops at the hover height since Q11, and `sim_workflow_vector`'s seven chunk heads (F2, below: one point more at each of its seven chunk joins, every other value byte for byte). Two permanent width rails: `extract_points` asserts exact `n+2`, and `Communicator.get_latest_follower_joints` returns exactly `len(FOLLOWER_JOINT_ORDER)`; a grep-guard test keeps `[:5]`-style literals out of the migrated modules. **Width does not identify an arm** (the V1 and the OMX are both 7-wide): every place that must know WHICH arm keys on the profile/asset id, never on `n`.

### The profile-aware setup wizard (both platforms)

- **The Pi wizard is profile-aware end to end, every new key additive.** `GET /status` gained `robot_type`, `robot_profiles` (`[{id, display_de, scan_requires_leader, camera_roles}]`) and `hardware_ready`; `POST /robot-type` is the only added route. `hardware_ready` (`_hardware_ready`: follower present, a leader only when `scan_requires_leader`, every arm of the profile's own family) is enforced on both sides (`SystemPage.js` `canStart` is UX; `handle_environment_start` is the fence). `arms_identified.both` stays as it was (a follower-only rig is ready with it `false`). Graceful degrade: an old agent sends none of the keys, so `robot_profiles` → `[]` (rows filtered, not trusted), `scan_requires_leader` read as `!== false`, absent `hardware_ready` falls back to `armsBoth`.

  **Both platforms go singular on a leader-less profile** („Arm scannen" / „Roboterarm"; the Leader step hidden, not disabled). On Windows `gui_app.py::_apply_robot_type_labels` retitles `follower_frame` and packs a second button `btn_scan_arm` (a tkinter widget cannot be re-parented, so `_scan_arms` toggles both). `gui_app.py::ARM_FAMILY_MISMATCH_DE` and the Pi's `agent.py::_ARM_FAMILY_MISMATCH_DE` are byte-equal (`test_gui_robot_type.py::test_the_two_platforms_say_the_same_thing`). Fenced by `tests/test_gui_profile_help.py`.

  **Three scan outcomes, three status codes on the Pi**: a wrong-family arm yields 404 with the cross-family sentence (the by-id filter is family-scoped, so both slots come back `None`); nothing found keeps the generic 404; 409 means right family, wrong arm within it, naming the arm that answered.

  **Camera roles are profile-scoped on both platforms, enforced twice on each.** `camera_roles` is an allowlist: in the two older products `v1_studio` declares `('scene',)` (a camera named `gripper` would publish a topic nothing subscribes to there, and the compose healthcheck would still report success). The OMX profiles carry both roles in opposite order (`omx_full=('gripper','scene')`, `omx_follower=('scene','gripper')`; the order feeds the Windows `camera_roles[0]` default). Pi: `/status.robot_profiles[]` carries `camera_roles`, `SystemPage.js` filters its `<option>` set from it, and `handle_cameras_roles` re-checks server-side with a German 400 (no `camera_roles` on the wire yields both roles). Windows: `_start_camera_previews` builds the role combobox from the profile, `_on_cameras_changed` assigns the 2-camera pair and caps the selection at `len(camera_roles)`, and `config_generator.generate_env_file` raises „Für den Robotertyp „…" ist die Kamera-Rolle „…" nicht vorgesehen." AFTER the pre-existing `('gripper','scene')` guard; `_on_robot_type_changed` re-derives roles on every switch. Fenced by `tests/test_gui_camera_roles.py`. Doctrine differs: `handle_cameras_roles` requires an explicit role on every camera; `_on_cameras_changed` auto-assigns a single camera `camera_roles[0]`; no lockstep test ties the two.

  The two `fast_rehydrate_arms` twins (`gui/app/device_manager.py`, `pi_agent/identify_arm.py`) are signature-locked by `tests/test_arm_scan_twin_lockstep.py` (`require_leader` 3rd, `arm_family` 4th).

- **Crossing arm families invalidates a scan on both platforms.** Nothing new is persisted: the recorded PORT is the family tag (the scan only stores a by-id path that matched that family's `_ARM_MARKERS`), read back by the twin pure predicate `serial_path_family_conflict` (`tests/test_arm_family_conflict_twin_lockstep.py`). It refuses on PROOF only and all three fail-open branches are load-bearing: a path matching the family we need is fine; a path matching no family means the markers are incomplete, not that the arm is wrong; a family with no markers is unjudgeable (fail-closed would make one forgotten checklist line a permanently unstartable profile), paired with a CI assertion that every registry family has markers on both platforms. The Pi's eager `.env` write (`_persist_env_if_ready`) skips on a conflict, leaving the last coherent scan in place.
