import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-appendix-wp-phase4-5.md')

# ---------- C4-05 ----------
d.rep("""- **Summary.** Write `native/engine/edubotics_robot/` (`__main__.py`, `bootstrap.py::install` — the one place
  that adds `native/engine/compat_ros` and the source table's paths to `sys.path` — and `control.py`, the
  reader of the parent's control pipe). `python -m edubotics_robot` sets the forwarded environment,
  `HF_HUB_DISABLE_TELEMETRY=1`, the calibration and data directories, then calls the node file's
  UNCHANGED `main()`.""",
"""- **Summary.** Write `native/engine/edubotics_robot/` (`__main__.py`, `bootstrap.py::install` — the one place
  that adds `native/engine/compat_ros` and the source table's paths to `sys.path` — and `control.py`, the
  robot tier's end of the duplex control channel, Appendix 4 B1.3) and the process helpers every later
  package uses, `native/engine/edubotics_proc/` (`spawn.py::spawn_child`, `channel.py` — JSON lines over
  an inherited pipe —, `jobs.py` — the kill-on-close Job Object; stdlib only). `python -I -m
  edubotics_robot --control <n>` runs in the environment its PARENT handed it — the forwarded
  `EDUBOTICS_*` names, `HF_HUB_DISABLE_TELEMETRY=1`, the calibration and data directories; it sets none
  of them itself after an import (F-20) and refuses to start, in English, when one is missing — applies
  `win_timing`, then calls the node file's UNCHANGED `main()`.""")
d.rep("""- **files.may** `native/engine/edubotics_robot/__init__.py`, `__main__.py`, `bootstrap.py`, `control.py`,
  `native/engine/edubotics_sources.py`, `PKG/data_processing/data_converter.py`,""",
"""- **files.may** `native/engine/edubotics_robot/__init__.py`, `__main__.py`, `bootstrap.py`, `control.py`,
  `native/engine/edubotics_proc/spawn.py`, `channel.py`, `jobs.py`, `native/tests/test_spawn_child.py`,
  `native/engine/edubotics_sources.py`, `PKG/data_processing/data_converter.py`,""")
d.rep("""- **acceptance** (1) The child answers `READY` on stdout within its start budget and its bus shows the
  three node names of R12.""",
"""- **acceptance** (1) The child sends the control event `ready` within its start budget (its two ports
  are `null` until C4-06 and C4-10 fill them) and its bus shows the three node names of R12.""")
d.rep("""(4) `shutdown` on the control
  pipe, and closing the pipe, both make `spin()` return and the `finally` block run once; the process
  exits 0 within 5 s when no recording is open.""",
"""(4) `shutdown` on the control
  channel, and closing it (EOF: the parent is gone), both make `spin()` return and the `finally` block
  run once; the process exits 0 within 5 s when no recording is open.""")
d.rep("""(6) `test_lane_snapshot.py`: the dumped table equals the checked-in snapshot, and it
  names the default group for the cloud start and stop services, `/task/command`, the inference
  timer, the two 25 Hz samplers and the collision one-shots (R1–R3).""",
"""(6) `test_lane_snapshot.py`: the dumped table equals the checked-in snapshot, and it
  names the default group for the cloud start and stop services, `/task/command`, the inference
  timer, the two 25 Hz samplers and the collision one-shots (R1–R3). (7) `test_spawn_child.py`
  (F-14): a child started by `spawn_child` has a non-`None` `sys.stdout` and `sys.stderr` under a
  `pythonw` parent, its secret (first stdin line) is in neither its `argv` nor its environment, the
  control handle is the only inherited handle beyond the three standard ones, and on the Windows leg
  no visible console window exists for it (`EnumWindows` over the child's process id) and killing the
  parent ends it (the Job). An AST fence over `native/engine`, `native/capture`, `native/host` and
  `native/sandbox` finds no `subprocess.Popen(`, `subprocess.run(` or `multiprocessing.Process(` start
  site outside `edubotics_proc/spawn.py`.""")

