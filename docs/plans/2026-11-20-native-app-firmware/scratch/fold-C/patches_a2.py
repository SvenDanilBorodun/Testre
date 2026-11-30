import pathlib
p = pathlib.Path('SPEC-C-appendix-tower-kit.md')
t = p.read_text(encoding='utf-8')
def rep(old, new, count=1):
    global t
    assert t.count(old) == count, (t.count(old), old[:80])
    t = t.replace(old, new)

rep("""# SPEC C — Appendix 2: the 2.41.0 tower kit, piece by piece, in the native app

Belongs to `SPEC-C-native-app.md` (hard requirement: every piece of `VERIFICATION.md` §6 C1 is carried
over with its tests). Every symbol below was located in the tree on 2026-11-25 (`grep`, CONFIRMED that
it exists where stated).""",
"""# SPEC C — Appendix 2: the tower kit (release 2.41.0, as amended by 2.41.1 and 2.41.2), piece by piece, in the native app

Belongs to `SPEC-C-native-app.md` (hard requirement: every piece of `VERIFICATION.md` §6 C1 is carried
over with its tests). Every symbol below was located in the tree on 2026-11-25 (`grep`, CONFIRMED that
it exists where stated); rows T1–T4, T8, T12, T17 and T22 were re-read on 2026-11-28 against release
2.41.2 (`git show bc2096dc`; main file §11 P36).

**Revision 4 (2026-11-28, review fold; main file §14).** T1–T4 follow release 2.41.2 and the capture
process's new life (F-2): the capture site's OpenCV is the full wheel, the probe's returned reason is
passed through unchanged, the ingest port is reported. T5 and T12 store in the kit state (F-12, R8).
T8 and T22: the rest pose stays outside `contract_hash()` (F-23, R9), so no sheet is reprinted. T17
gains the dead-tier end (F-13, R7).""")

rep("""| C4-10 | `tests/test_scene_split.py` (80 tests; **CONFIRMED green on OpenCV 4.13.0 / numpy 2.4.6 on this host**; on Windows with `opencv-python-headless`: gate S16), `tests/test_scene_split_twin_lockstep.py` (until C7-06 retires the twin), `tests/test_scene_profile_value_table.py` (gains the native settings reader) |""",
"""| C4-10 | `tests/test_scene_split.py` (80 tests; **CONFIRMED green on OpenCV 4.13.0 / numpy 2.4.6 on this host**; in the product it runs in the capture site, on the WSL GUI's own pair `opencv-python==5.0.0.93` / `numpy==2.4.6`, and C4-10 runs the file there — its goldens were pinned on that OpenCV line), `tests/test_scene_split_twin_lockstep.py` (until C7-06 retires the twin; it also holds 2.41.2's `FIRST_FRAME_WAIT_S` (10 s) equal in both twins — the files are byte-identical today, CONFIRMED by `cmp`), `tests/test_scene_profile_value_table.py` (gains the native kit-state reader) |""")

rep("""| T2 | Windows capture: `camera_bridge.py::_SceneCaptureWorker`, `_HelloSenderWorker`, `_CaptureWorker`, `_SenderWorker`, `crop_to_target_aspect`, `CameraBridge`; `win_camera.py::open_scene_capture`, `SCENE_OPEN_PARAMS`, `list_windows_cameras`, `camera_privacy_blocked` | S | `native/capture/edubotics_capture/main.py` builds a `CameraBridge` pointed at the robot tier's ingest port. One named edit: `camera_bridge._ConnectMixin._connect` sends the module constant `CONNECT_PREAMBLE` (default `b''`, so the old GUI is byte-identical) after connecting | C4-10 |""",
"""| T2 | Windows capture: `camera_bridge.py::_SceneCaptureWorker`, `_HelloSenderWorker`, `_CaptureWorker`, `_SenderWorker`, `crop_to_target_aspect`, `CameraBridge`; `win_camera.py::open_scene_capture` (since 2.41.2 it reads the negotiated format back and falls back to DECODED frames for a camera Windows runs as YUY2 / NV12 — carried as it is; `CaptureVerifier`'s state keys already cover it), `SCENE_OPEN_PARAMS`, `list_windows_cameras`, `camera_privacy_blocked` | S | `native/capture/edubotics_capture/` lives for the whole app session (Appendix 4 B1.2); on `bridge_start {ingest_port, preamble, …}` it builds a `CameraBridge(host='127.0.0.1', port=ingest_port)` and builds a NEW one after every robot-tier respawn (`CameraBridge` fixes host and port at construction, CONFIRMED). One named edit: `camera_bridge._ConnectMixin._connect` sends the module constant `CONNECT_PREAMBLE` (default `b''`, so the old GUI is byte-identical) after connecting — unaffected by 2.41.2 | C4-10 |""")

