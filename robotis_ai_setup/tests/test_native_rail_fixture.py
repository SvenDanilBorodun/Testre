# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rail-message fixture spec B's driver-parity test reads (spec C, C4-0R).

``native/tests/fixtures/rail_messages_v1.json`` holds what today's producers hand to
``/leader/joint_trajectory`` on the V1, produced by ``native/tests/tools/make_rail_fixture.py``
running those producers and never typed by hand. Spec B's B13 (``DriverParity``, SPEC-B §8.6)
reads it strictly; this test holds it to that shape and to its producers:

1. ``--check`` regenerates every entry and finds it equal to the file — floats bit for bit on
   Linux x86-64 glibc with FMA and AVX2 (where ``--write`` runs and CI checks), within the tool's
   tolerance elsewhere, because the C library's ``pow`` differs in the last bit between
   platforms (spec C finding 59);
2. every entry has exactly the five keys, six finite measured values and integer times;
3. every producer of the spec's table occurs, with the three kinds B13 requires;
4. today's V1 driver's own ``_trajectory_cb`` installs every torqued entry and drops the limp one;
5. the tool and this test carry the EduBotics header.

The tool runs in a child interpreter, so the server package it imports and its fake clock never
reach the other tests of this process.
"""

from __future__ import annotations

import ast
import json
import math
import os
import platform
import re
import subprocess
import sys
import textwrap
import time
import types
import unittest

import yaml

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
if _PROTOCOL not in sys.path:
    sys.path.insert(0, _PROTOCOL)

import reference_paths  # noqa: E402

_FIXTURE = os.path.join(_REPO, "native", "tests", "fixtures", "rail_messages_v1.json")
_META = os.path.join(_REPO, "native", "tests", "fixtures", "rail_messages_v1.meta.json")
_TOOL = os.path.join(_REPO, "native", "tests", "tools", "make_rail_fixture.py")
_DRIVER = reference_paths.abspath(reference_paths.DRIVER_NODE)
_V1_CONFIG = os.path.join(_REPO, "physical_ai_tools", "physical_ai_server", "config",
                          "v1_studio_config.yaml")

KEYS = ("producer", "joint_names", "points", "measured_q_at_receipt", "torque_on")
# The spec's producer table (SPEC-C appendix, C4-0R), in its order.
PRODUCERS = ("workflow_chunk", "workflow_short", "replay_lead_in", "replay_chunk",
             "manual_home_glide", "hold_measured", "inference_point", "activation_home",
             "workflow_chunk_while_limp")
HEADER = [
    "# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.\n",
    "#\n",
    "# Proprietary and confidential. Licensed under the EduBotics End-User\n",
    "# Licence Agreement; see LICENSE at the repository root.\n",
]


def _bit_exact_platform() -> bool:
    """Where the fixture's floats are exact: Linux x86-64 glibc on a CPU with FMA and AVX2, for
    which glibc picks the ``pow`` the python-tests job's runners use (its SSE2 build differs in
    the last bit too)."""
    flags = set()
    try:
        with open("/proc/cpuinfo", encoding="ascii", errors="replace") as fh:
            for line in fh:
                if line.startswith("flags"):
                    flags = set(line.split(":", 1)[1].split())
                    break
    except OSError:
        pass
    return (sys.platform.startswith("linux") and platform.machine() == "x86_64"
            and platform.libc_ver()[0] == "glibc" and {"fma", "avx2"} <= flags)


def _load_fixture():
    with open(_FIXTURE, encoding="utf-8") as fh:
        return json.load(fh)


def _driver_namespace():
    """Today's V1 driver's ``_trajectory_cb`` and the constants it reads, extracted by AST."""
    with open(_DRIVER, encoding="utf-8") as fh:
        source = fh.read()
    tree = ast.parse(source)
    constants = ("JOINT_NAMES", "HOME_JOINTS_RAD", "GRIPPER_OPEN_RAD")
    ns = {"math": math, "time": time, "JointTrajectory": object}
    found = set()
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id in constants):
            exec(compile(ast.Module([node], []), _DRIVER, "exec"), ns)  # noqa: S102
            found.add(node.targets[0].id)
        if isinstance(node, ast.ClassDef) and node.name == "FeetechArmNode":
            for sub in node.body:
                if isinstance(sub, ast.FunctionDef) and sub.name == "_trajectory_cb":
                    code = textwrap.dedent(ast.get_source_segment(source, sub))
                    exec(compile(code, _DRIVER, "exec"), ns)  # noqa: S102
                    found.add(sub.name)
    missing = {*constants, "_trajectory_cb"} - found
    if missing:
        raise AssertionError(f"not found in the driver: {sorted(missing)}")
    return ns


class _DriverStub:
    """The driver's state ``_trajectory_cb`` reads, with the entry's torque and measured pose."""

    def __init__(self, measured, torque_on):
        self._torque_on = torque_on
        self._bus_fault = False
        self._last_positions = list(measured)
        self._limp_log_last = 0.0
        self._fault_log_last = 0.0
        self.installed = []
        self.warnings = []

    def get_logger(self):
        return types.SimpleNamespace(warning=self.warnings.append)

    def _replace_trajectory(self, points, start_mono=None):
        self.installed.append(points)


def _as_msg(entry):
    return types.SimpleNamespace(
        joint_names=list(entry["joint_names"]),
        points=[types.SimpleNamespace(
            positions=list(p["positions"]),
            time_from_start=types.SimpleNamespace(**p["time_from_start"]))
            for p in entry["points"]])


class RailFixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = _load_fixture()

    def test_the_fixture_is_what_the_producers_emit(self):
        # (1) The producers regenerate the file. The tool decides the comparison from the
        # platform; the mode it reports must be the one this platform calls for.
        proc = subprocess.run([sys.executable, _TOOL, "--check"], capture_output=True,
                              text=True, timeout=600, check=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(report["result"], "equal")
        self.assertEqual(report["mode"], "exact" if _bit_exact_platform() else "ulp")
        self.assertEqual(report["entries"], len(self.entries))
        if report["mode"] == "exact":
            self.assertEqual(report["floats_not_bit_equal"], 0)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            # The python-tests job is where the floats are compared bit for bit; a runner that
            # cannot do it would leave the exact check run nowhere.
            self.assertEqual(report["mode"], "exact", report["platform"])

    def test_the_file_is_in_the_tools_own_layout(self):
        # One entry per line, compact separators, the brackets on lines of their own: the
        # layout --write produces, so a hand edit that re-formats the file shows.
        with open(_FIXTURE, encoding="utf-8") as fh:
            text = fh.read()
        lines = [json.dumps(e, separators=(",", ":")) for e in self.entries]
        expected = "[\n" + ",\n".join(lines) + "\n]\n"
        self.assertEqual(text, expected)

    def test_every_entry_has_exactly_the_five_keys_and_integer_times(self):
        # (2) The shape of SPEC-B §8.6, which B13's reader takes and nothing else.
        self.assertIsInstance(self.entries, list)
        self.assertTrue(self.entries, "the fixture must not be empty")
        for i, entry in enumerate(self.entries):
            with self.subTest(entry=i):
                self.assertIsInstance(entry, dict)
                self.assertEqual(list(entry), list(KEYS))
                self.assertIs(type(entry["producer"]), str)
                self.assertTrue(entry["producer"])
                self.assertIsInstance(entry["joint_names"], list)
                for name in entry["joint_names"]:
                    self.assertIs(type(name), str)
                q = entry["measured_q_at_receipt"]
                self.assertIsInstance(q, list)
                self.assertEqual(len(q), 6)
                for v in q:
                    self.assertIs(type(v), float)
                    self.assertTrue(math.isfinite(v))
                self.assertIs(type(entry["torque_on"]), bool)
                self.assertIsInstance(entry["points"], list)
                for j, point in enumerate(entry["points"]):
                    self.assertEqual(list(point), ["positions", "time_from_start"], (i, j))
                    self.assertIsInstance(point["positions"], list)
                    for v in point["positions"]:
                        self.assertIs(type(v), float, (i, j))
                        self.assertTrue(math.isfinite(v), (i, j))
                    t = point["time_from_start"]
                    self.assertEqual(list(t), ["sec", "nanosec"], (i, j))
                    self.assertIs(type(t["sec"]), int, (i, j))
                    self.assertIs(type(t["nanosec"]), int, (i, j))
                    self.assertGreaterEqual(t["sec"], 0, (i, j))
                    self.assertTrue(0 <= t["nanosec"] < 10 ** 9, (i, j))

    def test_every_producer_and_every_parity_kind_occurs(self):
        # (3) The spec's table, and the three kinds B13's reader requires.
        seen = [e["producer"] for e in self.entries]
        self.assertEqual(set(seen), set(PRODUCERS))
        self.assertTrue(any(len(e["points"]) > 60 for e in self.entries),
                        "no message over 60 points (the APPEND path)")
        self.assertGreaterEqual(sum(len(e["points"]) == 1 for e in self.entries), 2,
                                "fewer than two single-point messages")
        self.assertTrue(any(e["torque_on"] is False for e in self.entries),
                        "no message received with the torque off")
        limp = [e["producer"] for e in self.entries if e["torque_on"] is False]
        self.assertEqual(limp, ["workflow_chunk_while_limp"])

    def test_the_driver_installs_every_torqued_entry_and_drops_the_limp_one(self):
        # (4) Today's driver, its own callback, on each entry as received.
        ns = _driver_namespace()
        names = list(ns["JOINT_NAMES"])
        for i, entry in enumerate(self.entries):
            with self.subTest(entry=i, producer=entry["producer"]):
                stub = _DriverStub(entry["measured_q_at_receipt"], entry["torque_on"])
                ns["_trajectory_cb"](stub, _as_msg(entry))
                if not entry["torque_on"]:
                    self.assertEqual(stub.installed, [])
                    continue
                self.assertEqual(len(stub.installed), 1, stub.warnings)
                installed = stub.installed[0]
                self.assertEqual(len(installed), len(entry["points"]))
                # Every V1 producer publishes the driver's six names, so nothing is filled in
                # from the measured pose: the driver installs exactly the fixture's numbers.
                self.assertEqual(entry["joint_names"], names)
                for (q, t), point in zip(installed, entry["points"]):
                    self.assertEqual(q, point["positions"])
                    tfs = point["time_from_start"]
                    self.assertEqual(t, tfs["sec"] + tfs["nanosec"] * 1e-9)

    def test_the_joint_names_are_the_v1_nodes_joint_order(self):
        # The node publishes its total_joint_order, built from the V1 config's joint_order.
        with open(_V1_CONFIG, encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh)["physical_ai_server"]["ros__parameters"]["v1_studio"]
        order = [name for key in cfg["joint_list"] for name in cfg["joint_order"][key]]
        for i, entry in enumerate(self.entries):
            with self.subTest(entry=i):
                self.assertEqual(entry["joint_names"], order)

    def test_the_meta_file_names_the_counts_and_the_sources(self):
        with open(_META, encoding="utf-8") as fh:
            meta = json.load(fh)
        self.assertEqual(list(meta), ["v", "generator", "producers", "sources"])
        self.assertEqual(meta["v"], 1)
        self.assertEqual(meta["generator"], "make_rail_fixture.py")
        counts = {}
        for e in self.entries:
            counts[e["producer"]] = counts.get(e["producer"], 0) + 1
        self.assertEqual(meta["producers"], counts)
        # The files as of the last --write (a later move or edit does not rewrite them).
        self.assertTrue(meta["sources"])
        for path, digest in meta["sources"].items():
            self.assertRegex(path, r"^[\w.-]+(/[\w.-]+)+\.py$")
            self.assertRegex(digest, r"^[0-9a-f]{64}$")

    def test_the_two_py_files_carry_the_edubotics_header(self):
        # (5)
        for path in (_TOOL, os.path.abspath(__file__)):
            with self.subTest(path=os.path.relpath(path, _REPO)):
                with open(path, encoding="utf-8") as fh:
                    head = [fh.readline() for _ in range(6)]
                start = 1 if head[0].startswith("#!") else 0
                self.assertEqual(head[start:start + 4], HEADER)
                self.assertFalse(any(re.search(r"Apache|ROBOTIS", line) for line in head))


if __name__ == "__main__":
    unittest.main()