# ---------- C4-05b ----------
d.rep("""the server package only (CONFIRMED) and runs unchanged. Add the job `native-smokes-linux` to
  `native/ci/native-proof.yml` (ubuntu, the native lock, `HF_HUB_OFFLINE=1`).
- **dependsOn** C4-05 · **externalGates** `SPIKE-RUN` (a `spike/c-…` run until C4-01b has landed)""",
"""the server package only (CONFIRMED) and runs unchanged. Add the job `native-smokes-linux` to
  `.github/workflows/native-proof.yml` (ubuntu, the native lock, `HF_HUB_OFFLINE=1`; it runs with
  `native-linux`, on every pull request). The smoke's shutdown child already judges its spin's end with
  `ros_shutdown.ended_by_shutdown` (on `main` since `c34c142e`); the native scenarios keep that call —
  under the runtime it simply never sees an error.
- **dependsOn** C4-05 · **externalGates** `PROOF-RUN`""")
d.rep("""- **files.may** `.github/scripts/record_fsm_smoke.py`, `native/ci/native-proof.yml` (plus its copy if
  C4-01b has landed), `native/tests/test_smoke_modes.py`""",
"""- **files.may** `.github/scripts/record_fsm_smoke.py`, `.github/workflows/native-proof.yml` (the one
  job), `native/tests/test_smoke_modes.py`""")

# ---------- C4-05c (new) ----------
d.insert_before_section('C4-06', r"""## C4-05c — The Daten sidecar under the robot tier (new in revision 4, F-1)
- **Summary.** Give the Daten sidecar an owner (Appendix 4 B1.1). Today the ROS launch file starts,
  niced, respawns and stops `python -m physical_ai_server.daten.http_server`, and that module binds
  `0.0.0.0:8095` with no argument to change it (CONFIRMED, P33); the native app has no launch file.
  (a) `PKG/daten/http_server.py`, four small, additive edits: `main()` parses `--host` (default
  `0.0.0.0`), `--port` (default `contract.HTTP_PORT`) and `--native` (read ONE line from stdin as the
  internal secret, print `READY <port>` as the first stdout line instead of today's line);
  `make_server(…, internal_secret=None)`; `Sidecar.handle` compares the header
  `X-EduBotics-Internal` constant-time as its FIRST statement when a secret is set and answers 404
  JSON without it; and `Server` no longer sets `SO_REUSEADDR` on Windows, where that option lets
  another process bind the same address and port (`allow_reuse_address = True` today, CONFIRMED line
  408 — my finding N11) but `SO_EXCLUSIVEADDRUSE`. Without `--native` every byte of today's behaviour
  stays: `release/2.41`, the nginx blocks and the lockstep test are untouched.
  (b) `native/engine/edubotics_robot/sidecar.py::SidecarSupervisor`: started by `bootstrap` before the
  node's `main()`, a low-priority `spawn_child` with `--host 127.0.0.1 --port 0 --native`; it reads
  `READY <port>`, sends the control event `port {name: "daten", port}` to the station, respawns 2.0 s
  after an exit with the back-off (three exits inside 60 s → a 30 s pause and one German `[FEHLER]`
  line through the Protokoll), reports `port {…, port: null}` while none runs, and terminates the child
  (3 s, then kill) before the robot tier exits.
- **dependsOn** C4-05 · **externalGates** `PROOF-RUN`
- **layers** native-engine, 5 (Daten)
- **files.may** `PKG/daten/http_server.py` (ONLY the four edits above), `native/engine/edubotics_robot/sidecar.py`,
  `bootstrap.py` (the start and stop hook), `texts_de.py`, `native/tests/test_sidecar_lifecycle.py`,
  `SRV/test/test_daten_http_server_native.py`, `native/tests/platform_skips.json`
- **files.mustNot** `PKG/daten/contract.py` (`HTTP_PORT` stays 8095), `link_tokens.py`, `library.py`,
  `hub_reads.py`, `MGR/nginx*`, `RAS/tests/test_daten_contract_lockstep.py` and
  `RAS/tests/test_daten_sidecar_no_ros.py` (both must pass UNEDITED)
- **testCommands** T-NATIVE (`tests/test_sidecar_lifecycle.py`), T-SERVER
  (`test/test_daten_http_server_native.py test/test_daten_*.py`), T-DEPSFREE
  (`-p "test_daten_contract_lockstep.py"`, `-p "test_daten_sidecar_no_ros.py"`), T-WIN
- **acceptance** (1) Without `--native`, `main()` builds the server with host `0.0.0.0` and port 8095 and
  prints today's line byte for byte (asserted with an injected server class). (2) With `--host 127.0.0.1
  --port 0 --native`: the bound address is loopback, the port is not 8095, `READY <port>` is the first
  stdout line. (3) A request without the header, or with a wrong one, is answered 404 JSON and the
  link-token verifier was never called (a spy); with the header every existing sidecar route test
  passes unchanged. (4) On Windows (patched platform in the unit test, the real one on the Windows
  leg) the listening socket has `SO_EXCLUSIVEADDRUSE` and never `SO_REUSEADDR`; on POSIX it is as
  today. (5) Lifecycle on the real robot tier: the station's stand-in receives `port {daten, n}`;
  killing the sidecar gives `port {daten, null}` and, within 3 s, a new port; three kills inside 60 s
  give the pause and exactly one `[FEHLER]` line; `shutdown` of the tier leaves no sidecar process.
  (6) The sidecar inherits the three `HF_*` variables: a child interpreter started the same way reports
  `huggingface_hub.constants.HF_HUB_DISABLE_TELEMETRY is True`. (7) No listener of the robot tier or of
  the sidecar is bound to anything but `127.0.0.1` (the test connects through the machine's LAN address
  where the host has one and is refused). (8) Windows before C5-05: the sidecar cannot import
  (`daten.library` → `hub_sync` → `fcntl`); the supervisor then reports `port {daten, null, code:
  "sidecar_unavailable"}`, waits 30 s between tries instead of 2 s, and the gap is one
  `platform_skips.json` entry with `closes_by: C5-05`.
- **Failing test** `native/tests/test_sidecar_lifecycle.py::test_a_killed_sidecar_is_back_within_three_seconds`
  and `SRV/test/test_daten_http_server_native.py::test_no_header_is_refused_before_any_token_is_parsed`.
- **risk** high (a network listener of the server package; a new supervised child) · **lenses** correctness, delivery, regression
""")

