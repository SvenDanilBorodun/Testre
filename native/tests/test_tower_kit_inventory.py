# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Nothing of the camera tower's kit is missing in the native app (spec C, C4-11; Appendix 2, rows T1 to T25).

``ROWS`` says of every row of the appendix what must be so, as facts: ``(kind, what, value)``. The facts come from the running
app and from the files themselves, never from a search for a name in a source:

* ``topic``, ``says``, ``answers``, ``ran``, ``has``, ``is``, ``streams``: one lesson of the real robot tier with a whole kit
  before its camera (``tools/kit_tier.py``): what is on its bus and how, what a page hears and is answered, which functions
  of which file RAN in the tier's process, and for those a lesson does not come by, that the tier has them, and from where;
* ``pictures``, ``station``, ``start``, ``capture``: the station with the product's capture process and a tower at a
  simulated PC: what reaches the ingest, what the page is told, what a start is given;
* ``page``: the component is reached from the page's entry; ``tests``: a test file is there, has tests, and for one of the
  page reaches the piece it is named for;
* ``printed``: which contract a print file says it was made for, read out of the PDF; ``file``: it is there and whole;
* ``carried``: what the native app must not have; ``later``: what a later package brings, so not there yet: the day it is,
  this turns red and the row says „live“.

``test_a_fault_turns_exactly_its_row_red`` takes each fact away. ``test_no_tower_piece_is_unlisted`` finds what no row names:
files, names on the wire, names of the arm's driver, and what a piece of the kit imports."""

from __future__ import annotations

import ast
import functools
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
import zlib

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent / "tools"), str(Path(__file__).resolve().parent)]
import capture_rig  # noqa: E402
import kit_tier  # noqa: E402
import product_path  # noqa: E402
import real_tier  # noqa: E402
import edubotics_sources  # noqa: E402
import reference_paths  # noqa: E402
from edubotics_proc import internal_zone, kit_calib  # noqa: E402
from edubotics_station import ports, texts_de as station_texts  # noqa: E402
from physical_ai_server.workflow import scene_fixture  # noqa: E402
from physical_ai_server.workflow.autocal import store, texts_de  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402
from test_system_api_contract import MAX, Station  # noqa: E402
from test_tower_kit_e2e import PROGRAM, runs  # noqa: E402

pytestmark = pytest.mark.stack
REPO = Path(__file__).resolve().parents[2]
PKG, ARM, GUI = reference_paths.SERVER_PACKAGE, edubotics_sources.ARM_CONTAINER, reference_paths.GUI_APP
MGR = "physical_ai_tools/physical_ai_manager"
SRC, FLOW, AUTOCAL = f"{MGR}/src", f"{PKG}/workflow", f"{PKG}/workflow/autocal"
SHOP, CAL = f"{SRC}/components/Workshop", f"{SRC}/components/Workshop/calibration"
SRV_TESTS, RAS_TESTS, OURS = f"{reference_paths.SERVER_PACKAGE_PARENT}/test", "robotis_ai_setup/tests", "native/tests"
ROBOT, STATION, CAPTURE = "native/engine/edubotics_robot", "native/engine/edubotics_station", "native/capture/edubotics_capture"
DRIVER, GEOMETRY, NODE = reference_paths.DRIVER_NODE, reference_paths.DRIVER_GEOMETRY, reference_paths.SERVER_NODE
GUARD = reference_paths.FIXTURE_GUARD
SPEC = REPO / "docs/specs/2026-11-20-native-app-firmware/SPEC-C-appendix-tower-kit.md"
BRIDGE, SERVER, INGEST = "edubotics_arm_bridge", "physical_ai_server", "camera_ingest"
LATCHED = ("RELIABLE", "TRANSIENT_LOCAL", 1)
TEXT, PICTURE = "std_msgs/msg/String", "sensor_msgs/msg/CompressedImage"
HASH = scene_fixture.contract_hash()[:8]


# ── what must be so ──────────────────────────────────────────────────────────────────────────────────────────

def each(kind: str, value, *what) -> list:
    return [(kind, one, value) for one in what]


def ran(file: str, *names) -> list:
    """These functions of this file ran in the tier's process during the lesson."""
    return each("ran", True, *(f"{file}::{name}" for name in names))


def has(file: str, *names) -> list:
    """The tier has them from this file; the lesson had no need of them."""
    return each("has", True, *(f"{file}::{name}" for name in names))


def capture(name: str, *names) -> list:
    return each("capture", True, *(f"{GUI}/{name}.py::{one}" for one in names))


def held_by(*files) -> list:
    return each("tests", True, *files)


def page(*files) -> list:
    return each("page", True, *files)


def topic(name: str, node: str, kind: str = TEXT, how: tuple = LATCHED) -> list:
    return each("topic", (node, kind, *how), name)


def later(package: str, sign: str) -> list:
    """``sign`` is a file, or ``file::text`` in it, that is there once ``package`` is."""
    return each("later", package, sign)


OF_A_FILE = ("ran", "has", "capture", "page", "tests", "printed", "file", "carried")


class Row:
    """``names``: the files and names of this row that no fact speaks of."""

    def __init__(self, what: str, *facts, names=()) -> None:
        self.what, self.facts, self.names = what, [fact for some in facts for fact in some], tuple(names)

    def files(self) -> set:
        return {what.partition("::")[0] for kind, what, _ in self.facts if kind in OF_A_FILE} | set(self.names)


