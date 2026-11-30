import sys; sys.path.insert(0, 'scratch/fold-C')
from foldlib import Doc
d = Doc('SPEC-C-native-app.md')

# ---------- §10 ----------
d.rep("""    (`test_publish_gui_version.py`, case „no such release" — CONFIRMED by reading). So W6 cannot
    advertise a cloud-only tag even if it is started for one.
""",
"""    (`test_publish_gui_version.py`, case „no such release" — CONFIRMED by reading). So W6 cannot
    advertise a cloud-only tag even if it is started for one.

Found by the two reviews and re-checked for revision 4, or found while folding (each CONFIRMED by a
probe of §11 unless it says otherwise):

25. **My Appendix 1 said the shipped images carry rosbridge 2.7.0 and that rosbridge has no server-side
    call timeout.** Both wrong for the product this app replaces: the amd64 server image carries
    `rosbridge_server 2.4.2` and `web_video_server 2.1.1` (the Pi image 2.7.0 / 3.1.0), and 2.4.2 cuts
    every call at `default_call_service_timeout = 5.0` with „Timeout exceeded while waiting for
    service response" while the handler runs on (P37, P38). Today's product therefore reports a
    failure for any call longer than 5 s. The native subset has no time limit by the owner's decision
    R14, recorded as an INTENTIONAL difference.
26. **My C4-10 default could not capture a frame**: `opencv-python-headless` is built with
    `-DWITH_MSMF=OFF` (opencv-python's `setup.py`, fetched by the round-2 reviewer) and the repo says
    so itself — `gui/requirements.txt`: „The full opencv-python wheel is required (NOT -headless — we
    need the Windows capture backends)" (P36).
27. **"The sidecar, as today" was a listener on every interface**: `daten/http_server.py::make_server`
    defaults to `0.0.0.0:8095`, `main()` takes no argument, and the process is started, niced and
    respawned by the ROS launch file, which the native app does not have (P33).
28. **`SCENE_PROBE_REFUSED_DE` and every other probe sentence live in `camera_bridge.py`**, not in
    `gui_app.py` as Appendix 2 said, and since 2.41.2 the probe returns one of seven reasons, two of
    them formatted with a measured rate (P36): a byte-equal copy in the station was never possible.
29. **`docker-publish.yml`'s push trigger has five path globs**, not four: the workflow file itself is
    the fifth (P42).
30. **`contract_hash()` hashes `CONTRACT_NAMES`' values, not the block's text** — so a rest pose can
    stand in the block without moving the hash (owner R9), but two tests assert today that every
    assignment of the block IS a contract name and must be rewritten with it (P39).
31. **`autocal/store.py::read` checks schema, fixture id, contract hash, profile and image size, and
    no parameter.** The arm check's bounds run when it is solved, not when it is loaded (P41). That
    was enough while the file was one account's own; with kit state per PC (owner R8) it is why
    C4-11 adds `admit_arm_check`.
32. **Two listeners the native app reuses SET `SO_REUSEADDR`**: `daten/http_server.py::Server`
    (`allow_reuse_address = True`) and `camera_ingest_node.py` (`setsockopt(…, SO_REUSEADDR, 1)`)
    (P47). The reviews' "Python sets neither option on Windows" holds for defaults only; on Windows
    that option lets another process bind the same address and port.
33. **python.org's last 3.13 Windows binary is 3.13.17**: `ftp/python/3.13.18/` exists and holds no
    embeddable zip (P40). A URL-and-hash pin of that zip can never move again.
34. **`pupil-apriltags==1.0.4` (CI's and the server image's pin) has no cp313 Windows wheel;
    `1.0.4.post11` has** (cp313 for `win_amd64`, manylinux x86-64 and macOS arm64); `proxy_tools`, a
    pywebview dependency, exists only as an sdist (P35).
35. **React sends the BARE camera topic to `/video/stream`** (`ImageGridCell.js`, `CameraFeedOverlay.jsx`,
    `RobotHero.jsx::streamUrlFor`, the last percent-encoded) because web_video_server appends
    `/compressed` itself; B3's "the newest frame of that topic" would have served nothing (P34).
36. **`StartupGate.js` routes on `piMode`** (`StartupGateRouter`), so a station page would get the
    full-screen Windows gate with „Umgebung starten" behind it; **`LeaderToggle.jsx`** tells the
    student that the arm restarts and to activate on the Startseite; **`problems.js`** tells a kit
    without a leader to switch the hidden toggle on; **`MyModels.js`** calls
    `navigator.clipboard.writeText` unguarded (P48).
37. **`os.kill(pid, 0)`** (`daten/download_worker.py`) and **`os.rename` onto an existing name**
    (`daten/node_service.py`) do not do on Windows what they do on POSIX; `hub_sync.swap_in` is two
    directory renames (P45). The Windows meaning of signal 0 is PLAUSIBLE (Python's documentation).
38. **`main()` no longer lets every executor error out.** Since `c34c142e` (PR #70, merged after both
    reviews) `ros_shutdown.ended_by_shutdown` treats `ExternalShutdownException` or `RCLError` with
    the context down as the stop: real rclpy may RAISE from `spin()` on a shutdown. Appendix 1's R14
    said "`spin()` returns without an exception" for the reference side; corrected, and the shim
    serves the one new import (`rclpy.impl.implementation_singleton`) (P49).
39. **C7-01's `dependsOn` closure lacked the host**: computed from revision 3's index, C4-12, C4-08b,
    C5-03 and C5-04 were no ancestors of C7-01, and C4-09's acceptance read a fixture of C4-0R without
    depending on it (P46).
""")