# ---------- C4-06 ----------
d.rep("""- **Summary.** Write `native/engine/edubotics_robot/rosbridge.py` (Appendix 1 A5: `subscribe`,
  `unsubscribe`, `call_service`; per-client min/min merge; latched replay; concurrent calls; default
  filling; base64; every publishing op refused), `mjpeg.py` (`multipart/x-mixed-replace` passthrough
  of the newest JPEG of a topic) and `internal_http.py` (aiohttp on `127.0.0.1:0`, the internal secret
  header on every request). Write the transcript harness and the cases t01, t02 of Appendix 1 A7.""",
"""- **Summary.** Write `native/engine/edubotics_robot/rosbridge.py` (Appendix 1 A5: `subscribe`,
  `unsubscribe`, `call_service`; per-client min/min merge; latched replay; every call awaited as a task
  with no pool bound and **no time limit — owner R14, an INTENTIONAL difference from the reference's
  5.0 s cut-off**; default filling; base64; NaN as `null`; both type spellings; every publishing op
  refused), `mjpeg.py` (`multipart/x-mixed-replace` passthrough of the newest JPEG; **`type=ros_compressed`
  serves the bus topic `<topic>/compressed`**, Appendix 4 B3 — React sends the bare topic) and
  `internal_http.py` (aiohttp served from OUR exclusive socket on `127.0.0.1:0` —
  `edubotics_proc/net.py::listen_exclusive`, created here —, the internal secret header on every
  request; the port goes into the tier's `ready` event as `internal_port`). Write the transcript
  harness and the cases t01, t02 of Appendix 1 A7. **The reference is the amd64 image's rosbridge
  2.4.2 / web_video_server 2.1.1** (Appendix 1 A5, A6): the nine new rows 15–23 are RECORDED from it
  before they are asserted.""")