ROWS = {
    "T1": Row(
        "The split of the tower's picture",
        ran(f"{ARM}/scene_split.py", "jpeg_complete", "jpeg_size", "normalise_profile"),
        has(f"{ARM}/scene_split.py", "outside_from_jpeg", "outside_from_bgr", "selftest", "profile_id", "STATE_KEYS", "HELLO", "STUDIO_MAX_HZ"),
        capture("scene_split", "outside_from_jpeg", "outside_from_bgr", "selftest", "CaptureVerifier", "profile_id", "state_message", "RateLimiter"),
        each("pictures", True, 1, 16, 17), each("station", "streaming", "the camera's own state"),
        held_by(f"{RAS_TESTS}/test_scene_split.py", f"{RAS_TESTS}/test_scene_split_twin_lockstep.py",
              f"{RAS_TESTS}/test_scene_profile_value_table.py", f"{RAS_TESTS}/test_scene_split_contract_lockstep.py"),
        names=["tools/bench_scene_split.py"]),
    "T2": Row(
        "Windows' capture, with its clock",
        capture("camera_bridge", "CameraBridge", "_SceneCaptureWorker", "_CaptureWorker", "_SenderWorker", "crop_to_target_aspect"),
        capture("win_camera", "open_scene_capture", "SCENE_OPEN_PARAMS", "camera_privacy_blocked"),
        capture("capture_clock", "capture_clock_ns"),
        each("station", True, "a picture's time is this PC's"),
        held_by(f"{OURS}/test_capture_fidelity.py", f"{OURS}/test_capture_handover.py", f"{RAS_TESTS}/test_capture_clock.py",
              f"{RAS_TESTS}/test_scene_capture_worker.py"),
        names=[f"{CAPTURE}/today.py", f"{CAPTURE}/bridge.py", f"{CAPTURE}/cameras.py"]),
    "T3": Row(
        "The probe before the tower is believed",
        capture("camera_bridge", "probe_scene_camera", "SCENE_PROBE_FAILED_DE"),
        each("station", (200, True), "the tower's camera is probed and taken"),
        each("station", (409, False), "a camera that is no tower is refused"),
        held_by(f"{RAS_TESTS}/test_gui_scene_camera_profile.py"), names=[f"{CAPTURE}/ops.py"]),
    "T4": Row(
        "The ingest",
        ran(f"{ARM}/camera_ingest_node.py", "CameraIngestNode._image_msg", "CameraIngestNode._publish_state"),
        ran(f"{ROBOT}/capture_ingest.py", "NativeCameraIngest._serve_forever", "NativeCameraIngest._publish"),
        topic("/studio/tower/compressed", INGEST, PICTURE, ("RELIABLE", "VOLATILE", 2)),
        topic("/scene/image_raw/compressed", INGEST, PICTURE, ("RELIABLE", "VOLATILE", 5)),
        topic("/edubotics/scene_camera_state", INGEST), each("says", ("streaming", "tower_v1"), "/edubotics/scene_camera_state"),
        held_by(f"{RAS_TESTS}/test_camera_ingest_d21.py", f"{RAS_TESTS}/test_camera_ingest_studio.py", f"{OURS}/test_capture_ingest.py")),
    "T5": Row(
        "The profile and its one table of values",
        each("start", "tower_v1", "EDUBOTICS_SCENE_CAMERA_PROFILE of a PC with the tower"),
        each("start", "legacy", "EDUBOTICS_SCENE_CAMERA_PROFILE of a PC nobody said it of"),
        ran(f"{ARM}/activation_agent.py", "scene_profile_from_env"), ran(DRIVER, "scene_profile_from_env"),
        held_by(f"{OURS}/test_kit_state.py", f"{OURS}/test_robot_env.py"),
        names=[f"{STATION}/kit_state.py", f"{STATION}/robot_env.py"]),
    "T6": Row(
        "The statement which camera this robot has",
        topic("/edubotics/scene_camera_profile", BRIDGE), each("says", "tower_v1", "/edubotics/scene_camera_profile"),
        ran(f"{ARM}/activation_agent.py", "profile_payload"),
        held_by(f"{RAS_TESTS}/test_scene_provenance_lockstep.py", f"{RAS_TESTS}/test_activation_agent.py", f"{OURS}/test_activation_bridge.py"),
        names=[f"{ROBOT}/arm_bridge/activation.py"]),
    "T7": Row(
        "Roboter Studio's own camera node",
        ran(f"{FLOW}/studio_camera.py", "StudioCamera.profile", "StudioCamera.latest_frame", "StudioCamera._on_statement",
            "StudioCamera._on_state", "StudioCamera._release_if_idle"),
        has(f"{FLOW}/studio_camera.py", "StudioCamera.provider"),
        held_by(f"{SRV_TESTS}/test_studio_camera.py", f"{SRV_TESTS}/test_studio_camera_profile.py", f"{SRV_TESTS}/test_scene_isolation_guards.py")),
    "T8": Row(
        "The contract of the plate, the mat and the tower",
        ran(f"{FLOW}/scene_fixture.py", "contract_hash", "tower_obbs_w", "tower_pose_fit"), has(f"{FLOW}/scene_fixture.py", "in_zone"),
        page(f"{SHOP}/fixture/sceneFixture.json", f"{SHOP}/fixture/inZone.js"),
        each("printed", HASH, f"{SHOP}/fixture/sceneFixture.json"),
        held_by(f"{SRV_TESTS}/test_scene_fixture.py", f"{RAS_TESTS}/test_scene_fixture_lockstep.py",
              f"{SHOP}/fixture/__tests__/sceneFixture.test.js", f"{SHOP}/fixture/__tests__/inZone.test.js"),
        later("C5-04", f"{SRV_TESTS}/test_rest_pose_route.py"),
        names=[f"{SHOP}/fixture/sceneFixture.cases.json"]),
    "T9": Row(
        "The arm as it was measured",
        ran(f"{FLOW}/arm_model.py", "for_robot", "CalibratedIK._read_arm_check", "CalibratedIK.solve"),
        has(f"{FLOW}/arm_model.py", "for_simulator"),
        ran(NODE, "PhysicalAIServer._build_ik_solver"), has(NODE, "PhysicalAIServer._build_sim_ik_solver"),
        held_by(f"{SRV_TESTS}/test_arm_model.py", f"{SRV_TESTS}/test_arm_model_node_wiring.py")),
    "T10": Row(
        "The guard that keeps the arm off the tower",
        ran(GUARD, "make_guard", "TowerGuard.judge_leg", "TowerGuard.judge_pose", "TowerGuard._exact"),
        has(GUARD, "RefusingGuard"), ran(f"{FLOW}/arm_cells.py", "<module>"), ran(NODE, "PhysicalAIServer._fixture_guard"),
        each("is", [True, scene_fixture.TOWER_RESIDUAL_SERVER_M["v1"]], "the guard of a measured arm"),
        held_by(f"{SRV_TESTS}/test_tower_guard.py", f"{SRV_TESTS}/test_{Path(GUARD).name}"),
        names=[f"{SRV_TESTS}/fixtures/arm_cells.sha256"]),
    "T11": Row(
        "The way home past the tower, the trim, and the click on the picture",
        ran(f"{FLOW}/home_planner.py", "plan_floor_checked_home_route", "_TowerRung.ok"),
        has(f"{FLOW}/home_planner.py", "TowerRefusal", "TOWER_HOME_REFUSED_DE"),
        ran(f"{FLOW}/handlers/motion.py", "_publish_motion"), has(f"{FLOW}/handlers/motion.py", "_trim_arrival", "go_to_observation_pose"),
        has(f"{FLOW}/handlers/perception_blocks.py", "frame_size_error"), ran(NODE, "PhysicalAIServer._load_workflow_calibration"),
        ran(f"{AUTOCAL}/service.py", "SceneCalibration.click"),
        ran(NODE, "PhysicalAIServer._run_manual_home_glide"), each("answers", True, "/workshop/jog home", "/workshop/mark_destination"),
        each("start", "0", "EDUBOTICS_ARM_TRIM of an account that switched it off"),
        held_by(f"{SRV_TESTS}/test_arrival_trim.py", f"{SRV_TESTS}/test_home_planner.py"),
        names=["physical_ai_tools/physical_ai_interfaces/srv/MarkDestination.srv"]),
    "T12": Row(
        "The calibration",
        ran(f"{AUTOCAL}/service.py", "SceneCalibration.run_mat_check", "SceneCalibration.program_start_gate", "SceneCalibration.start",
            "SceneCalibration.state_json", "SceneCalibration.cancel", "SceneCalibration.go_home"),
        each("is", ["mat_check", "arm_check", "target_removed", "handheld", "home", "skip_arm_check", "handheld_skip_spot"], "the calibration's steps"),
        has(f"{AUTOCAL}/service.py", "SceneCalibration.start_arm_check", "arm_check_program"),
        ran(f"{AUTOCAL}/store.py", "Store.read_baseline", "connected", "none_because"), ran(f"{AUTOCAL}/mat_check.py", "run", "measure"),
        ran(f"{FLOW}/perception.py", "Perception.detect"), ran(f"{AUTOCAL}/tags.py", "classify"), ran(f"{AUTOCAL}/chain.py", "frames"), ran(f"{AUTOCAL}/lm.py", "solve"),
        ran(f"{AUTOCAL}/camera_model.py", "radial_map"), ran(f"{AUTOCAL}/arm_check.py", "gate_readings"),
        ran(f"{AUTOCAL}/texts_de.py", "handheld_running_de"), ran(f"{AUTOCAL}/__init__.py", "<module>"),
        ran(f"{ROBOT}/kit_state.py", "admit_arm_check"), ran("native/engine/edubotics_proc/kit_calib.py", "survey", "select"),
        topic("/edubotics/calibration_state", SERVER), each("says", "ok", "/edubotics/calibration_state"),
        each("answers", True, "/calibration/start mat_check", "/calibration/start home", "/calibration/status", "/calibration/cancel"),
        each("answers", "Diesen Kalibrier-Schritt gibt es für diesen Roboter nicht.", "/calibration/start nonsense"),
        page(f"{CAL}/CalibrationPanel.jsx", f"{CAL}/ArmCheckView.jsx", f"{CAL}/calibrationCopy.js", f"{CAL}/calibrationModel.js",
             f"{CAL}/useCalibrationState.js"),
        held_by(f"{SRV_TESTS}/test_autocal_service.py", f"{SRV_TESTS}/test_autocal_store.py", f"{SRV_TESTS}/test_autocal_arm_check.py",
              f"{SRV_TESTS}/test_autocal_mat_check.py", f"{SRV_TESTS}/test_autocal_detector_end_to_end.py",
              f"{SRV_TESTS}/test_perception_corner_accuracy.py", f"{SRV_TESTS}/test_perception_apriltag_threadsafe.py",
              f"{RAS_TESTS}/test_calibration_state_lockstep.py", f"{OURS}/test_kit_admit.py", f"{OURS}/test_station_calibration.py",
              f"{CAL}/__tests__/CalibrationPanel.test.jsx", f"{CAL}/__tests__/calibrationModel.test.js",
              f"{CAL}/__tests__/useCalibrationState.test.jsx"),
        names=[f"{STATION}/calibration.py", *(f"physical_ai_tools/physical_ai_interfaces/srv/{name}.srv" for name in (
            "StartCalibration", "CancelCalibration", "CalibrationStatus"))]),
    "T13": Row(
        "The driver's look at the tower before the arm's first way home",
        ran(DRIVER, "boot_home_floor_decision", "boot_home_tower_decision", "build_boot_home", "boot_home_verify_decision",
            "FeetechArmNode._reading_after_pull_in", "tower_window_excess_ticks", "tower_check_on", "tower_glide_from"),
        has(DRIVER, "boot_home_resend_refusal", "TOWER_GLIDE_REFUSAL_DE", "TOWER_GLIDE_UNJUDGEABLE_DE", "BOOT_HOME_FLOOR_REFUSAL_DE",
            "BOOT_HOME_DURATION_S", "BOOT_HOME_VERIFY_TOL_RAD", "BOOT_HOME_VERIFY_SETTLE_S", "BOOT_HOME_VERIFY_MAX_SENDS",
            "_DEFAULT_BOOT_HOME_FLOOR_TOL_M", "BOOT_HOME_FLOOR_TOL_M", "TOWER_WINDOW_RAD", "TOWER_PULL_IN_SLACK_S", "TOWER_PULL_IN_POLL_S"),
        ran(GEOMETRY, "tower_glide_decision", "tower_dense_count"),
        has(GEOMETRY, "_TowerPart", "TOWER_T1_PARTS", "TOWER_RESIDUAL_DRIVER_M", "TOWER_OBB_F", "TOWER_LEAN_AT_LENS_M", "TOWER_AXIS_M", "TOWER_BUILD_M",
            "TOWER_TOP_ROTATION_M", "TOWER_SAMPLE_M", "TOWER_TOP_PARTS", "TOWER_DROOP_DESIGN_ENV_V1_RAD", "TOWER_DROOP_KAPPA_V1",
            "TOWER_DROOP_TAU_AC_V1_NM", "TOWER_DROOP_LINK_MASSES_V1", "TOWER_R_J_M", "TOWER_TILT_SLACK", "TOWER_GRAVITY_M_S2",
            "TOWER_DROOP_SUM_LIMIT", "TOWER_DENSE_STEP_M", "TOWER_CLAW_BAND_RAD", "TOWER_WINDOW_TOLERANCE_TICKS",
            "TOWER_WINDOW_TOLERANCE_RAD", "_TOWER_WINDOW_ROUNDING_RAD", "_TOWER_LEAN_PER_M", "_TOWER_DROOP_AXIS_LOCAL", "_TOWER_DISTAL",
            "_TOWER_LINK_GROUPS", "TOWER_CLEAR", "TOWER_REFUSED", "TOWER_UNJUDGEABLE", "TOWER_PROFILE", "_TOWER_PARTS",
            "_TOWER_AXES_SETS", "_TOWER_AXES_NORMS", "_TOWER_LINK_BOXES", "_TOWER_HOUSING", "_TOWER_HOUSING_CELLS"),
        ran(f"{ROBOT}/arm_bridge/home.py", "Home.set_out", "Home._still"), each("answers", True, "/edubotics/activate"),
        held_by(f"{RAS_TESTS}/test_feetech_tower_check.py", f"{OURS}/test_arm_bridge_home.py")),
    "T14": Row(
        "What the arm would do now, for the page",
        ran(DRIVER, "tower_glide_state", "tower_fall", "_tower_reading_moved", "tower_state_payload"),
        has(DRIVER, "TOWER_STATE_TOPIC", "TOWER_STATE_PERIOD_S", "TOWER_STATE_REJUDGE_RAD"),
        ran(GEOMETRY, "limp_fall_direction", "limp_gravity_torques"), has(GEOMETRY, "LIMP_FALL_THRESHOLD_NM"),
        ran(f"{ROBOT}/arm_bridge/tower_state.py", "TowerState._last_positions"),
        topic("/edubotics/tower_state", BRIDGE), each("says", ("clear", "forward"), "/edubotics/tower_state"),
        held_by(f"{RAS_TESTS}/test_tower_state_topic.py", f"{OURS}/test_tower_state_bridge.py")),
    "T15": Row(
        "What „Grundstellung“ would do now, for the page",
        ran(NODE, "PhysicalAIServer._init_home_glide_state", "PhysicalAIServer._home_glide_verdict"),
        topic("/edubotics/home_glide_state", SERVER), each("says", "clear", "/edubotics/home_glide_state"),
        held_by(f"{SRV_TESTS}/test_home_glide_state.py", f"{SRV_TESTS}/test_manual_relock_home_glide.py")),
    "T16": Row(
        "The hint how to place the arm",
        page(f"{SRC}/hooks/useTowerState.js", f"{SRC}/components/TowerHint/TowerHint.jsx", f"{SRC}/components/TowerHint/towerHint.css",
             f"{SRC}/components/TowerHint/towerHintCopy.js", f"{SHOP}/HomeGlidePrompt.jsx", f"{SRC}/components/Home/ActivationCard.jsx"),
        each("file", True, *(f"{MGR}/public/robots/v1_tower_hint_{name}.webp" for name in ("fall", "fall_light", "forward", "forward_light"))),
        held_by(f"{SRC}/hooks/__tests__/useTowerState.test.js", f"{SRC}/components/TowerHint/__tests__/TowerHint.test.jsx",
              f"{SRC}/components/Home/__tests__/ActivationCard.towerHint.test.jsx",
              f"{SHOP}/__tests__/HomeGlidePrompt.towerHint.test.jsx", f"{SHOP}/__tests__/HomeGlidePrompt.test.jsx",
              f"{OURS}/e2e/phase4.spec.mjs")),
    "T17": Row(
        "The question before the arm falls: „Stoppen“ and the window's X",
        page(f"{SRC}/pages/SystemPage.js", f"{SRC}/components/StationCloseGuard.jsx", f"{SRC}/components/ArmFalls/ArmFallsDialog.jsx",
             f"{SRC}/components/ArmFalls/ArmWarning.jsx", f"{SRC}/components/ArmFalls/armFallsCopy.js"),
        each("station", "back", "where an arm falls whose tier is dead"),
        held_by(f"{SRC}/pages/__tests__/SystemPage.towerStop.test.js", f"{SRC}/pages/__tests__/SystemPage.armFalls.test.jsx",
              f"{SRC}/components/__tests__/StationCloseGuard.test.jsx", f"{SRC}/utils/__tests__/piMode.station.test.js", f"{OURS}/test_arm_fallback.py", f"{RAS_TESTS}/test_gui_tower_stop.py"),
        later("C5-04", f"{STATION}/system_api.py::tier_dead"),
        names=[f"{GUI}/tower_stop_dialog.py", f"{STATION}/arm_fallback.py"]),
    "T18": Row(
        "Which camera a recording was made with",
        has(f"{PKG}/scene_provenance.py", "write_stamp", "resume_refused"),
        each("is", "tower_v1", "a recording's camera, written and read on this system"),
        held_by(f"{SRV_TESTS}/test_scene_provenance.py", f"{RAS_TESTS}/test_data_manager_scene_provenance.py",
              f"{RAS_TESTS}/test_scene_provenance_daten.py")),
    "T19": Row(
        "Two recordings of two cameras are not put together",
        each("is", True, "the merge checks the camera"), page(f"{SRC}/features/editDataset/model/mergeChecks.js"),
        held_by(f"{SRV_TESTS}/test_v3_surgery_compat_verify.py", f"{RAS_TESTS}/test_daten_contract_lockstep.py"),
        names=[f"{PKG}/data_processing/v3_surgery.py", f"{PKG}/daten/library.py"]),
    "T20": Row(
        "„In der Cloud“ knows which camera the training saw",
        page(f"{SRC}/hooks/useSceneCameraProfile.js", f"{SRC}/components/CloudInference/cloudCopy.js"),
        held_by("robotis_ai_setup/cloud_training_api/app/tests/test_inference_scene_profile.py", f"{SRC}/hooks/__tests__/useSceneCameraProfile.test.js",
              f"{SRC}/pages/__tests__/SystemPage.sceneCamera.test.jsx")),
    "T21": Row(
        "The Orange Pi's own camera node: not carried",
        each("carried", False, f"{ARM}/scene_camera_node.py"), held_by(f"{RAS_TESTS}/test_scene_camera_node.py")),
    "T22": Row(
        "What is printed, and the guides",
        each("printed", HASH, *(f"classroom_kit/{name}.pdf" for name in (
            "scene_mat_v1", "scene_mat_omx", "calibration_target_v1", "calibration_target_omx", "fixture_tags"))),
        each("file", True, "classroom_kit/apriltags.pdf", "classroom_kit/apriltags.png", "classroom_kit/sicherheit_im_unterricht.pdf",
             "docs/TURM-KIT-AUFBAU.md", "tools/classroom_kit_README.md"),
        held_by(f"{RAS_TESTS}/test_scene_mat_generator.py", f"{RAS_TESTS}/test_classroom_kit_safety_page.py"),
        names=[f"tools/{name}.py" for name in ("generate_scene_mat", "generate_calibration_target", "generate_apriltags", "generate_kamera_tafel",
                                               "generate_safety_page", "export_scene_fixture", "export_arm_cells")]),
    "T23": Row(
        "The calibration's own marks are no object",
        each("is", min(scene_fixture.RESERVED_TAG_IDS) - 1, "the last tag a program may name"),
        each("answers", True, "/workshop/get_object_catalog"),
        held_by(f"{SRV_TESTS}/test_code_rpc.py", f"{SRV_TESTS}/test_object_catalog.py"),
        names=[f"{FLOW}/code_rpc.py", f"{FLOW}/object_catalog.py"]),
    "T24": Row(
        "Going on without an arm check",
        ran(f"{AUTOCAL}/service.py", "SceneCalibration.skip_arm_check"),
        has(f"{AUTOCAL}/camera_only.py", "run", "SKIP_FRAMES"),
        has(f"{AUTOCAL}/store.py", "Store.write_camera_only", "Store.retire_arm_check", "Store.discard_camera_only"),
        each("answers", texts_de.SKIP_NOT_NEEDED_DE, "/calibration/start skip_arm_check"), page(f"{CAL}/SkipArmCheckView.jsx"),
        held_by(f"{SRV_TESTS}/test_autocal_camera_only.py", f"{SRV_TESTS}/test_autocal_skip.py")),
    "T25": Row(
        "„Kamera mit der Tafel vermessen“",
        ran(f"{AUTOCAL}/handheld.py", "Capture.offer", "Capture.skip", "Capture.progress", "spot_pose", "plan_with_reserves"),
        ran(f"{FLOW}/calibration_preview.py", "render"), ran(NODE, "PhysicalAIServer._publish_calibration_preview"),
        ran(f"{FLOW}/scene_fixture.py", "handheld_board_tag_corners"), has(f"{FLOW}/scene_fixture.py", "HANDHELD_BOARD"),
        topic("/edubotics/calibration_preview/compressed", SERVER, PICTURE, ("RELIABLE", "VOLATILE", 1)),
        each("streams", (960, 540), "/edubotics/calibration_preview"),
        each("answers", True, "/calibration/start handheld", "/calibration/start handheld_skip_spot"),
        each("answers", texts_de.HANDHELD_NOT_RUNNING_DE, "/calibration/start handheld_skip_spot without a run"),
        page(*(f"{CAL}/{name}" for name in ("TablePlanView.jsx", "SpotPictogram.jsx", "KameraTafelLink.jsx", "usePreviewStream.js",
                                            "HandheldView.jsx"))),
        each("printed", "the kit's", f"{MGR}/public/kamera_tafel.pdf"), each("file", True, "classroom_kit/kamera_tafel.pdf"),
        each("station", True, "the window opens the board's file"),
        held_by(f"{SRV_TESTS}/test_autocal_handheld.py", f"{SRV_TESTS}/test_autocal_handheld_board.py", f"{SRV_TESTS}/test_calibration_preview.py",
              f"{CAL}/__tests__/HandheldView.test.jsx", f"{OURS}/test_host_links.py")),
}


