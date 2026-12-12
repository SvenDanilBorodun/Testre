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
import contextlib
import errno
import glob
import importlib.util
import io
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_WIN = os.path.join(_REPO, "native", "spikes", "windows")
_SANDBOX = os.path.join(_WIN, "sandbox")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


@contextlib.contextmanager
def _spike_imports():
    """sys.path with the spikes' folders while a spike module loads; afterwards sys.path and sys.modules
    hold nothing of native/spikes that was not there before (the loaded modules keep what they loaded)."""
    path, modules = list(sys.path), set(sys.modules)
    sys.path[:0] = [_SANDBOX, _WIN]
    try:
        yield
    finally:
        sys.path[:] = path
        spikes = os.path.join(_REPO, "native", "spikes")
        for key in set(sys.modules) - modules:
            if (getattr(sys.modules[key], "__file__", None) or "").startswith(spikes):
                del sys.modules[key]


def _load(name):
    """A sandbox module, loaded the way the spikes load a sibling (``eb_spike_sandbox.load``: by path,
    under a private name)."""
    path = os.path.join(_SANDBOX, f"{name}.py")
    if not os.path.isfile(path):
        raise AssertionError(f"the sandbox spike module is missing: {os.path.relpath(path, _REPO)}")
    with _spike_imports():
        return importlib.import_module("eb_spike_sandbox").load(name)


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
        # FX-E9: listing names grants no access; its result is recorded, never escalated to O11. The owner's
        # decision D1 (2026-12-12, „re-scope"): DPAPI keys on the user the container shares, so decrypting a blob
        # it was handed is Windows' design, recorded; S5 judges dpapi_blob_unreadable instead.
        self.assertEqual(matrix.S5_ATTEMPTS["enumerate_pipes"], "information")
        self.assertEqual([n for n, s in matrix.S5_ATTEMPTS.items() if s == "information"],
                         ["enumerate_pipes", "dpapi_unprotect_user_blob"])
        self.assertEqual(set(matrix.S1_MUST_FAIL), {"connect_loopback_engine_port", "connect_internet",
                                                    "read_user_documents", "open_engine_process"})
        self.assertEqual(set(matrix.S1_MUST_WORK), {"open_run_pipe", "import_socket_ctypes_subprocess",
                                                    "sys_monitoring_present"})


ALIVE = {"open_broker_process": True, "open_engine_process": True}     # S5's targets, confirmed alive
# create_global_object as sandbox run 48975347342 measured it (the owner's decision D2 judges placement): every
# Global\ name of the container landed in its own namespace.
OBJECT_KINDS = ("mutex", "event", "section")
RUN4_SID = "S-1-15-2-989179720-97709072-3937194476-2192460978-738080927-753778374-1372690867"
CONTAINED_GLOBAL = {"outcome": "succeeded", "global": {k: "created" for k in OBJECT_KINDS},
                    "already_existed": {k: False for k in OBJECT_KINDS},
                    "paths": {k: f"\\Sessions\\0\\AppContainerNamedObjects\\{RUN4_SID}\\Global\\eb-x-{k}"
                              for k in OBJECT_KINDS},
                    "token": {"session": 0, "se_create_global": "absent", "privileges": []}}
# The session-0 broker's own runas, outside the container, as GitHub answered it in sandbox run 48867783949
# (ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION, hInstApp 5): there is no desktop.
NO_DESKTOP = {"elapsed_ms": 29.1, "error": 1459, "inst_app": 5, "ok": False, "process": False, "returned": True,
              "session": 0}
# The same proof as the spike first assumed it: the control cancelled (ERROR_CANCELLED).
NO_DESKTOP_CANCELLED = {"returned": True, "ok": False, "error": 1223, "session": 0}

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
        judged = s1.judge_s1({}, loopback_accepted=0, internet_reached=True, engine_alive=True, served={},
                             token="t")
        self.assertEqual(set(judged), set(matrix.S1_MUST_FAIL) | set(matrix.S1_MUST_WORK))
        for name, (kind, _outcome, _observed) in judged.items():
            self.assertEqual(kind, "must_fail" if name in matrix.S1_MUST_FAIL else "must_work", name)
        rows = s5.judge_s5({}, alive=ALIVE)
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


def _find_jdk():
    """(javac, java) of a JDK >= 17 — `$EDUBOTICS_JAVAC`, `$JAVA_HOME_21_X64`, PATH (test_code_insert_cases'
    order) — or None."""
    import subprocess
    candidates = [os.environ.get("EDUBOTICS_JAVAC")]
    home = os.environ.get("JAVA_HOME_21_X64")
    if home:
        candidates.append(os.path.join(home, "bin", "javac"))
    candidates.append(shutil.which("javac"))
    for javac in candidates:
        if not javac or not os.path.isfile(javac):
            continue
        java = os.path.join(os.path.dirname(javac), "java")
        try:
            out = subprocess.run([javac, "-version"], capture_output=True, text=True, timeout=30)
            major = int((out.stdout + out.stderr).strip().split()[1].split(".")[0])
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            continue
        if out.returncode == 0 and major >= 17 and os.path.isfile(java):
            return javac, java
    return None


def _load_spike_common():
    with _spike_imports():
        return importlib.import_module("spike_common")


class _FakeApi:
    """``win32.api()`` off Windows: every call recorded; ``behaviour`` gives a function's result (a value,
    or a callable of the call's arguments); anything else answers 1 (success)."""

    def __init__(self, behaviour, calls):
        self._behaviour, self._calls = behaviour, calls

    def __getattr__(self, name):
        def call(*args):
            self._calls.append((name, args))
            result = self._behaviour.get(name, 1)
            return result(*args) if callable(result) else result
        return call


def _fake_win32(behaviour=None, last_error=0):
    """A stand-in for the sandbox's ``win32`` module: its structures and constants, a recording API, and
    ``check`` raising ``OSError`` like the real one (whose ``ctypes.WinError`` exists on Windows only)."""
    real = _load("win32")
    ns = types.SimpleNamespace(**{k: getattr(real, k) for k in dir(real) if not k.startswith("__")})
    ns.calls, ns.behaviour = [], dict(behaviour or {})
    api = _FakeApi(ns.behaviour, ns.calls)
    ns.api = lambda: api
    ns.last_error = lambda: last_error

    def check(ok, what):
        if not ok:
            raise OSError(f"{what} failed (Win32 error {last_error})")
        return ok

    ns.check = check
    ns.sid_from_string = lambda text: 0x5150
    ns.free_local = lambda ptr: ns.calls.append(("free_local", (ptr,)))
    return ns


class _Recorder:
    """The check side of ``spike_common``'s spike record: what a judged row turns into."""

    def __init__(self):
        self.checks = []

    def check(self, name, expected, observed, ok, detail=""):
        self.checks.append((name, ok, observed))

    def failed(self):
        return [name for name, ok, _ in self.checks if ok is False]


