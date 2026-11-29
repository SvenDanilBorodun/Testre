# REVIEW-C2 — second, zero-trust review of SPEC C (the native app)

Reviewer: round 2 (lead) + ONE read-only research sub-agent (run twice: its first run died on an API rate
limit after two questions; the second run finished; no two ran at once). Dates 2026-11-27/28.
Reviewed: `SPEC-C-native-app.md` and its six appendices (44 work packages), against `PLAN.md`,
`SPEC-DECISIONS.md` (incl. Q1-A and Q1-B: Phase 0 is 2.41.3 — known, not a finding), `VERIFICATION.md` §6–§7,
`SPEC-B` §8 in full, `SPEC-A` WP-A8 / D-A3 / D-A12, and the code at `main` = `2fe3c4c8` (release 2.41.2).
Rules kept: no tracked file touched, nothing committed, no branch switched, nothing pushed or dispatched.
Written by me: this file and `scratch/review-C2/` only.

**Labels.** CONFIRMED = I observed it (command and output, or `file::symbol`, or a primary source I fetched
myself). CONFIRMED(agent) = the sub-agent read it in a primary source and quotes it; I re-fetched the ones
marked "re-checked". PLAUSIBLE = argued. REFUTED = a primary source or the code says otherwise.
Nothing here ran on Windows, an iPad, a robot or a school PC (section 6 names the gate for each).

**Order of work.** Section 2 (pass 1) was written BEFORE `REVIEW-C.md` and `scratch/review-C/` were opened.
Sections 3–6 were appended afterwards. Section 1 was written last.

---

## 1. Verdict

Spec C's architecture is sound and most of its code claims hold: a station that plays the Pi agent and
nginx, a robot tier that runs today's node unedited on an rclpy-shaped runtime proven by a differential
test, a rosbridge subset that closes client publishing by construction, the arm link below a frozen seam,
and a fail-closed release mode that composes with spec A's WP-A8 by added lines only (all re-checked).
**It is not ready to be coded as written.** Both rounds together leave **32 fixes: 3 blockers, 21 majors,
8 minor bundles** (section 5). The three blockers are design holes, not wording: (1) nothing starts,
supervises or re-binds the Daten sidecar, which "as today" listens on `0.0.0.0:8095`; (2) the capture
process's default OpenCV wheel is built without Media Foundation, it is started before the port it must
connect to exists, and its appendix is stale against release 2.41.2; (3) a V1 without a leader — the only
V1 that exists today — has no defined behaviour (`hardware_ready`, activation, recording).

The majors fall into five groups: the browser contract (rosbridge's real 5 s call timeout on the shipped
2.4.2, the stream topic's `/compressed` suffix, six React gaps); the Windows base (python.org has stopped
building CPython 3.13, nobody ships `msvcp140.dll`, `proxy_tools` has no wheel, the detector version
differs); behaviour on Windows that was specified for POSIX (directory swaps on NTFS, the token guard that
makes private-dataset sync anonymous, end states when the robot tier, the host or the session dies);
security (an unexclusive listener on a predictable port, a LAN zone that binds no session to the room and
puts teachers' cloud logins on plain HTTP, a sandbox whose per-user install cannot read its own runtime,
one update key with no recovery); and delivery (C7-01's `dependsOn` closure lacks the host, the 2.41.x
client fence arrives after the cloud has changed, the native proof runs only on throw-away branches).

Round 1 was accurate: I confirmed 30 of its 38 findings with my own evidence, refuted none, corrected the
severity of seven and the content of one. It missed the capture default, the leaderless kit, the NTFS
swap, the LAN session design, the end states and the sandbox gaps; I missed its stream-topic suffix,
startup-gate router, LeaderToggle and firmware-UI findings. Eight fixes need the owner first (F-3, F-8,
F-12, F-13, F-23, F-27, F-28, F-30). With section 5 folded in, the design is the right long-term shape;
the decisions I would still change are the CPython distribution, the single OpenCV provider, the dataset
swap default on Windows, per-account kit state, the LAN session model, the cross-robot mechanism and the
single update key.

---

## 2. Pass 1 — my own findings (written before reading round 1)

Severity: **Blocker** = the package as written cannot work or leaves behaviour of existing hardware
undefined; fix the spec before that package is coded. **Major** = wrong or missing in a way that costs a
rework, a safety or security property, or a release. **Minor** = should be fixed, bounded cost. **Nit**.

### 2.1 Blockers

#### C2-B1 — The Daten sidecar has no owner in the native process tree, and "as today" it binds `0.0.0.0:8095`
- **Where.** Appendix 4 B1 ("`python -m physical_ai_server.daten.http_server` (sidecar, as today)"), B2
  (internal zone: "sidecar `127.0.0.1:0`", secret header), B3 (`/daten-api/*` relayed to the sidecar);
  C4-05, C4-07, C5-05, C5-06.
- **Claim in the spec.** The sidecar runs under the robot tier on `127.0.0.1:0` behind the internal header.
- **Evidence (CONFIRMED).** Today the sidecar is started by the ROS LAUNCH file, not by the node:
  `physical_ai_server_bringup.launch.py::daten_sidecar` (`ExecuteProcess`, `prefix='nice -n 10'`,
  `respawn=True`, `respawn_delay=2.0`, `sigterm_timeout='3'`); the same file sets
  `HF_HUB_DISABLE_TELEMETRY=1` "FIRST, so every process below inherits it". It binds all interfaces on a
  fixed port: `daten/http_server.py::make_server(host='0.0.0.0', port=C.HTTP_PORT, …)`, `C.HTTP_PORT = 8095`,
  and prints `listening on 0.0.0.0:8095`. `grep -n -i sidecar SPEC-C-*.md` → 10 hits, none in a package's
  summary or `files.may` that starts, respawns, rebinds or authenticates it; `daten/http_server.py` is in no
  `files.may`. C5-05 speaks of "a lease notice on its control line" — a channel that does not exist.
- **Why it matters.** Either nothing starts it (the Daten tab is dead behind a 502), or it is started "as
  today" and listens on every interface on a fixed port: a Windows Firewall prompt for `python.exe` in front
  of a standard user, LAN exposure of every dataset route to anybody who holds a 30-minute link token on a
  PC that is NOT in LAN mode, and a port collision between two Windows accounts. Nobody respawns it.
- **Fix.** A named owner (extend C4-05 or add C4-05c): the robot tier starts the sidecar
  (`edubotics_robot/sidecar.py`), respawns it after 2.0 s with the supervisor's back-off, and stops it
  before its own exit; `http_server` gains `--host`/`--port` (native: `127.0.0.1`, `0`), reports the bound
  port on one READY line, takes the internal secret on stdin and requires `X-EduBotics-Internal`
  (constant-time) BEFORE the link-token check; the robot tier forwards the port to the station (READY /
  an update line). Add `PKG/daten/http_server.py` to that package's `files.may`; POSIX default stays
  `0.0.0.0:8095` (release/2.41 and the lockstep test with the nginx blocks are untouched).
  **Proof:** `native/tests/test_sidecar_lifecycle.py` — bind host is loopback and the port is ephemeral;
  no header → refused before any token is parsed; a killed sidecar is back within 3 s and the proxy answers
  `{"error":"sidecar_down"}` meanwhile; `huggingface_hub.constants` in the sidecar shows telemetry off.

#### C2-B2 — C4-10's default cannot capture a frame: `opencv-python-headless` has no Media Foundation backend; and the capture process is started before the port it must connect to exists
- **Where.** Main §3.1 row S16; C4-10 "Default / alternative"; Appendix 2 T1–T4; C4-08a start order; C7-01.
- **Evidence.**
  1. CONFIRMED (fetched): `opencv/opencv-python` `setup.py` L149–156: `if build_headless: … cmake_args.append("-DWITH_MSMF=OFF")`.
     The repo already knows: `robotis_ai_setup/gui/requirements.txt` L19–21 "The full opencv-python wheel is
     required (NOT -headless …"; the GUI lock pins `opencv-python==5.0.0.93`, `numpy==2.4.6`.
     `win_camera.py::open_scene_capture` opens `cv2.CAP_MSMF`. So the DEFAULT ("one OpenCV provider
     (`opencv-python-headless`) for every process") is refuted at the source; S16 has nothing to decide.
  2. CONFIRMED (commit `bc2096dc` message): the 2.41.2 probe fix was derived from **OpenCV 5.0.0's**
     `cap_msmf.cpp` ("MSMF picks the camera mode by size and rate only, never by format"). The engine lock
     resolves OpenCV 4.13 (LeRobot 0.5.1 caps `opencv-python-headless <4.14`). A capture process on another
     OpenCV major than the one the field fix was proven on is a new, unproven combination.
  3. CONFIRMED(agent), README quote not re-fetched: the FULL wheel fails to import on Windows N/KN editions
     without the Media Feature Pack ("Windows N and KN editions do not include Media Feature Pack which is
     required by OpenCV") — N editions are the EU variants.
  4. CONFIRMED (code): `camera_bridge.py::CameraBridge.__init__(…, host, port)` fixes the target at
     construction and `_ConnectMixin._connect` reconnects to `(self.host, self.port)`. Appendix 2 T4 lets the
     ingest "bind `127.0.0.1:0`, report the port", while C4-08a and B1 start capture BEFORE the robot tier
     ("arm link → capture → robot tier"). The port is unknown when capture starts and changes at every
     robot-tier respawn (R13: 2 s respawn, new process).
- **Fix.** (a) Flip the default now: the capture process has its own site directory with the full
  `opencv-python`, pinned to the exact version the WSL GUI ships at the cut (today 5.0.0.93); the engine
  keeps the headless wheel; no process imports both; `B-S16` becomes a confirmation. (b) An ImportError of
  `cv2` in the capture process is caught and shown on the System page with one German sentence that names the
  Media Feature Pack; the IT sheet names it. (c) Start order: arm link → robot tier (its READY line carries
  `ingest_port`) → capture receives `(port, preamble)` on its control pipe; after a robot-tier respawn the
  station sends them again; stop order stays robot tier → capture (VA-07 is about STOP only).
  **Proof:** capture-site test `cv2.videoio_registry.getBackends()` contains `CAP_MSMF`, engine site has
  exactly one `cv2`; `test_station_lifecycle.py::test_capture_follows_a_respawned_robot_tier`; `SCHOOL-PC`
  row "tower camera streams on the capture site's OpenCV version".

#### C2-B3 — A V1 without a leader — the only V1 that exists today — has no defined behaviour
- **Where.** C5-01 (profile flags), C5-02 (activation `home → sync → teleop`), Appendix 4 B4 (`/status`,
  `/environment/start`, `/roboter-studio/*`), C4-08a, C4-09 acceptance 11.
- **Evidence (CONFIRMED by reading).** PLAN §2.1: the lighter leader is open (O4), "a second V1 on a plain
  adapter stands in meanwhile"; today's `v1_studio` is follower-only (`config/v1_studio_config.yaml`: one
  camera, `leader:/leader/joint_trajectory` = the rail). C5-01 sets `has_leader` true and `follower_only`
  false for the profile, unconditionally. C5-02's sequence has no branch for "no leader found". B4 keeps the
  Pi's keys `hardware_ready` / `arms_identified` and refuses `POST /environment/start` with 409 "while
  `hardware_ready` is false", but never defines either for the station (on the Pi a leader is required when
  `scan_requires_leader`). Spec B delivers "leader found / missing" (R-9).
- **Why it matters.** Every pilot follower converted to a HAT before its leader exists, and every kit whose
  leader is unplugged, either cannot start the environment or fails activation at every press. Today that
  same hardware runs Roboter Studio.
- **Fix (owner confirms: it is the activation sequence, Rule §2).** `hardware_ready` = follower found,
  provisioned, protocol-compatible; a leader is never required to start. `arms_identified` comes from the
  arm link's last `on_link_state` (state that a scan is needed once per app start, or that „Umgebung starten"
  discovers by itself). No leader: activation runs `home` only and ends `active` with teleop OFF;
  `/roboter-studio/status` answers `has_leader: false` (LeaderToggle hides, previews are not held by the
  leader gate); `leader-enable` answers 409 with spec B's sentence; START_RECORD is refused naming the
  missing leader. **Proof:** `test_teleop_gates.py::test_a_kit_without_a_leader_activates_to_home_and_runs_a_program`,
  `test_system_api_contract.py::test_hardware_ready_needs_no_leader`.

### 2.2 Majors

#### C2-M1 — The rosbridge contract is wrong in one stated place and silent in four: real rosbridge times every call out after 5.0 s
- **Where.** Appendix 1 A5 ("no server-side call timeout", PLAUSIBLE), row 5 ("bounded pool, default 8"),
  C4-06 acceptance.
- **Evidence (CONFIRMED, fetched from `RobotWebTools/rosbridge_suite` tags 2.7.0 and 2.7.1).**
  `rosbridge_websocket.py`: `("default_call_service_timeout", float, 5.0, …)`,
  `("call_services_in_new_thread", bool, True, …)`, `max_message_size 1000000`, `websocket_ping_interval 0.0`.
  `capabilities/call_service.py` L92: `timeout = message.get("timeout", self.default_call_service_timeout)`;
  L73: one `Thread` per call. `internal/services.py` L191–194: `if not event.wait(timeout=…): future.cancel()
  … "Timeout exceeded while waiting for service response"`; `_failure` sends it as `values` with
  `result: false`. `message_conversion.py` L285–290: NaN/Inf are sent as `null`. `protocol.py` L139/296:
  outgoing messages longer than 1 000 000 characters are sent as `fragment` ops. The repo starts rosbridge
  with NO parameters (`physical_ai_server_bringup.launch.py::rosbridge_websocket_node`), roslib sends no
  `timeout` (CONFIRMED(agent), roslibjs 1.4.1 `Service.js`), React's own timer is 10 s
  (`useRosServiceCaller.js` L34).