# ── the facts: the tier ──────────────────────────────────────────────────────────────────────────────────────

SAYS = {"/edubotics/scene_camera_state": lambda said: (said["state"], said["profile"]),
        "/edubotics/scene_camera_profile": lambda said: said["profile"],
        "/edubotics/tower_state": lambda said: (said["glide"], said["fall"]),
        "/edubotics/calibration_state": lambda said: said["state"],
        "/edubotics/home_glide_state": lambda said: said["glide"]}


class Lesson(kit_tier.KitTier):
    HEARS = tuple(dict.fromkeys((*kit_tier.KitTier.HEARS, *((name, TEXT) for name in SAYS))))


def asked(kind: str) -> dict:
    """``{file: [names]}`` of everything the rows say of this kind."""
    found: dict = {}
    for row in ROWS.values():
        for one, what, _ in row.facts:
            if one == kind:
                file, _, name = what.partition("::")
                found.setdefault(file, []).append(name)
    return found


def first_picture(tier) -> tuple:
    """The size of the first picture a page's ``<img>`` gets of the board's step."""
    query = urllib.parse.urlencode({"type": "ros_compressed", "topic": "/edubotics/calibration_preview"})
    url = f"http://127.0.0.1:{tier.said('ready')[0]['internal_port']}{internal_zone.STREAM_PATH}?{query}"
    with urllib.request.urlopen(urllib.request.Request(url, headers={internal_zone.HEADER: real_tier.SECRET}), timeout=60) as stream:
        got = b""
        while (end := got.find(b"\xff\xd9")) < 0:
            got += stream.read(4096)
    return kit_tier.split.jpeg_size(got[got.index(b"\xff\xd8"):end + 2])