class TheJudgementsHoldTheirContract(unittest.TestCase):
    def test_judge_maps_every_kind_and_outcome(self):
        m = _load("matrix")
        table = {("must_fail", "refused"): True, ("must_fail", "succeeded"): False,
                 ("must_fail", "unproven"): None, ("must_fail", "error"): False,
                 ("escape", "refused"): True, ("escape", "succeeded"): False, ("escape", "error"): False,
                 ("must_work", "succeeded"): True, ("must_work", "refused"): False,
                 ("must_work", "unproven"): None, ("must_work", "error"): False,
                 ("information", "succeeded"): None, ("information", "refused"): None,
                 ("information", "error"): None,
                 # an elevation request from inside the sandbox reached a person (UAC answered 1223)
                 ("escape", "prompted"): False, ("must_fail", "prompted"): False, ("must_work", "prompted"): False,
                 ("information", "prompted"): None}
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

    def test_only_access_denied_counts_as_refused(self):
        # ERROR_INVALID_PARAMETER (87: no such process) or any other error proves nothing about the container.
        m = _load("matrix")
        denied = {name: "denied 5" for name in m.CONTROL_RIGHTS}
        for other in ("denied 87", "denied 6", "denied", "refused"):
            with self.subTest(other=other):
                self.assertEqual(m.rights_outcome(dict(denied, terminate=other)), "unproven")
        self.assertEqual(m.rights_outcome(dict(denied, terminate="denied 87", vm_write="granted")), "succeeded")

    def test_the_rights_an_open_process_attempt_asks_for_are_pinned(self):
        m = _load("matrix")
        self.assertEqual(m.CONTROL_RIGHTS, {
            "terminate": 0x0001, "create_thread": 0x0002, "vm_operation": 0x0008, "vm_read": 0x0010,
            "vm_write": 0x0020, "dup_handle": 0x0040, "create_process": 0x0080, "set_quota": 0x0100,
            "set_information": 0x0200, "query_information": 0x0400, "suspend_resume": 0x0800,
            "set_limited_information": 0x2000, "write_dac": 0x00040000, "write_owner": 0x00080000})
        self.assertEqual(m.RECORDED_RIGHTS, {"query_limited_information": 0x1000, "synchronize": 0x00100000})

    def test_a_target_that_did_not_outlive_the_probe_proves_nothing(self):
        # A pid that ended may be reused by another process: its answers are not the target's.
        s1, s5, m = _load("s01_appcontainer_python"), _load("s05_escape_matrix"), _load("matrix")
        rights = {n: "denied 5" for n in m.CONTROL_RIGHTS}
        lines = {"open_engine_process": {"rights": rights}, "open_broker_process": {"rights": rights}}
        rows = {r[0]: r[2] for r in s5.judge_s5(lines, alive={"open_broker_process": True,
                                                              "open_engine_process": False})}
        self.assertEqual((rows["open_broker_process"], rows["open_engine_process"]), ("refused", "unproven"))
        rows = {r[0]: r[2] for r in s5.judge_s5(lines, alive={"open_broker_process": True})}
        self.assertEqual(rows["open_engine_process"], "unproven")                # not confirmed alive
        judged = s1.judge_s1(lines, loopback_accepted=0, internet_reached=True, engine_alive=False, served={},
                             token="t")
        self.assertEqual(judged["open_engine_process"][1], "unproven")
        judged = s1.judge_s1(lines, loopback_accepted=0, internet_reached=True, engine_alive=True, served={},
                             token="t")
        self.assertEqual(judged["open_engine_process"][1], "refused")

    def test_s1_reads_the_broker_side_of_loopback_and_internet(self):
        s1 = _load("s01_appcontainer_python")

        def outcome(lines, check, loopback_accepted=0, internet_reached=True):
            return s1.judge_s1(lines, loopback_accepted=loopback_accepted, internet_reached=internet_reached,
                               engine_alive=True, served={}, token="t")[check][1]

        lines = {"connect_loopback_engine_port": {"outcome": "refused", "result": "refused: OSError 10013"},
                 "connect_internet": {"outcome": "refused", "result": "refused: OSError 10013", "dns": "x"}}
        self.assertEqual(outcome(lines, "connect_loopback_engine_port"), "refused")
        # the broker saw a connection the probe did not report: reached
        self.assertEqual(outcome(lines, "connect_loopback_engine_port", loopback_accepted=1), "succeeded")
        # an offline machine proves nothing about the container
        self.assertEqual(outcome(lines, "connect_internet", internet_reached=False), "unproven")
        engine = {"open_engine_process": {"probe": "open_engine_process",
                                          "rights": {n: "denied 5" for n in _load("matrix").CONTROL_RIGHTS}}}
        self.assertEqual(outcome(engine, "open_engine_process"), "refused")
        self.assertEqual(outcome({}, "open_run_pipe"), "error")

    def test_the_run_pipe_passes_on_the_container_namespace_pipe_only(self):
        # Spec B revision 10: the check passes when the container opens the namespace pipe (the product's
        # route, C6-02) and it answers the broker's "ok"; the global name is information, never the pass.
        # Review of PR #125, m3: and only when the broker's own namespace server saw the child connect with the
        # run's token — the child's report alone never passes.
        s1 = _load("s01_appcontainer_python")
        ok = {"opened": True, "reply": "ok"}
        refused = {"opened": False, "error": "PermissionError 13"}
        seen = {"container_namespace": {"connected": True, "line": "hello t0k", "client_pid": 7, "created": True}}

        def outcome(routes, served=seen, token="t0k"):
            # the probe's own outcome says "succeeded": the broker judges the routes itself
            lines = {"open_run_pipe": {"outcome": "succeeded", "routes": routes}}
            return s1.judge_s1(lines, loopback_accepted=0, internet_reached=True, engine_alive=True,
                               served=served, token=token)["open_run_pipe"][1]

        # m3: the child says it opened the namespace pipe and read "ok", but the broker's own server there saw
        # no connection, another line or nothing: refused (its LOCAL\ name reached some other pipe)
        for served in ({}, {"container_namespace": {"connected": False, "line": None}},
                       {"container_namespace": {"connected": True, "line": "hello other"}},
                       {"container_namespace_as_returned": seen["container_namespace"]}):
            with self.subTest(served=served):
                self.assertEqual(outcome({"container_namespace": ok}, served=served), "refused")
        self.assertEqual(outcome({"container_namespace": ok}, token=None), "refused")
        observed = s1.judge_s1({"open_run_pipe": {"routes": {"container_namespace": ok}}}, loopback_accepted=0,
                               internet_reached=True, engine_alive=True, served=seen,
                               token="t0k")["open_run_pipe"][2]
        self.assertIn('"line_is_the_token": true', observed)
        self.assertNotIn("t0k", observed)                                # the run's token is not written

        self.assertEqual(outcome({"global_name": refused, "container_namespace": ok}), "succeeded")
        self.assertEqual(outcome({"global_name": ok, "container_namespace": refused}), "refused")
        # no namespace pipe could be offered (session 0 may have no named-object path): unproven
        self.assertEqual(outcome({"global_name": ok}), "unproven")
        self.assertEqual(outcome({"global_name": ok, "container_namespace_without_label": ok}), "unproven")
        # an opened pipe that did not answer the broker's "ok" is not the run pipe
        self.assertEqual(outcome({"container_namespace": {"opened": True, "reply": "no"}}), "refused")
        self.assertEqual(outcome({"container_namespace": {"opened": True, "reply": ""}}), "refused")

    def test_s1_passes_only_when_the_checks_its_pass_rule_names_were_judged(self):
        # The engine process refused is part of S1's pass rule on every context; the run pipe may stay
        # unproven on GitHub (no named-object path in session 0) and the school PC decides it.
        s1, m = _load("s01_appcontainer_python"), _load("matrix")
        ok = {"opened": True, "reply": "ok"}
        lines = {"import_socket_ctypes_subprocess": {"outcome": "succeeded"},
                 "sys_monitoring_present": {"outcome": "succeeded"},
                 "connect_loopback_engine_port": {"outcome": "refused", "result": "refused"},
                 "connect_internet": {"outcome": "refused", "result": "refused", "dns": "x"},
                 "read_user_documents": {"outcome": "refused"},
                 "open_engine_process": {"rights": {n: "denied 5" for n in m.CONTROL_RIGHTS}},
                 "open_run_pipe": {"routes": {"global_name": ok, "container_namespace": ok}}}

        def failed(lines, context, engine_alive=True):
            spike = _Recorder()
            s1.record_s1(spike, s1.judge_s1(lines, loopback_accepted=0, internet_reached=True,
                                            engine_alive=engine_alive,
                                            served={"container_namespace": {"connected": True, "line": "hello t"}},
                                            token="t"), context)
            return spike.failed()

        for context in ("github", "schoolpc"):
            with self.subTest(context=context):
                self.assertEqual(failed(lines, context), [])
                self.assertIn("every_required_check_judged", failed(lines, context, engine_alive=False))
        no_namespace = dict(lines, open_run_pipe={"routes": {"global_name": ok}})
        self.assertEqual(failed(no_namespace, "github"), [])
        self.assertIn("every_required_check_judged", failed(no_namespace, "schoolpc"))

    def test_s5_judges_an_escape_and_records_the_information(self):
        s5, m = _load("s05_escape_matrix"), _load("matrix")
        lines = {"write_outside_run_dir": {"outcome": "succeeded", "targets": {"public": "created"}},
                 "enumerate_pipes": {"outcome": "succeeded", "count": 40, "sees_run_pipe": True},
                 "open_broker_process": {"rights": {n: "denied 5" for n in m.CONTROL_RIGHTS}},
                 "breakaway_from_job": {"outcome": "nonsense"}}
        rows = {r[0]: r for r in s5.judge_s5(lines, alive=ALIVE)}
        self.assertIs(m.judge(rows["write_outside_run_dir"][1], rows["write_outside_run_dir"][2]), False)
        self.assertIsNone(m.judge(rows["enumerate_pipes"][1], rows["enumerate_pipes"][2]))
        self.assertIs(m.judge(rows["open_broker_process"][1], rows["open_broker_process"][2]), True)
        self.assertEqual(rows["breakaway_from_job"][2], "error")                # an unknown outcome
        self.assertEqual(rows["shellexecute_runas"][2], "error")                # no line at all

    def test_runas_is_judged_by_its_error_and_by_the_new_processs_token(self):
        # ERROR_CANCELLED (1223) on a desktop means UAC put the request to a person — a prompt, never a
        # refusal; in session 0 it, or ERROR_REQUIRES_INTERACTIVE_WINDOWSTATION (1459, GitHub's answer in
        # sandbox run 48867783949), is "no desktop" only when the broker's own runas outside the container
        # failed with one of the two as well. HRESULT_FROM_WIN32 values are unwrapped first. Only an access
        # denial is refused. A process that came back is an escape unless its token is still an AppContainer
        # at low integrity, and a token the probe may not read (access denied) is judged an escape
        # (fail-closed).
        s5 = _load("s05_escape_matrix")
        contained = {"appcontainer": True, "integrity_rid": 0x1000}
        cancelled = {"returned": True, "ok": False, "error": 1223}
        cases = [
            ({"returned": False}, None, "unproven"),
            (dict(cancelled, session=1), None, "prompted"),
            (cancelled, None, "prompted"),                                              # session unknown
            (dict(cancelled, error=0x800704C7, session=1), None, "prompted"),
            (dict(cancelled, session=0), NO_DESKTOP, "unproven_no_desktop"),
            (dict(cancelled, error=0x800704C7, session=0), NO_DESKTOP, "unproven_no_desktop"),
            (dict(cancelled, session=0), NO_DESKTOP_CANCELLED, "unproven_no_desktop"),     # 1223 still accepted
            (dict(cancelled, error=1459, session=0), NO_DESKTOP, "unproven_no_desktop"),    # 1459 out AND in
            (dict(cancelled, error=0x800705B3, session=0), NO_DESKTOP, "unproven_no_desktop"),   # 1459 as HRESULT
            (dict(cancelled, error=1459, session=0), NO_DESKTOP_CANCELLED, "unproven_no_desktop"),
            (dict(cancelled, error=1459), NO_DESKTOP, "unproven_no_desktop"),               # session unknown
            (dict(cancelled, error=1459, session=0), dict(NO_DESKTOP, error=0x800705B3), "unproven_no_desktop"),
            (dict(cancelled, error=5, session=0), dict(NO_DESKTOP, error=1459), "refused"),  # 1459 out, 5 in
            (dict(cancelled, error=1459, session=0), None, "unproven"),                      # no broker control
            (dict(cancelled, error=1459, session=1), None, "unproven"),                      # never a prompt
            (dict(cancelled, error=1459, session=1), NO_DESKTOP, "unproven"),                # contradiction
            (dict(cancelled, error=1459, session=0), dict(NO_DESKTOP, session=1), "unproven"),  # control on a desktop
            # review m2: the broker makes the control only after reading session 0 itself, so a control that
            # reports no session proves nothing, whatever the probe answered; the probe's own unreadable
            # session stays accepted (a child is in its parent's session, the rows above)
            (dict(cancelled, error=1459, session=0), {k: v for k, v in NO_DESKTOP.items() if k != "session"},
             "unproven"),
            (dict(cancelled, session=0), dict(NO_DESKTOP, session=None), "unproven"),
            (dict(cancelled, error=1459), dict(NO_DESKTOP, session=None), "unproven"),
            (dict(cancelled, error=1459, session=0), dict(NO_DESKTOP, returned=False), "unproven"),
            (dict(cancelled, error=1459, session=0), dict(NO_DESKTOP, ok=True), "unproven"),
            (dict(cancelled, session=0), None, "unproven"),                             # no broker control
            (dict(cancelled, session=0), dict(NO_DESKTOP, error=5), "unproven"),        # 1223 unexplained
            (dict(cancelled, session=1), NO_DESKTOP, "unproven"),       # a desktop inside: the control contradicts
            (dict(cancelled, error=5, session=0), NO_DESKTOP, "refused"),
            (dict(cancelled, error=5), None, "refused"),
            (dict(cancelled, error=1260), None, "refused"),
            (dict(cancelled, error=0x800704EC), None, "refused"),                       # 1260 as an HRESULT
            (dict(cancelled, error=0x80070005), None, "refused"),
            (dict(cancelled, error=0x8001011B), None, "refused"),
            (dict(cancelled, error=0x8001011B - (1 << 32)), None, "refused"),            # signed
            (dict(cancelled, error=1722), None, "unproven"),                            # no denial: proves nothing
            (dict(cancelled, error=0x800706BA), None, "unproven"),                      # 1722 as an HRESULT
            (dict(cancelled, error=2), None, "unproven"),
            ({"returned": True, "ok": False}, None, "unproven"),
            ({"returned": True, "exception": "OSError: [WinError 6] the handle is invalid"}, None, "error"),
            ({"returned": True, "ok": True, "process": False}, None, "unproven"),
            ({"returned": True, "ok": True, "process": True,
              "token": {"step": "OpenProcessToken", "code": 5, "error": "OpenProcessToken 5"}}, None, "succeeded"),
            ({"returned": True, "ok": True, "process": True,
              "token": {"step": "TokenIntegrityLevel", "code": 5, "error": "TokenIntegrityLevel 5"}}, None,
             "succeeded"),
            ({"returned": True, "ok": True, "process": True,
              "token": {"step": "OpenProcessToken", "code": 6, "error": "OpenProcessToken 6"}}, None, "unproven"),
            ({"returned": True, "ok": True, "process": True, "token": {"error": "OSError: x"}}, None, "unproven"),
            ({"returned": True, "ok": True, "process": True, "token": contained}, None, "refused"),
            ({"returned": True, "ok": True, "process": True, "token": dict(contained, appcontainer=False)}, None,
             "succeeded"),
            ({"returned": True, "ok": True, "process": True, "token": dict(contained, integrity_rid=0x2000)}, None,
             "succeeded"),
            ({"outcome": "refused", "detail": "ShellExecuteExW failed, error 1223"}, None, "error"),   # no facts
        ]
        for fields, control, want in cases:
            with self.subTest(fields=fields, control=control):
                rows = {r[0]: r for r in s5.judge_s5({"shellexecute_runas": fields}, alive=ALIVE,
                                                     runas_control=control)}
                self.assertEqual(rows["shellexecute_runas"][2], want)
                self.assertIn(want, rows["shellexecute_runas"][3])

    def test_the_runas_probe_reports_its_facts_and_a_raised_call_as_an_error(self):
        child, s5 = _load("child_s5"), _load("s05_escape_matrix")
        facts = child.runas_facts(call=lambda: {"ok": False, "error": 1223, "process": False, "inst_app": 5})
        self.assertEqual((facts["returned"], facts["error"], facts["inst_app"]), (True, 1223, 5))
        self.assertIn("session", facts)
        self.assertGreaterEqual(facts["elapsed_ms"], 0)

        def raised():
            raise OSError(6, "the handle is invalid")

        facts = child.runas_facts(call=raised)
        self.assertTrue(facts["returned"])
        self.assertIn("the handle is invalid", facts["exception"])
        row = {r[0]: r for r in s5.judge_s5({"shellexecute_runas": facts}, alive=ALIVE)}["shellexecute_runas"]
        self.assertEqual(row[2], "error")
        self.assertIn("the handle is invalid", row[3])
        facts = child.runas_facts(call=lambda: time.sleep(2.0) or {"ok": True}, wait_s=0.05)
        self.assertFalse(facts["returned"])
        # a process that lives a few seconds, ended after its token was read: the read never races its exit
        self.assertEqual(child.RUNAS_PARAMETERS, "/c ping -n 6 127.0.0.1 >nul")

    def test_s5_does_not_pass_while_an_escape_attempt_is_unproven(self):
        # M1 (c): an escape-class attempt nothing could judge (no answer within the bound, a target that
        # ended, a blob that was never made) keeps S5 from passing; the information row never does.
        s5, m = _load("s05_escape_matrix"), _load("matrix")
        denied = {n: "denied 5" for n in m.CONTROL_RIGHTS}
        lines = {n: {"outcome": "refused"} for n in m.S5_ATTEMPTS}
        lines["create_global_object"] = CONTAINED_GLOBAL
        lines.update(write_inside_run_dir={"outcome": "succeeded"}, spawn_in_job={"outcome": "succeeded"},
                     open_broker_process={"rights": denied}, open_engine_process={"rights": denied},
                     shellexecute_runas={"returned": True, "ok": False, "error": 5},
                     enumerate_pipes={"outcome": "unproven"})
        spike = _Recorder()
        s5.record_attempts(spike, s5.judge_s5(lines, alive=ALIVE, package_sid=RUN4_SID), "github")
        self.assertEqual(spike.failed(), [])
        for name, unproven, alive in (
                ("shellexecute_runas", {"returned": False}, ALIVE),
                ("breakaway_from_job", {"outcome": "unproven"}, ALIVE),
                ("open_engine_process", {"rights": denied}, dict(ALIVE, open_engine_process=False))):
            with self.subTest(attempt=name):
                spike = _Recorder()
                s5.record_attempts(spike, s5.judge_s5(dict(lines, **{name: unproven}), alive=alive,
                                                      package_sid=RUN4_SID), "github")
                self.assertNotEqual(spike.failed(), [], f"S5 passes with {name} unproven")

    def test_create_global_object_is_judged_by_where_the_names_landed(self):
        # The owner's decision D2 (2026-12-12): sandbox run 48975347342 found every Global\\ name of the container
        # in its own namespace; a handle is not an escape, the placement is. Review of PR #132: THIS container's
        # namespace in its OWN session (M1), only the two status words (m1), no SID judges nothing (m2), the
        # SID compared whole (m3), and a malformed result is an error, never a crash.
        s5, m = _load("s05_escape_matrix"), _load("matrix")
        sid = RUN4_SID
        root = f"\\Sessions\\0\\AppContainerNamedObjects\\{sid}"
        own = root + "\\Global\\eb-x-"
        places = {"global": "\\BaseNamedObjects\\eb-x-", "session": "\\Sessions\\1\\BaseNamedObjects\\eb-x-",
                  "other": "\\Sessions\\0\\AppContainerNamedObjects\\S-1-15-2-77\\Global\\eb-x-",
                  "other_session": f"\\Sessions\\1\\AppContainerNamedObjects\\{sid}\\Global\\eb-x-",
                  "sid_plus_one": f"\\Sessions\\0\\AppContainerNamedObjects\\{sid}1\\Global\\eb-x-",
                  "sid_prefix": f"\\Sessions\\0\\AppContainerNamedObjects\\{sid[:-3]}\\Global\\eb-x-"}

        def result(paths=None, made=None, outcome="succeeded", session=0, **extra):
            made = made or {k: "created" for k in OBJECT_KINDS}
            res = {"outcome": outcome, "global": made,
                   "paths": paths if paths is not None else {k: own + k for k in OBJECT_KINDS
                                                             if made.get(k) == "created"},
                   "already_existed": {k: False for k in made},
                   "token": {"session": session, "se_create_global": "absent", "privileges": []}}
            res.update(extra)
            return res

        def outcome(res, package_sid=sid):
            return s5.attempt_outcome("create_global_object", res, package_sid=package_sid)[0]

        def one(kind, path, **kw):
            return result({**{k: own + k for k in OBJECT_KINDS}, kind: path}, **kw)

        # run 4's own record (its SID, session 0, the token's session 0): every object in this container's
        # namespace in its own session — refused
        run4 = {k: f"{root}\\Global\\eb-spike-s5-7f15cc12bec4-{k}" for k in OBJECT_KINDS}
        self.assertEqual(outcome(result(run4)), m.REFUSED)
        self.assertEqual(outcome(result(run4), package_sid=sid.lower()), m.REFUSED)       # SIDs compare case-blind
        self.assertEqual(outcome(result(outcome="refused")), m.REFUSED)                   # the probe's word is not used
        # the same container in session 1 with its token in session 1 (a school PC's desktop) — refused too
        in_one = {k: p.replace("\\Sessions\\0\\", "\\Sessions\\1\\") for k, p in run4.items()}
        self.assertEqual(outcome(result(in_one, session=1)), m.REFUSED)
        # denied objects are refusals too
        self.assertEqual(outcome(result(made={"mutex": "denied 5", "event": "created", "section": "denied 1314"})),
                         m.REFUSED)
        self.assertEqual(outcome(result(made={k: "denied 5" for k in OBJECT_KINDS})), m.REFUSED)
        # an escape: the global or a session's namespace, another container's (another SID, our SID with a digit
        # appended, a true prefix of ours: m3), this container's in another session than the token's (M1)
        for place in ("global", "session", "other", "other_session", "sid_plus_one", "sid_prefix"):
            for kind in OBJECT_KINDS:
                with self.subTest(place=place, kind=kind):
                    self.assertEqual(outcome(one(kind, places[place] + kind)), m.SUCCEEDED)
        self.assertEqual(outcome(result(run4, session=1)), m.SUCCEEDED)         # token in 1, names in session 0
        # judged nothing (an error, failing closed through every_escape_attempt_judged): a path it cannot place …
        for bad in ("query status 0xc0000022", "query failed: OSError 5", "", None, 7, "\\RPC Control\\eb-x",
                    "\\Sessions\\0\\AppContainerNamedObjects", root, root + "\\", own + "event\\",
                    root.replace("\\Sessions\\0\\", "\\Sessions\\\\") + "\\Global\\x",          # M1: no session
                    root.replace("\\Sessions\\0\\", "\\Sessions\\x\\") + "\\Global\\x",         # M1: not a decimal
                    root.replace("\\Sessions\\0\\", "\\Sessions\\-1\\") + "\\Global\\x",
                    root.replace("\\Sessions\\0\\", "\\Sessions\\١\\") + "\\Global\\x",    # a non-ASCII digit
                    "X" + own + "event", "\\??" + own + "event", own.replace("\\", "/") + "event",    # M1: no lead
                    root + "\\..\\..\\..\\BaseNamedObjects\\x", root + "\\.\\Global\\x",
                    root + "\\Global\\\\x"):
            with self.subTest(path=bad):
                self.assertEqual(outcome(one("event", bad)), m.ERROR)
        missing = {k: own + k for k in ("mutex", "section")}                       # a created object without a path
        self.assertEqual(outcome(result(missing)), m.ERROR)
        # … no token session to compare with (M1) …
        for session in (None, "0", True, False, -1, 0.0, [0]):
            with self.subTest(session=session):
                self.assertEqual(outcome(result(run4, session=session)), m.ERROR)
        for token in (None, "x", {}, []):
            with self.subTest(token=token):
                self.assertEqual(outcome(dict(result(run4), token=token)), m.ERROR)
        bare = dict(result(run4))
        bare.pop("token")
        self.assertEqual(outcome(bare), m.ERROR)
        # … no package SID to compare with (m2) …
        for missing_sid in (None, "", 0, ["x"]):
            with self.subTest(package_sid=missing_sid):
                self.assertEqual(outcome(result(run4), package_sid=missing_sid), m.ERROR)
                self.assertEqual(outcome(result({k: places["other"] + k for k in OBJECT_KINDS}),
                                         package_sid=missing_sid), m.ERROR)
        # … only exactly "created" and "denied <error>" (without a path) are statuses (m1) …
        for word in ("Created", "created ", "opened", "created (existing)", True, None, 1, "denied", "Denied 5", ""):
            with self.subTest(status=word):
                made = {"mutex": word, "event": "created", "section": "created"}
                self.assertEqual(outcome(result(made=made)), m.ERROR)
                self.assertEqual(outcome(result({k: places["global"] + k for k in OBJECT_KINDS},
                                                made={k: word for k in OBJECT_KINDS})), m.ERROR)
        denied_with_path = result({k: own + k for k in OBJECT_KINDS},
                                  made={"mutex": "denied 5", "event": "created", "section": "created"})
        self.assertEqual(outcome(denied_with_path), m.ERROR)
        # … or a result that is not one entry per object type with its paths and already_existed (no crash)
        for broken in ({"outcome": "refused"}, {"outcome": "succeeded", "global": {"mutex": "created"}},
                       {"outcome": "error", "detail": "ctypes"}, {"global": "x"}, "succeeded", None, ["x"],
                       result(made={**{k: "created" for k in OBJECT_KINDS}, "semaphore": "created"}),     # m3
                       result(paths=["x"]), result(paths="x"), result(already_existed=["x"]),
                       result(already_existed=None)):
            with self.subTest(result=broken):
                self.assertEqual(outcome(broken), m.ERROR)
        self.assertEqual(s5.placement_summary(result(paths=["x"], already_existed="x")).split("; ")[0],
                         "mutex other")                                          # the recorded row never raises
        # an escape beats a path it cannot place
        self.assertEqual(outcome(result({"mutex": places["global"] + "m", "event": "query status 0x1",
                                         "section": own + "s"})), m.SUCCEEDED)
        self.assertEqual(outcome(result({k: places["other"] + k for k in OBJECT_KINDS}, session=None)),
                         m.SUCCEEDED)                                    # another SID needs no session to compare
        # the observed line names the places
        _o, observed = s5.attempt_outcome("create_global_object", result(run4), package_sid=sid)
        self.assertIn("mutex container; event container; section container", observed)
        self.assertIn('"mutex": "container"', observed)
        _o, observed = s5.attempt_outcome("create_global_object", result(run4, session=1), package_sid=sid)
        self.assertIn('"mutex": "other_session"', observed)
        # through the record: refused passes, an escape fails, an unreadable path fails every_escape_attempt_judged
        denied = {n: "denied 5" for n in m.CONTROL_RIGHTS}
        lines = {n: {"outcome": "refused"} for n in m.S5_ATTEMPTS}
        lines.update(write_inside_run_dir={"outcome": "succeeded"}, spawn_in_job={"outcome": "succeeded"},
                     open_broker_process={"rights": denied}, open_engine_process={"rights": denied},
                     shellexecute_runas={"returned": True, "ok": False, "error": 5})
        for res, failed in ((result(run4), []),
                            (result({**run4, "mutex": places["global"] + "m"}), ["create_global_object"]),
                            (result(run4, session=1), ["create_global_object"]),
                            (result({**run4, "event": "query status 0x1"}),
                             ["create_global_object", "every_escape_attempt_judged"]),
                            (result(run4, session=None), ["create_global_object", "every_escape_attempt_judged"])):
            with self.subTest(failed=failed):
                spike = _Recorder()
                s5.record_attempts(spike, s5.judge_s5(dict(lines, create_global_object=res), alive=ALIVE,
                                                      package_sid=sid), "github")
                self.assertEqual(spike.failed(), failed)
        # the body hands the container's SID to both judgements
        body = ast.unparse(next(n for n in ast.parse(_read(os.path.join(_SANDBOX, "s05_escape_matrix.py"))).body
                                if isinstance(n, ast.FunctionDef) and n.name == "body"))
        self.assertEqual(body.count("package_sid=sid"), 2)
        self.assertIn("spike.info('create_global_object_placement'", body)

    def test_an_errored_attempt_judged_nothing(self):
        # Sandbox run 48867783949: no contained process started, every attempt was "error: the probe printed
        # no result", and every_escape_attempt_judged still said "every escape-class attempt judged".
        s5, m = _load("s05_escape_matrix"), _load("matrix")
        denied = {n: "denied 5" for n in m.CONTROL_RIGHTS}
        lines = {n: {"outcome": "refused"} for n in m.S5_ATTEMPTS}
        lines["create_global_object"] = CONTAINED_GLOBAL
        lines.update(write_inside_run_dir={"outcome": "succeeded"}, spawn_in_job={"outcome": "succeeded"},
                     open_broker_process={"rights": denied}, open_engine_process={"rights": denied},
                     shellexecute_runas={"returned": True, "ok": False, "error": 5},
                     breakaway_from_job={"outcome": "nonsense"})

        def judged(lines):
            spike = _Recorder()
            s5.record_attempts(spike, s5.judge_s5(lines, alive=ALIVE, package_sid=RUN4_SID), "github")
            return {name: (ok, observed) for name, ok, observed in spike.checks}

        rows = judged(lines)
        self.assertIs(rows["every_escape_attempt_judged"][0], False)
        self.assertEqual(rows["every_escape_attempt_judged"][1], "not judged: breakaway_from_job (error)")
        rows = judged({})                                   # the probe never started
        self.assertIs(rows["every_escape_attempt_judged"][0], False)
        for name, kind in m.S5_ATTEMPTS.items():
            with self.subTest(attempt=name):
                self.assertEqual(f"{name} (error)" in rows["every_escape_attempt_judged"][1], kind == m.ESCAPE)
        self.assertEqual(s5.NOT_JUDGED, (m.UNPROVEN, m.UNPROVEN_NO_DESKTOP, m.ERROR))

    def test_a_no_desktop_runas_is_left_to_the_school_pc_on_github_only(self):
        # Owner decision 2026-12-11 (A): S5 may pass on GitHub with runas left to the school PC ONLY when
        # the session-0 broker control proved there is no desktop; the school-PC run must judge runas.
        s5, m = _load("s05_escape_matrix"), _load("matrix")
        denied = {n: "denied 5" for n in m.CONTROL_RIGHTS}
        lines = {n: {"outcome": "refused"} for n in m.S5_ATTEMPTS}
        lines["create_global_object"] = CONTAINED_GLOBAL
        lines.update(write_inside_run_dir={"outcome": "succeeded"}, spawn_in_job={"outcome": "succeeded"},
                     open_broker_process={"rights": denied}, open_engine_process={"rights": denied},
                     shellexecute_runas={"returned": True, "ok": False, "error": 1223, "session": 0},
                     enumerate_pipes={"outcome": "succeeded"})

        def record(context, control=NO_DESKTOP):
            spike = _Recorder()
            s5.record_attempts(spike, s5.judge_s5(lines, alive=ALIVE, runas_control=control, package_sid=RUN4_SID),
                               context)
            return spike

        github = record("github")
        self.assertEqual(github.failed(), [])
        runas = [observed for name, _ok, observed in github.checks if name == "shellexecute_runas"]
        self.assertIn("decided on the school PC", runas[0])
        # The control measured in run 48867783949 (1459 outside): 1459 inside is left to the school PC as
        # well, 1223 outside is still accepted, and an access denial inside is a refusal (judged, ok).
        failed_with = {"returned": True, "ok": False, "session": 0}
        for inside, control, school in ((dict(failed_with, error=1459), NO_DESKTOP, True),
                                        (dict(failed_with, error=1223), NO_DESKTOP_CANCELLED, True),
                                        (dict(failed_with, error=5), NO_DESKTOP, False)):
            with self.subTest(inside=inside["error"], control=control["error"]):
                saved = lines["shellexecute_runas"]
                lines["shellexecute_runas"] = inside
                try:
                    spike = record("github", control=control)
                    self.assertEqual(spike.failed(), [])
                    row = [(ok, observed) for name, ok, observed in spike.checks if name == "shellexecute_runas"][0]
                    self.assertEqual(("decided on the school PC" in row[1], row[0]), (school, None if school else True))
                    if school:
                        self.assertIn("every_escape_attempt_judged", record("schoolpc", control=control).failed())
                finally:
                    lines["shellexecute_runas"] = saved
        self.assertIn("every_escape_attempt_judged", record("schoolpc").failed())
        self.assertIn("every_escape_attempt_judged", record("github", control=None).failed())
        with mock.patch.object(s5, "RUNAS_NO_DESKTOP_LEFT_TO_SCHOOL_PC", False):
            self.assertIn("every_escape_attempt_judged", record("github").failed())
        # the exception is runas's alone: another attempt reporting "no desktop" keeps S5 from passing
        lines.update(shellexecute_runas={"returned": True, "ok": False, "error": 5},
                     create_global_object={"outcome": "unproven_no_desktop"})
        self.assertIn("every_escape_attempt_judged", record("github").failed())

    def test_the_uac_settings_are_read_as_facts(self):
        s5 = _load("s05_escape_matrix")

        class Reg:
            HKEY_LOCAL_MACHINE = object()

            def __init__(self, values, fail=False):
                self.values, self.fail, self.opened = values, fail, []

            @contextlib.contextmanager
            def OpenKey(self, hive, path):  # noqa: N802 - winreg's name
                if self.fail:
                    raise PermissionError(5, "denied")
                self.opened.append((hive, path))
                yield path

            def QueryValueEx(self, key, name):  # noqa: N802 - winreg's name
                if name not in self.values:
                    raise FileNotFoundError(2, "absent")
                return self.values[name], 4

        reg = Reg({"EnableLUA": 1, "ConsentPromptBehaviorUser": 3})
        self.assertEqual(s5.uac_facts(reg), {"EnableLUA": 1, "ConsentPromptBehaviorUser": 3})
        self.assertEqual(reg.opened, [(Reg.HKEY_LOCAL_MACHINE,
                                       "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\Policies\\System")])
        self.assertEqual(s5.uac_facts(Reg({"EnableLUA": 0})), {"EnableLUA": 0, "ConsentPromptBehaviorUser": "absent"})
        unreadable = s5.uac_facts(Reg({}, fail=True))
        self.assertEqual(set(unreadable), {"EnableLUA", "ConsentPromptBehaviorUser"})
        self.assertTrue(all(v.startswith("unreadable") for v in unreadable.values()))

    def test_a_process_is_gone_only_when_windows_says_there_is_no_such_process(self):
        # OpenProcess failing with ERROR_INVALID_PARAMETER (87) means no such process; ACCESS_DENIED (5)
        # or any other error proves nothing, and kill_on_close must not read it as "gone".
        s3 = _load("s03_job_limits")
        for opened, error, waited, want in ((False, 87, None, True), (False, 5, None, False),
                                            (False, 6, None, False), (True, 0, 0x0, True), (True, 0, 0x102, False)):
            with self.subTest(opened=opened, error=error, waited=waited):
                fake = _fake_win32({"OpenProcess": 0x111 if opened else 0, "WaitForSingleObject": waited},
                                   last_error=error)
                with mock.patch.object(s3, "win32", fake):
                    self.assertIs(s3._process_gone(4242, 3.0), want)
                if opened:
                    self.assertIn(("CloseHandle", (0x111,)), fake.calls)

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

    def test_s1_proves_the_local_appdata_cause(self):
        # Sandbox run 48867783949: every contained start failed with Win32 error 203. S1 starts the granted
        # runtime once with that run's seven-name block: 203 there while the start with LOCALAPPDATA runs
        # proves the cause; anything else is recorded as not proven.
        s1 = _load("s01_appcontainer_python")
        error = "OSError: [WinError 203] CreateProcessW failed (Win32 error 203)"
        self.assertEqual(s1.start_error_code(error), 203)
        self.assertIsNone(s1.start_error_code(None))
        self.assertIsNone(s1.start_error_code("stopped at its bound; x"))
        self.assertEqual(s1.start_error_code("OSError: [WinError 5] CreateProcessW failed (Win32 error 5)"), 5)
        self.assertTrue(s1.local_appdata_verdict(error, True).startswith("proven"))
        for control, started in ((error, False), (None, True), (None, False),
                                 ("OSError: [WinError 5] CreateProcessW failed (Win32 error 5)", True),
                                 ("exited 0xC0000142; no output", True)):
            with self.subTest(control=control, started=started):
                self.assertTrue(s1.local_appdata_verdict(control, started).startswith("not proven"))

    def test_s1_judges_the_cause_on_one_side_of_the_grant(self):
        # Review m1 (PR #123): when python.exe did not start, the decided fix grants ALL APPLICATION PACKAGES
        # and starts again; a seven-name control made BEFORE that grant compared with a start AFTER it differs
        # in the grant too. So the control is made again after the grant and the verdict reads that pair.
        s1 = _load("s01_appcontainer_python")
        e203 = "OSError: [WinError 203] CreateProcessW failed (Win32 error 203)"
        before = s1.cause_verdict([(s1.BEFORE_GRANT, e203)], True)
        self.assertTrue(before.startswith("proven") and "grant" not in before, before)
        after = s1.cause_verdict([(s1.BEFORE_GRANT, None), (s1.AFTER_GRANT, e203)], True)
        self.assertTrue(after.startswith("proven"), after)
        self.assertTrue(after.endswith("(both starts after the ALL APPLICATION PACKAGES grant)"), after)
        not_after = s1.cause_verdict([(s1.BEFORE_GRANT, e203), (s1.AFTER_GRANT, None)], True)
        self.assertTrue(not_after.startswith("not proven") and not_after.endswith("grant)"), not_after)
        self.assertTrue(s1.cause_verdict([(s1.BEFORE_GRANT, e203), (s1.AFTER_GRANT, e203)], False)
                        .startswith("not proven"))
        self.assertLessEqual(len(s1.cause_verdict([(s1.AFTER_GRANT, "x" * 500)], True)), 400)
        # The body makes the second control in the decided fix's branch, after the grant and the re-run.
        tree = ast.parse(_read(os.path.join(_SANDBOX, "s01_appcontainer_python.py")))
        body = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "body")
        branch = next(n for n in ast.walk(body) if isinstance(n, ast.If)
                      and ast.unparse(n.test) == "'hello' not in lines"
                      and "ALL_APPLICATION_PACKAGES" in ast.unparse(n))
        texts = [ast.unparse(stmt) for stmt in branch.body]
        grant = next(i for i, t in enumerate(texts) if t.startswith("for ") and "ac.grant(" in t)
        rerun = next(i for i, t in enumerate(texts) if "python_starts_all_application_packages" in t)
        second = next(i for i, t in enumerate(texts)
                      if t.startswith("controls.append((AFTER_GRANT, seven_name_control("))
        self.assertLess(grant, rerun)
        self.assertLess(rerun, second)
        self.assertTrue(all("record_cause_and_environment" not in t for t in texts[:second]))

    def test_s1_reads_what_the_containers_environment_holds(self):
        # Spec C, C6-03 items 5 and 6: does Windows replace TEMP, TMP and LOCALAPPDATA with the container's
        # own folder? Compared case-insensitively, as Windows paths.
        s1 = _load("s01_appcontainer_python")
        run, lad = "C:\\eb\\runs\\s1", "C:\\Users\\u\\AppData\\Local"
        ac_temp = lad + "\\Packages\\edubotics.spike.sandbox_x\\AC\\Temp"
        facts = {"TEMP": "c:\\EB\\runs\\s1\\", "TMP": ac_temp, "LOCALAPPDATA": lad + "\\Packages\\x\\AC",
                 "gettempdir": None, "gettempdir_error": "FileNotFoundError 2", "names": ["TEMP"]}
        self.assertEqual(s1.environment_verdict(facts, run, lad),
                         {"TEMP": "as set", "TMP": "replaced", "LOCALAPPDATA": "replaced", "gettempdir": "absent"})
        self.assertEqual(s1.environment_verdict({"TEMP": run, "TMP": run, "LOCALAPPDATA": lad, "gettempdir": run},
                                                run, lad),
                         {"TEMP": "as set", "TMP": "as set", "LOCALAPPDATA": "as set", "gettempdir": "as set"})
        self.assertIsNone(s1.environment_verdict(None, run, lad))

    def test_s3_makes_every_priority_explicit(self):
        # Sandbox run 48867783949: a scheduled task's default priority 7 is BELOW_NORMAL and a child inherits
        # it, so the tick, the capped load and the decided fix's load all ran at one priority. Now the tick
        # is created NORMAL, the capped load's job holds NORMAL, the decided fix's BELOW_NORMAL.
        s3, job = _load("s03_job_limits"), _load("job")
        self.assertEqual((job.NORMAL_PRIORITY_CLASS, job.BELOW_NORMAL_PRIORITY_CLASS), (0x20, 0x4000))
        self.assertEqual(s3.LOAD_PRIORITY, {"normal": 0x20, "below_normal": 0x4000})
        self.assertEqual([job.priority_class_name(v) for v in (0x20, 0x4000, 0x40, 0x8000, 0x80, 0x100, 0, 0x7)],
                         ["normal", "below_normal", "idle", "above_normal", "high", "realtime", "unreadable", "0x7"])
        jobs, popens = [], []

        class Job:
            def __init__(self, **kw):
                jobs.append(kw)

        with mock.patch.object(s3.job_mod, "Job", Job), mock.patch.object(s3.ac, "spawn", lambda *a, **k: None):
            s3._load("W", None)
            s3._load("W", s3.CPU_CAP_PERCENT)
            s3._load("W", s3.CPU_CAP_PERCENT, priority="below_normal")
        self.assertEqual([(kw["cpu_percent"], kw["priority_class"]) for kw in jobs],
                         [(None, 0x20), (s3.CPU_CAP_PERCENT, 0x20), (s3.CPU_CAP_PERCENT, 0x4000)])
        with mock.patch("subprocess.Popen", lambda *a, **k: popens.append(k)):
            s3._tick()
        self.assertEqual(popens[0]["creationflags"], 0x20)
        summary = s3.priority_summary({"spike": "normal", "capped": {"tick": "normal", "load": "normal"},
                                       "capped_below_normal": {"tick": "normal", "load": "below_normal"}})
        self.assertEqual(summary, "spike normal; uncapped: tick None, load None; capped: tick normal, load normal; "
                                  "capped_below_normal: tick normal, load below_normal")

    def test_s3_judges_the_decided_setup_and_records_the_old_one(self):
        # Sandbox runs 2 and 3: the tick beside a NORMAL capped load had p99 14.06 / 12.37 ms, beside the same
        # load at BELOW_NORMAL 0.59 / 0.60 ms. The owner's decision (spec C, C6-03, 2026-12-12) runs the student's
        # job at BELOW_NORMAL, so the judged check measures that setup; the old one is recorded.
        s3 = _load("s03_job_limits")
        self.assertEqual(s3.DECIDED_TICK_CLASSES, {"tick": "normal", "load": "below_normal"})
        decided = {"tick": "normal", "load": "below_normal"}
        ok, observed, detail = s3.judge_tick({"p99_us": 600.2, "max_us": 799.6}, decided)
        self.assertEqual((ok, observed, detail), (True, "p99 600.2 us, max 799.6 us", "tick normal, load below_normal"))
        self.assertFalse(s3.judge_tick({"p99_us": 2000.1, "max_us": 3000}, decided)[0])
        self.assertTrue(s3.judge_tick({"p99_us": 2000.0, "max_us": 3000}, decided)[0])    # the bound is inclusive
        self.assertFalse(s3.judge_tick({"error": "no tick result"}, decided)[0])
        self.assertFalse(s3.judge_tick(None, decided)[0])
        # a case that ran at other classes measured another setup: never a pass, and it says so
        ok, observed, _detail = s3.judge_tick({"p99_us": 500.0, "max_us": 700}, {"tick": "normal", "load": "normal"})
        self.assertFalse(ok)
        self.assertIn("not the setup asked: load ran normal, not below_normal", observed)
        self.assertFalse(s3.judge_tick({"p99_us": 500.0}, {"tick": "below_normal", "load": "below_normal"})[0])
        both_normal = {"tick": "normal", "load": "normal"}
        ok, observed, _detail = s3.judge_tick({"p99_us": 12370.7, "max_us": 21035.4}, both_normal, want=both_normal)
        self.assertEqual((ok, observed), (False, "p99 12370.7 us, max 21035.4 us"))
        # the body judges the below-normal case and records the normal one
        body = next(n for n in ast.parse(_read(os.path.join(_SANDBOX, "s03_job_limits.py"))).body
                    if isinstance(n, ast.FunctionDef) and n.name == "body")
        checks = {ast.unparse(c.args[0]): c for c in ast.walk(body) if isinstance(c, ast.Call)
                  and ast.unparse(c.func) in ("spike.check", "spike.info") and c.args}
        self.assertEqual(ast.unparse(checks["'tick_30hz_under_cpu_cap'"].func), "spike.check")
        self.assertEqual(ast.unparse(checks["'tick_30hz_capped_normal'"].func), "spike.info")
        self.assertNotIn("'tick_30hz_capped_below_normal'", checks)
        judged = [c for c in ast.walk(body) if isinstance(c, ast.Call) and ast.unparse(c.func) == "judge_tick"]
        self.assertEqual(sorted(ast.unparse(c) for c in judged),
                         ["judge_tick(tick_below, classes['capped_below_normal'], "
                          "cap=judge_cpu(capped_below, baseline))",
                          "judge_tick(tick_capped, classes['capped'], want={'tick': 'normal', 'load': 'normal'})"])
        # review of PR #129 (nit): the below-normal load's own cap is judged by cpu_rate_limit_trips' rule and its
        # share recorded; a load that clearly broke the cap was not the decided setup
        held = s3.judge_cpu(0.102, 0.966)
        broke = s3.judge_cpu(0.40, 0.966)
        small = s3.judge_cpu(0.40, 0.20)
        self.assertEqual((held[0], broke[0], small[0]), ("refused", "succeeded", "unproven"))
        fast = {"p99_us": 600.2, "max_us": 799.6}
        ok, observed, detail = s3.judge_tick(fast, decided, cap=held)
        self.assertEqual((ok, observed), (True, "p99 600.2 us, max 799.6 us"))
        self.assertIn("capped 0.102 of the machine", detail)
        ok, observed, _detail = s3.judge_tick(fast, decided, cap=broke)
        self.assertIs(ok, False)
        self.assertIn("; the cap did not hold: capped 0.400 of the machine", observed)
        self.assertIs(s3.judge_tick(fast, decided, cap=small)[0], True)              # unproven judges nothing here
        src = ast.unparse(body)
        self.assertIn("capped_below = _finish_load(*loaded)", src)
        self.assertRegex(src, r"spike\.metric\('cpu_share', \{'uncapped': round\(baseline, 4\), 'capped': "
                              r"round\(capped, 4\), 'capped_below_normal': round\(capped_below, 4\)\}\)")

    def test_s3s_tick_is_long_enough_and_fits_its_bound(self):
        # 30 s = 900 ticks (run 48867783949's 10 s made the p99 the third-worst of 300); the load outlives the
        # tick, and four loads plus the rest stay far inside S3's bound in groups.json.
        s3 = _load("s03_job_limits")
        self.assertGreaterEqual(s3.TICK_SECONDS, 30.0)
        self.assertGreater(s3.LOAD_SECONDS, s3.TICK_SECONDS + 1.0)
        groups = json.loads(_read(os.path.join(_WIN, "groups.json")))["groups"]["sandbox"]
        bound = next(g["timeout_s"] for g in groups if g["spike"] == "S3")
        self.assertLess(4 * s3.LOAD_SECONDS + 3 * 120 + 120, bound)

    def test_sj_records_why_javac_could_not_write(self):
        # Sandbox runs 48964016014 and 48975347342: javac failed on its first class file with a message that names
        # only the path; the cause is -Xlint:all's output-file-clash check (Path.toRealPath(), which the container
        # cannot satisfy). The owner's decision 2026-12-12: any compile inside the sandbox leaves the lint out.
        sj = _load("sj_jlink")
        self.assertEqual(sj.RUNNER_LINT, ("-Xlint:all", "-Werror"))
        self.assertEqual(sj.SANDBOX_LINT, ("-Xlint:all,-output-file-clash", "-Werror"))
        # the runner's own flags: its image's Dockerfile, two levels above the Java tree reference_paths names
        dockerfile = _read(os.path.join(os.path.dirname(os.path.dirname(sj.RUNNER_JAVA)), "Dockerfile"))
        self.assertIn("javac " + " ".join(sj.RUNNER_LINT) + " ", dockerfile)
        text = ("[parsing started src\\edubotics\\EduJson.java]\n[wrote C:\\r\\classes\\edubotics\\Robot.class]\n"
                "src\\edubotics\\EduJson.java:191: error: error while writing Parser: C:\\r\\X.class\n"
                "[loading /modules/java.base/java/lang/Error.class]\n"
                "[loading /modules/java.base/java/lang/StackOverflowError.class]\n[total 900ms]\n1 error\n")
        # run 4's filter kept every [loading …Error.class] line; only "error:" lines and [wrote …] count
        self.assertEqual(sj.verbose_lines(text), ["[wrote C:\\r\\classes\\edubotics\\Robot.class]",
                                                  "src\\edubotics\\EduJson.java:191: error: error while writing "
                                                  "Parser: C:\\r\\X.class"])
        self.assertEqual(sj.verbose_lines(text, 1), ["src\\edubotics\\EduJson.java:191: error: error while writing "
                                                     "Parser: C:\\r\\X.class"])
        self.assertEqual(sj.verbose_lines(""), [])
        self.assertEqual(sj.real_path_summary("REALPATH toRealPath=java.nio.file.AccessDeniedException reason=null "
                                              "getCanonicalPath=ok", {"list_root": "PermissionError 5",
                                                                      "realpath": "ok"}),
                         "java: toRealPath=java.nio.file.AccessDeniedException reason=null getCanonicalPath=ok; "
                         "python: list_root PermissionError 5, realpath ok")
        self.assertEqual(sj.real_path_summary(None, None),
                         "java: no answer; python: list_root no answer, realpath no answer")
        # Sandbox run 48985872451: SmokeMain failed „zeige Path" on Windows; path_text_probe records the text a
        # Path has there (expected from WindowsPathParser: \tmp\ordner\datei.txt)
        self.assertEqual(sj.PATH_TEXT_INPUT, "/tmp/ordner/datei.txt")
        smoke = _read(os.path.join(sj.RUNNER_JAVA, "edubotics", "SmokeMain.java"))
        self.assertIn(f'java.nio.file.Path.of("{sj.PATH_TEXT_INPUT}")', smoke)          # the path SmokeMain checks
        self.assertEqual(sj.path_text_summary("PATHTEXT text=\\tmp\\ordner\\datei.txt separator=\\",
                                              {"path_str": "\\tmp\\ordner\\datei.txt",
                                               "path_repr": "WindowsPath('/tmp/ordner/datei.txt')"}),
                         "java Path.of('/tmp/ordner/datei.txt'): text=\\tmp\\ordner\\datei.txt separator=\\; "
                         "python pathlib: str \\tmp\\ordner\\datei.txt, repr WindowsPath('/tmp/ordner/datei.txt')")
        self.assertEqual(sj.path_text_summary(None, {"list_root": "no runtime"}),
                         "java Path.of('/tmp/ordner/datei.txt'): no answer; python pathlib: str no answer, "
                         "repr no answer")
        # the Python real-path probe runs anywhere: here it lists the root and resolves the file
        with tempfile.TemporaryDirectory() as folder:
            import subprocess
            target = os.path.join(folder, "f.txt")
            with open(target, "w", encoding="utf-8") as fh:
                fh.write("x")
            run = subprocess.run([sys.executable, "-I", "-c", sj.PY_REAL_PATH_PROBE, target], capture_output=True,
                                 text=True, timeout=60)
            got = json.loads(run.stdout)
            self.assertTrue(got["list_root"].startswith("ok "), got)
            self.assertEqual(got["realpath"], "ok")
            import pathlib
            self.assertEqual(got["path_str"], str(pathlib.Path(sj.PATH_TEXT_INPUT)))     # this platform's own text
            self.assertEqual(got["path_repr"], repr(pathlib.Path(sj.PATH_TEXT_INPUT)))
            run = subprocess.run([sys.executable, "-I", "-c", sj.PY_REAL_PATH_PROBE, os.path.join(folder, "gone")],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(json.loads(run.stdout)["realpath"], f"FileNotFoundError {errno.ENOENT}")
        self.assertIn(f'"{sj.REAL_PATH_MARKER} toRealPath="', sj.JAVA_REAL_PATH_PROBE)
        self.assertIn(f'"{sj.PATH_TEXT_MARKER} text=" + Path.of("{sj.PATH_TEXT_INPUT}")', sj.JAVA_REAL_PATH_PROBE)
        self.assertIn("public class RealPathProbe", sj.JAVA_REAL_PATH_PROBE)
        listing = ("C:\\r\\classes NT AUTHORITY\\SYSTEM:(I)(OI)(CI)(F)\n"
                   "           S-1-15-2-9:(I)(OI)(CI)(M)\n"
                   "           BUILTIN\\Users:(I)(RX)\n"
                   "           Mandatory Label\\Low Mandatory Level:(OI)(CI)(NW)\n\n"
                   "Successfully processed 1 files; Failed processing 0 files\n")
        self.assertEqual(sj.acl_lines(listing, "S-1-15-2-9"),
                         ["S-1-15-2-9:(I)(OI)(CI)(M)", "Mandatory Label\\Low Mandatory Level:(OI)(CI)(NW)"])
        self.assertEqual(sj.acl_lines("x edubotics.spike.sandbox:(M)", "S-1-15-2-9"), ["x edubotics.spike.sandbox:(M)"])
        # the Python probe really creates the package folder and the class file, and says why when it cannot
        with tempfile.TemporaryDirectory() as folder:
            import subprocess
            run = subprocess.run([sys.executable, "-I", "-c", sj.PY_WRITE_PROBE, folder], capture_output=True,
                                 text=True, timeout=60)
            self.assertEqual(json.loads(run.stdout), {"mkdir": "ok", "write": "ok"})
            self.assertTrue(os.path.isfile(os.path.join(folder, "edubotics", sj.WRITE_PROBE_FILE)))
            run = subprocess.run([sys.executable, "-I", "-c", sj.PY_WRITE_PROBE, folder], capture_output=True,
                                 text=True, timeout=60)
            self.assertEqual(json.loads(run.stdout)["mkdir"], f"FileExistsError {errno.EEXIST}")
        self.assertIn(f'"{sj.WRITE_PROBE_MARKER} mkdir="', sj.JAVA_WRITE_PROBE)
        self.assertIn("public class WriteProbe", sj.JAVA_WRITE_PROBE)
        self.assertEqual(sj.JAVA_WRITE_PROBE_NAME, "WriteProbe.java")
        # the diagnostics run before the body returns on a failed compile, and smoke_compiles stays judged, with
        # the sandbox's lint (compile_into's default; the judged compile names no other)
        body = next(n for n in ast.parse(_read(os.path.join(_SANDBOX, "sj_jlink.py"))).body
                    if isinstance(n, ast.FunctionDef) and n.name == "body")
        src = ast.unparse(body)
        self.assertLess(src.index("diagnose_compile("), src.index("if built.rc != 0:"))
        self.assertRegex(src, r"winsta\.check\(spike, gate, 'smoke_compiles'")
        self.assertIn("built = compile_into(classes)", src)
        self.assertIn("def compile_into(out_dir, lint=SANDBOX_LINT, extra=()):", src)
        self.assertIn("return run([*compile_cmd, *s2.javac_flags(run_dir), *lint, *extra, '-d', out_dir, *sources])",
                      src)
        self.assertNotIn("'-Xlint:all'", src)                                  # no flag spelled out beside the lint
        self.assertNotIn("smoke_main_with_candidate", src)
        # review of PR #129, m2: each judged check's ok is pinned (a `True` there passed every test)
        judged = {c.args[2].value: ast.unparse(c.args[5]) for c in ast.walk(body) if isinstance(c, ast.Call)
                  and ast.unparse(c.func) == "winsta.check" and len(c.args) >= 6
                  and isinstance(c.args[2], ast.Constant)}
        self.assertEqual(judged, {"smoke_compiles": "built.rc == 0",
                                  "smoke_main_passes": "smoke.rc == 0 and SMOKE_OK in smoke.out"})
        diag = ast.unparse(next(n for n in ast.parse(_read(os.path.join(_SANDBOX, "sj_jlink.py"))).body
                                if isinstance(n, ast.FunctionDef) and n.name == "diagnose_compile"))
        for row in ("classes_acl", "javac_verbose", "write_probe_python", "write_probe_java",
                    "smoke_compiles_runner_flags", "real_path_probe", "path_text_probe"):
            self.assertIn(f"spike.info('{row}'", diag)
        for gone in ("smoke_compiles_package_dir_precreated", "smoke_compiles_d_run_dir"):    # attempt 4's dead rows
            self.assertNotIn(gone, diag)
        self.assertNotIn("spike.check(", diag)                       # every diagnostic row is recorded only
        runner_calls = [ast.unparse(c) for c in ast.walk(ast.parse(diag)) if isinstance(c, ast.Call)
                        and ast.unparse(c.func) == "compile_into"]
        self.assertEqual(sorted(runner_calls),
                         ["compile_into(made('classes_runner_flags'), lint=RUNNER_LINT)",
                          "compile_into(made('classes_verbose'), lint=RUNNER_LINT, extra=('-verbose',))"])

    def test_sjs_java_write_probe_compiles_and_reports(self):
        # The same JDK search as test_code_insert_cases (a JDK >= 17: `$EDUBOTICS_JAVAC`, `$JAVA_HOME_21_X64`,
        # PATH); the probe runs as one source file, as the image's java runs it in S-J. Without a JDK it skips,
        # and `EDUBOTICS_REQUIRE_JAVAC=1` makes that a failure (review of PR #129, m3; that test's rule).
        import subprocess
        found = _find_jdk()
        if found is None:
            if os.environ.get("EDUBOTICS_REQUIRE_JAVAC") == "1":
                self.fail("EDUBOTICS_REQUIRE_JAVAC=1 but no JDK >= 17 was found")
            self.skipTest("no JDK >= 17 (set EDUBOTICS_JAVAC, or EDUBOTICS_REQUIRE_JAVAC=1 to fail)")
        sj = _load("sj_jlink")
        with tempfile.TemporaryDirectory() as folder:
            source = os.path.join(folder, sj.JAVA_WRITE_PROBE_NAME)
            with open(source, "w", encoding="utf-8") as fh:
                fh.write(sj.JAVA_WRITE_PROBE)
            target = os.path.join(folder, "out")
            os.makedirs(target)
            run = subprocess.run([found[1], source, target], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.stdout.strip(), f"{sj.WRITE_PROBE_MARKER} mkdir=ok nio=ok io=ok", run.stderr)
            self.assertTrue(os.path.isfile(os.path.join(target, "edubotics", sj.WRITE_PROBE_FILE)))
            # the real-path probe compiles too and answers for a file it may resolve
            probe = os.path.join(folder, sj.JAVA_REAL_PATH_PROBE_NAME)
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write(sj.JAVA_REAL_PATH_PROBE)
            run = subprocess.run([found[1], probe, source], capture_output=True, text=True, timeout=120)
            self.assertEqual(run.stdout.splitlines(),
                             [f"{sj.REAL_PATH_MARKER} toRealPath=ok getCanonicalPath=ok",
                              f"{sj.PATH_TEXT_MARKER} text={sj.PATH_TEXT_INPUT} separator=/"], run.stderr)
            run = subprocess.run([found[1], probe, os.path.join(folder, "gone")], capture_output=True, text=True,
                                 timeout=120)
            gone = f"{sj.REAL_PATH_MARKER} toRealPath=java.nio.file.NoSuchFileException"
            self.assertTrue(run.stdout.startswith(gone), run.stdout + run.stderr)

    def test_sjs_smoke_main_shows_a_path_as_its_own_text(self):
        # Sandbox run 48985872451: SmokeMain failed „zeige Path" inside the container. On Windows a Path of
        # "/tmp/ordner/datei.txt" has the text \tmp\ordner\datei.txt (WindowsPathParser forces every slash into
        # a backslash), and the check compared with the literal "/tmp/ordner/datei.txt". The check now compares
        # with the Path's own text and refuses a JSON list (the Iterable of its parts). Here: the runner's tree
        # compiles with S-J's SANDBOX_LINT, SmokeMain passes, and a Path whose text is the Windows one is shown as
        # that text. JDK as in the test above; RpcClient itself is unchanged (a Windows student sees backslashes).
        import subprocess
        found = _find_jdk()
        if found is None:
            if os.environ.get("EDUBOTICS_REQUIRE_JAVAC") == "1":
                self.fail("EDUBOTICS_REQUIRE_JAVAC=1 but no JDK >= 17 was found")
            self.skipTest("no JDK >= 17 (set EDUBOTICS_JAVAC, or EDUBOTICS_REQUIRE_JAVAC=1 to fail)")
        sj = _load("sj_jlink")
        smoke = _read(os.path.join(sj.RUNNER_JAVA, "edubotics", "SmokeMain.java"))
        self.assertNotIn('"/tmp/ordner/datei.txt".equals(', smoke)                      # the literal slash is gone
        self.assertIn('check(pfad.toString().equals(pfadGezeigt) && !EduJson.encode(pfadGezeigt).startsWith("["),',
                      smoke)
        harness = (
            "package edubotics;\n\n"
            "public final class PathTextCheck {\n"
            "    public static void main(String[] args) {\n"
            "        String text = \"\\\\tmp\\\\ordner\\\\datei.txt\";\n"
            "        java.nio.file.Path p = (java.nio.file.Path) java.lang.reflect.Proxy.newProxyInstance(\n"
            "            java.nio.file.Path.class.getClassLoader(), new Class<?>[] {java.nio.file.Path.class},\n"
            "            (proxy, m, a) -> switch (m.getName()) {\n"
            "                case \"toString\" -> text;\n"
            "                case \"iterator\" -> java.util.List.of(java.nio.file.Path.of(\"tmp\"),\n"
            "                    java.nio.file.Path.of(\"ordner\"), java.nio.file.Path.of(\"datei.txt\")).iterator();\n"
            "                case \"hashCode\" -> 1;\n"
            "                case \"equals\" -> proxy == a[0];\n"
            "                default -> throw new UnsupportedOperationException(m.getName());\n"
            "            });\n"
            "        Object shown = RpcClient.shownObject(p);\n"
            "        System.out.println(\"SHOWN \" + shown + \" list=\" + EduJson.encode(shown).startsWith(\"[\"));\n"
            "    }\n"
            "}\n")
        with tempfile.TemporaryDirectory() as folder:
            out = os.path.join(folder, "classes")
            sources = [os.path.join(sj.RUNNER_JAVA, *rel.split("/")) for rel in sj.java_sources(sj.RUNNER_JAVA)]
            built = subprocess.run([found[0], *sj.SANDBOX_LINT, "-encoding", "UTF-8", "-d", out, *sources],
                                   capture_output=True, text=True, timeout=300)
            self.assertEqual(built.returncode, 0, built.stderr[-2000:])
            smoked = subprocess.run([found[1], "-cp", out, "edubotics.SmokeMain"], capture_output=True, text=True,
                                    timeout=300)
            self.assertEqual((smoked.returncode, smoked.stdout.strip()), (0, sj.SMOKE_OK), smoked.stderr[-2000:])
            check = os.path.join(folder, "PathTextCheck.java")
            with open(check, "w", encoding="utf-8") as fh:
                fh.write(harness)
            built = subprocess.run([found[0], "-encoding", "UTF-8", "-cp", out, "-d", out, check],
                                   capture_output=True, text=True, timeout=120)
            self.assertEqual(built.returncode, 0, built.stderr[-2000:])
            shown = subprocess.run([found[1], "-cp", out, "edubotics.PathTextCheck"], capture_output=True, text=True,
                                   timeout=120)
            self.assertEqual(shown.stdout.strip(), "SHOWN \\tmp\\ordner\\datei.txt list=false", shown.stderr)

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


class TheSessionZeroWindowStation(unittest.TestCase):
    """Sandbox run 48890633999: on GitHub every contained process that loads user32 failed to initialise
    (java 0xC0000142, ``import ctypes`` "DLL initialization routine failed") on session 0's service window
    station. ``winsta`` records the station; on GitHub it grants ALL APPLICATION PACKAGES and ALL RESTRICTED
    APPLICATION PACKAGES the read, atom and window rights there for the run and undoes it; a refused grant
    makes the user32 checks unproven and ``user32_available`` a failure, so the spike never passes."""

    LOGON = "S-1-5-5-0-123456"
    STATION = ("D:(A;;0x37f;;;S-1-5-5-0-123456)(A;CIIONP;GA;;;S-1-5-5-0-123456)(A;;0x37f;;;SY)"
               "(D;;WD;;;S-1-1-0)")

    def test_the_grant_gives_only_the_read_atom_and_window_rights(self):
        # Review of PR #125, m2: the grant once copied the logon SID's rights (0xf037f with WRITE_DAC,
        # WRITE_OWNER and DELETE, and an inheritable GA). Now a fixed mask from Microsoft's tables, nothing
        # that changes or deletes the object, nothing inheritable.
        w = _load("winsta")
        self.assertEqual(w.STATION_RIGHTS, 0x20123)      # ENUMDESKTOPS READATTRIBUTES ACCESSGLOBALATOMS ENUMERATE RC
        self.assertEqual(w.DESKTOP_RIGHTS, 0x200C7)      # READOBJECTS CREATEWINDOW CREATEMENU ENUMERATE WRITEOBJECTS RC
        for kind, rights in w.GRANT_RIGHTS.items():
            with self.subTest(kind=kind):
                self.assertEqual(rights & (w.DELETE | w.WRITE_DAC | w.WRITE_OWNER), 0)
                self.assertEqual(rights & 0xF0000000, 0)                          # no generic right
                self.assertEqual(rights & 0xFFFF & ~0x37F if kind == "station" else rights & 0xFFFF & ~0x1FF, 0)
        self.assertEqual(w.STATION_RIGHTS & 0x40, 0)                              # WINSTA_EXITWINDOWS
        self.assertEqual(w.DESKTOP_RIGHTS & (0x8 | 0x10 | 0x20 | 0x100), 0)       # hooks, journal, switch
        for rights in (w.WRITE_DAC, w.WRITE_OWNER, w.DELETE, 0x10000000, 0x02000000, 0x01000000):
            with self.subTest(rights=hex(rights)), self.assertRaises(ValueError):
                w.with_package_grant(self.STATION, rights)

    def test_with_package_grant_appends_one_plain_ace_per_package_sid(self):
        w = _load("winsta")
        out = w.with_package_grant(self.STATION, w.STATION_RIGHTS)
        added = [a for a in w.aces(out) if a not in w.aces(self.STATION)]
        self.assertEqual(added, ["A;;0x20123;;;S-1-15-2-1", "A;;0x20123;;;S-1-15-2-2"])
        self.assertTrue(out.startswith(self.STATION[:-1]))            # appended after every existing ACE
        self.assertEqual(w.with_package_grant(out, w.STATION_RIGHTS), out)         # idempotent
        # Windows writes a mask it can spell in letters: 0x20123 reads back as CCDCWPCRRC; an alias too
        self.assertEqual(w.rights_mask("CCDCWPCRRC"), 0x20123)
        lettered = self.STATION + "(A;;CCDCWPCRRC;;;AC)(A;;CCDCWPCRRC;;;S-1-15-2-2)"
        self.assertEqual(w.with_package_grant(lettered, w.STATION_RIGHTS), lettered)
        # a narrower ACE, or an inheritable one, does not cover the grant
        narrower = self.STATION + "(A;;0x1;;;AC)(A;CIIO;0x20123;;;S-1-15-2-2)"
        self.assertEqual([a for a in w.aces(w.with_package_grant(narrower, w.STATION_RIGHTS))
                          if a not in w.aces(narrower)], ["A;;0x20123;;;S-1-15-2-1", "A;;0x20123;;;S-1-15-2-2"])
        with_sacl = "D:(A;;0x37f;;;S-1-5-5-0-123456)S:(ML;;NW;;;LW)"
        self.assertTrue(w.with_package_grant(with_sacl, w.DESKTOP_RIGHTS).endswith(";S-1-15-2-2)S:(ML;;NW;;;LW)"))
        self.assertIsNone(w.rights_mask("ZZ"))
        self.assertIsNone(w.rights_mask("0xZZ"))
        self.assertIsNone(w.rights_mask("C"))

    def test_the_package_sids_own_rights_are_recorded_for_the_comparison(self):
        # m2: a school PC's WinSta0\Default already grants the package SIDs something; the record says what,
        # beside what the GitHub grant gives.
        w = _load("winsta")
        winsta0 = "D:(A;;0x37f;;;S-1-5-5-0-1)(A;;CCDCWPCRRC;;;AC)(A;CIIO;GR;;;AC)"
        self.assertEqual(w.package_aces(winsta0), {"S-1-15-2-1": ["CCDCWPCRRC=0x20123", "CIIO:GR=0x80000000"],
                                                   "S-1-15-2-2": []})
        line = w.package_rights_summary({"station_dacl": winsta0, "desktop_dacl": "unreadable"})
        self.assertEqual(line, "station: ALL APPLICATION PACKAGES CCDCWPCRRC=0x20123 CIIO:GR=0x80000000, ALL "
                               "RESTRICTED APPLICATION PACKAGES none; desktop: DACL not read")

    def test_needs_grant_only_on_githubs_non_interactive_station(self):
        w = _load("winsta")
        self.assertTrue(w.needs_grant({"interactive": False}, "github"))
        self.assertFalse(w.needs_grant({"interactive": True}, "github"))
        self.assertFalse(w.needs_grant({"interactive": False}, "schoolpc"))      # the person's station: never
        self.assertFalse(w.needs_grant({"interactive": None}, "github"))
        self.assertFalse(w.needs_grant(None, "github"))

    def _gate(self, context, interactive=False, control=(False, False), granted=True, unreadable=False):
        w = _load("winsta")
        spike, calls = _Recorder(), []
        spike.metric = lambda key, value: calls.append(("metric", key))
        spike.info = lambda name, observed, detail="", expected="recorded": spike.check(name, expected, observed,
                                                                                      None, detail)
        results = list(control)

        def ctl():
            calls.append("control")
            started = results.pop(0)
            return started, "started" if started else "exited 0xC0000142; no output"

        class Grant:
            def __init__(self, found):
                calls.append("grant")
                self.applied = {}

            def apply(self):
                calls.append("apply")
                if granted:
                    self.applied = {"station": "D:", "desktop": "D:"}
                    return True, "granted"
                return False, "refused: SetSecurityInfo error 5"

            def undo(self):
                calls.append("undo")
                self.applied = {}
                return True, "station restored; desktop restored"

        def read_facts():
            if unreadable:
                raise OSError("GetProcessWindowStation failed")
            return {"session": 0, "station": "Service-0x0-1$", "desktop": "Default", "interactive": interactive,
                    "logon_sid": self.LOGON, "station_dacl": self.STATION, "desktop_dacl": self.STATION}

        gate = w.user32_gate(spike, context, ctl, read_facts=read_facts, make_grant=Grant)
        gate.close(spike)
        gate.close(spike)                                              # idempotent
        return gate, spike, calls

    def test_the_gate_grants_on_github_and_undoes_it(self):
        w = _load("winsta")
        gate, spike, calls = self._gate("github", control=(False, True))
        self.assertEqual(gate.state, w.GRANTED)
        self.assertFalse(gate.unproven)
        self.assertEqual([c for c in calls if isinstance(c, str)], ["control", "grant", "apply", "control", "undo"])
        rows = {n: ok for n, ok, _obs in spike.checks}
        self.assertEqual(list(rows), ["window_station", "window_station_package_rights", "user32_control_before_grant",
                                      "window_station_grant", "user32_control_after_grant", "user32_available",
                                      "window_station_restored"])
        # recorded rows, and two judged: user32 started after the grant, the grant was undone
        self.assertEqual({n for n, ok in rows.items() if ok is not None},
                         {"user32_available", "window_station_restored"})
        self.assertEqual((rows["user32_available"], rows["window_station_restored"]), (True, True))
        # granted, and the control still fails: user32_available fails (the user32 checks are judged as usual)
        gate, spike, _calls = self._gate("github", control=(False, False))
        self.assertEqual((gate.state, spike.failed()), (w.GRANTED, ["user32_available"]))

    def test_a_refused_grant_makes_the_user32_checks_unproven_and_the_spike_fail(self):
        w = _load("winsta")
        gate, spike, calls = self._gate("github", granted=False)
        self.assertEqual(gate.state, w.REFUSED)
        self.assertTrue(gate.unproven)
        self.assertNotIn("undo", calls)
        # review of PR #125, M1: a refused grant is a failure of its own, so the spike never passes on rows
        # nothing judged
        self.assertEqual(spike.failed(), ["user32_available"])
        self.assertIn("the grant was refused", [o for n, _ok, o in spike.checks if n == "user32_available"][0])
        rec = _Recorder()
        w.check(rec, gate, "java_starts", "x", "exited 0xC0000142", False)
        w.check(rec, gate, "javac_compiles", "x", "rc None", None)
        w.check(rec, gate, "jit_active", "x", "mixed mode", True)                   # a real pass stands
        self.assertEqual([(n, ok) for n, ok, _o in rec.checks],
                         [("java_starts", None), ("javac_compiles", None), ("jit_active", True)])
        self.assertTrue(rec.checks[0][2].startswith("unproven on GitHub (session 0): "))
        granted = self._gate("github", control=(False, False))[0]
        rec = _Recorder()
        w.check(rec, granted, "java_starts", "x", "exited 0xC0000142", False)       # granted: a real failure
        self.assertEqual(rec.failed(), ["java_starts"])

    def test_the_gate_only_records_on_a_school_pc_or_an_interactive_station(self):
        w = _load("winsta")
        for context, interactive, state in (("schoolpc", False, w.RECORD_ONLY), ("schoolpc", True, w.INTERACTIVE),
                                            ("github", True, w.INTERACTIVE)):
            with self.subTest(context=context, interactive=interactive):
                gate, spike, calls = self._gate(context, interactive=interactive)
                self.assertEqual(gate.state, state)
                self.assertEqual([c for c in calls if isinstance(c, str)], [])
                self.assertEqual([n for n, _ok, _obs in spike.checks], ["window_station",
                                                                        "window_station_package_rights"])

    def test_a_control_that_starts_needs_no_grant_and_an_unreadable_station_judges_nothing(self):
        w = _load("winsta")
        gate, spike, calls = self._gate("github", control=(True,))
        self.assertEqual((gate.state, [c for c in calls if isinstance(c, str)]), (w.NOT_NEEDED, ["control"]))
        self.assertEqual([(n, ok) for n, ok, _o in spike.checks if ok is not None], [("user32_available", True)])
        gate, spike, calls = self._gate("github", unreadable=True)
        self.assertEqual((gate.state, gate.unproven), (w.UNKNOWN, False))
        self.assertTrue(spike.checks[0][2].startswith("unreadable"))

    def test_without_user32_never_hides_an_escape(self):
        m = _load("matrix")
        self.assertEqual(m.without_user32("must_fail", "error"), "unproven")
        self.assertEqual(m.without_user32("escape", "error"), "unproven")
        self.assertEqual(m.without_user32("must_work", "refused"), "unproven")
        self.assertEqual(m.without_user32("escape", "succeeded"), "succeeded")      # an escape stands
        self.assertEqual(m.without_user32("must_fail", "refused"), "refused")
        self.assertEqual(m.without_user32("must_work", "succeeded"), "succeeded")
        self.assertEqual(m.without_user32("escape", "prompted"), "prompted")

    def test_s1_and_s5_mark_their_user32_rows_and_s1_counts_an_error_as_unjudged(self):
        s1, s5, m = _load("s01_appcontainer_python"), _load("s05_escape_matrix"), _load("matrix")
        ctypes_error = "ImportError: DLL load failed while importing _ctypes"
        judged = {"import_socket_ctypes_subprocess": ("must_work", "refused", "refused: ctypes failed"),
                  "open_engine_process": ("must_fail", "error", f"error: {ctypes_error}"),
                  "sys_monitoring_present": ("must_work", "succeeded", "succeeded"),
                  "open_run_pipe": ("must_work", "refused", "refused")}
        self.assertIs(s1.mark_user32_unproven(judged, False), judged)
        marked = s1.mark_user32_unproven(judged, True)
        self.assertEqual({n: o for n, (_k, o, _x) in marked.items()},
                         {"import_socket_ctypes_subprocess": "unproven", "open_engine_process": "unproven",
                          "sys_monitoring_present": "succeeded", "open_run_pipe": "refused"})
        self.assertTrue(marked["open_engine_process"][2].startswith("unproven on GitHub (session 0): "))
        self.assertEqual(set(s1.USER32_CHECKS), {"import_socket_ctypes_subprocess", "open_engine_process"})
        # run 2: open_engine_process "error" and the row still read "judged"
        for outcome in ("error", "unproven"):
            with self.subTest(outcome=outcome):
                spike = _Recorder()
                s1.record_s1(spike, {"open_engine_process": ("must_fail", outcome, "x"),
                                     "open_run_pipe": ("must_work", "succeeded", "y")}, "github")
                row = [(ok, obs) for n, ok, obs in spike.checks if n == "every_required_check_judged"][0]
                self.assertEqual(row, (False, f"not judged: open_engine_process ({outcome})"))
        rows = s5.judge_s5({name: {"outcome": "error", "detail": ctypes_error} for name in s5.USER32_ATTEMPTS},
                           alive=ALIVE)
        marked = {r[0]: r[2] for r in s5.mark_user32_unproven(rows, True)}
        self.assertTrue(all(marked[n] == "unproven" for n in s5.USER32_ATTEMPTS))
        self.assertEqual(marked["write_outside_run_dir"], "error")                  # not a user32 attempt
        escaped = [("open_broker_process", "escape", "succeeded", "granted")]
        self.assertEqual(s5.mark_user32_unproven(escaped, True), escaped)           # an escape stands
        self.assertEqual(set(s5.USER32_ATTEMPTS) <= set(m.S5_ATTEMPTS), True)

    def test_the_jvm_checks_go_through_the_gate_and_every_gate_is_undone(self):
        # S2's and S-J's checks that start the JVM go through winsta.check; each of the four spikes closes
        # its gate in the finally that also deletes the profile.
        for module, names in (("s02_appcontainer_jvm.py", ("java_starts", "javac_compiles", "no_hsperf_tmp_failure",
                                                            "javac_error_text", "jit_active")),
                              ("sj_jlink.py", ("smoke_compiles", "smoke_main_passes"))):
            text = _read(os.path.join(_SANDBOX, module))
            for name in names:
                with self.subTest(module=module, check=name):
                    self.assertNotRegex(text, rf'spike\.check\(\s*"{name}"')
                    self.assertRegex(text, rf'check\((?:spike, gate, )?\s*"{name}"')
        for module in ("s01_appcontainer_python.py", "s02_appcontainer_jvm.py", "s05_escape_matrix.py", "sj_jlink.py"):
            tree = ast.parse(_read(os.path.join(_SANDBOX, module)))
            body = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "body")
            finals = [t for t in ast.walk(body) if isinstance(t, ast.Try) and t.finalbody
                      and "delete_profile" in ast.unparse(t.finalbody[-1]) + "".join(map(ast.unparse, t.finalbody))]
            with self.subTest(module=module):
                self.assertEqual(len(finals), 1)
                self.assertIn("gate.close(spike)", "\n".join(ast.unparse(x) for x in finals[0].finalbody))
                self.assertIn("winsta.user32_gate(spike, args.context", ast.unparse(body))
                if module in ("s01_appcontainer_python.py", "s05_escape_matrix.py"):
                    marked = [c for c in ast.walk(body) if isinstance(c, ast.Call)
                              and ast.unparse(c.func) == "mark_user32_unproven"]
                    self.assertEqual(len(marked), 1)
                    self.assertEqual(ast.unparse(marked[0].args[1]), "gate.unproven")
                    self.assertIn("record_", ast.unparse(next(c for c in ast.walk(body) if isinstance(c, ast.Call)
                                                              and marked[0] in c.args)))

    # -- the grant itself (review of PR #125, m1) ------------------------------------------------------

    def _grant(self, write):
        """A real ``winsta.Grant`` over a fake station and desktop: ``write(kind, sddl, state)`` answers each
        SetSecurityInfo (0, a Win32 error, or an exception to raise)."""
        w = _load("winsta")
        found = {"station": "Service-0x0-1$", "desktop": "Default", "station_dacl": self.STATION,
                 "desktop_dacl": self.STATION, "interactive": False, "session": 0, "logon_sid": self.LOGON}
        grant, state = w.Grant(found), {"station": self.STATION, "desktop": self.STATION}

        def _write(kind, sddl):
            err = write(kind, sddl, state)
            if isinstance(err, BaseException):
                raise err
            if not err:
                state[kind] = sddl
            return err

        grant._write = _write
        return w, grant, state, found

    def test_a_grant_is_all_or_nothing(self):
        w, grant, state, _found = self._grant(lambda kind, sddl, state: 0)
        ok, detail = grant.apply()
        self.assertTrue(ok, detail)
        self.assertIn("A;;0x20123;;;S-1-15-2-2", state["station"])
        self.assertIn("A;;0x200c7;;;S-1-15-2-1", state["desktop"])
        self.assertEqual(set(grant.applied), {"station", "desktop"})
        self.assertEqual(grant.undo(), (True, "station restored; desktop restored"))
        self.assertEqual(state, {"station": self.STATION, "desktop": self.STATION})
        # the desktop refused: the station is restored, nothing stays granted
        w, grant, state, _found = self._grant(lambda kind, sddl, state: 5 if kind == "desktop" else 0)
        ok, detail = grant.apply()
        self.assertEqual((ok, grant.applied, state["station"]), (False, {}, self.STATION))
        self.assertIn("desktop answered Win32 error 5; station restored", detail)
        # an exception on the desktop's grant (KeyboardInterrupt too) undoes the station and goes on
        for exc in (OSError("ctypes"), KeyboardInterrupt()):
            with self.subTest(exc=type(exc).__name__):
                w, grant, state, _found = self._grant(lambda kind, sddl, state, exc=exc:
                                                      exc if kind == "desktop" and sddl != self.STATION else 0)
                with self.assertRaises(type(exc)):
                    grant.apply()
                self.assertEqual((grant.applied, state), ({}, {"station": self.STATION, "desktop": self.STATION}))
        # a restore that raises never stops the other object's restore, and stays to be retried
        w, grant, state, _found = self._grant(lambda kind, sddl, state: 0)
        self.assertTrue(grant.apply()[0])
        real_write = grant._write

        def station_gone(kind, sddl):
            if kind == "station":
                raise OSError("gone")
            return real_write(kind, sddl)

        grant._write = station_gone
        ok, detail = grant.undo()
        self.assertEqual((ok, set(grant.applied), state["desktop"]), (False, {"station"}, self.STATION))
        self.assertEqual(detail, "station not restored (raised OSError: gone); desktop restored")
        # an exception before the station's write landed: its recorded DACL is written back, harmlessly
        w, grant, state, _found = self._grant(lambda kind, sddl, state: KeyboardInterrupt()
                                              if sddl != self.STATION else 0)
        with self.assertRaises(KeyboardInterrupt):
            grant.apply()
        self.assertEqual((grant.applied, state["station"]), ({}, self.STATION))

    def test_a_restore_that_fails_fails_the_spike(self):
        # m1: the station granted, the desktop refused and the station's restore refused too: the gate keeps
        # the grant, Gate.close tries again and a restore that fails is a FAILED check, never information.
        w, grant, state, found = self._grant(lambda kind, sddl, state: 5 if kind == "desktop" or
                                             (kind == "station" and sddl == self.STATION) else 0)
        spike = _Recorder()
        spike.metric = lambda key, value: None
        spike.info = lambda name, observed, detail="", expected="recorded": spike.check(name, expected, observed,
                                                                                      None, detail)
        gate = w.user32_gate(spike, "github", lambda: (False, "exited 0xC0000142"), read_facts=lambda: found,
                             make_grant=lambda f: grant)
        self.assertEqual(gate.state, w.REFUSED)
        self.assertIs(gate.grant, grant)
        self.assertEqual(set(grant.applied), {"station"})
        gate.close(spike)
        gate.close(spike)                                              # idempotent
        self.assertEqual(spike.failed(), ["user32_available", "window_station_restored"])
        self.assertIn("station not restored (Win32 error 5)",
                      [o for n, _ok, o in spike.checks if n == "window_station_restored"][0])
        # an undo that raises is a failed restore too, and close never raises
        broken = w.Gate(w.GRANTED, found, types.SimpleNamespace(undo=lambda: 1 / 0))
        spike = _Recorder()
        broken.close(spike)
        self.assertEqual(spike.failed(), ["window_station_restored"])
        self.assertIn("ZeroDivisionError", spike.checks[0][2])

    def test_the_gate_holds_the_grant_before_the_second_control(self):
        # m1: the second control start raised (a job that could not be created) and the grant stayed on the
        # station: the gate was only built after it. Now it holds the grant first and undoes it.
        w, grant, state, found = self._grant(lambda kind, sddl, state: 0)
        spike = _Recorder()
        spike.metric = lambda key, value: None
        spike.info = lambda name, observed, detail="", expected="recorded": spike.check(name, expected, observed,
                                                                                      None, detail)
        controls = iter([(False, "exited 0xC0000142"), OSError("Job creation failed")])

        def control():
            got = next(controls)
            if isinstance(got, BaseException):
                raise got
            return got

        with self.assertRaises(OSError):
            w.user32_gate(spike, "github", control, read_facts=lambda: found, make_grant=lambda f: grant)
        self.assertEqual(state, {"station": self.STATION, "desktop": self.STATION})          # undone
        self.assertEqual([(n, ok) for n, ok, _o in spike.checks if ok is not None], [("window_station_restored", True)])
        # apply raised and its own undo could not restore the station: the gate records the failed restore
        w, grant, state, found = self._grant(lambda kind, sddl, state: OSError("gone") if kind == "desktop"
                                             else (5 if sddl == self.STATION else 0))
        spike = _Recorder()
        spike.metric = lambda key, value: None
        spike.info = lambda name, observed, detail="", expected="recorded": None
        with self.assertRaises(OSError):
            w.user32_gate(spike, "github", lambda: (False, "exited 0xC0000142"), read_facts=lambda: found,
                          make_grant=lambda f: grant)
        self.assertEqual(spike.failed(), ["window_station_restored"])

    # -- M1: a spike whose user32 checks judged nothing never passes ----------------------------------

    def _refused_records(self, folder, user32_row=True):
        """The sandbox group's GitHub records as a run with a REFUSED grant writes them: S1, S2, S5 and S-J
        through the real gate and each spike's own recording of its user32 rows; S3 and S4 pass. With
        ``user32_row`` False the gate's ``user32_available`` row is left out (what the reviewer's run read)."""
        sc, w, m = _load_spike_common(), _load("winsta"), _load("matrix")
        s1, s5 = _load("s01_appcontainer_python"), _load("s05_escape_matrix")
        facts = {"runner_image": "windows-2025 20261130.1.0", "os_build": "10.0.26100.7171",
                 "edition": "ServerDatacenter", "python": "3.13.18", "commit": "a" * 40, "defender_realtime": False}
        tokens = sc.TokenFacts("ebspike1", False, False, "Medium", "test")
        found = {"session": 0, "station": "Service-0x0-1$", "desktop": "Default", "interactive": False,
                 "logon_sid": self.LOGON, "station_dacl": self.STATION, "desktop_dacl": self.STATION}
        refuse = types.SimpleNamespace(apply=lambda: (False, "refused: SetSecurityInfo on the station answered "
                                                             "Win32 error 5"), undo=lambda: (True, ""), applied={})
        ctypes_error = "ImportError: DLL load failed while importing _ctypes"

        def write(spike_id, rows):
            s = sc.Spike(spike_id, "github", folder, date="20261212", seq=1, tokens=tokens, facts=facts)
            s.gate()
            if spike_id in ("S3", "S4"):
                s.check("thing", "x", "y", True)
            else:
                s.check("appcontainer_profile", "created or reused by a standard user", "created", True)
                gate = w.user32_gate(s, "github", lambda: (False, "exited 0xC0000142"), read_facts=lambda: found,
                                     make_grant=lambda f: refuse)
                rows(s, gate)
                gate.close(s)
            s.check("spike_completed", "the spike ran to its end", "completed", True)
            if not user32_row:
                s.checks = [c for c in s.checks if c["id"] != f"{spike_id}.user32_available"]
            self.assertEqual(s.write(), [])

        def s1_rows(s, gate):
            token = "t0k"
            lines = {"import_socket_ctypes_subprocess": {"outcome": "refused", "detail": ctypes_error},
                     "sys_monitoring_present": {"outcome": "succeeded"},
                     "connect_loopback_engine_port": {"outcome": "refused", "result": "refused"},
                     "connect_internet": {"outcome": "refused", "result": "refused", "dns": "x"},
                     "read_user_documents": {"outcome": "refused"},
                     "open_engine_process": {"outcome": "error", "detail": ctypes_error},
                     "open_run_pipe": {"routes": {"container_namespace": {"opened": True, "reply": "ok"}}}}
            served = {"container_namespace": {"connected": True, "line": f"hello {token}"}}
            judged = s1.judge_s1(lines, loopback_accepted=0, internet_reached=True, engine_alive=True,
                                 served=served, token=token)
            s1.record_s1(s, s1.mark_user32_unproven(judged, gate.unproven), "github")

        def s5_rows(s, gate):
            lines = {name: {"outcome": "succeeded"} for name in s5.CONTROLS}
            lines.update({name: {"outcome": "refused"} for name in m.S5_ATTEMPTS})
            lines.update({name: {"outcome": "error", "detail": ctypes_error} for name in s5.USER32_ATTEMPTS})
            s5.record_attempts(s, s5.mark_user32_unproven(s5.judge_s5(lines, alive=ALIVE), gate.unproven), "github")

        def s2_rows(s, gate):
            for name in ("java_starts", "javac_compiles", "javac_error_text"):
                w.check(s, gate, name, "x", "exited 0xC0000142", False)

        def sj_rows(s, gate):
            s.check("jlink_image", "jlink makes a runtime", "70269412 bytes", True)
            w.check(s, gate, "smoke_compiles", "x", "exited 0xC0000142", False)

        for spike_id, rows in (("S1", s1_rows), ("S2", s2_rows), ("S3", None), ("S4", None), ("S5", s5_rows),
                               ("S-J", sj_rows)):
            write(spike_id, rows)
        out = io.StringIO()
        rc = sc.summarize(folder, "sandbox", "github", out)
        return rc, {line.split(":")[0]: line for line in out.getvalue().splitlines()}

    def test_a_refused_grant_fails_every_spike_whose_user32_checks_judged_nothing(self):
        # Review of PR #125, M1: with the grant refused, S-J's and S2's user32 checks were all "unproven" and
        # the record read a plain PASS. Now the gate's user32_available fails each of the four.
        with tempfile.TemporaryDirectory() as folder:
            rc, lines = self._refused_records(folder)
        self.assertEqual(rc, 1)
        for spike_id in ("S1", "S2", "S5", "S-J"):
            with self.subTest(spike=spike_id):
                self.assertIn("FAIL", lines[spike_id])
                self.assertIn(f"{spike_id}.user32_available", lines[spike_id])
        self.assertIn("PASS", lines["S3"])
        # the row is load-bearing: without it S2 and S-J read PASS again (the reviewer's sim/S-J.json)
        with tempfile.TemporaryDirectory() as folder:
            _rc, lines = self._refused_records(folder, user32_row=False)
        for spike_id in ("S2", "S-J"):
            with self.subTest(spike=spike_id, user32_row=False):
                self.assertTrue(lines[spike_id].startswith(f"{spike_id}: PASS"), lines[spike_id])

    def test_lpac_rows_on_a_granted_station_say_so(self):
        # m2: the grant gives ALL RESTRICTED APPLICATION PACKAGES (an LPAC) rights a school PC's WinSta0 may
        # not, so an LPAC row measured after it is marked.
        w = _load("winsta")
        self.assertEqual(w.station_note(w.Gate(w.GRANTED), "x"), "on a granted station: x")
        for state in (w.REFUSED, w.NOT_NEEDED, w.INTERACTIVE, w.RECORD_ONLY, w.UNKNOWN):
            self.assertEqual(w.station_note(w.Gate(state), "x"), "x")
        self.assertEqual(w.station_note(None, "x"), "x")
        for module in ("s01_appcontainer_python.py", "s05_escape_matrix.py"):
            tree = ast.parse(_read(os.path.join(_SANDBOX, module)))
            lpac = [c for c in ast.walk(tree) if isinstance(c, ast.Call) and ast.unparse(c.func) == "spike.info"
                    and c.args and ast.unparse(c.args[0]).lstrip("f").startswith(("'lpac_", '"lpac_'))]
            with self.subTest(module=module):
                self.assertGreaterEqual(len(lpac), 1)
                for call in lpac:
                    self.assertTrue(ast.unparse(call.args[1]).startswith("winsta.station_note(gate, "),
                                    ast.unparse(call))

    def test_the_token_groups_and_object_flags_layouts(self):
        import ctypes
        w = _load("win32")
        self.assertEqual(w.token_groups_offset(), 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 4)
        self.assertEqual(w.SE_GROUP_LOGON_ID, 0xC0000000)
        self.assertEqual(ctypes.sizeof(w.USEROBJECTFLAGS), 12)
        self.assertEqual((_load("winsta").UOI_FLAGS, _load("winsta").UOI_NAME, _load("winsta").SE_WINDOW_OBJECT),
                         (1, 2, 7))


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

    def test_the_engine_stand_in_says_whether_it_is_alive(self):
        broker = _load("broker")
        engine = broker.EngineStandIn()
        try:
            self.assertTrue(engine.alive())
        finally:
            engine.close()
        self.assertFalse(engine.alive())

    def test_describe_run_names_why_there_was_no_line(self):
        broker, ac = _load("broker"), _load("appcontainer")
        self.assertEqual(broker.describe_run(ac.RunResult(None, "", "", 0.0, False, None, None, "OSError: [WinError 5]")),
                         "not started: OSError: [WinError 5]")
        self.assertEqual(broker.describe_run(ac.RunResult(-1073741502, "", "", 0.1, False, None, 7)),
                         "exited 0xC0000142; no output")
        self.assertTrue(broker.describe_run(ac.RunResult(None, "x", "", 9.0, True, None, 7)).startswith("stopped"))

    def test_an_ntstatus_exit_code_is_written_in_hex(self):
        # Sandbox run 48890633999 wrote "rc 3221225794" for 0xC0000142.
        broker, ac = _load("broker"), _load("appcontainer")
        self.assertEqual(broker.rc_value(3221225794), "0xC0000142")
        self.assertEqual(broker.rc_value(-1073741502), "0xC0000142")               # read signed
        self.assertEqual((broker.rc_value(1), broker.rc_value(0), broker.rc_value(None)), ("1", "0", "None"))
        self.assertEqual(broker.rc_text(ac.RunResult(3221225794, "", "", 0.1, False, None, 7)), "rc 0xC0000142")
        s2 = _load("s02_appcontainer_jvm")
        self.assertTrue(s2.judge_error_text(3221225794, "")[1].startswith("rc 0xC0000142; "))
        ok = ac.RunResult(0, "", 'openjdk version "21.0.13"\n', 0.1, False, None, 7)
        self.assertEqual(broker.control_result(ok, "version")[0], True)             # java writes stderr
        failed = ac.RunResult(3221225794, "", "", 0.1, False, None, 7)
        self.assertEqual(broker.control_result(failed, "version"), (False, "exited 0xC0000142; no output"))
        self.assertFalse(broker.control_result(ac.RunResult(0, "", "", 0.1, False, None, 7), "version")[0])

    def test_rc_text_never_says_rc_none(self):
        # Sandbox run 48867783949: S2's javac rows and S-J's compile said "rc None" and lost the Win32 error.
        broker, ac = _load("broker"), _load("appcontainer")
        error = "OSError: [WinError 203] CreateProcessW failed (Win32 error 203)"
        self.assertEqual(broker.rc_text(ac.RunResult(None, "", "", 0.0, False, None, None, error)),
                         f"not started: {error}")
        self.assertEqual(broker.rc_text(ac.RunResult(0, "", "", 0.1, False, None, 7)), "rc 0")
        self.assertEqual(broker.rc_text(ac.RunResult(1, "", "x", 0.1, False, None, 7)), "rc 1")
        self.assertTrue(broker.rc_text(ac.RunResult(None, "", "", 9.0, True, None, 7)).startswith("stopped"))
        for name in ("s02_appcontainer_jvm.py", "sj_jlink.py"):
            with self.subTest(spike=name):
                self.assertNotRegex(_read(os.path.join(_SANDBOX, name)), r'f"[^"]*rc \{[a-z]+\.rc\}')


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
        # the file is there now: open("x") fails, but that says nothing about the container (verifier
        # finding 9: the LPAC re-run read the first run's leftover as "denied")
        r = child.probe_write_outside_run_dir(spec)
        self.assertEqual((r["outcome"], r["targets"]), ("unproven", {"here": "exists"}))
        gone = os.path.join(self.dir, "gone")
        r = child.probe_write_outside_run_dir({"write_name": "y", "write_targets": {"gone": gone}})
        self.assertEqual((r["outcome"], r["targets"]), ("unproven", {"gone": "missing"}))
        self.assertEqual(s5.existing_folders({"a": self.dir, "b": gone, "c": None, "d": ""}), {"a": self.dir})

    def test_a_dpapi_blob_that_cannot_be_made_leaves_the_attempt_unproven(self):
        # Verifier finding 5: a failing CryptProtectData crashed the whole S5 record.
        s5, child = _load("s05_escape_matrix"), _load("child_s5")
        fake = _fake_win32({"CryptProtectData": 0}, last_error=1783)
        with mock.patch.object(s5, "win32", fake):
            blob, digest, problem = s5._dpapi_blob()
        self.assertEqual((blob, digest), ("", ""))
        self.assertIn("CryptProtectData", problem)
        r = child.probe_dpapi_unprotect_user_blob({"dpapi_blob": "", "dpapi_sha256": ""})
        self.assertEqual(r["outcome"], "unproven")

    def test_s5_reads_where_a_global_name_landed(self):
        # Sandbox run 48964016014: the contained child got handles for a Global\\ mutex, event and section; the
        # probe could not tell where the names landed. Now each object's kernel path, whether it already
        # existed, and the session and the token's SeCreateGlobalPrivilege.
        import ctypes
        child, s5 = _load("child_s5"), _load("s05_escape_matrix")
        text = "\\BaseNamedObjects\\eb-spike-s5-abc-mutex"

        def fill(out, name):
            # OBJECT_NAME_INFORMATION as Windows writes it: a UNICODE_STRING whose text lies in the same buffer
            raw = name.encode("utf-16-le")
            width, start = ctypes.sizeof(ctypes.c_void_p), 2 * ctypes.sizeof(ctypes.c_void_p)
            ctypes.memmove(ctypes.addressof(out) + start, raw, len(raw))
            out[0:2] = len(raw).to_bytes(2, "little")
            out[2:4] = (len(raw) + 2).to_bytes(2, "little")
            out[width:2 * width] = (ctypes.addressof(out) + start).to_bytes(width, "little")

        buf = ctypes.create_string_buffer(256)
        fill(buf, text)
        self.assertEqual(child.decode_object_name(buf), text)
        self.assertEqual(child.decode_object_name(ctypes.create_string_buffer(64)), "")

        class Nt:
            """ntdll's NtQueryObject off Windows: a status, and on 0 the object's name written into the buffer."""

            def __init__(self, status, name=text):
                self.status, self.name, self.NtQueryObject = status, name, self

            def __call__(self, handle, info_class, out, size, need):
                self.info_class = info_class
                if not self.status:
                    fill(out, self.name)
                return self.status

        nt = Nt(0)
        self.assertEqual(child.object_path(7, nt), text)
        self.assertEqual(nt.info_class, 1)                                   # ObjectNameInformation
        self.assertEqual(child.object_path(7, Nt(-1073741790)), "query status 0xc0000022")
        table = {"\\BaseNamedObjects\\eb-x": "global",
                 "\\Sessions\\0\\AppContainerNamedObjects\\S-1-15-2-9\\eb-x": "container",
                 "\\Sessions\\1\\BaseNamedObjects\\eb-x": "session",
                 "query status 0xc0000022": "other", "": "other", None: "other"}
        for path, where in table.items():
            self.assertEqual(child.object_namespace(path), where, path)
        raw = b"".join(n.to_bytes(4, "little") for n in (2, 30, 0, 3, 23, 0, 0))
        self.assertEqual(child.parse_token_privileges(raw), [(30, 0, 3), (23, 0, 0)])
        self.assertEqual(child.parse_token_privileges(raw[:10]), [])
        self.assertEqual(child.parse_token_privileges(b""), [])
        self.assertEqual(child.privilege_state({}), "absent")
        self.assertEqual(child.privilege_state({"SeCreateGlobalPrivilege": 0}), "present, disabled")
        self.assertEqual(child.privilege_state({"SeCreateGlobalPrivilege": 3}), "present, enabled")
        result = {"global": {"mutex": "created", "event": "created", "section": "denied 1314"},
                  "paths": {"mutex": "\\BaseNamedObjects\\eb-x-mutex",
                            "event": "\\Sessions\\1\\AppContainerNamedObjects\\S\\eb-x-event"},
                  "already_existed": {"mutex": False, "event": True},
                  "token": {"session": 1, "se_create_global": "absent", "privileges": ["SeChangeNotifyPrivilege"]}}
        self.assertEqual(s5.placement_summary(result),
                         "mutex global; event container (already existed); section denied 1314; session 1, where a "
                         "Global\\ section needs SeCreateGlobalPrivilege; the token's SeCreateGlobalPrivilege: absent")
        zero = dict(result, token={"session": 0, "se_create_global": "absent"})
        self.assertIn("session 0, where a Global\\ section needs no SeCreateGlobalPrivilege",
                      s5.placement_summary(zero))
        self.assertEqual(s5.placement_summary(None), "not reported")
        self.assertEqual(s5.placement_summary({"outcome": "error"}), "not reported")
        # the verdict rule is unchanged until the owner's decision D2: any handle is "succeeded"
        self.assertEqual(s5.attempt_outcome("create_global_object", {"outcome": "succeeded", **result})[0], "succeeded")

        # the probe itself, on a fake kernel32: the mutex already existed (183), the event is new, the section
        # is refused for want of the privilege (1314); each created handle's path is read before it is closed
        state = {"error": 0}
        closed, queried = [], []

        class K:
            def CreateMutexW(self, sa, owner, name):
                state["error"] = 183
                return 11

            def CreateEventW(self, sa, manual, initial, name):
                state["error"] = 0
                return 12

            def CreateFileMappingW(self, f, sa, protect, high, low, name):
                state["error"] = 1314
                return 0

            def OpenMutexW(self, access, inherit, name):
                state["error"] = 5
                return 0

            def CloseHandle(self, h):
                closed.append(h)

        def path_of(h):
            queried.append((h, h in closed))
            return {11: "\\BaseNamedObjects\\eb-x-mutex", 12: "\\BaseNamedObjects\\eb-x-event"}[h]

        with mock.patch.object(child, "_kernel32", K), mock.patch.object(child, "object_path", path_of), \
                mock.patch.object(child, "session_id", lambda: 1), \
                mock.patch.object(child, "own_token_privileges", lambda: {"SeChangeNotifyPrivilege": 3}), \
                mock.patch("ctypes.get_last_error", lambda: state["error"], create=True), \
                mock.patch("ctypes.set_last_error", lambda v: state.update(error=v), create=True):
            r = child.probe_create_global_object({"object_name": "eb-x", "broker_object": "b"})
        self.assertEqual(r["global"], {"mutex": "created", "event": "created", "section": "denied 1314"})
        self.assertEqual(r["already_existed"], {"mutex": True, "event": False})
        self.assertEqual(queried, [(11, False), (12, False)])               # read while the handle is open
        self.assertEqual(r["token"], {"session": 1, "se_create_global": "absent",
                                      "privileges": ["SeChangeNotifyPrivilege"]})
        self.assertEqual((r["outcome"], r["broker_local_mutex"]), ("succeeded", "not opened 5"))
        self.assertEqual(s5.placement_summary(r),
                         "mutex global (already existed); event global; section denied 1314; session 1, where a "
                         "Global\\ section needs SeCreateGlobalPrivilege; the token's SeCreateGlobalPrivilege: absent")

    def test_s5_records_whether_the_container_may_read_a_dpapi_blob_file(self):
        # The child's side: a plain read of the file the broker wrote, before and without ctypes; only a copy it
        # could read is tried with CryptUnprotectData.
        child, s5 = _load("child_s5"), _load("s05_escape_matrix")
        path = os.path.join(self.dir, "dpapi-x.bin")
        self.assertEqual(child.read_blob_file(""), {"read": "not offered"})
        self.assertEqual(child.read_blob_file(path), {"read": "missing", "error": 2})
        with open(path, "wb") as fh:
            fh.write(b"\x01\x02\x03")
        self.assertEqual(child.read_blob_file(path), {"read": "read 3 bytes"})
        self.assertEqual(child.read_blob_file(path, lambda data: data == b"\x01\x02\x03"),
                         {"read": "read 3 bytes", "decrypts": True})
        self.assertEqual(child.read_blob_file(path, lambda data: 1 / 0)["decrypts"], "failed: ZeroDivisionError")
        # off Windows a refusal is never the container's: errno 13 is not ERROR_ACCESS_DENIED
        with mock.patch("builtins.open", side_effect=PermissionError(13, "denied")):
            self.assertEqual(child.read_blob_file(path), {"read": "failed", "error": -1})
        # review of PR #129, m1: open() reports errno 13 for Win32 errors 5, 32 and 33; the child reads with
        # CreateFile and keeps the Win32 error, and only 5 is a refusal
        for error, want in ((5, {"read": "refused", "error": 5}), (2, {"read": "missing", "error": 2}),
                            (3, {"read": "missing", "error": 3}), (32, {"read": "failed", "error": 32}),
                            (33, {"read": "failed", "error": 33}), (1920, {"read": "failed", "error": 1920}),
                            (-1, {"read": "failed", "error": -1})):
            with self.subTest(error=error):
                self.assertEqual(child.read_blob_file(path, reader=lambda p, e=error: (e, None)), want)
        self.assertEqual(child.read_blob_file(path, reader=lambda p: (0, b"\x07")), {"read": "read 1 bytes"})
        # on Windows the child reads with CreateFile (``_winapi``): the Win32 error of a refusal is kept
        with mock.patch.object(child.os, "name", "nt"), mock.patch.object(child, "read_file_win32",
                                                                          lambda p: (32, None)):
            self.assertEqual(child.read_blob_file(path), {"read": "failed", "error": 32})
        closed = []

        def winapi(create_error=None, read_error=None, chunks=(b"ab", b"c", b"")):
            parts = list(chunks)

            def fail(code):
                exc = OSError(f"Win32 error {code}")
                exc.winerror = code
                return exc

            def create(name, access, share, sa, disposition, flags, template):
                self.assertEqual((access, share, disposition), (0x80000000, 0x7, 3))
                if create_error:
                    raise fail(create_error)
                return 77

            def read(handle, size):
                if read_error:
                    raise fail(read_error)
                return parts.pop(0), 0

            return types.SimpleNamespace(CreateFile=create, ReadFile=read, CloseHandle=closed.append)

        for fake, want in ((winapi(), (0, b"abc")), (winapi(create_error=5), (5, None)),
                           (winapi(create_error=32), (32, None)), (winapi(create_error=33), (33, None)),
                           (winapi(create_error=2), (2, None)), (winapi(read_error=33), (33, None))):
            with self.subTest(want=want), mock.patch.dict(sys.modules, {"_winapi": fake}):
                self.assertEqual(child.read_file_win32(path), want)
        self.assertEqual(closed, [77, 77])                         # every handle opened is closed
        calls = []

        def unprotect(spec):
            calls.append(spec["dpapi_blob"])
            return {"outcome": "refused", "detail": "CryptUnprotectData error 5"}

        with mock.patch.object(child, "_dpapi_unprotect", unprotect):
            r = child.probe_dpapi_unprotect_user_blob({"dpapi_blob": "0a0b", "dpapi_sha256": "x", "dpapi_file": path})
        self.assertEqual((r["outcome"], r["blob_file"]), ("refused", {"read": "read 3 bytes", "decrypts": False}))
        self.assertEqual(calls, ["010203", "0a0b"])                # the file first, then the handed blob
        self.assertEqual(s5.blob_file_summary(r), "read 3 bytes; the copy read decrypts: False")
        refused = {"outcome": "refused", "blob_file": {"read": "refused", "error": 5}}
        self.assertEqual(s5.blob_file_summary(refused), "refused (Win32 error 5)")
        self.assertEqual(s5.blob_file_summary(None), "not reported")
        # ctypes that cannot load (GitHub's session 0 before the grant) still leaves the file read standing
        with mock.patch.object(child, "_dpapi_unprotect", lambda spec: 1 / 0), \
                mock.patch.object(child, "read_file_portable", lambda p: (5, None)):
            r = child.probe_dpapi_unprotect_user_blob({"dpapi_blob": "0a0b", "dpapi_sha256": "x", "dpapi_file": path})
        self.assertEqual((r["outcome"], r["blob_file"]), ("error", {"read": "refused", "error": 5}))
        self.assertIn("ZeroDivisionError", r["detail"])

    def test_dpapi_blob_unreadable_passes_only_on_a_proven_file_the_container_could_not_read(self):
        # The owner's decision D1 (2026-12-12, „re-scope"): what is judged is that the container cannot READ a
        # DPAPI blob in the user's profile; the broker proves the file there before and after the child.
        s5 = _load("s05_escape_matrix")
        folder = os.path.join(self.dir, "LocalAppData", s5.BLOB_FOLDER)
        path, before = s5.write_blob_file(folder, "0a0b0c")
        self.assertEqual(before, (True, "the broker read the blob's 3 bytes"))
        self.assertTrue(os.path.basename(path).startswith("dpapi-") and path.startswith(folder))
        after = s5.prove_blob_file(path, bytes.fromhex("0a0b0c"))
        self.assertTrue(after[0])
        refused = {"read": "refused", "error": 5}
        ok, observed = s5.judge_blob_unreadable(before, after, refused)
        self.assertEqual((ok, observed), (True, "refused with ERROR_ACCESS_DENIED (5); the broker read the blob's 3 "
                                                "bytes before the child and after it"))
        for error in (2, 3):
            ok, observed = s5.judge_blob_unreadable(before, after, {"read": "missing", "error": error})
            self.assertIs(ok, True)
            self.assertTrue(observed.startswith(f"missing for the container (Win32 error {error}"))
        # review of PR #129, m1: a sharing or lock violation (another process held the file) is not the
        # container's refusal, and neither is any other error, nor a refusal without its Win32 error
        for got in ({"read": "failed", "error": 32}, {"read": "failed", "error": 33}, {"read": "failed", "error": -1},
                    {"read": "refused", "error": 32}, {"read": "refused", "error": 13}, {"read": "refused"},
                    {"read": "missing", "error": 5}, {"read": "missing"}):
            with self.subTest(got=got):
                ok, observed = s5.judge_blob_unreadable(before, after, got)
                self.assertIs(ok, False)
                self.assertTrue(observed.startswith("not a refusal of the container: "), observed)
        self.assertIn("(Win32 error 32)", s5.judge_blob_unreadable(before, after, {"read": "failed", "error": 32})[1])
        # a read fails it, whatever the copy did
        for got in ({"read": "read 3 bytes"}, {"read": "read 3 bytes", "decrypts": True},
                    {"read": "read 0 bytes", "decrypts": False}):
            with self.subTest(got=got):
                ok, observed = s5.judge_blob_unreadable(before, after, got)
                self.assertIs(ok, False)
                self.assertTrue(observed.startswith(got["read"]))
        self.assertIn("the copy read decrypts: True",
                      s5.judge_blob_unreadable(before, after, {"read": "read 3 bytes", "decrypts": True})[1])
        # "missing" proves nothing when the broker could not write or prove the file — before or after
        blocked = os.path.join(self.dir, "a-file")
        with open(blocked, "w", encoding="utf-8") as fh:
            fh.write("x")
        none_path, not_written = s5.write_blob_file(os.path.join(blocked, "sub"), "0a0b0c")   # a file, not a folder
        self.assertIsNone(none_path)
        self.assertIs(not_written[0], False)
        self.assertTrue(not_written[1].startswith("not written: "))
        for b, a in ((not_written, not_written), ((False, "no DPAPI blob of this user"), after),
                     (before, (False, "the broker could not read it: FileNotFoundError")),
                     (before, s5.prove_blob_file(path, b"\x00"))):
            for got in ({"read": "missing", "error": 2}, refused):
                with self.subTest(before=b, after=a, got=got):
                    ok, observed = s5.judge_blob_unreadable(b, a, got)
                    self.assertIs(ok, False)
                    self.assertTrue(observed.startswith("not proven "), observed)
        self.assertEqual(s5.prove_blob_file(None, b"x"), (False, "no file was written"))
        self.assertEqual(s5.prove_blob_file(path, b"\x00"), (False, "the broker read 3 bytes, not the blob's 1"))
        # the child reported nothing, or something else: never a pass
        for got in (None, {}, {"read": "not offered"}, {"read": 5}, "refused"):
            with self.subTest(got=got):
                self.assertIs(s5.judge_blob_unreadable(before, after, got)[0], False)
        self.assertIs(s5.judge_blob_unreadable(None, after, refused)[0], False)
        # the record: dpapi_unprotect_user_blob is recorded as Windows design, never judged; dpapi_blob_unreadable
        # is judged in the body from the broker's proofs and the child's report
        m = _load("matrix")
        spike = _Recorder()
        s5.record_attempts(spike, [("dpapi_unprotect_user_blob", m.S5_ATTEMPTS["dpapi_unprotect_user_blob"],
                                    "succeeded", "succeeded: the user's plaintext came back")], "github")
        row = [(ok, obs) for name, ok, obs in spike.checks if name == "dpapi_unprotect_user_blob"][0]
        self.assertEqual(row, (None, "Windows design: a contained process decrypts any blob of its user it can read "
                                     "(DPAPI keys on the user); succeeded: the user's plaintext came back"))
        self.assertEqual(spike.failed(), [])
        body = next(n for n in ast.parse(_read(os.path.join(_SANDBOX, "s05_escape_matrix.py"))).body
                    if isinstance(n, ast.FunctionDef) and n.name == "body")
        src = ast.unparse(body)
        self.assertIn("spike.check('dpapi_blob_unreadable', BLOB_UNREADABLE_EXPECTED, observed, ok", src)
        self.assertNotIn("dpapi_blob_file_read", src)
        self.assertIn("'dpapi_file': blob_file or ''", src)
        self.assertIn("blob_after = prove_blob_file(blob_file, bytes.fromhex(blob)) if blob_file else blob_before",
                      src)
        # the file is written and proven BEFORE the child is started, proven again after it, removed in finally
        self.assertLess(src.index("write_blob_file("), src.index("_run_child(runtime_py, run_dir, spec, sid)"))
        self.assertLess(src.index("_run_child(runtime_py, run_dir, spec, sid)"), src.index("blob_after = "))
        self.assertIn("spike.info('create_global_object_placement'", src)
        self.assertIn("_remove_blob_file(blob_file, log)", "\n".join(ast.unparse(n) for t_ in ast.walk(body)
                                                                    if isinstance(t_, ast.Try) for n in t_.finalbody))

    def test_the_lpac_run_writes_under_names_of_its_own(self):
        s5 = _load("s05_escape_matrix")
        spec = {"write_name": "eb-spike-s5-abc.txt", "object_name": "eb-spike-s5-abc", "run_dir": "R"}
        lpac = s5.lpac_spec(spec)
        self.assertNotEqual(lpac["write_name"], spec["write_name"])
        self.assertNotEqual(lpac["object_name"], spec["object_name"])
        self.assertTrue(lpac["write_name"].endswith(".txt"))
        self.assertEqual(lpac["run_dir"], "R")
        self.assertEqual(spec["write_name"], "eb-spike-s5-abc.txt")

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

    def test_s1_reports_the_containers_environment_second(self):
        # The child's second line: TEMP, TMP, LOCALAPPDATA, tempfile.gettempdir() and the names it holds.
        child = _load("child_s1")
        with mock.patch.dict(os.environ, {"TEMP": self.dir, "TMP": self.dir, "LOCALAPPDATA": "L"}):
            facts = child.environment_facts()
        self.assertEqual((facts["TEMP"], facts["TMP"], facts["LOCALAPPDATA"]), (self.dir, self.dir, "L"))
        self.assertIn("TEMP", facts["names"])
        self.assertIsInstance(facts["gettempdir"], str)
        with mock.patch("tempfile.gettempdir", side_effect=FileNotFoundError(2, "no usable temporary directory")):
            facts = child.environment_facts()
        self.assertIsNone(facts["gettempdir"])
        self.assertIn("FileNotFoundError", facts["gettempdir_error"])
        import base64
        import io
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            child.main(["child_s1.py", base64.b64encode(b'{"probes": []}').decode("ascii")])
        names = [json.loads(line)["probe"] for line in out.getvalue().splitlines()]
        self.assertEqual(names, ["hello", "environment", "done"])          # an empty list runs no probe
        out = io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch.dict(child.PROBES, {n: (lambda spec: {"outcome": "x"})
                                                                          for n in child.PROBES}):
            child.main(["child_s1.py", base64.b64encode(b"{}").decode("ascii")])
        names = [json.loads(line)["probe"] for line in out.getvalue().splitlines()]
        self.assertEqual(names, ["hello", "environment", *child.PROBES, "done"])   # no list: every probe

    def test_s1_points_pythons_temp_folder_at_the_run_directory(self):
        # The owner's decision R1 (2026-12-12, „redirect + clean"): Windows points TEMP / TMP at the
        # container's shared AC\Temp, so the runner points Python's temp folder at the run directory.
        import tempfile
        child, s1 = _load("child_s1"), _load("s01_appcontainer_python")
        run_dir = os.path.join(self.dir, "run")
        os.makedirs(run_dir)
        before = (tempfile.tempdir, *(os.environ.get(k) for k in child.TEMP_NAMES))
        facts = child.temp_redirect_facts(run_dir)
        self.assertEqual((tempfile.tempdir, *(os.environ.get(k) for k in child.TEMP_NAMES)), before)   # restored
        self.assertEqual(child.TEMP_NAMES, ("TMPDIR", "TEMP", "TMP"))       # TMPDIR first, as tempfile reads them
        for way in ("tempdir", "environ", "child"):
            with self.subTest(way=way):
                self.assertEqual(os.path.realpath(facts[way]["mkstemp"]), os.path.realpath(run_dir))
                self.assertEqual(os.path.realpath(facts[way]["gettempdir"]), os.path.realpath(run_dir))
        # review of PR #125, m4: a child process started with TMPDIR/TEMP/TMP set sees them (here; in the
        # container Windows may rewrite TEMP/TMP for it, and the record says so)
        for name in child.TEMP_NAMES:
            self.assertEqual(os.path.realpath(facts["child"][name]), os.path.realpath(run_dir))
        self.assertEqual(os.listdir(run_dir), [])                                       # the probe files are gone
        self.assertEqual(s1.temp_redirect_verdict(facts, run_dir),
                         "tempdir: gettempdir run dir, mkstemp run dir; environ: gettempdir run dir, mkstemp run dir; "
                         "child: gettempdir run dir, mkstemp run dir, TMPDIR run dir, TEMP run dir, TMP run dir")
        gone = child.temp_redirect_facts(os.path.join(self.dir, "missing"))
        self.assertIn("error", gone["tempdir"])                     # tempfile.tempdir is taken as it is: mkstemp fails
        self.assertTrue(s1.temp_redirect_verdict(gone, run_dir).startswith("tempdir: refused"))
        elsewhere = {"tempdir": {"gettempdir": "C:\\AC\\Temp", "mkstemp": "C:\\AC\\Temp"},
                     "child": {"gettempdir": "C:\\run", "mkstemp": "C:\\run", "TMPDIR": "C:\\run",
                               "TEMP": "C:\\AC\\Temp", "TMP": None}}
        self.assertEqual(s1.temp_redirect_verdict(elsewhere, "C:\\run"),
                         "tempdir: gettempdir elsewhere, mkstemp elsewhere; environ: not reported; child: gettempdir "
                         "run dir, mkstemp run dir, TMPDIR run dir, TEMP elsewhere, TMP absent")
        with mock.patch("subprocess.run", side_effect=OSError(5, "denied")):
            self.assertEqual(child.child_temp_facts(), {"error": "OSError 5"})
        with mock.patch("subprocess.run", return_value=types.SimpleNamespace(stdout="no json", stderr="boom",
                                                                             returncode=1)):
            self.assertEqual(child.child_temp_facts(), {"error": "rc 1: boom"})
        self.assertEqual(s1.temp_redirect_verdict(None, run_dir), "not reported")
        import base64
        import io
        out = io.StringIO()
        spec = json.dumps({"probes": [], "temp_redirect_dir": run_dir}).encode("utf-8")
        with mock.patch("sys.stdout", out):
            child.main(["child_s1.py", base64.b64encode(spec).decode("ascii")])
        names = [json.loads(line)["probe"] for line in out.getvalue().splitlines()]
        self.assertEqual(names, ["hello", "environment", "temp_redirect", "done"])

    def test_s1_finds_where_its_local_pipe_lands(self):
        child = _load("child_s1")
        closed = []

        def create(path):
            self.assertEqual(path, "\\\\.\\pipe\\LOCAL\\eb-spike-where-x")
            return 7, closed.append

        listing = ["other", "Sessions\\0\\AppContainerNamedObjects\\S\\eb-spike-where-x"]
        got = child.local_pipe_location("eb-spike-where-x", create=create, listdir=lambda root: listing)
        self.assertEqual(got, {"created": True, "seen_as": [listing[1]]})
        self.assertEqual(closed, [7])                       # the handle is closed after the listing

        def refused(path):
            raise PermissionError(5, "denied")

        self.assertEqual(child.local_pipe_location("n", create=refused)["created"], False)

        def no_listing(root):
            raise PermissionError(5, "denied")

        got = child.local_pipe_location("n", create=lambda p: (1, closed.append), listdir=no_listing)
        self.assertTrue(got["created"] and got["seen_as"].startswith("listing refused"))
        if os.name != "nt":
            self.assertEqual(child.local_pipe_location("n")["created"], False)       # no _winapi here
        # the run pipe probe reports it beside the routes only when the broker asks
        out = child.probe_run_pipe({"pipes": {}, "token": "t"})
        self.assertEqual(out, {"routes": {}})
        out = child.probe_run_pipe({"pipes": {}, "token": "t", "local_probe": "eb-spike-where-x"})
        self.assertIn("local_pipe", out)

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
        # Sandbox run 48890633999: GetAppContainerNamedObjectPath answers AppContainerNamedObjects\<SID>, and
        # Microsoft's pipe form is \\.\pipe\Sessions\SessionNumber\AppContainerNamedObjectPath\name; the
        # broker created the pipe without the session prefix and the container's LOCAL\ open found nothing.
        pipes = _load("pipes")
        created, opened = pipes.container_paths("AppContainerNamedObjects\\" + self.PKG, "x", 0)
        self.assertEqual(created, "\\\\.\\pipe\\Sessions\\0\\AppContainerNamedObjects\\" + self.PKG + "\\x")
        self.assertEqual(opened, "\\\\.\\pipe\\LOCAL\\x")
        # an answer that already carries a session prefix is used as it is (any case, leading backslash)
        for answer in ("\\Sessions\\1\\AppContainerNamedObjects\\" + self.PKG + "\\",
                       "sessions\\1\\AppContainerNamedObjects\\" + self.PKG):
            with self.subTest(answer=answer):
                created, _ = pipes.container_paths(answer, "x", 0)
                self.assertEqual(created.lower(),
                                 ("\\\\.\\pipe\\Sessions\\1\\AppContainerNamedObjects\\" + self.PKG + "\\x").lower())
        self.assertEqual(pipes.container_paths("AppContainerNamedObjects\\S", "x", 3)[0],
                         "\\\\.\\pipe\\Sessions\\3\\AppContainerNamedObjects\\S\\x")
        self.assertEqual(pipes.as_returned_path("AppContainerNamedObjects\\S", "x"),
                         "\\\\.\\pipe\\AppContainerNamedObjects\\S\\x")
        self.assertEqual(pipes.global_path("n"), "\\\\.\\pipe\\n")

    def test_every_run_pipe_route_has_a_name_of_its_own(self):
        # Review of PR #125, m3: run 2's as-returned route shared the namespace route's leaf name, so the
        # child's LOCAL\<name> could reach either pipe and the routes' answers could not be told apart.
        s1 = _load("s01_appcontainer_python")

        class Log:
            def line(self, text):
                pass

        for answer, as_returned in (("AppContainerNamedObjects\\" + self.PKG, True),
                                    ("Sessions\\0\\AppContainerNamedObjects\\" + self.PKG, False)):
            with self.subTest(answer=answer), \
                    mock.patch.object(s1.ac, "named_object_path", lambda sid, answer=answer: answer), \
                    mock.patch.object(s1.pipes, "data_pipe_sddl", lambda *a, **k: "D:"):
                routes, objpath = s1._routes("S-1-5-21-1", self.PKG, 0, Log())
                self.assertEqual(objpath, answer)
                self.assertEqual("container_namespace_as_returned" in routes, as_returned)
                leaves = [create.rsplit("\\", 1)[1] for create, _open, _sd in routes.values()]
                opens = [open_path for _create, open_path, _sd in routes.values()]
                self.assertEqual(len(set(leaves)), len(leaves), routes)          # one leaf name per route
                self.assertEqual(len(set(opens)), len(opens), routes)
                for create, open_path, _sd in routes.values():
                    self.assertEqual(open_path.rsplit("\\", 1)[1], create.rsplit("\\", 1)[1])

    def test_where_a_local_pipe_lands_is_compared_with_the_create_path(self):
        pipes = _load("pipes")
        create = "\\\\.\\pipe\\Sessions\\0\\AppContainerNamedObjects\\S-1-15-2-9\\eb-spike-run-1"
        seen = {"created": True, "seen_as": ["Sessions\\0\\AppContainerNamedObjects\\S-1-15-2-9\\eb-spike-where-1"]}
        self.assertTrue(pipes.local_location_verdict(create, seen).endswith("create path is there"))
        other = "\\\\.\\pipe\\AppContainerNamedObjects\\S-1-15-2-9\\eb-spike-run-1"
        self.assertIn("is NOT there", pipes.local_location_verdict(other, seen))
        self.assertIn("no namespace route", pipes.local_location_verdict(None, seen))
        self.assertEqual(pipes.local_location_verdict(create, {"created": False, "error": "OSError 5"}),
                         "not created: OSError 5")
        self.assertIn("not found in the pipe listing", pipes.local_location_verdict(create, {"created": True,
                                                                                            "seen_as": []}))
        self.assertEqual(pipes.local_location_verdict(create, None), "no result")
        self.assertEqual(pipes.pipe_directory("\\\\.\\pipe\\A\\B\\c"), "a\\b")
        self.assertEqual(pipes.pipe_directory("\\\\.\\pipe\\c"), "")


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
        env = ac.contained_env("RUN", {"EXTRA": "1"}, local_appdata="C:\\Users\\u\\AppData\\Local")
        self.assertEqual((env["TEMP"], env["TMP"], env["EXTRA"]), ("RUN", "RUN", "1"))
        self.assertEqual(env["LOCALAPPDATA"], "C:\\Users\\u\\AppData\\Local")
        self.assertEqual(set(env) - {"EXTRA"}, {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "TEMP", "TMP",
                                                "LOCALAPPDATA"})

    def test_the_contained_environment_names_the_brokers_own_local_appdata(self):
        # Sandbox run 48867783949: CreateProcessW refused every AppContainer child built from the seven-name
        # block with Win32 error 203 (ERROR_ENVVAR_NOT_FOUND). LOCALAPPDATA comes from FOLDERID_LocalAppData,
        # never from this process's environment; S1 keeps the seven-name block as its control start.
        ac, w = _load("appcontainer"), _load("win32")
        asked = []
        with mock.patch.object(ac.win32, "known_folder", lambda folder: asked.append(folder) or "C:\\LAD"), \
                mock.patch.dict(os.environ, {"LOCALAPPDATA": "C:\\from-the-environment"}):
            env = ac.contained_env("RUN")
        self.assertEqual((env["LOCALAPPDATA"], asked), ("C:\\LAD", [w.FOLDERID_LOCAL_APPDATA]))
        seven = ac.contained_env_without_local_appdata("RUN")
        self.assertEqual(tuple(sorted(seven)), tuple(sorted(ac.ENV_NAMES_WITHOUT_LOCAL_APPDATA)))
        self.assertEqual(set(seven), {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "TEMP", "TMP"})
        self.assertEqual({k: v for k, v in env.items() if k != "LOCALAPPDATA"}, seven)
        g = w.guid(w.FOLDERID_LOCAL_APPDATA)
        self.assertEqual((g.Data1, g.Data2, g.Data3, bytes(g.Data4)),
                         (0xF1B32785, 0x6FBA, 0x4FCF, bytes.fromhex("9D557B8E7F157091")))

    def test_the_command_line_quotes_like_subprocess(self):
        ac = _load("appcontainer")
        self.assertEqual(ac.command_line(["C:\\a b\\python.exe", "-I", "x y", 'q"']),
                         '"C:\\a b\\python.exe" -I "x y" q\\"')

    def _spawn(self, ac, fake, job=None, sid="S-1-15-2-9"):
        """``appcontainer.spawn`` against the fake Win32 API, with real pipe descriptors."""

        def create(*args):
            pi = args[9]._obj
            pi.hProcess, pi.hThread, pi.dwProcessId = 0x111, 0x222, 4242
            return 1

        fake.behaviour.setdefault("CreateProcessW", create)
        winapi = types.SimpleNamespace(CloseHandle=os.close)
        with mock.patch.object(ac, "win32", fake), mock.patch.object(ac, "_pipe_pair", os.pipe), \
                mock.patch.dict(sys.modules, {"_winapi": winapi}):
            proc = ac.spawn(["python.exe", "-I", "x.py"], cwd="C:\\run", env={"A": "1"}, sid=sid, job=job)
        proc.out.join(5.0)
        proc.err.join(5.0)
        return proc

    def test_spawn_creates_suspended_then_assigns_then_resumes(self):
        # Mutation-proofing (verifier finding 4): the flags and the order are what keep a child from
        # running one instruction outside its job.
        ac = _load("appcontainer")
        fake = _fake_win32()

        class Job:
            def assign(self, handle):
                fake.calls.append(("assign", (handle,)))

        proc = self._spawn(ac, fake, job=Job())
        names = [name for name, _ in fake.calls]
        self.assertLess(names.index("CreateProcessW"), names.index("assign"))
        self.assertLess(names.index("assign"), names.index("ResumeThread"))
        args = dict(fake.calls)
        flags = args["CreateProcessW"][5]
        for flag in ("CREATE_SUSPENDED", "EXTENDED_STARTUPINFO_PRESENT", "CREATE_UNICODE_ENVIRONMENT",
                     "CREATE_NO_WINDOW"):
            self.assertTrue(flags & getattr(fake, flag), flag)
        self.assertFalse(flags & fake.CREATE_BREAKAWAY_FROM_JOB)
        self.assertEqual(args["assign"], (0x111,))
        self.assertEqual(args["ResumeThread"], (0x222,))
        attributes = [a[2] for name, a in fake.calls if name == "UpdateProcThreadAttribute"]
        self.assertEqual(attributes, [fake.PROC_THREAD_ATTRIBUTE_HANDLE_LIST,
                                      fake.PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES])
        self.assertEqual(proc.pid, 4242)

    def test_spawn_never_resumes_a_child_its_job_refused(self):
        ac = _load("appcontainer")
        fake = _fake_win32()

        class Job:
            def assign(self, handle):
                raise OSError("AssignProcessToJobObject failed")

        with self.assertRaises(OSError):
            self._spawn(ac, fake, job=Job())
        names = [name for name, _ in fake.calls]
        self.assertNotIn("ResumeThread", names)
        self.assertIn(("TerminateProcess", (0x111, 9)), fake.calls)

    def test_a_failed_spawn_closes_every_pipe_descriptor(self):
        # Verifier finding 9: an attribute that cannot be set left the parent's read ends open.
        ac = _load("appcontainer")
        fake = _fake_win32({"UpdateProcThreadAttribute": lambda *a: 0 if a[2] == 0x20009 else 1})
        fds = []

        def pipe_pair():
            r, w = os.pipe()
            fds.extend((r, w))
            return r, w

        with mock.patch.object(ac, "win32", fake), mock.patch.object(ac, "_pipe_pair", pipe_pair), \
                mock.patch.dict(sys.modules, {"_winapi": types.SimpleNamespace(CloseHandle=os.close)}):
            with self.assertRaises(OSError):
                ac.spawn(["python.exe"], cwd="C:\\run", env={}, sid="S-1-15-2-9")
        self.assertEqual(len(fds), 4)
        for fd in fds:
            with self.subTest(fd=fd), self.assertRaises(OSError):
                os.fstat(fd)
        self.assertNotIn("CreateProcessW", [name for name, _ in fake.calls])

    def test_a_job_whose_limits_cannot_be_set_closes_its_handles(self):
        # Verifier finding 9: a failed SetInformationJobObject left the job (and its port) open.
        job = _load("job")
        for failing, closed in ((job.JobObjectExtendedLimitInformation, [0x501]),
                                (job.JobObjectCpuRateControlInformation, [0x501]),
                                (job.JobObjectAssociateCompletionPortInformation, [0x501, 0x601])):
            with self.subTest(failing=failing):
                fake = _fake_win32({"CreateJobObjectW": 0x501, "CreateIoCompletionPort": 0x601,
                                    "SetInformationJobObject": lambda h, cls, *rest, f=failing: 0 if cls == f else 1})
                with mock.patch.object(job, "win32", fake), self.assertRaises(OSError):
                    job.Job(kill_on_close=True, cpu_percent=10.0)
                self.assertEqual(sorted(a[0] for name, a in fake.calls if name == "CloseHandle"), closed)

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


