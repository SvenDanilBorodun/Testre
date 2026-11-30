import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ---------- C4-09 ----------
d.rep("""- **Summary.** Write `native/engine/edubotics_robot/arm_bridge/` against spec B's seam contract as
  revised on 2026-11-25 (SPEC-B §8.2–§8.8; `edubotics_armlink.client.ArmLinkClient`).""",
"""- **Summary.** Write `native/engine/edubotics_robot/arm_bridge/` against spec B's seam contract as its
  revision 4 states it (SPEC-B §8.2–§8.11; the terms used below are `scratch/fold-seam.md`'s, status
  FINAL; `edubotics_armlink.client.ArmLinkClient`).""")
d.rep("""  - `state.py` — `on_follower` runs on the client's reader thread and only maps, builds and
    publishes (the runtime's `publish` is a non-blocking enqueue): `t = clock.map(arrival_mono_ns /
    1e9, board_us / 1e6)` with ONE unchanged `capture_timeline.ClockMap` instance (SPEC-B §8.7),
    replaced by a fresh instance when `on_event` reports `boot` or `on_link_state` reports a
    reconnect (the same thread).""",
"""  - `state.py` — `on_follower` runs on the client's reader thread and only maps, builds and
    publishes (the runtime's `publish` is a non-blocking enqueue): `t = clock.map(arrival_mono_ns /
    1e9, board_us / 1e6)` with ONE unchanged `capture_timeline.ClockMap` instance (SPEC-B §8.7).
    **It is replaced by a fresh instance exactly by spec B's rule (seam §2):** (a) a sample whose
    `boot_id` (random per board boot, in every `FollowerSample`) differs from the previous sample's,
    (b) a sample whose `board_us` is lower than the previous sample's, (c) `on_link_state` reporting
    the follower leave `ok` and return. The arm link delivers `on_event(boot)` before the first sample
    of a new `boot_id`; the bridge does not key the reset on the event. **A read in which a servo did
    not answer never arrives** (seam §3: a sample with a non-zero `missed_mask` is not delivered as
    `on_follower`, so no frozen angle reaches the engine; the recorder simply sees a follower gap); the
    bridge reads the arm link's count (`Health.partial_samples`, `client.stats()['partial_samples']`)
    and puts it into the station's `/status.arm.partial_samples` and, when it rose, into one English
    log line per 10 s.""")
d.rep("""    Inference (the server node's `on_inference` is true): the FIRST message of a run switches the
    board to `mode('setpoint')`, every message's last point is one `setpoint(q)` (which never blocks,
    §8.9), and the board STAYS in `setpoint` for the whole run:""",
"""    Inference (the server node's `on_inference` is true): the FIRST message of a run switches the
    board to `mode('setpoint')`, every message's last point is one `setpoint(q)` (which never blocks,
    §8.9). **`q` is built BY NAME (F-18):** `setpoint(q_rad)` takes the six values in the follower
    order `joint1 … joint5, RL_joint`, so the bridge maps `positions` through the message's own
    `joint_names`; a message that does not name exactly those six joints, or carries a non-finite
    value, sends nothing and ends the run through the same one-shot as `setpoint_lost` (below) with
    `CLOUD_BAD_ACTION_DE` („Die Cloud-Inferenz wurde beendet, weil eine Aktion nicht zu diesem Roboter
    passt. Bitte starte die Inferenz neu.") — never a positional guess. The board STAYS in `setpoint`
    for the whole run:""")
d.rep("""    entry on the latched `/edubotics/arm_events` and the code's `sentence_de` as a `/task/status`
    notice, at most one per code per 5 s.""",
"""    entry on the latched `/edubotics/arm_events` and the code's `sentence_de` as a `/task/status`
    notice, at most one per code per 5 s. The same holds for the refusals spec B's revision 4 added:
    `link_stale` (a rail message before the session's first heartbeat or 1.0 s after the last) and
    `traj_too_large` (a rail message over 1 MiB of IPC payload: refused before it is sent, the running
    trajectory continues).""")
