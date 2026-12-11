#!/usr/bin/env python3
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Writes and checks the rail-message fixture spec B's driver-parity test reads (spec C, C4-0R).

``native/tests/fixtures/rail_messages_v1.json`` holds REAL V1 rail messages: what today's producers
hand to ``/leader/joint_trajectory``, in the order they emit them. Spec B's B13
(``test_native_armlink_traj.py::DriverParity``, SPEC-B §8.6) reads it and never edits it.

Every message comes from running the checkout's own code; only the inputs (poses, a 25 fps take,
a policy action) are literals here:

- ``workflow_chunk`` / ``workflow_short`` / ``workflow_chunk_while_limp``:
  ``motion._publish_motion`` (``build_segment`` -> ``chunked_publish``) into the node's
  ``_trajectory_publisher``;
- ``replay_lead_in`` / ``replay_chunk``: ``handlers/trajectory.replay_trajectory`` (its
  ``resegment_trajectory`` and its own ``chunked_publish`` call); a chunk holding a lead-in
  waypoint is ``replay_lead_in``;
- ``manual_home_glide`` / ``hold_measured``: the node's ``_run_manual_home_glide`` with its real
  ``_plan_manual_home_legs`` (the route must come out ``direct``), once to the end and once stopped
  after its first chunk, which publishes ``_hold_follower_at_measured_pose``;
- ``inference_point``: ``DataConverter.set_action_duration_from_fps`` + ``tensor_array2joint_msgs``
  at 30 and 15 fps, with the plan's next row (the cloud tick) and without it (the end of a cloud
  plan, local inference);
- ``activation_home``: the driver's ``build_boot_home`` handed to ``_trajectory_publisher``.

The node's and the converter's methods and the driver's function and constants are loaded by AST
(those modules import ROS or cv_bridge at their top); ``trajectory_builder`` and the workflow
handlers are imported from the checkout. Numpy only: no ROS, no shim, no LeRobot. Message classes
are stand-ins local to this file. ``trajectory_builder``'s ``time`` is a fake clock that advances
on each sleep, so ``chunked_publish`` paces without waiting and nothing reads the wall clock.

The output is not bit-equal across platforms: the quintic's ``s ** k`` goes through the C
library's ``pow``, which differs in the last bit between macOS and glibc (spec C finding 59), and
within glibc on x86-64 between its FMA and SSE2 builds. ``--write`` therefore runs only on Linux
x86-64 glibc, the native-tests job's platform. ``--check`` decides by the result, never by the
platform: it reports ``"mode": "exact"`` when every float is bit-equal, wherever it runs, and when
one is not (``"mode": "ulp"``) a float may differ by ``max(2 * ulp(max(|a|, |b|)), ABS_FLOOR_RAD)``:
the difference comes from the last bit of a blend in [0, 1], so it scales with the move, not with
the position, and two ulps of a position near zero would refuse an honest difference. Under
``EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE=1``, which the native-tests job sets, a float that is not
bit-equal is a difference: there the committed bytes are reproduced bit for bit, and the job's
runner proves it, not a CPU flag read here (glibc may pick another ``pow`` whatever the flags say).
Integers, strings, booleans and the shape are compared exactly everywhere, and the file's text too
when every float is bit-equal. ``--check`` compares the entries only: the meta file's ``sources``
records the files as of the last ``--write``.

Usage (from the repository root):
    python native/tests/tools/make_rail_fixture.py --write
    python native/tests/tools/make_rail_fixture.py --check
