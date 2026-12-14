# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The node file stays where the server tests load it from, with the names they load (spec C, C4-04;
appendix invariants C4 item 2; main file §6: the node file is not edited in step 1 except where a package names
the exact lines).

Engine step 1 runs today's node file unchanged; dozens of server tests read it by path and exec its methods out
of the AST (``physical_ai_server.py`` imports rclpy). Nothing said so in one place: this does. The scan finds, in
every server test that names the node file, the strings it compares with an AST node's ``.name`` - literally,
through a module-level constant, or through a loader's parameter at each of its call sites - and each must name
a definition (a function, a class or an assigned name) of the node file or of another module of the package,
unless ``NOT_DEFINITIONS`` names it. ``LOADED`` is what those tests loaded from the node file when C4-04 was built:
a rename in the node file fails here first, naming the invariant.
"""

from __future__ import annotations

import ast
from pathlib import Path
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "protocol"))
import reference_paths  # noqa: E402

NODE_FILE = Path(reference_paths.abspath(reference_paths.SERVER_NODE))
PACKAGE = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE))
SERVER_TESTS = Path(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)) / "test"
# Compared with a ``.name`` in those tests but never a definition: thread, file, node and import names.
NOT_DEFINITIONS = {
    "Ablage": "a German label in a parsed message", "_Base": "a test's own stub class",
    "_STUDIO_FRAME_ID": "an attribute of a stub", "column": "an alias of a parsed import",
    "left_finger.STL": "a mesh file name", "right_finger.STL": "a mesh file name",
    "physical_ai_server.workflow.handlers.motion": "an imported module's name",
    "physical_ai_server_sensors": "the sensor node's ROS name", "recording-shutdown-finalize": "a thread's name",
    "sensor-exec": "a thread's name", "signal_status": "an imported module's alias",
}
# What the server tests loaded from the node file when C4-04 was built (spec C, C4-04).
LOADED = frozenset({
    "ON_TIME_TICK_PERIODS", "PhysicalAIServer", "RECORD_MAX_S", "_COMMAND_RAIL_MATCH_WAIT_S", "_CloudRun",
    "_MANUAL_HOME_ALREADY_THERE_RAD", "_MANUAL_HOME_MIN_DURATION_S", "_MANUAL_HOME_PEAK_RAD_S",
    "_MANUAL_RECORD_FPS", "_MANUAL_RECORD_JOINT_DECIMALS", "_MANUAL_RECORD_MAX_SAMPLES",
    "_MANUAL_RECORD_MIN_DELTA_RAD", "_MANUAL_RECORD_TIME_DECIMALS", "_SIM_HEARTBEAT_QUIET_S", "_SIM_RESET_HOLD_S",
    "_SIM_STAMP_REORDER_S", "_TORQUE_ON_HOLD_CYCLE_MARGIN_S", "_TORQUE_ON_HOLD_SETTLE_S",
    "_TORQUE_ON_HOLD_TIME_FROM_START_S", "__init__", "_assert_no_other_active", "_available_camera_names",
    "_build_replay_lead_floor_check", "_cancel_reinit_timer", "_check_recording_disk_floor", "_close_take_if_done",
    "_cloud_build_obs", "_cloud_hello_fields", "_cloud_inference_tick", "_cloud_inference_tick_body",
    "_cloud_leader_active", "_cloud_missing_source", "_cloud_preflight", "_cloud_publish_status",
    "_cloud_tokens_from_wire", "_compute_jog_target", "_data_collection_timer_callback", "_decide_due_slots",
    "_destroy_stale_notice_timer", "_end_inference", "_end_record_with_error", "_ensure_sensor_executor",
    "_finalize_recording_on_shutdown", "_finish_manual_record_on_cap", "_fixture_guard",
    "_follower_rail_is_ros2_control", "_get_or_create_sim_workflow_manager", "_get_or_create_workflow_manager",
    "_hold_follower_at_measured_pose", "_idle_status_tick", "_init_cloud_inference_state", "_init_robot_profile",
    "_init_ros_publisher", "_init_ros_service", "_interrupted_session_names", "_jog_solve_floor",
    "_last_torque_reason", "_launch_workflow", "_load_workflow_calibration", "_log_shutdown_line", "_log_take",
    "_manual_home_joints_off", "_manual_idle_watchdog_cb", "_manual_record_sample", "_missing_source_name",
    "_note_sensor_failure", "_on_sim_workflow_finished", "_open_take_if_new", "_plan_manual_home_legs",
    "_preflight_contract", "_publish_cloud_state", "_publish_manual_notice", "_publish_record_status",
    "_publish_sim_frame", "_publish_sim_joint_state", "_publish_sim_objects", "_publish_sim_teleport",
    "_record_command_lock", "_record_decided_slots", "_record_tick_on_time", "_record_tick_owns_session",
    "_reinit_retry_cb", "_remove_cloud_marker", "_request_record_end", "_reset_sim_scene",
    "_retorque_follower_or_keep_locked", "_rotate_token_key_if_exhausted", "_run_manual_home_glide", "_run_replay",
    "_schedule_reinit_retry", "_seed_sim_rest_pose", "_sensor_loop", "_set_follower_torque",
    "_setup_timer_callbacks", "_shutdown_cloud_client", "_shutdown_sensor_executor", "_signal_status_tick",
    "_sim_home_full_joints", "_sim_idle_republish", "_sim_joint_names", "_stale_session_poll",
    "_stamp_sim_joint_state", "_stopped_required_source", "_teardown_to_degraded",
    "_wait_for_command_rail_subscriber", "_warn_sim_objects_beyond_tag_capacity", "_write_cloud_marker",
    "capture_pose_callback", "cloud_inference_stop_callback", "get_object_catalog_callback",
    "init_robot_control_parameters_from_user_task", "main", "mark_destination_callback", "set_hf_user_callback",
    "start_cloud_inference_callback", "user_interaction_callback", "workflow_stop_callback",
    "workshop_hand_guide_callback", "workshop_jog_callback", "workshop_record_callback", "workshop_replay_callback"
})


def _strings(node) -> list[str]:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        return [text for element in node.elts for text in _strings(element)]
    return []


def definitions(tree: ast.AST) -> set[str]:
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            found.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Name):
                    found.add(target.id)
    return found


def loaded_names(tree: ast.AST) -> set[str]:
    """The strings a test compares with an AST node's ``.name``."""
    constants = {target.id: _strings(node.value) for node in tree.body if isinstance(node, ast.Assign)
                 for target in node.targets if isinstance(target, ast.Name)}
    names, parameters = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare) and isinstance(node.left, ast.Attribute) and node.left.attr == "name":
            for compared in node.comparators:
                names.update(_strings(compared))
                if isinstance(compared, ast.Name):
                    if compared.id in constants:
                        names.update(constants[compared.id])
                    else:
                        parameters.add(compared.id)
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)]
    for function in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        arguments = [a.arg for a in function.args.args]
        defaults = function.args.defaults
        for index, argument in enumerate(arguments):
            if argument not in parameters:
                continue
            if index >= len(arguments) - len(defaults):
                names.update(_strings(defaults[index - (len(arguments) - len(defaults))]))
            for call in (c for c in calls if c.func.id == function.name):
                passed = [call.args[index]] if len(call.args) > index else []
                passed += [k.value for k in call.keywords if k.arg == argument]
                for value in passed:
                    names.update(_strings(value))
                    if isinstance(value, ast.Name) and value.id in constants:
                        names.update(constants[value.id])
    return names


