"""Independent-check findings and spec B's final seam terms (2026-11-29) in Appendix 5, part 1."""
import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
a = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ---------------- C4-09: cloud end rule generalised (seam change 5) ----------------
a.rep("""    **A `setpoint_lost` latch ENDS the cloud run** (conductor's decision on SPEC-B §8.10's open
    point; the board latched because heartbeats stopped for 1.0 s, so the engine was blind): the""",
"""    **A `setpoint_lost` latch ENDS the cloud run** (decided by the conductor on SPEC-B §8.10's open
    point and confirmed by the owner on 2026-11-25, `SPEC-DECISIONS.md` M18; the board latched
    because heartbeats stopped for 1.0 s, so the engine was blind): the""")
a.rep("""    by a student's press. A cloud start before that meets the board's `latched` refusal at its first
    `mode('setpoint')`, and the bridge ends that run the same way with the refusal's `sentence_de`.
""",
"""    by a student's press. A cloud start before that meets the board's `latched` refusal at its first
    `mode('setpoint')`, and the bridge ends that run the same way with the refusal's `sentence_de`.
    **Every other latch the board sets during a run ends it the same way** (spec B's revision 4,
    final: a latch set in SETPOINT — `collision`, `tracking_stop`, `runaway`, `servo_torque_lost`,
    `bus_fault`, `stop_key` — puts the board into HOLD in that cycle and refuses every later setpoint
    `latched`): the same one-shot, the same `_end_inference(…, end_reason='robot_error')`, with spec
    B's sentence for THAT code in place of `CLOUD_ARM_LINK_LOST_DE`. A run never goes on feeding
    setpoints to a board that refuses them. It only ever ENDS a run and is named for the owner with
    C4-09's sign-off (main file §7).
""")
a.rep("""'robot_error'`; `/task/status` READY carries the sentence; the link saw no `clear_latch`, no
  `setpoint` and no `mode` after the event; a second event ends nothing (idempotent); the
  activation state is `failed`. A cloud start while the latch stands""",
"""'robot_error'`; `/task/status` READY carries the sentence; the link saw no `clear_latch`, no
  `setpoint` and no `mode` after the event; a second event ends nothing (idempotent); the
  activation state is `failed`. The same case, parametrised over the events `stop_key`,
  `tracking_stop`, `runaway`, `servo_torque_lost`, `bus_fault` and `collision`, ends the run once
  with spec B's sentence for that code (`test_arm_bridge_rail.py::test_any_latch_in_setpoint_ends_the_cloud_run_once`).
  A cloud start while the latch stands""")

# ---------------- C4-09: connect before the node's imports (seam change 1) ----------------
a.rep("""  `ArmLinkClient.from_handle(<int>)`), and closes its own copies; there is no pipe name and no authkey.
  One client per arm-link process.""",
"""  `ArmLinkClient.from_handle(<int>)`), and closes its own copies; there is no pipe name and no authkey.
  **`bootstrap` calls `connect()` when it creates the bridge, BEFORE it imports the node file**: the
  arm link waits `IPC_HELLO_WAIT_S` = 120 s for the FIRST `I_HELLO`, counted from its own start
  (spec B's final value; a frame once begun has 2 s), and the node's imports (torch, LeRobot) can
  take tens of seconds on a slow school PC. An arm link that exits with code 4 (no first hello in
  time, or a begun frame not completed) is a failed start of the PAIR: the station restarts both with
  the supervisor's back-off and one German line; `connect(timeout_s=5.0)` bounds only the tier's own
  wait for the answer.
  One client per arm-link process.""")
a.rep("""- **acceptance** (1) Before `/edubotics/activate` the link sees `connect`, heartbeats and the boot
  energise and nothing else; `energise()` is sent from the bridge's first `tick` after the executor
  spins (a heartbeat already flows), never from `bootstrap`.""",
"""- **acceptance** (1) Before `/edubotics/activate` the link sees `connect`, heartbeats and the boot
  energise and nothing else; `connect` is seen BEFORE the node module is imported (an import hook
  records the order: the 120 s the arm link waits for the first hello must never depend on the
  node's imports); `energise()` is sent from the bridge's first `tick` after the executor
  spins (a heartbeat already flows), never from `bootstrap`.""")