d.rep("""    the profile statement T6; in this package the sequence is `home` only, and nothing starts it but
    the student's press: the `EDUBOTICS_REQUIRE_ACTIVATION=0` rollback does not exist in the native
    app, owner Q-C6),""",
"""    the profile statement T6; in this package the sequence is `home` only, and nothing starts it but
    the student's press: the `EDUBOTICS_REQUIRE_ACTIVATION=0` rollback does not exist in the native
    app, owner Q-C6. **A kit without a leader is an ordinary kit (owner R6):** the arm link's verdict
    `follower='ok', leader='absent'` (`leader_absent`) is no error, activation ends `active` after
    `home`, and `has_leader` — in the station's `/roboter-studio/status` and `/status.arm.leader` —
    is that verdict, kept current by `leader_ok` / `leader_lost`),""")
d.rep("""  The STATION starts the arm-link process (`python -I -m edubotics_armlink --ipc <address> …`, the
  authkey on its first stdin line) and hands address and key to the robot tier on the robot tier's
  stdin; a scan with the robot tier down uses a short-lived arm-link process of its own (`connect`,
  `firmware_info`, `shutdown`), because the arm link serves one client at a time.""",
"""  **The boot energise and its retry (F-18; seam §9).** The bridge energises by itself — motionless,
  the board seeds `Goal = Present` — once at robot-tier start, from its first `tick` after the executor
  spins, and once more each time the board's probe heals (`kernel_state` leaves `PROVISION_FAULT` or
  `BUS_SILENT` into `LIMP`) until the student's first activation. A refusal follows the driver's rule:
  the retryable codes `read`, `read_after_energise`, `not_probed` and `busy` are tried
  `BOOT_ENERGISE_ATTEMPTS` = 3 times `BOOT_ENERGISE_RETRY_S` = 1.0 s apart (the driver's
  `BOOT_TORQUE_ON_ATTEMPTS` / `…_RETRY_S`); the physical codes `edge` and `wrongway` are shown at once
  and never retried (their sentence asks to move the joint); `provision_fault` (with its sub-code's
  sentence) and `bad_mode` wait for the probe. A refusal that stands is shown where the student looks:
  the follower row of the System page (`/status.arm.follower`) and the activation state's `reason`,
  with spec B's sentence unchanged; **`/edubotics/activate` is refused with that sentence until an
  energise has succeeded** (it tries one itself first). After an `idle_torque_off` latch the bridge
  does NOT energise by itself: the student's activation does.
  **The arm link's process and pipe are the station's (seam §1).** The station creates one
  pre-connected duplex pipe, starts the arm link first (`python -I -m edubotics_armlink --ipc-handle
  <int> …`), then the robot tier with the other end (its number in the tier's `argv`:
  `ArmLinkClient.from_handle(<int>)`), and closes its own copies; there is no pipe name and no authkey.
  One client per arm-link process. `native/engine/edubotics_station/arm_fallback.py` is the station's
  OWN short-lived client (`ArmLinkClient.from_connection`, a NEW arm-link process each time), used
  only while no robot tier holds the arm: for discovery — `connect`, the link verdict,
  `firmware_info`, `shutdown` — and for owner R7's end with a dead or hung tier — the station first
  ends the running arm-link process (it holds both COM ports), then: `connect`, ONE follower sample,
  `feetech_geometry.limp_fall_direction` on it, and, after the page's answer, `torque_off()`,
  `shutdown()` (the flow around it is C5-04's).""")
d.rep("""- **dependsOn** C4-05, C4-08a · **externalGates** `B-ARMLINK-API` (spec B's B14 merged: dev IPC),""",
"""- **dependsOn** C4-0R (acceptance 3 reads its fixture), C4-05, C4-08a · **externalGates** `B-ARMLINK-API` (spec B's B14 merged: dev IPC),""")
d.rep("""  `thread_budget.py`, `texts_de.py`, `native/engine/edubotics_station/armlink_adapter.py`,
  `supervisor.py`, `system_api.py` (the arm rows of `/status` and `POST /scan-arms` only),""",
"""  `thread_budget.py`, `texts_de.py`, `native/engine/edubotics_station/armlink_adapter.py`,
  `arm_fallback.py`, `supervisor.py`, `system_api.py` (the arm rows of `/status`, `hardware_ready` /
  `arms_identified` from the real verdict, `POST /scan-arms` and `/roboter-studio/status` only),
  `native/tests/test_arm_fallback.py`, `native/tests/test_clock_jump.py`,""")
