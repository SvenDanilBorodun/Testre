# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Read-only access to today's V1 driver, its bus module and the provisioning tool: the oracle.

The guard-vector generator and the lockstep tests take every expected value from the files
``reference_paths.py`` names, never from a copy. The driver node imports rclpy, so it is not
imported: its module-level constants and the pure functions the vectors need are taken from
its source by AST and executed in order in a namespace of their own (the way the driver's own
deps-free unit test loads it), with an EMPTY environment, so the env knobs of the driver
resolve to their defaults whatever the machine's environment says. The bus module and the
provisioning tool's literals need nothing beyond the standard library.

Nothing here writes to those files or changes them; stdlib only.
"""

from __future__ import annotations

import ast
import importlib.util
import math
import os
import sys
import textwrap
import threading
import time
import types

_HERE = os.path.dirname(os.path.abspath(__file__))
_PROTOCOL = os.path.dirname(_HERE)
if _PROTOCOL not in sys.path:
    sys.path.insert(0, _PROTOCOL)

import reference_paths  # noqa: E402

# Module-level constants of the driver node executed for the vectors and the lockstep (in the
# driver's own source order; a name missing here that a listed assignment needs fails loudly).
DRIVER_CONSTANTS = (
    "SERVO_IDS", "JOINT_NAMES", "HOME_JOINTS_RAD", "GRIPPER_OPEN_RAD", "TICKS_PER_REV", "CENTER_TICK",
    "RAD_PER_TICK", "JOINT_LIMITS_RAD", "LOOP_HZ", "BOOT_TORQUE_ON_ATTEMPTS", "BOOT_TORQUE_ON_RETRY_S",
    "READ_FAIL_STOP_S", "WRITE_ACCELERATION", "GOAL_SPEED_CAP_STEPS", "SEED_SPEED_STEPS",
    "PRESENT_LOAD_FULLSCALE", "_DEFAULT_SIGNS", "JOINT_SIGNS",
    "_DEFAULT_BOOT_POSITION_TOLERANCE_TICKS", "BOOT_POSITION_TOLERANCE_TICKS",
    "_DEFAULT_EDGE_REFUSE_MARGIN_TICKS", "_EDGE_MARGIN_MAX_TICKS", "EDGE_REFUSE_MARGIN_TICKS",
    "_DEFAULT_TORQUE_ABORT_ERROR_TICKS", "_TORQUE_ABORT_MIN_TICKS", "_TORQUE_ABORT_MAX_TICKS",
    "TORQUE_ABORT_ERROR_TICKS", "POST_ENERGISE_READ_ATTEMPTS", "FIRMWARE_SUSPECT_VERSIONS",
    "BOOT_PHYSICAL_REMEDY_DE", "PHYSICAL_TORQUE_REFUSALS", "_DEFAULT_GOAL_EDGE_MARGIN_TICKS",
    "_GOAL_EDGE_MARGIN_MAX_TICKS", "GOAL_EDGE_MARGIN_TICKS", "_DEFAULT_BOOT_HOME_FLOOR_TOL_M",
    "ARM_PROFILE",
)
# Module-level functions of the driver node the above and the boot probe need.
DRIVER_FUNCTIONS = (
    "_parse_signs", "_parse_boot_pos_tolerance", "_parse_edge_margin", "edge_parked_joints",
    "edge_refusal_message", "_parse_torque_abort_ticks", "firmware_fingerprint_notes",
    "angular_resolution_note", "_parse_goal_edge_margin",
)
# Methods of FeetechArmNode extracted as plain functions (probe_bus is a staticmethod).
DRIVER_METHODS = ("probe_bus",)


def path_of(name: str) -> str:
    """The absolute path of a reference file by its ``reference_paths`` name."""
    return reference_paths.abspath(reference_paths.PATHS[name])


def _source(name: str) -> str:
    with open(path_of(name), encoding="utf-8") as fh:
        return fh.read()


_BUS = None


def load_bus():
    """The bus module itself (standard library only at import time), loaded once from its path."""
    global _BUS
    if _BUS is None:
        path = path_of("DRIVER_BUS")
        spec = importlib.util.spec_from_file_location("_native_ref_feetech_bus", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _BUS = module
    return _BUS


def _offline_os():
    """An ``os`` stand-in for the driver's namespace: the real path functions, an empty environment."""
    return types.SimpleNamespace(environ={}, path=os.path, getenv=lambda key, default=None: default)


_DRIVER = None


