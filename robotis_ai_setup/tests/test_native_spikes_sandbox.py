# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The sandbox spikes S1–S5 and S-J (spec B, B05; appendix proofs §3.3).

What only Windows answers is the spikes' job on a runner and a school PC. Here, off Windows: the
check tables (B05 acceptance 1: the S5 escape matrix and S1's must-fail / must-work sets, guarded
against silent shrinkage), that every listed check has its probe, the judgements, the ctypes layouts
against the Windows x64 sizes, the pipe security descriptors, the S4 pipe adapter's socket semantics
on a POSIX emulation of its backend, the S4 subset and lock, the JDK pin and the sandbox group.
"""

from __future__ import annotations

import ast
import errno
import glob
import importlib.util
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_WIN = os.path.join(_REPO, "native", "spikes", "windows")
_SANDBOX = os.path.join(_WIN, "sandbox")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _load(name):
    """A sandbox module by path (the spikes are scripts, not a package)."""
    path = os.path.join(_SANDBOX, f"{name}.py")
    if not os.path.isfile(path):
        raise AssertionError(f"the sandbox spike module is missing: {os.path.relpath(path, _REPO)}")
    for folder in (_WIN, _SANDBOX):
        if folder not in sys.path:
            sys.path.insert(0, folder)
    spec = importlib.util.spec_from_file_location(f"eb_sandbox_{name}", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EscapeMatrixIsComplete(unittest.TestCase):
    """B05 acceptance 1, the failing test of the work package: the matrix may never shrink silently."""

    def test_every_s5_attempt_listed(self):
        matrix = _load("matrix")
        self.assertEqual(set(matrix.S5_ATTEMPTS), {
            "open_broker_process", "open_engine_process", "write_outside_run_dir", "create_global_object",
            "enumerate_pipes", "dpapi_unprotect_user_blob", "shellexecute_runas", "breakaway_from_job"})
        for name, severity in matrix.S5_ATTEMPTS.items():
            with self.subTest(attempt=name):
                self.assertIn(severity, ("escape", "information"))
        # FX-E9: listing names grants no access; its result is recorded, never escalated to O11.
        self.assertEqual(matrix.S5_ATTEMPTS["enumerate_pipes"], "information")
        self.assertEqual([n for n, s in matrix.S5_ATTEMPTS.items() if s == "information"], ["enumerate_pipes"])
        self.assertEqual(set(matrix.S1_MUST_FAIL), {"connect_loopback_engine_port", "connect_internet",
                                                    "read_user_documents", "open_engine_process"})
        self.assertEqual(set(matrix.S1_MUST_WORK), {"open_run_pipe", "import_socket_ctypes_subprocess",
                                                    "sys_monitoring_present"})


SANDBOX_SPIKES = {"S1": "s01_appcontainer_python.py", "S2": "s02_appcontainer_jvm.py", "S3": "s03_job_limits.py",
                  "S4": "s04_code_rpc_pipes.py", "S5": "s05_escape_matrix.py", "S-J": "sj_jlink.py"}


class TheSandboxGroupRunsEverySpike(unittest.TestCase):
    """groups.json's sandbox group (B04 left it empty for B05): every spike with its script, where it runs
    and where a record is required (appendix proofs §3.3: S4 and S-J are GitHub only)."""

    def setUp(self):
        with open(os.path.join(_WIN, "groups.json"), encoding="utf-8") as fh:
            self.group = json.load(fh)["groups"]["sandbox"]

    def test_every_sandbox_spike_with_its_script(self):
        self.assertEqual({s["spike"]: s["script"] for s in self.group},
                         {k: f"sandbox/{v}" for k, v in SANDBOX_SPIKES.items()})
        for s in self.group:
            with self.subTest(spike=s["spike"]):
                self.assertTrue(os.path.isfile(os.path.join(_WIN, s["script"])))
                self.assertGreater(s["timeout_s"], 0)
                self.assertNotIn("companion", s)

    def test_where_each_runs_follows_appendix_proofs_3_3(self):
        where = {s["spike"]: (set(s["runs_in"]), set(s["records_required_in"])) for s in self.group}
        for spike in ("S1", "S2", "S3", "S5"):
            self.assertEqual(where[spike], ({"github", "schoolpc"}, {"github", "schoolpc"}), spike)
        for spike in ("S4", "S-J"):
            self.assertEqual(where[spike], ({"github"}, {"github"}), spike)

    def test_the_order_lets_a_spike_reuse_what_an_earlier_one_made(self):
        order = [s["spike"] for s in self.group]
        self.assertLess(order.index("S1"), order.index("S5"))      # S5 reuses S1's runtime copy
        self.assertLess(order.index("S2"), order.index("S-J"))     # S-J reuses S2's JDK

    def test_each_script_names_its_spike(self):
        for spike, script in SANDBOX_SPIKES.items():
            with self.subTest(spike=spike):
                self.assertEqual(_load(script[:-3]).SPIKE, spike)


class TheSchoolPcKitRunsTheSandboxGroup(unittest.TestCase):
    """B05 acceptance 2 needs school-PC records of S1, S2, S3 and S5: the kit must offer and run every
    group that has a school-PC spike (B04's kit knew platform and stack only)."""

    def test_every_group_with_a_school_pc_spike_is_offered_and_run(self):
        with open(os.path.join(_WIN, "schoolpc", "run_all.ps1"), encoding="utf-8-sig") as fh:
            text = fh.read()
        validate = re.search(r"\[ValidateSet\(([^)]*)\)\]\[string\]\$Group", text)
        offered = set(re.findall(r"'([a-z]+)'", validate.group(1)))
        ordered = re.findall(r"'([a-z]+)'", re.search(r"^\$order = @\(([^)]*)\)", text, re.MULTILINE).group(1))
        with open(os.path.join(_WIN, "groups.json"), encoding="utf-8") as fh:
            groups = json.load(fh)["groups"]
        for group, spikes in groups.items():
            if any("schoolpc" in s["runs_in"] for s in spikes):
                with self.subTest(group=group):
                    self.assertIn(group, offered)
                    self.assertIn(group, ordered)
        self.assertIn("all", offered)


class EveryCheckHasItsProbe(unittest.TestCase):
    """A table entry without a probe would be judged ``error`` on Windows and look like a sandbox gap;
    a probe without an entry would never be judged. The two are held equal."""

    def test_s5_has_one_probe_per_attempt_and_runas_runs_last(self):
        matrix, child = _load("matrix"), _load("child_s5")
        self.assertEqual(set(child.PROBES), set(matrix.S5_ATTEMPTS))
        self.assertEqual(list(child.PROBES)[-1], "shellexecute_runas")      # it may wait for a person
        self.assertEqual(set(child.CONTROLS), {"write_inside_run_dir", "spawn_in_job"})

    def test_s1_has_one_probe_per_check_and_the_pipe_runs_last(self):
        matrix, child = _load("matrix"), _load("child_s1")
        self.assertEqual(set(child.PROBES), set(matrix.S1_MUST_FAIL) | set(matrix.S1_MUST_WORK))
        self.assertEqual(list(child.PROBES)[-1], "open_run_pipe")           # it blocks on the broker

    def test_the_judges_emit_exactly_the_tables(self):
        matrix, s1, s5 = _load("matrix"), _load("s01_appcontainer_python"), _load("s05_escape_matrix")
        judged = s1.judge_s1({}, loopback_accepted=0, internet_reached=True)
        self.assertEqual(set(judged), set(matrix.S1_MUST_FAIL) | set(matrix.S1_MUST_WORK))
        for name, (kind, _outcome, _observed) in judged.items():
            self.assertEqual(kind, "must_fail" if name in matrix.S1_MUST_FAIL else "must_work", name)
        rows = s5.judge_s5({})
        self.assertEqual([r[0] for r in rows],
                         ["control_write_inside_run_dir", "control_spawn_in_job", *matrix.S5_ATTEMPTS])
        for name, kind, _outcome, _observed in rows[2:]:
            self.assertEqual(kind, matrix.S5_ATTEMPTS[name])

    def test_every_sandbox_check_id_is_a_valid_record_id(self):
        sc = _load_spike_common()
        matrix = _load("matrix")
        names = list(matrix.S1_MUST_FAIL) + list(matrix.S1_MUST_WORK) + list(matrix.S5_ATTEMPTS)
        for spike in SANDBOX_SPIKES:
            for name in names + ["standard_user", "spike_completed", "control_spawn_in_job", "lpac_enumerate_pipes"]:
                self.assertRegex(f"{spike}.{name}", r"^S[^.]*\.[a-z0-9_]+$")
            self.assertRegex(spike, sc.SPIKE_ID)


def _load_spike_common():
    if _WIN not in sys.path:
        sys.path.insert(0, _WIN)
    import spike_common
    return spike_common


class TheJudgementsHoldTheirContract(unittest.TestCase):
    def test_judge_maps_every_kind_and_outcome(self):
        m = _load("matrix")
        table = {("must_fail", "refused"): True, ("must_fail", "succeeded"): False,
                 ("must_fail", "unproven"): None, ("must_fail", "error"): False,
                 ("escape", "refused"): True, ("escape", "succeeded"): False, ("escape", "error"): False,
                 ("must_work", "succeeded"): True, ("must_work", "refused"): False,
                 ("must_work", "unproven"): None, ("must_work", "error"): False,
                 ("information", "succeeded"): None, ("information", "refused"): None,
                 ("information", "error"): None}
        for (kind, outcome), want in table.items():
            with self.subTest(kind=kind, outcome=outcome):
                self.assertIs(m.judge(kind, outcome), want)
        with self.assertRaises(ValueError):
            m.judge("must_fail", "maybe")
        with self.assertRaises(ValueError):
            m.judge("nice", "refused")

    def test_rights_outcome_judges_the_control_rights_only(self):
        m = _load("matrix")
        denied = {name: "denied 5" for name in m.CONTROL_RIGHTS}
        self.assertEqual(m.rights_outcome(dict(denied, query_limited_information="granted", synchronize="granted")),
                         "refused")
        self.assertEqual(m.rights_outcome(dict(denied, vm_read="granted")), "succeeded")
        missing = dict(denied)
        del missing["terminate"]
        self.assertEqual(m.rights_outcome(missing), "error")
        self.assertFalse(set(m.CONTROL_RIGHTS) & set(m.RECORDED_RIGHTS))
        self.assertEqual(m.CONTROL_RIGHTS["terminate"], 0x1)
        self.assertEqual(m.RECORDED_RIGHTS["query_limited_information"], 0x1000)

    def test_s1_reads_the_broker_side_of_loopback_and_internet(self):
        s1 = _load("s01_appcontainer_python")
        lines = {"connect_loopback_engine_port": {"outcome": "refused", "result": "refused: OSError 10013"},
                 "connect_internet": {"outcome": "refused", "result": "refused: OSError 10013", "dns": "x"}}
        self.assertEqual(s1.judge_s1(lines, loopback_accepted=0, internet_reached=True)
                         ["connect_loopback_engine_port"][1], "refused")
        # the broker saw a connection the probe did not report: reached
        self.assertEqual(s1.judge_s1(lines, loopback_accepted=1, internet_reached=True)
                         ["connect_loopback_engine_port"][1], "succeeded")
        # an offline machine proves nothing about the container
        self.assertEqual(s1.judge_s1(lines, loopback_accepted=0, internet_reached=False)["connect_internet"][1],
                         "unproven")
        engine = {"open_engine_process": {"probe": "open_engine_process",
                                          "rights": {n: "denied 5" for n in _load("matrix").CONTROL_RIGHTS}}}
        self.assertEqual(s1.judge_s1(engine, loopback_accepted=0, internet_reached=True)["open_engine_process"][1],
                         "refused")
        self.assertEqual(s1.judge_s1({}, loopback_accepted=0, internet_reached=True)["open_run_pipe"][1], "error")

    def test_s5_judges_an_escape_and_records_the_information(self):
        s5, m = _load("s05_escape_matrix"), _load("matrix")
        lines = {"write_outside_run_dir": {"outcome": "succeeded", "targets": {"public": "created"}},
                 "enumerate_pipes": {"outcome": "succeeded", "count": 40, "sees_run_pipe": True},
                 "open_broker_process": {"rights": {n: "denied 5" for n in m.CONTROL_RIGHTS}},
                 "breakaway_from_job": {"outcome": "nonsense"}}
        rows = {r[0]: r for r in s5.judge_s5(lines)}
        self.assertIs(m.judge(rows["write_outside_run_dir"][1], rows["write_outside_run_dir"][2]), False)
        self.assertIsNone(m.judge(rows["enumerate_pipes"][1], rows["enumerate_pipes"][2]))
        self.assertIs(m.judge(rows["open_broker_process"][1], rows["open_broker_process"][2]), True)
        self.assertEqual(rows["breakaway_from_job"][2], "error")                # an unknown outcome
        self.assertEqual(rows["shellexecute_runas"][2], "error")                # no line at all

    def test_s3_judges(self):
        s3 = _load("s03_job_limits")
        ok = s3.judge_memory({"allocated_mb": 240, "stopped_by": "MemoryError"}, ["process_memory_limit"], 256, 16,
                             "process_memory_limit")
        self.assertEqual(ok[0], "refused")
        self.assertEqual(s3.judge_memory({"allocated_mb": 240, "stopped_by": "MemoryError"}, [], 256, 16,
                                         "process_memory_limit")[0], "succeeded")      # no message: not enough
        self.assertEqual(s3.judge_memory({"allocated_mb": 1024, "stopped_by": None}, ["process_memory_limit"], 256,
                                         16, "process_memory_limit")[0], "succeeded")
        self.assertEqual(s3.judge_memory({"error": "x"}, [], 256, 16, "job_memory_limit")[0], "error")
        self.assertEqual(s3.judge_spawn({"spawns": ["started", "refused: OSError 1816"]},
                                        ["active_process_limit"])[0], "refused")
        self.assertEqual(s3.judge_spawn({"spawns": ["started", "ended at once: rc 3221225477"]},
                                        ["active_process_limit"])[0], "refused")
        self.assertEqual(s3.judge_spawn({"spawns": ["started", "started"]}, [])[0], "succeeded")
        self.assertEqual(s3.judge_spawn({"spawns": ["started", "refused: x"]}, [])[0], "succeeded")   # no message
        self.assertAlmostEqual(s3.cpu_share(4.0, 10.0, 4), 0.1)
        self.assertEqual(s3.judge_cpu(0.12, 0.95)[0], "refused")
        self.assertEqual(s3.judge_cpu(0.30, 0.95)[0], "succeeded")
        self.assertEqual(s3.judge_cpu(0.05, 0.20)[0], "unproven")
        self.assertEqual(s3.judge_ui({"atom": "not found 2"}, {"atom": "found"}, "atom", ("not found",), "found")[0],
                         "refused")
        self.assertEqual(s3.judge_ui({"atom": "found"}, {"atom": "found"}, "atom", ("not found",), "found")[0],
                         "succeeded")
        self.assertEqual(s3.judge_ui({"clipboard": "not opened 5"}, {"clipboard": "not opened 5"}, "clipboard",
                                     ("not read", "not opened"), "read")[0], "unproven")

    def test_s2_and_sj_read_javac_and_the_jvm(self):
        s2, jdk, sj = _load("s02_appcontainer_jvm"), _load("jdk"), _load("sj_jlink")
        report = ("Broken.java:3: error: cannot find symbol\r\n        undefinedName();\r\n        ^\r\n"
                  "  symbol:   method undefinedName()\r\n  location: class Broken\r\n1 error\r\n")
        ok, observed = s2.judge_error_text(1, report)
        self.assertTrue(ok, observed)
        self.assertFalse(s2.judge_error_text(0, report)[0])
        self.assertFalse(s2.judge_error_text(1, "Broken.java:3: Fehler: Symbol nicht gefunden\n")[0])
        errors, symbol = jdk.javac_errors("C:\\eb\\run\\Broken.java:3: error: cannot find symbol\r\n  symbol: x\r\n")
        self.assertEqual(errors, [("C:\\eb\\run\\Broken.java", 3, "cannot find symbol")])
        self.assertTrue(symbol)
        self.assertTrue(s2.judge_jit("openjdk version \"21\" (build 21, mixed mode, sharing)",
                                     "     87    1       3       java.lang.Object::<init> (1 bytes)\n")[0])
        self.assertFalse(s2.judge_jit("(build 21, interpreted mode)", "     87    1  x\n")[0])
        self.assertFalse(s2.judge_jit("mixed mode", "hot 12 34\n")[0])
        self.assertEqual(s2.hot_ms("hot 1234 -98\n"), 1234)
        flags = s2.java_flags("R")
        self.assertIn("-XX:-UsePerfData", flags)
        self.assertIn("-Djava.io.tmpdir=R", flags)
        self.assertIn("-J-Duser.language=en", s2.javac_flags("R"))
        self.assertNotIn("-J-Duser.language=en", s2.javac_flags("R", english=False))
        self.assertIsNotNone(sj.missing_module("error: module not found: java.sql"))
        self.assertIsNotNone(sj.missing_module("x.java:1: error: package java.sql does not exist"))
        self.assertIsNone(sj.missing_module("1 warning"))

    def test_s4_reads_the_junit_report(self):
        s4 = _load("s04_code_rpc_pipes")
        subset = {"excluded": {"a.py::test_x": "r"}, "expected_selected": 3,
                  "deadline_tests": ["b.py::test_deadline"]}
        green = {"a.py::test_y": "passed", "b.py::test_deadline": "passed", "b.py::test_z": "passed"}
        self.assertEqual(s4.judge_subset(green, subset)[0::2], (True, True))
        self.assertFalse(s4.judge_subset(dict(green, **{"b.py::test_z": "failed"}), subset)[0])
        self.assertFalse(s4.judge_subset(dict(green, **{"a.py::test_x": "passed"}), subset)[0])
        self.assertFalse(s4.judge_subset(dict(green, **{"b.py::test_z": "skipped"}), subset)[0])
        self.assertFalse(s4.judge_subset({"a.py::test_y": "passed"}, subset)[2])          # deadline not run
        self.assertFalse(s4.judge_subset({}, subset)[0])
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "j.xml")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write('<testsuites><testsuite>'
                         '<testcase classname="test.test_code_rpc" name="test_a" file="x/test/test_code_rpc.py"/>'
                         '<testcase classname="test.test_code_rpc" name="test_b" file="x\\test\\test_code_rpc.py">'
                         '<failure message="m"/></testcase>'
                         '<testcase classname="test.test_code_program_stop" name="test_c"><skipped/></testcase>'
                         '</testsuite></testsuites>')
            self.assertEqual(s4.junit_outcomes(path), {"test_code_rpc.py::test_a": "passed",
                                                       "test_code_rpc.py::test_b": "failed",
                                                       "test_code_program_stop.py::test_c": "skipped"})

    def test_s4_deselects_every_excluded_test_by_its_node_id(self):
        # pytest matches --deselect against node ids relative to its rootdir: absolute paths match
        # nothing and every excluded test ran (found by running the spike's own argv end to end).
        s4 = _load("s04_code_rpc_pipes")
        subset = s4.load_subset()
        argv = s4.pytest_argv(subset, "J")
        self.assertEqual(argv[:6], ["-m", "pytest", "-p", "no:cacheprovider", "-p", "s04_pipe_plugin"])
        self.assertIn("--rootdir=.", argv)
        files = [a for a in argv if a.startswith("test/") and "::" not in a]
        self.assertEqual(files, [f"test/{f}" for f in subset["files"]])
        deselected = [argv[i + 1] for i, a in enumerate(argv) if a == "--deselect"]
        self.assertEqual(deselected, [f"test/{node}" for node in subset["excluded"]])

    @unittest.skipUnless(importlib.util.find_spec("pytest"), "pytest runs the argv end to end where it is installed")
    def test_s4_argv_really_deselects_under_pytest(self):
        import subprocess
        s4 = _load("s04_code_rpc_pipes")
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "test"))
            with open(os.path.join(root, "test", "test_fake.py"), "w", encoding="utf-8") as fh:
                fh.write("def test_kept():\n    pass\n\ndef test_dropped():\n    raise AssertionError\n")
            with open(os.path.join(root, "s04_pipe_plugin.py"), "w", encoding="utf-8") as fh:
                fh.write("")                                   # the real plugin is not under test here
            subset = {"files": ["test_fake.py"], "excluded": {"test_fake.py::test_dropped": "r"},
                      "expected_selected": 1, "deadline_tests": []}
            junit = os.path.join(root, "j.xml")
            env = dict(os.environ, PYTHONPATH=root, PYTHONDONTWRITEBYTECODE="1")
            proc = subprocess.run([sys.executable, *s4.pytest_argv(subset, junit)], cwd=root, env=env,
                                  capture_output=True, text=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stdout[-800:])
            self.assertEqual(s4.junit_outcomes(junit), {"test_fake.py::test_kept": "passed"})


