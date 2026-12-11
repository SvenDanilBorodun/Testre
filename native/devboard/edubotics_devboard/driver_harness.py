# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Today's V1 driver node and provisioning tool, unchanged, on a simulated clock (spec B, B06; dev/CI only).

The files are the ones ``native/protocol/reference_paths.py`` names and are only read. The bus module
is loaded afresh per harness with the harness clock's ``time`` stand-in as its ``time``; the driver
node (which imports rclpy) is not imported: its constants, functions and the methods of
``FeetechArmNode`` this package exercises are taken from its source by AST and executed in a
namespace of their own — with that clock, that bus module, an EMPTY environment (every env knob at
its default) and a stand-in for the one ROS message type ``_publish_joint_state`` builds — the way the
driver's own deps-free unit test and ``native/protocol/vectors/driver_ref.py`` load it. The methods
are bound onto ``DriverNode``, a stand-in carrying exactly the attributes they touch. The
provisioning tool imports its bus module by name and runs as it is; only the ``bus`` it is handed
lives on the harness clock.
"""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import math
import os
import sys
import textwrap
import threading
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROTOCOL = os.path.abspath(os.path.join(_HERE, "..", "..", "protocol"))
_VECTORS = os.path.join(_PROTOCOL, "vectors")
for _p in (_PROTOCOL, _VECTORS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import driver_ref  # noqa: E402  (the guard vectors' list of the driver's oracle names)
import reference_paths  # noqa: E402

# Beyond the guard vectors' names: what the torque choke point, the read loop and the publish need.
EXTRA_CONSTANTS = ("_TORQUE_OFF_PAYLOAD",)
EXTRA_FUNCTIONS = ("wrong_way_abort_message", "post_energise_read_failure_message", "interpolate_trajectory")
# Methods of FeetechArmNode bound onto DriverNode; probe_bus (a staticmethod) is extracted beside them.
# ``_trajectory_cb`` and ``_write_targets``: the command rail, the oracle of the arm link's rail (B13).
NODE_METHODS = ("_seed_goal_from_present_locked", "_verify_after_energise_locked", "set_torque",
                "_replace_trajectory", "_read_loop", "_read_tick", "_publish_joint_state", "_trajectory_cb",
                "_write_targets")
METHODS = ("probe_bus",) + NODE_METHODS


def _path(name: str) -> str:
    return reference_paths.abspath(reference_paths.PATHS[name])


def _load_module(name: str, module_name: str, time_module=None):
    loader_spec = importlib.util.spec_from_file_location(module_name, _path(name))
    module = importlib.util.module_from_spec(loader_spec)
    loader_spec.loader.exec_module(module)
    if time_module is not None:
        module.time = time_module
    return module


def load_bus(time_module):
    """A fresh instance of the bus module whose ``time`` is ``time_module``."""
    return _load_module("DRIVER_BUS", "_devboard_ref_feetech_bus", time_module)


_PLAIN_BUS = None


def plain_bus_module():
    """The bus module exactly as it is (the real clock), loaded once."""
    global _PLAIN_BUS
    if _PLAIN_BUS is None:
        _PLAIN_BUS = _load_module("DRIVER_BUS", "_devboard_ref_feetech_bus_plain")
    return _PLAIN_BUS


class _JointState:
    """The ``sensor_msgs/JointState`` the driver's publish builds (no rclpy here)."""

    def __init__(self):
        self.header = types.SimpleNamespace(stamp=None)
        self.name, self.position, self.velocity, self.effort = [], [], [], []


def load_driver(fb, time_module) -> dict:
    """The driver node's oracle names and ``METHODS``, executed in source order in a namespace of
    their own: ``fb`` = the bus module, ``time`` = ``time_module``, an empty environment."""
    path = _path("DRIVER_NODE")
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    tree = ast.parse(source, filename=path)
    offline_os = types.SimpleNamespace(environ={}, path=os.path, getenv=lambda key, default=None: default)
    ns = {"math": math, "os": offline_os, "fb": fb, "time": time_module, "threading": threading,
          "JointState": _JointState, "__name__": "_devboard_ref_driver"}
    consts = set(driver_ref.DRIVER_CONSTANTS) | set(EXTRA_CONSTANTS)
    functions = set(driver_ref.DRIVER_FUNCTIONS) | set(EXTRA_FUNCTIONS)
    methods = set(METHODS)
    seen = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets = {t.id for t in node.targets if isinstance(t, ast.Name)}
            if targets & consts:
                exec(compile(ast.Module([node], []), path, "exec"), ns)  # noqa: S102 (read-only oracle)
                seen |= targets & consts
        elif isinstance(node, ast.FunctionDef) and node.name in functions:
            exec(compile(textwrap.dedent(ast.get_source_segment(source, node)), path, "exec"), ns)  # noqa: S102
            seen.add(node.name)
        elif isinstance(node, ast.ClassDef) and node.name == "FeetechArmNode":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name in methods:
                    exec(compile(textwrap.dedent(ast.get_source_segment(source, sub)), path, "exec"), ns)  # noqa: S102
                    seen.add(sub.name)
    missing = (consts | functions | methods) - seen
    if missing:
        raise LookupError(f"the driver node no longer defines {sorted(missing)}")
    return ns