d.rep("""- **files.may** `native/engine/edubotics_robot/rosbridge.py`, `mjpeg.py`, `internal_http.py`,
  `native/tests/test_rosbridge_subset.py`, `native/tests/differential/rosbridge_transcript.py`,
  `native/tests/fixtures/rosbridge_reference/**`, `native/tests/characterisation/**`""",
"""- **files.may** `native/engine/edubotics_robot/rosbridge.py`, `mjpeg.py`, `internal_http.py`,
  `__main__.py` (the `ready` event's `internal_port`), `native/engine/edubotics_proc/net.py`,
  `native/tests/test_rosbridge_subset.py`, `native/tests/test_mjpeg_source.py`,
  `native/tests/test_exclusive_listener.py`, `native/tests/differential/rosbridge_transcript.py`,
  `native/tests/fixtures/rosbridge_reference/**`, `native/tests/characterisation/**`""")
d.rep("""- **acceptance** All 14 rows of Appendix 1 A5; `task_status_is_not_replayed`; a client `publish` on
  `/leader/joint_trajectory` reaches no subscriber (asserted on the bus) and logs one WARNING; a
  request without the internal secret is closed before the WebSocket upgrade; t01 and t02 differ from
  the reference only by `INTENTIONAL` entries.""",
"""- **acceptance** (1) All 23 rows of Appendix 1 A5; the five differences from the reference are
  `INTENTIONAL` entries with their reason, row 15's naming owner R14 and its user-visible change.
  (2) `::test_a_six_second_call_answers_its_real_result` (the reference transcript holds the 5.0 s
  failure; the subset answers the handler's result at 6 s) and
  `::test_a_ninth_slow_call_does_not_delay_a_stop` (eight calls of 3 s in flight, a ninth call is
  answered within 100 ms). (3) `task_status_is_not_replayed`. (4) A client `publish` on
  `/leader/joint_trajectory` reaches no subscriber (asserted on the bus) and logs one WARNING. (5) A
  request without the internal secret is closed before the WebSocket upgrade. (6)
  `test_mjpeg_source.py::test_reacts_three_url_shapes`: with frames published on
  `/scene/image_raw/compressed`, each of the three URLs React builds (the Aufnahme tile's raw topic
  with `&t=`, the Studio overlay's, the Startseite hero's percent-encoded topic without `t` —
  CONFIRMED shapes, P34) streams those frames byte for byte; `topic=/scene/image_raw/compressed`
  streams nothing (the reference would subscribe the phantom `…/compressed/compressed`); any `type`
  but `ros_compressed` is 404. (7) `test_exclusive_listener.py`: `listen_exclusive` sets
  `SO_EXCLUSIVEADDRUSE` before `bind` and never `SO_REUSEADDR` on Windows (a recording socket in the
  unit test; on the Windows leg a second bind of the same port from the same account FAILS, also with
  `SO_REUSEADDR`); an AST fence over `native/engine` finds no `.bind(`, `create_server(`, `TCPSite(` or
  `start_server(` outside `net.py`. (8) t01 and t02 differ from the reference only by `INTENTIONAL`
  entries.""")

# ---------- C4-07 ----------
d.rep("""- **Summary.** Write `native/engine/edubotics_station/` front (`__main__.py`, `front.py`, `zones.py`,
  `session.py`, `ports.py`, `static.py`, `proxy.py`, `logging_redact.py`): Appendix 4 B2 and B3 for the
  LOCAL zone and the internal hop. The lan zone's listener is NOT bound in this package (C7-03).
- **dependsOn** C4-06 · **externalGates** `B-S12` (a second Windows account gets nothing), `SPIKE-RUN`""",
"""- **Summary.** Write `native/engine/edubotics_station/` front (`__main__.py`, `front.py`, `zones.py`,
  `session.py`, `ports.py`, `static.py`, `proxy.py`, `logging_redact.py`): Appendix 4 B2 and B3 for the
  LOCAL zone and the internal hops (the robot tier's port and the Daten sidecar's port, both reported
  on the control channel, both with the internal header). Revision 4 (F-11): the listener is our own
  exclusive socket on `127.0.0.1` only; the station REPORTS its bound port to its parent (`port`,
  then `ready`) and a stored port that cannot be bound is answered `bind_failed`, never left silently;
  `Host` must be exactly `127.0.0.1:<P>`; `PORT_BASE` / `PORT_SPAN` lie below 49152; `/__session`
  answers `no-referrer` and `no-store` and takes an encoded `next`. Static files are served from the
  build's `web-manifest.json` only (F-15). The lan zone's listener is NOT bound in this package (C7-03).
- **dependsOn** C4-06, C4-05c · **externalGates** `B-S12` (a second Windows account gets nothing —
  extended in the main file's §3.1 by "another account binds `0.0.0.0:P` and `[::]:P`, before and
  after the station"), `PROOF-RUN`""")
