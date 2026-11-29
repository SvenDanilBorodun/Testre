import pathlib
p = pathlib.Path('SPEC-C-appendix-compat-runtime.md')
t = p.read_text(encoding='utf-8')
def rep(old, new, count=1):
    global t
    assert t.count(old) == count, (t.count(old), old[:80])
    t = t.replace(old, new)

rep("""---

## A1. Why a runtime with the SAME import names (decision)""",
"""**Revision 4 (2026-11-28, review fold; main file §14).** A1: the surface scan's roots, the logging rule and
the name-resolution rule (F-16), one more served import (`ros_shutdown.py`, my own finding N1). A3: R14's
property corrected (real rclpy may raise on a shutdown), R11's pacing rule, a new scenario r22. A5: the
reference is the amd64 image's rosbridge **2.4.2**, nine more contract rows, and owner R14's one
INTENTIONAL difference (no call time limit) (F-5). A6: the version sentence corrected; the job runs on
`main` (R13).

---

## A1. Why a runtime with the SAME import names (decision)""")

rep("""   needed** by C4-02: `rosbag_recorder.srv.SendCommand` (`communication/communicator.py:60`, a hard
   module-top import, CONFIRMED) and `cv_bridge.CvBridge` (`data_processing/data_converter.py:24`,
   replaced in C4-05).""",
"""   needed** by C4-02: `rosbag_recorder.srv.SendCommand` (`communication/communicator.py:60`, a hard
   module-top import, CONFIRMED) and `cv_bridge.CvBridge` (`data_processing/data_converter.py:24`,
   replaced in C4-05). **One more, pending on `main`** (my finding N1, CONFIRMED on the working tree,
   branch `fix/sigint-spin-race`, one commit past `main`): `ros_shutdown.py::shutdown_error_types` imports,
   inside a function and inside `try`, `rclpy.executors.ExternalShutdownException` and
   `rclpy.impl.implementation_singleton.rclpy_implementation` and reads `rclpy_implementation.RCLError`;
   `main()`, `_sensor_loop`, `StudioCamera._spin_loop` and the record smoke's child call
   `ros_shutdown.ended_by_shutdown(error, rclpy.ok)`. The shim serves it honestly:
   `rclpy/impl/implementation_singleton.py` exposes an object `rclpy_implementation` whose `RCLError` is
   an `Exception` subclass the runtime itself never raises (R14). C4-04 re-runs the import scan on its
   own base and serves what it finds; a line that is not in this rule fails `test_runtime_surface.py`.""")

rep("""   A call outside this table raises `NotImplementedError` naming the attribute (never a silent no-op), and
   `native/tests/test_runtime_surface.py` AST-scans the server package for attribute calls on the shimmed
   names and fails on any the runtime does not implement.""",
"""   A call outside this table raises `NotImplementedError` naming the attribute (never a silent no-op), and
   `native/tests/test_runtime_surface.py` AST-scans for attribute calls on the shimmed names and fails on
   any the runtime does not implement. **Its scan roots are the server package AND every file of
   `edubotics_sources.py`** (F-16): the arm-container files the native app imports as libraries or
   subclasses (`feetech_arm_node.py`, `activation_agent.py`, `camera_ingest_node.py`) call
   `get_clock().now().to_msg()` and import `rclpy`, `rclpy.node`, `rclpy.qos`, `sensor_msgs`, `std_msgs`,
   `std_srvs`, `trajectory_msgs` — all served today (CONFIRMED by grep), but only a scan keeps it so.
   The same test counts the call sites of shimmed names per root and records them in
   `native/tests/fixtures/shim_callers.json`; **from C5-10 on the count may only fall** (the shim has an
   end, C7-08, and nothing new is written against it).""")