rep("""| T3 | The scene-camera probe `camera_bridge.probe_scene_camera` (20 checked frames of MJPEG 1920 × 1080) and `SCENE_PROBE_REFUSED_DE` (`gui_app.py`) | S | `POST /api/system/scene-camera-profile` (`edubotics_station/system_api.py::handle_set_scene_camera_profile`) asks the capture process to run the probe before it stores `tower_v1`; the German sentence moves to `edubotics_station/texts_de.py` byte-equal | C4-10 | `tests/test_gui_scene_camera_profile.py` (old GUI, until C7-06); new `native/tests/test_system_scene_profile.py::test_ticking_runs_the_probe_and_refuses_in_german` + a byte-equality lockstep on the sentence while both exist |""",
"""| T3 | The scene-camera probe as release 2.41.2 made it (CONFIRMED, `camera_bridge.py`; every sentence below lives in that file — revision 3's „(`gui_app.py`)" was wrong): `probe_scene_camera(index, clock, log, sleep) -> str` runs the split's self-test, opens the camera as the tower worker does (`PROBE_OPEN_ATTEMPTS` 3 × `PROBE_OPEN_RETRY_S` 1.0 s, „the previews have just released the device"), reads until the verifier decides and returns `''` or ONE German reason: `SCENE_PROBE_SELFTEST_DE`, `SCENE_OPEN_FAILED_DE` + `_NOT_ACTIVATED_DE`, `SCENE_PROBE_NO_FRAMES_DE`, `SCENE_PROBE_BROKEN_DE`, `SCENE_PROBE_REFUSED_DE`, and the two that carry a measured rate, `SCENE_PROBE_TOO_SLOW_DE.format(rate=…)` and `SCENE_PROBE_UNCOMPRESSED_DE.format(rate=…)`; it hands ONE German Protokoll line (`SCENE_PROBE_REPORT_DE`) to `log`. The caller's own `SCENE_PROBE_FAILED_DE` covers a probe that raises | S | `POST /api/system/scene-camera-profile` (`edubotics_station/system_api.py::handle_set_scene_camera_profile`) asks the capture process — which stops its previews first and restarts them afterwards — to run the probe before it stores `tower_v1`. **The station passes the returned reason through UNCHANGED as `message` and puts the `log` line into the Protokoll ring; it holds no copy of any of these sentences** (two of them are formatted with a number, so a byte-equal copy could never be held equal; the capture process imports `camera_bridge` anyway) | C4-10 | `tests/test_gui_scene_camera_profile.py` (old GUI, until C7-06); new `native/tests/test_system_scene_profile.py::test_every_probe_reason_reaches_the_page_unchanged` — parametrised over every reason above (the two formatted ones with and without a rate) and over a probe that raises; a refusal stores `legacy`; the Protokoll ring holds the report line; an AST check that `native/engine/edubotics_station` contains no string that starts „Diese Kamera liefert" or „Die Kamera liefert" |""")

rep("""| S | `native/engine/edubotics_robot/capture_ingest.py::NativeCameraIngest(CameraIngestNode)` overrides only `_serve_forever` (bind `127.0.0.1:0`, report the port) and `_client_handler` (require the preamble); it runs as a node on the runtime | C4-10 |""",
"""| S | `native/engine/edubotics_robot/capture_ingest.py::NativeCameraIngest(CameraIngestNode)` overrides only `_serve_forever` (bind `127.0.0.1:0` exclusively, Appendix 4 B2; the port goes into the robot tier's `ready` event as `ingest_port`, and the station hands it to the capture process with the preamble) and `_client_handler` (require the preamble); it runs as a node on the runtime | C4-10 |""")

rep("""| U | the station stores `scene_camera_profile` in `settings.json` (default `legacy`) and passes it to the robot tier and the capture process as the SAME environment variable, so every reader keeps reading the table it reads today | C4-08a | `tests/test_scene_profile_value_table.py` + new row for `edubotics_station/settings.py::scene_camera_profile_of` |""",
"""| U | the station stores `scene_camera_profile` in the KIT state (`kit.json`, default `legacy`; Appendix 4 B6 — per PC in the per-machine install, owner R8) and passes it to the robot tier and the capture process as the SAME environment variable, so every reader keeps reading the table it reads today | C4-08a | `tests/test_scene_profile_value_table.py` + new row for `edubotics_station/kit_state.py::scene_camera_profile_of` |""")