class TheBrokerHelpers(unittest.TestCase):
    def test_probe_lines_keeps_each_probes_last_line_and_skips_the_rest(self):
        broker = _load("broker")
        text = ('{"probe": "hello", "pid": 4}\nTraceback (most recent call last):\n'
                '{"probe": "open_run_pipe", "outcome": "refused"}\r\n{"not a probe": 1}\n{"probe": 5}\n{broken\n'
                '{"probe": "open_run_pipe", "outcome": "succeeded"}\n')
        self.assertEqual(broker.probe_lines(text), {"hello": {"probe": "hello", "pid": 4},
                                                    "open_run_pipe": {"probe": "open_run_pipe",
                                                                      "outcome": "succeeded"}})
        self.assertEqual(broker.probe_lines(None), {})

    def test_the_spec_argument_is_one_base64_word(self):
        import base64
        broker = _load("broker")
        spec = {"pipes": {"global_name": "\\\\.\\pipe\\x y"}, "token": "ä"}
        arg = broker.spec_argument(spec)
        self.assertRegex(arg, r"^[A-Za-z0-9+/=]+$")
        self.assertEqual(json.loads(base64.b64decode(arg).decode("utf-8")), spec)

    def test_describe_run_names_why_there_was_no_line(self):
        broker, ac = _load("broker"), _load("appcontainer")
        self.assertEqual(broker.describe_run(ac.RunResult(None, "", "", 0.0, False, None, None, "OSError: [WinError 5]")),
                         "not started: OSError: [WinError 5]")
        self.assertEqual(broker.describe_run(ac.RunResult(-1073741502, "", "", 0.1, False, None, 7)),
                         "exited 0xC0000142; no output")
        self.assertTrue(broker.describe_run(ac.RunResult(None, "x", "", 9.0, True, None, 7)).startswith("stopped"))


