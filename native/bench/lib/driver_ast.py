# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Today's V1 driver, unchanged and read-only, for the bench (spec B, B02).

The files are the ones ``native/protocol/reference_paths.py`` names; nothing here writes to them. The bus
and geometry modules are loaded from their paths (stdlib only at import time); the bus module afresh per
``time`` stand-in, so a bench tool on the simulator's clock and one on the wall clock never share it. The
driver node imports rclpy, so it is not imported: its constants, its functions and the methods of
``FeetechArmNode`` the bench composes are taken from its source by AST and executed in source order in a
namespace of their own, with an EMPTY environment (every ``EDUBOTICS_FEETECH_*`` knob at the driver's
default, whatever the bench PC's environment says) — the way the driver's own deps-free unit test loads it.
``scene_split`` (the scene-camera profile's value table, which the driver's tower check reads) is the
driver's sibling file and is loaded from the driver's own directory; the provisioning tool is loaded as it
is (``load_tool``, VR4's dry run). A name the driver no longer defines raises ``LookupError``: the bench never
runs on a half-loaded driver.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import os
import sys
import threading
import time as _real_time
import types

_NATIVE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
_PROTOCOL = os.path.join(_NATIVE, "protocol")
if _PROTOCOL not in sys.path:
    sys.path.insert(0, _PROTOCOL)

import reference_paths  # noqa: E402

# Module-level constants of the driver node the bench reads (in the driver's own source order).
CONSTANTS = (
    "SERVO_IDS", "JOINT_NAMES", "HOME_JOINTS_RAD", "GRIPPER_OPEN_RAD", "TICKS_PER_REV", "CENTER_TICK",
    "RAD_PER_TICK", "JOINT_LIMITS_RAD", "LOOP_HZ", "BOOT_HOME_DURATION_S", "BOOT_HOME_VERIFY_TOL_RAD",
    "BOOT_TORQUE_ON_ATTEMPTS",
    "BOOT_TORQUE_ON_RETRY_S", "READ_FAIL_STOP_S", "WRITE_ACCELERATION", "GOAL_SPEED_CAP_STEPS",
    "SEED_SPEED_STEPS", "PRESENT_LOAD_FULLSCALE", "_DEFAULT_SIGNS", "GEOMETRY_SPEC", "N_ARM_JOINTS",
    "JOINT_SIGNS", "_DEFAULT_BOOT_POSITION_TOLERANCE_TICKS", "BOOT_POSITION_TOLERANCE_TICKS",
    "_DEFAULT_EDGE_REFUSE_MARGIN_TICKS", "_EDGE_MARGIN_MAX_TICKS", "EDGE_REFUSE_MARGIN_TICKS",
    "_DEFAULT_TORQUE_ABORT_ERROR_TICKS", "_TORQUE_ABORT_MIN_TICKS", "_TORQUE_ABORT_MAX_TICKS",
    "TORQUE_ABORT_ERROR_TICKS", "POST_ENERGISE_READ_ATTEMPTS", "_TORQUE_OFF_PAYLOAD", "FIRMWARE_SUSPECT_VERSIONS",
    "BOOT_PHYSICAL_REMEDY_DE", "PHYSICAL_TORQUE_REFUSALS", "_DEFAULT_GOAL_EDGE_MARGIN_TICKS",
    "_GOAL_EDGE_MARGIN_MAX_TICKS", "GOAL_EDGE_MARGIN_TICKS", "_DEFAULT_BOOT_HOME_FLOOR_TOL_M",
    "BOOT_HOME_FLOOR_TOL_M", "BOOT_HOME_FLOOR_REFUSAL_DE", "ARM_PROFILE", "SCENE_PROFILE_ENV",
    "TOWER_GLIDE_REFUSAL_DE", "TOWER_GLIDE_UNJUDGEABLE_DE", "TOWER_WINDOW_RAD", "TOWER_PULL_IN_SLACK_S",
    "TOWER_PULL_IN_POLL_S",
)
# Module-level functions of the driver node the constants above and the bench's composition need.
FUNCTIONS = (
    "_parse_signs", "_parse_boot_pos_tolerance", "_parse_edge_margin", "edge_parked_joints",
    "edge_refusal_message", "_parse_torque_abort_ticks", "wrong_way_joints", "wrong_way_abort_message",
    "post_energise_read_failure_message", "firmware_fingerprint_notes", "angular_resolution_note",
    "_parse_goal_edge_margin", "rad_to_tick", "tick_to_rad", "rad_to_command_tick", "interpolate_trajectory",
    "_parse_home_floor_tol", "boot_home_floor_decision", "_eeprom_window_rad", "tower_window_excess_ticks",
    "scene_profile_from_env", "tower_check_on", "tower_glide_from", "boot_home_tower_decision", "tower_fall",
    "build_boot_home",
)
# Methods of FeetechArmNode, extracted as plain functions (probe_bus is a staticmethod) and bound by the
# bench onto a stand-in ``self`` that carries exactly the attributes they touch.
METHODS = (
    "probe_bus", "_seed_goal_from_present_locked", "_verify_after_energise_locked", "set_torque",
    "_replace_trajectory", "_read_positions_once", "_reading_after_pull_in", "_read_tick",
    "_publish_joint_state", "_write_targets",
)
SCENE_SPLIT = "scene_split.py"   # the driver's sibling (stdlib at import time)


def _path(name: str) -> str:
    return reference_paths.abspath(reference_paths.PATHS[name])


def _load(path: str, module_name: str):
    loader_spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(loader_spec)
    loader_spec.loader.exec_module(module)
    return module


def fine_time():
    """The ``time`` module with ``monotonic`` the performance counter: the bench's clock (verifier finding RVQ-2). The
    bench PC runs Python 3.12 on Windows, where ``time.monotonic`` is GetTickCount64 and steps every 15.6 ms
    (gh-88494; 3.13 moved it to QueryPerformanceCounter); ``time.perf_counter`` is QueryPerformanceCounter there,
    monotonic and system-wide since 3.10, and CLOCK_MONOTONIC on Linux, the clock the product's driver has."""
    module = types.ModuleType("bench_fine_time")
    module.__dict__.update(vars(_real_time))
    module.monotonic, module.monotonic_ns = _real_time.perf_counter, _real_time.perf_counter_ns
    return module


def load_bus(time_module=None):
    """A fresh instance of the driver's bus module; its ``time`` is ``time_module``, by default ``fine_time()``."""
    module = _load(_path("DRIVER_BUS"), "_bench_feetech_bus")
    module.time = fine_time() if time_module is None else time_module
    return module


_GEOMETRY = None
_SCENE_SPLIT = None


def load_geometry():
    """The driver's whole-link box model and tower check (pure Python), loaded once."""
    global _GEOMETRY
    if _GEOMETRY is None:
        _GEOMETRY = _load(_path("DRIVER_GEOMETRY"), "_bench_feetech_geometry")
    return _GEOMETRY


def load_scene_split():
    global _SCENE_SPLIT
    if _SCENE_SPLIT is None:
        _SCENE_SPLIT = _load(os.path.join(os.path.dirname(_path("DRIVER_NODE")), SCENE_SPLIT), "_bench_scene_split")
    return _SCENE_SPLIT


_TOOL = None


def load_tool():
    """The provisioning tool as it is (loaded once). Its own ``sys.path`` insertion is undone."""
    global _TOOL
    if _TOOL is None:
        saved = list(sys.path)
        try:
            _TOOL = _load(_path("PROVISION_TOOL"), "_bench_provision_tool")
        finally:
            sys.path[:] = saved
    return _TOOL


class JointState:
    """The ``sensor_msgs/JointState`` the driver's publish builds (no rclpy on the bench)."""

    def __init__(self):
        self.header = types.SimpleNamespace(stamp=None)
        self.name, self.position, self.velocity, self.effort = [], [], [], []


def load_driver(fb, time_module=None, extra_methods=()) -> dict:
    """The driver node's ``CONSTANTS``, ``FUNCTIONS`` and ``METHODS`` (plus ``extra_methods``), executed in
    source order in a namespace of their own: ``fb`` = the bus module, ``time`` = ``time_module``
    (``fine_time()`` by default), an empty environment."""
    path = _path("DRIVER_NODE")
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    tree = ast.parse(source, filename=path)
    offline_os = types.SimpleNamespace(environ={}, path=os.path, getenv=lambda key, default=None: default)
    ns = {"math": math, "os": offline_os, "fb": fb, "fg": load_geometry(), "scene_split": load_scene_split(),
          "time": fine_time() if time_module is None else time_module, "threading": threading,
          "JointState": JointState, "__name__": "_bench_driver"}
    consts, functions, methods = set(CONSTANTS), set(FUNCTIONS), set(METHODS) | set(extra_methods)
    seen = set()

    def run(node):
        # The node itself is compiled (not its dedented text), so a traceback names the driver's real line.
        exec(compile(ast.Module([node], []), path, "exec"), ns)  # noqa: S102 (read-only, the driver's own code)

    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if targets & consts:
                run(node)
                seen |= targets & consts
        elif isinstance(node, ast.FunctionDef) and node.name in functions:
            run(node)
            seen.add(node.name)
        elif isinstance(node, ast.ClassDef) and node.name == "FeetechArmNode":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name in methods:
                    run(sub)        # probe_bus keeps its @staticmethod: a callable staticmethod object
                    seen.add(sub.name)
    missing = (consts | functions | methods) - seen
    if missing:
        raise LookupError(f"the driver node no longer defines {sorted(missing)}")
    return ns