"""

from __future__ import annotations

import argparse
import ast
import builtins
import hashlib
import importlib.util
import json
import math
import os
import platform
import sys
import textwrap
import threading
import types
from typing import Any, Dict, List

import numpy as np

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
FIXTURE = os.path.join(REPO, "native", "tests", "fixtures", "rail_messages_v1.json")
META = os.path.join(REPO, "native", "tests", "fixtures", "rail_messages_v1.meta.json")


def _reference_paths():
    """Spec B's one module naming today's reference files: C7-06's move of the driver changes
    only it (``test_native_reference_paths.py``)."""
    spec = importlib.util.spec_from_file_location(
        "reference_paths", os.path.join(REPO, "native", "protocol", "reference_paths.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_REFERENCE = _reference_paths()
SRV = _REFERENCE.abspath(_REFERENCE.SERVER_PACKAGE_PARENT)
PKG = _REFERENCE.abspath(_REFERENCE.SERVER_PACKAGE)
NODE_PY = _REFERENCE.abspath(_REFERENCE.SERVER_NODE)
CONVERTER_PY = _REFERENCE.abspath(_REFERENCE.DATA_CONVERTER)
DRIVER_PY = _REFERENCE.abspath(_REFERENCE.DRIVER_NODE)

PROFILE_ID = "v1_studio"
# Where a float is not bit-equal: the widest honest difference measured over every blend that
# differs between macOS and glibc, or between glibc's FMA and SSE2 builds (n in [2, 1200]), on V1
# moves between -1.9 and 1.9 rad was 7.1e-15 rad; one servo tick is 1.5e-3 rad.
ABS_FLOOR_RAD = 1e-12
# Set to 1 by the native-tests job: every float must be bit-equal there (the EDUBOTICS_REQUIRE_JAVAC
# rule: CI states the requirement, nothing infers it from the platform).
REQUIRE_EXACT_ENV = "EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE"

# ── The inputs (joint1 … joint5, RL_joint; radians) ─────────────────────────────────────────────
LIMP_POSE = (0.30, 2.10, 0.20, -1.00, 0.50, 0.10)        # where a limp arm lies at activation
HOME_OPEN = (0.0, 0.64, 0.64, 0.0, 0.0, 0.90)            # the V1's HOME, claw open
HOVER = (0.40, 1.10, 1.30, -0.80, 0.20, 0.90)
HOVER_CLOSED = (0.40, 1.10, 1.30, -0.80, 0.20, 0.05)
WORKFLOW_MOVE_S = 2.0                                    # a transit: two full chunks
GRIPPER_MOVE_S = 0.5                                     # a claw close: less than one chunk
TAKE_NAME = "Bewegung 1"
TAKE_FPS = 25
TAKE_POINTS = 60
TAKE_FROM = (-0.30, 0.90, 1.20, -0.60, 0.10, 0.05)
TAKE_TO = (0.50, 1.40, 0.90, -0.20, -0.30, 0.60)
TAKE_BOW = (0.0, 0.20, -0.15, 0.0, 0.10, 0.0)            # a curved path, not a straight line
INFERENCE_STATE = (0.10, 0.95, 1.05, -0.40, 0.10, 0.60)
INFERENCE_ACTION = (0.12, 0.97, 1.03, -0.41, 0.12, 0.55)  # the policy's float32 output
INFERENCE_NEXT_ACTION = (0.13, 0.98, 1.02, -0.42, 0.13, 0.53)  # the plan's next row
INFERENCE_FPS = (30, 15)
# Joint 4 is 1.88 rad from HOME: the glide is stretched to 3.525 s, 106 samples — one of the sample
# counts whose quintic differs between macOS and glibc, so the comparison off Linux meets a real
# difference.
MANUAL_HOME_START = (0.30, 1.20, 1.40, -1.88, 0.30, 0.40)
MANUAL_HOME_STOPPED_START = (-0.40, 1.60, 1.80, 0.50, -0.20, 0.30)


def _cpu_flags():
    try:
        with open("/proc/cpuinfo", encoding="ascii", errors="replace") as fh:
            for line in fh:
                if line.startswith("flags"):
                    return set(line.split(":", 1)[1].split())
    except OSError:
        pass
    return set()


def write_platform() -> bool:
    """Where ``--write`` runs: Linux x86-64 glibc, the native-tests job's platform. Whether its
    ``pow`` is the one the job's runners use is proven by the job's exact ``--check``."""
    return (sys.platform.startswith("linux") and platform.machine() == "x86_64"
            and platform.libc_ver()[0] == "glibc")


def platform_name() -> str:
    libc = " ".join(v for v in platform.libc_ver() if v) or "no glibc"
    fma = "+fma+avx2" if {"fma", "avx2"} <= _cpu_flags() else ""
    return (f"{platform.system()} {platform.machine()}{fma} {libc}, "
            f"Python {platform.python_version()}")


# ── Stand-in messages (the fields the producers set) ────────────────────────────────────────────
class Duration:
    def __init__(self, sec=0, nanosec=0):
        self.sec = sec
        self.nanosec = nanosec


class JointTrajectoryPoint:
    def __init__(self, positions=None, velocities=None, time_from_start=None):
        self.positions = list(positions or [])
        self.velocities = list(velocities or [])
        self.time_from_start = time_from_start if time_from_start is not None else Duration()


class JointTrajectory:
    def __init__(self, joint_names=None, points=None):
        self.joint_names = list(joint_names or [])
        self.points = list(points or [])


class Twist:
    pass


_TRAJECTORY_MSGS = types.SimpleNamespace(JointTrajectory=JointTrajectory,
                                         JointTrajectoryPoint=JointTrajectoryPoint)


def _import_with_stand_ins(name, globals=None, locals=None, fromlist=(), level=0):
    """``__import__`` for the AST-loaded methods: ``trajectory_msgs.msg`` is this file's
    stand-ins, everything else the real import (sys.modules is never touched)."""
    if name == "trajectory_msgs.msg" and level == 0:
        return _TRAJECTORY_MSGS
    return builtins.__import__(name, globals, locals, fromlist, level)


class FakeClock:
    """``trajectory_builder.time``: ``monotonic()`` is the sum of the sleeps so far."""

    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.now += max(0.0, float(seconds))


# ── Loading by AST ──────────────────────────────────────────────────────────────────────────────
def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _functions(path, names, cls=None, namespace=None):
    """The named functions (methods of ``cls``) of ``path``, exec'd verbatim into ``namespace``."""
    source = _read(path)
    tree = ast.parse(source)
    body = tree.body
    if cls is not None:
        found_cls = [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls]
        if not found_cls:
            raise SystemExit(f"{os.path.relpath(path, REPO)}: class {cls} not found")
        body = found_cls[0].body
    ns = namespace if namespace is not None else {}
    found = set()
    for node in body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            code = textwrap.dedent(ast.get_source_segment(source, node))
            exec(compile(code, path, "exec"), ns)  # noqa: S102 — the checkout's own source
            found.add(node.name)
    missing = set(names) - found
    if missing:
        raise SystemExit(f"{os.path.relpath(path, REPO)}: not found: {sorted(missing)}")
    return ns