d.rep("""- **acceptance** (1) Before `/edubotics/activate` the link sees `connect`, heartbeats and one
  `energise()` and nothing else; `energise()` is sent from the bridge's first `tick` after the
  executor spins (a heartbeat already flows), never from `bootstrap`.""",
"""- **acceptance** (1) Before `/edubotics/activate` the link sees `connect`, heartbeats and the boot
  energise and nothing else; `energise()` is sent from the bridge's first `tick` after the executor
  spins (a heartbeat already flows), never from `bootstrap`.
  **`test_activation_bridge.py::test_a_refused_boot_energise_retries_three_times_and_is_shown`**: a
  fake link that answers `read` three times sees exactly three calls 1.0 s apart and then none until
  the probe heals; `/status.arm.follower.message` and the activation state's `reason` carry spec B's
  sentence; `/edubotics/activate` is refused with it; `edge` and `wrongway` are called ONCE and shown
  at once; a healed probe (`kernel_state` → `LIMP`) triggers exactly one more energise; after an
  `idle_torque_off` latch no energise is sent until `/edubotics/activate`.""")
d.rep("""(4c)
  Killing the arm-link process: `heartbeat()` answers `False`, the bridge calls no further link
  method, `/status` shows spec B's sentence for `armlink_gone`, and the station restarts the arm
  link and the robot tier as a pair (a new process needs a new client and a new authkey, §8.9),
  with the supervisor's back-off.""",
"""(4c)
  Killing the arm-link process: `heartbeat()` answers `False`, the bridge calls no further link
  method, `/status` shows spec B's sentence for `armlink_gone`, and the station restarts the arm
  link and the robot tier as a pair (a new arm-link process needs a new pipe pair and a new client,
  seam §1), with the supervisor's back-off. (4d) **`test_arm_bridge_rail.py::test_a_setpoint_is_built_by_name`**:
  a one-point message whose `joint_names` are in another order gives the setpoint in follower order;
  a message naming five joints, a seventh name or an OMX name sends no setpoint and ends the run once
  with `CLOUD_BAD_ACTION_DE`.""")
d.rep("""(7) `/joint_states` stamps are the mapped engine-monotonic
  time: non-decreasing, never later than `time.monotonic()` at publish, and after a simulated `boot`
  event the next stamp comes from a fresh `ClockMap`.""",
"""(7) `/joint_states` stamps are the mapped engine-monotonic
  time: non-decreasing, never later than `time.monotonic()` at publish; the `ClockMap` is replaced on
  a changed `boot_id`, on a `board_us` that went back and on the follower leaving `ok` and returning —
  one case each — and on nothing else (a `boot` EVENT alone replaces nothing). A link that withholds
  samples (the arm link never delivers one with a non-zero `missed_mask`) shows as a gap, and the
  count it reports reaches `/status.arm.partial_samples`.""")
d.rep("""(9) `on_link_state` reporting the
  board lost or `armlink_gone`, the event `boot`, or a latched `link_lost` / `setpoint_lost` sets the
  activation state to `failed` with the code's sentence and requires a new activate, which is the
  only place (with C5-02's `leader-enable`) that calls `clear_latch`.""",
"""(9) `on_link_state` reporting the
  board lost or `armlink_gone`, the event `boot`, or any of the latches `link_lost`, `setpoint_lost`,
  `tracking_stop`, **`restart_hold`** (a board that restarted and adopted a held arm, seam §2),
  **`stop_key`** (the HAT's BOOT key was pressed: stop and hold, owner R4) and **`idle_torque_off`**
  (five minutes without a heartbeat: the board switched torque off, owner R5) sets the activation
  state to `failed` with the code's sentence and requires a new activate, which is the only place
  (with C5-02's `leader-enable`) that calls `clear_latch` — with exactly the set latches' keys
  (`link_lost`, `teleop_lost`, `setpoint_lost`, `tracking_stop`, `restart_hold`, `stop_key`,
  `idle_torque_off`; never `collision`, which is C5-03's). A `clear_latch` refused `stop_key_held`
  (the key is still pressed) fails that activation with spec B's sentence and nothing moves.""")
