"""Revision 2 of SPEC-C Appendices 1 (compat runtime), 3 (invariants) and 4 (system API)."""
from _p import Doc

# ═════════════════════════════ Appendix 1 ════════════════════════════════════
a1 = Doc('SPEC-C-appendix-compat-runtime.md')

a1.rep(
    r'''   `native/tests/test_runtime_surface.py` AST-scans the server package for attribute calls on the shimmed
   names and fails on any the runtime does not implement.
''',
    r'''   `native/tests/test_runtime_surface.py` AST-scans the server package for attribute calls on the shimmed
   names and fails on any the runtime does not implement.
4. **Runtime-only extension points (revision 2).** Three things the arm bridge needs are NOT part of
   the shim surface (real rclpy has none of them, the server package never calls them) and live in
   `edubotics_runtime` only: `cospin.register(node, with_node=name)` — the registered node is added
   to whichever executor `add_node`s the node called `name`, and removed with it, so the bridge's
   timers run on the node's own `MultiThreadedExecutor` although `main()` is not edited;
   `context.find_node(name)`; and `MultiThreadedExecutor.busy_workers()` (a count, for one log line).
   One property is stated and tested although rclpy only implies it: `Publisher.publish` is safe and
   never blocks when called from a thread that is not an executor worker (the arm link's reader
   thread publishes `/joint_states` and `/leader/action`). The executor gives NO group a reserved
   worker and NO priority: spec B's heartbeat (SPEC-B §8.5) must stop when every worker is stuck.
''')

a1.rep(
    r'''second run with 7 pool threads blocked 1 s each → the ticker still ticks (one free thread) |''',
    r'''second run with 7 pool threads blocked 1 s each → the ticker still ticks (one free thread). The arm bridge's 20 Hz heartbeat group (C4-09) rests on exactly this property; its own budget tests are `native/tests/test_heartbeat_budget.py` |''')

a1.rep(
    r'''`runtime/clock.py::Clock.now()` = `time.time_ns()`; the arm bridge stamps `/joint_states` in epoch time mapped from board µs (C4-09) |''',
    r'''`runtime/clock.py::Clock.now()` = `time.time_ns()` for every stamp the node makes itself. **Exception (revision 2, SPEC-B §8.7):** the arm bridge stamps `/joint_states` and `/leader/action` with the ENGINE's `time.monotonic()` (the sample's own time, mapped from board µs by an unchanged `ClockMap`, C4-09 / C5-01), not with the node clock; the only reader of those stamps in the server package is `Communicator`, and React's interpolator absorbs any constant offset (both CONFIRMED) |''')

a1.save()

# ═════════════════════════════ Appendix 3 ════════════════════════════════════
a3 = Doc('SPEC-C-appendix-invariants.md')

a3.rep(
    r'''| §2 "Boot motion is GATED", four agreeing layers, `EDUBOTICS_REQUIRE_ACTIVATION=0` rollback | C ⚠ | ONE layer: `arm_bridge/activation.py`. Torque comes up at „Umgebung starten" (firmware keeps holding), nothing moves before `/edubotics/activate`. The `=0` rollback (motion at start) is NOT carried: there is no entrypoint to roll back to | C4-09 | `native/tests/test_activation_bridge.py::test_nothing_is_sent_before_activate`; owner: P§2.4 "Energise", "Boot". Dropping the rollback variable is stricter than today and still needs the owner's nod at C4-09's sign-off |''',
    r'''| §2 "Boot motion is GATED", four agreeing layers | C ⚠ | ONE layer: `arm_bridge/activation.py`. Torque comes up at „Umgebung starten" (firmware keeps holding), nothing moves before `/edubotics/activate` | C4-09 | `native/tests/test_activation_bridge.py::test_nothing_is_sent_before_activate`; owner: P§2.4 "Energise", "Boot" |
| §2 the one-variable rollback `EDUBOTICS_REQUIRE_ACTIVATION=0` (the arm homes at container start) | **R** | RETIRED in the native app — **owner decision Q-C6, 2026-11-25 (`SPEC-DECISIONS.md`): "Not carried. Nothing moves until a student activates the robot."** No setting, no environment variable and no policy key moves the arm unattended; the name is in `robot_env.RETIRED`, so a value in the environment is ignored and logged once. It stays what it is on `release/2.41` | C4-08a (`RETIRED`), C4-09 | `native/tests/test_robot_env.py::test_the_activation_rollback_is_retired_and_ignored`; `test_activation_bridge.py::test_no_setting_starts_a_motion_at_start` (every key of `settings.json` and the policy key varied: the link sees no `traj`) |''')

a3.rep(
    r'''| The GUI-managed `.env`, `MANAGED_KEYS`, registries, `versions.env`, IMAGE/COMPOSE coupling | R | replaced by `settings.json` + the policy key (Appendix 4 B6) | C4-08a, C7-06 |''',
    r'''| The GUI-managed `.env`, `MANAGED_KEYS`, registries, `versions.env`, IMAGE/COMPOSE coupling | R | replaced by `settings.json` + the policy key (Appendix 4 B6). The native app never reads or writes `%LOCALAPPDATA%\EduBotics\` (the WSL product's `.env`, and since 2.41.1 each account's WSL disk): its data root is `%LOCALAPPDATA%\EduBoticsStation` | C4-08a, C7-01, C7-06 |
| (new) What the WSL product holds on a PC — datasets, calibration, settings inside the distro and its volumes | **not carried** | **owner decision Q-C3, 2026-11-25: no copy, upload first.** The native app imports nothing, starts no `wsl.exe`, and only tells a school that still has the old product to upload its datasets before removing it; the arm check runs once more in the native app | C7-05 |''')