# ---------------- C4-09: acceptance (9): boot, latches, the ten keys (seam change 3, check finding 3) ----------------
a.rep("""(9) `on_link_state` reporting the
  board lost or `armlink_gone`, the event `boot`, or any of the latches `link_lost`, `setpoint_lost`,
  `tracking_stop`, **`restart_hold`** (a board that restarted and adopted a held arm, seam §2),
  **`stop_key`** (the HAT's BOOT key was pressed: stop and hold, owner R4) and **`idle_torque_off`**
  (five minutes without a heartbeat: the board switched torque off, owner R5) sets the activation
  state to `failed` with the code's sentence and requires a new activate, which is the only place
  (with C5-02's `leader-enable`) that calls `clear_latch` — with exactly the set latches' keys
  (`link_lost`, `teleop_lost`, `setpoint_lost`, `tracking_stop`, `restart_hold`, `stop_key`,
  `idle_torque_off`; never `collision`, which is C5-03's). A `clear_latch` refused `stop_key_held`
  (the key is still pressed) fails that activation with spec B's sentence and nothing moves. (10)""",
"""(9) `on_link_state` reporting the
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
  that restarted while the app runs sets the activation state to `failed` with C's OWN
  `texts_de.ARM_BOARD_RESTARTED_DE` („Die Steuerplatine des Roboterarms wurde neu gestartet. Bitte
  aktiviere den Roboter erneut."); when that boot adopted a held arm, the `restart_hold` latch that
  follows replaces the reason with spec B's sentence
  (`test_arm_bridge_events.py::test_boot_alone_shows_only_our_sentence`). (10)""")
a.rep("""`texts_de.sentence(code, **params)` byte for byte on each surface (notice, `/edubotics/arm_events`,
  the `/status` arm rows), and `empty_trajectory` reaches no surface. (11)""",
"""`texts_de.sentence(code, **params)` byte for byte on each surface (notice, `/edubotics/arm_events`,
  the `/status` arm rows), and none of the codes spec B marks as NOT displayed (`empty_trajectory`,
  `traj_done`, `stop_done`, `probe_result`, `boot`, `leader_ok`, `ipc_overflow`, the probe sub-code
  `ok`) reaches a surface. ONE exception, owner R6: `leader_absent` as a LINK VERDICT
  (`on_link_state(leader='absent')`) is a state, not a fault — the leader row reads `{state:
  "absent", code: "leader_absent", message: ""}` and no notice is published; as the ANSWER of
  `teleop_prepare()`, `teleop_on()` or `leader-enable` it is shown with spec B's sentence like any
  refusal. (11)""")
a.rep("""    verdicts the arm rows of the station's `/status`; the bridge holds no per-code table and no
    sentence for a code of spec B).""",
"""    verdicts the arm rows of the station's `/status`; the bridge holds no per-code table and no
    sentence for a code of spec B. Two things are the bridge's own: the link verdict
    `leader='absent'` is shown as a state WITHOUT a sentence (owner R6: a kit without a leader is
    not a fault; acceptance 10), and the non-displayed event `boot` sets the activation state to
    `failed` with C's own `ARM_BOARD_RESTARTED_DE`, acceptance 9).""")

# ---------------- C5-02: every latch ends teleop (seam change 5); the subscription's home ----------------
a.rep("""`leader-enable` is the student's action that runs sync + start. `on_teleop_state(LOST, code)` — the
  board's `teleop_lost` / `link_lost` latch, a collision trip (`collision`, C5-03's flow) or the HAT's
  BOOT key (`stop_key`, owner R4) — publishes one German notice with the code's sentence;""",
"""`leader-enable` is the student's action that runs sync + start. `on_teleop_state(LOST, code)` —
  whatever latch ended the mode: the board's `teleop_lost` / `link_lost`, a collision trip
  (`collision`, C5-03's flow), the HAT's BOOT key (`stop_key`, owner R4), or `tracking_stop`,
  `runaway`, `servo_torque_lost`, `bus_fault` (spec B's revision 4, final: EVERY latch set in TELEOP
  ends it and is reported as `LOST` with that code) — publishes one German notice with the code's
  sentence;""")
a.rep("""  (`{"v":1,"teleop":bool,"leader":"ok"|"absent"|"lost","reason":…,"seq":n}`), subscribed on the sensor
  node. **A kit without a leader""",
"""  (`{"v":1,"teleop":bool,"leader":"ok"|"absent"|"lost","reason":…,"seq":n}`), subscribed on the sensor
  node (the ONE added subscription is created in `CollisionMonitorMixin._init_collision_monitor`,
  before that method's `collision_enabled` early return — CONFIRMED there, line 307 — and only for a
  profile whose config names `leader_action_topic`). **A kit without a leader""")
a.rep("- **files.may** `PKG/safety/collision_monitor.py` (`leader_appears_active` only),",
      "- **files.may** `PKG/safety/collision_monitor.py` (`leader_appears_active`, and the one subscription in `_init_collision_monitor`; nothing else),")

# ---------------- C4-11: risk, the account ----------------
a.rep("""  literal of a bound (AST: every bound is an imported name); `/status.kit.arm_check` names the file's
  `created_utc`.""",
"""  literal of a bound (AST: every bound is an imported name); `/status.kit.arm_check` is `{present,
  created_utc, account}`: the file's own `created_utc` and the account that OWNS the file as the
  file system records it (Windows: the owner SID resolved to a name; `null` where it cannot be
  resolved) — that is who created the file; an edit in place does not change it, and the System
  page's kit line says „Arm-Check vom {Datum} (Konto {name})" (RC-6).""")