d.rep("""(12) `test_no_devboard_import.py`: no module under `native/engine`,
  `native/capture`, `native/host`, `native/sandbox` imports `edubotics_devboard` or `native/bench`
  outside `native/tests`. (13) One end-to-end test runs the bridge against spec B's soft board
  (`edubotics_devboard.softboard`) on the Linux and macOS legs. (14) The three budget tests above.""",
"""(12) `test_no_devboard_import.py`: no module under `native/engine`,
  `native/capture`, `native/host`, `native/sandbox` imports `edubotics_devboard` or `native/bench`
  outside `native/tests`. (13) One end-to-end test runs the bridge against spec B's soft board
  (`edubotics_devboard.softboard`) on the Linux and macOS legs. (14) The three budget tests above.
  (15) **A kit without a leader (owner R6):**
  `test_activation_bridge.py::test_a_kit_without_a_leader_activates_to_home` — with `leader='absent'`
  the activation runs `home` and ends `active`; `/status.arm.leader` reads `{state: "absent", code:
  "leader_absent", message: ""}`, `hardware_ready` is true and `/roboter-studio/status.has_leader` is
  false; a later `leader_ok` flips `has_leader` to true without a restart. (16)
  `test_arm_fallback.py`: the station's short-lived client gets its own arm-link process and pipe
  pair, never shares one with a robot tier (starting it while a tier holds the arm is refused in
  code), reads one sample and answers `limp_fall_direction`'s `forward` / `back` / `unknown`, calls
  `torque_off()` only on the explicit second call, and always ends with `shutdown()`. (17)
  `test_clock_jump.py` (this package's half): the monotonic clock jumps 60 s between two heartbeat
  ticks → exactly ONE heartbeat is sent for the late tick, none for the missed ones, and the latch the
  board reports afterwards makes the activation state `failed`.""")