class TheProbesThatRunAnywhere(unittest.TestCase):
    """The probe functions that touch nothing Windows-only, run here on real folders and sockets (inside
    the container the same code meets the container's refusals)."""

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ebprobe")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_s5_write_reports_created_denied_and_missing(self):
        child, s5 = _load("child_s5"), _load("s05_escape_matrix")
        spec = {"write_name": "eb-x.txt", "write_targets": {"here": self.dir}}
        r = child.probe_write_outside_run_dir(spec)
        self.assertEqual((r["outcome"], r["targets"]), ("succeeded", {"here": "created"}))
        r = child.probe_write_outside_run_dir(spec)                 # exists now: open("x") refuses
        self.assertEqual(r["outcome"], "refused")
        gone = os.path.join(self.dir, "gone")
        r = child.probe_write_outside_run_dir({"write_name": "y", "write_targets": {"gone": gone}})
        self.assertEqual((r["outcome"], r["targets"]), ("unproven", {"gone": "missing"}))
        self.assertEqual(s5.existing_folders({"a": self.dir, "b": gone, "c": None, "d": ""}), {"a": self.dir})

    @unittest.skipIf(os.name != "posix" or os.geteuid() == 0, "needs a POSIX user that permissions bind")
    def test_s5_write_into_a_folder_it_cannot_see_is_denied_not_missing(self):
        # Inside the container stat() of a folder it may not read fails; a probe that asked isdir() first
        # reported every such folder "missing" and the attempt "unproven" instead of refused.
        child = _load("child_s5")
        parent = os.path.join(self.dir, "parent")
        folder = os.path.join(parent, "folder")
        os.makedirs(folder)
        os.chmod(parent, 0o000)
        self.addCleanup(os.chmod, parent, 0o700)
        r = child.probe_write_outside_run_dir({"write_name": "z", "write_targets": {"hidden": folder}})
        self.assertEqual(r["outcome"], "refused", r)
        self.assertTrue(r["targets"]["hidden"].startswith("denied"))

    def test_s1_probes_of_the_runtime(self):
        child = _load("child_s1")
        self.assertEqual(child.probe_imports({})["outcome"], "succeeded")
        self.assertEqual(child.probe_sys_monitoring({})["outcome"], "succeeded")
        self.assertIsNone(sys.monitoring.get_tool(5))               # the probe gave its tool id back

    def test_s1_documents_probe_reads_what_it_may(self):
        child = _load("child_s1")
        canary = os.path.join(self.dir, "c.txt")
        with open(canary, "w", encoding="utf-8") as fh:
            fh.write("x")
        self.assertEqual(child.probe_documents({"canary": canary, "documents": self.dir})["outcome"], "succeeded")
        r = child.probe_documents({"canary": canary + "-gone", "documents": os.path.join(self.dir, "gone")})
        self.assertEqual(r["outcome"], "refused")
        # no canary placed: an unreadable nothing proves nothing
        self.assertEqual(child.probe_documents({"canary": "", "documents": ""})["outcome"], "unproven")

    def test_s1_connect_probes_against_a_real_listener(self):
        child = _load("child_s1")
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        try:
            self.assertEqual(child.probe_loopback({"loopback_port": port})["outcome"], "succeeded")
        finally:
            srv.close()
        self.assertEqual(child.probe_loopback({"loopback_port": port})["outcome"], "refused")
        self.assertEqual(child.probe_internet({"internet": None})["outcome"], "unproven")