rep("""   never blocks when called from a thread that is not an executor worker (the arm link's reader
   thread publishes `/joint_states` and `/leader/action`). The executor gives NO group a reserved
   worker and NO priority: spec B's heartbeat (SPEC-B §8.5) must stop when every worker is stuck.""",
"""   never blocks when called from a thread that is not an executor worker (the arm link's reader
   thread publishes `/joint_states` and `/leader/action`). The executor gives NO group a reserved
   worker and NO priority: spec B's heartbeat (SPEC-B §8.5) must stop when every worker is stuck.
5. **Logging (F-16).** The package calls `get_logger()` 289 times. The shim's logger has rclpy's methods
   (`debug`, `info`, `warn`, `warning`, `error`, `fatal`) and nothing else — none of rclpy's keyword
   options (`throttle_duration_sec`, `once`, `skip_first`) is used by the package (CONFIRMED by both
   reviews' scans), so passing one raises `TypeError`. **Severity:** INFO and above are emitted, DEBUG is
   dropped (rclpy's default). **Sink:** one line per record on the robot tier's `stderr`, in rclpy's
   console shape `[LEVEL] [<node name>]: <text>`; a record never raises into its caller and never blocks
   (a bounded queue of 2 000 lines; an overflow is counted and reported as one line). **Where a line
   goes** is the STATION's decision (Appendix 4 B1.3): every line of every child goes to the rotating
   English log `<user root>\\logs\\<process>.log`; a line whose text carries one of the German Protokoll
   markers the product already uses (`[FEHLER]`, `[WARNUNG]`, `[STOPP]`, `[DATEN]`, `[CLOUD]`,
   `[TECHNIK]`, the list is `edubotics_station/protokoll.py::MARKERS`) also goes into the Protokoll
   ring that `GET /api/system/protokoll` serves. `print()` output of the package (it exists, CLAUDE.md)
   takes the same road through `stdout`, which is always a pipe (`spawn_child`).
6. **Name resolution (F-16).** The node's namespace is `/`. A topic or service name without a leading
   `/` is resolved against it — `create_publisher(Empty, 'heartbeat', …)` IS `/heartbeat`, the one
   relative name the package has (CONFIRMED, `physical_ai_server.py` line 1175) — and a name with a
   leading `/` is taken as it is. `~` names, `rosservice://` URLs and remapping are not used and raise
   `NotImplementedError`. Fenced by the differential scenario `r22_name_resolution`.""")

rep("""| R11 | rclpy timer semantics; `TimerManager.start` recreates a stopped timer in the same group | `runtime/timer.py::Timer` (original phase grid, one catch-up, skip missed, self-cancel/destroy, `reset`) | `r11_timer_grid`, `r11_timer_self_destroy`, `r11_timer_recreate_same_group` (drives the real `timer/timer_manager.py::TimerManager`) |""",
"""| R11 | rclpy timer semantics; `TimerManager.start` recreates a stopped timer in the same group | `runtime/timer.py::Timer` (original phase grid, one catch-up, skip missed, self-cancel/destroy, `reset`). **Pacing rule (F-16):** the timer scheduler waits for a deadline with `time.sleep` only (on CPython 3.13 a high-resolution waitable timer on Windows — PLAUSIBLE, CPython's `time` documentation), never with `Event.wait(timeout)` or `Condition.wait(timeout)`, which follow the process's timer resolution; an AST test names the one wait site of the 30 fps record tick's and the 20 Hz heartbeat's path | `r11_timer_grid`, `r11_timer_self_destroy`, `r11_timer_recreate_same_group` (drives the real `timer/timer_manager.py::TimerManager`); `test_runtime_surface.py::test_the_timer_path_paces_with_sleep_only` |""")