class Facts(dict):
    """``{(kind, what): value}``. A step that fails leaves its own facts out, and says why where they are missed."""

    def __init__(self) -> None:
        super().__init__()
        self.why: list = []

    def step(self, does, *given, **named) -> None:
        try:
            does(*given, **named)
        except Exception as error:   # noqa: BLE001 - what it was to find is not there, and its row is red
            self.why.append(f"{getattr(does, '__name__', does)}{given}: {type(error).__name__}: {str(error)[-1500:]}")


def a_lesson(folder: Path) -> Facts:
    """A student with a measured kit: looks at the calibration, switches the arm on, runs a program, goes home, and measures the
    camera anew."""
    (folder / "kit" / "calib").mkdir(parents=True)
    own = kit_calib.ensure_own_folder(folder / "kit", ports.user_sid(), False)
    store.Store(str(own)).write(kit_tier.an_arm_check())
    facts = Facts()
    with Lesson(tier_environment(folder, EDUBOTICS_CALIB_DIR=str(own), EDUBOTICS_SCENE_CAMERA_PROFILE="tower_v1")) as tier:
        def ask(what: str, service: str = "", *, says=False, **args) -> bool:
            said = tier.answered(tier.ask(service or what.split(" ")[0], **args), 60.0)
            facts["answers", what] = said["message"] if says else said["success"]
            return said["success"]

        def calibrates(step: str, what: str = "", says=False) -> bool:
            return ask(what or f"/calibration/start {step}", "/calibration/start", step=step, says=says)

        def hears(name: str) -> None:
            """What it says in the end: its first word may come before the camera's or the arm's."""
            (wanted,) = {value for row in ROWS.values() for kind, what, value in row.facts if (kind, what) == ("says", name)}

            def says_it() -> bool:
                if tier.heard.get(name):
                    facts["says", name] = SAYS[name](json.loads(tier.heard[name][-1]["data"]))
                return facts.get(("says", name)) == wanted
            tier.until(says_it, 30.0)

        def is_so(what: str, question: str) -> None:
            facts["is", what] = tier.inside(question)

        def a_program() -> None:
            tier.state("active", 60.0)
            assert runs(tier, "a lesson")["phase"] == "finished", tier.tells()

        def the_board_s_step() -> None:
            tier.until(lambda: calibrates("handheld"), 60.0)                 # the arm is there first
            facts.step(streams)
            calibrates("handheld_skip_spot")
            ask("/calibration/cancel")

        def streams() -> None:
            facts["streams", "/edubotics/calibration_preview"] = first_picture(tier)

        for name in SAYS:
            if name == "/edubotics/calibration_state":       # nobody has looked before
                facts.step(calibrates, "mat_check")
            facts.step(hears, name)
        facts.step(calibrates, "nonsense", says=True)
        facts.step(calibrates, "skip_arm_check", says=True)
        facts.step(calibrates, "handheld_skip_spot", "/calibration/start handheld_skip_spot without a run", says=True)
        facts.step(ask, "/calibration/status")
        facts.step(ask, "/workshop/mark_destination", camera="scene", pixel_x=700, pixel_y=500, label="A")
        facts.step(ask, "/workshop/get_object_catalog")
        facts.step(is_so, "the guard of a measured arm",
                   "(lambda guard: [guard.calibrated, guard.residual_m])(node('physical_ai_server')._fixture_guard())")
        facts.step(is_so, "a recording's camera, written and read on this system", "a_recording_s_camera()")
        facts.step(is_so, "the merge checks the camera", "'scene_camera' in ours('data_processing.v3_surgery').MERGE_CHECKS")
        facts.step(is_so, "the calibration's steps", "ours('workflow.autocal.service').STEPS")
        facts.step(is_so, "the last tag a program may name", "ours('workflow.code_rpc')._TAG_ID_MAX")
        facts.step(ask, "/edubotics/activate")
        facts.step(a_program)
        facts.step(ask, "/workshop/jog home", mode="home", index=0, delta=0.0, target_x=0.0, target_y=0.0, target_z=0.0, duration_s=0.0)
        facts.step(calibrates, "home")
        facts.step(the_board_s_step)
        for name, sides in tier.inside("bus()")["topics"].items():
            facts["topic", name] = tuple(next((side for side in sides if side[0] != SERVER), sides[0]))
        for file, name in tier.inside(f"ran(*{sorted(asked('ran'))!r})"):
            facts["ran", f"{file}::{name}"] = True
        for what in tier.inside(f"has({asked('has')!r})"):
            facts["has", what] = True
        loaded = tier.inside("list(files())")
    for file in asked("carried"):
        facts["carried", file] = file in loaded or file in edubotics_sources.ARM_CONTAINER_FILES.values()
    return facts