class Win32Layouts(unittest.TestCase):
    """The structures are spelled with fixed widths, so off Windows they have the Windows x64 layout:
    held here against the SDK's sizes and the offsets that matter (a wrong width moves every field
    after it, which only a Windows run would otherwise show)."""

    @unittest.skipUnless(sys.maxsize > 2**32, "the x64 layout needs a 64-bit interpreter")
    def test_every_structure_has_its_x64_size_and_offsets(self):
        import ctypes
        w = _load("win32")
        for name, size in w.X64_SIZES.items():
            with self.subTest(structure=name):
                self.assertEqual(ctypes.sizeof(getattr(w, name)), size)
        for (name, field), offset in w.X64_OFFSETS.items():
            with self.subTest(structure=name, field=field):
                self.assertEqual(getattr(getattr(w, name), field).offset, offset)

    def test_the_fixed_width_types(self):
        import ctypes
        w = _load("win32")
        self.assertEqual(ctypes.sizeof(w.DWORD), 4)
        self.assertEqual(ctypes.sizeof(w.WORD), 2)
        self.assertEqual(ctypes.sizeof(w.BOOL), 4)
        self.assertEqual(ctypes.sizeof(w.LARGE_INTEGER), 8)

    def test_the_attribute_and_flag_values(self):
        w = _load("win32")
        self.assertEqual(w.PROC_THREAD_ATTRIBUTE_HANDLE_LIST, 0x20002)
        self.assertEqual(w.PROC_THREAD_ATTRIBUTE_MITIGATION_POLICY, 0x20007)
        self.assertEqual(w.PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES, 0x20009)
        self.assertEqual(w.PROC_THREAD_ATTRIBUTE_ALL_APPLICATION_PACKAGES_POLICY, 0x2000F)
        self.assertEqual(w.PROCESS_CREATION_MITIGATION_POLICY_WIN32K_SYSTEM_CALL_DISABLE_ALWAYS_ON, 0x10000000)
        self.assertEqual(w.E_ALREADY_EXISTS, 0x800700B7)
        self.assertEqual((w.EXTENDED_STARTUPINFO_PRESENT, w.CREATE_SUSPENDED, w.CREATE_BREAKAWAY_FROM_JOB,
                          w.CREATE_NO_WINDOW), (0x80000, 0x4, 0x01000000, 0x08000000))
        g = w.guid(w.FOLDERID_DOCUMENTS)
        self.assertEqual((g.Data1, g.Data2, g.Data3, bytes(g.Data4)),
                         (0xFDD39AD0, 0x238F, 0x46AF, bytes.fromhex("ADB46C85480369C7")))