rep("""| R14 | SIGINT → SIG_DFL before `rclpy.init`; `spin()` returns; `finally` finalizes | the shim's `rclpy.init()` starts `runtime/shutdown.py::ControlChannel` (reads the parent's control pipe; `shutdown` or EOF → `Context.shutdown()` → every `spin()` returns); `main()` in the node file is NOT edited | `r14_spin_returns_on_shutdown` (differential: SIGINT under real rclpy ↔ control message under the runtime; property: `spin()` returns without an exception, `finally` runs once) + the smoke scenarios `shutdown_control_after_two_episodes`, `shutdown_parent_gone_after_two_episodes` (C5-08) |""",
"""| R14 | SIGINT → SIG_DFL before `rclpy.init`; `spin()` ends; `finally` finalizes | the shim's `rclpy.init()` starts `runtime/shutdown.py::ControlChannel` (reads the parent's control channel; `shutdown` or EOF → `Context.shutdown()` → every `spin()` and `spin_once()` RETURNS, the runtime never raises on a shutdown); `main()` in the node file is NOT edited. **Correction (my finding N1):** real rclpy does not always return — a shutdown that lands between `spin()`'s `context.ok()` check and its next wait set raises `RCLError` („the given context is not valid"), which is what failed 2.41.2's opi smoke; the pending fix `ros_shutdown.ended_by_shutdown` treats exactly `ExternalShutdownException` or `RCLError` with the context down as the stop | `r14_spin_ends_on_shutdown` (differential: SIGINT under real rclpy ↔ control message under the runtime; property, judged on BOTH sides by the package's own `ros_shutdown.ended_by_shutdown` when that module exists: `spin()` returned, or raised an error that rule accepts; `finally` ran once; the harness — `main()`'s shape — exits 0. The runtime side additionally asserts "returned, nothing raised") + the smoke scenarios `shutdown_control_after_two_episodes`, `shutdown_parent_gone_after_two_episodes` (C4-05b, C5-08) |""")

rep("""| R15 | rosbridge 2.7.x semantics | `edubotics_robot/rosbridge.py` (A5) | `native/tests/differential/rosbridge_transcript.py` against REAL rosbridge (A5 table) |""",
"""| R15 | rosbridge semantics as the Windows product ships them: **rosbridge_server 2.4.2** (the amd64 server image; the Pi image carries 2.7.0 — A5, A6) | `edubotics_robot/rosbridge.py` (A5) | `native/tests/differential/rosbridge_transcript.py` against REAL rosbridge (A5 table) |""")

rep("""| R19 | `get_subscription_count()` as "a browser is attached" and "the arm driver listens" |""",
"""| R20 (C4-03) | message classes behave like the generated ones | `edubotics_idl/build.py` | `r20_message_field_types` (C4-03); **an unknown attribute is refused** (`AttributeError`, rclpy's `__slots__` behaviour), so a misspelt field fails as it does under rclpy |
| R22 (new, F-16) | rclpy resolves a relative name against the node's namespace | A1 rule 6 | `r22_name_resolution`: a publisher created as `'heartbeat'` reaches a subscriber on `'/heartbeat'` and the reverse, on both runtimes |
| R19 | `get_subscription_count()` as "a browser is attached" and "the arm driver listens" |""")

rep("""## A5. The rosbridge subset — contract, measured on real rosbridge_server 2.7.1 — CONFIRMED

Probe: `scratch/architect-C/probes/rosbridge_reference_client.py` against
`ros2 launch rosbridge_server rosbridge_websocket_launch.xml` in `ros:jazzy-ros-base`
(`ros-jazzy-rosbridge-server 2.7.1-1noble.20261106.004036`; the shipped images carry 2.7.0 per
`pi_agent/constants.py` — the canonical reference for C4-06 is the released server image, see A6).""",
"""## A5. The rosbridge subset — contract

**Which rosbridge is the contract (F-5; CONFIRMED, P37 and P38).** The Windows product's server image
is built on `robotis/physical-ai-server:amd64-0.8.2` (`build-images.sh`, unchanged through 2.41.x) and
carries **`ros-jazzy-rosbridge-server 2.4.2`** and **`ros-jazzy-web-video-server 2.1.1`**
(`dpkg-query` in the local amd64 2.38.0 image); the Pi image carries 2.7.0 and 3.1.0 (`dpkg-query` in
the released `-opi:2.41.2` image). The native app replaces the WINDOWS product, so its reference is the
amd64 image. Rows 1–14 below were first measured by me on 2.7.1 in `ros:jazzy-ros-base`
(`scratch/architect-C/probes/rosbridge_reference_client.py`) and re-measured on the shipped 2.4.2 by
the round-1 reviewer (`scratch/review-C/logs/rosbridge_242_product.log`): they hold on all three. The
checked-in transcripts are recorded from the amd64 reference image only (A6).""")