def _constants(path, names):
    """Module-level literal constants of ``path`` (``ast.literal_eval``: a derived one fails)."""
    out = {}
    for node in ast.parse(_read(path)).body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id in names):
            out[node.targets[0].id] = ast.literal_eval(node.value)
    missing = set(names) - set(out)
    if missing:
        raise SystemExit(f"{os.path.relpath(path, REPO)}: constants not found: {sorted(missing)}")
    return out


# ── The fake node ───────────────────────────────────────────────────────────────────────────────
class _Logger:
    def __init__(self):
        self.lines = []

    def _log(self, msg, *args, **kwargs):
        self.lines.append(str(msg))

    info = warning = error = debug = _log


class _RailPublisher:
    """The node's ``_workflow_traj_publisher``: keeps every message in publish order."""

    def __init__(self):
        self.messages = []

    def publish(self, msg):
        self.messages.append(msg)


def _bind(node, ns, names):
    for name in names:
        setattr(node, name, types.MethodType(ns[name], node))


def _make_node(profile):
    globals_ = dict(_constants(NODE_PY, (
        "_TORQUE_ON_HOLD_TIME_FROM_START_S", "_COMMAND_RAIL_MATCH_WAIT_S",
        "_MANUAL_HOME_PEAK_RAD_S", "_MANUAL_HOME_MIN_DURATION_S",
        "_MANUAL_HOME_ALREADY_THERE_RAD")))
    globals_.update({"math": math, "time": FakeClock(),
                     "__builtins__": dict(vars(builtins), __import__=_import_with_stand_ins)})
    methods = ("_trajectory_publisher", "_hold_follower_at_measured_pose",
               "_wait_for_command_rail_subscriber", "_run_manual_home_glide",
               "_plan_manual_home_legs", "_profile_n")
    ns = _functions(NODE_PY, methods, cls="PhysicalAIServer", namespace=globals_)
    node = types.SimpleNamespace()
    node._arm_profile = profile
    # The V1 node's total_joint_order: its config's joint_order, the profile's joint names
    # (the test holds the fixture's names to the config).
    node.total_joint_order = list(profile.joint_names)
    node._workflow_traj_publisher = _RailPublisher()
    node.log = _Logger()
    node.get_logger = lambda: node.log
    _bind(node, ns, methods)
    ik = profile.build_ik()
    node._build_ik_solver = lambda: ik
    node._load_workflow_calibration = lambda: {}
    node._follower_joints_stale = lambda: False
    # The measured pose a hold reads: where the last published chunk left the arm.
    node.communicator = types.SimpleNamespace(
        get_latest_follower_joints=lambda: list(node._last_published_joints))
    # The arrival diagnostic after a finished glide reads the arm after 0.3 s; it publishes
    # nothing and only words the answer.
    node._manual_home_joints_off = lambda target: []
    node._manual_stop_event = threading.Event()
    node._manual_exit_gen = 1
    node.planned_legs = []
    plan = node._plan_manual_home_legs

    def _plan_and_keep(joints, quiet=False):
        legs = plan(joints, quiet)
        node.planned_legs.append(legs)
        return legs

    node._plan_manual_home_legs = _plan_and_keep
    return node