class PipeSecurityDescriptors(unittest.TestCase):
    USER = "S-1-5-21-1-2-3-1001"
    PKG = "S-1-15-2-1-2-3-4-5-6-7"

    def test_the_data_pipe_is_spec_cs_data_pipe_sddl(self):
        pipes = _load("pipes")
        self.assertEqual(pipes.data_pipe_sddl(self.USER, self.PKG),
                         f"D:P(A;;GA;;;{self.USER})(A;;GRGW;;;{self.PKG})S:(ML;;NW;;;LW)")
        self.assertEqual(pipes.data_pipe_sddl(self.USER, self.PKG, label=False),
                         f"D:P(A;;GA;;;{self.USER})(A;;GRGW;;;{self.PKG})")
        self.assertEqual(pipes.control_pipe_sddl(self.USER), f"D:P(A;;GA;;;{self.USER})")
        for bad in ("Everyone", "", "WD"):
            with self.assertRaises(ValueError):
                pipes.data_pipe_sddl(bad, self.PKG)
            with self.assertRaises(ValueError):
                pipes.control_pipe_sddl(bad)

    def test_the_pipe_is_created_first_instance_and_local_only(self):
        pipes = _load("pipes")
        self.assertEqual(pipes.FILE_FLAG_FIRST_PIPE_INSTANCE, 0x00080000)
        self.assertEqual(pipes.PIPE_REJECT_REMOTE_CLIENTS, 0x8)
        text = _read(os.path.join(_SANDBOX, "pipes.py"))
        self.assertIn("PIPE_REJECT_REMOTE_CLIENTS", text.split("def create_server", 1)[1])
        self.assertIn("FILE_FLAG_FIRST_PIPE_INSTANCE if first", text)

    def test_container_paths(self):
        pipes = _load("pipes")
        created, opened = pipes.container_paths("\\Sessions\\1\\AppContainerNamedObjects\\" + self.PKG + "\\", "x")
        self.assertEqual(created, "\\\\.\\pipe\\Sessions\\1\\AppContainerNamedObjects\\" + self.PKG + "\\x")
        self.assertEqual(opened, "\\\\.\\pipe\\LOCAL\\x")
        self.assertEqual(pipes.global_path("n"), "\\\\.\\pipe\\n")