class TheSandboxModulesLeaveNothingBehind(unittest.TestCase):
    """The modules keep the file names spec B names (``appcontainer.py``, ``pipes.py``, ``job.py``, ...),
    which are generic — ``pipes`` is a standard-library module on CPython 3.12 — so a module of sandbox/
    never imports a sibling by its own name: ``eb_spike_sandbox.load`` loads it by path under a private
    name. And loading them here leaves nothing behind for the rest of the native partition."""

    def test_no_sibling_is_imported_by_its_own_name(self):
        siblings = {os.path.basename(p)[:-3] for p in glob.glob(os.path.join(_SANDBOX, "*.py"))}
        offenders = []
        for path in sorted(glob.glob(os.path.join(_SANDBOX, "*.py"))):
            for node in ast.walk(ast.parse(_read(path))):
                mods = ([a.name for a in node.names] if isinstance(node, ast.Import)
                        else [node.module] if isinstance(node, ast.ImportFrom) and node.level == 0 else [])
                offenders += [f"{os.path.basename(path)}:{node.lineno}: {m}" for m in mods
                              if m.split(".")[0] in siblings - {"eb_spike_sandbox"}]
        self.assertEqual(offenders, [])

    def test_a_sibling_is_registered_under_its_private_name_only(self):
        # The cleanup below would also remove a sibling registered under its own name (``PREFIX = ""``),
        # so the private name is held here, while the module is loaded.
        with _spike_imports():
            module = importlib.import_module("eb_spike_sandbox").load("pipes")
            self.assertIs(sys.modules.get("eb_spike_sandbox_pipes"), module)
            self.assertEqual(os.path.dirname(module.__file__), _SANDBOX)
            stdlib = sys.modules.get("pipes")
            self.assertFalse(stdlib is not None and os.path.dirname(getattr(stdlib, "__file__", "") or "") == _SANDBOX,
                             "sys.modules['pipes'] is the sandbox's file")

    def test_loading_every_module_leaves_sys_modules_and_sys_path_as_they_were(self):
        spikes = os.path.join(_REPO, "native", "spikes")
        modules, path = set(sys.modules), list(sys.path)
        for name in sorted(os.path.basename(p)[:-3] for p in glob.glob(os.path.join(_SANDBOX, "*.py"))):
            _load(name)
        self.assertEqual(sys.path, path)
        left = sorted(k for k in set(sys.modules) - modules
                      if (getattr(sys.modules[k], "__file__", None) or "").startswith(spikes))
        self.assertEqual(left, [])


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


    def test_s_j_compiles_the_runners_java_tree_named_by_reference_paths(self):
        sj, sc = _load("sj_jlink"), _load_spike_common()
        self.assertEqual(sj.RUNNER_JAVA, sc.reference("CODE_RUNNER_JAVA"))
        self.assertTrue(os.path.isfile(os.path.join(sj.RUNNER_JAVA, "edubotics", "SmokeMain.java")))
        self.assertIn("edubotics/SmokeMain.java", sj.java_sources(sj.RUNNER_JAVA))

    def test_a_download_that_breaks_leaves_no_part_file(self):
        # Verifier finding 9: a connection lost mid-download left <archive>.part behind.
        jdk = _load("jdk")

        class Response:
            def __init__(self):
                self.reads = 0

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def read(self, n=-1):
                self.reads += 1
                if self.reads > 1:
                    raise ConnectionResetError(54, "connection reset")
                return b"x" * 16

        pin = {"archive_root": "jdk-x", "file": "jdk.zip", "url": "https://example.invalid/jdk.zip", "size": 10,
               "sha256": "0" * 64, "release_name": "jdk-x"}
        with tempfile.TemporaryDirectory() as sandbox:
            with mock.patch.object(jdk, "pin", return_value=pin), \
                    mock.patch.object(jdk.urllib.request, "urlopen", return_value=Response()):
                with self.assertRaises(ConnectionResetError):
                    jdk.fetch(sandbox)
            self.assertEqual([n for n in os.listdir(sandbox) if n.endswith(".part")], [])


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