# ── The producers ───────────────────────────────────────────────────────────────────────────────
def _run(node, producer):
    """The rail messages ``producer()`` publishes."""
    rail = node._workflow_traj_publisher
    first = len(rail.messages)
    producer()
    return rail.messages[first:]


def _workflow_ctx(node, profile, **extra):
    ctx = types.SimpleNamespace(
        publisher=node._trajectory_publisher, should_stop=lambda: False,
        motion_lock=threading.RLock(), num_arm_joints=profile.num_arm_joints,
        velocity_limit_rad_s=profile.velocity_limit_rad_s, tempo=1.0, fixture_guard=None,
        zones=None, ik=node._build_ik_solver(), z_table=None, table_plane=None,
        code_language=None, log=node.log.info)
    for key, value in extra.items():
        setattr(ctx, key, value)
    return ctx


def _take():
    """A 25 fps Contract-B take, rounded like the recorder (1e-4 rad, 1 ms): a quadratic path,
    plain arithmetic only, so it is the same on every platform."""
    rows = []
    for k in range(TAKE_POINTS):
        u = k / (TAKE_POINTS - 1)
        q = [a + (b - a) * u + c * 4.0 * u * (1.0 - u)
             for a, b, c in zip(TAKE_FROM, TAKE_TO, TAKE_BOW)]
        rows.append([round(v, 4) for v in q] + [round(k / TAKE_FPS, 3)])
    return {"fps": TAKE_FPS, "points": rows}


def _labelled(messages, label, start_pose, torque_on=True):
    """``(producer, message, measured, torque_on)``: the first message is received at the
    motion's start pose, each later one where the previous message ended."""
    out = []
    measured = list(start_pose)
    for i, msg in enumerate(messages):
        out.append((label(i, msg) if callable(label) else label, msg, measured, torque_on))
        measured = list(msg.points[-1].positions)
    return out