d.rep("""- **acceptance** (1) `Host: evil.example` → connection closed, on every path (the cases of
  `RAS/tests/test_student_nginx_rebinding.py`, ported).""",
"""- **acceptance** (1) `Host: evil.example` and `Host: localhost:<P>` → connection closed, on every path
  (the cases of `RAS/tests/test_student_nginx_rebinding.py`, ported; only `127.0.0.1:<P>` is served).""")
d.rep("""(6) `stable_port(sid)` returns the same port on a second call
  and the next free one when the first is taken; the chosen port is persisted. (7) The relay keeps a
  `/rosbridge` connection open across a robot-tier restart attempt only until the tier's socket
  closes, then closes the browser side with code 1012 so `rosConnectionManager` reconnects.""",
"""(6) `test_stable_port.py`: `stable_port(sid)` answers the same port on a second call; on an
  account's FIRST start (nothing stored) a taken port is skipped upwards and the result is stored;
  with a STORED port held by a foreign socket the station sends `bind_failed {port}`, binds nothing,
  stores nothing and serves nothing; only `rebind {new_port: true}` makes it take the next free port,
  store it and write one German Protokoll line; every port it can choose lies in `[1024, 49152)`.
  (7) The relay keeps a `/rosbridge` connection open across a robot-tier restart attempt only until
  the tier's socket closes, then closes the browser side with code 1012 so `rosConnectionManager`
  reconnects. (8) The station's first control events are `port {port}` and then `ready`, and the port
  it reports is the one its socket is bound to (`getsockname`). (9) `/__session`: the 303 carries
  `Referrer-Policy: no-referrer` and `Cache-Control: no-store`; `next` is percent-decoded once and
  must be a same-origin relative path (`//evil.example`, `http://evil.example/`, a backslash form and
  a missing `next` are 400). (10) `/daten-api/…` is relayed to the sidecar's reported port with the
  internal header and without the cookie; while no port is known the answer is 502
  `{"error":"sidecar_down"}`; a new `port` event moves the hop without a restart. (11) A path that is
  not in `web-manifest.json` is answered by the SPA fallback and never read from disk (`/../x`,
  `/static/..%2f..%2fsecret`). (12) The listener is created by `listen_exclusive` (C4-06's fence
  covers this package).""")

