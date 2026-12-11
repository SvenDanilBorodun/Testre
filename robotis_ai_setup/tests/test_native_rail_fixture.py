# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rail-message fixture spec B's driver-parity test reads (spec C, C4-0R).

``native/tests/fixtures/rail_messages_v1.json`` holds what today's producers hand to
``/leader/joint_trajectory`` on the V1, produced by ``native/tests/tools/make_rail_fixture.py``
running those producers and never typed by hand. Spec B's B13 (``DriverParity``, SPEC-B §8.6)
reads it strictly; this test holds it to that shape and to its producers:

1. ``--check`` regenerates every entry and finds it equal to the file — every float bit for bit,
   or within the tool's tolerance where the C library's ``pow`` differs in the last bit (spec C
   finding 59), unless ``REQUIRE_EXACT_ENV`` is 1, as the native-tests job sets it; the tool
   decides by the result, never by the platform (review finding AL-8);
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
import re
import subprocess
import sys
import tempfile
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
_V1_CONFIG = reference_paths.abspath(reference_paths.V1_SERVER_CONFIG)
_CI = os.path.join(_REPO, ".github", "workflows", "ci.yml")

# Set to 1 by the native-tests job, where every float must be bit-equal (the
# EDUBOTICS_REQUIRE_JAVAC rule: CI states the requirement, nothing infers it from the platform).
REQUIRE_EXACT_ENV = "EDUBOTICS_REQUIRE_EXACT_RAIL_FIXTURE"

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


