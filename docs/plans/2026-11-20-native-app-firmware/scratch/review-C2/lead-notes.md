# Lead reviewer working notes (pass 1, before REVIEW-C.md was opened) — raw

Verified by me so far (command or file::symbol):
- rosbridge 2.7.0/2.7.1 `default_call_service_timeout` 5.0 s, thread per call (raw GitHub: rosbridge_websocket.py L101, call_service.py L92, services.py L191-194); repo launches rosbridge with NO parameters (physical_ai_server_bringup.launch.py). Spec A5 "no server-side call timeout" REFUTED.
- Daten sidecar: started by the LAUNCH file (ExecuteProcess, `nice -n 10`, respawn 2 s, sigterm 3 s), binds 0.0.0.0:8095 (`daten/http_server.py::make_server(host='0.0.0.0', port=C.HTTP_PORT)`). No spec C package starts it, rebinds it, or adds the internal header.
- opencv-python-headless built with -DWITH_MSMF=OFF (opencv-python setup.py L149-156); GUI lock has opencv-python==5.0.0.93, numpy 2.4.6, pywebview 6.2.1, pythonnet 3.2.1, proxy-tools 0.1.0 (sdist only, PyPI).
- python.org 3.13.18 = source only; 3.13.17 embed zip exists.
- pupil-apriltags: cp313 win wheel only 1.0.4.post11.
- huggingface_hub 1.23.0: HF_HUB_DISABLE_IMPLICIT_TOKEN => token=None sends none. PKG module-level hub calls: hub_sync.py snapshot_download x2, data_manager.py snapshot_download + upload_large_folder + many HfApi().
- contract_hash() hashes CONTRACT_NAMES values (not the block text). REST_POSE need not join CONTRACT_NAMES.
- home_planner allowance = -FLOOR_TOL_M (box model may dip 20 mm): a low rest pose is plannable.
- React: no client publish/advertise/rosapi; URLs same-origin (`localRosbridgeUrl` uses location.host; `videoStreamBase` = '/video').
- agent.py route list equals Appendix 4 B4's.
- 2.41.2 (bc2096dc): probe_scene_camera(index, clock, log, sleep) -> '' or a German reason (7 sentences in camera_bridge.py), FIRST_FRAME_WAIT_S in both scene_split twins, open_scene_capture may fall back to decoded frames (non-MJPG camera).
Open to verify: CI/release (release.yml ids, W6, dependabot), cloud (pi tickets, CORS, preflight info.json), communicator leader, GUI factory reset, usbipd --force, MyModels clipboard.