def generate():
    """Every rail message, in the order the producers emit them, as fixture entries."""
    sys.path.insert(0, SRV)
    from physical_ai_server import robot_profiles
    from physical_ai_server.workflow import trajectory_builder as tb
    from physical_ai_server.workflow.handlers import motion
    from physical_ai_server.workflow.handlers import trajectory as replay

    profile = robot_profiles.ROBOT_PROFILES[PROFILE_ID]
    real_time = tb.time
    tb.time = FakeClock()
    try:
        node = _make_node(profile)
        out = []

        # activation_home: the driver's own glide from a limp pose, as the arm bridge sends it.
        driver = _constants(DRIVER_PY, ("HOME_JOINTS_RAD", "GRIPPER_OPEN_RAD", "LOOP_HZ",
                                        "BOOT_HOME_DURATION_S"))
        build_boot_home = _functions(DRIVER_PY, ("build_boot_home",), namespace=driver)[
            "build_boot_home"]
        msgs = _run(node, lambda: node._trajectory_publisher(build_boot_home(list(LIMP_POSE))))
        out += _labelled(msgs, "activation_home", LIMP_POSE)

        # workflow_chunk, workflow_short: a transit and a claw close of a program.
        ctx = _workflow_ctx(node, profile)
        msgs = _run(node, lambda: motion._publish_motion(ctx, list(HOME_OPEN), list(HOVER),
                                                         WORKFLOW_MOVE_S))
        out += _labelled(msgs, "workflow_chunk", HOME_OPEN)
        msgs = _run(node, lambda: motion._publish_motion(ctx, list(HOVER), list(HOVER_CLOSED),
                                                         GRIPPER_MOVE_S))
        out += _labelled(msgs, "workflow_short", HOVER)

        # replay_lead_in, replay_chunk: the „Bewegung" block on a recorded take.
        take = _take()
        ctx = _workflow_ctx(node, profile, trajectories={TAKE_NAME: take},
                            last_full_joints=list(HOVER_CLOSED))
        msgs = _run(node, lambda: replay.replay_trajectory(ctx, {"name": TAKE_NAME}))
        lead = tb.build_segment(list(HOVER_CLOSED), take["points"][0][:6],
                                max(0.0, float(replay.DEFAULT_LEAD_IN_S)),
                                velocity_limit=profile.velocity_limit_rad_s)
        # Every message after the first starts with the previous one's last point at t = 0
        # (chunked_publish's head, data-pipeline review D2); the replay's own points follow it.
        own = [m.points[1:] if i else m.points for i, m in enumerate(msgs)]
        published = [list(p.positions) for points in own for p in points]
        if published[:len(lead)] != [q for q, _t in lead]:
            raise SystemExit("the replay's first waypoints are not its lead-in")
        sizes = [len(points) for points in own]
        out += _labelled(msgs, lambda i, _m: ("replay_lead_in" if sum(sizes[:i]) < len(lead)
                                              else "replay_chunk"), HOVER_CLOSED)

        # inference_point: one policy action at each recording rate, with the plan's next row and
        # without it, as the converter builds them by default (EDUBOTICS_INFERENCE_NEXT_ROW unset).
        converter = _functions(CONVERTER_PY, ("set_action_duration_from_fps",
                                              "tensor_array2joint_msgs"), cls="DataConverter",
                               namespace={"JointTrajectory": JointTrajectory,
                                          "JointTrajectoryPoint": JointTrajectoryPoint,
                                          "Duration": Duration, "Twist": Twist,
                                          "Any": Any, "Dict": Dict, "List": List})
        for fps in INFERENCE_FPS:
            conv = types.SimpleNamespace(_action_duration_ns=None, _action_period_ns=None,
                                         _next_row=True)
            converter["set_action_duration_from_fps"](conv, fps)
            for next_row in (INFERENCE_NEXT_ACTION, None):
                msg = converter["tensor_array2joint_msgs"](
                    conv, np.array(INFERENCE_ACTION, dtype=np.float32),
                    {"leader": JointTrajectory},
                    {"joint_order.leader": list(node.total_joint_order)},
                    next_action=(None if next_row is None
                                 else np.array(next_row, dtype=np.float32)))["leader"]
                out += _labelled([msg], "inference_point", INFERENCE_STATE)

        # manual_home_glide: „Grundstellung" from a pose far from HOME, to the end.
        response = types.SimpleNamespace(success=False, joints=[], message="",
                                         world_x=0.0, world_y=0.0, world_z=0.0)
        msgs = _run(node, lambda: node._run_manual_home_glide(
            list(MANUAL_HOME_START), node._manual_exit_gen, response))
        _require_direct(node, MANUAL_HOME_START)
        if not response.success:
            raise SystemExit(f"the manual home glide did not finish: {response.message}")
        out += _labelled(msgs, "manual_home_glide", MANUAL_HOME_START)

        # hold_measured: the same glide stopped after its first chunk holds the measured pose.
        def _stop_after_first_chunk(msg, publish=node._workflow_traj_publisher.publish):
            publish(msg)
            node._manual_stop_event.set()

        node._workflow_traj_publisher.publish = _stop_after_first_chunk
        response = types.SimpleNamespace(success=False, joints=[], message="",
                                         world_x=0.0, world_y=0.0, world_z=0.0)
        msgs = _run(node, lambda: node._run_manual_home_glide(
            list(MANUAL_HOME_STOPPED_START), node._manual_exit_gen, response))
        del node._workflow_traj_publisher.publish
        node._manual_stop_event.clear()
        _require_direct(node, MANUAL_HOME_STOPPED_START)
        if len(msgs) != 2 or len(msgs[1].points) != 1:
            raise SystemExit("the stopped glide did not publish one chunk and one hold")
        out += _labelled(msgs, lambda i, _m: "manual_home_glide" if i == 0 else "hold_measured",
                         MANUAL_HOME_STOPPED_START)

        # workflow_chunk_while_limp: the program's first chunk again, received with the torque
        # off (hand-guiding); the driver drops it.
        ctx = _workflow_ctx(node, profile)
        msgs = _run(node, lambda: motion._publish_motion(ctx, list(HOME_OPEN), list(HOVER),
                                                         WORKFLOW_MOVE_S))
        out += _labelled(msgs[:1], "workflow_chunk_while_limp", HOME_OPEN, torque_on=False)
    finally:
        tb.time = real_time
    return [_entry(*item) for item in out]