# ---------- §11 ----------
d.rep("""| P32 | `git status --porcelain` before and after revision 3 | unchanged: the owner's six files |
""",
"""| P32 | `git status --porcelain` before and after revision 3 | unchanged: the owner's six files |
| P33 (rev. 4; this and the following under `scratch/fold-C/`) | `grep -n "def make_server\\|HTTP_PORT\\|def main\\|listening on" PKG/daten/http_server.py`; `sed -n 430,475p`; `grep -n -A14 daten SRV/launch/physical_ai_server_bringup.launch.py` | `def make_server(host='0.0.0.0', port=C.HTTP_PORT, …)`; `main()` calls `make_server()` without arguments and prints `listening on 0.0.0.0:8095`; the launch's `daten_sidecar = ExecuteProcess(cmd=[sys.executable, '-m', 'physical_ai_server.daten.http_server'], prefix='nice -n 10', respawn=True, respawn_delay=2.0, sigterm_timeout='3')`; `SetEnvironmentVariable('HF_HUB_DISABLE_TELEMETRY', '1')` first |
| P34 | `grep -rn "videoStreamBase\\|/stream?" MGR/src` (non-test); `sed` of `CameraFeedOverlay.jsx` 90–112 and `RobotHero.jsx::streamUrlFor` | three builders: `ImageGridCell.js` `…/stream?quality=…&type=ros_compressed&default_transport=compressed&topic=${topic}&t=${timestamp}` (raw, bare topic from `/image/get_available_list`, which strips `/compressed`); `CameraFeedOverlay.jsx` the same with `streamTopic` stripped of `/compressed` („Passing the already-/compressed-suffixed name makes it subscribe to the phantom `<topic>/compressed/compressed`"); `RobotHero.jsx` `…&topic=${encodeURIComponent(bare)}` without `t`; `videoStreamBase` returns `'/video'` |
| P35 | `probes/p03_wheels_cp313_win.py` (PyPI's JSON API) → `logs/p03_wheels_cp313_win.log` | usable on cp313 `win_amd64`: `opencv_python-5.0.0.93-cp37-abi3-win_amd64.whl`, `opencv_python_headless-4.13.0.92-cp37-abi3-win_amd64.whl`, `numpy` 2.2.6 and 2.4.6, `pupil_apriltags-1.0.4.post11-cp313-cp313-win_amd64.whl` (and a manylinux cp313 wheel), `pywebview-6.2.1`, `pythonnet-3.2.1` (tag `cp311…cp315`), `clr_loader`, `cffi-2.1.1`, `bottle`, `torch-2.7.0-cp313`, `av-15.1.0`, `pyarrow-25.0.0`, `aiohttp-3.14.1`, `cryptography-49.0.0` (abi3), `segno` (pure). **NONE**: `pupil-apriltags==1.0.4` (sdist only), `proxy-tools==0.1.0` (sdist only). The WSL GUI's pins read from `RAS/gui/requirements.lock`: `opencv-python==5.0.0.93`, `numpy==2.4.6`, `pywebview==6.2.1`, `pythonnet==3.2.1`, `proxy-tools==0.1.0` |
| P36 | `git show bc2096dc`; `grep -n "^SCENE_\\|^PROBE_\\|^def probe_scene_camera\\|FIRST_FRAME" gui/app/camera_bridge.py scene_split.py`; `sed -n 819,925p camera_bridge.py`; `cmp` of the two `scene_split.py`; `grep -n "opencv" gui/requirements.txt` | `probe_scene_camera(index, clock, log, sleep) -> str`; returns `''`, `SCENE_PROBE_SELFTEST_DE`, `SCENE_OPEN_FAILED_DE` + `_NOT_ACTIVATED_DE`, `SCENE_PROBE_NO_FRAMES_DE`, `SCENE_PROBE_BROKEN_DE`, `SCENE_PROBE_REFUSED_DE`, `SCENE_PROBE_TOO_SLOW_DE.format(rate=…)`, `SCENE_PROBE_UNCOMPRESSED_DE.format(rate=…)`; `PROBE_OPEN_ATTEMPTS = 3`, `PROBE_OPEN_RETRY_S = 1.0`; `FIRST_FRAME_WAIT_S = 10.0`; the twins are byte-identical; `gui_app.py::_on_tower_camera_toggled` stops the previews, probes, restarts them and uses `SCENE_PROBE_FAILED_DE` when the probe raises; „The full opencv-python wheel is required (NOT -headless — we need the Windows capture backends)" |
| P37 | `docker run --rm --platform=linux/amd64 --entrypoint=dpkg-query ghcr.io/svendanilborodun/physical-ai-server:2.38.0 -W ros-jazzy-rosbridge-server ros-jazzy-rosbridge-library ros-jazzy-web-video-server`; the same in `physical-ai-server-opi:2.41.2`; `grep amd64-0.8.2 build-images.sh` → `logs/p05_rosbridge_versions.log` | amd64 2.38.0: rosbridge-server and -library `2.4.2-1noble…`, web-video-server `2.1.1`; opi 2.41.2 (the released image): `2.7.0`, `3.1.0`; `PAS_BASE_IMAGE="robotis/physical-ai-server:amd64-0.8.2"` unchanged. The amd64 2.41.x image was not pulled |
| P38 | `grep` in that amd64 image's `rosbridge_server` and `rosbridge_library` sources → `logs/p06_rosbridge_242_source.log` | `default_call_service_timeout: float = 5.0`; `"call_service", lambda msg: Thread(target=self.call_service, args=(msg,)).start()`; `timeout: float = message.get("timeout", self.default_call_service_timeout)`; `server_ready_timeout: float = 1.0`; `"Timeout exceeded while waiting for service response"`; `f"Service {service_name} does not exist"`; `if math.isnan(inst) or math.isinf(inst):`; `max_message_size: int = 1000000` |
| P39 | `probes/p01_rest_pose_outside_hash.py` (the real `scene_fixture.py` source, a variant built in memory that assigns `REST_POSE` as the block's last statement) → `logs/p01_rest_pose_outside_hash.log` | block sha256 `9ea025fa…` → `8be0a6f8…`; `contract_hash()` `0087eb45f8e7…` in both (equal: True; it is also `test_scene_fixture.py`'s pinned `CONTRACT_HASH`); today's predicate `tuple(assigned) == CONTRACT_NAMES` is False for the variant, `== CONTRACT_NAMES + ('REST_POSE',)` is True; `REST_POSE` is not in `contract_values()`; `tools/export_scene_fixture.py` renders `sf.contract_values()` |
| P40 | `curl` of `python.org/ftp/python/3.13.{16,17,18,19}/` and each `python-<v>-embed-amd64.zip` → `logs/p04_python_org_and_apriltags.log` | 3.13.16 and 3.13.17: directory 200, embed zip 200 (3.13.17 has a `.sigstore` bundle); 3.13.18: directory 200, embed zip **404**; 3.13.19: no directory |
| P41 | `sed -n 120,200p PKG/workflow/autocal/store.py`; `grep -n "^[A-Z_]* = " arm_check.py` | `ArmCheckStore.read` returns `none` for a missing key or version, `contract_changed` for another `fixture_id`, `contract_hash`, `profile_id` or `image_size`, else `ok` — no parameter is examined; the bounds are module constants of `arm_check.py` (`OFFSET_MAX_RAD = math.radians(3.0)`, `TILT_MAX_RAD = math.radians(1.5)`, `MOUNT_MAX_M = 0.005`, `MOUNT_MAX_RAD`, `DROOP_ENVELOPE_MAX_RAD = 0.10`) |
| P42 | `sed -n '/^on:/,/workflow_call/p' .github/workflows/docker-publish.yml`; `grep -n "directory\\|directories" -A9 .github/dependabot.yml`; `sed -n 200,255p cloud_training_api/app/main.py`; `grep -n VERSION cloud_training_api/Dockerfile` | five path globs (`robotis_ai_setup/docker/**`, `open_manipulator/**`, `physical_ai_tools/**`, `tools/**`, `.github/workflows/docker-publish.yml`); Dependabot: pip `/robotis_ai_setup/cloud_training_api`, `/gui`, `/pi_agent`; docker eight directories, six of them WSL-only; no `target-branch` anywhere; the drift guard warns when `GUI_VERSION` differs from the in-tree `VERSION`, which the image carries (`COPY VERSION ./VERSION`) |
| P43 | `probes/p07_arm_side_names.py` (string literals of the arm-container files ∩ React's non-test source) + a grep for the camera topics | five literals — `/edubotics/activate`, `/edubotics/activation_state`, `/edubotics/scene_camera_profile`, `/edubotics/tower_state`, `/joint_states` — and the two camera topics React names, `/scene/image_raw/compressed` and `/gripper/image_raw/compressed`: seven |
| P44 | `grep -rn "snapshot_download(\\|hf_hub_download(\\|upload_large_folder(\\|upload_folder(\\|create_repo(\\|whoami(\\|token=True\\|HfApi(" PKG`, counted per file | 13 call sites in `data_processing/data_manager.py`, 5 in `hub_sync.py`, 2 in `daten/hub_reads.py`, 1 in `daten/download_worker.py` |
| P45 | `grep -n "os.kill(\\|os.rename(" PKG/daten/*.py`; `grep -n -A40 "def swap_in" hub_sync.py` | `download_worker.py:90: os.kill(pid, 0)`; `node_service.py:915: os.rename(path, trash)`; `swap_in`: `target.rename(bak)` then `Path(tmp).rename(target)` |
| P46 | `probes/p02_index_closure.py` over §4.2 and the two work-package appendices, before and after the fold → `logs/p02_index_closure_{before,after}_fold.log` | before: 44 packages, C7-01 had 23 ancestors, and C4-08b, C4-0R, C4-12, C5-03, C5-04 were not among them — „F-4 RULE VIOLATED". After: 44 packages, 29 ancestors of C7-01, the 14 others exactly the stated exclusion list, no unknown id, no cycle, index and appendices state the same `dependsOn` — „F-4 RULE HOLDS" |
| P47 | `grep -n "allow_reuse_address\\|SO_REUSEADDR" PKG/daten/http_server.py RAS/docker/open_manipulator/camera_ingest_node.py`; `python3 -c "import http.server, socketserver, inspect; …server_bind"` | `http_server.py:408: allow_reuse_address = True`; `camera_ingest_node.py:182: srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)`; `socketserver.TCPServer.server_bind` sets `SO_REUSEADDR` whenever `allow_reuse_address` is true |
| P48 | greps and reads of `StartupGate.js`, `LeaderToggle.jsx`, `MyModels.js`, `SystemPage.js`, `piMode.js`, `PiUpdateGate.jsx`, `useAgentUpdate.js`, `piAuth.js`, `Record/model/problems.js`, `recordCopy.js`, `useRsBridgeStatus.js`, `CollisionModal.js`, `roslib`'s `Service.js` / `Topic.js`, `useRosServiceCaller.js` | `StartupGateRouter`: `if (piMode) return <PiStartupGate>…; return <StartupGateImpl>…` (lines 61–70; „prüfe ob Docker Desktop läuft" line 309); `LeaderToggle.jsx` 247 („Aktiviere den Roboter auf der Startseite, bevor du ihn bewegst."), 417–418 („der Arm startet neu und die Kamera verbindet sich neu"), „sichere, aufrechte Grundstellung"; `MyModels.js` 195 `navigator.clipboard.writeText(job.model_name)`, 367 the banner; `SystemPage.js` 384 `body: force ? { force: true } : {}`, 706, 908, 1252, 519–520, the pill „Beide Arme erkannt" keyed on `hardwareReady`; `fetchPiMarker` „a non-2xx, a timeout or a network error resolves to false"; `RS_LOCAL_BASE = 'http://localhost:8769'`; `PiUpdateGate` arms on `piMode`; `piAuth.js` 528–541 shows an agent's own `message` for a code it does not know; `stalledSourceProblem` answers `leaderOff` for `followerOnly`; `useRsBridgeStatus` exposes `hasLeader`; the collision modal shows a refused call's `message` as its hint and offers „Trotzdem fortsetzen (Notentriegelung)" after two failed attempts; roslib 1.4.1's `Service.js` has no `timeout`, its `Topic.js` defaults `compression` to `'none'`; React's call timer is 10 000 ms |
| P49 | `git log --oneline -6`; `git show 75f544d5 --stat`; `cat PKG/ros_shutdown.py` | `c34c142e Merge pull request #70: the executor's shutdown race is the stop, not a crash` on `main`; `ros_shutdown.shutdown_error_types()` imports `rclpy.executors.ExternalShutdownException` and `rclpy.impl.implementation_singleton.rclpy_implementation` inside `try` and returns `(ExternalShutdownException, rclpy_implementation.RCLError)`; `main()`, `_sensor_loop`, `StudioCamera._spin_loop` and `record_fsm_smoke.py`'s child call `ended_by_shutdown(error, rclpy.ok)` |
| P50 | `git status --porcelain`, `git rev-parse HEAD`, `git branch --show-current` during revision 4 | start (2026-11-28): `75f544d5` on `fix/sigint-spin-race`, one commit past `main`; from 2026-11-29: `c34c142e` on `main`. Modified by me: the seven SPEC-C files only; by others: `PLAN.md`, `SPEC-DECISIONS.md` |
""")
d.rep("""Not probed (stated so nobody assumes it): the released 2.41.0 server image; anything on Windows —""",
"""Not probed (stated so nobody assumes it): the released amd64 2.41.x server image (P37 ran in 2.38.0
of the same base pin and in the released opi 2.41.2 image); every Windows fact the review fold rests
on (§8's row; the reviewers' agents read the primary sources, `scratch/review-C2/research-agent-report.md`);
LeRobot 0.5.1's own hub call sites; python-build-standalone's asset list for 3.13.x; anything on Windows —""")
d.save()