# ---------- C4-08a (rewritten) ----------
d.replace_section('C4-08a', r"""## C4-08a — The station's `/api/system`, the kit and user state, policy, and ownership of every child
- **Summary.** Write `native/engine/edubotics_station/system_api.py`, `settings.py` (the USER root's
  `settings.json`), `kit_state.py` (the KIT root: `kit.json`, `owner.lock`, the channel rule and the
  kit-root trust check — Appendix 4 B6, owner R8), `policy.py` (`LanMode`, `UpdateMode`, the
  `DataRoot` template and its refusals), `supervisor.py`, `robot_env.py` (`FORWARDED`, `RETIRED`, and
  the values the station computes for a child: the three `HF_*` variables, `EDUBOTICS_CALIB_DIR` =
  `<kit root>\calib`, `EDUBOTICS_DATA_ROOT`, `EDUBOTICS_SCENE_CAMERA_PROFILE` and
  `EDUBOTICS_WRIST_CAMERA` from the kit state), `protokoll.py` (the ring, `MARKERS`, the pumps of
  every child's `stdout` / `stderr` into ring and rotating log), `netcheck.py`, `texts_de.py`; record
  the contract fixture from the Pi agent (Appendix 4 B4).
  **The supervisor owns every child** (Appendix 4 B1): the capture process for the whole app session;
  the arm link and the robot tier as a PAIR per „Umgebung starten" (one fresh pre-connected pipe, the
  arm link first, the station's own copies closed — seam §1); the start order arm link → robot tier →
  on its `ready` the capture `bridge_start`, sent again after every robot-tier respawn; the stop order
  robot tier → capture `bridge_stop` → arm link; the robot-tier respawn after 2.0 s (R13 of
  Appendix 1) with the pair rule and the back-off; ONE kill-on-close Job Object for its children;
  `<user root>\run\station.lock` (pid, creation time, image path) so that a station that survived a
  killed host is found and ended by the next start; EOF on the host's control channel = an orderly
  stop of everything inside `STATION_PARENT_GONE_BUDGET_S` (130 s); `session_end` = no glide, a 4 s
  finalize budget, no torque change. The arm link and the capture process are started through two
  small adapters that this package gives FAKE implementations for tests; the real ones arrive with
  C4-09 and C4-10.
  **`hardware_ready` and `arms_identified`** are defined as in Appendix 4 B4 (owner R6: a follower
  that is found, provisioned and compatible, and the kit lock held — never a leader); in this package
  they come from the fake adapter's verdict.
- **dependsOn** C4-07 · **externalGates** —
- **layers** native-engine
- **files.may** the files above, `native/tests/tools/record_system_contract.py`,
  `native/tests/fixtures/system_api_contract.json`, `native/tests/system_contract_intentional.py`,
  `native/tests/test_system_api_contract.py`, `native/tests/test_station_lifecycle.py`,
  `native/tests/test_supervisor.py`, `native/tests/test_session_end.py`,
  `native/tests/test_kit_state.py`, `native/tests/test_robot_env.py`, `native/tests/test_policy.py`,
  `native/tests/test_texts_de.py`, `.github/scripts/german_detail_lint.py` (one scope),
  `RAS/tests/test_scene_profile_value_table.py`
- **files.mustNot** `RAS/pi_agent/**` (read only), `MGR/**`, `PKG/**`
- **testCommands** T-NATIVE (the eight test files), T-DEPSFREE (`-p "test_scene_profile_value_table.py"`),
  `python .github/scripts/german_detail_lint.py`
- **acceptance** (1) Key-set and type equality with the fixture for every route of B4, differences
  only in `system_contract_intentional.py`. (2) Nothing but `POST /environment/start` starts a robot
  tier; a station ends, at its own start, the station its `station.lock` names when pid, creation time
  AND image path match a running process, and nothing else. (3) **`test_hardware_ready_needs_no_leader`**:
  with the verdict `follower='ok', leader='absent'` (`leader_absent`) `hardware_ready` is true and
  `arms_identified` is `{follower: <label>, leader: null, both: false}`; a follower that is not
  provisioned, `app_too_old`, or a kit lock held by another account make it false, each with its
  German sentence; `environment/start` while it is false → 409 with that `message`; while a start is
  in flight → 503 within the bounded wait (the Pi's `_LIFECYCLE_LOCK_WAIT_S` rule), never a blocked
  request. (4) `test_robot_env.py`: every `EDUBOTICS_*` name the server package reads is in
  `FORWARDED` or `RETIRED`; `RETIRED` names the compose-only keys with the reason; the three `HF_*`
  variables, the calibration directory and the data root are in the environment of the robot tier,
  the sidecar and the capture process, and no module under `native/engine/edubotics_robot` assigns
  one of them. (5) Three robot-tier exits inside 60 s stop the respawn and put a German `[FEHLER]` line
  into the Protokoll. (6) `test_station_lifecycle.py`: the start and stop orders above;
  **`test_capture_follows_a_respawned_robot_tier`** (the second `bridge_start` carries the NEW ingest
  port and preamble); the arm link and the robot tier are restarted as a pair with a new pipe, and
  after the station closed its copies a fake peer's death is seen by the survivor within 1 s.
  (7) `test_kit_state.py`: the kit root is `%ProgramData%\EduBoticsStation\kit` when the app runs from
  under `%ProgramFiles%` and `%LOCALAPPDATA%\EduBoticsStation\kit` otherwise (both injected); a machine
  kit root that is a reparse point, or whose owner is neither Administrators nor SYSTEM, is refused in
  German and never created; **`test_a_second_account_sees_the_kit_s_arm_check`** (two user roots, one
  kit root: the second account's station reads the first one's `kit.json` and hands the same
  calibration directory to its robot tier); **`test_a_second_account_is_told_who_holds_the_kit`**
  (`owner.lock` held → `KIT_IN_USE_DE` naming the account, `hardware_ready` false, `/status` still
  answers). (8) `test_policy.py`: a `DataRoot` without `%USERNAME%` or `%USERSID%`, on a network share,
  on a volume that is not NTFS (the volume query is injected), or under one of the WSL product's
  folders is refused in German at start; the WebView profile path ignores `DataRoot`; an install under
  `%ProgramFiles%` reads `update_mode: "managed"` even with the key absent; no code path opens the
  policy key for writing (AST). (9) `test_supervisor.py`: every child is started through
  `spawn_child`; on the Windows leg killing the station ends its children within 2 s (the Job); a host
  channel that reaches EOF makes the station stop its children in the stop order and exit within the
  budget, and a fake robot tier that holds a recording open receives `shutdown` and is given its 40 s.
  (10) `test_session_end.py`: `shutdown {reason: session_end}` sends the tier `session_end {budget_s:
  4}`, calls nothing on the fake arm link and exits within 6 s. (11) The Protokoll ring holds marker
  lines only, the log files everything; a line that names a `/daten-api/` or `/pair/` path reaches
  neither. (12) `POST /scan-arms` while the robot tier is up → 409 `SCAN_WHILE_RUNNING_DE`; `force`
  keeps the Pi's meaning. (13) `POST /factory-reset` is refused from a lan session (`local_only`),
  and in the local zone deletes the user root's `datasets`, `hf`, `run`, `settings.json` and the kit
  state, and answers no `setup_code`.
- **Failing tests** `native/tests/test_system_api_contract.py::test_status_keys_and_types` and
  `::test_hardware_ready_needs_no_leader`.
- **risk** high · **lenses** correctness, delivery, regression
""")