# ---------- C4-10 (rewritten) ----------
d.replace_section('C4-10', r"""## C4-10 — The capture process (the whole app session) and its ingest
- **Summary.** Write `native/capture/edubotics_capture/` (`__main__.py`, `ops.py` — the control
  channel's `scan`, `preview_start/stop`, `probe`, `bridge_start`, `bridge_stop` —, `previews.py`,
  `bridge.py`) and `native/engine/edubotics_robot/capture_ingest.py::NativeCameraIngest`
  (Appendix 2 T4). Add the `CONNECT_PREAMBLE` constant to `camera_bridge._ConnectMixin._connect`.
  Replace C4-08a's fake capture adapter by the real one. What revision 4 fixed (F-2, Appendix 4 B1.2):
  (a) **The capture process has its own site directory with the FULL `opencv-python`**
  (`requirements-capture.win.lock`: the WSL GUI's `opencv-python` and `numpy` pins at the cut, today
  `5.0.0.93` / `2.4.6`). `opencv-python-headless` is built with `-DWITH_MSMF=OFF` and
  `win_camera.open_scene_capture` opens `cv2.CAP_MSMF`, so revision 3's default (one headless OpenCV
  for every process) could not capture one frame. The engine keeps the headless wheel; no process
  imports both.
  (b) **It lives for the whole app session**, because scan, preview and the tower probe run before
  „Umgebung starten" and a camera opens for one process only. Its BRIDGE runs between `bridge_start
  {ingest_port, preamble, roles, profile}` — sent by the station AFTER the robot tier's `ready`, and
  again after every robot-tier respawn — and `bridge_stop`. Previews stop before a probe and before
  the bridge claims a device; a probe restarts the previews it stopped.
  (c) **The probe is release 2.41.2's, passed through** (Appendix 2 T3): the station answers
  `probe_scene_camera`'s returned reason unchanged and puts its `log` line into the Protokoll.
  (d) An `ImportError` of `cv2` (a Windows N edition without the Media Feature Pack) is caught: the
  process stays up, reports `state {ok: false, code: "media_feature_pack"}`, and the station shows
  `CAPTURE_NO_MEDIA_DE` („Auf diesem PC können keine Kameras geöffnet werden: Windows fehlt das
  „Media Feature Pack“. Bitte die IT bitten, es zu installieren.") in `/status.capture` and as the
  503 of the camera routes; simulator and cloud pages keep working. The IT sheet names it (C7-03).
- **dependsOn** C4-08a · **externalGates** `B-S16` (now a CONFIRMATION, not a decision: Media
  Foundation is in the full wheel on a standard-user Windows 11), `PROOF-RUN`, `O5` (wrist camera
  hardware; the software path does not wait), `SCHOOL-PC` (a real tower camera streams on the capture
  site's OpenCV; the N-edition sentence)
- **layers** native-capture, native-engine, 2 (one constant in the old GUI's bridge)
- **files.may** `native/capture/edubotics_capture/**`, `native/engine/edubotics_robot/capture_ingest.py`,
  `__main__.py` (the `ready` event's `ingest_port`), `native/engine/edubotics_station/capture_adapter.py`,
  `system_api.py` (the camera routes and `POST /scene-camera-profile`), `texts_de.py`,
  `RAS/gui/app/camera_bridge.py` (the preamble only),
  `native/tests/test_capture_*.py`, `native/tests/test_system_scene_profile.py`,
  `RAS/tests/test_scene_capture_owner_guard.py` (scan root),
  `.github/workflows/native-proof.yml` (the Windows leg builds and uses the capture site)
- **files.mustNot** `RAS/gui/app/scene_split.py`, `RAS/docker/open_manipulator/scene_split.py`,
  `RAS/docker/open_manipulator/camera_ingest_node.py`, `RAS/gui/app/win_camera.py`; any copy of a probe
  sentence anywhere under `native/`
- **testCommands** T-NATIVE (`tests/test_capture_*.py tests/test_system_scene_profile.py`), T-DEPSFREE
  (`-p "test_camera_*.py"`, `-p "test_scene_*.py"`), T-WIN
- **acceptance** (1) With `CONNECT_PREAMBLE == b''` the old bridge sends byte-identical streams
  (`test_camera_bridge_d21.py` unchanged and green). (2) The ingest publishes nothing for a connection
  without the preamble, binds only `127.0.0.1` through `listen_exclusive` (it never runs the base
  class's `SO_REUSEADDR` line, `camera_ingest_node.py` line 182 — CONFIRMED there, my finding N11),
  and its port is the `ingest_port` of the tier's `ready` event. (3) Under `tower_v1` an id-1 frame
  that is not 640 × 480 is dropped (G7b) and ids 16/17 appear on their topics. (4)
  `test_system_scene_profile.py::test_every_probe_reason_reaches_the_page_unchanged` (Appendix 2 T3:
  every reason, the two with a rate, a probe that raises); a refusal stores `legacy`; the report line
  is in the Protokoll ring; ticking the box while the robot tier is up is refused 409 („Bitte zuerst
  die Umgebung stoppen.") because the bridge holds the camera; unticking is stored for the next start.
  (5) `test_capture_handover.py`, with fake devices that fail a second open: a preview is stopped
  before the probe opens its device and started again afterwards; every preview is stopped before the
  bridge opens a device; no device is ever open twice. (6) Killing the capture process makes the
  station restart it and, while the robot tier is up, send `bridge_start` again; the recorder sees a
  source stop, not a crash. (7) `test_station_lifecycle.py::test_capture_follows_a_respawned_robot_tier`
  now with the real process: after a robot-tier respawn the bridge connects to the NEW ingest port
  with the NEW preamble. (8) `test_capture_sites.py`, on the Windows leg, run with the staged
  interpreter and each site: in the capture site `cv2.videoio_registry.getBackends()` contains
  `cv2.CAP_MSMF` and `cv2.__version__` is the lock's; each site directory holds exactly one
  distribution that provides `cv2` (`importlib.metadata`), `opencv-python` there,
  `opencv-python-headless` in the engine's; `tests/test_scene_split.py`, `test_camera_bridge*.py` and
  `test_scene_capture_worker.py` are green in the capture site. (9) With `cv2` made unimportable the
  process stays up and every camera route answers 503 with `CAPTURE_NO_MEDIA_DE`.
- **Decided, no alternative left.** Two OpenCV providers in two site directories. If `B-S16`'s
  confirmation fails on the runner or on `SCHOOL-PC`, that is a finding for the owner; `win_camera`'s
  existing `EDUBOTICS_CAMERA_BACKEND=dshow` (forwarded to the capture process) stays the diagnostic
  rollback it is today, never a silent fallback.
- **Failing tests** `native/tests/test_capture_ingest.py::test_a_connection_without_the_preamble_publishes_nothing`
  and `native/tests/test_capture_handover.py::test_the_previews_stop_before_the_bridge_claims_a_device`.
- **risk** high · **lenses** correctness, delivery, regression
""")