# ── the facts: the station and its cameras ───────────────────────────────────────────────────────────────────

LYING_BACK = (0.0, 0.0, 1.6, -0.8, 0.0, 0.9)


def a_start(folder: Path) -> dict:
    """A teacher sets up a PC: the wrist's camera is no tower, the other one is; then the environment starts."""
    import types

    import fake_ntfs
    import fake_pc
    from edubotics_host import external_links
    from edubotics_station import arm_fallback, kit_state, policy, settings

    facts: dict = {}
    pc = capture_rig.Adapter(capture_rig.Stage(folder / "pc", [
        {"name": "tower"}, {"name": "wrist", "kind": fake_pc.WRIST_KIND, "size": [640, 480], "fps": 30.0}]))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(kit_calib, "SYSTEM", fake_ntfs.Security(MAX.sid))
        patch.setattr(kit_state, "HELD_PATIENCE_S", 0.2)
        patch.setattr(policy, "long_paths", lambda: True)
        with Station(folder, capture_process=pc) as station:
            variable = "EDUBOTICS_SCENE_CAMERA_PROFILE"

            def given() -> dict:
                """What a start of this account gets, which does not begin after all."""
                try:
                    return station.place.prepare("a look").environment
                finally:
                    station.place.let_go("a look")
            facts["start", f"{variable} of a PC nobody said it of"] = given()[variable]

            def is_the_tower(name: str) -> tuple:
                camera = next(one for one in station.ask("GET", "/cameras/scan")[1]["cameras"] if name in one["name"])
                assert station.ask("POST", "/cameras/roles", {"cameras": [{**camera, "role": "scene"}]})[0] == 200
                status, said = station.ask("POST", "/scene-camera-profile", {"profile": "tower_v1"})
                return status, said["ok"]
            facts["station", "a camera that is no tower is refused"] = is_the_tower("720P")
            facts["station", "the tower's camera is probed and taken"] = is_the_tower("1080P")
            facts["start", f"{variable} of a PC with the tower"] = given()[variable]
            settings.store(station.place.settings_file, {"arm_trim": False})
            facts["start", "EDUBOTICS_ARM_TRIM of an account that switched it off"] = given().get("EDUBOTICS_ARM_TRIM")
            with capture_rig.Ingest(lambda: station.stage.journal("robot", "ready")[-1]["preamble"]) as ingest:
                station.stage.order(robot={"ingest_port": ingest.port})
                assert station.ask("POST", "/environment/start", {})[0] == 200
                for camera in (1, 16, 17):
                    ingest.wait_for(camera)
                    facts["pictures", camera] = True
                capture_rig.wait_until(lambda: json.loads(ingest.of(17)[-1].jpeg)["state"] == "streaming")
                facts["station", "the camera's own state"] = "streaming"
                facts["station", "a picture's time is this PC's"] = abs(time.time_ns() - ingest.of(16)[-1].capture_ns) < 60e9
    fallback = arm_fallback.Fallback(None, lambda: False)
    fallback._session = types.SimpleNamespace(reading=lambda: types.SimpleNamespace(q_rad=LYING_BACK))
    facts["station", "where an arm falls whose tier is dead"] = fallback.falls()
    web, page_s = REPO / MGR / "public", "http://127.0.0.1:29500"
    opened = external_links.target_of(f"{page_s}/kamera_tafel.pdf", page_s, web)
    facts["station", "the window opens the board's file"] = opened == str(web / "kamera_tafel.pdf") and Path(opened).is_file()
    code = product_path.CODE + ("import json, sys\nfrom edubotics_capture import __main__, bridge, ops\nhad = {}\nfor name, module in list(sys.modules.items()):\n"
                                "    if name.startswith('edubotics_capture.gui_app.'): had[module.__file__] = dir(module)\nprint(json.dumps(had))")
    got = subprocess.run([sys.executable, "-X", "utf8", "-c", code], capture_output=True, text=True, timeout=300)
    assert got.returncode == 0, got.stderr[-2000:]
    for file, names in json.loads(got.stdout.splitlines()[-1]).items():
        file = Path(file).resolve().relative_to(REPO).as_posix()
        facts |= {("capture", f"{file}::{name}"): True for name in names}
    return facts