# ---------- C4-08b ----------
d.rep("""- **Summary.** The six named React changes of Appendix 4 B5, rows RC-1 to RC-6, and nothing else.""",
"""- **Summary.** The six named React changes of Appendix 4 B5, rows RC-1 to RC-6 as revision 4 completed
  them (F-15: the startup-gate ROUTER, the marker retry, the System page's `pi`-only texts, the
  leaderless arm pill of owner R6), and nothing else.""")
d.rep("""(4) The teacher web build's snapshot tests are unchanged. (5) `SystemPage` snapshot for
  `host_kind: 'pi'` equals today's.""",
"""(4) The teacher web build's snapshot tests are unchanged. (5) `SystemPage` snapshot for
  `host_kind: 'pi'` equals today's. (6) **Station marker, loopback page, robot tier down: no
  full-screen gate** — the System tab is reachable and „Umgebung starten" clickable
  (`stationWording.test.jsx`; red today: `StartupGateRouter` routes on `piMode`, so a station page gets
  `StartupGateImpl`, CONFIRMED). (7) A marker fetch that times out on `http://127.0.0.1:5173/` retries
  and never selects `http://localhost:8769`; a 404 there resolves at once as today. (8) For
  `host_kind: 'windows'` the page shows neither the „Etikett am Gerät" card, nor the `dialout` /
  `video` help, nor the „Einrichtungscode" sentence. (9) With `arms_identified.leader` null and
  `hardware_ready` true the pill reads „Follower erkannt, kein Leader" with its line, and „Umgebung
  starten" is enabled.""")
d.save()