# ---------- C4-11 ----------
d.rep("""  refused with `camera_not_tower`. Adds transcript case t06.
- **dependsOn** C4-09, C4-10 · **externalGates** `RIG-V1-HAT` + the kit (the arm check itself)""",
"""  refused with `camera_not_tower`. Adds transcript case t06.
  **Glue this package adds (Appendix 4 B6; my finding N6, owner question OQ-1):**
  `native/engine/edubotics_robot/kit_state.py::admit_arm_check(calib_dir)`, called by `bootstrap`
  before the node's `main()`. Since owner R8 the arm check is one file per PC that every Windows
  account of that PC can replace, and `autocal/store.py::read` checks schema, fixture id, contract
  hash, profile and image size but NO parameter (CONFIRMED, P41). `admit_arm_check` re-applies the arm
  check's own bounds to the stored parameters — `OFFSET_MAX_RAD`, `TILT_MAX_RAD`, `MOUNT_MAX_M`,
  `MOUNT_MAX_RAD`, `DROOP_ENVELOPE_MAX_RAD`, every number finite — importing the constants from
  `workflow/autocal/arm_check.py`, and moves a file that fails aside (`arm_check.rejected-<utc>.json`,
  one German `[WARNUNG]` line), so the node reads no arm check and refuses real programs until a new
  one. It only ever removes a calibration; it edits nothing under `PKG`.
- **dependsOn** C4-09, C4-10 · **externalGates** `RIG-V1-HAT` + the kit (the arm check itself)""")
d.rep("""  `native/tests/test_stop_flow.py`, `native/tests/characterisation/t06_*`,
  `native/engine/edubotics_station/system_api.py` (only `GET /status`'s running-tier keys if the e2e shows a gap)""",
"""  `native/tests/test_stop_flow.py`, `native/tests/characterisation/t06_*`,
  `native/engine/edubotics_robot/kit_state.py`, `bootstrap.py` (the one call),
  `native/tests/test_kit_admit.py`,
  `native/engine/edubotics_station/system_api.py` (`GET /status`'s `kit` key, and its running-tier keys if the e2e shows a gap)""")
d.rep("""- **acceptance** 23 inventory rows pass or are marked `carried_by: <later package>` exactly as
  Appendix 2 says (T18 → C5-05, T19 → C5-05, T8's rest pose → C5-04, T23 → C6-02); no row is absent.""",
"""- **acceptance** 23 inventory rows pass or are marked `carried_by: <later package>` exactly as
  Appendix 2 says (T18 → C5-05, T19 → C5-05, T8's rest pose → C5-04, T23 → C6-02); no row is absent.
  `test_kit_admit.py`: an arm check written by the real `arm_check.run` on the synthetic kit is
  admitted and the file is byte-identical afterwards; the same file with one joint offset of 0.2 rad,
  one tilt of 0.1 rad, a NaN, or a droop envelope above the cap is moved aside, the node then answers
  `needs_arm_check/none`, and the Protokoll holds the one line; `kit_state.py` contains no numeric
  literal of a bound (AST: every bound is an imported name); `/status.kit.arm_check` names the file's
  `created_utc`.""")