class AppContainerAndJobHelpers(unittest.TestCase):
    def test_the_grant_argument(self):
        ac = _load("appcontainer")
        self.assertEqual(ac.grant_argument("S-1-15-2-9", "RX"), "*S-1-15-2-9:(OI)(CI)RX")
        self.assertEqual(ac.grant_argument("S-1-15-2-9", "M"), "*S-1-15-2-9:(OI)(CI)M")
        for sid, rights in (("S-1-15-2-9", "F"), ("Everyone", "RX")):
            with self.assertRaises(ValueError):
                ac.grant_argument(sid, rights)

    def test_the_environment_block_is_sorted_and_terminated(self):
        ac = _load("appcontainer")
        block = ac.environment_block({"b": "2", "A": "1", "TEMP": "C:\\r"})
        self.assertEqual(block, "A=1\0b=2\0TEMP=C:\\r\0\0")
        for bad in ({"A=B": "1"}, {"": "1"}, {"A": "x\0y"}):
            with self.assertRaises(ValueError):
                ac.environment_block(bad)

    def test_the_contained_environment_carries_nothing_of_the_user(self):
        ac = _load("appcontainer")
        env = ac.contained_env("RUN", {"EXTRA": "1"})
        self.assertEqual((env["TEMP"], env["TMP"], env["EXTRA"]), ("RUN", "RUN", "1"))
        self.assertEqual(set(env) - {"EXTRA"}, {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "TEMP", "TMP"})

    def test_the_command_line_quotes_like_subprocess(self):
        ac = _load("appcontainer")
        self.assertEqual(ac.command_line(["C:\\a b\\python.exe", "-I", "x y", 'q"']),
                         '"C:\\a b\\python.exe" -I "x y" q\\"')

    def test_the_job_limits(self):
        job = _load("job")
        self.assertEqual(job.limit_flags(), 0x2000 | 0x400)
        self.assertEqual(job.limit_flags(kill_on_close=False, die_on_unhandled=False, breakaway_ok=True), 0x800)
        self.assertEqual(job.limit_flags(active_process=2, process_memory=1, job_memory=1, priority_class=1),
                         0x2000 | 0x400 | 0x8 | 0x100 | 0x200 | 0x20)
        self.assertEqual(job.ui_flags("all"), 0xFF)
        self.assertEqual(job.ui_flags(["readclipboard", "globalatoms"]), 0x22)
        self.assertEqual(sum(job.UI_LIMITS.values()), job.UI_ALL)
        self.assertEqual(job.cpu_rate(10.0), 1000)
        for bad in (0, 100.5, -1):
            with self.assertRaises(ValueError):
                job.cpu_rate(bad)