def _require_direct(node, start):
    legs = node.planned_legs[-1]
    if len(legs) != 1 or list(legs[0][0]) != [float(v) for v in start]:
        raise SystemExit(f"the manual home route from {start} is not direct: {legs}")


def _float(v):
    if type(v) is not float:
        raise SystemExit(f"a producer published {type(v).__name__} {v!r}, not a float")
    return v


def _int(v):
    if type(v) is not int:
        raise SystemExit(f"a producer published {type(v).__name__} {v!r}, not an int")
    return v


def _entry(producer, msg, measured, torque_on):
    return {
        "producer": producer,
        "joint_names": [str(n) for n in msg.joint_names],
        "points": [{"positions": [_float(v) for v in p.positions],
                    "time_from_start": {"sec": _int(p.time_from_start.sec),
                                        "nanosec": _int(p.time_from_start.nanosec)}}
                   for p in msg.points],
        "measured_q_at_receipt": [_float(v) for v in measured],
        "torque_on": bool(torque_on),
    }


# ── The files ───────────────────────────────────────────────────────────────────────────────────
def render(entries):
    """The fixture's text: one entry per line, the brackets on lines of their own."""
    return "[\n" + ",\n".join(json.dumps(e, separators=(",", ":")) for e in entries) + "\n]\n"


def _sources():
    """Every checkout file a producer was loaded from, with its sha256."""
    paths = {NODE_PY, CONVERTER_PY, DRIVER_PY}
    for module in list(sys.modules.values()):
        path = getattr(module, "__file__", None)
        if path and os.path.abspath(path).startswith(PKG + os.sep):
            paths.add(os.path.abspath(path))
    out = {}
    for path in sorted(paths, key=lambda p: os.path.relpath(p, REPO)):
        with open(path, "rb") as fh:
            out[os.path.relpath(path, REPO).replace(os.sep, "/")] = hashlib.sha256(
                fh.read()).hexdigest()
    return out