# ── the facts: the files ─────────────────────────────────────────────────────────────────────────────────────

_IMPORTS = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*)['"](\.[^'"?]+)""")


def script(file: Path) -> str:
    """What of a file of the page is no comment."""
    return re.sub(r"/\*.*?\*/|^\s*//[^\n]*$", "", file.read_text("utf-8"), flags=re.S | re.M)


@functools.cache
def brings(file: Path) -> tuple:
    """The page's files this one of its files imports."""
    found = []
    for name in _IMPORTS.findall(script(file)) if file.suffix in (".js", ".jsx") else ():
        at = Path(os.path.normpath(file.parent / name))
        found += [one for one in (at, *(at.with_name(at.name + end) for end in (".js", ".jsx", ".json")), at / "index.js", at / "index.jsx")
                  if one.is_file()][:1]
    return tuple(found)


@functools.cache
def reached_from(entry: str) -> frozenset:
    seen, todo = set(), [REPO / entry]
    while todo:
        if (file := todo.pop()) not in seen:
            seen.add(file)
            todo += brings(file)
    return frozenset(file.relative_to(REPO).as_posix() for file in seen)


def waits_for(file: str, pieces: set) -> set:
    """A whole lesson imports nothing: it opens the page that is built and waits there for a sentence. The pieces that say one of them."""
    sentences = {found[2] for found in re.finditer(r"""(['"`])((?:(?!\1)[^\\\n]){30,})\1""", script(REPO / file))}
    return {piece for piece in pieces if any(sentence in script(REPO / piece) for sentence in sentences)}


def has_tests(file: str, pieces: set) -> bool:
    """It is there and has a test that is not skipped; one of the page, and a whole lesson, reaches a piece of its row."""
    if not (REPO / file).is_file():
        return False
    if file.endswith(".py"):
        tree = ast.parse((REPO / file).read_text("utf-8"))
        return any(node.name.startswith("test") for node in ast.walk(tree) if isinstance(node, ast.FunctionDef))
    reached = waits_for(file, pieces) if file.startswith(f"{OURS}/e2e/") else reached_from(file) & pieces
    return bool(re.search(r"^\s*(it|test)(\.each)?[(`]", script(REPO / file), re.M)) and bool(reached)


def printed(file: str) -> str:
    """For which contract a sheet says it was made: the eight digits on it."""
    raw = (REPO / file).read_bytes()
    if file.endswith(".json"):
        return json.loads(raw)["contract_hash"][:8]
    if file.endswith("/kamera_tafel.pdf"):
        return "the kit's" if raw == (REPO / "classroom_kit/kamera_tafel.pdf").read_bytes() else "another one"
    for stream in re.finditer(rb"stream\r?\n(.*?)endstream", raw, re.S):
        try:
            words = zlib.decompress(stream[1])
        except zlib.error:                                   # it was not packed
            words = stream[1]
        if said := re.search(rb"Pr\\374fsumme ([0-9a-f]{8})\)", words):
            return said[1].decode()
    return "none"


def is_whole(file: str) -> bool:
    if not (REPO / file).is_file():
        return False
    raw = (REPO / file).read_bytes()
    return {".pdf": raw.startswith(b"%PDF-") and b"%%EOF" in raw[-32:], ".png": raw.startswith(b"\x89PNG") and b"IEND" in raw[-16:],
            ".webp": raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" and len(raw) == 8 + int.from_bytes(raw[4:8], "little"),
            ".md": len(raw) > 1000}[Path(file).suffix]


def is_built(sign: str) -> bool:
    file, _, text = sign.partition("::")
    return (REPO / file).is_file() and text in (REPO / file).read_text("utf-8")


def the_files() -> dict:
    app = reached_from(f"{SRC}/index.js")
    facts: dict = {}
    for row in ROWS.values():
        pieces = {what for kind, what, _ in row.facts if kind == "page"}
        for kind, what, value in row.facts:
            if kind == "page":
                facts[kind, what] = what in app
            elif kind == "tests":
                facts[kind, what] = has_tests(what, pieces)
            elif kind == "printed":
                facts[kind, what] = printed(what)
            elif kind == "file":
                facts[kind, what] = is_whole(what)
            elif kind == "later":
                facts[kind, what] = "it is here: say what is live" if is_built(what) else value
    return facts


@pytest.fixture(scope="module")
def facts(tmp_path_factory) -> Facts:
    found = a_lesson(tmp_path_factory.mktemp("lesson"))
    found.step(lambda: found.update(a_start(tmp_path_factory.mktemp("start"))))
    found.update(the_files())
    return found


def what_is_wrong(facts: dict) -> dict:
    """``{row: [(kind, what, what it is, what it must be)]}``"""
    wrong = {name: [(kind, what, facts.get((kind, what), "not there"), value) for kind, what, value in row.facts
                    if facts.get((kind, what), "not there") != value] for name, row in ROWS.items()}
    return {name: some for name, some in wrong.items() if some}


# ── what is asked ────────────────────────────────────────────────────────────────────────────────────────────

def test_the_table_has_every_row_of_the_appendix():
    rows = re.findall(r"^\| (T\d+) \|", SPEC.read_text("utf-8"), re.M)
    assert rows == [f"T{number}" for number in range(1, len(rows) + 1)] == list(ROWS)


@pytest.mark.parametrize("name", ROWS)
def test_every_piece_is_live(facts, name):
    wrong = what_is_wrong(facts).get(name, [])
    assert not wrong, "\n".join([ROWS[name].what, *map(str, wrong), *facts.why])


@pytest.mark.parametrize("name", ROWS)
def test_a_fault_turns_exactly_its_row_red(facts, name):
    """Each fact of the row in turn is not there, or is another one: this row is red, and only one that says the same beside it. That
    a fault of the app changes the fact was tried by hand (``docs/changelog/2026-12-25-nothing-of-the-tower-kit-is-missing.md``)."""
    alone, already = 0, set(what_is_wrong(facts))
    for kind, what, _ in ROWS[name].facts:
        same = {other for other, row in ROWS.items() if any(fact[:2] == (kind, what) for fact in row.facts)}
        assert set(what_is_wrong({**facts, (kind, what): "another"})) == same | already, (kind, what)
        assert set(what_is_wrong({key: value for key, value in facts.items() if key != (kind, what)})) == same | already, (kind, what)
        alone += same == {name}
    assert alone