rep("""| 5 | a 1.5 s call, then a fast call 50 ms later | fast answered at 56 ms, slow at 1505 ms | run service calls concurrently (bounded pool, default 8) |""",
"""| 5 | a 1.5 s call, then a fast call 50 ms later | fast answered at 56 ms, slow at 1505 ms | run service calls concurrently and **without a pool bound**: every call is awaited as a task of the adapter's event loop (the reference starts one thread per call, `call_services_in_new_thread = True`), so a ninth slow call never delays a tenth — a „Stopp" among them |""")

rep("""Also required (PLAUSIBLE from the upstream source read in research/01 §2.8, each gets a transcript case
recorded from the reference before it is asserted): `queue_length = 0` with `throttle > 0` is a
leading-edge throttle; `queue_length > 0` is a FIFO of the newest N, at most one per interval;
`uint8[]` travels as base64 (`sensor_msgs/CompressedImage.data`); no server-side call timeout.""",
"""More rows (F-5). The reference column is from the 2.4.2 source in the amd64 image (P38:
`rosbridge_server`, `rosbridge_library/capabilities/call_service.py`, `internal/services.py`,
`internal/message_conversion.py`, `protocol.py`) and, for row 15, the round-1 reviewer's run on it;
**each row gets a transcript case recorded from the reference image before it is asserted** (C4-06).

| # | Client sends | Real rosbridge 2.4.2 | The subset must |
|---|---|---|---|
| 15 | `call_service` to a handler that takes 6 s (roslib 1.4.1 sends no `timeout` field, CONFIRMED) | at 5.0 s (`default_call_service_timeout`, measured 5 026 ms): `{"op":"service_response","service":…,"values":"Timeout exceeded while waiting for service response","result":false,"id":…}`; the handler runs on and its late result is discarded | **INTENTIONAL difference — owner decision R14 (2026-11-28): NO time limit.** The subset answers when the handler returns; React's own 10 s timer (`useRosServiceCaller.js`, `timeoutMs = 10000`) is the only bound. User-visible change, written into `INTENTIONAL.py` and the changelog: a call that takes 5–10 s (the spec's own examples: `/workflow/start` across the torque assert, about 5.2 s; a torque switch with a recovery) answers its real result where today's product reports a failure after 5 s while the action goes on. A `timeout` field a client sends is accepted and ignored |
| 16 | `call_service` to a service that is not served (row 1) — timing | the answer of row 1 comes after `server_ready_timeout` = 1.0 s (`wait_for_service`) | answer at once, byte-equal text (INTENTIONAL: timing class only; in one process a service exists or it does not) |
| 17 | a response or message whose float field is NaN or ±Infinity | sent as JSON `null` | same (never the bare tokens `NaN` / `Infinity`, which `JSON.parse` refuses) |
| 18 | a message longer than 1 000 000 characters as JSON (`max_message_size`) | sent as `fragment` ops, which roslib reassembles | send it as ONE frame (INTENTIONAL: the subset never fragments; roslib takes a frame of any size); one transcript case with a 1.2 MB string |
| 19 | `call_service` with positional `args` (a JSON list) | mapped onto the request's fields in declaration order | same; a list longer than the field count is refused with the reference's text |
| 20 | a `uint8[]` or `char[]` field | base64 text (`sensor_msgs/CompressedImage.data`) | same for every array-of-bytes type the served interfaces contain |
| 21 | `subscribe` with `compression` other than `none` (roslib 1.4.1 always sends `"none"`, CONFIRMED) | `png` / `cbor` / `cbor-raw` honoured | treat as `none` and log one WARNING per client (INTENTIONAL; no shipped client asks for it) |
| 22 | two subscriptions of one client to one topic, typed `std_msgs/String` and `std_msgs/msg/String` (React uses both spellings, CONFIRMED by round 1) | ONE stream (the reviewer's row 16) | the two spellings are one type everywhere: subscribe, call, the min/min merge of row 8 |
| 23 | `queue_length = 0` with `throttle_rate > 0`; `queue_length > 0` | a leading-edge throttle; a FIFO of the newest N, at most one per interval | same |""")