a3.rep(
    r'''4. **Monotonic time is comparable across processes on one PC** (the arm link stamps leader samples in
   its process, the recorder maps them in another). PLAUSIBLE for CPython 3.13 on Windows (QPC) and for
   `CLOCK_MONOTONIC`; fenced in C5-01 by a two-process test, and it is a named requirement on spec B.''',
    r'''4. **Monotonic time is comparable across processes on one PC** (the arm link stamps both arm sources
   in its process, the engine uses those stamps as its own time). Spec B states it now (SPEC-B §8.4):
   CONFIRMED on macOS by spec B's probe, proven on Windows by spike S11's bracket test (gate
   `B-S11-XPROC`); fenced on every CI leg by C5-01's two-process test.''')

a3.rep(
    r'''5. **The default callback group's mutual exclusion is load-bearing for the collision FSM and the
   samplers** (R2, R3). Fenced by Appendix 1's scenarios, and by AST tests that the node creates those
   timers with no `callback_group=`.
''',
    r'''5. **The default callback group's mutual exclusion is load-bearing for the collision FSM and the
   samplers** (R2, R3). Fenced by Appendix 1's scenarios, and by AST tests that the node creates those
   timers with no `callback_group=`.
6. **`PhysicalAIServer._sensor_alive_mono` is stamped before every `spin_once` of the sensor loop.**
   A private attribute, read today only by the signal status; from C4-09 it decides whether the
   board gets a heartbeat (SPEC-B §8.5). Fenced by an AST check in `test_arm_bridge_heartbeat.py`.
7. **The main executor always has a free worker for a short callback.** Today only the 1 Hz
   heartbeat's own group and the comment above `MultiThreadedExecutor(num_threads=8)` say so; nothing
   counts what can block at once. From C4-09 a starved heartbeat stops the arm, so the budget gets
   its table and three tests (`thread_budget.py`, `test_heartbeat_budget.py`).
8. **`_trajectory_publisher` truncates `time_from_start` to whole nanoseconds** (`int((t − int(t))·1e9)`),
   and the driver reads it back as `sec + nanosec·1e-9`. Nothing pins it; spec B's parity with the
   driver depends on the exact values. Fenced from C4-0R by the fixture's regeneration test.
''')

a3.rep(
    r'''| When to ask the user | keep; add: writing the policy key, changing `LAN_PORT`, pushing a firmware update, changing the fixture contract's rest pose; remove the WSL and Docker items |''',
    r'''| When to ask the user | keep; add: writing the policy key, changing `LAN_PORT`, pushing a firmware update, changing the fixture contract's rest pose, anything that touches the update-manifest key or `native/KEYS.md` (owner Q-C4: he holds the key offline and signs by hand; no agent creates, receives or holds a private key); remove the WSL and Docker items |''')

a3.save()

# ═════════════════════════════ Appendix 4 ════════════════════════════════════
a4 = Doc('SPEC-C-appendix-system-api.md')

a4.rep(
    r'''maintenance routes (`/factory-reset`, `/robot-type`, `/scene-camera-profile`) need a teacher's or an admin's session (SA-12 unchanged) |''',
    r'''maintenance routes (`/factory-reset`, `/robot-type`, `/scene-camera-profile`, `/firmware/update`) need a teacher's or an admin's session (SA-12 unchanged; conductor's decision Q-C7, 2026-11-25) |''')

a4.rep(
    r'''| new `POST /import/scan`, `POST /import/run` | — | data import from the old product (C7-05) | local only, maintenance |''',
    r'''| new key `legacy_product` in `GET /status`; new `POST /legacy-product/ack` | — | the upload-first notice (C7-05): `{"state": "present" \| "absent" \| "unknown", "acknowledged": bool}`, from a read-only look at two registry keys and one file; the route stores the acknowledgement. **There is no import route** (owner Q-C3: no data is copied from the WSL product) | session |''')

a4.rep(
    r'''„Arme scannen" reads „Arme verbinden" for `windows` | C4-08b, C7-02, C7-03 |''',
    r'''„Arme scannen" reads „Arme verbinden" for `windows`; the arm rows show the arm link's verdict sentence unchanged (C4-09); one card „Frühere EduBotics-Version auf diesem PC" while `legacy_product.state` is not `absent` and not acknowledged (C7-05) | C4-08b, C4-09, C7-02, C7-03, C7-05 |''')

a4.rep(
    r'''  `camera_roles`, `scene_camera_profile`, `wrist_camera`, `cloud_only`, `arm_trim`. `<data root>` is
  `%LOCALAPPDATA%\EduBotics` unless the policy names another.''',
    r'''  `camera_roles`, `scene_camera_profile`, `wrist_camera`, `cloud_only`, `arm_trim`,
  `legacy_notice_ack`. `<data root>` is `%LOCALAPPDATA%\EduBoticsStation` unless the policy names
  another. **It is deliberately NOT `%LOCALAPPDATA%\EduBotics`** (revision 2): that folder belongs to
  the WSL product — its GUI's `.env`, its WebView profile, and since 2.41.1 each account's WSL disk
  `…\EduBotics\wsl\ext4.vhdx` (spec A's D-A3). Sharing it would put the old product's disk inside
  what the native uninstaller and the factory reset may delete. A policy `DataRoot` that is, or lies
  under, `%LOCALAPPDATA%\EduBotics`, `%ProgramData%\EduBotics` or the WSL product's install directory
  is refused at start with a German sentence (`native/tests/test_policy.py`).''')

a4.save()