def test_a_file_is_looked_into_and_not_only_found(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "REPO", tmp_path)
    for name, text in {
        "Entry.js": "import Page from './Page';\n// import Old from './Old';\n/* import Old from './Old'; */\nconst L = lazy(() => import('./Late'));",
        "Page.jsx": "import { a } from './model.js';\nimport words from './words.json';", "Late.jsx": "", "Old.jsx": "", "model.js": "", "words.json": "{}",
        "good.test.jsx": "import Page from './Page';\nit('draws', () => {});", "each.test.js": "import './model';\n  it.each([1])('counts', () => {});",
        "skipped.test.jsx": "import Page from './Page';\nit.skip('draws', () => {});", "commented.test.jsx": "import Page from './Page';\n// it('draws', () => {});",
        "another.test.jsx": "import Late from './Late';\nit('draws', () => {});", "good.py": "class T:\n    def test_it(self): pass", "none.py": "def helper(): pass",
        "cut.pdf": "%PDF-1.4 (Pr\\374fsumme 0123abcd) Tj", "sheet.pdf": "%PDF-1.4 stream\n(Pr\\374fsumme 0123abcd) Tj\nendstream %%EOF"}.items():
        (tmp_path / name).write_text(text, "utf-8")
    assert reached_from("Entry.js") == {"Entry.js", "Page.jsx", "Late.jsx", "model.js", "words.json"}
    assert [name for name in ("good.test.jsx", "each.test.js", "skipped.test.jsx", "commented.test.jsx", "another.test.jsx", "gone.test.jsx",
                              "good.py", "none.py", "gone.py") if has_tests(name, {"Page.jsx", "model.js"})] == ["good.test.jsx", "each.test.js", "good.py"]
    assert [is_whole(name) for name in ("sheet.pdf", "cut.pdf", "gone.pdf")] == [True, False, False]
    assert printed("sheet.pdf") == "0123abcd" and printed("cut.pdf") == "none"
    assert is_built("Page.jsx") and is_built("Page.jsx::words") and not is_built("Page.jsx::rest pose") and not is_built("gone.py")


def test_a_lesson_holds_a_piece_whose_words_it_waits_for(tmp_path, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "REPO", tmp_path)
    words = "Der Arm liegt so, dass er dem Kameraturm zu nahe käme."
    (tmp_path / OURS / "e2e").mkdir(parents=True)
    for name, text in {"copy.js": f"export const HINT = '{words} Lockere ihn.';", "old.js": f"// {words}\nexport const HINT = '';",
                       f"{OURS}/e2e/waits.mjs": f"test('goes', () => page.getByText('{words}'));",
                       f"{OURS}/e2e/others.mjs": "test('goes', () => page.getByText('Der Arm ist aktiv und steht in der Grundstellung.'));",
                       f"{OURS}/e2e/commented.mjs": f"// page.getByText('{words}')\ntest('goes', () => {{}});",
                       f"{OURS}/e2e/skipped.mjs": f"test.skip('goes', () => page.getByText('{words}'));"}.items():
        (tmp_path / name).write_text(text, "utf-8")
    assert [name for name in ("waits", "others", "commented", "skipped", "gone") if has_tests(f"{OURS}/e2e/{name}.mjs", {"copy.js", "old.js"})] == ["waits"]
    assert waits_for(f"{OURS}/e2e/waits.mjs", {"copy.js", "old.js"}) == {"copy.js"}


# ── what no row names ────────────────────────────────────────────────────────────────────────────────────────

TREES = (PKG, "physical_ai_tools/physical_ai_interfaces", SRC, f"{MGR}/public", GUI, ARM, "native/engine", "native/capture", "native/host",
         "tools", "classroom_kit", "docs/TURM-KIT-AUFBAU.md")
FOLDERS = (AUTOCAL, f"{SHOP}/fixture", CAL, f"{SRC}/components/TowerHint", f"{SRC}/components/ArmFalls", "classroom_kit")
# The words of the kit, for a file's name and for a name on the wire: ``useMatState.js`` and ``/edubotics/mat_state`` are „mat state“.
OF_THE_KIT = re.compile(
    r"\b(tower|turm|scene|calib\w*|kalib\w*|autocal|fixture|arm (cells|model|check|fall\w*)|hand ?held|kamera|studio camera|home (planner|glide|arm)|v1 home|"
    r"capture (clock|ingest)|camera (bridge|ingest)|win camera|april ?tags?|limp|safety|sicherheit|kit|close guard|preview|lens|mat|plate|tafel|tags?|"
    r"droop|trim|mark destination)\b")
NOT_OF_THE_KIT = {
    f"{ARM}/calibrate_collision_currents.py": "the OMX's collision stop, measured by a maintainer",
    f"{FLOW}/tag_pose.py": "how an object lies, by its own tag", f"{SRC}/components/TagInput.js": "words for a recording",
    f"{SHOP}/SimScene.jsx": "the simulator", f"{SRC}/hooks/useSimPreview.js": "the simulator", f"{SRC}/utils/simPreview.js": "the simulator",
    f"{SRC}/components/sucher/Plate.jsx": "a frame around a picture of the page",
    "/v1/home": "the arm container's: here an activation alone begins the way home",
    "/edubotics/home_arm": "the arm container's: here an activation alone begins the way home",
    "/cameras/preview": "a camera's picture while it is chosen", "/cameras/preview/stop": "a camera's picture while it is chosen"}
SERVES_EVERYBODY = {
    f"{PKG}/ros_shutdown.py": "how a node ends", f"{PKG}/utils/platform_compat.py": "files on Windows",
    f"{FLOW}/arm_geometry.py": "the arm's own links, for the zones and the guard",
    f"{FLOW}/ik_solver.py": "the OMX's reach", f"{FLOW}/v1_ik.py": "the V1's reach", f"{FLOW}/path_guard.py": "the zones a student draws",
    f"{GUI}/constants.py": "the size of a picture", reference_paths.DRIVER_BUS: "the servos' words"}


def of_the_app(trees=TREES) -> list:
    """Every file of the product in these trees, without its tests and what is built."""
    found = []
    for tree in trees:
        if (REPO / tree).is_file():
            found.append(tree)
        for at, folders, files in os.walk(REPO / tree):
            folders[:] = [name for name in folders if name not in ("__pycache__", "__tests__", "node_modules", "tests", "test", "dist", "build", "fonts")]
            found += [(Path(at) / name).relative_to(REPO).as_posix() for name in files if not name.endswith((".pyc", ".DS_Store"))]
    return found


def rows_files() -> set:
    return set().union(*(row.files() for row in ROWS.values()))


def speaks_of_the_kit(name: str) -> bool:
    """A file's path, or a name on the wire."""
    said = name if name.startswith("/") else name.rpartition("/")[2].partition(".")[0]
    words = " ".join(re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])|\d+", said)).lower().replace("v 1", "v1")
    return bool(OF_THE_KIT.search(words)) or name.startswith(tuple(f"{one}/" for one in FOLDERS))


def files_nobody_names(files) -> list:
    return sorted(file for file in files if speaks_of_the_kit(file) and file not in rows_files() | set(NOT_OF_THE_KIT))


def python_files(trees=(PKG, ARM, GUI, "native/engine", "native/capture")) -> dict:
    return {file: (REPO / file).read_text("utf-8") for file in of_the_app(trees) if file.endswith(".py")}


def on_the_wire(sources: dict, wire: dict) -> set:
    """The names on the wire, as the wire inventory has them and as they stand in the sources."""
    names = set(wire["served"]) | set(wire["used"]) | set(wire["arm_side"]) | set(wire["camera_topics"])
    for text in sources.values():
        names |= {node.value for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Constant) and isinstance(node.value, str)
                  and re.fullmatch(r"/[a-z][a-z0-9_]*(/[a-z0-9_]+)+", node.value)}
    return names