# ---------- C4-12 (rewritten) ----------
d.replace_section('C4-12', r"""## C4-12 — The host: window, session bootstrap, supervision, close guard; the Phase 4 end-to-end run
- **Summary.** Write `native/host/edubotics_host/` and RC-8, and the Playwright run
  `native/tests/e2e/phase4.spec.mjs`. Revision 4 names the host's channel and its failure modes
  (F-14), the port rule (F-11) and the ends of a session (F-13):
  - `__main__.py`, `supervisor.py` — starts the station through `spawn_child`, reads its control events
    (`port`, `bind_failed`, `ready`, `close`, `update`; Appendix 4 B1.3), restarts it with back-off.
    **It navigates only to `http://127.0.0.1:<the port the station reported>`** — never to `localhost`,
    never to a stored or computed port. On `bind_failed` it shows `PORT_TAKEN_DE` (Appendix 4 B2) with
    „Erneut versuchen" and „Mit neuem Anschluss starten" and sends `rebind {new_port: true}` only for
    the second. The host holds NO kill-on-close job for the station; it ends, at start, a station that
    `<user root>\run\station.lock` names (pid, creation time and image path must all match).
  - `window.py` — pywebview with `gui='edgechromium'`, `private_mode=False`, the persistent non-roaming
    profile `%LOCALAPPDATA%\EduBoticsStation\webview` (never under a `DataRoot`, Appendix 4 B6).
    **After start `webview.renderer` must be `edgechromium`; otherwise the app refuses with
    `WEBVIEW2_MISSING_DE`** („EduBotics braucht die „Microsoft Edge WebView2 Runtime“. Sie fehlt auf
    diesem PC oder ist gesperrt. Bitte die IT bitten, sie zu installieren.") — pywebview would fall back
    to MSHTML with a warning (PLAUSIBLE, pywebview 6.2.1's source). Set explicitly:
    `ALLOW_FILE_URLS = False` (the default `True` passes `--allow-file-access-from-files`),
    `ALLOW_DOWNLOADS = True` (Blockly's „Exportieren" saves a file), `OPEN_EXTERNAL_LINKS_IN_BROWSER =
    False`, `REMOTE_DEBUGGING_PORT = None`, `debug=False`; **no `js_api`**. The crash page and the
    port page are HTML strings (`load_html`), never file URLs.
  - `webview2_native.py` — the ONE module that touches pywebview's internals to reach `CoreWebView2`:
    a navigation lock (every top-level navigation whose origin is not the station's is cancelled; the
    two host links `edubotics-host:retry` / `edubotics-host:new-port` of the port page are handled
    here), `NewWindowRequested` (handled, never opened as a window: the URL goes to
    `external_links.open_if_safe`), and `ProcessFailed` (a dead RENDERER reloads the page; a dead
    station is the supervisor's business). A test fails loudly when the attribute path it uses moves.
  - `external_links.py` — the one way a link leaves the app: `https://` only, a host, no credentials,
    printable ASCII, ≤ 2048 characters (the rules of the cloud's `legal_links`), then the default
    browser. No page content can make the shell open another kind of URI.
  - `session.py` — mints the one-time key per station start and hands it to the station on stdin;
    **mints the `fresh` nonce ONCE per app start** and reuses it when it navigates again after a
    station restart (a new nonce would make `bootScrub` sign the student out); navigates to
    `/__session?k=<key>&next=%2F%3F_v%3D<version>%26fresh%3D<nonce>` (encoded).
  - `single_instance.py` — a `Local\` mutex named for the station (`EduBoticsStation-…`, never a name
    the WSL product's GUI uses): a second launch focuses the existing window. AND
    `<user root>\run\host.lock`, opened without sharing: a second launch from ANOTHER Windows session
    of the same account (RDP beside the console) passes the mutex, fails the lock, says so in German
    and exits.
  - `close_guard.py` — cancels the window's close, raises `edubotics:close-requested`, falls back to a
    native German message box when the page does not answer within 5 s; exits when the station sends
    `close`. `session_end.py` — on Windows' session-ending event: `shutdown {reason: session_end}`,
    waits at most 5 s for the station, then exits (Appendix 4 B1.4).
  - `texts_de.py`.
  - `native/packaging/requirements-host.in` + `requirements-host.win.lock` (F-7): pywebview 6.2.1,
    pythonnet 3.2.1, clr-loader, cffi, pycparser, bottle, typing-extensions, `proxy-tools` — the WSL
    GUI's pins. `proxy-tools` exists only as an sdist (CONFIRMED, P35), so the host site is staged with
    W5's proven exception, written into `python_locks.sh` and the proof leg: the hash-locked
    `wheel` first, then `--no-binary proxy-tools --no-build-isolation`, everything else
    `--only-binary :all:`.
- **dependsOn** C4-08b, C4-11 · **externalGates** `PROOF-RUN`, `SCHOOL-PC` (WebView2 on a locked-down
  PC; the VC++ runtime and the window on a clean Windows 11), `RIG-V1-HAT` (the gate's real half)
- **layers** native-host, native-packaging, 6
- **files.may** `native/host/edubotics_host/**`, `native/packaging/requirements-host.in`,
  `requirements-host.win.lock`, `.github/scripts/python_locks.sh`, `.github/dependabot.yml` (nothing new:
  the `/native/packaging` entry covers it), `.github/workflows/native-proof.yml` (the Windows leg
  stages the host site), `MGR/src/components/StationCloseGuard.jsx` + its test, `MGR/src/StudentApp.js`
  (the mount only), `native/tests/test_host_*.py`, `native/tests/e2e/**`,
  `RAS/tests/test_python_hash_locks.py`
- **files.mustNot** `RAS/gui/**`, `native/engine/edubotics_station/**` except `system_api.py`'s `POST /host/close`
- **testCommands** T-NATIVE (`tests/test_host_*.py`), T-REACT, `npx playwright test native/tests/e2e/phase4.spec.mjs`
  (Chromium, against the station with the fake link and synthetic cameras), T-WIN
- **acceptance** (1) A second launch focuses the first window and exits; with the mutex bypassed in the
  test, the lock file refuses it. (2) Killing the station shows the crash page within 3 s and the app
  is usable again after the restart without a manual reload, **with the same `fresh` nonce** (the
  student is still signed in). (3) The one-time key is never in a log, never in `argv` of any process
  (asserted by listing the children's command lines).
  (4) **`test_host_session.py::test_the_host_navigates_only_to_the_reported_port`**: with a stored port
  of 47001 and a station that reports 47002, the only URL the window is given starts
  `http://127.0.0.1:47002/`; no URL contains `localhost`; on `bind_failed` no navigation happens until
  a button is pressed, and only „Mit neuem Anschluss starten" sends `rebind`. (5)
  `test_host_window.py`: the settings above are set before `webview.start`; a renderer other than
  `edgechromium` ends in `WEBVIEW2_MISSING_DE` and exit code 3; the window exposes no `pywebview.api`
  callable to the page; a navigation to `https://example.org/` in the top frame is cancelled; a
  `window.open('https://example.org/')` reaches `open_if_safe` and opens no window;
  `open_if_safe` refuses `file:`, `ms-settings:`, `http:`, a URL with credentials and one of 3 000
  characters; a simulated `ProcessFailed` reloads. (6) `test_host_supervisor.py`: every child of the
  tree was started by `spawn_child`; on the Windows leg **no visible console window** exists for any
  process of the tree, and
  **`::test_killing_the_host_leaves_no_process_and_frees_the_port`** — with a recording running on the
  fake link, the host is killed; within `STATION_PARENT_GONE_BUDGET_S` no process of the tree is
  alive, port `P` can be bound again, and the saved episodes load. A station made to ignore EOF is
  ended by the next start through `station.lock`. (7) `test_host_session_end.py`: the session-ending
  event sends `shutdown {reason: session_end}` and the host is gone within 6 s whether or not the
  station answers. (8) Playwright: login (against a stub cloud), System page → „Umgebung starten", the
  Startseite twin moves with the fake link's joints, both camera tiles show frames (the three stream
  URLs of Appendix 4 B3), „Roboter aktivieren" reaches `active`, the calibration panel reaches `ok`
  with the synthetic kit. (9) Closing the window with a running recording finalizes it (the saved
  episodes load) before the processes exit. (10) The host lock is hashed; `test_python_hash_locks.py`
  holds its one exception to exactly `proxy-tools`.
- **Failing tests** `native/tests/test_host_session.py::test_the_key_is_single_use_and_never_on_a_command_line`
  and `::test_the_host_navigates_only_to_the_reported_port`.
- **risk** high · **lenses** correctness, delivery, regression
""")
d.save()