- **Why it matters.** PLAN §2.5 makes rosbridge's behaviour, "error texts included", the contract. Today a
  call that runs longer than 5 s is answered with a failure while its handler runs on (the spec itself puts
  `/workflow/start` at up to about 5.2 s and a `/get_registered_hf_user` wait at 8 s). A subset with no
  timeout silently changes both directions. A pool of 8 is not the reference either: the 9th call (a
  „Stopp" among them) would queue behind eight slow ones — real rosbridge never does that.
- **Fix.** A5 gains recorded rows: a 6 s call (answer at 5.0 s, exact text, late result discarded), NaN →
  `null`, a frame above 1 000 000 characters, positional `args`, `char[]` base64, a `compression` other than
  `none`. Then one explicit decision (conductor or owner): reproduce the 5.0 s rule (default) or drop it and
  list every service that can exceed 5 s with the user-visible change. Calls are awaited as futures on the
  adapter's event loop (no pool), or the pool is unbounded like the reference. **Proof:** the new transcript
  rows recorded from the reference image; `test_rosbridge_subset.py::test_a_ninth_slow_call_does_not_delay_a_stop`.

#### C2-M2 — `dependsOn` lets C7-01 build and ship an app without its window host, without the collision recovery and without the orderly end
- **Where.** Main §4.2 index; C7-01, C7-06.
- **Evidence (CONFIRMED by computing the closure from the index).** C7-01 dependsOn C5-07, C5-08, C6-04.
  Closure: C4-00 … C4-11 (through C5-01 → C4-11 → C4-09, C4-10 → C4-08a → …), C4-05b, C5-01, C5-02, C5-05,
  C5-06, C5-07, C5-08, C6-01 … C6-04. NOT in it: **C4-12** (the host — the launcher runs
  `pythonw -I -m edubotics_host`), **C4-08b** (RC-1 … RC-6; only C4-12 and C7-04 depend on it), **C5-03**
  (collision recovery's engine half), **C5-04** (orderly end), C5-09. C7-06 (removal) adds only C7-02, C7-05.
- **Why it matters.** The phase exit gates are prose; the build workflow follows `dependsOn`.
- **Fix.** C7-01 dependsOn += C4-12, C5-03, C5-04 (C5-09 as a named release condition); C7-06 states whether
  C7-03 (iPad screen, "in the first release" by the owner) must precede the removal. **Proof:** a ten-line
  check over the index (every package reachable from C7-01 ∪ a stated exclusion list).

#### C2-M3 — C5-06 (token in memory) silently makes every module-level hub call anonymous; private-dataset sync and the model upload break, and the fence cannot see it
- **Where.** C5-06 summary, acceptance 3 ("AST fence: no `HfApi(` call in the package outside `hub_api()`").
- **Evidence.** CONFIRMED (fetched, `huggingface_hub` v1.23.0 `utils/_headers.py`): with
  `HF_HUB_DISABLE_IMPLICIT_TOKEN` set, `token=None` sends no token. CONFIRMED (grep of the package):
  module-level calls that pass no token — `hub_sync.py` L696 and L770 `snapshot_download(...)` (the D14 sync
  download, "Beide behalten"'s base), `data_manager.py` L2511 `snapshot_download(`, L2818
  `upload_large_folder(` (the model upload path), plus eleven bare `HfApi()` sites. CONFIRMED(agent):
  the variable is read once at import (`constants.py`), and LeRobot 0.5.1 has four tokenless call sites of
  its own (`get_safe_version`, `LeRobotDatasetMetadata`, `LeRobotDataset.__init__`, `push_to_hub`).
- **Why it matters.** With the guard variable on, a private dataset's sync download answers 401/404 and the
  recorder reports the dataset missing; the fence stays green.
- **Fix.** Acceptance 3 covers `snapshot_download(`, `hf_hub_download(`, `upload_large_folder(`,
  `upload_folder(`, `create_repo(`, `whoami(` and any `token=True`: every hub call passes an explicit token
  string or `token=False`. The three variables are put into the robot tier's ENVIRONMENT by the station
  (before any import), and a test asserts `huggingface_hub.constants.HF_HUB_DISABLE_IMPLICIT_TOKEN is True`
  in the node, the HF worker, the download worker and the sidecar. A test proves LeRobot's own four call
  sites are not reached on the recorder, resume and Daten paths (count of `list_repo_refs` /
  `snapshot_download` through LeRobot: zero). Prefer PUSHING the token over the existing parent→child
  channels to a new pull listener. **Proof:** the Daten smoke gains "sync-download a PRIVATE dataset with the
  memory slot" against a fake hub that refuses anonymous requests.

#### C2-M4 — The Python base and the lock are specified against facts that do not hold
- **Where.** C4-01, C4-12, C7-01 ("the embeddable CPython 3.13 (URL and sha256 pinned in `python.pin`)",
  "`pip install --require-hashes --only-binary :all: --target`").
- **Evidence.**
  1. CONFIRMED (fetched): `python.org/ftp/python/3.13.18/` holds source archives only; `3.13.17` is the last
     release with `python-3.13.17-embed-amd64.zip`. PEP 719 (CONFIRMED(agent)): 3.13.16 was the final
     regular binary release; 3.13 is security-only until 2029-10. A URL+sha256 pin of an embeddable zip can
     never move past 3.13.17. CPython 3.14 is closed by the stack (numpy 2.2.x / torch 2.7.0 stop at cp313;
     LeRobot caps `numpy<2.3`, CONFIRMED(agent) from PyPI).
  2. CONFIRMED (fetched, `pytorch` v2.7.0 `torch/__init__.py` L227–235): torch loads `msvcp140.dll`,
     `vcruntime140.dll`, `vcruntime140_1.dll` from the system. CONFIRMED(agent): the embeddable zip ships no
     `msvcp140.dll` and python.org says the application installer must provide the C runtime; the torch wheel
     bundles none. The spec never stages the VC++ runtime; a per-user installer cannot run `vc_redist`.
     GitHub's Windows runners carry Visual Studio, so `--selftest` there proves nothing about it.
  3. CONFIRMED (PyPI JSON): `proxy_tools` (a pywebview dependency) exists only as an sdist — CLAUDE.md
     records the same exception for W5 — so "ONLY the lock with `--only-binary :all:`" cannot stage the
     host. And no package puts the host's dependencies (pywebview 6.2.1, pythonnet 3.2.1, clr_loader, cffi,
     bottle, proxy_tools) into any lock before C7-01, while C4-12 needs them on Windows.
  4. CONFIRMED (PyPI JSON): `pupil-apriltags` has a cp313 Windows wheel only as `1.0.4.post11`; CI and the
     server image pin `1.0.4` (sdist build). The real-detector tests (`EDUBOTICS_REQUIRE_PUPIL=1`) therefore
     run on another build of the detector than the product would ship; C4-01's acceptance is silent.
  5. "Each job installs ONLY the lock" — yet the jobs run pytest, pytest-xdist, PyYAML and Playwright.
- **Fix.** `python.pin` records the SOURCE and the patch policy: pilot = python.org's signed 3.13.17
  embeddable zip; from the first signed release a python-build-standalone build at the current 3.13.x
  security level (CONFIRMED(agent): release 20261124 carries `cpython-3.13.18…windows-msvc`), with the same
  `._pth` isolation, signed with every other PE. C7-01 stages the VC++ runtime app-locally (exact DLL list
  from a dependency walk of the stage, pinned by hash, in the notices) and a static test proves every import
  of every staged PE resolves inside the stage or a named OS DLL; one clean-image run (`SCHOOL-PC`). A host
  lock (`requirements-host.win.lock`) arrives with C4-12 and carries W5's `proxy_tools` exception (or the
  3 KB module is vendored). C4-01 pins `pupil-apriltags==1.0.4.post11` and its Linux leg runs the real
  detector tests on the SAME version. A hashed test lock is named.

#### C2-M5 — "Pilot builds ship unsigned" is budgeted for SmartScreen warnings; the real blocker is Smart App Control and AppLocker
- **Where.** PLAN §2.2, C7-01 (`sign.ps1`), C7-02 (updater), main §9.
- **Evidence (CONFIRMED(agent), Microsoft pages quoted in `scratch/review-C2/research-agent-report.md` Q8;
  not re-fetched by me).** Smart App Control in enforcement mode blocks unknown unsigned code outright, for
  "all executable files, not just those downloaded from the Internet", and can now be switched on without a
  reinstall; AppLocker's default rules allow standard users only Windows and Program Files, so the per-user
  channel cannot run where AppLocker is enforced. Field reports (PLAUSIBLE) show unsigned `.pyd` loads
  blocked inside a signed `python.exe`.
- **Fix.** Name SAC and AppLocker as pilot preconditions in the IT sheet and in the `SCHOOL-PC` gate (record
  `SmartAppControlState` and the application-control state of every pilot PC). `EduBotics.exe --selftest`
  imports EVERY compiled module of the stage, and the launcher / updater turn "blocked by policy" into one
  German sentence instead of a silent failure or an update loop. Record the owner question now: identity
  validation for Azure Artifact Signing needs the legal entity and takes weeks.

#### C2-M6 — C5-05's default for a dataset swap ("quiesce the sidecar's readers + retry") is the weaker design on NTFS, and the spike that decides it cannot see the problem
- **Where.** Main §3.1 row S10; C5-05 "Default / alternative".
- **Evidence.** CONFIRMED (fetched): GitHub's Windows image script `Configure-WindowsDefender.ps1`
  ("Disables Windows Defender", `DisableRealtimeMonitoring`, `DisableBehaviorMonitoring`, …) — a green S10
  on `windows-2025` says nothing about a PC with a real-time scanner. CONFIRMED(agent), MS-FSA / MS-FSCC and
  the CPython, FFmpeg and Arrow sources: NTFS refuses to rename a DIRECTORY while any file inside is open,
  whatever the share flags; `os.replace` is plain `MoveFileExW`; none of the stack's readers opens with
  delete sharing. `hub_sync.swap_in` is a two-step directory swap.
- **Why it matters.** Handles of our own four processes can be quiesced by protocol; a scanner's, the
  indexer's, Explorer's cannot. Between the two renames the dataset's name does not exist.
- **Fix.** On Windows the DEFAULT is "generation directories + an atomically replaced pointer file" (no
  directory rename at all; readers keep their generation; `recover` shrinks to garbage collection); POSIX
  behaviour stays byte-identical. Whatever is chosen: S10 runs with real-time protection ON and a foreign
  process holding one mp4 and one parquet, ≥ 200 swaps, plus a `SCHOOL-PC` row with the school's scanner;
  `replace_with_retry` names the retried Windows errors (5, 32, 33), a bound in seconds and the German
  sentence when it is exhausted; a `DataRoot` on a network share or a non-NTFS volume is refused.

#### C2-M7 — The LAN zone gives any EduBotics account on the school network the PC user's robot, app and datasets
- **Where.** Appendix 4 B2 (lan), B4 zone column; C7-03; RC-7; Q-C7.
- **Evidence (CONFIRMED by reading).** `routes/pi_tickets.py`: a ticket is minted for "any signed-in EduBotics
  account (any role)" and is bound only to the public `pi_id`. B4: lan sessions may `POST /environment/stop`,
  `POST /update` ("start: session"), use `/rosbridge`, `/video/stream`, `/daten-api/`. On a Pi that is the
  product (a robot computer a teacher claimed); here it is switched onto a student's desktop PC with no claim
  step. Concretely: (a) nothing ties a session to the room — an account in another room or class can start
  the environment, activate and jog the arm next to other people, watch the classroom cameras and replace
  the PC user's token slot; (b) `POST /update` from an iPad restarts the PC user's app (C7-02: "runs the
  orderly end, the installer silently, and restarts") — `PiUpdateGate` is armed in Pi mode, which an iPad
  is; (c) Q-C7 makes a TEACHER or ADMIN log in to the cloud on a plain-HTTP origin to do maintenance — the
  session an active LAN attacker can lift from that page is then the most privileged one;
  (d) CONFIRMED(agent), RFC 6265 §8.5: cookies are not isolated by port — the robot-session cookie is sent
  to any other port of the PC an iPad is lured to, and any process of any account on that PC may listen
  there; (e) the firewall rule's scope (program, profiles, remote addresses) and its removal at uninstall
  are not specified, nor is the listener's behaviour on a Public network profile.
- **Fix (owner decision: it amends "Pi's robot login for any role, without a claim step").** (1) A pairing
  secret in the displayed URL / QR code, minted by the station, shown only in the PC's own window, rotated
  at app start and by a button, required by `/auth/session` next to the ticket. (2) Maintenance, app update
  and firmware update are local-zone only; on a lan session `PiUpdateGate` shows a non-blocking "am PC
  aktualisieren" line. (3) The session is bound to more than the cookie: a per-tab secret from the login
  answer, kept in `sessionStorage`, required as a header / first frame. (4) The installer's rule is scoped to
  the program, `LAN_PORT`, the Domain and Private profiles and the local subnet, and is removed with the
  policy key at uninstall; the listener sets `SO_EXCLUSIVEADDRUSE`. (5) The IT sheet states the residuals as
  they are. **Proof:** `test_front_lan_zone.py` rows for each of the five; a `SCHOOL-LAN` check from a second
  VLAN.

#### C2-M8 — The local zone: the listener is not exclusive, the port's source is unstated, and a predictable port can be squatted
- **Where.** Appendix 4 B2 (local), C4-07, C4-12.
- **Evidence.** CONFIRMED(agent), Microsoft "Using SO_REUSEADDR and SO_EXCLUSIVEADDRUSE" + CPython /
  aiohttp source: Python sets neither option on Windows; a default listener on `127.0.0.1:P` cannot be
  taken by another account, but a wildcard listener can be shadowed on a specific address by the same
  account. CONFIRMED (spec text): `P` is derived from the user SID (enumerable by any local user) and
  "probed upwards"; C4-12 says the host "navigates to `/__session?k=…`" but never where it learns the port.
  B2 also accepts `Host: localhost:<P>` although the host only ever navigates to the IP literal
  (`localhost` may resolve to `[::1]`, which the station does not bind — PLAUSIBLE).
- **Why it matters.** Another account can hold `127.0.0.1:P` before the app starts. If the host navigates to
  the stored or computed port, the one-time key goes to the squatter (who redeems it at the real station on
  `P+1` and owns the local zone, maintenance included). If the station silently moves, the origin changes
  and the student's login, drafts and STUDENT keys are gone without a word.
- **Fix.** Every listener is created by our code with `SO_EXCLUSIVEADDRUSE` and handed to the server as a
  socket; the station reports its bound port to the host on the supervised pipe AFTER bind and the host
  navigates only there; a stored port that cannot be bound produces a German Protokoll line (or a refusal),
  never a silent move; `Host` must be exactly `127.0.0.1:<P>`; `PORT_BASE` / `LAN_PORT` lie below 49152
  (the dynamic range is for ephemeral ports — CONFIRMED(agent) Microsoft quote). `/__session` answers with
  `Referrer-Policy: no-referrer` and `Cache-Control: no-store`, and its `next` value is URL-encoded (the
  spec's example `…&next=/?_v=<version>&fresh=<nonce>` is not). **Proof:** `test_stable_port.py` case "port
  held by a foreign socket"; `test_host_session.py::test_the_host_navigates_only_to_the_reported_port`.

#### C2-M9 — Per-kit state lives in a per-account folder, and the `DataRoot` policy is one literal path for every account
- **Where.** Appendix 4 B6; Appendix 2 T12 (`EDUBOTICS_CALIB_DIR = <data root>\calib`); C4-12 (WebView
  profile under `<data root>\webview`).
- **Evidence (CONFIRMED by reading).** `settings.json` (camera roles, scene-camera profile, wrist camera),
  the arm check (`calib\arm_check.json`) and the WebView2 profile are all under
  `%LOCALAPPDATA%\EduBoticsStation`. The arm check is "once per kit or after a bump" and moves the arm on
  its own for minutes with the target clipped on; a kit belongs to a desk, not to a Windows account.
  `DataRoot` is "a path" in HKLM, read by every account.
- **Why it matters.** With per-student Windows logins every student must repeat camera roles, the tower
  probe and the arm check on every PC before a real program may start. And a school that sets `DataRoot` to
  one folder (the obvious use on frozen or roaming-profile PCs) makes all accounts share `settings.json`
  (the SID-derived port, `station_id`), the datasets and the **WebView2 profile, i.e. the previous
  student's cloud login**.
- **Fix (owner decision).** Split kit state from user state: `%ProgramData%\EduBoticsStation\kit\`
  (arm check, camera roles, profile, wrist flag; created by the per-machine installer with a named ACL; in a
  per-user install it stays per user) versus the user's datasets, HF cache, WebView profile and port. The
  arm check keeps its gates, so a tampered kit file is bounded; say so. `DataRoot` is a template that MUST
  contain `%USERNAME%` (or the SID) and the WebView profile never leaves `%LOCALAPPDATA%`.
  **Proof:** `test_policy.py` (a `DataRoot` without a per-user part is refused in German);
  `test_station_lifecycle.py::test_a_second_account_sees_the_kit_s_arm_check`.

#### C2-M10 — Four ways a session ends are not specified: a dead robot tier at „Stoppen", Windows shutdown or logoff, sleep, and a second account
- **Where.** C5-04, C4-08a, C4-12 (`close_guard.py`), Appendix 4 B4 (`/environment/stop`, `/host/close`).
- **Evidence.** CONFIRMED (spec text): the orderly end is run by the robot tier ("ask the robot tier for the
  orderly end … `run_guarded_glide(REST_POSE)` … torque off"), and the robot tier is the arm link's ONE
  client (SPEC-B §8.2). No sentence says what `/environment/stop` or closing the window does when the robot
  tier is hung or gone: nothing can then send `torque_off`, the board holds (SPEC-B §8.4: "the board holds
  (never torques off) on link loss"), and the arm stays energised with the app closed. Windows session end
  (`WM_QUERYENDSESSION`) gives a process seconds, not the 120 s stop budget. CONFIRMED(agent), Microsoft:
  QPC, hence `time.monotonic()` on 3.13, keeps counting through suspend — after a lid-close every age rule
  fires at once and any catch-up keyed on elapsed time must not burst. Fast user switching: account A's app
  keeps both COM ports and the cameras; account B's start meets `port_busy`, and a second LAN listener
  cannot bind the one machine-wide `LAN_PORT`.
- **Fix.** (1) Station fallback for a dead tier: after the stop budget it starts a short-lived arm-link
  client of its own (the scan's pattern), reads the fall direction, asks the tower question when it is
  `back` / `unknown`, then `torque_off()`; the same at app start for an arm found torqued. (2) On session
  end the host skips the glide: finalize what fits, stop heartbeats, and say in the documentation that the
  board's 1.0 s watchdog holds the arm and what the user does next. (3) One runtime scenario "the monotonic
  clock jumps 60 s between two ticks": a recording ends like a stopped source, no burst, the link needs a
  new activation. (4) A sentence for "another Windows account is using the robot". **Proof:**
  `test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question`; differential-free unit
  scenario `test_clock_jump.py`.

#### C2-M11 — The cross-robot refusal (C5-07) fails open in exactly the cases that matter; the cloud already has the answer at training time
- **Where.** C5-07; PLAN §2.4 "Models from another robot: refused at start".
- **Evidence (CONFIRMED by reading).** C5-07 reads `meta/info.json` anonymously at reserve time and answers
  `null` "when unknown"; "unknown on either side starts as today". `services/dataset_preflight.py` already
  downloads and parses `meta/info.json` at the pinned revision at `/trainings/start` (L188–200, returns the
  parsed dict with `features`); `hf_publish.py` L266 writes `edubotics_model_meta.json` with
  `dataset_repo_id`, `dataset_fps`, `policy_type` only. A V1 and an OMX model are both 6-wide with the same
  camera names once the wrist camera exists (VERIFICATION §6 A7), so `_preflight_contract` cannot tell them
  apart.
- **Why it matters.** A dataset deleted or made private after training, a Hub hiccup, or a legacy row →
  `null` → an OMX-trained policy drives a V1. Every training that predates this change is OMX (the V1 was
  not trainable).
- **Fix.** `/trainings/start` stores `dataset_robot_type` and the action joint names in `training_params`
  (the preflight has them in hand); the publish writes both into `edubotics_model_meta.json` (additive
  keys); the reserve answers from the ROW (no network, no cache, private datasets included); the anonymous
  Hub read stays only as the fallback for rows created before the change, and for those "unknown" on a V1 is
  REFUSED (they can only be OMX) with the same German sentence. No migration (`training_params` is JSON).
  **Proof:** `test_inference_dataset_robot.py` — a row with stored values answers without any HTTP call; a
  pre-change row with an unreadable dataset is refused on `v1_studio`.

#### C2-M12 — The fence that keeps 2.41.x clients working arrives at C7-06, after the cloud has been changed twice, and does not cover two of the wires
- **Where.** Main §4.2 "The removal order"; C7-06 acceptance 1; C5-07, C7-02.
- **Evidence (CONFIRMED by reading).** `test_legacy_client_contract.py` is added in C7-06. From C4-00 on,
  every merge to `main` deploys the cloud API and the teacher web (W2, W3 by path) while robots and Pis stay
  on `release/2.41`; C5-07 and C7-02 change two responses before C7-06. The fixture list (`/version`'s old
  keys, `/pi/tickets`, redeem, the 40 any-origin routes, the OMX trajectory tag) leaves out the Cloud-Inferenz
  wire a 2.41.x robot speaks to the Modal app deployed from `main` (`cloud_protocol` v1 frames, the four anon
  `inference_session_*` RPCs) and the direct Supabase reads of the 2.41.x page (`LIVE_COLUMNS`, the Realtime
  channels' columns in `request_role_allowlist.json`). Main's lockstep tests compare main's robot code with
  main's cloud only.
- **Fix.** Move the fence to C4-00 (the commit that makes the two products diverge), recorded from the
  `v2.41.x` tag's sources, and add: response SHAPES of the routes a 2.41.x client parses, one recorded
  Cloud-Inferenz hello / infer / bye exchange, and the 2.41.x page's Supabase column set as a subset check
  against the allowlist. **Proof:** the test is red on a branch that renames one `/version` key or revokes
  one `LIVE_COLUMNS` grant.

#### C2-M13 — The sandbox package leaves five things unspecified that decide whether a student program runs at all
- **Where.** C6-02, C6-03, C6-04, C7-01 acceptance 1–2.
- **Evidence (CONFIRMED(agent), Microsoft and Chromium documents quoted in the research report Q6; not
  re-fetched by me, and the two items marked open there need a Windows run).** (1) `ALL APPLICATION PACKAGES`
  has read/execute on Program Files by default but nothing under `%LOCALAPPDATA%\Programs\…`: in a per-user
  install the container cannot read the Python runtime or the JDK unless somebody grants its package SID.
  (2) Microsoft documents `\\.\pipe\LOCAL\` (the container's named-object namespace) as the pipe syntax for
  AppContainer processes. (3) `JOB_OBJECT_LIMIT_JOB_MEMORY` makes the allocation FAIL; nothing "is ended".
  (4) AppContainer alone leaves the clipboard, window messages and the screen open (Job UI limits / a
  separate desktop close them). (5) On Windows `socket.socketpair` and asyncio's proactor self-pipe use
  loopback TCP, which a capability-less container blocks. And CONFIRMED (spec text): C7-01's `--selftest`
  "imports the recorder closure, starts and stops the station" — it never runs one sandboxed program from
  the INSTALLED location, and C6-04's smoke runs from a checkout.
- **Fix.** C7-01 / C6-03: the installer (or the broker's first start) grants the container's package SID
  read+execute on exactly the runtime directories, in both channels (do not rely on `ALL APPLICATION
  PACKAGES`, which hardened images strip); a broker start-up self-test and `--selftest` run one Python and
  one Java program in the sandbox from the installed path, in both installers. C6-02 names the pipe
  namespace and SDDL. C6-03's matrix gains: memory limit → which mechanism ends the run (and `-Xmx` below the
  job limit), every `JOB_OBJECT_UILIMIT_*` flag with refusal tests (or the residual written down),
  `asyncio.run()` / `socketpair` / `tempfile` / `-Djava.io.tmpdir` / `-XX:-UsePerfData` as "works" rows.
  A runtime rule for the fallback: when the self-test fails on a PC, text programs are refused there in
  German and Blockly keeps working — never a weaker sandbox.

#### C2-M14 — The tower-kit appendix and C4-10 are stale against release 2.41.2, and the capture process has no life before „Umgebung starten"
- **Where.** Appendix 2 T1–T3, C4-10 acceptance 4, C7-06; Appendix 4 B4 (`/cameras/*`,
  `/scene-camera-profile`).
- **Evidence (CONFIRMED, `git show bc2096dc`, files at `2fe3c4c8`).** `camera_bridge.probe_scene_camera(index,
  clock, log, sleep) -> str` now runs the self-test first, retries the open `PROBE_OPEN_ATTEMPTS` (3) times
  `PROBE_OPEN_RETRY_S` apart "(the previews have just released the device)", returns `''` or ONE OF SEVEN
  German reasons (`SCENE_PROBE_REFUSED_DE`, `…_NO_FRAMES_DE`, `…_BROKEN_DE`, `…_TOO_SLOW_DE`,
  `…_UNCOMPRESSED_DE`, `…_SELFTEST_DE`, `…_FAILED_DE`, plus `SCENE_OPEN_FAILED_DE` + `_NOT_ACTIVATED_DE`), and
  hands one German Protokoll line to `log`. `win_camera.open_scene_capture` reads the negotiated format back
  and falls back to DECODED frames for a camera Windows runs as YUY2/NV12. Both `scene_split` twins gained
  `FIRST_FRAME_WAIT_S` (10 s). All these sentences live in `camera_bridge.py` (they did before, too: T3's
  "(`gui_app.py`)" was wrong at the spec's base). T3 still says "`SCENE_PROBE_REFUSED_DE` … moves to
  `edubotics_station/texts_de.py` byte-equal + a byte-equality lockstep on the sentence", and C4-10
  acceptance 4 "a refusal … answers `SCENE_PROBE_REFUSED_DE`".
  Separately: B1 starts the capture process with the environment, but `/cameras/scan`, `/cameras/preview`
  and the tower probe are setup steps that run BEFORE „Umgebung starten" — and a camera cannot be opened by
  two processes at once (the reason for the new retry).
- **Fix.** T3 / C4-10: the station passes the probe's returned reason through UNCHANGED (no copy of any
  sentence in the station; the capture process imports `camera_bridge` anyway) and forwards the `log` line
  into the Protokoll ring; acceptance 4 iterates all reasons. State the capture process's lifetime: it is
  the station's child for the whole app session (scan, preview and probe on its control pipe), and the
  preview → probe → bridge hand-over rule (previews stop before the bridge claims a device) is carried with a
  test. T1's twin-lockstep note names `FIRST_FRAME_WAIT_S`. The plan itself still holds: the one named edit
  (`CONNECT_PREAMBLE` in `_ConnectMixin._connect`) is unaffected by 2.41.2, and the decoded fallback is
  already covered by `CaptureVerifier`'s state keys. *(This finding depends on the 2.41.2 change, merged as
  `2fe3c4c8`.)*

#### C2-M15 — Seam with spec B: the boot energise's retry and refusal are missing, and the setpoint path is under-specified
- **Where.** C4-09 acceptance 1 and 5, `rail.py`; SPEC-B §8.3.
- **Evidence (CONFIRMED by reading).** SPEC-B §8.3 `energise()`: "The engine keeps today's boot retry
  (3 × 1 s)" with refusal codes `edge`, `read`, `wrongway`, …; today's driver also separates physical
  refusals (`PHYSICAL_TORQUE_REFUSALS`, `BOOT_PHYSICAL_REMEDY_DE`) from retryable ones. C4-09 acceptance 1:
  "the link sees `connect`, heartbeats and one `energise()` and nothing else"; acceptance 5 covers only the
  torque SERVICE. Nothing says what a refused boot energise does (retry rule, where the sentence appears,
  what `hardware_ready` / the activation state then are). For inference, "every message's last point is one
  `setpoint(q)`" does not say that `q` is built BY NAME into the follower order (`setpoint(q_rad)` takes
  `joint1..joint5, RL_joint`) or what a message with other names does.
- **Fix.** C4-09: the boot energise follows the driver's rule (3 attempts 1 s apart for the non-physical
  codes; `edge` / `wrongway` shown at once with spec B's sentence on the System page arm row and as the
  activation state's reason; activation refused until an energise succeeded). `rail.py`: the setpoint vector
  is built by name; a message that does not name exactly the six joints ends the run through the same
  one-shot as `setpoint_lost`. **Proof:** `test_activation_bridge.py::test_a_refused_boot_energise_retries_three_times_and_is_shown`,
  `test_arm_bridge_rail.py::test_a_setpoint_is_built_by_name`.

#### C2-M16 — The update manifest's content is never defined, there is one key with no recovery, and every update re-runs a full in-place install
- **Where.** C7-02.
- **Evidence (CONFIRMED, spec text).** "verifies the signature over the canonical manifest" — its fields are
  never listed; `/version` carries `native_min_version` beside the signature. One Ed25519 public key is
  compiled into the host; §9: "an installed app cannot be told to trust another key". The updater "runs …
  the installer silently" over the running installation (torch alone is 212 MB compressed —
  CONFIRMED(agent), PyPI).
- **Fix.** The signed manifest carries product id, channel, version, `min_version`, both asset names, sizes,
  sha256, `issued_at`, `expires_at`; the client takes nothing it acts on from an unsigned field and reports
  an expired manifest instead of silently accepting a freeze. Two embedded public keys (working + offline
  backup); `native/KEYS.md` gets the recovery procedure. Install into `app-<version>\` with a small launcher
  and a pointer file, so an update unpacks beside the running version and the previous one is the rollback
  (it also removes "replace files under a running process" on NTFS). Record Inno Setup's commercial licence
  as an owner item (CONFIRMED(agent): jrsoftware.org asks commercial users to buy one).

#### C2-M17 — The host is specified without its failure modes and without its channel to the station
- **Where.** C4-12; Appendix 4 B4 (`POST /host/close`, `POST /update`).
- **Evidence.** CONFIRMED (spec text): `/host/close` "the orderly end, then the host exits" and `/update`
  are served by the STATION, a child of the host; no channel from station to host is named. CONFIRMED
  (`gui/app/webview_window.py`): today's window sets `gui="edgechromium"`, `private_mode=False`,
  `storage_path`, and no `webview.settings` at all. CONFIRMED(agent), pywebview 6.2.1 source: defaults are
  `ALLOW_FILE_URLS=True`, `ALLOW_DOWNLOADS=False`, `OPEN_EXTERNAL_LINKS_IN_BROWSER=True` (the shell opens
  whatever URI a page asks for); there is no public API to cancel a navigation or to react to a renderer
  crash; without a detected WebView2 runtime pywebview falls back to MSHTML with a warning. The spec's
  acceptance 2 covers a dead station, not a dead renderer; and it does not say the host re-uses the SAME
  `fresh` nonce when it re-navigates after a station restart (a new nonce makes `bootScrub` sign the student
  out and scrub the STUDENT keys).
- **Fix.** Name the channel (one line-based control pipe station → host: `close`, `update <version>`,
  `port <n>`). C4-12 acceptance: the renderer is `edgechromium` or the app refuses with a German message
  (never MSHTML); `ALLOW_FILE_URLS=False`; downloads decided (Blockly „Exportieren" needs them) and tested;
  external links only through a station endpoint that re-validates `https://`; a navigation lock and
  `ProcessFailed` handling behind one module with a test that fails when pywebview's internal path moves;
  no `js_api`; the `fresh` nonce is minted once per app start.

### 2.3 Minors

| Id | Where | Finding (evidence label) | Fix |
|---|---|---|---|
| C2-m1 | C5-04, Appendix 2 T8/T22, main §7 | `contract_hash()` hashes `CONTRACT_NAMES`' values, not the block text (CONFIRMED, `scene_fixture.py::contract_values`). Putting `REST_POSE` into the hashed set voids every arm check made before C5-04 and makes the first-8-hex line on every printed sheet stale (`tools/classroom_kit_README.md` L138: "Ändert sich der Vertrag … alle fünf Dateien neu erzeugen"; the mats come from a print shop) although a rest pose changes no geometry a calibration or a print depends on — and C7-07 itself refuses to touch the hash for exactly that reason. | Keep `REST_POSE` in the contract BLOCK (text pin, owner-signed value) but OUT of `CONTRACT_NAMES`; acceptance 3 becomes "`contract_hash()` is unchanged; the block sha256 changed once". Owner confirms. |
| C2-m2 | C4-00, C7-06 | CONFIRMED: `.github/dependabot.yml` lists `/robotis_ai_setup/gui`, `/pi_agent`, `/docker/*`, `/wsl_rootfs`; it is in no package's `files.may`. After the cut Dependabot (the compensating control of a private repository) keeps bumping frozen WSL files on `main`, proposes nothing for `release/2.41` (no `target-branch`), never sees the native locks, and C7-06 leaves entries for deleted directories. | C4-00: `target-branch: release/2.41` entries for the WSL ecosystems, the frozen directories dropped from `main`'s list; C4-01 adds `native/packaging`; C7-06 removes the rest. |
| C2-m3 | C4-00 | CONFIRMED: `cloud_training_api/app/main.py` logs a WARNING "version drift" when Railway's `GUI_VERSION` differs from the in-tree `VERSION`. With `VERSION = 3.0.0` and `GUI_VERSION = 2.41.x` it fires at every boot where the file is in the image. | Drop or re-key the guard in C4-00 (`main.py` joins `files.may`); it deploys with the same commit. |
| C2-m4 | Appendix 1 A1 rule 3, C4-09, C4-10 | `test_runtime_surface.py` AST-scans the server package only. The arm-container files the native app imports as libraries or subclasses (`feetech_arm_node.py`, `activation_agent.py`, `camera_ingest_node.py`) are outside the scan. Their import lines are served today (CONFIRMED by grep: `rclpy`, `rclpy.node`, `rclpy.qos`, `sensor_msgs`, `std_msgs`, `std_srvs`, `trajectory_msgs`; `get_clock().now().to_msg()`). | Scan roots = the server package + every file of `edubotics_sources.py`. |
| C2-m5 | C4-04 "Default / alternative", C4-09 | CONFIRMED(agent), CPython 3.13 `time` docs / `timemodule.c`: `time.sleep` already is a high-resolution waitable timer on Windows; the stated ALTERNATIVE is the default. `timeBeginPeriod` and the throttling opt-out are per PROCESS (Microsoft): the robot tier, the capture process and the arm link each need both, and Windows 11 does not honour the resolution for an occluded or minimised window-owning process. | Rewrite the alternative (a dedicated deadline thread that only sleeps; a raised priority class); forbid `Event.wait(timeout)` / `Condition.wait(timeout)` as the pacing wait of the 30 fps tick and the 20 Hz heartbeat; a `SCHOOL-PC` measurement with the window minimised and on battery. |
| C2-m6 | C5-03 | The recovery's step 1 glides "through the floor-and-tower ladder". What the modal shows when that ladder REFUSES (an arm that stopped next to the tower) is not specified; the OMX glide was unguarded. | State the branch: the planner's sentence in the modal, the hand-guide path, `FORCE_RESUME_TELEOP` unchanged; one test. |
| C2-m7 | C5-01, Appendix 4 B4 | `camera_roles=('scene','gripper')` is a static capability while `init_ros_params` drops the wrist camera unless `EDUBOTICS_WRIST_CAMERA=1`; the station's `robot_profiles[].camera_roles` is the System page's role allowlist. With the default `wrist_camera = false` the page offers a role the robot tier will not subscribe. | The station's row is computed from the profile AND the setting; test. |
| C2-m8 | C7-01, C7-03 | The policy key is read by a 64-bit Python; the Inno script must run in 64-bit install mode or it writes `WOW6432Node`. Uninstall of the per-machine channel must remove the firewall rule and the policy key. | Two assertions in `test_packaging_shape.py`. |
| C2-m9 | C4-01, T-WIN | "Each job installs ONLY the lock" while it runs pytest / xdist / PyYAML / Playwright; the Linux lock needs the CPU torch index; Windows runs on a private repository use 2-vCPU runners at a 2× minute rate and no job timeout or budget is named for a suite CLAUDE.md measures at ~40 min serial. | A hashed test lock; the CPU index in `python_locks.sh`; timeouts and an expected cost per T-WIN run. |
| C2-m10 | C7-03 | CONFIRMED: `components/MyModels.js` L195 calls `navigator.clipboard.writeText` unguarded; on a plain-HTTP origin `navigator.clipboard` is undefined (a TypeError, not a touch gap). CONFIRMED(agent), WebKit: Safari deletes script-writable storage after 7 days without interaction; the origin is IP+port, so a DHCP change is a new origin. | Checklist rows; the IT sheet recommends a DHCP reservation; RC-11 touches `MyModels.js` anyway — guard the call there. |
| C2-m11 | C4-09 (K14) | The heartbeat rides the node's executor by decision (SPEC-B §8.5). A process stall of ≥ 1 s on a slow school PC (a scanner, memory pressure) stops a moving arm and costs a re-activation. Stated in K14; no acceptance bounds how OFTEN it may happen. | A `SCHOOL-PC` soak row: number of `link_lost` latches in a 45-minute lesson script, with the owner's bar. |
| C2-m12 | C4-12 | A second launch in another Windows session of the SAME account (RDP + console) passes the `Local\` mutex and meets the same data root and port. | A lock file in the data root as the second guard. |

### 2.4 Nits
- Appendix 2 T3 locates `SCENE_PROBE_REFUSED_DE` in `gui_app.py`; it is in `camera_bridge.py` (CONFIRMED at
  `da5cda9b` and `2fe3c4c8`).
- C4-00 / main §11 P26: `docker-publish.yml`'s push trigger has FIVE path globs (the workflow file itself is
  the fifth), not four. No effect on the edit.
- Main §8 says the `lerobot` env has "LeRobot 0.5.2"; C4-05's proof column asks for "a venv with LeRobot
  0.5.1" — name the command that builds it, since no CI leg has it before C4-01.
- C4-12: `/__session?k=…&next=/?_v=<version>&fresh=<nonce>` must show the encoded form (part of C2-M8).

### 2.5 What I checked and found sound (pass 1)
- React publishes nothing and never calls rosapi (CONFIRMED: `grep -E "\.publish\(|\.advertise\(|rosapi|getTopics"`
  over non-test `src` → only two unrelated `publish` names); every robot URL is same-origin
  (`localRosbridgeUrl` uses `location.host`, `videoStreamBase` is `'/video'`; the MJPEG query is
  `quality, type=ros_compressed, default_transport, topic`).
- The Pi agent's route list and `/status` key set equal Appendix 4 B4 (CONFIRMED against `agent.py`).
- The React Pi/Windows branch points are all inside RC-1 … RC-7's file list (CONFIRMED by grep; `teachGates.js`
  is reached through RC-4's argument).
- The shim's served import and API list matches my own scan of the server package (no `get_parameter_value`,
  `create_rate`, `rosidl`, `qos_profile_*`, `throttle_duration_sec`; `rclpy.shutdown` only in a comment).
- 41 server test files load the node by path; `_end_inference(reason_de, end_reason, publish)`; five
  `leader_appears_active` call sites; `communicator.py` L60 `rosbag_recorder`, `data_converter.py` L24
  `cv_bridge`, the node's L135 `InferenceManager` import; `runner_limits.py` L23 `import resource`;
  `hub_sync.py` L45 `import fcntl` — all as the spec says (CONFIRMED).
- C4-00 against the real `release.yml`: step `id: version` with output `version` exists; `teacher-web`,
  `docker`, `installer`, `pi-agent-tarball`, `next-step` chain as described; WP-A8 is not on `main` yet (as
  gated); W6 reads only its inputs and the release assets, never the checkout's `VERSION` or `pi_agent/`, so
  it keeps working for 2.41.x after `VERSION = 3.0.0` and after C7-06 (CONFIRMED by reading
  `publish-gui-version.yml`).
- `home_planner` accepts an arbitrary target and its floor allowance is `-FLOOR_TOL_M` (the box model may
  dip 20 mm), so a low rest pose is plannable (CONFIRMED).
- No `usbipd bind --force` anywhere in the WSL product (CONFIRMED by grep): a COM port the old product once
  attached is free for the native app when the old product is not running.
- One monotonic clock across processes on Windows (CONFIRMED(agent), Python `time` docs: "the same for all
  processes"; QPC) — the default of `B-S11-XPROC` is the documented behaviour.

### 2.6 Pass-1 addenda (written before round 1 was opened)

- **C2-M10, fifth case — the host is killed** (Task Manager, a crash of its Python). The spec proves the
  robot tier's "parent gone" path (R14, the control pipe's EOF) but has no acceptance that the WHOLE tree
  ends: the station, the arm link (both COM ports), the capture process (the cameras), the sidecar, the HF
  and download workers. An orphan that keeps port `P`, a COM port or a camera makes the next start fail or
  silently move the origin (C2-M8). C4-08a's "the station stops a robot tier it finds running at its own
  start" does not say HOW it finds one. **Fix:** the EOF chain is the rule for every child (bounded, so a
  recording is finalized); each parent additionally holds a kill-on-close Job Object for ITS children as the
  backstop; a pid/lock file in the data root lets a new station find and end a survivor. **Proof:**
  `test_host_supervisor.py::test_killing_the_host_leaves_no_process_and_frees_the_port` (Windows leg).
- **C2-m13 — console windows and standard handles.** The launcher starts `pythonw`; every further process
  (`python -m edubotics_station`, the robot tier, the arm link, capture, the sidecar, `multiprocessing`
  spawn children, `javac`) is a console program. Without `CREATE_NO_WINDOW` each one flashes a console
  window on the student's desktop; under `pythonw` `sys.stdout` / `sys.stderr` are `None` unless a pipe is
  given (the package still `print()`s, CLAUDE.md). No package names the creation flags or the handles.
  **Fix:** one helper `spawn_child()` in the station and the robot tier (flags, explicit pipes or `NUL`),
  used by every start site; a Windows test asserts no visible window and a non-`None` `sys.stderr`.
- **C2-m14 — a per-machine install cannot self-update.** `UpdateMode` defaults to `self` when the key is
  absent, and the per-machine installer "writes the policy key's defaults"; a standard user cannot run the
  machine installer. **Fix:** the per-machine channel always writes `UpdateMode = managed`; the updater
  refuses `self` when the install directory is not writable by the user; test.
- **C2-n5 — registry retention.** The frozen Pi fleet pulls `…-opi:2.41.x` for as long as it lives; name in
  C7-06's runbook that `tools/docker-hub-cleanup.sh` and GHCR retention never remove a released 2.41.x tag.

### 2.7 Pass-1 design verdicts (my own, before round 1; the merged table is section 4)

| Decision | Verdict | Reason in one line |
|---|---|---|
| ROS-free engine by an rclpy-named shim + differential test, deleted in step 2 | best under the constraints | 41 tests load the node by path; real ROS 2 on students' Windows 11 PCs is not installable per user (CONFIRMED(agent): the official Jazzy binaries name Windows 10 only and a fixed `C:\pixi_ws`); the shim is bounded by a served-API list, a differential suite and an end date |
| Station + robot tier as two processes | best | respawn without losing the page's origin; a fresh process per start keeps every per-boot invariant; the setup page works with the tier down |
| rosbridge subset as the browser API (typed API later) | acceptable | keeps React unchanged and is measured against the real server — but the contract must be recorded completely first (C2-M1) |
| Robot tier serves MJPEG and rosbridge in the node's process | acceptable | simple; K3 (GIL) is real; the named alternative (capture serves MJPEG) is the right exit |
| pywebview host (owner) | acceptable, not best | works and is already shipped; long-term a ~300-line native WebView2 host gives first-party cookie / navigation / crash APIs and removes pythonnet, clr_loader, cffi, proxy_tools, bottle (C2-M17) |
| Embeddable CPython 3.13 pinned by URL + sha256 | should change (state the patch policy) | python.org's last 3.13 binary is 3.13.17 (C2-M4) |
| Curated `--no-deps` hash lock | acceptable | needs the VC++ runtime, a host lock and the real pupil-apriltags version named (C2-M4) |
| One OpenCV provider (headless) | should change | refuted at the source (C2-B2) |
| TCP loopback + one-time key → HttpOnly SameSite=Strict cookie, Host/Origin checks | acceptable with four hardening items | exclusive bind, reported port, IP-literal Host, the key's answer headers (C2-M8) |
| LAN zone: plain HTTP, any role, no claim (owner) | plain HTTP acceptable for the pilot; session design should change | nothing binds a session to the room; privileged logins on HTTP (C2-M7) |
| AppContainer + Job Object + named pipes (owner, conditional) | best available | the only no-admin, no-VM boundary that cuts the network; five gaps to close (C2-M13); WASM is a product change, not a fallback |
| Heartbeat on the node's executor (settled with spec B) | acceptable | honest liveness proof; costs false stops on stalled PCs — bound it on `SCHOOL-PC` (C2-m11) |
| `ClockMap` unchanged, arm samples stamped by the arm link | best | keeps the recorder's proven mapping; premise documented by Python and Microsoft |
| Dataset swap: quiesce + retry default | should change on Windows | generation directories + pointer file (C2-M6) |
| HF token in process memory with the guard variable | acceptable → best with a wider fence and push delivery | (C2-M3) |
| Cross-robot refusal by a Hub read at reserve time | should change | store at training start; refuse unknown legacy rows on a V1 (C2-M11) |
| Rest pose inside the hashed contract | should change | block yes, hash no (C2-m1) |
| Inno Setup, one script, two channels (conductor) | best for now | works unsigned and without elevation; MSIX cannot be installed unsigned by a standard user (CONFIRMED(agent)); MSI only when a school's GPO needs it |
| Update = owner-signed Ed25519 manifest + full installer | acceptable for the pilot; should gain a backup key, a defined manifest and versioned directories | (C2-M16) |
| Unsigned pilot builds (owner) | acceptable only with SAC / AppLocker named as preconditions | (C2-M5) |
| No WSL data import (owner Q-C3) | best | no code path that touches the old product's disk; the notice is read-only |
| Cloud-only release mode by a committed marker (owner Q-C13) | acceptable | fail-closed twice; composes with WP-A8 without editing its lines; move the legacy fence here (C2-M12) |
| Per-account data root for everything | should change | kit state belongs to the machine (C2-M9) |

---

## 3. Pass 2 — adjudication of round 1 (`REVIEW-C.md`, opened only after section 2 was on disk)

Round 1 reported 0 blockers, 13 majors, 16 minors, 9 nits. I re-checked every one against the code or a
primary source; nothing was taken from its recorded outputs without a check of my own, except where the
last column says so.

### 3.1 Round-1 findings

| R1 id | Round-1 claim | My verdict | Evidence of mine | Severity / fix correction |
|---|---|---|---|---|
| M1 | rosbridge contract measured on the wrong version; 5 s call timeout missing | **CONFIRMED** | `docker run --platform=linux/amd64 --entrypoint=dpkg-query ghcr.io/…/physical-ai-server:2.38.0 -W …` → `ros-jazzy-rosbridge-server 2.4.2`, `ros-jazzy-web-video-server 2.1.1`; the opi image 2.38.1 → `2.7.0`, `3.1.0`; `build-images.sh` L65 still pins `robotis/physical-ai-server:amd64-0.8.2`; upstream source at tags 2.4.2, 2.7.0, 2.7.1 all carry `default_call_service_timeout 5.0` and "Timeout exceeded …"; repo launches with no parameters | Same as my C2-M1. Round 1 adds what I missed: the WINDOWS image is 2.4.2 (and web_video_server 2.1.1 against the Pi's 3.1.0), so A6's "contains … rosbridge_server 2.7.0" is wrong for the reference it names. Fix as C2-M1 plus: record from the amd64 2.41.x image, state both versions |
| M2 | Daten sidecar has no native owner, binds all interfaces | **CONFIRMED** | my C2-B1 evidence | **Severity raised to blocker** (C2-B1): two Phase-4/5 packages cannot be written against it and the "as today" reading opens a LAN listener. I add the header check before the link token and the telemetry variable |
| M3 | dependency graph lets C7-01 ship without host, station mode, collision recovery, orderly end | **CONFIRMED** | closure computed by me from the index (C2-M2) | Agree. Round 1's side note is also right: C5-04's `files.may` edits `SystemPage.js` (the 409 branch) but RC-6's package list does not name C5-04 |
| M4 | python.org 3.13 Windows binaries ended | **CONFIRMED** | `curl python.org/ftp/python/3.13.18/` → source archives only; `3.13.17` embed zip answers 200 | Agree (C2-M4.1). I prefer round 1's stronger fix: take python-build-standalone from C4-01 on, so S7 proves the final base (no base switch mid-life) |
| M5 | nobody ships `msvcp140.dll` | **CONFIRMED** | torch v2.7.0 `__init__.py` L227–235 fetched by me; zip and wheel listings are the two reviewers' sub-agents' (they agree) | Agree (C2-M4.2) |
| M6 | kit state per Windows account | **CONFIRMED** | Appendix 4 B6, Appendix 2 T12 | Agree (C2-M9). I add: a single `DataRoot` path would also share the WebView2 profile, i.e. the previous student's login |
| M7 | local zone impersonated over `::1` | **PLAUSIBLE** (no Windows run by anyone) | Microsoft's matrix as read by my sub-agent: a second account's WILDCARD bind beside a specific `127.0.0.1:P` succeeds; the spec accepts `Host: localhost:<P>` | Merged into C2-M8, which adds the case round 1 rates a nit (N-3): pre-bind squatting of the predictable port → key delivered to the squatter if the host navigates to the stored port, or a silent origin change |
| M8 | `/video/stream` must serve `<topic>/compressed` | **CONFIRMED — I missed it** | `communicator.py` L979–980 strips `/compressed` from the listed topics; `CameraFeedOverlay.jsx` L99–107 passes the BARE topic on purpose; B3 says "the newest frame of that topic" | Agree, major: C4-06's own acceptance would pass a wrong implementation. Fix as round 1 |
| M9 | startup gate routes on `piMode`; station page blocked | **CONFIRMED (fact), severity corrected to minor** | `StartupGate.js` L61–70: `if (piMode) PiStartupGate else StartupGateImpl`; it is the file's ONLY `piMode` branch, and the file IS in RC-4's list ("every place … switches on `systemHost`") | The gap is the acceptance, not the file list: say "the router" in RC-4 and add "station marker, loopback page, tier down → no full-screen gate" to C4-08b |
| M10 | LeaderToggle texts and readiness overlay contradict the native flow | **CONFIRMED — I missed it** | `LeaderToggle.jsx` L247 („Aktiviere den Roboter auf der Startseite …"), L417–418 („der Arm startet neu und die Kamera verbindet sich neu"), L441 („sichere, aufrechte Grundstellung"); C5-02 forbids `MGR/**` | Agree, major. I add: `leader-enable` MOVES the follower (the sync glide) on a click that today moves nothing — the dialog must announce it (the manual home glide's countdown is the pattern) |
| M11 | firmware update has a route but no UI | **CONFIRMED — I missed it** | Appendix 4 B5: RC-6's and RC-7's lists hold no firmware card or dialog; C7-02 acceptance 5 requires a German consent dialog | Agree. With C2-M7 the route becomes local-zone only, which favours a host-native dialog or one named RC row |
| M12 | an iPad session can start the PC's self-update | **CONFIRMED** | B4 "`POST /update` … start: session"; `PiUpdateGate.jsx` L84/L120 arms on `piMode` | Same as C2-M7 (b) |
| M13 | self-update: no key rotation, freshness, small updates | **CONFIRMED** | spec text (C7-02, §9) | Same as C2-M16. I add: the manifest's signed fields are never defined |
| m1 | `REST_POSE` should not change `contract_hash()` | **CONFIRMED** | `scene_fixture.py::contract_values` / `CONTRACT_NAMES` | Same as C2-m1 |
| m2 | C5-06's fence covers only `HfApi(` | **CONFIRMED, severity raised to major** | C2-M3 evidence (three `snapshot_download`, one `upload_large_folder`, the guard variable's effect fetched by me) | It is not a fence gap only: private-dataset sync breaks |
| m3 | `os.kill(pid, 0)` and `os.rename` traps on Windows | **CONFIRMED — I missed it** | `download_worker.py` L90 `os.kill(pid, 0)`; `node_service.py` L915 `os.rename(path, trash)`; Windows meaning of signal 0 is the Python documentation's (PLAUSIBLE, not re-fetched) | Agree, minor; add both to C5-05's named sites |
| m4 | `test_wire_inventory.py`'s exact equality cannot pass | **CONFIRMED in its parts I checked** | `grep -rl collision_flag MGR/src` → none; `create_publisher(Empty, 'heartbeat', …)` (relative name) at L1171 | Agree, minor |
| m5 | A5 misses `compression`, `type`, both type spellings | **CONFIRMED** | React uses `sensor_msgs/JointState` ×2 and `sensor_msgs/msg/JointState` ×7, `std_msgs/String` ×23 and `std_msgs/msg/String` ×19 | Agree; folded into C2-M1's transcript rows |
| m6 | RC-6 misses four changes, lists two non-changes | **CONFIRMED** | `SystemPage.js` L706, L908, L1252, L519–520 | Agree |
| m7 | `/scan-arms` "unless the body confirms" names no key | **CONFIRMED** | `SystemPage.js` L384 `body: force ? { force: true } : {}` | Agree |
| m8 | RC-11 leaves the MyModels banner | **CONFIRMED** | `MyModels.js` L367 | Agree |
| m9 | `/lan/qr.svg` not in B4; `wrist_camera` has no setter; `cloud_only` has no reader | **CONFIRMED** | no `qr` in Appendix 4; B4 has no route that writes `wrist_camera`; `SystemPage.js` L136 `useState(false)` | Agree (my C2-m7 is the neighbouring gap) |
| m10 | a failed marker fetch turns a station page into the old Windows page | **CONFIRMED** | `piMode.js::fetchPiMarker` returns `false` on error / timeout; `RS_LOCAL_BASE = 'http://localhost:8769'` | Agree — and on a PC that still has the old product that port may answer |
| m11 | iPad mode needs a LAN without client isolation | PLAUSIBLE | — | Agree; into the IT sheet with C2-M7 |
| m12 | cross-robot refusal fails open | **CONFIRMED, severity raised to major, fix strengthened** | C2-M11: the start preflight already holds `info.json` | Store in the `trainings` row at start (no Hub read at reserve), stamp the model meta as round 1 says, and refuse unknown pre-change rows on a V1 |
| m13 | unsigned pilots vs Smart App Control | CONFIRMED(agent) | Microsoft pages quoted in my research report | Raised to major (C2-M5): it decides whether a pilot PC runs the app at all |
| m14 | one host process carries window, supervisor, updater, close guard | PLAUSIBLE (design) | — | Optional. What must be specified is the behaviour when the host dies (C2-M10, fifth case); with that, one host process is acceptable |
| m15 | R1–R19 leave out logging and name resolution | **CONFIRMED** | 289 `get_logger` calls (spec's own count); the relative topic name above | Agree, minor |
| m16 | per-user channel blocked by AppLocker default rules | CONFIRMED(agent) | — | Agree; part of C2-M5 |
| N-1 | version-drift WARNING after C4-00 | CONFIRMED | `main.py` drift guard (my C2-m3) | I rate it minor: a WARNING that is always on hides the real one |
| N-2 | five path globs | CONFIRMED | `docker-publish.yml` `on.push.paths` | Agree |
| N-3 | port-keyed origin lost when the port is taken | CONFIRMED | spec text | **Raised**: with another account as the cause it is the squat of C2-M8 |
| N-4 | `time.sleep` already high-resolution; `timeBeginPeriod(1)` redundant | first half CONFIRMED(agent); **second half REFUTED (PLAUSIBLE)** | every wait that is not `time.sleep` (`Condition.wait(timeout)`, lock and socket timeouts — what an executor is made of) still follows the process's timer resolution | Keep `timeBeginPeriod(1)` per process (C2-m5) |
| N-5 | B4 keeps keys React never reads | CONFIRMED | my grep of `SystemPage.js`'s `agentStatus` fields: no `container_status`, `gateway_bound`, `follower_only` | Agree |
| N-6 … N-8 | static list, unknown attributes, small contract notes | PLAUSIBLE (read, not run) | — | Agree |
| N-9 | `pynput` builds `evdev` on Linux | PLAUSIBLE | LeRobot 0.5.1 requires `pynput` (PyPI metadata, CONFIRMED(agent)) | Agree: name it in the curated lock |
| §4.1 | Q-C8: proof only on spike branches should change | **agree** | C4-01 / C4-01b | Not in my pass 1; adopted (fix F-32) |
| §4.2–4.4 | backup key; SAC; kit state needs an owner decision | agree | C2-M16, C2-M5, C2-M9 | — |

**Totals.** Of round 1's 38 findings (13 major, 16 minor, 9 nit): **30 confirmed** by evidence of my own
(7 of them with a corrected severity: M2 up to blocker; m2, m12 and m13 up to major; N-1 up to minor; N-3 up
into a major; M9 down to minor), **1 corrected in content** (N-4: `timeBeginPeriod(1)` is not redundant),
**7 left PLAUSIBLE** because they need a Windows run or I did not re-fetch the source (M7, m11, m14, N-6,
N-7, N-8, N-9), **0 refuted**. Of round 1's design verdicts I changed seven (3.2).

### 3.2 Round-1 design verdicts I do not share

| R1 row | Round 1 | Mine | Why |
|---|---|---|---|
| C4-10 (capture) | best | **should change** | the default OpenCV wheel has no MSMF backend; the start order contradicts the ephemeral port; N editions; stale against 2.41.2 (C2-B2, C2-M14) |
| E13 / C5-05 (Daten swap) | acceptable, "right fallback order (S10 decides)" | **should change** | NTFS refuses a directory rename with any open file inside; the CI runner that would decide has real-time scanning off (C2-M6) |
| P10 / C7-03 (LAN zone) | acceptable for the pilot | plain HTTP acceptable; **session design should change** | nothing binds a session to the room; teachers' and admins' cloud logins on an HTTP page (C2-M7) |
| C4-09, C5-02 (arm bridge, teleop) | best | acceptable | a kit without a leader is undefined (C2-B3); the boot energise's retry and the setpoint mapping are missing (C2-M15) |
| P8 / C6-03 (sandbox) | best available, add LPAC to S5 | best available, **five gaps first** | per-user ACLs, the pipe namespace, memory-limit semantics, the UI channel, loopback inside the container (C2-M13) |
| R4 (removal order) | best | best order, **fence too late and too narrow** | C2-M12 |
| E6 (heartbeat) | best | acceptable | honest, but its false-stop rate on a stalled PC has no bar (C2-m11) |
| P5 / E9 (CPython) | should change now to python-build-standalone | **agree** (I first wrote "pilot on python.org, switch at the first signed release") | one base from C4-01 on avoids a layout switch in a shipped product |

### 3.3 What each round found that the other missed

**Round 1 found, I missed:** the amd64 image's rosbridge 2.4.2 / web_video_server 2.1.1 (M1); the
`/compressed` suffix of the stream topic (M8); the startup-gate router (M9); the LeaderToggle's texts and
overlay (M10); the missing firmware-update UI (M11); `os.kill(pid, 0)` / `os.rename` on Windows (m3); the
wire-inventory equality (m4); both type spellings (m5); RC-6's four missing edits (m6); the scan key (m7);
the MyModels banner (m8); the QR route, the `wrist_camera` setter and the `cloud_only` reader (m9); the
marker-failure fallback (m10); logging and name resolution in the shim (m15); the case for running the
native proof on `main` (§4.1).

**I found, round 1 missed:** the capture default that cannot capture and its start order (C2-B2); a V1
without a leader (C2-B3); the dataset swap on NTFS and the blind spike (C2-M6); the LAN session design
(C2-M7 a, c, d, e); the port squat and the unstated port source (C2-M8); the shared `DataRoot` / WebView
profile (C2-M9); the unspecified end states — dead tier, session end, sleep, a killed host, a second
account (C2-M10); the fence's timing and width (C2-M12); the sandbox's five gaps and the self-test that
never runs a sandboxed program from the installed path (C2-M13); the 2.41.2 staleness and the capture
process's lifetime (C2-M14); the boot energise and setpoint seam (C2-M15); the undefined manifest (C2-M16);
the host's failure modes and its channel (C2-M17); `proxy_tools`, the host lock and the pupil-apriltags
version (C2-M4.3–.5); Dependabot (C2-m2); the surface scan's roots (C2-m4); the recovery glide's refusal
branch (C2-m6); console windows (C2-m13); the per-machine self-update (C2-m14).

---

## 4. Design judgement — every decision, both rounds merged (final verdicts)

Verdicts: **best** / **acceptable** / **should change**. "RR" = `scratch/review-C2/research-agent-report.md`
(the question number holds the URLs and quotes). Fix ids (F-n) refer to section 5.

### 4.1 Owner and conductor decisions (PLAN §2, `SPEC-DECISIONS.md`)

| Decision (by) | Alternatives weighed | Verdict | Reasoning (reliability · security · simplicity · maintenance) | Sources |
|---|---|---|---|---|
| Native Windows 11 app, no WSL / Docker / ROS (owner) | keep WSL; real ROS 2 on Windows | **best** | removes virtualization, admin repairs and the disk-loss class; official ROS 2 Jazzy binaries name Windows 10 only and a fixed `C:\pixi_ws`; RoboStack would bring conda, DDS discovery and thousands of unsigned binaries | RR Q4 (ros2_documentation source) |
| Compatibility layer first, clean-up later (owner) | refactor the node first | **best under the constraints** | 41 test files load the node by path (CONFIRMED); the shim is bounded by a served-API list, a differential suite and an end date (C7-08) | my scan; Appendix 1 |
| Window host pywebview (owner) | native C#/C++ WebView2 host; Tauri; Electron | **acceptable** | shipped today; but a long chain (pythonnet → WinForms → WebView2), internal-attribute access for cookie / navigation lock / crash handling, silent MSHTML fallback, `proxy_tools` sdist. Name the exit ramp (F-14) | RR Q3 (pywebview 6.2.1 source) |
| React unchanged except named changes (owner) | free React changes | **best** | keeps the Pi and web builds stable; but the named list is incomplete (F-15, F-22, F-29) | round 1 M9–M11, m6–m10 |
| rosbridge subset as the engine API, typed API later (owner) | typed API now | **acceptable** | React stays unchanged and client publish closes by construction; requires the COMPLETE recorded contract (F-5, F-6) | upstream source (fetched) |
| Student-code sandbox AppContainer + Job Object (owner, conditional) | LPAC; Windows Sandbox; Win32 app isolation; WASM | **best available** | the only no-admin, no-VM boundary that cuts the network; Windows Sandbox needs Pro + hypervisor + one instance; app isolation is a preview needing MSIX; WASM changes what a student program is. Five gaps first (F-26) | RR Q6 |
| HF token in memory only (owner) | DPAPI / Credential Manager; child env var | **best** with F-20 | nothing survives logout, crash or backup; persisted stores contradict the intent | RR Q13; `_headers.py` (fetched) |
| iPad as the station's screen, plain HTTP, any role, no claim (owner) | MDM-pushed private CA; Plex-style public names; pairing | plain HTTP **acceptable for the pilot**; session design **should change** | UX is right; but no binding to the room, privileged logins on HTTP, port-agnostic cookie (F-30) | RR Q9, Q10; `routes/pi_tickets.py` |
| Maintenance from a lan session for teacher / admin (conductor Q-C7) | local zone only | **should change** | makes the most privileged cloud session travel over an HTTP page; the PC is right there | RR Q10 |
| Unsigned pilot builds (owner) | sign now (needs the entity) | **acceptable only with preconditions named** | Smart App Control blocks, AppLocker blocks the per-user channel (F-27) | RR Q8 |
| Two install channels from one build (owner) + Inno Setup (conductor Q-C2) | MSIX; WiX/MSI; Velopack setup | **best for now** | works unsigned and without elevation; unsigned MSIX needs admin; GPO needs MSI only on request. Note the commercial licence | RR Q7 |
| Update manifest: Ed25519, owner-held, hand-signed (owner Q-C4) | TUF; Velopack; two keys | custody **best**; one key **should change** | a lost or leaked single key strands the fleet; a second embedded key is one constant (F-28) | RR Q7 |
| No WSL data import (owner Q-C3) | dataset importer | **best** | no code touches the old product's disk; datasets are on the Hub | C7-05 |
| `EDUBOTICS_REQUIRE_ACTIVATION=0` not carried (owner Q-C6) | carry it | **best** | nothing moves unattended | — |
| `main` stops building the WSL product (owner Q-C1) | keep building | **best** | one product per branch | `docker-publish.yml` |
| Cloud-only release mode by a committed marker, `VERSION` 3.0.N (owner Q-C13) | freeze the trainer inputs | **acceptable** | composes with WP-A8 by added lines only (CONFIRMED against `release.yml`); fail-closed twice; costs a third mode (F-9, F-10) | my read of `release.yml`, W6 |
| Native proof only on spike branches (conductor Q-C8) | Linux leg on every PR from C4-01 | **should change** | ten packages edit the server package with their native legs proven only on throw-away branches (F-8, owner) | round 1 §4.1 |
| A `setpoint_lost` latch ends a cloud run (conductor, owner-confirmed) | continue; auto-clear | **best** | conservative, serialised with the tick, never auto-clears | C4-09 |
| Orderly end glides to a rest pose that "joins the fixture contract" (owner) | rest pose outside the hashed set | glide **best**; hashing it **should change** | a planner target is no calibration input; the printed sheets' hash line goes stale (F-23) | `scene_fixture.py` |
| Cross-robot models refused at start (owner) | — | **best** as a rule; C5-07's mechanism **should change** (F-21) | fail-open on a deleted or private dataset | `dataset_preflight.py` |
| Recorded action = mapped leader reading before any clamp (owner) | the sent goal | **best** | LeRobot's own record loop | VERIFICATION §6 D |
| CPython 3.13, numpy 2.x (owner) | 3.14 | **best version**, distribution **should change** | 3.14 is closed by numpy 2.2 / torch 2.7 wheels; python.org stopped 3.13 binaries (F-7) | python.org FTP (fetched); RR Q1 |
| Orange Pi frozen on 2.41.x (owner); `pi_agent/` deletion deferred (Q-C12) | — | **acceptable** | finite scope; name an end date and the registry-retention rule | — |
| OMX train-and-run baseline skipped (owner Q-B4); licence review before non-pilot (Q-C10); Railway service by the owner (Q-C9) | — | **acceptable** | recorded, honest residuals | — |

### 4.2 Architect decisions

| Decision | Verdict | Reasoning | Fix |
|---|---|---|---|
| Station + robot tier as two processes | **best** | respawn without losing the origin; per-boot invariants by a fresh process; setup page with the tier down | — |
| In-process bus; R9d / R18 become an order rule | **best** | removes the discovery race instead of emulating it | — |
| Messages built from IDL text at import | **best** | one source; r20 pins field types | N-7 |
| R1–R19 as differential properties against real rclpy | **best** | property-level, not interleavings; add logging and name resolution | F-16 |
| Reference = "the released server image … rosbridge 2.7.0" | **should change** | the amd64 image carries 2.4.2 (CONFIRMED) | F-5 |
| MJPEG and rosbridge inside the node's process; relayed by the station | **acceptable** | simple; GIL load is K3; the capture process serving MJPEG is the exit | — |
| Heartbeat on the node's executor (with spec B) | **acceptable** | honest proof; unbounded false-stop rate on stalled PCs | F-32 (soak bar) |
| Arm samples stamped by the arm link, `ClockMap` unchanged | **best** | proven mapping kept; one clock across processes is documented | — |
| `time.sleep` ticker + `timeBeginPeriod(1)` + throttling opt-out | **best available** | `time.sleep` is already high-resolution; both calls are per process; the stated alternative is the default | F-16 |
| Curated `--no-deps` hash lock | **acceptable** | right method; missing the VC++ runtime, the host lock, the real detector version | F-7 |
| One OpenCV provider (headless) | **should change** | no MSMF in the headless wheel (CONFIRMED at source) | F-2 |
| Capture process imports today's `camera_bridge`, one named edit | **acceptable** | right reuse; start order, lifetime, OpenCV version and the 2.41.2 probe API must be written in | F-2 |
| Local zone: per-user loopback port, one-time key → cookie, Host / Origin | **acceptable** | right shape for an app that must also serve an iPad; four hardening items | F-11 |
| Port derived from the SID, stored | **acceptable** | stable origin; predictable for a squatter; choose below 49152 | F-11 |
| Internal hops on `127.0.0.1:0` with a secret header on stdin | **acceptable** | fine with exclusive binds; the sidecar must join it | F-1 |
| Everything per account under `%LOCALAPPDATA%\EduBoticsStation`; `DataRoot` one path | **should change** | kit state belongs to the machine; a shared `DataRoot` shares the WebView profile | F-12 |
| Orderly end as a node operation only | **should change** | no path when the tier is dead; session end, sleep and a killed host unspecified | F-13 |
| Daten: portability helper at named sites | **best** method | — | — |
| Daten swap: quiesce + retry default | **should change** on Windows | generation directories + pointer file | F-19 |
| Token: `multiprocessing.connection` pull listener | **acceptable** | pushing over the existing parent→child channels is simpler | F-20 |
| Cross-robot: anonymous Hub read at reserve | **should change** | the row already knows at training start | F-21 |
| Code RPC over named pipes; TCP only through O11 | **best** | correct escalation; name the pipe namespace | F-26 |
| Broker child of the station; student job nested | **acceptable** | per-user ACLs and the installed-path self-test missing | F-26 |
| Inno script with its own AppId, directories, data root; no shared path with the WSL product | **best** | CONFIRMED no `usbipd --force`, so no leftover device binding either | — |
| Update = full installer re-run in place | **acceptable for the pilot** | hundreds of MB per update, no rollback; versioned directories fix both | F-28 |
| Firmware: one embedded image, allowlist generated from the owner-signed manifest, spec B's `fwcheck` | **best** | no key, no check of our own | F-29 (UI) |
| Old product detected by two registry keys and one file, no `wsl.exe` | **best** | three-answer rule; 32-bit view covered | — |
| Whole-file `git mv` at C7-06; lane snapshot as step 2's oracle | **best** | keeps spec B's AST readers and gives step 2 a regression oracle | — |
| `test_legacy_client_contract.py` at C7-06 | **should change** | too late, too narrow | F-9 |
| `dependsOn` as written | **should change** | C7-01's closure misses the host | F-4 |

### 4.3 The 44 work packages

| WP | Verdict | Open fix(es) |
|---|---|---|
| C4-0R rail fixture | best | — |
| C4-00 cloud-only mode | acceptable | F-9, F-10 |
| C4-01 lock + proof workflow | should change | F-7, F-8 |
| C4-01b proof on `main` | should change (land with C4-01) | F-8 |
| C4-02 removals | acceptable | F-17 |
| C4-03 IDL classes | best | — |
| C4-04 runtime + differential | best | F-16 |
| C4-05 robot tier boots | should change (the sidecar has no owner) | F-1 |
| C4-05b smokes on the native stack | best | — |
| C4-06 rosbridge subset + MJPEG | should change (contract) | F-5, F-6 |
| C4-07 station front | acceptable | F-1, F-11 |
| C4-08a `/api/system`, settings, supervisor | should change | F-3, F-12, F-13, F-2 (start order) |
| C4-08b RC-1 … RC-6 | acceptable | F-15 |
| C4-09 arm bridge | acceptable | F-3, F-18 |
| C4-10 capture | should change | F-2 |
| C4-11 tower-kit inventory | best | F-2 (T1–T3 text) |
| C4-12 host | should change | F-11, F-13, F-14 |
| C4-13, C5-10, C6-05, C7-11 docs | best | — |
| C5-01 V1 records | best | F-25 |
| C5-02 teleop state | should change | F-3, F-22 |
| C5-03 collision recovery | acceptable | F-24; not in C7-01's closure (F-4) |
| C5-04 orderly end | should change | F-13, F-23 |
| C5-05 Daten on Windows | should change | F-19 |
| C5-06 token in memory | should change | F-20 |
| C5-07 cross-robot refusal | should change | F-21 |
| C5-08 smokes on Windows | best | — |
| C5-09 V1 pictures | acceptable (tool absent, gated) | — |
| C6-01 Studio on the bridge | best | — |
| C6-02 code RPC pipes | acceptable | F-26 |
| C6-03 sandbox | acceptable (best available) | F-26 |
| C6-04 four conditions | best | F-26 (installed-path run) |
| C7-01 packaging | should change | F-4, F-7, F-26, F-27, F-31 |
| C7-02 update channel | should change | F-28, F-29 |
| C7-03 lan zone | should change | F-30 |
| C7-04 cloud-host build | acceptable | round 1 m8 (F-15) |
| C7-05 upload-first notice | best | — |
| C7-06 remove the WSL stack | acceptable | F-9, F-10 |
| C7-07 remove the OMX | best | — |
| C7-08 … C7-10 engine step 2 | best | — |

### 4.4 The named React changes

| RC | Verdict | Note |
|---|---|---|
| RC-1 station marker | acceptable | a failed marker fetch must not fall back to `localhost:8769` (F-15) |
| RC-2, RC-3 | best | — |
| RC-4 wording switch | should change | name the router and add the acceptance row (F-15) |
| RC-5 `rsControlBase(systemHost)` "nothing else" | should change | LeaderToggle's texts and overlay (F-22) |
| RC-6 SystemPage | acceptable | four missing edits, the scan key, the firmware card, the wrist-camera setter (F-15, F-25, F-29) |
| RC-7 update gate | should change | no gate on a lan session (F-30); firmware UI (F-29) |
| RC-8 close guard | best | — |
| RC-9 V1 pictures | acceptable | — |
| RC-10 cross-robot | acceptable | follows F-21 |
| RC-11 removals | acceptable | the MyModels banner; guard `navigator.clipboard` while there (F-15) |
| RC-12 cloud build | best | — |

---

## 5. The consolidated fix list for spec C (both rounds, deduplicated)

Ordered by when it must be in the spec: **Tier 0** before any Phase-4 package is coded, then by phase.
"Owner?" = an owner decision is needed first (ask-first item, or it amends one of his decisions).
Sources: C2-… = section 2; R1-… = round 1 (`REVIEW-C.md`).

### Tier 0 — before any code is written

| F | Sev. | From | Where | Exact change | Owner? | Proof it is fixed |
|---|---|---|---|---|---|---|
| F-1 | Blocker | C2-B1, R1-M2 | Appendix 4 B1–B3; C4-05 (or a new C4-05c); `files.may` += `PKG/daten/http_server.py` | The robot tier starts, respawns (2.0 s, back-off) and stops the Daten sidecar; `--host 127.0.0.1 --port 0`, READY line with the port, internal secret on stdin and `X-EduBotics-Internal` checked before the link token; the tier reports the port to the station; the three `HF_*` variables are in the environment the station hands down | no | `test_sidecar_lifecycle.py` (loopback bind, no header → refused, killed → back in 3 s, proxy 502 meanwhile); a test that no listener of the app binds a non-loopback address unless `LanMode = 1` |
| F-2 | Blocker | C2-B2, C2-M14 | §3.1 row S16; C4-10; C4-08a start order; Appendix 2 T1–T4; Appendix 4 B1, B4; C7-01 | (a) capture site = full `opencv-python`, pinned to the WSL GUI's version at the cut; engine site = headless; no process imports both; (b) `cv2` ImportError in the capture process → German System-page sentence naming the Media Feature Pack + IT-sheet line; (c) start order arm link → robot tier (READY carries `ingest_port`) → capture gets `(port, preamble)`; re-sent after a tier respawn; (d) the capture process lives for the whole app session and serves scan / preview / probe; the preview → probe → bridge hand-over rule is carried; (e) T3 / acceptance 4: the probe's returned reason is passed through unchanged (all reasons of `camera_bridge.py`), its `log` line goes to the Protokoll; T1 names `FIRST_FRAME_WAIT_S` | no | `getBackends()` contains `CAP_MSMF` in the capture site; one `cv2` per site; `test_station_lifecycle.py::test_capture_follows_a_respawned_robot_tier`; `test_system_scene_profile.py` parametrised over every probe reason; `SCHOOL-PC` row on the capture site's OpenCV |
| F-3 | Blocker | C2-B3 | C4-08a, C4-09, C5-01, C5-02; Appendix 4 B4 | Define `hardware_ready` (follower found, provisioned, compatible — no leader needed) and `arms_identified` for the station; no leader → activation = `home` only, `active`, teleop OFF; `/roboter-studio/status.has_leader` from the arm link; `leader-enable` 409 and START_RECORD refused with the missing-leader sentence | **yes** (activation sequence, Rule §2) | `test_teleop_gates.py::test_a_kit_without_a_leader_activates_to_home_and_runs_a_program`; `test_system_api_contract.py::test_hardware_ready_needs_no_leader` |
| F-4 | Major | C2-M2, R1-M3 | §4.2 index | C7-01 dependsOn += C4-12, C5-03, C5-04; C5-09 a named release condition; C7-06 states its relation to C7-03; RC-6's package list += C5-04 | no | a script over the index: every package is an ancestor of C7-01 or on a stated exclusion list |
| F-5 | Major | C2-M1, R1-M1, R1-m5 | Appendix 1 A5, A6; C4-06 | Correct "2.7.0": the amd64 reference is rosbridge 2.4.2 / web_video_server 2.1.1 (Pi: 2.7.0 / 3.1.0). Add recorded rows: 6 s call → failure at 5.0 s with the exact text, 1.0 s ready wait, NaN → `null`, > 1 000 000 characters, positional `args`, `char[]` base64, `compression`, both type spellings merged. Decide: reproduce the 5.0 s rule or list every service that exceeds it. No pool bound (or unbounded like the reference) | conductor (contract) — tell the owner that today's product fails calls over 5 s | new transcript rows from the amd64 image; `::test_a_ninth_slow_call_does_not_delay_a_stop` |
| F-6 | Major | R1-M8 | Appendix 4 B3; C4-06 `mjpeg.py` | `type=ros_compressed` serves `<topic>/compressed`; raw and percent-encoded topics accepted | no | a test with React's three URL shapes (Aufnahme tile, Studio overlay, Startseite hero) |
| F-7 | Major | C2-M4, R1-M4, R1-M5, R1-N-9 | C4-01, C4-12, C7-01 | Interpreter = python-build-standalone 3.13.x from C4-01 on (`python.pin` = source, version, sha256, patch policy), same isolation; VC++ runtime staged app-locally (hash-pinned list from a dependency walk); `requirements-host.win.lock` with C4-12 incl. the `proxy_tools` exception; `pupil-apriltags==1.0.4.post11` pinned and used by the Linux detector tests; a hashed test lock; `pynput` named in the curated lock | no | static test "every import of every staged PE resolves inside the stage or a named OS DLL"; `--selftest` on a clean image (`SCHOOL-PC`); `test_stack_lock.py` rows |
| F-8 | Major | R1 §4.1 | C4-01, C4-01b; Q-C8 | The Linux leg of the proof (server suite on the native lock + `native/tests`) runs on every PR from C4-01; the Windows leg on PRs touching `native/**` or the server package; timeouts and an expected cost per run are named | **yes** (CI edit) | `ci.yml` job present; `test_native_proof_copy.py` |
| F-9 | Major | C2-M12 | C4-00 (moved from C7-06) | `test_legacy_client_contract.py` lands with C4-00, recorded from the `v2.41.x` tag: request AND response shapes, one Cloud-Inferenz hello / infer / bye exchange, the 2.41.x page's Supabase columns ⊆ `request_role_allowlist.json` | no | red on a branch that renames a `/version` key or revokes a `LIVE_COLUMNS` grant |
| F-10 | Minor | C2-m2, C2-m3, R1-N-1, N-2 | C4-00, C4-01, C7-06 `files.may` | `.github/dependabot.yml`: `target-branch: release/2.41` for the WSL ecosystems, frozen directories off `main`'s list, `native/packaging` added, deleted directories removed at C7-06; the `GUI_VERSION` drift guard re-keyed; "five path globs" | CI config (inside Q-C1's scope? ask) | `test_ci_supply_chain_pins.py` rows; no WARNING at API boot with `VERSION = 3.0.0` |
| F-11 | Major | C2-M8, R1-M7, R1-N-3 | Appendix 4 B2; C4-07, C4-12 | Every listener: own socket with `SO_EXCLUSIVEADDRUSE`; the station reports its bound port after bind and the host navigates only to `http://127.0.0.1:<that port>`; `Host` exactly `127.0.0.1:<P>`; a stored port that cannot be bound → German line or refusal, never a silent move; ports below 49152; `/__session` answers `no-referrer` / `no-store`, `next` encoded; S12 gains "another account binds `0.0.0.0:P` and `[::]:P`" | no | `test_stable_port.py` (foreign socket holds the port); `test_host_session.py::test_the_host_navigates_only_to_the_reported_port` |
| F-12 | Major | C2-M9, R1-M6 | Appendix 4 B6; Appendix 2 T12; C4-08a, C4-12 | Kit state (arm check, camera roles, scene profile, wrist flag, `station_id`) machine-wide under `%ProgramData%\EduBoticsStation\kit\` in the per-machine channel; user state stays per account; `DataRoot` must contain a per-user part; the WebView profile never leaves `%LOCALAPPDATA%` | **yes** | `test_policy.py`; `test_station_lifecycle.py::test_a_second_account_sees_the_kit_s_arm_check` |
| F-13 | Major | C2-M10 (+ addendum) | C4-08a, C4-12, C5-04; Appendix 4 B4 | Specify five ends: dead / hung tier at stop (station's short-lived arm-link client: fall direction → tower question → `torque_off`); Windows session end (no glide, finalize what fits, the board's watchdog holds); a 60 s clock jump; the host killed (EOF chain + per-parent kill-on-close Job + pid/lock file); a second Windows account (`port_busy` sentence) | **yes** for the torque-off fallback (Rule §2) | `test_stop_flow.py::test_a_dead_tier_still_ends_with_torque_off_or_the_question`; `test_clock_jump.py`; `test_host_supervisor.py::test_killing_the_host_leaves_no_process_and_frees_the_port` |
| F-14 | Major | C2-M17, C2-m12, C2-m13, R1-m14 | C4-12 | Station → host control channel named (`port`, `close`, `update`); renderer must be `edgechromium` or the app refuses; `ALLOW_FILE_URLS = False`; downloads decided; external links only through a validated station endpoint; navigation lock + `ProcessFailed` behind one module; no `js_api`; one `fresh` nonce per app start; a data-root lock file beside the mutex; one `spawn_child()` helper (no console windows, defined std handles); §5 names the native-host exit ramp | no | `test_host_*.py` rows for each; a Windows test "no visible console window" |
| F-15 | Major (as a set) | R1-M9, R1-m6, m7, m8, m9, m10, N-5, N-6; C2-m10 | Appendix 4 B3, B5; C4-08b | RC-4 names `StartupGateRouter` + acceptance "tier down → no full-screen gate"; RC-6 += address card, `dialout`/`video` help, reset text, C5-04's 409 branch, the scan dialog and its body key; B4 += `/lan/qr.svg`, a `wrist_camera` setter, a `cloud_only` reader; a failed marker fetch on a loopback page retries instead of becoming the old Windows page; B3 serves every file under `{app}\web\`; RC-11 removes the MyModels banner and guards `navigator.clipboard` | no | the named vitest rows; `stationWording.test.jsx`; `test_system_api_contract.py` |
| F-16 | Minor | R1-m15, C2-m4, C2-m5, R1-N-4 | Appendix 1 A1, A3; C4-04 | Shim rules for logging (sink, severity filter, Protokoll vs English log) and relative-name resolution with a differential case; surface scan roots = server package + `edubotics_sources.py`; the timer alternative rewritten; `timeBeginPeriod(1)` + throttling opt-out per process; no `Event.wait(timeout)` as a pacing wait | no | `r22_name_resolution`; `test_runtime_surface.py` roots; a test that reads `GetProcessInformation(ProcessPowerThrottling)` back |
| F-17 | Minor | R1-m4 | C4-02 | The wire-inventory rule names its exceptions (`/collision_flag`, the relative `heartbeat`, config-made topics, SEVEN arm/camera-side names) | no | `test_wire_inventory.py` passes on the real tree |
| F-18 | Major | C2-M15 | C4-09 | Boot energise: the driver's retry rule (3 × 1 s for non-physical codes; `edge` / `wrongway` shown at once), the sentence's surface, activation refused until an energise succeeded; setpoints built BY NAME; a mismatching message ends the run | no (spec B §8.3 already says it) | `test_activation_bridge.py::test_a_refused_boot_energise_retries_three_times_and_is_shown`; `test_arm_bridge_rail.py::test_a_setpoint_is_built_by_name` |

### Phase 5

| F | Sev. | From | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| F-19 | Major | C2-M6, R1-m3 | §3.1 row S10; C5-05 | Windows default = generation directories + pointer file; S10 with real-time protection ON and a foreign open handle, ≥ 200 swaps, + `SCHOOL-PC`; retried errors, bound and sentence named; `DataRoot` must be local NTFS; named traps: `os.kill(pid, 0)`, `os.rename` onto an existing name | no | the Daten smoke with a second process holding one mp4 and one parquet; `test_platform_compat.py` rows |
| F-20 | Major | C2-M3, R1-m2 | C5-06 | Fence every hub entry point (`snapshot_download`, `hf_hub_download`, `upload_large_folder`, `upload_folder`, `create_repo`, `whoami`, `token=True`); the guard variable asserted in every process; LeRobot's four call sites proven unreachable; push delivery preferred | no | Daten smoke "sync a PRIVATE dataset with the memory slot" against a hub that refuses anonymous requests |
| F-21 | Major | C2-M11, R1-m12 | C5-07 | `/trainings/start` stores `dataset_robot_type` + joint names in `training_params`; publish stamps `edubotics_model_meta.json`; reserve answers from the row; Hub read only for pre-change rows, and "unknown" pre-change rows are refused on a V1 | merge = W2 deploy (`OWNER-MERGE-CLOUD`, already gated) | `test_inference_dataset_robot.py`: no HTTP call for a stamped row; an unreadable pre-change row refused on `v1_studio` |
| F-22 | Major | R1-M10 | Appendix 4 B5 (new RC row); C5-02 `files.mustNot` | `LeaderToggle.jsx` station wording: announces the sync glide, no Startseite toast, overlay keyed to the bridge's `busy` / teleop state; C5-02 may edit that file | no | `LeaderToggle.station.test.jsx` |
| F-23 | Minor | C2-m1, R1-m1 | C5-04; Appendix 2 T8, T22 | `REST_POSE` in the contract block, NOT in `CONTRACT_NAMES`; acceptance 3 = "`contract_hash()` unchanged"; no driver mirror | **yes** (he signs the value anyway) | `test_scene_fixture.py`: block sha256 changed, `contract_hash()` equal to today's |
| F-24 | Minor | C2-m6 | C5-03 | The recovery glide's refusal branch (sentence in the modal, hand-guide path) | no | one case in `test_board_collision_fsm.py` |
| F-25 | Minor | C2-m7, R1-m9 | C5-01; Appendix 4 B4 | Station's `camera_roles` row follows the `wrist_camera` setting; a maintenance route sets it | no | `test_system_api_contract.py` |

### Phase 6

| F | Sev. | From | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| F-26 | Major | C2-M13 | C6-02, C6-03, C6-04, C7-01 | Package-SID ACLs on the runtime directories in both channels; pipes in the container's named-object namespace with SDDL named; memory-limit mechanism named (`-Xmx` below the job limit); every `JOB_OBJECT_UILIMIT_*` with refusal tests or a written residual; "works" rows for `asyncio.run`, `socketpair`, `tempfile`, JVM temp / perf data; a broker self-test and `--selftest` run one Python and one Java program from the INSTALLED path; on failure text programs are refused on that PC, never a weaker sandbox; an LPAC variant in S5 | sandbox sign-off (already gated) | `test_sandbox_escape_matrix.py` new rows; both installers' self-test |

### Phase 7

| F | Sev. | From | Where | Exact change | Owner? | Proof |
|---|---|---|---|---|---|---|
| F-27 | Major | C2-M5, R1-m13, m16 | PLAN §2.2 note; C7-01; `SCHOOL-PC` | Smart App Control and AppLocker named as pilot preconditions; their state recorded per pilot PC; `--selftest` imports every compiled module; a policy block becomes one German sentence; the identity-validation lead time recorded | **yes** (awareness; it qualifies his "unsigned pilot") | `SCHOOL-PC` record; a selftest case with one unloadable `.pyd` |
| F-28 | Major | C2-M16, R1-M13 | C7-02; `native/KEYS.md` section | Manifest fields defined and all signed (incl. `min_version`, sizes, `issued_at`, `expires_at`); two embedded public keys + recovery procedure; `app-<version>\` directories with a pointer; Inno Setup's commercial licence recorded | **yes** (second key; licence) | `test_update_manifest.py`: expired manifest, unsigned `min_version`, backup-key manifest |
| F-29 | Major | R1-M11 | Appendix 4 B5; C7-02 | A named firmware-update surface (RC row: System-page card + German consent + progress, or a host-native dialog), local zone only | no | vitest / host test; C7-02 acceptance 5 |
| F-30 | Major | C2-M7, R1-M12, R1-m11 | Appendix 4 B2, B4; C7-03; RC-7; Q-C7 | Pairing secret in the QR / URL; maintenance, app update and firmware update local-zone only; a per-tab secret beside the cookie; firewall rule scoped (program, port, Domain + Private, local subnet) and removed at uninstall; exclusive bind; IT sheet: residuals, no client isolation, DHCP reservation | **yes** (amends "any role, no claim" and Q-C7) | `test_front_lan_zone.py` rows; `SCHOOL-LAN` check from another VLAN |
| F-31 | Minor | C2-m8, C2-m14 | C7-01, C7-03 | 64-bit install mode asserted; per-machine channel always `UpdateMode = managed`; uninstall removes rule and policy key | no | `test_packaging_shape.py` |
| F-32 | Minor / nit | C2-m9, m10, m11, n's; R1-N-6 … N-8 | various | Heartbeat soak bar on `SCHOOL-PC`; iPad checklist rows (clipboard, MJPEG after 30 min, ITP); T-WIN budget; T3's file name; the LeRobot 0.5.1 venv command; registry retention for `-opi:2.41.x` | owner sets the soak bar | the named checklist / runbook lines exist |

**Owner decisions this list needs, in one place:** F-3 (leaderless activation), F-8 (proof on `main`),
F-12 (kit state per machine), F-13 (torque-off fallback), F-23 (rest pose outside the hash), F-27 (SAC as a
pilot precondition), F-28 (backup key, Inno licence), F-30 (pairing secret; maintenance local only). F-5
needs a conductor decision and an information to the owner.

---

## 6. Coverage, and what could not be verified

### 6.1 Coverage (nothing skipped; depth stated honestly)

Depth: **R** = read in full; **C** = at least one load-bearing claim checked by me in the code or by a
command; **P** = checked against a primary source (mine or the sub-agent's, as labelled in the finding);
**—** = read, no finding.

| Part | Depth | Result |
|---|---|---|
| Main file §1 scope, §2 architecture | R, C | process cut sound; sidecar and capture ownership missing (F-1, F-2) |
| §3.1 bDependencies (22 rows) | R, P | S16 default refuted (F-2); S10 default should flip (F-19); S11 alternative is the default (F-16); `B-S11-XPROC` documented behaviour; the rest — |
| §3.2 R-1 … R-15 against SPEC-B §8.1–§8.11 | R, C | exact except the boot energise's retry and the setpoint mapping (F-18); leader "missing" has no consumer (F-3) |
| §4.1 test commands and gates, §4.2 index | R, C | closure computed (F-4); T-WIN budget (F-32) |
| §5 not-done list, §6 invariants, §7 ask-first, §9 rollback | R | F-9 (fence timing), F-28 (key recovery row) |
| §8 unprovable list, §10 code-truth corrections (24), §11 probes (32), §12 risks / seam / questions, §13 revisions | R, C | corrections 3, 4, 5, 8, 12, 16, 19, 20, 23, 24 re-checked and hold; P2, P8, P20, P26, P27, P31 re-observed |
| **Appendix 1** A1 (shim names, surface list, extension points) | R, C | list matches my scan; scan roots too narrow (F-16) |
| A2 reference numbers on real rclpy | R | not re-run (6.2) |
| A3 R1–R19, one row each | R, C (R13, R14, R16 against the launch files and `main()`) | sound; logging and name resolution absent (F-16) |
| A4 comparison rules | R | — |
| A5 rosbridge rows 1–14 + "also required" | R, P (upstream source at three tags; `dpkg-query` in two images) | F-5 |
| A6 reference image, A7 transcripts t01–t08 | R, C | version sentence wrong (F-5) |
| **Appendix 2** T1–T4 (split, capture, probe, ingest) | R, C (files at `2fe3c4c8`, `git show bc2096dc`) | stale against 2.41.2, start order (F-2) |
| T5–T7 (profile key, statement, studio camera) | R, C (ROS import lines of the reused files) | — |
| T8, T22 (contract, prints) | R, C (`contract_hash`, kit README) | F-23 |
| T9–T12 (arm model, guard, planner, calibration) | R, C (`plan_floor_checked_home_route`, allowance) | per-account `calib` (F-12) |
| T13–T17 (driver decisions, tower state, hint, stop question) | R, C (module-level functions exist; five call sites) | F-13 for the stop question's dead-tier case |
| T18–T23 | R | T18's Windows defect is stated correctly; — |
| **Appendix 3** C1 six rules, C2 architecture, C3 studio / recording / cloud, C4 unfenced, C5 rewrite plan | R, C (rows on activation, env forwarding, token, CORS) | F-20; the CORS row's "PLAUSIBLE" stays unproven (6.2) |
| **Appendix 4** B1 process tree | R, C | F-1, F-2, F-13, F-14 |
| B2 zones | R, P | F-11, F-30 |
| B3 paths | R, C (React URL builders) | F-6, F-15 |
| B4 `/api/system`, route by route (27 rows) | R, C (`agent.py` routes and `/status` keys; `SystemPage.js` consumers) | F-3, F-15, F-25, F-29, F-30 |
| B5 RC-1 … RC-12, one by one | R, C (grep of every `piMode` branch; the files round 1 named) | F-15, F-22, F-29, F-30 |
| B6 settings and policy | R | F-12, F-31 |
| **C4-0R** | R, C (`_trajectory_publisher`, driver names exist) | — |
| **C4-00** | R, C (`release.yml` step ids and job graph, `docker-publish.yml` trigger, W6, test names, WP-A8 text) | sound; F-9, F-10 |
| **C4-01**, **C4-01b** | R, P (PyPI JSON, python.org FTP, torch source) | F-7, F-8 |
| **C4-02** | R, C (imports, service names) | F-17 |
| **C4-03**, **C4-04**, **C4-05**, **C4-05b** | R, C (surface scan, launch files, sidecar start) | F-1, F-16 |
| **C4-06**, **C4-07**, **C4-08a**, **C4-08b** | R, C, P | F-5, F-6, F-11, F-3, F-12, F-13, F-15 |
| **C4-09** | R, C (`_end_inference`, `_sensor_alive_mono`, SPEC-B §8.3–§8.10) | F-3, F-18 |
| **C4-10**, **C4-11**, **C4-12**, C4-13 | R, C, P | F-2, F-14 |
| **C5-01** … **C5-04** | R, C (config YAML, `leader_appears_active`, planner, contract) | F-3, F-22, F-23, F-24, F-25, F-13 |
| **C5-05**, **C5-06**, **C5-07**, C5-08, C5-09, C5-10 | R, C, P | F-19, F-20, F-21 |
| **C6-01** … **C6-04**, C6-05 | R, P (`runner_limits.py` import) | F-26 |
| **C7-01** … **C7-05** | R, C, P | F-4, F-7, F-27, F-28, F-29, F-30, F-31 |
| **C7-06**, **C7-07** | R, C (path readers spot-checked: `_DOCKER`, `feetech_provision.py`) | F-9, F-10 |
| **C7-08** … **C7-11** | R | — |
| SPEC-B §8.1–§8.11; SPEC-A WP-A8, D-A3, D-A12 | R | seam exact apart from F-18; WP-A8 composes with C4-00 |
| Round 1 (`REVIEW-C.md`, 38 findings, 4 design sections) | R, C | section 3 |

### 6.2 Not verified, and the gate that will

| Not verified | Why | Gate |
|---|---|---|
| Anything on Windows: bind matrix and port squat (F-11), AppContainer ACLs / pipe namespace / loopback inside a container (F-26), MSMF on the full wheel and N editions (F-2), `msvcp140.dll` on a clean image (F-7), Smart App Control and AppLocker (F-27), directory rename under a scanner (F-19), timer resolution with a minimised window (F-16), console windows (F-14), sleep / session end (F-13) | macOS host; the facts are Microsoft's and the libraries' own documents and sources, read by the sub-agent (and by me where marked "fetched") | spec B's spikes S1–S5, S7, S10–S13, S16, S-J run WITH the additions of F-2, F-11, F-19, F-26; `SCHOOL-PC` |
| The Microsoft socket-security matrix, the AppContainer and Job documents, the SAC pages, MS-FSA, WebKit ITP, the pywebview 6.2.1 source | read by the sub-agent only; I re-fetched rosbridge (three tags), opencv-python `setup.py`, huggingface_hub `_headers.py`, torch `__init__.py`, python.org's FTP listing, the runner image's Defender script, PyPI JSON for `proxy_tools` and `pupil-apriltags` | a reviewer who doubts one row can re-fetch the URL in `research-agent-report.md` |
| The released 2.41.x server image | not pulled; I ran `dpkg-query` in the local 2.38.0 amd64 and 2.38.1 opi images, whose base pins are unchanged at `2fe3c4c8` | C4-04's first step (resolve the digest of the 2.41.x tag) |
| rclpy's reference numbers (Appendix 1 A2) and the 14 rosbridge rows | the architect's and round 1's logs; not re-run by me | `compat-differential` |
| The server suite, the smokes and LeRobot 0.5.1 on the native lock | no venv built; the working tree had to stay untouched while another session released 2.41.2 | C4-01, C4-05b |
| LeRobot 0.5.1's four own hub call sites (F-20) | sub-agent read the wheel; I verified the package's own call sites and the guard variable only | the Daten smoke of F-20 |
| Whether today's `/workflow/start` really crosses rosbridge's 5 s in the field | not measured | a rig run; F-5's decision |
| That the cloud's any-origin routes serve `http://127.0.0.1:<P>` | Appendix 3 marks it PLAUSIBLE; not exercised | C4-12's end-to-end login step |
| Spec B's client and firmware, the board, the rig, an iPad, a school LAN | none exists here | `B-…` gates, `RIG-V1-HAT`, `IPAD`, `SCHOOL-LAN` |