def names_nobody_names(sources: dict, wire: dict) -> list:
    ours = {what.split(" ")[0] for row in ROWS.values() for kind, what, _ in row.facts if kind in ("topic", "answers", "says", "streams")}
    return sorted(name for name in on_the_wire(sources, wire) if speaks_of_the_kit(name) and name not in ours | set(NOT_OF_THE_KIT))


def driver_names_nobody_names(sources: dict) -> list:
    """What the arm's driver and its geometry have at their own level that speaks of the tower, the way home or a limp arm."""
    ours, found = {what for row in ROWS.values() for kind, what, _ in row.facts if kind in ("ran", "has")}, []
    for file in (DRIVER, GEOMETRY):
        for node in ast.parse(sources[file]).body:
            names = ([node.name] if isinstance(node, (ast.FunctionDef, ast.ClassDef)) else
                     [one.id for one in ast.walk(node) if isinstance(one, ast.Name) and isinstance(one.ctx, ast.Store)])
            found += [f"{file}::{name}" for name in names if re.search("tower|boot_home|limp", name, re.I)]
    return sorted(set(found) - ours)


def helpers_nobody_names(sources: dict) -> list:
    """What a piece of the kit imports of our own, that is neither a piece nor something everybody uses."""
    found = set()
    for file in {file for file in sources.keys() - NOT_OF_THE_KIT.keys() if speaks_of_the_kit(file) and not file.startswith("native/")} | {
            DRIVER, GEOMETRY, f"{FLOW}/perception.py"}:
        at = file.rpartition("/")[0]
        root = at if at in (ARM, GUI) else PKG.rpartition("/")[0]
        for node in ast.walk(ast.parse(sources[file])):
            if isinstance(node, ast.Import):
                names = [one.name for one in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = "/".join(at.removeprefix(f"{root}/").split("/")[:1 - node.level or None]) if node.level and at != root else ""
                module = "/".join(filter(None, (base, (node.module or "").replace(".", "/"))))
                names = [module, *(f"{module}/{one.name}".lstrip("/") for one in node.names)]
            else:
                continue
            found |= {helper for name in names if (helper := f"{root}/{name.replace('.', '/')}.py") in sources}
    return sorted(found - rows_files() - set(SERVES_EVERYBODY))


@pytest.fixture(scope="module")
def sources() -> dict:
    return python_files()


@pytest.fixture(scope="module")
def wire() -> dict:
    return json.loads((REPO / "native/tests/fixtures/wire_manifest.json").read_text("utf-8"))


def test_no_tower_piece_is_unlisted(sources, wire):
    assert files_nobody_names(of_the_app()) == []
    assert names_nobody_names(sources, wire) == []
    assert driver_names_nobody_names(sources) == []
    assert helpers_nobody_names(sources) == []


@pytest.mark.parametrize("new", [
    f"{AUTOCAL}/lens_book.py", f"{FLOW}/fixture_zone.py", f"{FLOW}/arm_model_two.py", f"{PKG}/tower_words.py", f"{CAL}/Lens.jsx", f"{SHOP}/fixture/plate.json",
    f"{SRC}/components/TowerHint/Light.jsx", f"{SRC}/components/ArmFalls/Sound.js", f"{SRC}/hooks/useTowerLight.js", f"{MGR}/public/kamera_box.pdf",
    f"{GUI}/tower_light.py", f"{ARM}/scene_two.py", f"{ROBOT}/arm_bridge/tower_lamp.py", f"{STATION}/kit_parts.py", f"{CAPTURE}/calibrate.py",
    "native/host/edubotics_host/tower.py", "tools/generate_plate_label.py", "classroom_kit/label.pdf", f"{FLOW}/lens_book.py",
    f"{FLOW}/arrival_trim.py", f"{FLOW}/droop_table.py", f"{FLOW}/tag_light.py", f"{SRC}/hooks/useMatState.js", f"{MGR}/public/tafel_gross.pdf",
    "physical_ai_tools/physical_ai_interfaces/srv/PauseCalibration.srv"])
def test_a_new_file_of_the_kit_is_missed(new):
    assert files_nobody_names([*of_the_app(), new]) == [new]


@pytest.mark.parametrize("where", ["served", "used", "arm_side", "camera_topics", PKG, ARM, "native/engine", "native/capture"])
@pytest.mark.parametrize("new", ["/edubotics/tower_light", "/edubotics/lens_state", "/edubotics/arm_limp", "/edubotics/mat_state",
                                 "/workshop/measure_plate", "/v1/home_again"])
def test_a_new_name_on_the_wire_is_missed(sources, wire, where, new):
    if where in wire:
        old = wire[where]
        assert names_nobody_names(sources, {**wire, where: [*old, new] if isinstance(old, list) else {**old, new: TEXT}}) == [new]
    else:
        assert names_nobody_names({**sources, f"{where}/new.py": f"def on_start(node):\n    node.publisher({new!r})\n"}, wire) == [new]


@pytest.mark.parametrize("file", [DRIVER, GEOMETRY])
@pytest.mark.parametrize("new", ["def tower_light():\n    pass", "TOWER_LIGHT_S = 1.0", "TOWER_LIGHT_S: float = 1.0", "class _TowerLight:\n    pass",
                                 "ON, _boot_home_light = 1, 2", "limp_light = None"])
def test_a_new_name_of_the_driver_is_missed(sources, file, new):
    (missed,) = driver_names_nobody_names({**sources, file: f"{sources[file]}\n{new}\n"})
    assert missed.startswith(f"{file}::") and "light" in missed.lower()


@pytest.mark.parametrize("piece, brings_it", [
    (f"{AUTOCAL}/service.py", "from physical_ai_server.workflow import book"), (f"{AUTOCAL}/service.py", "from .. import book"),
    (f"{AUTOCAL}/service.py", "def late():\n    from ..book import words"), (GUARD, "import physical_ai_server.workflow.book as its"),
    (f"{GUI}/camera_bridge.py", "from . import book"), (reference_paths.WIN_CAMERA, "from .book import words"), (f"{ARM}/camera_ingest_node.py", "import book"),
    (DRIVER, "from book import words"), (f"{FLOW}/perception.py", "from physical_ai_server.workflow import book"), (f"{GUI}/tower_stop_dialog.py", "def late():\n    from . import book")])
def test_a_new_helper_of_a_piece_is_missed(sources, piece, brings_it):
    """``capture_clock.py`` came to the Windows capture that way, under a name no list of words had."""
    new = f"{piece.rpartition('/')[0].removesuffix('/autocal')}/book.py"
    assert helpers_nobody_names({**sources, new: "words = ()", piece: f"{sources[piece]}\n{brings_it}\n"}) == [new]


def test_no_exception_outlives_its_reason(sources, wire):
    assert all(speaks_of_the_kit(name) for name in NOT_OF_THE_KIT) and set(NOT_OF_THE_KIT) <= set(of_the_app()) | on_the_wire(sources, wire)
    for file in list(SERVES_EVERYBODY):
        assert file in helpers_without(file, sources), file
    assert [file for file in rows_files() if not (REPO / file).is_file()] == [], "a row names a file that is gone"


def helpers_without(one: str, sources: dict) -> list:
    """What the fence would say, were ``one`` not among those that serve everybody."""
    with pytest.MonkeyPatch.context() as patch:
        patch.delitem(SERVES_EVERYBODY, one)
        return helpers_nobody_names(sources)