_TOOL = None


def load_tool():
    """The provisioning tool as it is (loaded once). Its own ``sys.path`` insertion is undone."""
    global _TOOL
    if _TOOL is None:
        saved = list(sys.path)
        try:
            _TOOL = _load_module("PROVISION_TOOL", "_devboard_ref_provision_tool")
        finally:
            sys.path[:] = saved
    return _TOOL


class _Logger:
    def __init__(self, node):
        self._node = node

    def error(self, text):
        self._node.errors.append(text)

    def warning(self, text):
        self._node.warnings.append(text)

    def info(self, text):
        self._node.infos.append(text)


class _Clock:
    def __init__(self, time_module):
        self._time = time_module

    def now(self):
        stamp = self._time.monotonic()
        return types.SimpleNamespace(to_msg=lambda: stamp)


class _Publisher:
    def __init__(self, sink):
        self._sink = sink

    def publish(self, msg):
        self._sink.append(msg)


class _StopAt:
    """``self._stop`` of the read loop: set once the clock reaches ``until_s``."""

    def __init__(self, time_module, until_s):
        self._time, self._until = time_module, until_s

    def is_set(self):
        return self._time.monotonic() >= self._until


class DriverNodeBase:
    """The attributes of ``FeetechArmNode`` its extracted methods read and write (no rclpy, no threads
    of its own); the methods themselves are bound by ``DriverHarness`` from the driver's source."""

    def __init__(self, harness, bus, torque_on=False, bus_fault=False):
        self._time = harness.time
        self._bus = bus
        self._bus_lock = threading.Lock()
        self._stop = _StopAt(harness.time, math.inf)
        self._torque_on = bool(torque_on)
        self._torque_refusal = None
        self._last_positions = None
        self._traj_lock = threading.Lock()
        self._traj_points = []
        self._traj_start = 0.0
        self._traj_gen = 0
        self._error_log_last = {}
        self._read_fail_since = None
        self._bus_fault = bool(bus_fault)
        self._limp_log_last = 0.0
        self._fault_log_last = 0.0
        self.errors, self.warnings, self.infos, self.published = [], [], [], []
        self._logger = _Logger(self)
        self._clock = _Clock(harness.time)
        self._joint_pub = _Publisher(self.published)

    def get_logger(self):
        return self._logger

    def get_clock(self):
        return self._clock

    def run_read_loop(self, until_s: float) -> None:
        """The driver's own ``_read_loop`` until the clock reaches ``until_s`` (seconds)."""
        self._stop = _StopAt(self._time, until_s)
        self._read_loop()


class _Notes:
    def __init__(self):
        self.lines = []

    def warning(self, text):
        self.lines.append(text)


class DriverHarness:
    """The driver's bus module, its node's methods and the provisioning tool on one clock."""

    def __init__(self, clock):
        self.clock = clock
        self.time = clock.time_module()
        self.fb = load_bus(self.time)
        self.ns = load_driver(self.fb, self.time)
        self.Node = type("DriverNode", (DriverNodeBase,), {name: self.ns[name] for name in NODE_METHODS})

    def open_bus(self, target, timeout_s: float = 0.02):
        """The bus module's ``FeetechBus`` over ``target`` (a ``SimBus`` or a reply serial), opened
        through its own constructor with ``serial_factory``."""
        return self.fb.FeetechBus("sim", timeout_s=timeout_s, serial_factory=target.serial_factory())

    def probe(self, bus):
        """The driver's ``probe_bus``: ``(ok, message, notes)``, the notes its logger received."""
        notes = _Notes()
        ok, message = self.ns["probe_bus"](bus, logger=notes)
        return ok, message, notes.lines

    def node(self, bus, torque_on=False, bus_fault=False):
        return self.Node(self, bus, torque_on=torque_on, bus_fault=bus_fault)

    def provision(self, bus, serial: str = "V1-SIM"):
        """``provision(bus, serial, signs, spec)`` of the provisioning tool for the V1 with the
        design's signs (all +1, D-B9): ``(record, printed output)``. A failure propagates with the
        printed output attached as a note."""
        tool = load_tool()
        arm_spec = tool.apply_arm_spec("v1")
        signs = (1,) * len(tool.SERVO_IDS)
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                record = tool.provision(bus, serial, signs, arm_spec)
        except BaseException as exc:  # SystemExit included: the tool's refusals
            exc.add_note(out.getvalue())
            raise
        return record, out.getvalue()
