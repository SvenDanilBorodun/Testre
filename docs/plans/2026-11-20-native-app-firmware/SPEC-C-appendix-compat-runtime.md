# SPEC C — Appendix 1: the compatibility runtime, the rosbridge subset and their differential proof

Belongs to `SPEC-C-native-app.md`. Used by work packages C4-03, C4-04, C4-05, C4-06 and the step-2
packages C7-08 … C7-10. Tags: **CONFIRMED** = observed (command and observation in §11 of the main
file; output under `scratch/architect-C/logs/` for 2026-11-25, `scratch/fold-C/logs/` for revision 4);
**PLAUSIBLE** = argued from the code or a document, or read in a primary source by a reviewer's agent
and not re-observed by me.

**Revision 4 (2026-11-28, review fold; main file §14).** A1: the surface scan's roots, the logging rule and
the name-resolution rule (F-16), one more served import (`ros_shutdown.py`, my own finding N1). A3: R14's
property corrected (real rclpy may raise on a shutdown), R11's pacing rule, a new scenario r22. A5: the
reference is the amd64 image's rosbridge **2.4.2**, nine more contract rows, and owner R14's one
INTENTIONAL difference (no call time limit) (F-5). A6: the version sentence corrected; the job runs on
`main` (R13).

**Revision 7 (2026-12-02/06, final verification; `VERIFY-C-2026-12-02.md`).** Re-measured on real rclpy in three
releases — 7.1.13 (`ros:jazzy-ros-base` today), 7.1.11 (`ros:jazzy`, the Pi base's line) and 7.1.4's `executors.py` /
`task.py` (taken from the pinned amd64 base's ROS layer: **what Windows schools run**) — and against rosbridge 2.4.2 /
web_video_server 2.1.1 in the amd64 2.38.0 image driven by the app's own roslib 1.4.1. Changed: A1 rules 2–4 (counts;
the package itself publishes from foreign threads), A2 (rows 4–9 as measured; the header), A3 R9b, R11, **R14 (real
rclpy raises more often than revision 4 said)**, A4 (the ready order CONFIRMED from the source; the starvation race
depends on the CPython version), A5 (rows 1, 3, 4, 6, 7–8, 10, 12, 15–20, 22: three REFUTED — row 16's timing, row
18's „roslib reassembles", row 19's „refused" —, the rest sharpened), A6 (the reference tag and the rclpy versions), A7
(the MJPEG entries).

**Revision 7, owner answers 2026-12-06** (`SPEC-DECISIONS.md` „Final verification answers"; main file §12.3, §15).
**IDEA-C1 is ADOPTED:** the scheduling itself — R1–R7, R10 and R11's callback hand-out, the callback groups, the
futures — is rclpy's own code, `executors.py`, `callback_groups.py`, `task.py` and `waitable.py` VENDORED unchanged
into the shim `compat_ros/rclpy/` from the reference image's release (7.1.4, A6), over the thin `edubotics_runtime`
layer (wait set, timer handles, subscription and service queues, guard conditions, context, clock). Where an A3 row
names `executors.py::…` or `callback_groups.py::…` as its implementation, it is that vendored file; `edubotics_runtime`
provides what lies beneath it. C4-04 builds it and proves the five conditions (main file §15; Appendix 5 C4-04); a
condition that fails comes back to the owner. Resolved here to the adopted variant: A1 rule 4 (where the extension
points live), R11 (the one wait site), R14 (the runtime raises where rclpy raises), A4 (CPython 3.13 since OQ-C1).

**Revision 8 (2026-12-07, verification against release 2.41.9, `VERIFY-BC-2026-12-07.md`).** A7: the MJPEG source keeps two INTENTIONAL entries;
`mjpeg_topic_percent_decoded` and `mjpeg_best_effort_preview` are gone at the cut (finding 6); case t06 also sends
`handheld_skip_spot` without a run (finding 9).

**Revision 10 (2026-12-11, owner N8; main file revision 10).** R21: exact decode goldens instead of „within 1 level"
(reviewer D's Q19 and MINOR-3, C4-05 acceptance 5).

**Revision 9 (2026-12-11, owner OD-CAM-5 as decided in `DECISIONS-R1-OPEN.md` question 12).** A7: the MJPEG source
gains a third INTENTIONAL entry, `mjpeg_max_fps` (at most `max_fps` parts a second per stream, default 15, URL 1–30,
latest wins by C4-06's rule; web_video_server streams at the topic's rate).

---

## A1. Why a runtime with the SAME import names (decision)

The node file `physical_ai_tools/physical_ai_server/physical_ai_server/physical_ai_server.py` must keep
its path, its method names and its text: **41 test files load node methods from that file by path and
AST** (`grep -ln "'physical_ai_server.py'" test/*.py` → 41, CONFIRMED) and 83 server test files name the
file or parse source with `ast` (same grep with `_load_method` and `ast.parse` added). So engine step 1 changes no import line in the server package. Instead the robot-tier
process puts a directory of shim packages on `sys.path` whose names are the ROS names:

```
native/engine/compat_ros/
  rclpy/                    re-exports native/engine/edubotics_runtime (Node, executors, callback_groups, qos, duration, …)
  std_msgs/ std_srvs/ sensor_msgs/ trajectory_msgs/ builtin_interfaces/ geometry_msgs/ nav_msgs/
  physical_ai_interfaces/   classes BUILT AT IMPORT from the .msg/.srv text (never checked in)
```

Rules the coder must hold:

1. `native/engine/compat_ros` is put on `sys.path` by exactly one function, `edubotics_robot.bootstrap.install()`,
   and by nothing else (no `.pth`, no `PYTHONPATH` in a workflow, no `conftest.py` at the repo root). A
   test (`native/tests/test_compat_isolated.py`) asserts that a fresh interpreter with only the server
   package on its path cannot `import rclpy`, and that `build-images.sh`'s staging list and
   `image_source_parity.sh` never name `native/` (the shim must never reach a ROS image, where it would
   shadow the real rclpy).
2. The shim serves **exactly** the import lines the package has today (CONFIRMED 2026-12-02 at `7822a590`, AST
   scan: 72 import statements, 39 distinct (module, names) statements, 37 distinct first-line texts — the same 39 / 37
   at `c34c142e`; 2.41.4 added two function-local `from sensor_msgs.msg import CompressedImage`, no new name; the
   three arm-container files of `edubotics_sources.py` add no name; revision 4's „42 distinct lines" was not
   reproducible): `rclpy`, `rclpy.node.Node`,
   `rclpy.callback_groups.{MutuallyExclusiveCallbackGroup, ReentrantCallbackGroup}`,
   `rclpy.executors.{SingleThreadedExecutor, MultiThreadedExecutor, ExternalShutdownException}`,
   `rclpy.qos.{QoSProfile, ReliabilityPolicy, DurabilityPolicy, HistoryPolicy}`, `rclpy.duration.Duration`,
   `std_msgs.msg.{Empty, String, Bool}`, `std_srvs.srv.{Trigger, SetBool}`,
   `sensor_msgs.msg.{CompressedImage, JointState}`, `trajectory_msgs.msg.{JointTrajectory, JointTrajectoryPoint}`,
   `builtin_interfaces.msg.Duration` (`Time` is imported by no root; it is served as the type `Clock.now().to_msg()`
   returns), `import rclpy.qos`, `geometry_msgs.msg.Twist`, `nav_msgs.msg.Odometry`,
   `physical_ai_interfaces.{msg,srv}.*`. **Not served on purpose** (their importers already degrade):
   `control_msgs` (`safety/collision_monitor.py` imports it inside `try`, fail-open, CONFIRMED lines
   102–106), `dynamixel_interfaces` (function-local, OMX recovery only). **Removed before the shim is
   needed** by C4-02: `rosbag_recorder.srv.SendCommand` (`communication/communicator.py:60`, a hard
   module-top import, CONFIRMED) and `cv_bridge.CvBridge` (`data_processing/data_converter.py:24`,
   replaced in C4-05). **One more, on `main` since `c34c142e`** (PR #70, merged after both reviews; my
   finding N1, CONFIRMED by reading the file): `ros_shutdown.py::shutdown_error_types` imports,
   inside a function and inside `try`, `rclpy.executors.ExternalShutdownException` and
   `rclpy.impl.implementation_singleton.rclpy_implementation` and reads `rclpy_implementation.RCLError`;
   `main()`, `_sensor_loop`, `StudioCamera._spin_loop` and the record smoke's child call
   `ros_shutdown.ended_by_shutdown(error, rclpy.ok)`. The shim serves it honestly:
   `rclpy/impl/implementation_singleton.py` exposes an object `rclpy_implementation` whose `RCLError` is
   an `Exception` subclass the runtime itself never raises (R14). C4-04 re-runs the import scan on its
   own base and serves what it finds; a line that is not in this rule fails `test_runtime_surface.py`.
3. The API surface is the one the package calls today and no more (CONFIRMED counts over the package,
   2026-11-25; re-counted at `7822a590` on 2026-12-02 — 2.41.4's `_publish_calibration_preview` added one logger,
   one publisher and one clock read): `get_logger` 290, `create_timer` 23, `create_publisher` 23,
   `create_subscription` 8, `create_service` 7, `create_client` 4, `create_guard_condition` 1 (through `getattr`),
   `destroy_timer` 10, `destroy_subscription` 3, `destroy_publisher` 2, `destroy_service` 1,
   `destroy_client` 1, `destroy_node` 4, `get_clock` 3 (`.now().to_msg()` 2, `.nanoseconds` 1),
   `wait_for_service` 5, `call_async` 4 (+ future `.done()` 7, `.result()` 6, `add_done_callback` 2),
   `get_subscription_count` 2 (1 through `getattr`), `declare_parameter` 1, `get_parameter` 2, `has_parameter` 2,
   `rclpy.init` 1 (revision 4's 2 was a miscount), `rclpy.ok` 1, `rclpy.create_node` 1, `rclpy.try_shutdown` 1, timer `.cancel()`,
   `.reset()`, `.destroy()`, guard `.trigger()`, executor `.add_node`, `.spin`, `.spin_once`, `.shutdown`.
   One addition the package itself does not call: `Node.get_name()`, for scenario `r12_node_names`. The
   arm-container roots also call `rclpy.spin(node)` (2) and `rclpy.shutdown()` (3) in their `main()`s (revision 7);
   the runtime serves both, or C4-04's „no attribute call the runtime lacks" fails on those roots.
   A call outside this table raises `NotImplementedError` naming the attribute (never a silent no-op), and
   `native/tests/test_runtime_surface.py` AST-scans for attribute calls on the shimmed names and fails on
   any the runtime does not implement. **Its scan roots are the server package AND every file of
   `edubotics_sources.py`** (F-16): the arm-container files the native app imports as libraries or
   subclasses (`feetech_arm_node.py`, `activation_agent.py`, `camera_ingest_node.py`) call
   `get_clock().now().to_msg()` and import `rclpy`, `rclpy.node`, `rclpy.qos`, `sensor_msgs`, `std_msgs`,
   `std_srvs`, `trajectory_msgs` — all served today (CONFIRMED by grep), but only a scan keeps it so.
   The same test counts the call sites of shimmed names per root and records them in
   `native/tests/fixtures/shim_callers.json`; **from C5-10 on the count may only fall** (the shim has an
   end, C7-08, and nothing new is written against it).
4. **Runtime-only extension points (revision 2).** Three things the arm bridge needs are NOT part of
   the shim surface (real rclpy has none of them, the server package never calls them) and live in
   `edubotics_runtime` only — with IDEA-C1 OUTSIDE the four vendored files, in the thin `Node.executor` setter (which
   `add_node` calls) or a subclass (revision 7, owner answers 2026-12-06): `cospin.register(node, with_node=name)` —
   the registered node is added to whichever executor `add_node`s the node called `name`, and removed with it, so the
   bridge's timers run on the node's own `MultiThreadedExecutor` although `main()` is not edited;
   `context.find_node(name)`; and `MultiThreadedExecutor.busy_workers()` (a count, for one log line).
   One property is stated and tested although rclpy only implies it: `Publisher.publish` is safe and
   never blocks when called from a thread that is not an executor worker (the arm link's reader
   thread publishes `/joint_states` and `/leader/action`; and — revision 7 — the package itself publishes from
   `workflow/autocal/service.py`'s capture and work threads: `_publish_calibration_state` and 2.41.4's
   `_publish_calibration_preview`). Real rclpy, measured: 10 000 publishes from a plain thread while the subscriber
   was blocked took 21–234 ms in total, the longest single publish 0.29–2.0 ms, all arrived in order — but Fast-DDS
   delivered only the newest 5 000 at depth 10 000, so `test_publish_from_a_foreign_thread` stays runtime-only and
   never becomes differential above depth 5 000. The executor gives NO group a reserved
   worker and NO priority: spec B's heartbeat (SPEC-B §8.5) must stop when every worker is stuck.
5. **Logging (F-16).** The package calls `get_logger()` 289 times. The shim's logger has rclpy's methods
   (`debug`, `info`, `warn`, `warning`, `error`, `fatal`) and nothing else — none of rclpy's keyword
   options (`throttle_duration_sec`, `once`, `skip_first`) is used by the package (CONFIRMED by both
   reviews' scans), so passing one raises `TypeError`. **Severity:** INFO and above are emitted, DEBUG is
   dropped (rclpy's default). **Sink:** one line per record on the robot tier's `stderr`, in rclpy's
   console shape `[LEVEL] [<node name>]: <text>`; a record never raises into its caller and never blocks
   (a bounded queue of 2 000 lines; an overflow is counted and reported as one line). **Where a line
   goes** is the STATION's decision (Appendix 4 B1.3): every line of every child goes to the rotating
   English log `<user root>\logs\<process>.log`; a line whose text carries one of the German Protokoll
   markers the product already uses (`[FEHLER]`, `[WARNUNG]`, `[STOPP]`, `[DATEN]`, `[CLOUD]`,
   `[TECHNIK]`, the list is `edubotics_station/protokoll.py::MARKERS`) also goes into the Protokoll
   ring that `GET /api/system/protokoll` serves. `print()` output of the package (it exists, CLAUDE.md)
   takes the same road through `stdout`, which is always a pipe (`spawn_child`).
6. **Name resolution (F-16).** The node's namespace is `/`. A topic or service name without a leading
   `/` is resolved against it — `create_publisher(Empty, 'heartbeat', …)` IS `/heartbeat`, the one
   relative name the package has (CONFIRMED, `physical_ai_server.py` line 1175) — and a name with a
   leading `/` is taken as it is. `~` names, `rosservice://` URLs and remapping are not used and raise
   `NotImplementedError`. Fenced by the differential scenario `r22_name_resolution`.

## A2. Reference numbers measured on real rclpy — CONFIRMED (2026-11-25 on `ros:jazzy-ros-base`; re-measured 2026-12-02 on rclpy 7.1.13, 7.1.11, and 7.1.4's `executors.py` / `task.py` over the 7.1.13 C layer; CPython 3.12.3, arm64 Docker VM, 18 CPUs; every property class below agrees across the three)

Probe: `scratch/architect-C/probes/rclpy_semantics_reference.py`, output `logs/rclpy_semantics_reference.log`.

| Scenario | Observed on real rclpy | The runtime must show |
|---|---|---|
| Two 5 ms timers, 20 ms callbacks, SAME MutuallyExclusive group, `MultiThreadedExecutor(8)`, 1 s | max concurrency **1**, 38–44 calls (host-dependent) | max concurrency 1 |
| Same, TWO MutuallyExclusive groups | max concurrency **2**, 76–92 calls | max concurrency 2 |
| Same, one Reentrant group | max concurrency **8** (= threads), 309–367 calls | max concurrency = pool size |
| A node's default group: a 5 ms timer + a service, both 20 ms | max concurrency **1**; **0–1 of 10** queued service calls finished in 1 s on CPython 3.12 (30 runs, three releases); the SAME scheduler code finishes 10 of 10 on CPython 3.13 / 3.14 (7.1.13's files over a stand-in layer) or 1–5 of 10 (7.1.4's) — revision 7 (see A4) | max concurrency 1; `service_calls_done` recorded, never compared |
| A 100 ms ticker in its OWN group while a default-group callback blocks 1 s | 19–20 ticks in 2 s, gaps 89.4–109.8 ms, also with 7 of 8 workers blocked | max gap ≤ 150 ms |
| A 20 ms timer whose first callback blocks 250 ms | first gap 244–261 ms, ONE off-grid call, then the creation grid (phase error ≤ 10 ms on this host); the gap after the off-grid call ranged 0.15–26 ms (rcl: the next call is the first grid point strictly after the call — `rcl_timer_call_with_info`: `next += period; if (next <= now) next += (1 + (now − next)/period)·period`, identical in rcl 9.2.7 and 9.2.11) | at most one off-grid call per stall; then the creation / `reset` grid; passed grid points skipped; NO minimum gap (revision 4's „0 gaps under 5 ms / never a burst" was not a property: a gap under 5 ms appeared in 1–2 of 6 runs per release) |
| `timer.cancel()` and `node.destroy_timer(t)` from inside the own callback | each ran exactly once; after `reset()` the cancelled timer fired again | same |
| Guard condition triggered twice from a foreign thread before the executor woke | single-threaded: **1** callback (15 of 15); multi-threaded with the group busy: 1, or **2** (3 of 5 runs on 7.1.13); never on the foreign thread | ≥ 1 and ≤ 2 callbacks, none on the foreign thread (R10's rule) |
| TRANSIENT_LOCAL publisher, subscriber created 0.3 s later | a late TRANSIENT_LOCAL reader gets the newest min(writer depth, reader depth) messages (writer 5 → reader 10 got 5, reader 2 got the newest 2); a VOLATILE reader 0; a TRANSIENT_LOCAL reader on a VOLATILE writer 0, even live (QoS-incompatible) | same |
| Exception raised in a timer callback | **propagates out of `spin_once`** | same (step 1 keeps crash → exit → respawn, R13) |

## A3. R1–R22: named implementation and differential test

"Differential test" always means: the scenario script in `native/tests/differential/scenarios/` runs
(a) under REAL rclpy inside the pinned reference image and writes `fixtures/rclpy_reference/<id>.json`
(recorded by `native/tests/differential/record_reference.sh`, re-checked by
`native/tests/test_reference_drift.py`, A6), and (b) under `edubotics_runtime` on every CI leg (ubuntu, windows) where
`native/tests/test_differential.py::test_<id>` compares the PROPERTIES listed, never an exact
interleaving. A scenario imports only `rclpy…` names, so the same file runs on both sides.

| # | Held today by | Named implementation in the engine | Differential scenario and the property compared |
|---|---|---|---|
| R1 | default MutuallyExclusive group serialises `/task/command`, cloud start/stop, the inference tick | `edubotics_runtime/callback_groups.py::MutuallyExclusiveCallbackGroup`, one default group per `Node` (`node.py::Node.default_callback_group`), `executors.py::MultiThreadedExecutor._can_run` | `r01_default_group`: a timer + two services in the default group, `max_concurrency == 1` |
| R2 | collision one-shot timers (no group) serialise with `/task/command` | same default group; the V1 recovery FSM of C5-03 creates its one-shots with no `callback_group=` (AST fence `test_board_collision_fsm.py::test_one_shots_use_the_default_group`) | `r02_oneshot_vs_service`: one-shot timers created inside a service callback never overlap a second service of the default group |
| R3 | the 25 Hz manual-record and leader-teach samplers (no group) never overlap a default-group service | same | `r03_sampler_vs_service`: a 25 Hz default-group timer and a blocking default-group service: `max_concurrency == 1`, and the sampler resumes within one period after the service returns |
| R4 | `_record_cb_group`: record ticks never overlap each other, do overlap `/task/command` | own `MutuallyExclusiveCallbackGroup` instance | `r04_record_group`: timer in own group + service in default group: per-group concurrency 1, cross-group concurrency 2 |
| R5 | `_collision_cb_group`: trip hand-over (guard condition) and 5 Hz watchdog exclusive | `runtime/guard_condition.py::GuardCondition` + timer in one own group | `r05_guard_and_timer_one_group`: `max_concurrency == 1` |
| R6 | status tickers in own groups survive a blocking default-group callback (8 threads) | pool size 8 (`MultiThreadedExecutor(num_threads=8)` honoured), dedicated group scheduling | `r06_ticker_during_block`: 100 ms ticker, 1 s default-group block → max gap ≤ 150 ms; second run with 7 pool threads blocked 1 s each → the ticker still ticks (one free thread). The arm bridge's 20 Hz heartbeat group (C4-09) rests on exactly this property; its own budget tests are `native/tests/test_heartbeat_budget.py` |
| R7 | sensor node on a `SingleThreadedExecutor`: per-source order, one thread, measurable liveness | `executors.py::SingleThreadedExecutor`; per-subscription FIFO (`subscription.py::Subscription._queue`, KEEP_LAST depth) | `r07_single_thread_order`: two publishers (100 Hz, 30 Hz) into one single-threaded node: each topic's sequence numbers strictly increasing, exactly one callback thread id |
| R8 | studio node: three subscriptions on one thread, the picture only on demand | `workflow/studio_camera.py::StudioCamera` unchanged (it already takes `node_factory`, `executor_factory`; it calls `rclpy.create_node`, which the shim serves) | `r08_on_demand_subscription`: create → messages arrive; `destroy_subscription` → none arrive; create again → arrive |
| R9a | BEST_EFFORT depth 32: a burst after a stall arrives complete | subscription queue depth = `QoSProfile.depth`, oldest dropped only when the queue is full | `r09a_burst_after_stall`: 30 messages published while the subscriber's executor is blocked 0.5 s → all 30 delivered in order; 40 messages → the newest 32 |
| R9b | latched + 1 Hz re-publish for late rosbridge subscribers | `publisher.py::Publisher` keeps the last `depth` messages when `durability == TRANSIENT_LOCAL`; replays the newest min(writer depth, reader depth) only to a TRANSIENT_LOCAL reader; a TRANSIENT_LOCAL reader never matches a VOLATILE writer (rclpy: 0 messages, even live) — modelled, or listed in `INTENTIONAL.py` (revision 7); replay on subscribe (in-process and through the rosbridge subset, A5) | `r09b_latched_replay`: late subscriber gets 1 (latched) / 0 (volatile) |
| R9c | `/collision_flag` latched, `False` at boot | OMX only; **retires with the OMX** (C7-07). The V1 has no such topic (C5-03 uses the arm link's teleop freeze) | the QoS it used is R9b's: `r09b_latched_replay` also publishes a latched `Bool False` first and asserts a late subscriber reads `False` (differential); the topic itself retires (Appendix 3) |
| R9d | command-rail publisher created at boot so DDS discovery has matched | **disappears** (in-process bus). Replaced by an ORDER rule: `edubotics_robot.bootstrap` creates the arm bridge's `/leader/joint_trajectory` subscription BEFORE it constructs `PhysicalAIServer` | differential `r18_subscribe_before_publish`: a VOLATILE message published AFTER the subscription exists is delivered, one published before it is lost (both runtimes; real rclpy measured: late VOLATILE subscriber got 0); plus `native/tests/test_bootstrap_order.py::test_rail_subscriber_exists_before_the_node` |
| R9e | `/leader/joint_states` RELIABLE, "safety-load-bearing" | OMX only. V1: replaced by the teleop state (`/edubotics/teleop_state`, C5-02), delivered on the sensor node | differential `r09e_reliable_keep_last`: 200 messages at 100 Hz into a RELIABLE depth-32 subscription on a busy single-threaded node arrive complete and in order while the consumer keeps up (both runtimes); the V1 gate itself: `native/tests/test_teleop_gates.py` (new behaviour, owner decision PLAN §2.4) |
| R10 | guard condition wakes the main executor from the sensor thread | `GuardCondition.trigger()` is thread-safe and coalescing | `r10_guard_from_foreign_thread`: 2 triggers → ≥ 1 and ≤ 2 callbacks, none on the foreign thread |
| R11 | rclpy timer semantics; `TimerManager.start` recreates a stopped timer in the same group | `runtime/timer.py::Timer` (original phase grid, one catch-up, skip missed, self-cancel/destroy, `reset`). **Pacing rule (F-16):** the timer scheduler waits for a deadline with `time.sleep` only (on CPython 3.13 a high-resolution waitable timer on Windows — PLAUSIBLE, CPython's `time` documentation), never with `Event.wait(timeout)` or `Condition.wait(timeout)`, which follow the process's timer resolution; an AST test names the one wait site of the 30 fps record tick's and the 20 Hz heartbeat's path. **INTENTIONAL difference (revision 7, CONFIRMED from rclpy's `node.py::create_timer` and rcl's `time.c`):** rcl's node timers run on the node's ROS clock — system time when sim time is off — and rcl's jump callbacks fire only on a ROS-time override, so a backward wall-clock step stalls every node timer for the length of the step and a forward step gives one call and a re-grid; the runtime's timers run on `time.monotonic()` and do neither. With IDEA-C1 (ADOPTED, revision 7, owner answers 2026-12-06) the vendored executor's only blocking wait is the thin layer's `WaitSet.wait`, which blocks only UNTIMED, woken by a per-context deadline thread that sleeps with `time.sleep` (R11's one wait site; `test_the_timer_path_paces_with_sleep_only` names both) | `r11_timer_grid`, `r11_timer_self_destroy`, `r11_timer_recreate_same_group` (drives the real `timer/timer_manager.py::TimerManager`); `test_runtime_surface.py::test_the_timer_path_paces_with_sleep_only` |
| R12 | `use_global_arguments=False` keeps the extra nodes' names | `rclpy.create_node(name, use_global_arguments=False)` accepted, ignored; names unique per context | differential `r12_node_names`: `rclpy.create_node(n, use_global_arguments=False)` answers a node whose `get_name()` is `n` on both runtimes; plus `native/tests/test_robot_tier_boot.py::test_three_nodes` (exactly `physical_ai_server`, `physical_ai_server_sensors`, `physical_ai_server_studio`) |
| R13 | launch respawn 2 s, s6 down-signal, grace budgets, `os._exit(70)`, uncaught callback exception kills the node | `edubotics_station/supervisor.py::RobotTierSupervisor` (respawn after 2.0 s, exit code 70 included, back-off after 3 exits in 60 s) and the unchanged `_note_sensor_failure` | `r13_exception_propagates` (differential) + `native/tests/test_supervisor.py` + the budget test `native/tests/test_stop_budget.py` (C4-08a: node 30 s < `ROBOT_TIER_STOP_BUDGET_S` 40 s < `STATION_STOP_BUDGET_S` 120 s < `STATION_PARENT_GONE_BUDGET_S` 130 s; it replaces `tests/test_recording_stop_budget.py` at C7-06) |
| R14 | SIGINT → SIG_DFL before `rclpy.init`; `spin()` ends; `finally` finalizes | the shim's `rclpy.init()` starts `runtime/shutdown.py::ControlChannel` (reads the parent's control channel; `shutdown` or EOF → `Context.shutdown()` → every `spin()` and `spin_once()` ends exactly as under rclpy — with IDEA-C1 ADOPTED (revision 7, owner answers 2026-12-06) the vendored `SingleThreadedExecutor` RAISES where rclpy's does, and revision 4's „the runtime never raises on a shutdown" is withdrawn); `main()` in the node file is NOT edited. **Correction (my finding N1):** real rclpy does not always return — a shutdown that lands between `spin()`'s `context.ok()` check and its next wait set raises `RCLError` („the given context is not valid"), which is what failed 2.41.2's opi smoke; `ros_shutdown.ended_by_shutdown` (on `main` since `c34c142e`) treats exactly `ExternalShutdownException` or `RCLError` with the context down as the stop. **Correction (2026-12-02, measured on 7.1.4 / 7.1.11 / 7.1.13):** `MultiThreadedExecutor.spin()` returns (it catches `ExternalShutdownException`) except in the race window where `_rclpy.WaitSet(…)` raises `RCLError` (1 of 120 SIGINTs; 0 of 200 shutdowns from a thread); a `SingleThreadedExecutor` — the sensor loop's and `StudioCamera`'s shape, `spin_once(0.1)` in a loop — RAISES `ExternalShutdownException` whenever the shutdown lands while it waits (20 of 20 when idle, on all three releases), `RCLError` in the race window, and every `spin_once` after the shutdown raises `RCLError` („failed to create timer" when a timeout is given); `ended_by_shutdown` accepted every one of them. With an unchanged `executors.py` (IDEA-C1) the runtime cannot „never raise": `SingleThreadedExecutor._spin_once_impl` does not catch the exception `_wait_for_ready_callbacks` raises | `r14_spin_ends_on_shutdown` (differential: SIGINT under real rclpy ↔ control message under the runtime; property, judged on BOTH sides by the package's own `ros_shutdown.ended_by_shutdown` when that module exists: `spin()` returned, or raised an error that rule accepts; `finally` ran once; the harness — `main()`'s shape — exits 0. IDEA-C1 is ADOPTED (revision 7, owner answers 2026-12-06): the runtime raises exactly where rclpy does and both sides are judged by `ended_by_shutdown` alone — C4-04's condition (c); the stricter „returned, nothing raised" belonged to a self-written scheduler, which only the owner could bring back after a failed condition) + the smoke scenarios `shutdown_control_after_two_episodes`, `shutdown_parent_gone_after_two_episodes` (C4-05b, C5-08) |
| R15 | rosbridge semantics as the Windows product ships them: **rosbridge_server 2.4.2** (the amd64 server image; the Pi image carries 2.7.0 — A5, A6) | `edubotics_robot/rosbridge.py` (A5) | `native/tests/differential/rosbridge_transcript.py` against REAL rosbridge (A5 table) |
| R16 | ROS parameters from the config YAML | `runtime/parameters.py` loads `config/*.yaml`, merges `<node>.ros__parameters`, serves `declare_parameter` / `has_parameter` / `get_parameter(...).value` | `r16_parameters`: the dict `init_ros_params('v1_studio')` builds is equal under both runtimes (the reference side runs the real launch's parameter file list) |
| R17 | ROS clock = wall clock for stamps | `runtime/clock.py::Clock.now()` = `time.time_ns()` for every stamp the node makes itself. **Exception (revision 2, SPEC-B §8.7):** the arm bridge stamps `/joint_states` and `/leader/action` with the ENGINE's `time.monotonic()` (the sample's own time, mapped from board µs by an unchanged `ClockMap`, C4-09 / C5-01), not with the node clock; the only reader of those stamps in the server package is `Communicator`, and React's interpolator absorbs any constant offset (both CONFIRMED) | `r17_clock_is_wall`: `abs(now().nanoseconds − time.time_ns()) < 50 ms` on both |
| R18 | DDS discovery across containers | **disappears**; same order rule as R9d | the same differential scenario `r18_subscribe_before_publish` and `test_bootstrap_order.py` |
| R20 (C4-03) | message classes behave like the generated ones | `edubotics_idl/build.py` | `r20_message_field_types` (C4-03); **an unknown attribute is refused** (`AttributeError`, rclpy's `__slots__` behaviour), so a misspelt field fails as it does under rclpy |
| R21 (C4-05) | `cv_bridge`'s rgb8 decode of a `CompressedImage` (the build-time decode gate of the server image) | `PKG/data_processing/data_converter.py` uses the decode `inference/chunk_engine.py` already has for the cloud path; no `cv_bridge` in the engine | `r21_decode_parity`: the same JPEGs decoded under real `cv_bridge` in the reference image and by the engine are bit-equal (revision 10, owner N8, reviewer D's Q19 and MINOR-3: exact golden hashes of the decoded RGB array and its shape for Q19's product JPEGs, recorded once from the 2.41.9 image's `cv_bridge`; R21's „within 1 level" is gone — reviewer D measured bit-equality across libjpeg-turbo 2.1.5 and 3.0.3 on aarch64 and x86-64 —, and a ±1 tolerance returns only for a platform proven to differ, named in `platform_skips.json` with its measurement; `test_decode_parity.py`, C4-05 acceptance 5) |
| R22 (new, F-16) | rclpy resolves a relative name against the node's namespace | A1 rule 6 | `r22_name_resolution`: a publisher created as `'heartbeat'` reaches a subscriber on `'/heartbeat'` and the reverse, on both runtimes |
| R19 | `get_subscription_count()` as "a browser is attached" and "the arm driver listens" | `Publisher.get_subscription_count()` counts in-process subscriptions PLUS the rosbridge adapter's per-topic browser subscriptions (the adapter registers a bus subscription only while ≥ 1 browser subscribes) | `r19_subscription_count`: 0 → subscribe → 1 → unsubscribe → 0 (both runtimes); plus `test_rosbridge_subset.py::test_browser_subscription_counts` |

**Two properties that are stated, not "fixed"** (owner decision: compatibility layer first):
- The default group stays mutually exclusive across services: a 2–6 s torque switch inside
  `/workflow/start` still blocks `/task/command`, the cloud tick and the 25 Hz samplers. Step 2 may
  change that only with an owner decision.
- An uncaught exception in a callback still ends the process (the robot-tier supervisor restarts it).
  Changing "crash" to "continue" would change behaviour and is not part of this spec.

## A4. What the differential comparison may and may not assert

- Compared: per-group maximum concurrency; per-topic delivery order and counts; timer call times as
  CLASSES (on grid / catch-up / skipped, as defined below); latched replay yes/no; whether an exception leaves
  `spin`; whether a stopped entity fires again.
- Never compared: exact interleavings, thread ids, absolute timings below 5 ms, the starvation count
  of the default-group service. **rclpy's ready order, CONFIRMED from `executors.py::_wait_for_ready_callbacks`
  (identical in 7.1.4, 7.1.11 and 7.1.13; revision 7 — revision 4 called it an ASSUMPTION):** tasks already ready,
  then waitables, then per node — nodes in the executor's `set` order — `for tmr in node.timers … for sub in
  node.subscriptions … for gc in node.guards … for client in node.clients … for srv in node.services`, each in
  creation order; an entity whose group cannot execute is left out of the wait set. Measured: `tmr1, sub1, sub2,
  gc1, srv1, srv2` from the creation order srv1, sub1, timer, gc, sub2, timer, srv2. In a `MultiThreadedExecutor`
  the starvation is a RACE of `beginning_execution` between pool threads (the timer and the service are both yielded
  and submitted, timer first; whichever thread enters first wins, the loser returns without taking its message),
  decided by the interpreter's wake order: on CPython 3.12 the timer won 38–39 times, on 3.13 the service won 10 of
  10 with byte-identical scheduler code (PLAUSIBLE cause: 3.13's new lock implementation). So the native app on
  CPython 3.13 (python-build-standalone ≥ 3.13.18 since OQ-C1, revision 7, owner answers 2026-12-06) differs from
  today's 3.12 images here, with the vendored scheduler too; `r01_default_group` records
  `service_calls_done` on both sides into the report and does not fail on it.
- Timer classes: each call is mapped to the latest grid point at or before it; a call later than half a period is
  a catch-up (revision 7: „on grid ± 5 ms" was broken by real rclpy itself on this host — an idle 20 ms timer was
  late by p50 1.1–4.0 ms, p95 4.5–10.0 ms, max 5.6–10.9 ms).

## A5. The rosbridge subset — contract

**Which rosbridge is the contract (F-5; CONFIRMED, P37 and P38).** The Windows product's server image
is built on `robotis/physical-ai-server:amd64-0.8.2` (`build-images.sh`, unchanged through 2.41.x) and
carries **`ros-jazzy-rosbridge-server 2.4.2`** and **`ros-jazzy-web-video-server 2.1.1`**
(`dpkg-query` in the local amd64 2.38.0 image); the Pi image carries 2.7.0 and 3.1.0 (`dpkg-query` in
the released `-opi:2.41.2` image). The native app replaces the WINDOWS product, so its reference is the
amd64 image. Rows 1–14 below were first measured by me on 2.7.1 in `ros:jazzy-ros-base`
(`scratch/architect-C/probes/rosbridge_reference_client.py`) and re-measured on the shipped 2.4.2 by
the round-1 reviewer (`scratch/review-C/logs/rosbridge_242_product.log`): they hold on all three. The
checked-in transcripts are recorded from the amd64 reference image only (A6).

| # | Client sends | Real rosbridge answered (verbatim) | The subset must |
|---|---|---|---|
| 1 | `call_service` to a service that is not served | `{"op":"service_response","service":"/nope/service","values":"Service /nope/service does not exist","result":false,"id":"c1"}` (on the wire 2.4.2 serialises with `ujson` 5.9.0, which escapes `/` as `\/` — revision 7) | answer **JSON-equal after parsing**, keys in the order op, service, values, result, id, apart from the service name (revision 7: not byte-equal). React's `OLD_IMAGE = /does not exist/i` (`features/cloudInference/robotCalls.js:54`, `features/editDataset/hooks/useDatenCommand.js:20`) reads it |
| 2 | `call_service` with a field missing | the field's IDL default (`"values":{"success":true,"message":"fast"}`) | fill defaults from the IDL, `bool private_mode true` included |
| 3 | a string where a bool belongs | `"values":"std_srvs/SetBool_Request message requires a boolean for field data, but got a <class 'str'>","result":false` | refuse; same text shape `<pkg>/<Type>_Request message requires a <kind> for field <f>, but got a <class '<t>'>`. Revision 7 (2.4.2's `_to_primitive_inst`): a JSON `null` (what `JSON.stringify` makes of NaN) or a list in a primitive field reads `msg is not a primitive type, but a <class 'NoneType'>` / `<class 'list'>`; an int is accepted for a float field, a float or a bool for an int field is refused |
| 4 | an unknown field | `"values":"Message type std_srvs/SetBool_Request does not have a field extra","result":false` | refuse with the same text shape; the existence check comes first: a missing service with a bad field answers „does not exist" (revision 7) |
| 5 | a 1.5 s call, then a fast call 50 ms later | fast answered at 56 ms, slow at 1505 ms | run service calls concurrently and **without a pool bound**: every call is awaited as a task of the adapter's event loop (the reference starts one thread per call, `call_services_in_new_thread = True`), so a ninth slow call never delays a tenth — a „Stopp" among them |
| 6 | `subscribe` to a latched topic | first message after 15 ms | replay the last value on subscribe, before any later message — on EVERY `subscribe` op, also when the client already holds the topic under another id (revision 7, measured: a second roslib Topic subscribed 2.5 s later received the value again; React has two readers of `/edubotics/scene_camera_profile`); the replay passes through the merged throttle/queue handler like any message |
| 7 | one id, `throttle_rate 1000`, `queue_length 1`, on a 100 Hz topic, 2 s | 2 deliveries | ≤ 3 |
| 8 | a second id on the same topic with `throttle_rate 30`, `queue_length 0` | 56 deliveries in 2 s — ONE stream at the min/min of both ids; a `publish` frame has exactly the keys `msg`, `op`, `topic` (no `id`) | one subscription per client and topic, `throttle = min`, `queue = min`, frame keys exactly those three. Rows 7–8 (revision 7): `throttle_rate`, `queue_length` and `fragment_size` must be JSON integers — a float makes 2.4.2 drop the whole subscribe silently („Expected field throttle_rate to be one of (<class 'int'>,)"); React sends only integers |
| 9 | `unsubscribe` the fast id | back to 2 deliveries per 2 s | recompute the merge on every unsubscribe |
| 10 | `advertise` + `publish` on a topic | **accepted silently; the message reached a ROS subscriber** (`CLIENT_PUBLISH_ARRIVED forged`) — the VB-03 hole | **refuse**: `advertise`, `unadvertise`, `publish`, `advertise_service`, `unadvertise_service`, `service_response`, `fragment`, `png`, every action op: no effect on the bus, one WARNING log per client and op, **no** frame back (real rosbridge sends none either: 2.4.2 has no status level — `Protocol.log` only writes the node log and `set_level` is an unknown op; revision 7) |
| 11 | an unknown `op` | no frame to the client; an ERROR line server-side | same: no frame, one log line |
| 12 | `subscribe` with a type to a topic nobody publishes | accepted, no frame | accept silently (e.g. `/edubotics/tower_state`: `ActivationCard` subscribes it on every V1, and on a `legacy` V1 nothing publishes it; or `/gripper/image_raw/compressed` without a wrist camera — revision 7: revision 4's `/training/status` example goes with C4-02) |
| 13 | `subscribe` WITHOUT a type to an unknown topic | no frame; ERROR server-side | same |
| 14 | a frame that is not JSON | no frame; connection stays | same; after 8 malformed frames in 10 s the connection is closed (new, stricter; logged) |

More rows (F-5). The reference column is from the 2.4.2 source in the amd64 image (P38:
`rosbridge_server`, `rosbridge_library/capabilities/call_service.py`, `internal/services.py`,
`internal/message_conversion.py`, `protocol.py`) and, for row 15, the round-1 reviewer's run on it;
**each row gets a transcript case recorded from the reference image before it is asserted** (C4-06).

| # | Client sends | Real rosbridge 2.4.2 | The subset must |
|---|---|---|---|
| 15 | `call_service` to a handler that takes 6 s (roslib 1.4.1 sends no `timeout` field, CONFIRMED) | at 5.0 s (`default_call_service_timeout`, measured 5 026 ms): `{"op":"service_response","service":…,"values":"Timeout exceeded while waiting for service response","result":false,"id":…}`; the handler runs on and its late result is discarded | **INTENTIONAL difference — owner decision R14 (2026-11-28): NO time limit.** The subset answers when the handler returns; React's own per-call timers are the only bound (revision 7, every call site read: 10 s by default — `useRosServiceCaller.js`, `timeoutMs = 10000`, cloud start, activate —; 3 s the cloud stop, 5 s the object catalog, 6 s SimScene's `/workflow/stop`, 8 s `/register_hf_user`, 15 s jog and record, 45 s `homeArm`, 60 s replay). User-visible change, written into `INTENTIONAL.py` and the changelog: a call that takes 5–60 s answers its real result where today's product reports a failure after 5 s while the action goes on — the common case is the manual home glide, which runs inside the jog callback (measured: a 6 s handler answered „Timeout exceeded…" at 5 052 ms through roslib); also `/workflow/start` across the torque assert (about 5.2 s). A `timeout` field a client sends is accepted and ignored |
| 16 | `call_service` to a service that is not served (row 1) — timing | REFUTED in revision 7 (source and probe): `internal/services.py::call_service` raises at once when the name is absent from `get_service_names_and_types()` (17 ms raw, 33 ms through roslib); it waits `server_ready_timeout` = 1.0 s only when the graph lists the name without a server, e.g. a node holds a client for it (1 035 ms) | answer at once in both cases, JSON-equal text (INTENTIONAL for the second case only; in one process a service exists or it does not) |
| 17 | a response or message whose float field is NaN or ±Infinity | `null` for scalars and unbounded sequences (element by element); bare `NaN` / `Infinity` for FIXED-size float arrays, which are numpy-backed and go through `.tolist()` (revision 7, probe with `CameraInfo.k`; no interface React reads has one) | `null` everywhere (never the bare tokens `NaN` / `Infinity`, which `JSON.parse` refuses); the transcript case uses a scalar and an unbounded sequence |
| 18 | a message longer than 1 000 000 characters as JSON (`max_message_size`) | sent as `fragment` ops (`{op, id, data, num, total}`; a 1.2 MB string → 2 fragments). **roslib 1.4.1 has NO `fragment` handling** (`SocketAdapter.handleMessage` knows `publish`, `service_response`, `call_service`, `status`; revision 7, REFUTING revision 4's „which roslib reassembles"): measured, 0 callbacks for six 1.2 MB messages, so today's page never receives such a message. The limit is the node default 1 000 000 because the bringup launch starts `rosbridge_websocket` with no parameters (the launch XML's 10 000 000 does not apply) | send it as ONE frame (INTENTIONAL, and user-visible: a message over 1 000 000 characters now reaches the page, where today it is lost); one transcript case with a 1.2 MB string |
| 19 | `call_service` with positional `args` (a JSON list) | mapped onto the request's fields in declaration order by `dict(zip(fields, args, strict=False))`: a LONGER list is accepted and its extras dropped (`[false,"extra",3]` on `SetBool` → `result: true`), and a non-list `args` is treated as no args (revision 7, REFUTING „refused") | same; React never sends positional args (`ROSLIB.ServiceRequest` is always an object) |
| 20 | a `uint8[]` or `char[]` field | base64 text (`sensor_msgs/CompressedImage.data`); `builtin_interfaces/Time` is `{"sec","nanosec"}` (`utils/jointStateInterpolator.js` reads it) | same for every array-of-bytes type the served interfaces contain |
| 21 | `subscribe` with `compression` other than `none` (roslib 1.4.1 always sends `"none"`, CONFIRMED) | `png` / `cbor` / `cbor-raw` honoured | treat as `none` and log one WARNING per client (INTENTIONAL; no shipped client asks for it) |
| 22 | two subscriptions of one client to one topic under the two type spellings. Revision 7: on the WIRE React never sends `std_msgs/String` (all 18 non-test occurrences of that spelling are comments; it sends `std_msgs/msg/String` only — 9 literals for 11 topics); the real two-spelling case is `sensor_msgs/CompressedImage` (`CameraFeedOverlay.jsx`, `LeaderToggle.jsx`) against `sensor_msgs/msg/CompressedImage` (`useCameraLiveness.js`), all on `/scene/image_raw/compressed` (P52's count was of the source text, not the wire) | ONE stream (probe: 3 frames per 2.5 s); a `std_msgs/String` subscribe on a latched `msg/String` topic got its replay with no conflict; on `call_service` the `type` field is ignored — the type comes from the graph (a wrong or missing type still returned `result: true`) | the two spellings are one type everywhere: subscribe, the min/min merge of row 8; on `call_service` the subset ignores `type` too |
| 23 | `queue_length = 0` with `throttle_rate > 0`; `queue_length > 0` | a leading-edge throttle; a FIFO of the newest N, at most one per interval | same |

**Never latch `/task/status`** (both publishers are VOLATILE: `communication/communicator.py::init_publishers`
depth `PUB_QOS_SIZE`, `safety/collision_monitor.py`; VERIFICATION §6 A4): the transcript case
`task_status_is_not_replayed` subscribes 1 s after an idle tick and must receive nothing until the next tick.

**Authentication** is not the adapter's: it listens on an internal loopback port and accepts a connection
only with the station's internal secret header (C4-06/C4-07). It keeps no notion of users.

## A6. The reference image and how fixtures are recorded

- Canonical reference: the released AMD64 server image of the WSL product at the cut, pinned by DIGEST
  in `native/tests/differential/REFERENCE_IMAGE` (one line, `ghcr.io/svendanilborodun/physical-ai-server@sha256:…`;
  the coder resolves the digest of the newest released `2.41.x` tag — at least `2.41.9`, the release `release/2.41`
  is cut from (Q1-E; revision 7: 2.41.4's calibration-preview publisher and `HandheldView.jsx` exist only from 2.41.4 on) —
  with `docker buildx imagetools inspect`, and records the command output AND the image's `dpkg-query -W
  ros-jazzy-rosbridge-server ros-jazzy-web-video-server ros-jazzy-rclpy ros-jazzy-rcl` plus the sha256 of
  `rclpy/{executors,callback_groups,task,waitable}.py` in the commit message — revision 7: the pinned amd64 base
  `robotis/physical-ai-server:amd64-0.8.2` carries rclpy **7.1.4** / rcl **9.2.7** (CONFIRMED by `dpkg-query` in the
  local 2.38.0 image; no later layer touches `/opt/ros`), the Pi base 7.1.11, `ros:jazzy-ros-base` 7.1.13 — three
  different schedulers (`executors.py` 919 / 1 037 / 1 083 lines)). It contains real rclpy, **rosbridge_server 2.4.2, web_video_server 2.1.1** (CONFIRMED on the
  2.38.0 image of the same base pin, P37) and the real node, so the runtime scenarios, the rosbridge
  transcript and (C4-06 onwards) the characterisation transcripts all come from what Windows schools
  run. **The 2.41.x amd64 image was not pulled by me** (7 GB): that it carries 2.4.2 is PLAUSIBLE from
  the unchanged base pin; C4-04's first step records it, and a different version there is a finding to
  report before anything is recorded.
- Development reference on a workstation: `ros:jazzy-ros-base` + `apt-get install ros-jazzy-rosbridge-server`
  (what I ran; rosbridge 2.7.1). It may be used to iterate; it is never the checked-in fixture's source.
- `record_reference.sh` runs every scenario in the image, writes one JSON per scenario with the image
  digest inside, and refuses to write when the working tree is dirty outside `fixtures/`.
- The reference re-check is a TEST, `native/tests/test_reference_drift.py` (C4-04), not a job: it
  pulls the pinned image with the runner's own Docker, re-records into a temp dir and fails when a
  property differs from the checked-in fixture (drift of the reference itself, or a fixture that was
  never recorded from it). It runs only with `EDUBOTICS_REFERENCE_CHECK=1`, which the Linux leg of
  C4-01's workflow sets when a pull request touches `native/engine/edubotics_runtime/**`,
  `native/engine/compat_ros/**`, `native/engine/edubotics_robot/rosbridge.py`,
  `native/tests/differential/**` or the fixtures (the `changes` job's `differential` output), and on a
  dispatch; everywhere else it is skipped with that reason and `test_differential.py` alone runs.
  The workflow file is written once, in C4-01 (owner R13); no later package adds a job to it.

## A7. Characterisation transcripts (system level)

Recorded against the reference image's REAL node through its REAL rosbridge, with no hardware
(`EDUBOTICS_ROBOT_TYPE=v1_studio`, simulator runs, synthetic camera and joint publishers written as
rclpy scripts under `native/tests/characterisation/sources/`), normalised (volatile fields masked,
timings in classes), then replayed against the native robot tier with the arm simulator.

| Id | Scenario | Added by |
|---|---|---|
| `t01_idle_connect` | connect, heartbeat cadence, idle identity tick (`robot_type`, `robot_profile`, `capabilities_json` keys), `/edubotics/signal_status` shape, latched topics replayed, `/task/status` not replayed | C4-06 |
| `t02_sim_program` | `/workflow/start` with a `sim` sibling, `/workflow/status` sequence, `/sim/joint_states` stamps increasing, `/workflow/stop` reset | C4-06 |
| `t03_hf_token` | `/register_hf_user` set / same again / clear / malformed; `/edubotics/hf_token_state` fields | C5-06 |
| `t04_record_refusals` | `/task/command` START without sources → the German data-gate error after 5 s; FINISH before a dataset | C5-01 |
| `t05_daten_commands` | `/daten/command` `state`, `link`, an unknown action; `/edubotics/daten_state` | C5-05 |
| `t06_calibration_legacy` | `/calibration/status`, `/calibration/start` with an unknown step, `/calibration/start handheld_skip_spot` without a run (`HANDHELD_NOT_RUNNING_DE`; revision 8), the state topic under no statement | C4-11 |
| `t07_manual_refusals` | `/workshop/jog` out of range, `/workshop/hand_guide` without joints, `/workshop/capture_pose` | C6-01 |
| `t08_code_run_refusal` | `/workflow/start` with `language: python` and no runner → the German `runner_down` sentence | C6-02 |

Every difference between the reference and the engine is either a defect or one entry of
`native/tests/characterisation/INTENTIONAL.py` (a dict `id → reason`, the `blocklyConformance`
pattern); an unused entry fails the test. The entries known today: the capability flags of `v1_studio`
(C5-01), the removed services and topic (C4-02), `/edubotics/teleop_state` (C5-02), A5's five
(row 15: no call time limit, owner R14; row 16: the missing-service answer comes at once also where the graph lists
a client-only name; row 18: no fragmentation — the reference fragments and roslib 1.4.1 drops fragments, the subset
delivers; row 21: `compression` treated as `none`; row 14: the connection closes after 8 malformed
frames in 10 s), and the MJPEG source's three (revision 7, revision 9; Appendix 4 B3): `mjpeg_waits_for_first_frame`
(a stream opened before its topic has a publisher waits; web_video_server 2.1.1 falls back to its mjpeg streamer and
ends after ~0.5 s with no frame) and `mjpeg_only_ros_compressed` (any other `type` is 404; web_video_server answers
`mjpeg`, `png`, `vp8`, `vp9`, `h264` with 200) and `mjpeg_max_fps` (revision 9, owner OD-CAM-5: at most `max_fps`
parts a second per stream, default 15, a URL `max_fps` of 1–30, the newest frame by the rule of C4-06; the reference
streams at the topic's rate). Revision 8: `mjpeg_topic_percent_decoded` and
`mjpeg_best_effort_preview` are gone — React sends the topic raw since 2.41.9 and the node publishes the preview
RELIABLE since 2.41.7, so at the cut `v2.41.9` neither differs from the reference. Where the reference streams (a publisher exists), it passes the frames
through byte-equal (20 of 20 parts), and `quality`, `default_transport` and `t` matter only in its fallback.
