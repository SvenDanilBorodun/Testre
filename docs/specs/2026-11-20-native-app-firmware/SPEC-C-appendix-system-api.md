# SPEC C — Appendix 4: processes, trust zones, the station's HTTP surface, the `/api/system` contract and every named React change

Belongs to `SPEC-C-native-app.md`. Used by C4-05, C4-05c, C4-06, C4-07, C4-08a, C4-08b, C4-09, C4-10, C4-12, C5-02,
C5-04, C7-01, C7-02, C7-03, C7-04, C7-05.
Everything here is DESIGN (mine) unless tagged CONFIRMED (read in the code or run; the probe is in the main
file's §11) or PLAUSIBLE (argued, or read in a primary source by a reviewer's agent and not re-observed by me).

---

**Revision 2 (2026-11-25).** The data root moved out of the WSL product's folder (B6); the import
routes are gone and the upload-first notice's key and route are in (B4, owner Q-C3); maintenance on a
lan session is decided (Q-C7); the firmware route and the `embedded` flag follow spec B's pilot
artefact (SPEC-B §8.1).

**Revision 4 (2026-11-28, review fold; main file §14).** Rewritten: B1 (the Daten sidecar and the capture
process have owners, start order, how every child is created, the five ways a session ends: F-1, F-2,
F-13, F-14), B2 (exclusive listeners, the reported port, pairing, maintenance at the PC only: F-11, F-30,
R12), B3 (the stream topic's `/compressed` suffix, the sidecar hop, the static manifest: F-6, F-1, F-15),
B4 (`hardware_ready` without a leader, the new routes and keys: F-3, F-15, F-25, F-29, R6, R12), B5 (RC-1,
RC-4, RC-6, RC-7, RC-8, RC-10, RC-11 corrected; new RC-13, RC-14, RC-15: F-15, F-21, F-22, F-29), B6 (kit
state per PC, the `DataRoot` template: F-12, R8). **After the independent check and spec B's final
seam terms (main file §14.4):** the arm link's 120 s wait for the first hello and the four named stop
budgets (B1.3); ONE owner for ending a stale station (the next host); the leaderless leader row
carries no sentence (B4, RC-6); `firmware/update` only with torque mask 0; the 409 of
`/scene-camera-profile`; RC-10 reads `null`. **Owner R17 (2026-11-29, answers OQ-1):** one
calibration folder per Windows account inside the kit root; the kit uses the newest admitted arm
check of any account; the System page names its author (B6, B4, RC-6).

**Revision 7 (2026-12-02/06, final verification; `VERIFY-C-2026-12-02.md`).** Re-checked route by route against
`pi_agent/agent.py`, `pi_auth.py`, `roboter_studio_control.py` and React at `7822a590` (2.41.6). Changed: B1.4 („Stoppen"
stays clickable while the arm is torqued; the forward fall; the logoff mechanism; the killed host; QPC through sleep
CONFIRMED), B2 (the listener note's reason; a POST Origin check in the local zone; the lan listener's loopback peer;
pairing before any cloud call), B3 (four stream shapes; what today's reference does with the hero's), B4
(`scan_requires_leader`; 400 not 409 at `environment/start`; the network check's real list and its trust store; the
robot-key directory; the camera device id; the notice's zone; the source list), B5 (symbols instead of line numbers;
RC-6's two leaderless texts; RC-10's path), B6 (the skip in the kit race; the store's file list; the kit root's OWNER
RIGHTS ACE, the parent folder and the owner at creation; `owner.lock`'s sharing; the record-rule setting).

**Revision 7, owner answers 2026-12-06** (`SPEC-DECISIONS.md` „Final verification answers"; main file §12.3). B6: a
skipped arm check acts KIT-WIDE — both record kinds race and a camera-only winner is copied with its own marker
(OQ-C4); `settings.json` gets no `record_rule` (OQ-C3, decided). B4: `/status.kit.arm_check` gains `kind`. B5: RC-6's
kit line names a skip.

**Revision 8 (2026-12-07, verification against release 2.41.9, `VERIFY-BC-2026-12-07.md`).** B3's `/video/stream` row describes 2.41.9's one URL
builder and reader and 2.41.7's RELIABLE preview; RC-5 names `usePreviewStream.js` (finding 6). RC-15's test path
(finding 13).

**Revision 10 (2026-12-11, owner N8 and N1; main file revision 10).** B2: what spike S12 measured on Windows (run 2):
`0.0.0.0:P` and `[::]:P` DO bind beside our exclusive `127.0.0.1:P`; nobody can take `127.0.0.1:P`, and wildcard
listeners of another account receive none of its requests; `localhost` tries `::1` first and a foreign `[::]:P`
listener receives that connection — so the host navigates to the IPv4 literal only, never to `localhost`. B3's camera
row: `/cameras/scan`'s `path` and `kit.json`'s roles are the Media Foundation symbolic link (C4-10b).

**Revision 9 (2026-12-11).** B3's `/video/stream` row: the MJPEG source sends at most `max_fps` parts a second per
stream (OD-CAM-5; C4-06).

## B1. Process tree (what "the engine" of PLAN §1 is made of)

```
EduBotics.exe (launcher: reads {app}\current.txt, starts {app}\app-<version>\…)      C7-01
 └─ pythonw -I -m edubotics_host                    HOST: window, supervisor of the station, updater,
     │                                               close guard. Nothing else. Holds the single-instance
     │                                               mutex AND <user root>\run\host.lock (C4-12).
     └─ python -I -m edubotics_station              STATION (always up while the app runs):
         │   HTTP front on 127.0.0.1:<stable per-user port> [+ LAN listener, IT policy only]
         │   static React build · session checks · /api/system · proxies to the robot tier and
         │   to the Daten sidecar · holds the kit lock (B6) · holds ONE kill-on-close Job Object
         │   for its children
         ├─ python -I -m edubotics_capture          CAPTURE (whole app session, F-2): camera
         │                                           enumeration, preview and the tower probe on its
         │                                           control channel; its BRIDGE to the ingest runs
         │                                           only while the robot tier is up
         ├─ <spec B's arm-link process>             started before, stopped after the robot tier;
         │                                           its one client is the robot tier
         ├─ python -I -m edubotics_robot            ROBOT TIER (only between „Umgebung starten" and
         │    │                                      „Stoppen"): today's node on the compatibility
         │    │   runtime · rosbridge subset · MJPEG source · arm bridge (client of the arm link) ·
         │    │   capture ingest · code RPC server · holds ONE kill-on-close Job Object for ITS children
         │    ├─ python -I -m physical_ai_server.daten.http_server --host 127.0.0.1 --port 0 --native
         │    │                                      DATEN SIDECAR: started, respawned and stopped by
         │    │                                      the robot tier (C4-05c, F-1)
         │    └─ HF worker (spawn) · download worker · edit worker  (as today)
         ├─ <a SHORT-LIVED arm-link process>        only while the robot tier is down or dead; its one
         │                                           client is the STATION: discovery / „Arme
         │                                           verbinden" (C4-09) and the dead-tier end (R7, C5-04)
         └─ python -I -m edubotics_sandbox.broker   (Phase 6; student runs are its children)
```

Why the engine is two processes (station + robot tier), decided from the code:

1. **Respawn without a page reload.** Today a node crash is healed by the launch's `respawn` (2 s) while
   nginx keeps serving the page; React shows „Getrennt" and reconnects (`rosConnectionManager`). A single
   engine process would take the page's own origin server down with every node exit.
2. **A fresh process per „Umgebung starten".** Many invariants are "per boot of the node": the
   activation gate is back at `idle`, the HF token slot is empty, `mat_check_last` is "the last `ok`
   result of this boot", the ephemeral token key is new, `SimArm` is rebuilt. Today a compose `up`
   gives a fresh container. Starting the robot tier as a child per start keeps every one of them with
   no code change.
3. **The System page must work with the robot tier down** (it is the setup wizard), exactly like the
   Pi, where the agent and the manager outlive the robot tier.

The station is what the Pi agent plus nginx are today; the robot tier is what the two robot containers
are. Nothing else changes role.

### B1.1 Who owns the Daten sidecar (F-1; CONFIRMED gap, probe P33)

Today the sidecar is started by the ROS LAUNCH file (`physical_ai_server_bringup.launch.py::daten_sidecar`:
`ExecuteProcess`, `prefix='nice -n 10'`, `respawn=True`, `respawn_delay=2.0`, `sigterm_timeout='3'`), and
`daten/http_server.py::make_server(host='0.0.0.0', port=C.HTTP_PORT …)` binds every interface on the fixed
port 8095; `main()` takes no argument (CONFIRMED). There is no launch file in the native app, so the
**robot tier** owns it (`edubotics_robot/sidecar.py`, C4-05c):

- start: when the robot tier starts, before the node's `main()` runs and independent of it (the
  link-token secret file is created by whichever of the two comes first,
  `link_tokens.load_or_create_secret`, unchanged), as a low-priority child
  (`edubotics_proc.spawn_child(…, low_priority=True)`; C5-05's `spawn_low_priority` takes over the
  priority part on Windows) with the two NEW arguments `--host 127.0.0.1 --port 0` of
  `http_server.main()`;
- the sidecar binds its own socket exclusively (B2), prints ONE line `READY <port>` on stdout and takes
  the tier's internal secret as the first line of its stdin; **`X-EduBotics-Internal` is compared
  constant-time BEFORE any link token is parsed** (a request without it is answered 404 JSON, no token
  work, nothing logged with the path);
- respawn: 2.0 s after an exit, with the supervisor's back-off (three exits inside 60 s → 30 s pause and
  one German `[FEHLER]` line); every (re)start reports the new port to the station as the control event
  `port` (B1.3); between an exit and the next `READY` the station's proxy answers 502
  `{"error":"sidecar_down"}` (the page's Daten API already retries that code);
- stop: before the robot tier's own exit (terminate, 3 s, then kill — the launch's `sigterm_timeout`);
- environment: `HF_HUB_DISABLE_TELEMETRY=1`, `HF_HUB_DISABLE_IMPLICIT_TOKEN=1` (from C5-06 on) and
  `HF_HOME` are in the environment the STATION hands the robot tier and are inherited — never set after
  an import (F-20).

The POSIX default of `make_server` and `main()` stays `0.0.0.0:8095` byte for byte, so `release/2.41`,
the nginx blocks and `tests/test_daten_contract_lockstep.py` are untouched. **On Windows the sidecar's
import closure needs C5-05** (`daten.library` → `hub_sync` imports `fcntl` at module top, CONFIRMED P3):
until C5-05 the Windows robot tier reports `port daten null` with the code `sidecar_unavailable`, the
proxy answers the same 502 and the gap is one entry of `platform_skips.json` that C5-05 closes.

### B1.2 Who owns the capture process (F-2; CONFIRMED gaps, probes P35 and P36)

`/cameras/scan`, `/cameras/preview` and the tower-camera probe are SETUP steps that run before „Umgebung
starten", and Windows gives a camera to one process at a time. So the capture process is the station's
child for the **whole app session**, not a child of the environment:

| When | What the capture process does |
|---|---|
| station start | starts idle; serves `scan`, `preview_start/stop`, `probe` on its control channel |
| `preview_start` | one preview worker per device (`crop_to_target_aspect`), MJPEG to the station |
| `probe` (ticking „Turm-Kamera") | **stops every preview first**, then `camera_bridge.probe_scene_camera(index, log=…)`, which itself retries the open `PROBE_OPEN_ATTEMPTS` (3) × `PROBE_OPEN_RETRY_S` „(the previews have just released the device)"; afterwards the previews it stopped are started again (`gui_app.py::_on_tower_camera_toggled`'s order, CONFIRMED) |
| „Umgebung starten", after the robot tier's `ready` | `bridge_start {ingest_port, preamble, roles, profile}`: **stops every preview first** („previews stop before the capture bridge claims devices", CLAUDE.md), then builds `camera_bridge.CameraBridge(host='127.0.0.1', port=ingest_port)` |
| robot tier respawned (new process, new ingest port and preamble) | the station sends `bridge_start` again; the capture process stops its bridge and builds a new one — `CameraBridge` fixes host and port at construction (CONFIRMED) |
| „Stoppen" | `bridge_stop`, AFTER the robot tier has stopped (VA-07: the cameras are the recording's sources and outlive the recorder) |
| capture process exits unexpectedly | the station restarts it (back-off as above) and re-sends `bridge_start` while the tier is up; the recorder sees a source stop, never a crash |

**Its OpenCV is the FULL wheel, in a site directory of its own** (`{app}\app-<version>\site-capture`):
`opencv-python-headless` is built with `-DWITH_MSMF=OFF`, so it has no Media Foundation backend, and
`win_camera.open_scene_capture` opens `cv2.CAP_MSMF` (the WSL GUI pins the full wheel for exactly this
reason: `gui/requirements.txt`, the comment above `opencv-python>=4.8`, CONFIRMED; revision 7: opencv-python's `setup.py` has `if build_headless: … cmake_args.append("-DWITH_MSMF=OFF")`, CONFIRMED by a reviewer's read). The pins are the WSL GUI's at the cut —
`opencv-python==5.0.0.93`, `numpy==2.4.6` today (`gui/requirements.lock`, CONFIRMED; a cp37-abi3
`win_amd64` wheel exists, P35) — because release 2.41.2's probe fix was derived from that OpenCV's
`cap_msmf.cpp`. The engine keeps `opencv-python-headless` (LeRobot 0.5.1's own requirement). No process
imports both: each site directory holds exactly one `cv2`. An `ImportError` of `cv2` in the capture
process (a Windows N edition without the Media Feature Pack; PLAUSIBLE, opencv-python's README) is
caught: the process stays up without cameras and `/status.capture` says so in German (B4).

### B1.3 How every child is created, and how parent and child talk (F-14, F-13)

ONE helper, `edubotics_proc.spawn_child()` (stdlib only; `native/engine/edubotics_proc/`, created in
C4-05), is the only way the host, the station, the robot tier and the sandbox broker start a process
(an AST fence fails on any other `subprocess.Popen` / `multiprocessing.Process` start site outside it and
outside the server package's own three workers, which are wrapped at their start sites in C5-05):

- **No console window, defined handles.** `CREATE_NO_WINDOW`; stdin, stdout and stderr are always pipes
  or `NUL`, never inherited from a `pythonw` parent (where `sys.stdout` is `None` — the server package
  still `print()`s).
- **Secrets on stdin, never in `argv` or the environment**: the first stdin lines carry the internal
  secret, the one-time key, the capture preamble. (The arm link needs none: its IPC is a pre-connected
  pipe, below.)
- **The arm link's IPC is spec B's, exactly (seam, `scratch/fold-seam.md` §1 = SPEC-B §8.2 rev. 4).** The
  station creates ONE `multiprocessing.Pipe(duplex=True)` per arm-link process, starts the ARM LINK first
  with one end (`python -I -m edubotics_armlink --ipc-handle <int> …`), then the ROBOT TIER with the other
  end (its number in the tier's `argv`; the tier builds `ArmLinkClient.from_handle(<int>)`), and then
  **closes both of its own copies** — with them open a dead peer is never seen (spec B's probe). Each end
  is handed over as an inheritable handle in the child's explicit handle list
  (`STARTUPINFO(lpAttributeList={'handle_list': [h]})`, `close_fds=True`; POSIX `pass_fds`). No pipe
  name, no listener, no authkey. The arm link waits `IPC_HELLO_WAIT_S` = 120 s for the robot tier's
  FIRST `I_HELLO` (spec B's final value; a begun frame has 2 s) and exits with code 4 otherwise, so the
  tier connects from its `bootstrap`, before it imports the node (C4-09), and an exit 4 is a failed
  start of the pair. One client per arm-link process: the station restarts the arm link and
  the robot tier AS A PAIR, and its own short-lived client (`ArmLinkClient.from_connection(conn)`) always
  gets a NEW arm-link process.
- **A duplex control channel** per child: one inherited pipe (the handle is in the child's explicit
  handle list; its NUMBER, which is no secret, is the argument `--control <n>`), JSON lines both ways.
  `stdout` / `stderr` of every child are pumped by the parent into the rotating English log
  (`<user root>\logs\<process>.log`) and, for lines that carry a German Protokoll marker, into the
  Protokoll ring (Appendix 1 A1 rule 5).
- **EOF is "the parent is gone".** Every child's control reader treats EOF like `shutdown`: the robot
  tier finalizes a running recording inside its 30 s budget and exits; the station stops its children
  in the stop order with the normal budgets and exits.
- **A kill-on-close Job Object is the backstop one level down**: the station holds one for its children,
  the robot tier one for its children, the broker one per student run. When such a parent dies WITHOUT
  running its stop (a crash, „Task beenden"), Windows ends its children at once — a hard end of the
  session, as a `SIGKILL` is today. **The host holds NO kill-on-close job for the station**: when the
  host is killed, the station must live long enough to finalize a recording (the EOF path above).
  A station that survives its host and hangs is found by the next start: `<user root>\run\station.lock`
  (written by the station at its start, C4-08a) holds its pid, creation time and image path, and a
  new HOST waits for exactly that process (all three must match) before it starts its own, and ends it only after
  its own last resort is over (corrected 2026-12-25, C4-12a: it may be saving a recording). One owner of
  that step (C4-12) and one test (`test_host_supervisor.py`); a station never ends another process.
- **Budgets (named once, C4-08a's `supervisor.py`, held in order by `test_stop_budget.py`):** the
  node's finalize 30 s < `ROBOT_TIER_STOP_BUDGET_S` 40 s < `STATION_STOP_BUDGET_S` 120 s <
  `STATION_PARENT_GONE_BUDGET_S` 130 s.

Control events, named here so every package uses the same words:

| Channel | Parent → child | Child → parent |
|---|---|---|
| host ↔ station | `shutdown {reason: window_closed \| session_end \| update}`, `rebind {new_port: bool}`, `new_session {key}` (C4-12: the window's browser process died) | `port {port}` (after a successful bind, before `ready`), `bind_failed {port}`, `ready`, `session_ready` (C4-12, the answer to `new_session`), `close` (the orderly end is done: the host may exit), `update {version}`. There is no event that makes the host open a URL: external links are the host's own business (C4-12) |
| station ↔ robot tier | `shutdown`, `orderly_end {force: bool}`, `session_end {budget_s}` | `ready {internal_port, ingest_port}`, `port {name: "daten", port \| null, code}`, `orderly_end_result {…}` |
| station ↔ capture | `scan`, `preview_start/stop`, `probe {device}`, `bridge_start {…}`, `bridge_stop`, `shutdown` | `scan_result`, `probe_result {reason_de, log_de}`, `state {ok, code}` |
| robot tier ↔ sidecar | (stdin: the secret; no control channel) | stdout `READY <port>` |

### B1.4 How a session ends: the healthy end, and the five ends that were unspecified (F-13; the third column is the fence)

| End | What happens | Fence |
|---|---|---|
| „Stoppen" / window close, robot tier healthy | C5-04's orderly end (finalize → rest-pose glide → torque off → tier exits → capture bridge → arm link). Until C5-04: today's rule (the page asks the tower question first) | `test_stop_flow.py`, `test_stop_budget.py` |
| „Stoppen" / window close, robot tier **dead or hung** (owner **R7**, Rule §2) | after `ROBOT_TIER_STOP_BUDGET_S` (40 s) the station kills the tier and FIRST ends the running arm-link process (it holds both COM ports exclusively; the board holds the arm and latches by mode 1.0 s later, an idle HOLD latches nothing — seam §1); it then starts a SHORT-LIVED arm-link process paired with the station itself, reads one follower sample, computes the fall direction (`feetech_geometry.limp_fall_direction`, the module the page's verdict already comes from), answers 409 `tier_dead` with it; the page shows today's tower question (always for `back` / `unknown`, never for `forward`) and re-sends with `force: true`; only then `torque_off()`, `shutdown()`. The same path serves `POST /environment/stop` when no tier runs and the arm is still torqued (within the five minutes before the board's own `idle_torque_off`) — revision 7: on `host_kind === 'windows'` the page keeps „Stoppen" ENABLED while `/status.arm.torqued` is not `false` (today `SystemPage.js` disables it on `!robotTierUp && !cloudOnly`, CONFIRMED, so after a cancelled `tier_dead` question the station has killed the tier and the button could never send this request again; only closing the window would) and a cancelled question can be asked again (RC-6; `SystemPage.station.test.jsx`: tier down and `arm.torqued: true` → the button is enabled, a 409 `tier_dead` opens `TowerStopDialog`). The healthy end's `rest_glide_refused` follows the same fall rule: asked for `back` / `unknown`, never for `forward` (C5-04). Nothing is glided: no planner runs without the node | `test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question` |
| Windows session end (logoff, shutdown) | the HOST reacts to the session-ending event — revision 7: only the host owns a window; the windowless station and tier get neither `CTRL_LOGOFF_EVENT` (Microsoft's HandlerRoutine: „received only by services“) nor `WM_QUERYENDSESSION`, so the host holds the logoff with `ShutdownBlockReasonCreate` in its `WM_QUERYENDSESSION` / `SessionEnding` handler for at most 5 s; whether the children survive that window is a Windows-leg measurement —: `shutdown {reason: session_end}`; the station sends the tier `session_end {budget_s: 4}`: no glide, the recorder finalizes what fits (else the crash marker says so at the next start), heartbeats stop, **no torque change**. The board's watchdog latches and holds within 1.0 s, and spec B's rule switches torque off `T_IDLE_TORQUE_OFF_S` = 300 s after the last heartbeat (owner R5; latch `IDLE_TORQUE_OFF`, event `idle_torque_off`; the arm then falls limp where it is — the user guide says so, and that a V1 may fall back toward the tower) | `test_session_end.py` |
| the PC sleeps (the monotonic clock keeps counting through suspend; revision 7 CONFIRMED: Microsoft's „Acquiring high-resolution time stamps" — QPC counts „including the time when the machine was in a sleep state such as standby, hibernate, or connected standby" — and CPython 3.13's `time.monotonic` is QPC) | one scenario pins it: the clock jumps 60 s between two ticks → a running recording ends like a stopped source, the slot sampler gives up the overdue slots (no burst), the heartbeat sends at most one beat per tick, the arm link's latch or reconnect makes the activation state `failed`: a new activation is needed | `test_clock_jump.py` (an injected clock; no rclpy) |
| the host is killed | EOF chain (B1.3): the station finalizes through the tier, stops its children and exits inside `STATION_PARENT_GONE_BUDGET_S` (130 s); the stable port, both COM ports and the cameras are free afterwards. The arm (revision 7): no glide — EOF is `shutdown`, not `orderly_end` —; the board holds and switches torque off 300 s later, as in the logoff row | `test_host_supervisor.py::test_killing_the_host_leaves_no_process_and_frees_the_port` (Windows leg) |
| a second Windows account starts the app (fast user switching) while the first holds the kit | the second station cannot take the kit lock (B6): its System page says `KIT_IN_USE_DE` („Der Roboter wird gerade unter dem Windows-Konto „{name}“ an diesem PC benutzt. Dort zuerst die Umgebung stoppen oder EduBotics schließen."), `hardware_ready` is false, the cloud pages work; with a per-user install (no shared kit) the arm link's `port_busy` verdict carries spec B's sentence instead | `test_station_lifecycle.py::test_a_second_account_is_told_who_holds_the_kit` |

## B2. Trust zones and sessions

| Zone | Listener | Who | Proof of identity | What it may do |
|---|---|---|---|---|
| **local** | `127.0.0.1:<P>`, IPv4 loopback only, **exclusive** (below). `P` = `stable_port(user SID)`: `PORT_BASE + (sha256(SID)[:2] mod PORT_SPAN)`, stored in `<user root>\settings.json` and reused (the SPA's localStorage and IndexedDB live under the origin, so `P` must not change between launches; research/03 §8.3) | the app's own WebView2 window | cookie `edubotics_host_session` (256 random bits, `HttpOnly; SameSite=Strict; Path=/`), set by `GET /__session?k=<one-time key>&next=<url-encoded relative path>`; the host hands `k` to the station on its stdin BEFORE the station reports `ready`; `k` is single-use (a second use is 403) | everything; it is the Pi agent's "loopback peer" (`AgentApp.peer_is_trusted`): the maintenance routes included — as with today's Windows GUI, whoever sits at the PC may set it up |
| **lan** | `0.0.0.0:<LAN_PORT>`, exclusive — bound ONLY while `HKLM\SOFTWARE\Policies\EduBotics\LanMode = 1` (written by the per-machine installer; a standard user cannot write it) | an iPad browser on the school network | three things, all needed (owner **R12**): (1) **pairing** — the browser opened `/pair/<pairing secret>` from the QR code shown in the PC's own window; (2) the Pi's robot login, without the claim step: one-time cloud ticket → cookie `edubotics_pi_session` (same name, TTL rule, caps and LRU rule as `pi_agent/pi_auth.py`); (3) the session is used from the **client address** it was created from | what a robot session may do on a Pi, **except every maintenance route and both updates**: factory reset, scene-camera profile, wrist camera, robot type, app update and firmware update are done at the PC only (403 `local_only`, `MAINTENANCE_AT_PC_DE`: „Das geht nur direkt am PC, an dem der Roboter angeschlossen ist."). This replaces Q-C7 |
| **internal** | robot tier `127.0.0.1:0` (rosbridge subset + MJPEG), Daten sidecar `127.0.0.1:0`, both exclusive | the station only | header `X-EduBotics-Internal: <256-bit secret>` minted per robot-tier start, handed to the tier on stdin and by the tier to the sidecar on stdin, compared constant-time; the sidecar checks it before its own link tokens (which stay as they are) | — |

Rules (each has a test in C4-07, the lan ones in C7-03):

- The zone comes from the ACCEPTING SOCKET, never from a header.
- **Every listener is created by our code as a socket with `SO_EXCLUSIVEADDRUSE` set before `bind`, and
  handed to the server as a socket** (aiohttp `web.SockSite`; `http.server` with the bound socket); a
  test asserts that `SO_REUSEADDR` is never set on Windows and that no code path lets a server create its
  own listening socket. (Microsoft's "Using SO_REUSEADDR and SO_EXCLUSIVEADDRUSE", PLAUSIBLE: on Windows
  `SO_REUSEADDR` lets another process bind the same address and port, and a WILDCARD listener can be shadowed on a
  specific address unless it is exclusive. Revision 7, CONFIRMED on CPython 3.13: `http.server.HTTPServer` and
  `socketserver` with `allow_reuse_address` DO set `SO_REUSEADDR` (`TCPServer.server_bind`), and
  `daten/http_server.py::Server` sets `allow_reuse_address = True` — revision 4's „Python sets neither option" was
  wrong; asyncio/aiohttp set nothing on Windows. Proven by spike S12 as extended in the main file's §3.1.)
  **Revision 10 — what S12 measured (run 2, 2026-12-11, GitHub's `windows-2025-vs2026`; owner N8):** a WILDCARD bind
  beside our exclusive `127.0.0.1:P` is NOT refused — `0.0.0.0:P` and `[::]:P` bind, by the same or another account —
  but nobody can take `127.0.0.1:P` itself, and wildcard listeners held and listening by another account receive none
  of the requests sent to `127.0.0.1:P`. What is NOT safe is the name: `localhost` tries `::1` first, and a foreign
  `[::]:P` listener receives that connection. That is why the host navigates to `http://127.0.0.1:<P>` only and the
  local zone refuses a `localhost` Host (below). The lan zone's own listener is a wildcard (`0.0.0.0:LAN_PORT`,
  exclusive); whether another account can bind `127.0.0.1:LAN_PORT` beside it was not measured — C7-03's Windows leg
  measures it before the lan zone ships.
  **Local zone, defence in depth (revision 7):** a POST whose `Origin` is present and is not `http://127.0.0.1:<P>` is
  403 — both surfaces this replaces have such a check (`agent.py::origin_allowed`,
  `roboter_studio_control.py::_origin_allowed`: scheme, host and port; an empty Origin refused). **Lan zone:**
  `0.0.0.0:LAN_PORT` is also reachable as `127.0.0.1:LAN_PORT` from every account on the PC, so
  `AgentApp.peer_is_trusted` (a loopback peer is trusted) and `client_ip`'s `X-Real-IP` are NOT ported: a loopback
  peer on the lan listener is an ordinary lan client (test: from 127.0.0.1 with no session → 401). The station
  checks the pairing cookie BEFORE any ticket redeem — an unpaired browser causes no cloud call; `piAuth.js::refuse`
  retries the unknown code `pair_required` every 15 s, so each retry would otherwise mint a cloud ticket.
- **The port is reported, never assumed.** The station binds, then sends `port {port}` to the host; the
  host navigates only to the literal `http://127.0.0.1:<that port>`, never to `localhost` and never to a
  stored or computed number. **A stored port that cannot be bound is never left silently**: the station
  sends `bind_failed`, the host shows a native German page — „EduBotics kann nicht starten: Der Anschluss
  {port} dieser App ist belegt (von einem anderen Programm oder einem anderen Windows-Konto)." — with
  „Erneut versuchen" and „Mit neuem Anschluss starten" („Dabei gehen die Anmeldung und lokale Entwürfe
  in diesem Fenster verloren."); only that button makes the station choose the next free port, store it
  and write one German Protokoll line. The first start of an account probes upwards from the derived
  port (nothing is stored yet, so nothing is lost).
- local zone: `Host` must be exactly `127.0.0.1:<P>` (else the connection is closed, nginx's 444 rule;
  `localhost:<P>` is refused too: it may resolve to `[::1]`, which the station does not bind); every
  path except `/__session` needs the host cookie (401 otherwise, no body that names a route); a
  WebSocket upgrade additionally needs `Origin` equal to `http://127.0.0.1:<P>` (an ABSENT Origin is
  refused — stricter than today's nginx, which admits it for the GUI's health check; the host's health
  check sends the cookie over plain HTTP instead). `/__session` answers 303 with `Set-Cookie`,
  `Referrer-Policy: no-referrer` and `Cache-Control: no-store`; `next` must decode to a same-origin
  relative path, e.g. `next=%2F%3F_v%3D3.1.0%26fresh%3D<nonce>`.
- lan zone: the Pi template's rules (`nginx.opi.conf.template`): `Host` must be an IP literal, a
  single-label name or `*.local` (421 otherwise); `/rosbridge`, `/video/stream` and `/daten-api/` need
  the robot session; `/api/system/*` enforces itself; the three proxied locations never forward the
  cookie; a POST with an empty Origin is refused. **Pairing** (R12): the station mints a 128-bit pairing
  secret at every app start and on „Neuen iPad-Code erzeugen" (which also revokes every lan session);
  it is shown only in the PC's own window (the URL and the QR code of `GET /api/system/lan/qr.svg`,
  local zone only); `GET /pair/<secret>` on the lan listener compares constant-time, sets the cookie
  `edubotics_pair` (`HttpOnly; SameSite=Strict; Path=/`; a server-minted value bound to the current
  secret's generation, never the secret itself) and answers 303 to `/`; a wrong or outdated secret is a
  403 German page („Dieser Code gilt nicht mehr. Bitte den QR-Code am PC neu scannen."), rate-limited
  per client address. `POST /auth/session` needs a valid pairing cookie next to the ticket, else 401
  `pair_required` with that sentence as `message` (`piAuth.js` shows an agent's own `message` for a
  code it does not know — CONFIRMED, so no React change). **Client address** (the "more than the
  cookie" of F-30): a session records the peer address of the socket that created it (there is no proxy
  in front of the lan listener) and is refused (401 `login_required`, the SPA re-exchanges) from any
  other address — a cookie that Safari sends to another PORT of the PC (cookies are not isolated by
  port, RFC 6265 §8.5) is worthless to the process listening there, because it would present it from
  the PC's own address. No path that contains `/pair/` is ever logged.
- Both zones: the four security headers of `nginx.conf` on every response, `Cache-Control: no-store` on
  `/index.html` and `/version.json`, `public, immutable` under `/static/`, `/daten-api/` GET/HEAD only
  with `Referrer-Policy: no-referrer`, and **no request line that contains `/daten-api/` is ever
  logged** (the path holds a link token).
- Plain HTTP on the LAN is accepted (owner, PLAN §2.3) and stated in the IT sheet (C7-03) with its
  residuals as they are: an active attacker on that network can read and change what an iPad sends and
  receives, the cloud login typed there included; a photographed QR code can be passed on until it is
  rotated; a spoofed client address is the same attacker. Because maintenance is at the PC only, no
  teacher or admin ever needs to log in on the HTTP origin.
- The inbound firewall rule (the per-machine installer's task, C7-03) has ONE name („EduBotics Station
  (iPad)") and is scoped to the program (the station's interpreter of the installed version,
  `{app}\app-<version>\python\python.exe`; the path changes with every version, so every per-machine
  install re-writes the rule — updates of that channel are IT's installs anyway), the protocol TCP, the
  local port `LAN_PORT`, the profiles Domain and Private (never Public) and the remote address
  `LocalSubnet`; uninstall removes it together with the policy key.

`PORT_BASE`, `PORT_SPAN` and `LAN_PORT` are constants of `edubotics_station/ports.py`, chosen in C4-07
**below 49152** (the dynamic range above it is for ephemeral ports and is partly reserved per boot on
PCs with Hyper-V or WSL2 — PLAUSIBLE, Microsoft) and recorded in the IT sheet; **no value is fixed by
this spec** except that `LAN_PORT` is one machine-wide literal (owner: "fixed machine-wide port") and
never 80, 5557, 8095, 8444, 8769 or 9090 (the old product may hold them on the same PC).

## B3. Paths the station serves

| Path | local zone | lan zone | Served by |
|---|---|---|---|
| `/__session` | exchanges `k` for the cookie, 303 to `next` (a same-origin relative path only); `no-referrer`, `no-store` | 404 | station |
| `/pair/<secret>` | 404 | sets the pairing cookie, 303 to `/` (B2) | station |
| every file of `{app}\…\web\` — the student build's output, listed in `web-manifest.json`, which the build writes (`index.html`, `/static/*`, `/fonts/*`, `/robots/*`, `/v1-urdf/*`, `/blockly-media/*`, `/tutorials/*`, `/third-party-licenses.txt`, `/version.json`, `/icon.svg`, `/favicon.ico`, `/logo192.png`, `/manifest.json`, `/robots.txt`, …) | cookie | public (the login page must load) | station; a path that is not in the manifest is the SPA fallback, never a file-system lookup |
| `/pi-mode.json` | `{"pi": false, "station": "windows"}` | `{"pi": true, "station": "windows"}` | station |
| `/rosbridge` (WebSocket) | cookie + own Origin | robot session + host-relative Origin | relayed to the robot tier's rosbridge subset |
| `/video/stream` (exact match) | cookie | robot session | relayed. **`type=ros_compressed` means "serve the bus topic `<topic>/compressed`"** — web_video_server's `compressed` transport appends the suffix itself, and React passes the BARE topic on purpose. Revision 9 (owner OD-CAM-5): the MJPEG source sends at most `max_fps` parts a second per stream — default 15, a URL `max_fps` of 1–30 overrides it, the newest frame, never re-encoded (C4-06); React sends no `max_fps`, so every view gets 15. Revision 8: since 2.41.9 React builds every stream URL with ONE function, `utils/mjpegStream.js::videoStreamUrl`: `/video/stream?[quality=<n>&]type=ros_compressed&default_transport=compressed&topic=<bare topic, raw, never percent-encoded>` (`quality` absent only for the calibration preview, `usePreviewStream.js`), and its reader `hooks/useMjpegStream.js` appends `&t=<ms>-<attempt>` to every connection attempt. The calibration preview `/edubotics/calibration_preview` is published RELIABLE depth 1 (2.41.7; `test_streamed_pictures_reliable.py`) and carries frames only while the step runs. A stream opened before its topic has a publisher waits for the first frame (web_video_server 2.1.1 ends after ~0.5 s: INTENTIONAL); the reader gives up after 8 s and reconnects. Wire shape = web_video_server's: `Content-Type: multipart/x-mixed-replace;boundary=<b>`, then per part `Content-Type: image/jpeg` and `Content-Length` before the newest frame's JPEG bytes, never re-encoded (C4-06 acceptance 6b). `topic` is percent-decoded once (kept for a hand-typed URL); `quality`, `default_transport` and `t` are ignored; any other `type` is 404 |
| `/daten-api/*` | cookie | robot session | relayed to the Daten sidecar's reported port with the internal header; 502 JSON `{"error":"sidecar_down"}` while the robot tier is down, while the sidecar restarts, and on Windows before C5-05 |
| `/api/system/*` | cookie | per route (B4) | station |
| anything else | SPA fallback `index.html` | SPA fallback | station |

## B4. `/api/system` — the Pi agent's contract, route by route

The contract's SOURCE is `robotis_ai_setup/pi_agent/agent.py` (router `_make_handler`, CONFIRMED route
list) and what `pages/SystemPage.js`, `utils/piMode.js`, `features/piAuth/piAuth.js`,
`components/PiUpdateGate.jsx`, `hooks/useRsBridgeStatus.js`, `features/hfToken/robotChannel.js` (`/robot-key`),
`hooks/useAgentUpdate.js` (`/update`, `/update/status`) and `components/Workshop/LeaderToggle.jsx` (the three
roboter-studio routes) read (revision 7: the last three were missing). It is made checkable by a FIXTURE:
`native/tests/fixtures/system_api_contract.json`, written by `native/tests/tools/record_system_contract.py`,
which drives the real `AgentApp` handlers with the fakes of `pi_agent/tests/test_agent_api.py` and
records, per route and outcome, the status code and every JSON key with its JSON type. The station's
handlers must answer the same key set and types; every difference is one entry of
`native/tests/system_contract_intentional.py` with its reason.

**Zone column.** "session" = the local cookie, or a lan robot session. "**local**" = the local zone only;
a lan session is answered 403 `local_only` with `MAINTENANCE_AT_PC_DE` (owner R12; this replaces the
Pi's teacher-or-admin rule, SA-12, for the station, because nothing proves a role in the local zone
and no privileged login should cross the plain-HTTP LAN).

**`hardware_ready` and `arms_identified` for the station (F-3, owner R6).** `hardware_ready` is true
exactly when the arm link's last verdict says: a follower board was found, it is provisioned, and its
protocol is compatible with this app (not `app_too_old`), AND this station holds the kit lock. **A
leader is never required to start.** `arms_identified` = `{follower: <port label or null>, leader:
<port label or null>, both: bool}` from the same verdict (the labels are what the arm link reports;
never a COM number chosen by us). The verdict comes from a discovery the station runs with a
short-lived arm-link process: once at app start, on „Arme verbinden", and inside „Umgebung starten"
when none is fresh (10 s); while the robot tier runs, the tier's `on_link_state` keeps it current.

| Route | Pi agent today | Station (native) | Zone rule |
|---|---|---|---|
| `GET /health` | `{ok, agent_ready}` | same | public |
| `GET /auth/state` | `{ok, auth:1, claimed, session, hostname, pi_id[, expires_in, role][, setup_code]}` | lan: `claimed` is ALWAYS `true`, never a `setup_code`, never the code `unclaimed` in any answer; local: 404 (the page is not in Pi mode and never asks) | public |
| `POST /auth/session` `{ticket}` | redeem at the cloud, set the cookie | same code path, ported (`edubotics_station/robot_login.py`), plus the pairing cookie and the client address (B2); the station's id is `station_id` in the kit state (B6), minted like `pi_auth.generate_pi_id` and sent as `pi_id` (the cloud's `PI_ID_RE` `[A-Za-z0-9_-]{16,64}` accepts it unchanged, CONFIRMED in `services/pi_tickets.py`) | lan only (local: 404) |
| `POST /auth/claim`, `POST /auth/setup-code` | claim flow | 404 (no claim step, owner decision) | — |
| `POST /auth/logout` | revoke this session | same | lan |
| `GET /auth/check` | nginx `auth_request` target | absent (no nginx) | — |
| `GET /status` | CONFIRMED keys: `lan_ip, hostname, agent_ready, agent_version, system_files_stale, system_files_version, manager_up, robot_tier_up, container_status, gateway_bound, arms_identified{leader,follower,both}, robot_type, robot_profiles[{id,display_de,scan_requires_leader,camera_roles}], hardware_ready, cameras[{path,role,name}], follower_only, images, scene_camera_profile, scene_camera_hint` | every key kept (the fixture demands the key set; `container_status`, `gateway_bound` and `follower_only` are answered although the page reads none of them, CONFIRMED). Fixed values: `system_files_stale: false`, `system_files_version: null`, `manager_up: true`, `gateway_bound: true`, `images: null`, `robot_type: "v1_studio"`, one profile row `{id: "v1_studio", display_de, scan_requires_leader: false, camera_roles}` (revision 7: `false`, because a leader is never required, owner R6 — today's page keys its Leader well, the title „Arme scannen", the pill, the button, the help line and the „Bitte zuerst beide Arme scannen" lines on `scan_requires_leader !== false`; RC-6 draws the Windows Leader well from `agentStatus.arm` instead) whose `camera_roles` follow the `wrist_camera` setting (F-25: `["scene"]` while it is off, `["scene","gripper"]` while it is on). `container_status` keeps the four names (`physical_ai_manager`, `open_manipulator` = the arm link, `physical_ai_server` = the robot tier, `code_runner` = the broker). `follower_only` = teleop is off. ADDITIVE keys: `host_kind: "windows"`, `zone: "local" \| "lan"`, `lan_mode: {enabled, url, paired_clients}`, `phone_supported: false`, `update_mode: "self" \| "managed"`, `firmware: {version, protocol, update_available, embedded}` (`embedded` is false in a development build without the owner-signed pilot image; then no update is ever offered, C7-01), `wrist_camera: bool`, `arm: {follower: {state, code, message}, leader: {state, code, message}, torqued: bool \| null, partial_samples: int}` (`state` and `code` are spec B's `on_link_state` values as they are — `ok`, `absent`, `lost`, …; `message` is spec B's sentence for a displayed code, unchanged, else empty — with ONE exception (owner R6): a kit without a leader reads `leader: {state: "absent", code: "leader_absent", message: ""}`, which is NOT an error, although `leader_absent` is a displayed code: its spec-B sentence („… wurde nicht gefunden …") is shown only where the student ASKED for the leader (`leader-enable`, a refused `teleop_on`), never as a standing row; `partial_samples` is the arm link's count of half-failed reads, seam §3), `kit: {scope: "machine" \| "user", holder: <account or null>, arm_check: {present, kind, created_utc, account, own} \| null, untrusted_folders: int}` (B6, owner R17: `account` is the owner of the ORIGINAL record as the file system records it — for a record adopted from another account that account, `null` when the SID resolves to no name, with `sid_tail` then; `own` says whether it is this account's; `kind` is `arm_check` or `camera_only` — a skip's record, which since OQ-C4 acts kit-wide (revision 7, owner answers 2026-12-06); C4-11), `capture: {ok, code, message}` (the Media-Feature-Pack sentence, B1.2), `sandbox: {ok, message}` (C6-03's self-test) | session |
| `POST /scan-arms` `[{force}]` | docker prober per port | „Arme verbinden": the discovery above, the Pi's answer shape (`leader`, `follower` as port labels). 404 nothing found; 409 with spec B's German sentence for "the adapter answers but ids 11–16 do not" / "the HAT answers but is not provisioned" / a held port. `force` keeps the Pi's meaning (a full rediscovery that ignores what was remembered). **While the robot tier is up it is refused, 409 `SCAN_WHILE_RUNNING_DE`** („Die Umgebung läuft. Bitte zuerst „Stoppen“ klicken, dann die Arme neu verbinden.") — no body key and no dialog ends a running session by accident | session |
| `GET /cameras/scan`, `GET /cameras/preview?device=`, `POST /cameras/preview/stop`, `POST /cameras/roles` | V4L2 | the capture process (B1.2): enumeration (`win_camera.list_windows_cameras`, USB-topology rules), an MJPEG preview of one device through `crop_to_target_aspect`, roles stored in the kit state — revision 7: `device` must be an id the last scan returned, never a string handed to `cv2.VideoCapture` (the Pi's SSRF rule), and `kit.json`'s `camera_roles` are keyed by the PnP `instance_id` (`/cameras/scan`'s `path`), because `win_camera.list_windows_cameras`' index is the probe order and its PnP details are zipped on by discovery order (CONFIRMED); revision 10 (owner N1, reviewer A's MA-1, C4-10b): the key is the Media Foundation SYMBOLIC LINK (it names the device instance, and the capture process maps it to OpenCV's index afresh at every open — a lost camera is never reopened by index), and `name` is „<friendly name> (<USB location>)"; fix round (M3): beside the link the kit state keeps the role's VID, PID and friendly name, so a camera replugged into another port — which returns under a new link — is rebound only when exactly one unbound device matches them, else the student is asked to assign the roles again (C4-10b); the role allowlist is the profile row's `camera_roles` (German 400 as today) | session |
| `POST /scene-camera-profile` `{"profile": "tower_v1"\|"legacy"}` | store + hint | store in the kit state; `tower_v1` first runs the probe in the capture process and, on a refusal, stores `legacy` and answers the probe's returned reason UNCHANGED as `message` (Appendix 2 T3); the probe's one Protokoll line goes into the ring. Selecting `tower_v1` while the robot tier is up answers 409 („Bitte zuerst die Umgebung stoppen."): the bridge holds the camera the probe would open (C4-10 acceptance 4); `legacy` is stored for the next start at any time | **local** |
| new `POST /wrist-camera` `{"enabled": bool}` | — | stores `wrist_camera` in the kit state (F-25); counts from the next „Umgebung starten"; refused 409 while the robot tier is up | **local** |
| `POST /robot-type` | store | 400 in German for anything but `v1_studio` (one robot type; the selector is hidden by `robot_profiles` having one row) | **local** |
| `POST /phone/toggle` | phone camera | 404; `/status.phone_supported` is `false` (phone camera removed, owner PLAN §2.5) | — |
| `POST /environment/start` `{cloud_only}` | start the robot tier | start arm link → robot tier → (on its `ready`) capture `bridge_start`; `cloud_only: true` starts nothing and answers `{ok, cloud_only: true}` as the Pi does (CONFIRMED; the choice is page state, as on the Pi — it is NOT stored). Refuses with **400** while `hardware_ready` is false, as the Pi does (`agent.py::handle_environment_start`; revision 7 — revision 4 said 409) (spec B's verdict sentence, or `KIT_IN_USE_DE`); the Pi's `manager_outdated` (409), `manager_login_unknown` (503) and the C6 pre-flight `scene_camera_format` (409) have no station counterpart and are entries of `system_contract_intentional.py` (no nginx; the Windows rule probes the tower camera when the box is ticked — and again when `/cameras/roles` changes the scene camera while `tower_v1` is stored) | session |
| `POST /environment/stop` `[{force}]` | stop the robot tier | the ends of B1.4: the orderly end (C5-04), 409 `rest_glide_refused` or `tier_dead` with `{fall: "forward" \| "back" \| "unknown"}`, `force: true` torques off without a glide | session |
| `GET /protokoll` (SSE) | journal tail | the station's ring buffer (German Protokoll lines of every process, B1.3) | session |
| `GET /netzwerk-check` | cloud reachability from the Pi (it checks the cloud API, the GHCR registry, Hugging Face, TLS inspection against GHCR and the clock — not Supabase, not Modal; revision 7) | the station's own list, stated exactly (cloud API, Supabase, Hugging Face, the Cloud-Inferenz host, TLS inspection, the clock), same JSON shape. **The TLS line, since P17** (revision 7's `cafile=certifi.where()` finds nothing any more: `net_trust` puts the operating system's store into `ssl`, so such a context trusts the store beside certifi's list; measured 2026-12-22 over a stand-in school): an inspected connection is no failure, since the engine's calls trust what Windows trusts. The check calls once the engine's own way, which is that same context (the store and certifi's list beside it, as httpx and the cloud client have it) and decides whether the address works, and once with certifi's list alone, on a context of Python's own class that `net_trust` has to keep from before `inject_into_ssl()` (`SSLContext(PROTOCOL_TLS_CLIENT)` and `load_verify_locations`; measured: it refuses the stand-in school's certificate and takes the real Hub's). The first passes and the second does not: the line says that the school inspects and that EduBotics works with it. **What C4-08a reuses of P17 for this route**: the addresses with the names an IT frees are `school_proxy.ADDRESSES` (it adds Supabase, which the page alone calls), the way out is the station's own after `SCHOOL_PROXY.look_up()`, and what a proxy says about an address is that module's `CONNECT` with its German lines (`_what_it_says`, `_german_lines`): no second probe, no second wording. The IT sheet keeps the Hugging Face TLS-inspection exemption | public |
| `GET /update/check` | Pi tarball self-update | local: the app's update channel (C7-02; until then `update_available: false`); **lan: always `update_available: false`**, so an iPad never shows the update gate (R12) | public |
| `POST /update`, `GET /update/status/<id>` | start, progress | the app's update (C7-02) | **local** |
| `POST /factory-reset` | wipe volumes, unclaim | both checkboxes and the typed word, unchanged. Deletes THIS account's `datasets`, `hf`, `run`, `settings.json` and its own calibration folder `kit\calib\<sid>\`, resets `kit.json` (camera roles, profile, wrist flag, `station_id`), revokes every lan session and rotates the pairing secret; other accounts' data and calibration folders are out of reach and untouched, so the answer says whether an arm check of another account is still in force (`kit_arm_check_remains`); **no `setup_code` in the answer** | **local** |
| `GET /roboter-studio/status` | `{follower_only, ready, busy, has_leader}` | same four keys: `has_leader` = the arm link reports a usable leader (owner R6: false on a kit without one — `LeaderToggle` then hides and previews are not held by the leader gate, both existing React rules); `follower_only` = teleop off; `busy` while a sync glide or a switch runs; `ready` = robot tier up and arm connected | session |
| `POST /roboter-studio/leader-disable` / `leader-enable` | recreate the arm container | C5-02: teleop off at once / the student's action that starts the sync glide and then teleop; without a leader `leader-enable` answers 409 with spec B's sentence for `leader_absent` | session |
| `GET /robot-key` | the node's public token key | same, from `<user root>\run\robot-key\hf_token_key.json` — revision 7: the STATION creates `<user root>\run\robot-key\` (empty) before every robot-tier start and removes `hf_token_key.json` after the tier has stopped (the Pi's `robot_key.ensure_dir`); `hf_token_crypto.write_key_file` writes nothing where the directory is missing, so without this an iPad page (`robotIsRemote`) gets `key: null` and `robot.needsUpdate` and the student's token never reaches the robot from an iPad (C7-03 acceptance: after „Umgebung starten" a lan session's `GET /api/system/robot-key` returns a key whose `kid` equals the topic's) (the node's `write_key_file`; C5-06 makes `hf_token_crypto.KEY_FILE_DIR` resolve there) | session |
| new `POST /host/close` `[{force}]` | — | the close guard's call (C4-12): the ends of B1.4, then the station sends `close` and the host exits | **local** |
| new `POST /firmware/update` `{"consent": true, "arm_laid_down": true}`, `GET /firmware/update/status/<id>` | — | C7-02: streams ONLY the one embedded image whose sha256 is in the allowlist generated from spec B's `SIGNED-MANIFEST.json`; refused while anything runs, without both confirmations, or when the board's build number is not lower; the station calls `torque_off()` first and starts the update only with torque mask 0 (spec B's final rule: a held arm, an idle HOLD included, is refused `dfu_state`); progress by job id like `/update` | **local** |
| new `GET /lan/qr.svg`, `POST /lan/pairing/rotate` | — | C7-03: the QR code of the pairing URL; a new pairing secret (revokes every lan session) | **local** |
| new key `legacy_product` in `GET /status`; new `POST /legacy-product/ack` | — | the upload-first notice (C7-05): `{"state": "present" \| "absent" \| "unknown", "acknowledged": bool}`, from a read-only look at two registry keys and one file; the route stores the acknowledgement. **There is no import route** (owner Q-C3: no data is copied from the WSL product) | **local** (revision 7: the notice belongs to the PC's account; an iPad session must not dismiss it; RC-6 shows the card only when `zone === 'local'`) |

## B5. Named React changes (owner rule, PLAN §2.5: "small changes are allowed when a spec names each one")

No file under `physical_ai_tools/physical_ai_manager/src` may change in this spec except the ones
below, in the package named. Each row names its test.

| Id | File(s) | Change | Package | Test |
|---|---|---|---|---|
| RC-1 | `utils/piMode.js` | `fetchPiMarker` returns `{pi, station, definite}` (a 200 body with `station: "windows"` is a station; a 200 or 404 is a DEFINITE answer; a network error, a timeout or a 5xx is not); the provider exposes `stationMode` (= `station && !pi && isLoopbackPage()`) and `systemHost` (= `piMode \|\| stationMode`); the agent-status poll runs when `systemHost`; `rsControlBase(systemHost)`; `getPiModeSync()` keeps meaning "robot login / remote robot". **A marker fetch without a definite answer never turns a station page into the old Windows page** (F-15): on a loopback page whose `location.port` is neither empty nor `80` (the WSL GUI opens exactly `http://localhost/`; a station page is `127.0.0.1:<P>`) the provider keeps `piModeResolved` false and retries with the agent poll's back-off; `RS_LOCAL_BASE` (`http://localhost:8769`, which the OLD product may serve on the same PC) is never chosen there | C4-08b | `utils/__tests__/piMode.station.test.js` (four marker bodies × two page hosts; a timeout on `127.0.0.1:5173` retries and never answers the Windows base) |
| RC-2 | `StudentApp.js` | the `piOnly` nav filter uses `systemHost`; passes `stationLocal` to the gate; mounts `StationCloseGuard` when `stationMode` | C4-08b, C4-12 | `__tests__/StudentApp.station.test.jsx` |
| RC-3 | `utils/authGate.js` | new optional input `stationLocal`: `if (stationLocal && page === PageType.SYSTEM) return 'app'` placed directly after the `piMode && piLogin === 'pending'` line; nothing else moves | C4-08b | `__tests__/authGate.test.js` gains the truth table rows; its source-text fence is extended, not relaxed |
| RC-4 | `components/StartupGate.js` (**`StartupGateRouter` and the gate it picks**), `components/HeartbeatStatus.js`, `components/Home/HealthCard.jsx::disconnectedHintDe`, `pages/RecordPage.js` (the offline card), `components/Workshop/teach/TeachOverlay.jsx` (the argument of `teachLeaderStatusNoticeDe`) | `StartupGateRouter` routes on `systemHost`, not `piMode` (it is the file's only `piMode` branch, CONFIRMED: `StartupGateRouter`'s `if (piMode) return <PiStartupGate>` branch): a station page gets the non-blocking `PiStartupGate`, never the full-screen `StartupGateImpl`, behind which „Umgebung starten" would be unreachable while the robot tier is down. Every place that today chooses between a Pi sentence and a Windows-GUI sentence („Öffne EduBotics auf dem Desktop und klicke „Umgebung starten"", „… prüfe ob Docker Desktop läuft …", „das EduBotics-Programm auf diesem PC antwortet nicht" — CONFIRMED present) switches on `systemHost`, so the station shows the System-tab sentence. ONE new sentence: `utils/piMode.js::STATION_LINK_HINT` („Die Verbindung zum Roboter-Dienst ist unterbrochen. Bitte kurz warten; hilft das nicht, die Umgebung im Tab „System" stoppen und neu starten."), used instead of `PI_PORT_BLOCKED_HINT` when `stationMode` and the robot tier is up but rosbridge is not. `components/PiLoginNotice.jsx` is NOT changed (robot login is Pi mode only) | C4-08b | existing tests + `__tests__/stationWording.test.jsx` (no rendered string names „Docker" or „auf dem Desktop" in station mode; **station marker, loopback page, robot tier down → no full-screen gate, the System tab is clickable**) |
| RC-5 | `components/Workshop/LeaderToggle.jsx`, `hooks/useRsBridgeStatus.js` | pass `systemHost` (not `piMode`) into `rsControlBase`. (Revision 8: `RobotHero.jsx`, `ImageGridCell.js`, `CameraFeedOverlay.jsx` and 2.41.8's `calibration/usePreviewStream.js` pass `videoStreamBase` into `utils/mjpegStream.js::videoStreamUrl`; `videoStreamBase`'s `piMode` parameter is vestigial — CONFIRMED — and they stay untouched.) The toggle's TEXTS and overlay change in RC-13 | C4-08b | `LeaderToggle.origin.test.js` (the request URL is same-origin `/api/system/…` in station mode) |
| RC-6 | `pages/SystemPage.js` | host-aware wording and sections from `agentStatus.host_kind` and `agentStatus.zone`. For `windows`: eyebrow „Windows-PC" vs „Orange Pi"; **the address card („Diese Adresse steht auf dem Etikett am Gerät …", the card under `{hostname}.local`) and the `.local` line only for `pi`**; **the `dialout` / `video` group help (the scan card's help item „Rechte fehlen? … dialout …") only for `pi`** (the station shows „USB-Kabel und 12-V-Netzteil des Follower-Arms prüfen.“ and the arm link's sentence; while no leader works, also which supply is the leader's and that the follower's 12 V never goes there); **the reset dialog's sentence about a new „Einrichtungscode" (`resetStep === 2`'s sentence) only for `pi`**; the robot-type selector hidden when `robot_profiles.length === 1`; „Aktualisierung" text for the app instead of container images; „Arme scannen" reads „Arme verbinden"; the arm rows show `agentStatus.arm` (the data is C4-09's; this page change is C4-08b's): a row's `message` — the arm link's sentence, unchanged — when it is not empty, and for the leader state `absent` NO fault text but the R6 line below; **the arm pill follows `arms_identified`, not `hardware_ready` alone (owner R6)**: both → „Beide Arme erkannt", follower only → „Follower erkannt, kein Leader" with the line „Ohne Leader-Arm funktionieren Programme, Steuern und Cloud-Inferenz. Zum Aufnehmen brauchst du einen Leader-Arm."; a capture or sandbox problem line from `agentStatus.capture` / `.sandbox`; the kit line from `agentStatus.kit` (owner R17): „Arm-Check vom {Datum} (dein Konto)" / „Arm-Check vom {Datum}, erstellt von {Konto}" / „Arm-Check vom {Datum}, erstellt von einem unbekannten Konto", and for `kind: "camera_only"` (OQ-C4, revision 7, owner answers 2026-12-06) in amber „Ohne Arm-Check seit {Datum}: nur die Kamera ist eingemessen (dein Konto)." / „Ohne Arm-Check seit {Datum}: nur die Kamera ist eingemessen, übersprungen von {Konto}." / „…, übersprungen von einem unbekannten Konto." (the calibration panel's `ARM_CHECK_SKIPPED_DE` stays where it is), and while `untrusted_folders` > 0 the line „{n} Kalibrier-Ordner auf diesem PC werden nicht verwendet. Bitte die IT ansprechen."; a checkbox „Handgelenk-Kamera" (→ `POST /wrist-camera`, F-25); **revision 7:** on `windows` the Leader well, the title „Arme verbinden" and the scan help are drawn from `agentStatus.arm` whatever `scan_requires_leader` says (the station sends `false`, B4), and the two „Bitte zuerst …" lines read „Bitte zuerst den Follower-Arm verbinden (oder Cloud-Modus wählen)."; „Stoppen" stays enabled while `agentStatus.arm.torqued !== false` (today's `!robotTierUp` disable stays only for `pi`; B1.4) and a cancelled `tier_dead` question can be asked again; the legacy-product card only when `zone === 'local'`; **the 409 branches of „Stoppen"** (`rest_glide_refused` and `tier_dead` open the existing `TowerStopDialog` and re-send with `force: true`, C5-04); a new card „iPad als Bildschirm" (URL, QR, „Neuen iPad-Code erzeugen") only when `lan_mode.enabled` and `zone === 'local'`; **on a lan page of a station every maintenance control is frozen for every role with `MAINTENANCE_AT_PC_DE`** (`maintenanceLockedFor`, C7-03); one card „Frühere EduBotics-Version auf diesem PC" while `legacy_product.state` is not `absent` and not acknowledged (C7-05). Not changed, because they are no change: there is no phone row in this page, and a reset answer without `setup_code` already shows the plain success toast (CONFIRMED: `handleReset` calls `setPiResetCode` only for a non-empty `data.setup_code`) | C4-08b (the arm rows included; C4-09 only fills their data), C5-01 (the wrist-camera checkbox), C5-04, C7-02, C7-03, C7-05 | `pages/__tests__/SystemPage.station.test.jsx` (snapshot per `host_kind` × `zone`; the `pi` snapshot must equal today's) |
| RC-7 | `components/PiUpdateGate.jsx`, `hooks/useAgentUpdate.js` | arms in `stationMode` too (the PC's own window); the app wording; in `update_mode: "managed"` it shows the non-blocking IT sentence instead of the forced modal; it never re-offers an update whose installer Windows just blocked (C7-02). On an iPad (`pi: true` with `station: "windows"`) nothing changes in React: the lan zone answers `update_available: false`, so the existing gate never arms | C7-02 | `__tests__/PiUpdateGate.station.test.jsx` |
| RC-8 | new `components/StationCloseGuard.jsx` | listens for the DOM event `edubotics:close-requested` the host raises, runs the stop flow (the existing `TowerStopDialog` when the station answers `rest_glide_refused` or `tier_dead`), then calls `POST /api/system/host/close` | C4-12 (C5-04 adds the two refusal branches) | `__tests__/StationCloseGuard.test.jsx` |
| RC-9 | `components/icons/robotAssets.js`, `public/robots/rec-warmup-v1_studio.webp`, `rec-reset-v1_studio.webp`, `collision-v1_studio.webp`, the `leader` glyph cell for the V1 in `glyphs.png` | V1 phase pictures and leader glyph, rendered by the existing untracked renderer from the V1 URDF | C5-09 | `icons/__tests__/robotAssets.test.js` (pins the new files by size and sha256) |
| RC-10 | `features/cloudInference/controller.js`, `robotCalls.js`, `robotContract.js`, `gating.js`, `components/CloudInference/cloudCopy.js` (revision 7: it lives there, not under `features/cloudInference/`), `components/CloudInference/CloudInferenceView.jsx` | keeps the reserve's `dataset_robot_type` and `dataset_joint_names` (answered from the training's row, C5-07); sends them in the start call's two new fields; disables Start with the German reason when the robot's and the model's differ, and — on `v1_studio` — when the reserve answers `dataset_robot_type: null` (an older training whose robot cannot be read, C5-07: the page disables Start with `OTHER_ROBOT_UNKNOWN_DE`'s wording, and the node refuses the same start anyway) | C5-07 | `features/cloudInference/__tests__/crossRobot.test.js` |
| RC-11 | `components/MyModels.js` (the „auf den Roboter laden" control, **the banner „Starte die Roboter-Umgebung, um Modelle herunterzuladen …" (the `!rosConnected && succeededCount > 0` banner) and its toast (`handleDownload`'s `!rosConnected` toast)**, and a guard around `navigator.clipboard.writeText` (`ModelCard`'s „Modell-ID kopieren" button): on a plain-HTTP origin `navigator.clipboard` is undefined), `hooks/useRosServiceCaller.js` (`sendTrainingCommand`, `getTrainingInfo`, the download call, the dead `start_inference` case), `hooks/useRosTopicSubscription.js` (the `/training/status` subscription) | removed (owner, VERIFICATION §7 Q20); the clipboard call falls back to selecting the text | C4-02 | `__tests__/wireInventory.test.js` (new: the names React uses equal the fixture the engine serves); `MyModels` test: no banner; `navigator.clipboard` undefined → no exception |
| RC-12 | `constants/appMode.js`, `utils/cloudMode.js`, `utils/piMode.js`, `utils/robotLocality.js`, `App.js` | third build mode `REACT_APP_MODE=cloud`: `isCloudOnlyMode()` is true, Pi detection is skipped (`piMode` false, `piModeResolved` true at once), no rosbridge seed | C7-04 | `__tests__/cloudHostMode.test.js`; the web build's snapshot tests prove `web` is unchanged |
| RC-13 (new, F-22) | `components/Workshop/LeaderToggle.jsx` | station wording, chosen by `systemHost && host_kind === 'windows'` (the Pi's texts stay byte for byte): the „Leader-Arm wieder verbinden" dialog ANNOUNCES the motion — „Der Follower-Arm fährt gleich langsam in die Stellung des Leader-Arms. Halte den Leader-Arm ruhig und halte Abstand zum Follower." — with the manual home glide's 5 s countdown pattern („Jetzt fahren" / „Abbrechen"), because `leader-enable` MOVES the follower (the sync glide) where today's click moves nothing; no toast „Aktiviere den Roboter auf der Startseite …" (`doToggle`'s post-success Startseite toast: nothing was restarted); the blocking overlay is keyed to the bridge's `busy` and the teleop state instead of „der Arm startet neu und die Kamera verbindet sich neu" with its camera-frame wait (the `busy \|\| preparing` overlay text, `PREP_*`), and a refusal shows the station's `message` | C5-02 | `components/Workshop/__tests__/LeaderToggle.station.test.jsx` |
| RC-14 (new, F-29) | `pages/SystemPage.js` (one card), new `components/System/FirmwareUpdateCard.jsx` | „Firmware des Roboters": the board's version, „aktuell" or „Aktualisierung verfügbar"; the German consent dialog with two checkboxes („Der Arm liegt abgelegt und ist spannungsfrei." / „Ich trenne während der Aktualisierung weder USB noch Strom.") and a progress bar from `/firmware/update/status/<id>`; shown only when `zone === 'local'`, `firmware.embedded` and `firmware.update_available` | C7-02 | `components/System/__tests__/FirmwareUpdateCard.test.jsx` |
| RC-15 (new, owner R6) | `components/Record/model/problems.js` (`stalledSourceProblem`), `components/Record/model/recordCopy.js` | a branch BEFORE the `followerOnly` one: `bridge.available === true && bridge.hasLeader === false` → the new sentence `leaderMissing` („An diesem Roboter ist kein Leader-Arm angeschlossen. Zum Aufnehmen brauchst du einen Leader-Arm."). Without it a kit without a leader reads „Der Leader-Arm ist ausgeschaltet … Schalte ihn im Roboter Studio wieder ein" although the toggle is hidden there (CONFIRMED: `stalledSourceProblem`'s `followerOnly` branch) | C5-02 | `components/Record/model/__tests__/problems.test.js` (revision 8: the file's real path) |

Not changed, stated so nobody "fixes" it: `utils/pageHost.js::isLoopbackPage` (the local window is
`127.0.0.1:<P>` → loopback, CONFIRMED rule), `utils/robotLocality.js::robotIsRemote` for student and
station builds (a local station page is NOT remote: marker `pi` is false and the page is loopback),
`features/piAuth/piAuth.js` (the lan zone speaks its protocol as it is; pairing and the client-address
rule are the station's alone, B2), `utils/rosConnectionManager.js`, the three stream components,
`TaskInfo.record_rosbag2` (React keeps sending it; the field stays in `TaskInfo.msg`). Known and left
(C7-03's checklist): `piAuth.js`'s `pi_id_missing` and `legacy` texts say „Pi" on a station's iPad.

## B6. Settings and policy

**Two roots (F-12, owner R8): kit state belongs to the PC, personal data to the account.**

| | Per-machine install (`{autopf}`) | Per-user install |
|---|---|---|
| **Kit root** — `kit.json` (schema 1: `station_id`, `camera_roles`, `scene_camera_profile`, `wrist_camera`), `owner.lock`, and `calib\<sid>\` — ONE calibration folder per Windows account (owner R17), which is that account's `EDUBOTICS_CALIB_DIR`: the unchanged store's `calibration\arm_check.json`, `mat_check_last.json`, a pending handheld lens | `%ProgramData%\EduBoticsStation\kit\` | `%LOCALAPPDATA%\EduBoticsStation\kit\` |
| **User root** — `settings.json` (schema 1: `port`, `arm_trim`, `legacy_notice_ack`; revision 7: 2.41.6's one-variable rollback `EDUBOTICS_RECORD_RULE` gets NO key — it is RETIRED in `robot_env.py`, owner OQ-C3 = no (revision 7, owner answers 2026-12-06): the native app records `grid` only), `datasets\`, `hf\`, `run\`, `logs\`, `webview\` | `%LOCALAPPDATA%\EduBoticsStation\` (or the `DataRoot` policy, below) | the same |

- The channel is read from where the running app is installed (under `%ProgramFiles%` → machine), never
  from a setting. The machine kit root — `%ProgramData%\EduBoticsStation\`, `kit\` and `kit\calib\` —
  is CREATED BY THE PER-MACHINE INSTALLER with the three ACLs below; the station never creates it and
  refuses, in German, a kit root that is a reparse point or whose owner is neither Administrators nor
  SYSTEM — any standard user can create a folder under `%ProgramData%` (spec A's D-A3), so an unowned
  one is never trusted. In the per-user install the station creates the same tree under
  `%LOCALAPPDATA%\EduBoticsStation\kit\` (the profile's own ACL keeps other accounts out; there is one
  `<sid>` folder).
- **One station holds the kit at a time, while something of it runs or looks for the arms** (decided 2026-12-23, C4-08a: held for
  the life of the app, it stayed with whoever locked the screen first in a class that switches users): `owner.lock` is opened with `FILE_SHARE_READ` only (no write or delete
  sharing) and its content is the holding account's name and SID (revision 7: „without sharing" would make the second
  account's open fail with a sharing violation, so `KIT_IN_USE_DE` could not read the name); a second account's station runs without the kit (B1.4, `KIT_IN_USE_DE`).
- **`kit.json` stays ONE shared file (owner R8).** Every account may set the camera roles, the
  scene-camera profile and the wrist-camera flag at the PC — the same routes any signed-in user of that
  PC has anyway —, and what somebody writes into it by hand reaches nothing the page does not: **what is read is exactly
  what this program could have written, and everything else is as if it were not there** (C4-08a, decided 2026-12-23): a
  slot counts only when its bytes are the ones the writer makes for the kit read out of them, and the writer asks the
  reader before it writes. So a version that adds a key, or changes one byte of the form, reads this form as well.
- **The arm check is one file per ACCOUNT, and nobody can alter another account's (owner R17,
  2026-11-29; it answers OQ-1 and refines R8).** The arm model and the tower guard read the stored arm
  check, so it must not be a file every account of the PC can rewrite.
  - **Layout.** `kit\calib\<sid>\` is the calibration folder of the Windows account with that SID
    (string form, e.g. `S-1-5-21-…-1001`; an Entra account's `S-1-12-1-…` alike). It IS that account's
    `EDUBOTICS_CALIB_DIR`: the unchanged store reads and writes `calibration\arm_check.json` and its
    other files there. Nothing of the server package changes.
  - **The three ACLs** (constants of `native/engine/edubotics_proc/kit_calib.py`, applied by the
    per-machine installer, C7-01; both DACLs protected, owner Administrators):
    `KIT_ROOT_SDDL` on `kit\` and on `%ProgramData%\EduBoticsStation\` itself = `O:BAG:BAD:PAI(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1200a9;;;BU)`
    — Users may read, and make, rename and delete nothing: a user who pre-created the parent would own it and could
    rename `kit\` away, so the installer moves whatever a user made first aside;
    `KIT_FILE_SDDL` on `kit\owner.lock` and `kit\kit.json` = `O:BAG:BAD:PAI(A;;FA;;;BA)(A;;FA;;;SY)(A;;0x12008b;;;BU)`
    — **the installer makes both files (C4-08a, decided 2026-12-23 after its check)**: Users may read and write IN them
    (`FILE_WRITE_DATA`), and can neither delete, replace, re-list nor mark them (no `DELETE`, no `WRITE_DAC`, no
    `FILE_WRITE_ATTRIBUTES`, which `EncryptFile` asks for as well). With the right to add files, which revision 7 gave, one
    account could put a file with its own protected list in their place (a file that is moved keeps its list) and take the
    robot from every other account for good. `kit.json` is therefore written in place: two slots of 16 KiB, each a line
    `<sha256> <number> <JSON>`; the numbers go round (0 to 2^32 - 1, newer is less than half a round ahead, RFC 1982), so
    every one has a next one; a change writes the other slot, and a write that was cut off matches no sum. No lock file: a byte far behind the content is locked. **A form that changes after the first release gets a file of its own** (C4-08a's checker, R3-A): a reader takes only what
    its own version could have written, so an older app that merely shows its status finds nothing in a newer app's file and
    writes its own over it, and an app that is out can not be repaired. The new version reads `kit.json` as well. An install for one account runs the same code
    and makes the two files itself. `ensure_own_folder` creates the account's folder with its owner AND its own protected
    list in the CREATION security descriptor (the token's user SID): setting the owner afterwards needs `WRITE_OWNER`, and
    a list handed down from above would refuse a whole class under a school's image;
    `KIT_CALIB_SDDL` on `kit\calib\` = `O:BAG:BAD:PAI(A;OICI;FA;;;BA)(A;OICI;FA;;;SY)(A;OICI;0x1200a9;;;BU)(A;;0x4;;;BU)(A;OICIIO;0x1301bf;;;CO)`
    — Users may READ everything below (every account must be able to read every arm check), may create
    a SUB-FOLDER in `calib\` itself (`FILE_ADD_SUBDIRECTORY`, value 4, on this folder only) and nothing
    else there; CREATOR OWNER gets Modify on what it creates. So an account can create its own folder
    and write in it, and cannot create, change, rename or delete anything in another account's.
  - **What this rests on** — Microsoft's documentation, read by me on 2026-11-29 (main file §11 P54);
    nothing of it ran on Windows, so it is PLAUSIBLE until the two-account probe on the Windows leg
    (C4-08a) and `SCHOOL-PC` (domain and Entra accounts): an ACE with no inheritance flags has „no
    effect on child container or noncontainer objects" (so the create-a-sub-folder right does not reach
    into a sub-folder); the system maps CREATOR_OWNER „to the appropriate SID" in an inherited
    effective ACE and keeps the generic ACE inherit-only for the next generation; „the owner of a new
    object is the default owner SID from the … token of the creating process", and that default owner
    cannot be set to „the SID of another user's account"; without `SeRestorePrivilege` an owner SID
    „must be contained in the caller's token"; „an object's owner implicitly has WRITE_DAC".
    The last one cuts both ways: an account can always LOOSEN its own folder's ACL, which is why the
    ACL is checked on every use and never assumed.
  - **Who creates `calib\<sid>\`, and when:** the station of that account, at the account's first
    „Umgebung starten" that holds the kit (`kit_calib.ensure_own_folder`), with the folder's owner set
    explicitly to the token's USER SID — so a start with administrator rights also leaves a folder
    owned by the user, not by Administrators. The host creates nothing in the kit root.
  - **A folder is used only when it is trusted** (`kit_calib.folder_verdict`): its name is a SID
    string (optionally `<sid>.2` … `<sid>.9`, below); it is no reparse point; its owner, as the file
    system records it, can be read and IS the SID in its name; and its DACL — and the DACL of the file
    read from it — grants no right to create, write, delete or change permissions to anyone but that
    owner, Administrators and SYSTEM. Anything else is `untrusted`: nothing in it is read, one German
    `[WARNUNG]` line per start names the folder's verdict, and `/status.kit.untrusted_folders` counts
    it. A folder whose owner SID resolves to no account NAME (a deleted account, an unreachable domain)
    stays trusted — the SID is what is compared — and is shown as „unbekanntes Konto (…-<RID>)". A
    folder named with THIS account's SID but owned by someone else (a squatted name) is untrusted like
    any other; the station then creates and uses `<sid>.2` (… `.9`); when all nine are taken it
    refuses „Umgebung starten" with `KIT_CALIB_FOLDER_BLOCKED_DE` (it names the folder). Its OWN folder with a loosened ACL is
    repaired by the station (the owner may) and re-judged.
  - **Which arm check — or skip's camera-only record — the kit uses** (since OQ-C4 a skip acts KIT-WIDE; revision 7,
    owner answers 2026-12-06):
    before the node starts, `edubotics_robot/kit_state.py::admit_arm_check()` looks at the
    `calibration\arm_check.json` and the `calibration\camera_only.json` of every trusted folder. A file is an ORIGINAL
    unless it is a copy this mechanism made (below). An original is ADMITTED when the arm check's own parameter
    bounds hold — every gate of `arm_check.judge` the stored document can re-check, with the MOUNT DEVIATION from
    `mount_nominal` (the stored mount is the absolute frame) and the droop envelope only finite and ≥ 0 (above
    `DROOP_ENVELOPE_MAX_RAD` it is a warning, owner D42) — the full list and the constants' homes are C4-11's rule 2
    (revision 7: revision 4's list refused every real arm check), never copied; `store.read` itself checks only schema, fixture id, contract hash,
    profile and image size (CONFIRMED, P41) — and its last-write time is not more than
    `KIT_FUTURE_SLACK_S` (300 s) in the future. **The newest admitted original of ANY account wins**
    (the file system's last-write time; a tie goes to the smaller SID string). When that is another
    account's, it is copied into the own folder as the working file and marked by
    `calibration\arm_check.adopted.json` (`{v, from_sid, fingerprint}`; the fingerprint is the sha256
    of the document without its one volatile key, `target_removed`); an older own original is moved
    aside first (`arm_check.superseded-<utc>.json`, never deleted). A file whose fingerprint equals its
    folder's marker is a COPY and is never a candidate, for anyone — so adopting cannot launder an
    author, and a marker a forger writes into their own folder only takes their own file out of the
    race. With no admitted original the own folder's copy is removed and an own original that fails
    the bounds is moved aside (`arm_check.rejected-<utc>.json`), each with one German `[WARNUNG]` line;
    the node then answers `needs_arm_check/none`. **A skipped arm check acts KIT-WIDE (2.41.3; Appendix 2 T24;
    owner OQ-C4, revision 7, owner answers 2026-12-06 — replacing the conductor's per-account rule of 2026-11-30):** a
    camera-only record (`calibration\camera_only.json`, what a skip leaves) is a candidate exactly like an arm check —
    an ORIGINAL unless its fingerprint equals its folder's `calibration\camera_only.adopted.json`, ADMITTED when what
    it stores passes the camera gates of `camera_only.run` it can re-check (C4-11's rule 2) — and the newest admitted
    original of EITHER kind of any account wins. The own folder then holds exactly one working record, of the winner's
    kind: a record of the other kind is moved aside (an own original, `…superseded-<utc>.json`) or removed (a copy,
    with its marker), and another account's camera-only winner is copied in with its own marker
    (`camera_only.adopted.json` = `{v, from_sid, fingerprint}`). With a camera-only winner no `arm_check.json`
    stands in the folder, so `store.read` answers none and the arm model, the tower guard (on the uncalibrated —
    larger — residual) and the arrival trim take their no-arm-check paths on every account, while the mat check
    measures against the record (`read_baseline`) and the panel and every real start show the skip warning. The
    store's files in a calibration folder (CONFIRMED at `7822a590`): `calibration\arm_check.json`,
    `mat_check_last.json`, `camera_only.json` and `arm_check.before_skip.json` (2.41.3), and a pending hand-held lens
    `intrinsics_handheld.json` (2.41.4, the Kamera-Tafel); only `arm_check.json` and `camera_only.json` take part in
    the race — the pending lens stays its account's (C4-11).
  - **Whose it is:** the account that owns the ORIGINAL as the file system records it — for an
    adopted copy the source folder's owner, never the copier. The System page's kit line names it
    (RC-6).
  - **What remains, as decided:** an account can still write a forged arm check of its OWN, inside
    the bounds, with a new date; the kit then uses it — under that account's name. Nobody can alter or
    remove another account's file, and nobody can make a file look like another account's. Since OQ-C4 (revision 7,
    owner answers 2026-12-06) the same holds for a camera-only record: one an account forges inside the camera gates
    is used by every account under that account's name; it cannot make the tower guard less careful (a camera-only
    record puts the guard on the uncalibrated residual), but it can make grasps miss and take the others' arm check
    out of use until a newer one exists.
- `DataRoot` (policy) is a TEMPLATE for the user root that MUST contain `%USERNAME%` or `%USERSID%`
  (the station expands exactly these two); a value without a per-user part, a path on a network share
  or on a volume that is not NTFS (F-19), and a value that is or lies under `%LOCALAPPDATA%\EduBotics`,
  `%ProgramData%\EduBotics` or the WSL product's install directory is refused at start with a German
  sentence. **The WebView2 profile never leaves `%LOCALAPPDATA%\EduBoticsStation\webview`**, whatever
  the policy says: it holds the account's cloud login.
- **It is deliberately NOT `%LOCALAPPDATA%\EduBotics`** (revision 2): that folder belongs to the WSL
  product — its GUI's `.env`, its WebView profile, and since 2.41.3 each account's WSL disk
  `…\EduBotics\wsl\ext4.vhdx` (spec A's D-A3). Sharing it would put the old product's disk inside what
  the native uninstaller and the factory reset may delete (`native/tests/test_policy.py`).
- Per machine, read-only for the app: `HKLM\SOFTWARE\Policies\EduBotics` (the 64-bit view: the Inno
  script runs in 64-bit install mode, F-31): `LanMode` (DWORD 0/1), `UpdateMode` (`self` | `managed`),
  `DataRoot` (the template). Absent key = `0` / `self` / the default — **except that an app installed
  under `%ProgramFiles%` is always `managed`** (a standard user cannot run the machine installer; the
  per-machine installer writes `UpdateMode = managed` and the updater refuses `self` when the install
  directory is not writable by the user). The app never writes the key
  (`native/tests/test_policy.py` AST-fences that no code path opens it for writing); uninstall of the
  per-machine channel removes the key and the firewall rule.
