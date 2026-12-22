# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Windows spike record and its tooling (spec B, B04 acceptance 3; appendix proofs §3.1, §3.3).

The record schema validates the example records; a record made by an administrator, at another
integrity level, with a verdict that disagrees with its checks, or naming a school account is
invalid. The record builder writes what the schema accepts and redacts a school PC's names; the
groups, the reference files, the locks and the interpreter pin hold together; ``summarize`` and
``audit`` (acceptance 4's tool) judge records as the workflow and the review will.
"""

from __future__ import annotations

import copy
import glob
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from unittest import mock


def _read(path, encoding="utf-8"):
    with open(path, encoding=encoding) as fh:
        return fh.read()


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_WIN = os.path.join(_REPO, "native", "spikes", "windows")
sys.path.insert(0, _WIN)

import spike_common as sc  # noqa: E402

EXAMPLES = sorted(glob.glob(os.path.join(_WIN, "schema", "examples", "*.json")))
B04_SPIKES = {"S7", "S8", "S9", "S10", "S11", "S12", "S13a", "S16"}
B05_SPIKES = {"S1", "S2", "S3", "S4", "S5", "S-J"}
STANDARD = sc.TokenFacts("ebspike1", False, False, "Medium", "test")
GITHUB_FACTS = {"runner_image": "windows-2025 20261130.1.0", "os_build": "10.0.26100.7171",
                "edition": "ServerDatacenter", "python": "3.13.18", "commit": "a" * 40, "defender_realtime": False}


def _example(kind="github"):
    path = next(p for p in EXAMPLES if f"-{kind}-" in os.path.basename(p))
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _spike(kind="github", tokens=STANDARD, facts=None, out=None):
    facts = dict(GITHUB_FACTS, **({"runner_image": None} if kind == "schoolpc" else {}), **(facts or {}))
    return sc.Spike("S11", kind, out or tempfile.mkdtemp(), date="20261208", seq=3, tokens=tokens, facts=facts)


class SchemaValidatesTheExamples(unittest.TestCase):
    def test_there_are_examples_of_both_contexts(self):
        kinds = {json.loads(_read(p))["context"]["kind"] for p in EXAMPLES}
        self.assertEqual(kinds, {"github", "schoolpc"})

    def test_every_example_is_valid(self):
        for path in EXAMPLES:
            with self.subTest(example=os.path.basename(path)):
                with open(path, encoding="utf-8") as fh:
                    self.assertEqual(sc.validate_record(json.load(fh)), [])

    def test_the_schema_uses_only_keywords_the_validator_enforces(self):
        schema = sc.load_json(sc.SCHEMA_PATH)
        self.assertEqual(sc.schema_errors({}, {"if": {}}), ["$: schema keyword(s) not enforced by spike_common: ['if']"])
        self.assertTrue(sc.schema_errors(_example(), schema) == [])


class InvalidRecords(unittest.TestCase):
    def assertInvalid(self, rec, fragment):
        errors = sc.validate_record(rec)
        self.assertTrue(errors, "the record validated")
        self.assertTrue(any(fragment in e for e in errors), errors)

    def test_user_is_admin_true_is_invalid(self):
        rec = _example()
        rec["context"]["user_is_admin"] = True
        self.assertInvalid(rec, "user_is_admin")

    def test_an_integrity_other_than_medium_is_invalid(self):
        for level in ("High", "Low", "System"):
            rec = _example()
            rec["context"]["integrity"] = level
            with self.subTest(level=level):
                self.assertInvalid(rec, "integrity")

    def test_a_failed_standard_user_check_is_invalid(self):
        rec = _example()
        rec["checks"][0]["ok"] = False
        rec["failed_checks"] = [rec["checks"][0]["id"]]
        rec["verdict"] = "fail"
        self.assertInvalid(rec, "standard_user")

    def test_the_first_check_must_be_the_gate(self):
        rec = _example()
        rec["checks"] = rec["checks"][1:]
        self.assertInvalid(rec, "standard_user")

    def test_verdict_and_failed_checks_are_derived(self):
        rec = _example()
        rec["verdict"] = "fail"
        self.assertInvalid(rec, "verdict")
        rec = _example()
        rec["checks"][1]["ok"] = False
        self.assertInvalid(rec, "failed_checks")
        rec = _example("schoolpc")
        rec["failed_checks"] = []
        self.assertInvalid(rec, "failed_checks")

    def test_context_rules(self):
        rec = _example()
        rec["context"]["user"] = "runneradmin"
        self.assertInvalid(rec, "ebspike1")
        rec = _example()
        rec["context"]["runner_image"] = None
        self.assertInvalid(rec, "runner image")
        rec = _example("schoolpc")
        rec["context"]["user"] = "Anna.Muster"
        self.assertInvalid(rec, "never the account")
        rec = _example("schoolpc")
        rec["context"]["runner_image"] = "windows-2025 1"
        self.assertInvalid(rec, "runner_image null")
        rec = _example()
        rec["context"]["runner_image"] = "windows-2025 vs2026 1"
        self.assertInvalid(rec, "runner_image")

    def test_a_runner_image_variant_is_a_valid_name(self):
        # The windows-2025 label has served the image win25-vs2026 since December 2026: the
        # harness names it windows-2025-vs2026 <version>, and the schema accepts that.
        rec = _example()
        rec["context"]["runner_image"] = "windows-2025-vs2026 20261207.335"
        self.assertEqual(sc.validate_record(rec), [])

    def test_the_harness_names_every_runner_image_it_meets(self):
        import re
        ps1 = _read(os.path.join(_WIN, "run_as_standard_user.ps1"))
        m = re.search(r"\$env:ImageOS -match '([^']+)'", ps1)
        self.assertIsNotNone(m)
        pattern = re.compile(m.group(1), re.IGNORECASE)
        for image_os, name in (("win25", "windows-2025"), ("win25-vs2026", "windows-2025-vs2026"),
                               ("win22", "windows-2022")):
            with self.subTest(image_os=image_os):
                got = pattern.match(image_os)
                self.assertIsNotNone(got)
                self.assertEqual("windows-20{0}{1}".format(got.group(1), got.group(2) or ""), name)
        self.assertIsNone(pattern.match("ubuntu24"))
        rec = _example()
        rec["context"]["python"] = "3.12.13"
        self.assertInvalid(rec, "python")
        rec = _example()
        rec["context"]["commit"] = "HEAD"
        self.assertInvalid(rec, "commit")

    def test_shape_rules(self):
        rec = _example()
        rec["extra"] = 1
        self.assertInvalid(rec, "unexpected key")
        rec = _example()
        rec["record_id"] = rec["record_id"].replace("github", "schoolpc")
        self.assertInvalid(rec, "record_id")
        rec = _example()
        rec["checks"].append(copy.deepcopy(rec["checks"][1]))
        self.assertInvalid(rec, "unique")
        rec = _example()
        rec["checks"][1]["id"] = "S12.timers"
        self.assertInvalid(rec, "does not belong")
        rec = _example()
        rec["checks"][1]["ok"] = "yes"
        self.assertInvalid(rec, "ok")
        rec = _example()
        del rec["checks"][1]["detail"]
        self.assertInvalid(rec, "detail")


class TheRecordBuilder(unittest.TestCase):
    def test_a_standard_user_run_writes_a_valid_record(self):
        out = tempfile.mkdtemp()
        try:
            s = _spike(out=out)
            self.assertTrue(s.gate())
            s.check("a", "x", "y", True)
            s.info("b", "fact")
            s.check("c", "x", "z", False, "why")
            self.assertEqual(s.write(), [])
            rec = json.loads(_read(os.path.join(out, "S11.json")))
            self.assertEqual(rec["record_id"], "S11-github-20261208-3")
            self.assertEqual(rec["failed_checks"], ["S11.c"])
            self.assertEqual(rec["verdict"], "fail")
            self.assertIsNone(rec["checks"][2]["ok"])
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_an_administrator_run_writes_evidence_that_is_invalid(self):
        out = tempfile.mkdtemp()
        try:
            for tokens in (sc.TokenFacts("ebspike1", True, True, "High", "t"),
                           sc.TokenFacts("ebspike1", False, True, "Medium", "deny-only admin"),
                           sc.TokenFacts("ebspike1", False, False, "Low", "t")):
                s = _spike(tokens=tokens, out=out)
                self.assertFalse(s.gate())
                errors = s.write()
                self.assertTrue(errors, tokens.detail)
                self.assertTrue(os.path.isfile(os.path.join(out, "S11.json")))
        finally:
            shutil.rmtree(out, ignore_errors=True)

    def test_a_school_record_names_neither_the_account_nor_the_computer(self):
        os.environ["COMPUTERNAME"] = "R101-PC07"
        try:
            s = _spike("schoolpc", tokens=sc.TokenFacts("Anna.Muster", False, False, "Medium", "t"))
            s.gate()
            home = os.path.expanduser("~")
            s.check("path", "x", os.path.join(home, "AppData", "x.json"), True, "R101-PC07 by Anna.Muster")
            s.metric("where", {"exe": os.path.join(home, "python.exe"), "who": ["anna.muster"]})
            rec = s.record()
            text = json.dumps(rec)
            self.assertEqual(sc.validate_record(rec), [])
            for leaked in ("Anna", "anna.muster", "R101-PC07", home):
                self.assertNotIn(leaked, text)
            self.assertIn("%USERPROFILE%", text)
            self.assertEqual(rec["context"]["user"], sc.SCHOOLPC_USER)
            self.assertEqual([c["id"] for c in rec["checks"]], ["S11.standard_user", "S11.path"])
        finally:
            del os.environ["COMPUTERNAME"]

    def test_redaction_that_lengthens_a_text_keeps_the_record_valid(self):
        s = _spike("schoolpc", tokens=sc.TokenFacts("ab", False, False, "Medium", "t"))
        s.gate()
        s.check("long", "x", "ab " * 133, True, "ab " * 1333)
        rec = s.record()
        self.assertEqual(sc.validate_record(rec), [])
        self.assertTrue(rec["checks"][1]["observed"].endswith("..."))

    def test_a_school_computers_fqdn_domain_and_unc_names_are_redacted(self):
        # CI-16: a computer name followed by its DNS suffix, the school's DNS and NetBIOS domain, UNC
        # paths, a UPN and a profile path, in upper and lower case.
        env = {"COMPUTERNAME": "R101-PC07", "USERDNSDOMAIN": "SCHULE.LOCAL", "USERDOMAIN": "SCHULE"}
        with mock.patch.dict(os.environ, env):
            r = sc.Redactor.for_this_machine("Anna.Muster")
        texts = ["host R101-PC07.schule.local refused",
                 "connect to r101-pc07.SCHULE.LOCAL:445 failed",
                 r"\\R101-PC07\C$\Users",
                 r"\\R101-PC07.schule.local\share\x.mp4",
                 r"SCHULE\Anna.Muster logged on",
                 "anna.muster@schule.local",
                 r"C:\Users\ANNA.MUSTER\AppData\Local",
                 "dc01.schule.local answered",
                 "the PC is R101-PC07."]
        for text in texts:
            out = r.text(text)
            with self.subTest(text=text):
                for leaked in ("r101-pc07", "schule", "anna", "muster"):
                    self.assertNotIn(leaked, out.lower())
        self.assertEqual(r.text("the PC is R101-PC07."), "the PC is <computer>.")
        self.assertEqual(r.text("host R101-PC07.schule.local refused"), "host <computer> refused")
        self.assertEqual(r.text("R101-PC070 and XR101-PC07 are other hosts"), "R101-PC070 and XR101-PC07 are other hosts")
        self.assertEqual(r.text("standard_user school-standard-user"), "standard_user school-standard-user")

    def test_the_redactor_never_touches_the_structure(self):
        r = sc.Redactor(words=[("pass", "<x>"), ("user", "<y>")])
        self.assertEqual(r.text("standard_user pass passed"), "standard_user <x> passed")
        self.assertEqual(r({"verdict": "pass"}), {"verdict": "<x>"})   # why record() redacts free text only

    def test_run_spike_records_a_crash_and_exits_cleanly(self):
        out, work = tempfile.mkdtemp(), tempfile.mkdtemp()
        try:
            def body(spike, args, log):
                raise RuntimeError("boom")
            code = sc.run_spike("S9", "t", body, ["--context", "dev", "--out", out, "--work", work])
            self.assertEqual(code, 0)
            rec = json.loads(_read(os.path.join(out, "S9.json")))
            crashed = [c for c in rec["checks"] if c["id"] == "S9.spike_completed"][0]
            self.assertIs(crashed["ok"], False)
            self.assertIn("RuntimeError", crashed["observed"])
        finally:
            shutil.rmtree(out, ignore_errors=True)
            shutil.rmtree(work, ignore_errors=True)


class TheGateSelfTestOnWindows(unittest.TestCase):
    """CI-15: the workflow runs ``spike_common.py gate-self-test`` as the runner's elevated
    administrator; it passes only when the token reader sees an administrator and the gate refuses."""

    def test_an_elevated_administrator_is_refused_and_the_self_test_passes(self):
        out = io.StringIO()
        self.assertEqual(sc.gate_self_test(sc.TokenFacts("runneradmin", True, True, "High", "t"), out), 0)
        self.assertEqual(sc.gate_self_test(sc.TokenFacts("runneradmin", False, True, "Medium", "deny-only"), out), 0)
        self.assertIn('"gate_refuses": true', out.getvalue())

    def test_a_reader_that_misses_the_administrator_fails_the_self_test(self):
        for tokens in (sc.TokenFacts("runneradmin", False, False, "Medium", "read as standard"),
                       sc.TokenFacts("runneradmin", False, False, "High", "group missed"),
                       sc.TokenFacts("runneradmin", True, True, "Medium", "enabled admin read at Medium"),
                       sc.TokenFacts("runneradmin", True, False, "High", "enabled, walk missed the group")):
            with self.subTest(detail=tokens.detail):
                out = io.StringIO()
                self.assertNotEqual(sc.gate_self_test(tokens, out), 0)
                self.assertIn("FAILED", out.getvalue())

    @unittest.skipIf(sys.platform == "win32", "the off-Windows refusal")
    def test_off_windows_the_self_test_refuses_to_judge(self):
        out = io.StringIO()
        with mock.patch("sys.stdout", out):
            self.assertEqual(sc.main(["gate-self-test"]), 2)
        self.assertIn("Windows", out.getvalue())


class GroupsAndPins(unittest.TestCase):
    def test_every_spike_is_in_a_group_with_its_script(self):
        groups = sc.load_groups()
        self.assertEqual(set(groups), {"platform", "stack", "sandbox"})
        seen = {}
        for name, spikes in groups.items():
            for s in spikes:
                seen[s["spike"]] = name
                self.assertTrue(os.path.isfile(os.path.join(_WIN, s["script"])), s["script"])
                self.assertTrue(set(s["records_required_in"]) <= set(s["runs_in"]) <= set(sc.CONTEXT_KINDS))
                self.assertGreater(s["timeout_s"], 0)
                if "companion" in s:
                    self.assertEqual(s["companion"]["user"], sc.COMPANION_USER)
        self.assertEqual(set(seen), B04_SPIKES | B05_SPIKES)
        self.assertEqual({s["spike"] for s in groups["sandbox"]}, B05_SPIKES)

    def test_school_pc_parts_follow_appendix_proofs_3_3(self):
        required = {s["spike"]: set(s["records_required_in"]) for g in sc.load_groups().values() for s in g}
        for spike in ("S7", "S8", "S9"):
            self.assertEqual(required[spike], {"github"}, spike)
        for spike in ("S10", "S11", "S12", "S16", "S13a"):
            self.assertIn("schoolpc", required[spike], spike)

    def test_stack_spikes_run_after_s7_builds_the_stack(self):
        stack = [s["spike"] for s in sc.load_groups()["stack"]]
        self.assertEqual(stack[0], "S7")

    def test_every_reference_a_spike_reads_exists(self):
        # The names come from the spikes' own calls; the paths from native/protocol/reference_paths.py.
        names = set()
        for path in glob.glob(os.path.join(_REPO, "native", "spikes", "**", "*.py"), recursive=True):
            names |= set(re.findall(r"\bsc\.reference\(\"([A-Z_]+)\"\)", _read(path)))
        self.assertGreaterEqual(names, {"DATASET_PATHS", "DATEN_SMOKE", "RECORD_FSM_SMOKE", "SERVER_PACKAGE_PARENT",
                                        "WIN_CAMERA"})
        for name in sorted(names):
            with self.subTest(name=name):
                self.assertTrue(os.path.exists(sc.reference(name)), name)

    def test_the_spike_lock_is_hashed_binary_and_curated(self):
        path = os.path.join(_WIN, "stack", "spike-lock-cp313-win.txt")
        text = _read(path)
        pins = dict(re.findall(r"^([A-Za-z0-9_.-]+)==([^ \\\n]+)", text, re.MULTILINE))
        self.assertEqual(pins.get("lerobot"), "0.5.1")
        self.assertEqual(pins.get("torch"), "2.7.0")
        self.assertEqual(pins.get("torchvision"), "0.22.0")
        self.assertEqual(pins.get("pupil-apriltags"), "1.0.4.post11")
        for excluded in ("rerun-sdk", "wandb", "cmake", "imageio-ffmpeg", "pynput", "torchcodec"):
            self.assertNotIn(excluded, pins)
        blocks = re.split(r"\n(?=[A-Za-z0-9_.-]+==)", text.split("\n", 2)[2])
        for block in blocks:
            with self.subTest(entry=block.split()[0] if block.split() else ""):
                self.assertIn("--hash=sha256:", block)
        self.assertIn("native/spikes/windows/stack/compile_lock.sh write", text)

    def test_the_capture_lock_is_the_gui_pin(self):
        text = _read(os.path.join(_WIN, "stack", "capture-lock-cp313-win.txt"))
        gui = _read(os.path.join(_REPO, "robotis_ai_setup", "gui", "requirements.lock"))
        for pkg in ("opencv-python", "numpy"):
            mine = re.search(rf"^{pkg}==(\S+)", text, re.MULTILINE).group(1)
            theirs = re.search(rf"^{pkg}==(\S+)", gui, re.MULTILINE).group(1)
            self.assertEqual(mine, theirs, pkg)

    def test_the_interpreter_pin_is_complete(self):
        pin = sc.load_json(sc.RUNTIME_PIN_PATH)
        self.assertRegex(pin["sha256"], r"^[0-9a-f]{64}$")
        self.assertRegex(pin["version"], r"^3\.13\.\d+$")
        self.assertTrue(pin["url"].startswith("https://github.com/astral-sh/python-build-standalone/releases/download/"))
        self.assertTrue(pin["url"].endswith(pin["file"].replace("+", "%2B")))
        self.assertIn(pin["release"], pin["url"])
        self.assertIn("x86_64-pc-windows-msvc", pin["file"])

    def test_every_spike_module_compiles_on_this_interpreter(self):
        # FX-G4: every module under native/ runs on CPython 3.12 (CI) and 3.13 (the spikes).
        for path in glob.glob(os.path.join(_WIN, "**", "*.py"), recursive=True):
            with self.subTest(file=os.path.relpath(path, _REPO)):
                compile(_read(path), path, "exec")


class SummarizeAndAudit(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def _write(self, folder, spike, ok=True, kind="github"):
        facts = dict(GITHUB_FACTS, **({"runner_image": None} if kind == "schoolpc" else {}))
        s = sc.Spike(spike, kind, folder, date="20261208", seq=1, tokens=STANDARD, facts=facts)
        s.gate()
        s.check("thing", "x", "y", ok)
        self.assertEqual(s.write(), [])
        return f"{spike}.thing"

    def test_summarize_judges_every_spike_of_the_group(self):
        for spike in ("S11", "S12", "S13a"):
            self._write(self.dir, spike)
        out = io.StringIO()
        self.assertEqual(sc.summarize(self.dir, "platform", "github", out), 0)
        os.remove(os.path.join(self.dir, "S12.json"))
        self.assertEqual(sc.summarize(self.dir, "platform", "github", out), 1)
        self.assertIn("S12: NO RECORD", out.getvalue())
        self._write(self.dir, "S12", ok=False)
        self.assertEqual(sc.summarize(self.dir, "platform", "github", out), 1)
        self.assertEqual(sc.summarize(self.dir, "sandbox", "github", out), 1)       # no sandbox record here
        self.assertIn("S-J: NO RECORD", out.getvalue())
        with mock.patch.object(sc, "load_groups", return_value={"sandbox": []}):    # a group with no spike
            self.assertEqual(sc.summarize(self.dir, "sandbox", "github", out), 4)

    def test_a_spike_that_judged_nothing_says_so(self):
        # CI-19: S13a on GitHub records facts only (no USB); its PASS must not read as "the port works".
        facts = dict(GITHUB_FACTS)
        s = sc.Spike("S13a", "github", self.dir, date="20261208", seq=1, tokens=STANDARD, facts=facts)
        s.gate()
        s.info("drivers_bound", "[]")
        s.info("com_appears", "0 live port(s); no device expected")
        s.check("spike_completed", "the spike ran to its end", "completed", True)
        self.assertEqual(s.write(), [])
        for spike in ("S11", "S12"):
            self._write(self.dir, spike)
        out = io.StringIO()
        self.assertEqual(sc.summarize(self.dir, "platform", "github", out), 0)
        lines = {ln.split(":")[0]: ln for ln in out.getvalue().splitlines()}
        self.assertIn("PASS (nothing judged: 2 recorded facts only)", lines["S13a"])
        self.assertNotIn("nothing judged", lines["S11"])
        self.assertIn("PASS", lines["S11"])

    def test_audit_wants_a_decided_fix_for_every_failure(self):
        results = os.path.join(self.dir, "results")
        cid = self._write(os.path.join(results, "github"), "S12", ok=False)
        decisions = os.path.join(self.dir, "DECISIONS.md")
        head = "## Observed failures\n\n| Check | Context | Record | Observed | Decided fix taken | Re-run |\n|---|---|---|---|---|---|\n"
        _write(decisions, head)
        self.assertTrue(any(cid in e for e in sc.audit(results, decisions)))
        for fix in ("TBD", "pending: no run yet", ""):
            _write(decisions, head + f"| `{cid}` | github | S12-github-20261208-1 | y | {fix} | |\n")
            with self.subTest(fix=fix):
                self.assertTrue(sc.audit(results, decisions))
        _write(decisions, head + f"| `{cid}` | github | S12-github-20261208-1 | y | fix the server (§3.3) | "
                                 f"S12-github-20261209-1 |\n")
        self.assertEqual(sc.audit(results, decisions), [])
        self.assertTrue(sc.audit(results, decisions, require_complete=True))

    def test_audit_refuses_a_record_in_the_wrong_place(self):
        results = os.path.join(self.dir, "results")
        self._write(os.path.join(results, "schoolpc"), "S12")          # a github record under schoolpc/
        self.assertTrue(any("results/schoolpc" in e for e in sc.audit(results, os.path.join(self.dir, "none.md"))))

    def test_a_later_runs_record_stands_beside_the_first_under_its_own_date(self):
        folder, none = os.path.join(self.dir, "results", "github"), os.path.join(self.dir, "none.md")
        cid = self._write(folder, "S12", ok=False)                     # the record of 2026-12-08
        first, dated = os.path.join(folder, "S12.json"), os.path.join(folder, "S12-20261208.json")
        os.rename(first, dated)
        errors = sc.audit(os.path.dirname(folder), none)
        self.assertEqual(len(errors), 1)
        self.assertIn(cid, errors[0])                                  # the name passes, the failure is still judged
        for other in ("S12-20261209.json", "S12-061.json", "S11-20261208.json"):
            with self.subTest(name=other):
                os.rename(dated, os.path.join(folder, other))
                self.assertTrue(any(f"{other}: a github record is" in e for e in sc.audit(os.path.dirname(folder), none)))
                os.rename(os.path.join(folder, other), dated)

    def test_the_committed_results_and_decisions_pass_the_audit(self):
        self.assertEqual(sc.audit(), [])

    def test_decisions_has_the_observed_failures_table(self):
        text = _read(sc.DECISIONS_PATH)
        self.assertIn("## Observed failures", text)
        self.assertNotIn("TBD", text)


if __name__ == "__main__":
    unittest.main()