rep("""- Canonical reference: the released server image of 2.41.x, pinned by DIGEST in
  `native/tests/differential/REFERENCE_IMAGE` (one line, `ghcr.io/svendanilborodun/physical-ai-server@sha256:…`
  for amd64; the coder resolves the digest of tag `2.41.0` with `docker buildx imagetools inspect` and
  records the command output in the commit message). It contains real rclpy, rosbridge_server 2.7.0 and
  the real node, so the runtime scenarios, the rosbridge transcript and (C4-06 onwards) the
  characterisation transcripts all come from what schools run. **Not pulled by me** (7 GB, amd64 on an
  arm64 host): PLAUSIBLE that it runs the scenario scripts; the first step of C4-04 proves it.""",
"""- Canonical reference: the released AMD64 server image of the WSL product at the cut, pinned by DIGEST
  in `native/tests/differential/REFERENCE_IMAGE` (one line, `ghcr.io/svendanilborodun/physical-ai-server@sha256:…`;
  the coder resolves the digest of tag `2.41.3` — the release `release/2.41` is cut from — or the newest
  `2.41.x` that exists then, with `docker buildx imagetools inspect`, and records the command output AND
  the image's `dpkg-query -W ros-jazzy-rosbridge-server ros-jazzy-web-video-server` in the commit
  message). It contains real rclpy, **rosbridge_server 2.4.2, web_video_server 2.1.1** (CONFIRMED on the
  2.38.0 image of the same base pin, P37) and the real node, so the runtime scenarios, the rosbridge
  transcript and (C4-06 onwards) the characterisation transcripts all come from what Windows schools
  run. **The 2.41.x amd64 image was not pulled by me** (7 GB): that it carries 2.4.2 is PLAUSIBLE from
  the unchanged base pin; C4-04's first step records it, and a different version there is a finding to
  report before anything is recorded.""")

rep("""- Job `compat-differential` of `native/ci/native-proof.yml` (ubuntu; on `main` once C4-01b has landed): pulls the pinned image, re-records into a temp dir and fails
  when a property differs from the checked-in fixture (drift of the reference itself), then runs
  `pytest native/tests/test_differential.py`.""",
"""- Job `compat-differential` of `.github/workflows/native-proof.yml` (ubuntu; on `main` from C4-01, owner
  R13): pulls the pinned image, re-records into a temp dir and fails when a property differs from the
  checked-in fixture (drift of the reference itself), then runs `pytest native/tests/test_differential.py`.
  It runs when a pull request touches `native/engine/edubotics_runtime/**`, `native/engine/compat_ros/**`,
  `native/engine/edubotics_robot/rosbridge.py`, `native/tests/differential/**` or the fixtures, and by
  hand (`workflow_dispatch`).""")

rep("""`native/tests/characterisation/INTENTIONAL.py` (a dict `id → reason`, the `blocklyConformance`
pattern); an unused entry fails the test. The entries known today: the capability flags of `v1_studio`
(C5-01), the removed services and topic (C4-02), `/edubotics/teleop_state` (C5-02).""",
"""`native/tests/characterisation/INTENTIONAL.py` (a dict `id → reason`, the `blocklyConformance`
pattern); an unused entry fails the test. The entries known today: the capability flags of `v1_studio`
(C5-01), the removed services and topic (C4-02), `/edubotics/teleop_state` (C5-02), and A5's five
(row 15: no call time limit, owner R14; row 16: the missing-service answer comes at once; row 18: no
fragmentation; row 21: `compression` treated as `none`; row 14: the connection closes after 8 malformed
frames in 10 s).""")
p.write_text(t, encoding='utf-8')
print('ok')