rep("""| U | unchanged. **C5-04 adds the rest pose to the contract block** (owner decision PLAN §2.4) — that changes `contract_hash()` once, see C5-04 | C4-05, C5-04 | `test/test_scene_fixture.py`, `tests/test_scene_fixture_lockstep.py`, `sceneFixture.cases.json` consumers |""",
"""| U | unchanged. **C5-04 adds the rest pose to the contract BLOCK and keeps it out of `CONTRACT_NAMES`** (owner R9): the block's text pin changes once, `contract_hash()` does NOT (CONFIRMED by running it, P39: block sha256 `9ea025fa…` → another value, `contract_hash()` `0087eb45…` unchanged), so every stored arm check stays valid, `sceneFixture.json` is not re-exported (`export_scene_fixture.py` renders `contract_values()`, i.e. `CONTRACT_NAMES` only) and the driver mirror gets nothing (no native path reads a rest pose there) | C4-05, C5-04 | `test/test_scene_fixture.py` (two of its tests are rewritten in C5-04, see there), `tests/test_scene_fixture_lockstep.py`, `sceneFixture.cases.json` consumers |""")

rep("""| U | unchanged. `EDUBOTICS_CALIB_DIR` is set by the station to `<data root>\\calib` (`store._atomic_write_json` already guards its directory fsync with `except OSError`, CONFIRMED) | C4-05, C4-11 |""",
"""| U | unchanged. `EDUBOTICS_CALIB_DIR` is set by the station to `<kit root>\\calib` (Appendix 4 B6: one arm check per PC in the per-machine install, owner R8; `store._atomic_write_json` already guards its directory fsync with `except OSError`, CONFIRMED). Before the node starts, `edubotics_robot/kit_state.py::admit_arm_check()` re-applies the arm check's own parameter bounds to the stored file and moves a failing one aside (Appendix 4 B6; `store.read` itself checks no parameter, CONFIRMED P41) | C4-05, C4-08a (the kit root), C4-11 |""")

rep("""| S | the System page's existing dialog (the page is the native setup UI); the station answers `GET /api/system/status` with the running tier and serves the verdict the page reads over rosbridge. The window's close button asks through `StationCloseGuard` (C4-12). **From C5-04 on the question is asked only when the rest-pose glide is refused** (owner decision PLAN §2.4) | C4-11, C4-12, C5-04 |""",
"""| S | the System page's existing dialog (the page is the native setup UI); the station answers `GET /api/system/status` with the running tier and serves the verdict the page reads over rosbridge. The window's close button asks through `StationCloseGuard` (C4-12). **From C5-04 on the question is asked only when the rest-pose glide is refused** (owner decision PLAN §2.4) **or when the robot tier is dead or hung** (owner R7): then nobody publishes `/edubotics/tower_state`, so the STATION computes the fall direction itself with the same function, `feetech_geometry.limp_fall_direction`, from one sample of its own short-lived arm-link client, and answers it in the 409 (`tier_dead`, Appendix 4 B1.4) | C4-09 (the short-lived client), C4-11, C4-12, C5-04 |""")

rep("""| U | unchanged; C5-04's contract change re-runs `export_scene_fixture.py` and re-prints the hash line on every sheet | C5-04 | `tests/test_scene_mat_generator.py` |""",
"""| U | unchanged, and **nothing is reprinted**: the sheets print `contract_hash()[:8]` (`generate_scene_mat.py::_hash8`, `generate_calibration_target.py::_hash8`), which C5-04 leaves as it is (owner R9); the mats come from a print shop | — | `tests/test_scene_mat_generator.py`; C5-04's acceptance „`contract_hash()` unchanged" |""")

rep("""**Revision 2 (2026-11-25).** No row changes. Two facts around the table did: the arm check is NOT
carried over from the WSL product (owner Q-C3: no import) — every kit runs it once more in the native
app (T12 is unchanged code; the stored `arm_check.json` simply starts absent); and at C7-06""",
"""**Revision 2 (2026-11-25).** No row changes. Two facts around the table did: the arm check is NOT
carried over from the WSL product (owner Q-C3: no import) — every kit runs it once more in the native
app (T12 is unchanged code; the stored `arm_check.json` simply starts absent; since revision 4 that is
once per PC in the per-machine install, not once per Windows account); and at C7-06""")

rep("""  `camera_roles` gain `gripper` only behind the station setting `wrist_camera = false` (default).""",
"""  `camera_roles` gain `gripper` only behind the kit setting `wrist_camera = false` (default). The
  setting has a setter (`POST /api/system/wrist-camera`, the PC's own window only) and the station's
  `robot_profiles[].camera_roles` row follows it (F-25), so the System page never offers a role the
  robot tier will not subscribe.""")
p.write_text(t, encoding='utf-8')
print('ok')