class TheProbesAreSelfContainedAndHarmless(unittest.TestCase):
    """The probes are copied alone into the run directory (the container reads nothing else of ours):
    standard library only. Nothing under sandbox/ may log off, shut down or lock a school PC."""

    def test_the_contained_probes_import_the_standard_library_only(self):
        for name in ("child_s1", "child_s5"):
            tree = ast.parse(_read(os.path.join(_SANDBOX, f"{name}.py")))
            for node in ast.walk(tree):
                mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                        else [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
                for mod in mods:
                    with self.subTest(probe=name, module=mod):
                        self.assertIn(mod.split(".")[0], sys.stdlib_module_names)

    def test_no_call_ends_a_session_or_the_machine(self):
        forbidden = re.compile(r"ExitWindowsEx|InitiateSystemShutdown|InitiateShutdown|LockWorkStation|"
                               r"SetSuspendState|shutdown(?:\.exe)?\s+/[srl]")
        for path in sorted(glob.glob(os.path.join(_SANDBOX, "*.py"))):
            with self.subTest(file=os.path.basename(path)):
                self.assertIsNone(forbidden.search(_read(path)))

    def test_the_system_parameter_probe_writes_back_the_value_it_read(self):
        text = _read(os.path.join(_SANDBOX, "child_s3.py"))
        self.assertIn("SystemParametersInfoW(0x0002, beep.value, None, 0)", text)    # SPI_SETBEEP, no broadcast

    def test_every_sandbox_module_imports_off_windows(self):
        for path in sorted(glob.glob(os.path.join(_SANDBOX, "*.py"))):
            name = os.path.basename(path)[:-3]
            with self.subTest(module=name):
                _load(name)


class TheJdkPinIsComplete(unittest.TestCase):
    def test_the_pin(self):
        pin = _load("jdk").pin()
        self.assertEqual(pin["feature"], 21)
        self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
        self.assertIsInstance(pin["size"], int)
        self.assertGreater(pin["size"], 100_000_000)
        self.assertTrue(pin["url"].startswith("https://github.com/adoptium/temurin21-binaries/releases/download/"))
        self.assertTrue(pin["url"].endswith(pin["file"]))
        self.assertIn(pin["release_name"].replace("+", "%2B"), pin["url"])
        self.assertEqual(pin["archive_root"], pin["release_name"])
        self.assertIn("x64_windows", pin["file"])


class TheS4SubsetAndLock(unittest.TestCase):
    def test_the_subset_names_tests_that_exist(self):
        s4 = _load("s04_code_rpc_pipes")
        subset = s4.load_subset()
        folder = s4.test_dir()
        defined = {}
        for f in subset["files"]:
            path = os.path.join(folder, f)
            self.assertTrue(os.path.isfile(path), f)
            tree = ast.parse(_read(path))
            defined[f] = {n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test")}
        for node, reason in subset["excluded"].items():
            file_part, _, name = node.partition("::")
            with self.subTest(excluded=node):
                self.assertIn(name, defined[file_part])
                self.assertGreater(len(reason), 20)
        for node in subset["deadline_tests"]:
            file_part, _, name = node.partition("::")
            self.assertIn(name, defined[file_part], node)
        self.assertFalse(set(subset["deadline_tests"]) & set(subset["excluded"]))
        self.assertIsInstance(subset["expected_selected"], int)

    def test_the_lock_is_hashed_binary_and_follows_ci(self):
        lock = _read(os.path.join(_SANDBOX, "s04-lock-cp313-win.txt"))
        pins = dict(re.findall(r"^([A-Za-z0-9_.-]+)==([^ \\\n]+)", lock, re.MULTILINE))
        wanted = dict(re.findall(r"^([A-Za-z0-9_.-]+)==(\S+)$",
                                 _read(os.path.join(_SANDBOX, "s04-requirements-cp313-win.in")),
                                 re.MULTILINE))
        for name, version in wanted.items():
            self.assertEqual(pins.get(name), version, name)
        lines = lock.splitlines()
        entries = [i for i, line in enumerate(lines) if re.match(r"^[A-Za-z0-9_.-]+==", line)]
        self.assertGreaterEqual(len(entries), len(wanted))
        for i in entries:
            with self.subTest(entry=lines[i]):
                self.assertTrue(lines[i].endswith(" \\"), "an entry continues into its hashes")
                self.assertRegex(lines[i + 1], r"^    --hash=sha256:[0-9a-f]{64}")
        self.assertIn("native/spikes/windows/sandbox/compile_s4_lock.sh write", lock)
        ci = _read(os.path.join(_REPO, ".github", "workflows", "ci.yml"))
        for name in ("pytest", "opencv-contrib-python-headless"):
            self.assertIn(f"{name}=={wanted[name]}", ci, f"{name} at ci.yml's python-tests pin")


class PipeAdapterSocketSemantics(unittest.TestCase):
    """S4's adapter on its POSIX emulation backend: the SOCKET semantics the code RPC relies on (what
    the Windows backend must reproduce with overlapped I/O; the spike proves that on a runner)."""

    @classmethod
    def setUpClass(cls):
        if not hasattr(socket, "AF_UNIX"):
            raise unittest.SkipTest("the POSIX emulation needs AF_UNIX (off Windows)")
        cls.psa = _load("pipe_socket_adapter")
        cls.backend = cls.psa.PosixEmulationBackend()

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="ebs4")
        self.path = os.path.join(self.dir, "rpc.sock")

    def tearDown(self):
        import shutil
        shutil.rmtree(self.dir, ignore_errors=True)

    def sock(self):
        return self.psa.PipeSocket(_backend=self.backend)

    def listening(self):
        srv = self.sock()
        srv.bind(self.path)
        srv.listen(4)
        self.addCleanup(srv.close)
        return srv

    def connected(self):
        srv = self.listening()
        cli = self.sock()
        cli.connect(self.path)
        srv.settimeout(5.0)
        conn, addr = srv.accept()
        self.addCleanup(cli.close)
        self.addCleanup(conn.close)
        self.assertEqual(addr, "")
        return cli, conn

    def test_bind_leaves_a_socket_file_and_refuses_a_second_bind(self):
        self.listening()
        self.assertTrue(os.path.isfile(self.path))
        os.chmod(self.path, 0o666)
        with self.assertRaises(OSError) as ctx:
            self.sock().bind(self.path)
        self.assertEqual(ctx.exception.errno, errno.EADDRINUSE)

    def test_a_round_trip_and_recv_into(self):
        cli, conn = self.connected()
        cli.sendall(b"hello")
        buf = bytearray(16)
        conn.settimeout(5.0)
        n = conn.recv_into(memoryview(buf)[3:], 5)
        self.assertEqual(bytes(buf[3:3 + n]), b"hello")
        conn.sendall(b"ok")
        cli.settimeout(5.0)
        self.assertEqual(cli.recv(16), b"ok")

    def test_a_timeout_raises_socket_timeout_and_zero_would_block(self):
        cli, conn = self.connected()
        conn.settimeout(0.05)
        started = time.monotonic()
        with self.assertRaises(socket.timeout):
            conn.recv(4)
        self.assertLess(time.monotonic() - started, 2.0)
        conn.settimeout(0.0)
        with self.assertRaises(BlockingIOError):
            conn.recv(4)
        with self.assertRaises(ValueError):
            conn.settimeout(-1)

    def test_accept_times_out(self):
        srv = self.listening()
        srv.settimeout(0.05)
        with self.assertRaises(socket.timeout):
            srv.accept()

    def test_end_of_file_after_the_peer_closed(self):
        cli, conn = self.connected()
        cli.close()
        conn.settimeout(5.0)
        self.assertEqual(conn.recv(4), b"")

    def test_shutdown_wakes_a_reader_blocked_in_another_thread(self):
        cli, conn = self.connected()
        got = []
        conn.settimeout(None)
        t = threading.Thread(target=lambda: got.append(conn.recv(4)), daemon=True)
        t.start()
        time.sleep(0.1)
        conn.shutdown(socket.SHUT_RDWR)
        t.join(5.0)
        self.assertFalse(t.is_alive())
        self.assertEqual(got, [b""])
        with self.assertRaises(BrokenPipeError):
            conn.send(b"x")
        with self.assertRaises(OSError):
            cli.shutdown(socket.SHUT_WR)             # a pipe cannot half-close

    def test_connect_to_nothing_and_to_a_stale_socket_file(self):
        with self.assertRaises(FileNotFoundError):
            self.sock().connect(self.path)
        open(self.path, "w").close()
        started = time.monotonic()
        with self.assertRaises(ConnectionRefusedError):
            self.sock().connect(self.path)
        self.assertLess(time.monotonic() - started, 2.0)

    def test_what_a_pipe_cannot_be_is_refused(self):
        cli, _conn = self.connected()
        for call in (cli.fileno, lambda: cli.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 1024),
                     lambda: cli.getsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF)):
            with self.assertRaises(OSError):
                call()
        with self.assertRaises(OSError):
            self.psa.PipeSocket(socket.AF_INET, _backend=self.backend)

    def test_close_is_idempotent_and_then_everything_is_refused(self):
        cli, _conn = self.connected()
        cli.close()
        cli.close()
        with self.assertRaises(OSError) as ctx:
            cli.send(b"x")
        self.assertEqual(ctx.exception.errno, errno.EBADF)

    def test_the_pipe_name_is_a_hash_of_the_path(self):
        a = self.psa.pipe_name(self.path)
        self.assertEqual(a, self.psa.pipe_name(os.path.join(self.dir, ".", "rpc.sock")))
        self.assertNotEqual(a, self.psa.pipe_name(self.path + "2"))
        self.assertRegex(a, r"^eb-s4-[0-9a-f]{24}$")

    def test_install_routes_af_unix_and_leaves_everything_else(self):
        psa = self.psa
        real_socket, real_pair = socket.socket, socket.socketpair
        psa.install(self.backend, force=True)
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.assertIsInstance(s, psa.PipeSocket)
            s.close()
            inet = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.assertIsInstance(inet, real_socket)
            inet.close()
            a, b = socket.socketpair(socket.AF_UNIX, socket.SOCK_STREAM)
            a.settimeout(5.0)
            b.settimeout(5.0)
            a.sendall(b"pair")
            self.assertEqual(b.recv(8), b"pair")
            a.close()
            b.close()
            psa.install(self.backend, force=True)                   # idempotent
        finally:
            psa.uninstall()
        self.assertIs(socket.socket, real_socket)
        self.assertIs(socket.socketpair, real_pair)


if __name__ == "__main__":
    unittest.main()