def node_file_tests() -> list[Path]:
    return sorted(p for p in SERVER_TESTS.glob("*.py") if NODE_FILE.name in p.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def scanned():
    return {path.name: loaded_names(ast.parse(path.read_text(encoding="utf-8"))) for path in node_file_tests()}


@pytest.mark.depsfree
def test_the_node_file_is_at_its_path():
    tree = ast.parse(NODE_FILE.read_text(encoding="utf-8"))
    top = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.ClassDef))}
    assert {"PhysicalAIServer", "main"} <= top
    assert len(node_file_tests()) >= 41, "Appendix 1 A1: 41 server tests load the node file by path"


@pytest.mark.depsfree
def test_every_name_the_tests_load_resolves(scanned):
    node = definitions(ast.parse(NODE_FILE.read_text(encoding="utf-8")))
    package = set().union(*(definitions(ast.parse(p.read_text(encoding="utf-8"))) for p in PACKAGE.rglob("*.py")))
    every = set().union(*scanned.values())
    assert sum(1 for names in scanned.values() if names & node) >= 30, "the scan no longer sees the loaders"
    unresolved = {name: [test for test, names in scanned.items() if name in names]
                  for name in every - node - package - set(NOT_DEFINITIONS)}
    assert not unresolved, f"a server test loads a name the node file and the package no longer define: {unresolved}"
    assert set(NOT_DEFINITIONS) <= every, f"stale entries: {sorted(set(NOT_DEFINITIONS) - every)}"
    assert not set(NOT_DEFINITIONS) & (node | package)


@pytest.mark.depsfree
def test_the_names_the_tests_loaded_are_still_defined(scanned):
    node = definitions(ast.parse(NODE_FILE.read_text(encoding="utf-8")))
    every = set().union(*scanned.values())
    assert LOADED <= node, f"the node file lost names its tests load: {sorted(LOADED - node)}"
    assert LOADED <= every, (f"no server test loads these names any more: {sorted(LOADED - every)}; take them out of "
                             "LOADED in the same change")
    assert len(every & node) >= len(LOADED)