# The scenarios of TheCheckDecidesByTheResult: one child interpreter loads the tool, generates the
# entries once and runs --check (or --write) against files written from them, under the
# environment and the platform each scenario names. The real fixture is never read or written.
_SCENARIOS = r'''
import contextlib, importlib.util, io, json, math, os, platform, sys, tempfile

tool_path, require_env = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("make_rail_fixture_under_test", tool_path)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
entries = tool.generate()
clean_env = {k: v for k, v in os.environ.items() if k not in (require_env, "GITHUB_ACTIONS")}


def nudged(step):
    """The entries with the first float of magnitude >= 0.5 replaced by step(float)."""
    out = json.loads(json.dumps(entries))
    for entry in out:
        for point in entry["points"]:
            for i, v in enumerate(point["positions"]):
                if abs(v) >= 0.5:
                    point["positions"][i] = step(v)
                    return out
    raise AssertionError("no float of magnitude >= 0.5")


def run(name, text, env=(), patch=(), write=False):
    os.environ.clear()
    os.environ.update(clean_env)
    os.environ.update(dict(env))
    saved = [(obj, attr, getattr(obj, attr)) for obj, attr, _ in patch]
    with tempfile.TemporaryDirectory() as tmp:
        tool.FIXTURE = os.path.join(tmp, "rail_messages_v1.json")
        tool.META = os.path.join(tmp, "rail_messages_v1.meta.json")
        if text is not None:
            with open(tool.FIXTURE, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        out, err = io.StringIO(), io.StringIO()
        try:
            for obj, attr, value in patch:
                setattr(obj, attr, value)
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = tool.main(["--write"]) if write else tool.check(entries)
        finally:
            for obj, attr, value in saved:
                setattr(obj, attr, value)
        written = None
        if write and os.path.exists(tool.FIXTURE):
            with open(tool.FIXTURE, encoding="utf-8") as fh:
                written = fh.read() == tool.render(entries)
    lines = out.getvalue().strip().splitlines()
    report = json.loads(lines[-1]) if lines and not write else None
    print("SCENARIO " + json.dumps({"name": name, "rc": rc, "report": report,
                                    "stderr": err.getvalue(), "written_as_rendered": written}))


arm = [(platform, "machine", lambda: "aarch64")]
linux = [(sys, "platform", "linux"), (platform, "libc_ver", lambda *a, **k: ("glibc", "2.39"))]
bit_equal = tool.render(entries)
one_ulp = tool.render(nudged(lambda v: math.nextafter(v, math.inf)))
run("bit_equal_off_x86", bit_equal, env={"GITHUB_ACTIONS": "true"}, patch=arm)
run("bit_equal_required_off_x86", bit_equal, env={require_env: "1"}, patch=arm)
run("one_ulp_off", one_ulp, env={"GITHUB_ACTIONS": "true"})
run("one_ulp_off_required", one_ulp, env={require_env: "1"})
run("beyond_tolerance", tool.render(nudged(lambda v: v + 1e-9)))
run("bit_equal_other_layout", json.dumps(entries, indent=1) + "\n", patch=arm)
run("write_linux_x86_64_glibc_no_cpu_flags", None, write=True,
    patch=linux + [(platform, "machine", lambda: "x86_64"), (tool, "_cpu_flags", lambda: set())])
run("write_linux_aarch64", None, write=True, patch=linux + arm)
'''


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
        # (1) The producers regenerate the file. The mode is what the comparison found; only
        # REQUIRE_EXACT_ENV (the native-tests job) makes a float that is not bit-equal fail.
        required = os.environ.get(REQUIRE_EXACT_ENV) == "1"
        proc = subprocess.run([sys.executable, _TOOL, "--check"], capture_output=True,
                              text=True, timeout=600, check=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        report = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(report["result"], "equal")
        self.assertEqual(report["entries"], len(self.entries))
        self.assertIs(report["exact_required"], required)
        self.assertEqual(report["mode"], "exact" if report["floats_not_bit_equal"] == 0 else "ulp")
        if required:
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


class TheCheckDecidesByTheResult(unittest.TestCase):
    """Review finding AL-8: ``--check`` reports ``exact`` when every float is bit-equal, on any
    platform; where one is not, the tolerance decides, unless ``REQUIRE_EXACT_ENV`` is 1. Neither
    the CPU's flags nor a GitHub job decides it."""

    @classmethod
    def setUpClass(cls):
        proc = subprocess.run([sys.executable, "-c", _SCENARIOS, _TOOL, REQUIRE_EXACT_ENV],
                              capture_output=True, text=True, timeout=600, check=False)
        if proc.returncode != 0:
            raise AssertionError(proc.stdout + proc.stderr)
        cls.runs = {}
        for line in proc.stdout.splitlines():
            if line.startswith("SCENARIO "):
                run = json.loads(line[len("SCENARIO "):])
                cls.runs[run["name"]] = run

    def _summary(self, name):
        run = self.runs[name]
        report = run["report"] or {}
        return {"rc": run["rc"], "result": report.get("result"), "mode": report.get("mode"),
                "floats_not_bit_equal": report.get("floats_not_bit_equal")}

    def test_bit_equal_floats_are_exact_off_x86_inside_a_github_job(self):
        # The finding's case: a runner that is not x86-64, every float bit-equal.
        run = self.runs["bit_equal_off_x86"]
        self.assertEqual(self._summary("bit_equal_off_x86"),
                         {"rc": 0, "result": "equal", "mode": "exact", "floats_not_bit_equal": 0},
                         run["stderr"])
        self.assertIs(run["report"]["exact_required"], False)

    def test_the_variable_accepts_bit_equal_floats_off_x86(self):
        run = self.runs["bit_equal_required_off_x86"]
        self.assertEqual(self._summary("bit_equal_required_off_x86"),
                         {"rc": 0, "result": "equal", "mode": "exact", "floats_not_bit_equal": 0},
                         run["stderr"])
        self.assertIs(run["report"]["exact_required"], True)

    def test_a_float_one_ulp_off_is_within_the_tolerance_without_the_variable(self):
        # On the real platform, in a GitHub job: GITHUB_ACTIONS alone asks for nothing.
        self.assertEqual(self._summary("one_ulp_off"),
                         {"rc": 0, "result": "equal", "mode": "ulp", "floats_not_bit_equal": 1},
                         self.runs["one_ulp_off"]["stderr"])

    def test_the_variable_makes_a_float_one_ulp_off_a_difference(self):
        run = self.runs["one_ulp_off_required"]
        self.assertEqual(self._summary("one_ulp_off_required"),
                         {"rc": 1, "result": "different", "mode": "ulp", "floats_not_bit_equal": 1},
                         run["stderr"])
        self.assertIn(REQUIRE_EXACT_ENV, run["stderr"])

    def test_a_float_beyond_the_tolerance_differs_without_the_variable(self):
        # 1e-9 rad on a position of at least 0.5 rad: far above max(2 ulp, 1e-12 rad).
        self.assertEqual(self._summary("beyond_tolerance"),
                         {"rc": 1, "result": "different", "mode": "ulp", "floats_not_bit_equal": 1})

    def test_bit_equal_floats_in_another_layout_differ_off_x86(self):
        # Bit-equal values render to --write's exact text, so the text is compared too.
        run = self.runs["bit_equal_other_layout"]
        self.assertEqual(self._summary("bit_equal_other_layout"),
                         {"rc": 1, "result": "different", "mode": "exact",
                          "floats_not_bit_equal": 0})
        self.assertIn("not what --write writes", run["stderr"])

    def test_write_runs_on_linux_x86_64_glibc_whatever_the_cpu_flags(self):
        # The flags are no proof either way (a GLIBC_TUNABLES switch hides from them); the
        # native-tests job's required exact --check proves the written bytes.
        run = self.runs["write_linux_x86_64_glibc_no_cpu_flags"]
        self.assertEqual(run["rc"], 0, run["stderr"])
        self.assertIs(run["written_as_rendered"], True)

    def test_write_is_refused_off_linux_x86_64_glibc(self):
        run = self.runs["write_linux_aarch64"]
        self.assertEqual(run["rc"], 2)
        self.assertIsNone(run["written_as_rendered"], "a refused --write wrote the fixture")
        self.assertIn("Linux x86-64 glibc", run["stderr"])


class ExactnessIsRequiredWhereCiSaysSo(unittest.TestCase):
    """Exactness is what the native-tests job states with ``REQUIRE_EXACT_ENV``, never what a
    GitHub job or the platform implies."""

    def test_a_github_job_alone_does_not_require_exactness(self):
        # RailFixture's own check in a GitHub job without the variable, on a platform that is not
        # x86-64 (a sitecustomize reports aarch64 to this child and the tool it runs): it passes.
        here = os.path.dirname(os.path.abspath(__file__))
        with tempfile.TemporaryDirectory() as site:
            with open(os.path.join(site, "sitecustomize.py"), "w", encoding="utf-8") as fh:
                fh.write("import platform\nplatform.machine = lambda: 'aarch64'\n")
            env = {k: v for k, v in os.environ.items() if k != REQUIRE_EXACT_ENV}
            env["GITHUB_ACTIONS"] = "true"
            env["PYTHONPATH"] = os.pathsep.join(p for p in (site, env.get("PYTHONPATH")) if p)
            probe = subprocess.run(
                [sys.executable, "-c", "import platform; print(platform.machine())"],
                env=env, capture_output=True, text=True, timeout=60, check=False)
            self.assertEqual(probe.stdout.strip(), "aarch64", probe.stderr)
            proc = subprocess.run(
                [sys.executable, "-m", "unittest",
                 "test_native_rail_fixture.RailFixture"
                 ".test_the_fixture_is_what_the_producers_emit"],
                cwd=here, env=env, capture_output=True, text=True, timeout=600, check=False)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_the_native_tests_job_requires_exactness(self):
        # The native modules run in a job of their own since 2026-12-11 (the CI timeout).
        with open(_CI, encoding="utf-8") as fh:
            job = yaml.safe_load(fh)["jobs"]["native-tests"]
        self.assertEqual(str((job.get("env") or {}).get(REQUIRE_EXACT_ENV)), "1",
                         "the gate requires exactness only on exactly 1")

    def test_the_tool_reads_the_same_variable(self):
        with open(_TOOL, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        names = [ast.literal_eval(node.value) for node in tree.body
                 if isinstance(node, ast.Assign)
                 and [getattr(t, "id", None) for t in node.targets] == ["REQUIRE_EXACT_ENV"]]
        self.assertEqual(names, [REQUIRE_EXACT_ENV])
        self.assertRegex(REQUIRE_EXACT_ENV, r"^EDUBOTICS_REQUIRE_[A-Z0-9_]+$")


if __name__ == "__main__":
    unittest.main()