s, e = a.section('C4-11')
blk = a.t[s:e]
assert blk.count("- **risk** medium · **lenses** correctness, regression") == 1
blk = blk.replace("- **risk** medium · **lenses** correctness, regression",
                  "- **risk** high (revision 4, independent check: `admit_arm_check` decides which stored calibration the arm model and the tower guard are given — main file K22) · **lenses** correctness, delivery, regression")
a.t = a.t[:s] + blk + a.t[e:]

# ---------------- C4-08b: risk ----------------
s, e = a.section('C4-08b')
blk = a.t[s:e]
assert blk.count("- **risk** medium · **lenses** correctness, regression") == 1
blk = blk.replace("- **risk** medium · **lenses** correctness, regression",
                  "- **risk** high (RC-1 changes how Pi mode is decided and RC-3 the login gate) · **lenses** correctness, delivery, regression")
a.t = a.t[:s] + blk + a.t[e:]

# ---------------- C4-08a: the stop budget chain and the lock file ----------------
a.rep("""  `<user root>\\run\\station.lock` (pid, creation time, image path) so that a station that survived a
  killed host is found and ended by the next start; EOF on the host's control channel = an orderly
  stop of everything inside `STATION_PARENT_GONE_BUDGET_S` (130 s); `session_end` = no glide, a 4 s
  finalize budget, no torque change.""",
"""  `<user root>\\run\\station.lock` (pid, creation time, image path), which this package WRITES at
  start and removes at exit, so that the next HOST can find and end a station that survived a killed
  host (C4-12 owns that: one owner, one test — the station never ends another process); EOF on the
  host's control channel = an orderly stop of everything. **The budget chain is four named constants
  of `supervisor.py`, held in order by `native/tests/test_stop_budget.py`** (created here): the
  node's finalize 30 s (`recording_shutdown.SHUTDOWN_FINALIZE_WAIT_S`, imported, never copied) <
  `ROBOT_TIER_STOP_BUDGET_S` = 40 s (then the tier is killed) < `STATION_STOP_BUDGET_S` = 120 s (the
  station's whole orderly stop: tier, capture bridge, arm link) < `STATION_PARENT_GONE_BUDGET_S` =
  130 s (after EOF from the host the station must be gone; 10 s over its own stop). `session_end` =
  no glide, a 4 s finalize budget, no torque change.""")
a.rep("""  `native/tests/test_kit_state.py`, `native/tests/test_robot_env.py`, `native/tests/test_policy.py`,
  `native/tests/test_texts_de.py`, `.github/scripts/german_detail_lint.py` (one scope),""",
"""  `native/tests/test_kit_state.py`, `native/tests/test_robot_env.py`, `native/tests/test_policy.py`,
  `native/tests/test_stop_budget.py`,
  `native/tests/test_texts_de.py`, `.github/scripts/german_detail_lint.py` (one scope),""")
a.rep("- **testCommands** T-NATIVE (the eight test files), T-DEPSFREE (`-p \"test_scene_profile_value_table.py\"`),",
      "- **testCommands** T-NATIVE (the nine test files), T-DEPSFREE (`-p \"test_scene_profile_value_table.py\"`),")
a.rep("""(2) Nothing but `POST /environment/start` starts a robot
  tier; a station ends, at its own start, the station its `station.lock` names when pid, creation time
  AND image path match a running process, and nothing else. (3)""",
"""(2) Nothing but `POST /environment/start` starts a robot
  tier; the station writes `station.lock` (pid, creation time, image path) before it binds its port
  and removes it at an orderly exit, and it never ends another process (ending a stale station is
  the HOST's, C4-12); `test_stop_budget.py` holds the four budgets in order. (3)""")

# ---------------- C4-10: the lifecycle test it extends; B4 says the 409 too ----------------
a.rep("""  `RAS/tests/test_scene_capture_owner_guard.py` (scan root),
  `native/packaging/stage_base.ps1` (the capture site directory; the workflow is not edited)""",
"""  `RAS/tests/test_scene_capture_owner_guard.py` (scan root),
  `native/tests/test_station_lifecycle.py` (ONLY the case
  `test_capture_follows_a_respawned_robot_tier`, re-pointed from C4-08a's fake to the real process),
  `native/packaging/stage_base.ps1` (the capture site directory; the workflow is not edited)""")

# ---------------- C4-00: full path ----------------
a.rep("  `app/tests/test_legacy_version_keys.py` (new), `RAS/tests/test_legacy_client_contract.py` (new),",
      "  `RAS/cloud_training_api/app/tests/test_legacy_version_keys.py` (new), `RAS/tests/test_legacy_client_contract.py` (new),")

# ---------------- C4-05c: name the two secrets apart ----------------
a.rep("""  `make_server(…, internal_secret=None)`; `Sidecar.handle` compares the header""",
"""  `make_server(…, internal_secret=None)` — a NEW keyword beside the existing `secret=`, which stays
  the link-token HMAC secret and is untouched; `Sidecar.handle` compares the header""")
a.save()