def write(entries):
    counts = {}
    for e in entries:
        counts[e["producer"]] = counts.get(e["producer"], 0) + 1
    meta = {"v": 1, "generator": os.path.basename(__file__), "producers": counts,
            "sources": _sources()}
    os.makedirs(os.path.dirname(FIXTURE), exist_ok=True)
    with open(FIXTURE, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(entries))
    with open(META, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(meta, indent=2) + "\n")


def _compare(got, want, path, bit_for_bit, stats):
    """The first difference between two parsed JSON values, or None. A float that is not
    bit-equal is counted, and is a difference when ``bit_for_bit`` or beyond the tolerance."""
    if type(got) is not type(want):
        return f"{path}: {type(got).__name__} {got!r} != {type(want).__name__} {want!r}"
    if isinstance(got, dict):
        if list(got) != list(want):
            return f"{path}: keys {list(got)} != {list(want)}"
        for key in got:
            diff = _compare(got[key], want[key], f"{path}.{key}", bit_for_bit, stats)
            if diff:
                return diff
        return None
    if isinstance(got, list):
        if len(got) != len(want):
            return f"{path}: length {len(got)} != {len(want)}"
        for i, (a, b) in enumerate(zip(got, want)):
            diff = _compare(a, b, f"{path}[{i}]", bit_for_bit, stats)
            if diff:
                return diff
        return None
    if isinstance(got, float):
        stats["floats"] += 1
        if got.hex() == want.hex():
            return None
        stats["floats_not_bit_equal"] += 1
        ulp = math.ulp(max(abs(got), abs(want)))
        ulps = abs(got - want) / ulp
        stats["max_ulps"] = max(stats["max_ulps"], ulps)
        if bit_for_bit or not abs(got - want) <= max(2 * ulp, ABS_FLOOR_RAD):
            return f"{path}: {got!r} != {want!r} ({ulps:.2f} ulp)"
        return None
    if got != want:
        return f"{path}: {got!r} != {want!r}"
    return None


def check(entries):
    """0 when the regenerated entries equal the file (see the module docstring), else 1."""
    required = os.environ.get(REQUIRE_EXACT_ENV) == "1"
    try:
        with open(FIXTURE, encoding="utf-8") as fh:
            text = fh.read()
    except FileNotFoundError:
        print(f"{os.path.relpath(FIXTURE, REPO)} is missing: run --write on Linux x86-64 glibc",
              file=sys.stderr)
        return 1
    stats = {"floats": 0, "floats_not_bit_equal": 0, "max_ulps": 0.0}
    diff = _compare(entries, json.loads(text), "entries", required, stats)
    exact = stats["floats_not_bit_equal"] == 0
    if diff is None and exact and render(entries) != text:
        diff = "the file's text is not what --write writes for these entries"
    if diff is not None and not exact and required:
        diff += f"; {REQUIRE_EXACT_ENV}=1 requires every float bit for bit"
    report = {"result": "equal" if diff is None else "different",
              "mode": "exact" if exact else "ulp", "exact_required": required,
              "platform": platform_name(), "entries": len(entries), **stats}
    if diff is not None:
        print(f"rail fixture differs from its producers: {diff}", file=sys.stderr)
    print(json.dumps(report))
    return 0 if diff is None else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true", help="regenerate both files")
    mode.add_argument("--check", action="store_true", help="compare the file with the producers")
    args = parser.parse_args(argv)
    if args.write and not write_platform():
        print(f"--write runs on Linux x86-64 glibc only (this is {platform_name()}): the "
              "quintic's pow differs in the last bit elsewhere", file=sys.stderr)
        return 2
    entries = generate()
    if args.write:
        write(entries)
        print(f"wrote {len(entries)} entries on {platform_name()}")
        return 0
    return check(entries)


if __name__ == "__main__":
    sys.exit(main())