def load_driver() -> dict:
    """The driver node's listed constants and functions, executed in source order (cached)."""
    global _DRIVER
    if _DRIVER is not None:
        return _DRIVER
    path = path_of("DRIVER_NODE")
    source = _source("DRIVER_NODE")
    tree = ast.parse(source, filename=path)
    ns = {
        "math": math, "os": _offline_os(), "fb": load_bus(), "time": time, "threading": threading,
        "__name__": "_native_ref_driver",
    }
    consts, functions, methods = set(DRIVER_CONSTANTS), set(DRIVER_FUNCTIONS), set(DRIVER_METHODS)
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
    _DRIVER = ns
    return ns


def driver_assignment_names() -> list:
    """Every module-level name the driver node assigns, in source order."""
    names = []
    for node in ast.parse(_source("DRIVER_NODE")).body:
        if isinstance(node, ast.Assign):
            names += [t.id for t in node.targets if isinstance(t, ast.Name)]
    return names


def tool_tree() -> ast.Module:
    """The provisioning tool's AST (its literals and its ``provision`` body are read, never run)."""
    return ast.parse(_source("PROVISION_TOOL"), filename=path_of("PROVISION_TOOL"))


def tool_literal(name: str):
    """A module-level literal of the provisioning tool (``ast.literal_eval``; refuses an expression)."""
    for node in tool_tree().body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in node.targets):
            return ast.literal_eval(node.value)
    raise LookupError(f"the provisioning tool defines no {name}")


def tool_provision_writes() -> list:
    """Every register write of the tool's ``provision``, in source order: ``(address, size, value)``.

    ``_write_verify_u8``/``_write_verify_u16`` write 1 or 2 bytes at their third argument;
    ``bus.write(sid, ADDR, data)`` writes ``len(data)`` bytes (a ``b'…'`` literal or
    ``fb.le16(…)``). ``value`` is the literal written, or None when it is computed. The address
    is a ``fb.REG_*`` name resolved through the bus module.
    """
    fb = load_bus()
    provision = next(n for n in tool_tree().body if isinstance(n, ast.FunctionDef) and n.name == "provision")

    def address(node):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "fb":
            return getattr(fb, node.attr)
        raise ValueError(f"unexpected register expression {ast.unparse(node)}")

    def literal(node):
        try:
            return ast.literal_eval(node)
        except ValueError:
            return None

    writes = []
    for node in ast.walk(provision):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in ("_write_verify_u8", "_write_verify_u16"):
            size = 1 if func.id.endswith("u8") else 2
            writes.append((node.lineno, address(node.args[2]), size, literal(node.args[3])))
        elif isinstance(func, ast.Attribute) and func.attr == "write" and isinstance(func.value, ast.Name) \
                and func.value.id == "bus":
            data = node.args[2]
            if isinstance(data, ast.Constant) and isinstance(data.value, bytes):
                size, value = len(data.value), (data.value[0] if len(data.value) == 1 else None)
            elif isinstance(data, ast.Call) and ast.unparse(data.func) == "fb.le16":
                size, value = 2, None
            else:
                raise ValueError(f"unexpected write payload {ast.unparse(data)}")
            writes.append((node.lineno, address(node.args[1]), size, value))
    return [w[1:] for w in sorted(writes)]


class ProbeBus:
    """A bus the driver's ``probe_bus`` reads a register snapshot from.

    ``servos`` maps servo id → {slot name: value}, ``value`` -1 = that read gets no reply
    (the driver's ``FeetechBusError``, whose text names the register, so the oracle can read
    which read failed from the driver's own message). ``slots`` is the fingerprint slot table
    ``(name, address, size)``: a read the table does not name is an error, so a driver that
    starts reading another register cannot pass silently.
    """

    def __init__(self, servos, slots):
        self.servos = servos
        self.by_register = {(addr, size): name for name, addr, size in slots if size}
        self.reads = []

    def ping(self, sid, timeout_s=None):
        return self.servos[sid]["ping"] == 1

    def read(self, sid, addr, length):
        fb = load_bus()
        name = self.by_register.get((addr, length))
        if name is None:
            raise AssertionError(f"the driver read register {addr} ({length} B), which no fingerprint slot names")
        self.reads.append((sid, name))
        value = self.servos[sid][name]
        if value < 0:
            raise fb.FeetechBusError(f"no reply to READ of register {addr}")
        return 0, bytes([value & 0xFF, (value >> 8) & 0xFF][:length])

    def read_u16(self, sid, addr):
        _error, data = self.read(sid, addr, 2)
        return load_bus().from_le16(data[0], data[1])


class _Notes:
    """A logger for the driver's non-fatal probe findings (kept, never printed)."""

    def __init__(self):
        self.lines = []

    def warning(self, text):
        self.lines.append(text)


def run_probe(servos, slots):
    """The driver's ``probe_bus`` verdict on a register snapshot: ``(ok, message, notes)``."""
    notes = _Notes()
    ok, message = load_driver()["probe_bus"](ProbeBus(servos, slots), logger=notes)
    return ok, message, notes.lines
