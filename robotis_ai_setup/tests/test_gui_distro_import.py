# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
# Proprietary and confidential. Licensed under the EduBotics End-User Licence Agreement; see LICENSE at the repository root.
"""The GUI sets up its OWN account's environment, without admin (Phase 0, spec A
WP-A3).

A WSL registration belongs to ONE Windows account (HKCU\\...\\Lxss). The GUI used
to route an absent distro into an elevated finalize, which imports for whoever
typed the admin credentials — on a school PC often not the student, so the
environment landed in the teacher's profile and the student's GUI still found
nothing. Now the GUI runs import_edubotics_wsl.ps1 itself, as the logged-in
account, and picks its German words from the import's machine-readable report
lines, never from its German console text.

Like test_gui_install_lifecycle, gui_app.py's functions are extracted from its
source and exec'd into a namespace of test doubles, so a runner without tkinter
exercises them.
"""

import ast
import os
import shutil
import sys
import tempfile
import textwrap
import types
import unittest
from unittest import mock

_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from gui.app import wsl_bridge  # noqa: E402

_GUI_SRC = os.path.join(_REPO_ROOT, "gui", "app", "gui_app.py")


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


_TREE = ast.parse(_read(_GUI_SRC))

_MODULE_FNS = ("_ps_single_quote", "_transcript_excerpt", "_distro_start_remedy_kind",
               "_distro_start_remedy", "_import_command", "_parse_import_report",
               "_import_outcome")


def _module_namespace(**extra):
    """gui_app.py's module-level string/int constants and the pure functions the
    import path uses, exec'd from the real source."""
    ns = {"os": os, "wsl_bridge": wsl_bridge, "__package__": "gui.app"}
    for node in _TREE.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id.isupper()):
            try:
                ns[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    fns = [n for n in _TREE.body if isinstance(n, ast.FunctionDef) and n.name in _MODULE_FNS]
    missing = set(_MODULE_FNS) - {f.name for f in fns}
    if missing:
        raise AssertionError(f"gui_app.py no longer defines {sorted(missing)}")
    exec(compile(ast.Module(body=fns, type_ignores=[]), _GUI_SRC, "exec"), ns)
    ns.update(extra)
    return ns


def _method(name, ns):
    source = _read(_GUI_SRC)
    marker = f"    def {name}(self"
    start = source.index(marker)
    rest = source[start:]
    end = rest.find("\n    def ", len(marker))
    snippet = textwrap.dedent(rest[: end if end != -1 else len(rest)])
    exec(compile(snippet, _GUI_SRC, "exec"), ns)
    return ns[name]


class _SyncThread:
    def __init__(self, target=None, daemon=None):
        self._target = target

    def start(self):
        if self._target is not None:
            self._target()


class ImportCommandTest(unittest.TestCase):

    def setUp(self):
        self.ns = _module_namespace()

    def _cmd(self, script, **kw):
        return self.ns["_import_command"](script, **kw)

    def test_the_shape(self):
        old = os.environ.pop("SystemRoot", None)
        try:
            os.environ["SystemRoot"] = r"C:\Windows"
            cmd = self._cmd(r"C:\Program Files\EduBotics\scripts\import_edubotics_wsl.ps1")
        finally:
            os.environ.pop("SystemRoot", None)
            if old is not None:
                os.environ["SystemRoot"] = old
        self.assertEqual(cmd[0], r"C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe",
                         "the absolute path: an Inno-launched GUI inherits a stale PATH")
        self.assertEqual(cmd[1:6], ["-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command"])
        self.assertEqual(len(cmd), 7)
        w = cmd[6]
        self.assertTrue(w.startswith("try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch { }; "))
        self.assertIn("$global:LASTEXITCODE = 1; try { & 'C:\\Program Files\\EduBotics\\scripts\\import_edubotics_wsl.ps1'"
                      " -PostReboot } catch { $global:LASTEXITCODE = 1 }", w)
        self.assertTrue(w.endswith("; exit $LASTEXITCODE"))
        self.assertNotIn("-AllowDestructiveReimport", w)
        self.assertNotIn("-ReplaceMissingDisk", w)

    def test_without_systemroot_it_is_the_bare_name(self):
        old = os.environ.pop("SystemRoot", None)
        try:
            self.assertEqual(self._cmd("x.ps1")[0], "powershell.exe")
        finally:
            if old is not None:
                os.environ["SystemRoot"] = old

    def test_an_apostrophe_in_the_path_is_doubled(self):
        w = self._cmd(r"C:\Users\O'Brien\import.ps1")[6]
        self.assertIn(r"& 'C:\Users\O''Brien\import.ps1'", w)

    def test_the_two_switches(self):
        w = self._cmd("x.ps1", allow_destructive=True)[6]
        self.assertIn("& 'x.ps1' -PostReboot -AllowDestructiveReimport }", w)
        w = self._cmd("x.ps1", replace_missing=True)[6]
        self.assertIn("& 'x.ps1' -PostReboot -ReplaceMissingDisk }", w)
        w = self._cmd("x.ps1", allow_destructive=True, replace_missing=True)[6]
        self.assertIn("-AllowDestructiveReimport", w)
        self.assertIn("-ReplaceMissingDisk", w)

    def test_the_import_never_defers_on_the_reboot_flag(self):
        """import_edubotics_wsl.ps1 exits 0 WITHOUT importing while
        .reboot_required exists and -PostReboot is absent. The GUI reaches its
        import only past its own flag branch — no flag, or finalize reported done
        this session (its verdict ruled a pending reboot out) and merely could
        not delete the flag. Deferring there read as a successful import and
        ended in „meldet Erfolg, aber … fehlt weiterhin“."""
        for kw in ({}, {"allow_destructive": True}, {"replace_missing": True},
                   {"allow_destructive": True, "replace_missing": True}):
            with self.subTest(**kw):
                self.assertIn("& 'x.ps1' -PostReboot", self._cmd("x.ps1", **kw)[6])


class ParseImportReportTest(unittest.TestCase):

    def setUp(self):
        self.parse = _module_namespace()["_parse_import_report"]

    def test_crlf_last_wins_and_junk_is_ignored(self):
        text = ("   FAIL: Im Ordner …\r\n"
                "EDUBOTICS_REPORT_DISK_ROLE=target\r\n"
                "EDUBOTICS_REPORT_DISK_PATH=C:\\a\\b=c\\ext4.vhdx\r\n"
                "irgendwas EDUBOTICS_REPORT_X=1\r\n"
                "EDUBOTICS_REPORT_DISK_ROLE=registered\r\n"
                "EDUBOTICS_REPORT_\r\n"
                "EDUBOTICS_REPORT_EMPTY=\r\n")
        self.assertEqual(self.parse(text), {
            "disk_role": "registered",
            "disk_path": "C:\\a\\b=c\\ext4.vhdx",
            "empty": "",
        })

    def test_nothing_in_nothing_out(self):
        self.assertEqual(self.parse(""), {})
        self.assertEqual(self.parse(None), {})


class ImportOutcomeTest(unittest.TestCase):

    def setUp(self):
        self.ns = _module_namespace()
        self.outcome = self.ns["_import_outcome"]

    def c(self, name):
        return self.ns[name]

    def test_done_and_consent(self):
        self.assertEqual(self.outcome(0, {}, ""), ("done", None, None, None))
        self.assertEqual(self.outcome(12, {}, "")[0], "consent")

    def test_exit_11_takes_the_reported_kind_and_code(self):
        for kind, name in (("Disk", "DISK"), ("Firmware", "FIRMWARE"), ("Feature", "FEATURE"),
                           ("Service", "SERVICE"), ("Unclassified", "UNCLASSIFIED")):
            with self.subTest(kind=kind):
                got = self.outcome(11, {"remedy_kind": kind, "wsl_code": "0x80070032"}, "")
                self.assertEqual(got, (
                    "virt",
                    self.c(f"VIRT_{name}_PROBLEM_DE").rstrip(".") + " (Fehlercode: 0x80070032).",
                    self.c(f"VIRT_{name}_NEXTSTEP_DE"),
                    self.c("VM_START_DIALOG_TITLE_DE")))

    def test_exit_11_without_a_kind_line_classifies_the_output(self):
        output = ("Fehlercode: Wsl/Service/RegisterDistro/CreateVm/HCS/HCS_E_SERVICE_NOT_AVAILABLE\r\n")
        got = self.outcome(11, {}, output)
        self.assertEqual(got[1], self.c("VIRT_SERVICE_PROBLEM_DE").rstrip(".")
                         + " (Fehlercode: HCS_E_SERVICE_NOT_AVAILABLE).")
        self.assertEqual(got[2], self.c("VIRT_SERVICE_NEXTSTEP_DE"))
        got = self.outcome(11, {"remedy_kind": "Unsinn"}, "")
        self.assertEqual(got[1:3], (self.c("VIRT_UNCLASSIFIED_PROBLEM_DE"),
                                    self.c("VIRT_UNCLASSIFIED_NEXTSTEP_DE")),
                         "an unknown kind and no code: the words claim no cause")

    def test_exit_13_on_the_target(self):
        path = r"C:\Users\S\AppData\Local\EduBotics\wsl\ext4.vhdx"
        folder = r"C:\Users\S\AppData\Local\EduBotics\wsl"
        title = self.c("DISTRO_SETUP_DIALOG_TITLE_DE")
        nxt = self.c("DISK_IN_THE_WAY_NEXTSTEP_DE")
        base = {"disk_role": "target", "disk_path": path}
        self.assertEqual(self.outcome(13, dict(base, disk_owner_kind="own", disk_owner="PC\\S"), ""),
                         ("disk_blocked", self.c("DISK_OWN_PROBLEM_DE").replace("{ordner}", folder), nxt, title))
        self.assertEqual(self.outcome(13, dict(base, disk_owner_kind="other", disk_owner="PC01\\Lehrer"), ""),
                         ("disk_blocked", self.c("DISK_OTHER_PROBLEM_DE").replace("{ordner}", folder)
                          .replace("{konto}", "PC01\\Lehrer"), nxt, title))
        unknown = ("disk_blocked", self.c("DISK_UNKNOWN_PROBLEM_DE").replace("{ordner}", folder), nxt, title)
        self.assertEqual(self.outcome(13, dict(base, disk_owner_kind="other", disk_owner=""), ""), unknown,
                         "another account without a readable name is never named")
        self.assertEqual(self.outcome(13, dict(base, disk_owner_kind="unknown"), ""), unknown)
        self.assertEqual(self.outcome(13, {}, "")[1],
                         self.c("DISK_UNKNOWN_PROBLEM_DE").replace("{ordner}", self.c("UNKNOWN_PATH_DE")))

    def test_exit_13_on_the_registered_disk(self):
        path = r"C:\ProgramData\EduBotics\wsl\ext4.vhdx"
        got = self.outcome(13, {"disk_role": "registered", "disk_path": path, "disk_owner_kind": "other"}, "")
        self.assertEqual(got, ("disk_blocked", self.c("REBUILD_NOT_OURS_PROBLEM_DE").replace("{datei}", path),
                               self.c("REBUILD_NOT_OURS_NEXTSTEP_DE"), self.c("DISTRO_SETUP_DIALOG_TITLE_DE")))

    def test_exit_14_names_the_missing_file(self):
        path = r"C:\Users\S\AppData\Local\old\ext4.vhdx"
        self.assertEqual(self.outcome(14, {"disk_role": "registered", "disk_path": path}, ""),
                         ("disk_missing", self.c("DISK_MISSING_PROBLEM_DE").replace("{datei}", path),
                          self.c("DISK_MISSING_NEXTSTEP_DE"), self.c("DISK_MISSING_DIALOG_TITLE_DE")))

    def test_exit_none_and_other_codes(self):
        self.assertEqual(self.outcome(None, {}, ""),
                         ("failed", self.c("IMPORT_NOT_STARTED_PROBLEM_DE"), self.c("IMPORT_NOT_STARTED_NEXTSTEP_DE"),
                          self.c("DISTRO_SETUP_DIALOG_TITLE_DE")))
        for rc in (1, 3, 255):
            self.assertEqual(self.outcome(rc, {}, ""),
                             ("failed", self.c("IMPORT_FAILED_PROBLEM_DE"), self.c("IMPORT_FAILED_NEXTSTEP_DE"),
                              self.c("DISTRO_SETUP_DIALOG_TITLE_DE")))


class ImportRunnerTest(unittest.TestCase):
    """_import_distro_for_this_account: the runner, with a fake subprocess.run."""

    def _make(self, *, rc=0, stdout="", raises=None, script="import.ps1", diag=None):
        rec = types.SimpleNamespace(runs=[], logs=[], statuses=[], warnings=[], errors=[],
                                    keepalive_stops=0, reruns=0, rebuild_prompts=0, in_after=False,
                                    warnings_in_after=[], disk_missing=[])
        diag = diag or tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, diag, True)

        def _run(cmd, **kw):
            rec.runs.append((cmd, kw))
            if raises is not None:
                raise raises
            return types.SimpleNamespace(returncode=rc, stdout=stdout, stderr="")

        def _after(_ms, fn=None, *a):
            if fn is None:
                return
            prev, rec.in_after = rec.in_after, True
            try:
                fn(*a)
            finally:
                rec.in_after = prev

        def _warn(title, body):
            rec.warnings.append((title, body))
            rec.warnings_in_after.append(rec.in_after)

        fake_mb = types.SimpleNamespace(showwarning=_warn,
                                        showerror=lambda *a, **k: rec.errors.append(a))
        ns = _module_namespace(
            subprocess=types.SimpleNamespace(run=_run),
            threading=types.SimpleNamespace(Thread=_SyncThread),
            messagebox=fake_mb,
            docker_manager=types.SimpleNamespace(
                stop_keepalive=lambda: setattr(rec, "keepalive_stops", rec.keepalive_stops + 1)),
            _edubotics_diag_dir=lambda: diag,
        )
        method = _method("_import_distro_for_this_account", ns)
        owner = types.SimpleNamespace(
            _log=rec.logs.append, _set_status=rec.statuses.append,
            _resolve_import_script=lambda: script,
            _import_in_progress=False, _import_completed=False,
            _last_setup_outcome=None, _last_setup_detail=None,
            _run_prerequisite_checks=lambda: setattr(rec, "reruns", rec.reruns + 1),
            _prompt_rebuild_distro=lambda: setattr(rec, "rebuild_prompts", rec.rebuild_prompts + 1),
            _report_distro_disk_missing=lambda path: rec.disk_missing.append(path),
            progress=types.SimpleNamespace(start=lambda *a: None, stop=lambda *a: None),
            root=types.SimpleNamespace(after=_after),
        )
        return method, owner, rec, diag, ns

    def test_success_reruns_the_checks(self):
        method, owner, rec, diag, ns = self._make(rc=0, stdout="   OK: Distro imported\r\n")
        method(owner)
        self.assertEqual(len(rec.runs), 1)
        cmd, kw = rec.runs[0]
        self.assertNotIn("timeout", kw, "an import is never killed mid-copy")
        self.assertEqual(kw.get("encoding"), "utf-8")
        self.assertEqual(kw.get("errors"), "replace")
        self.assertTrue(kw.get("capture_output"))
        self.assertEqual(kw.get("creationflags"), 0x08000000)
        self.assertTrue(owner._import_completed)
        self.assertEqual(owner._last_setup_outcome, "done")
        self.assertEqual(rec.reruns, 1)
        self.assertFalse(owner._import_in_progress)
        self.assertEqual(rec.keepalive_stops, 0, "a plain import of an absent distro has nothing to keep awake")
        self.assertIn(ns["IMPORT_STARTED_DE"], rec.logs)

    def test_the_log_is_written_rotated_and_excerpted(self):
        diag = tempfile.mkdtemp()
        with open(os.path.join(diag, "edubotics_import.log"), "w", encoding="utf-8") as fh:
            fh.write("VORHERIGER VERSUCH\n")
        method, owner, rec, diag, ns = self._make(rc=1, stdout="ZEILE EINS\r\nZEILE ZWEI\r\n", diag=diag)
        method(owner)
        with open(os.path.join(diag, "edubotics_import.prev.log"), encoding="utf-8") as fh:
            self.assertIn("VORHERIGER VERSUCH", fh.read())
        with open(os.path.join(diag, "edubotics_import.log"), encoding="utf-8") as fh:
            self.assertIn("ZEILE ZWEI", fh.read())
        logged = "\n".join(rec.logs)
        self.assertIn("── Einrichtungs-Protokoll ──", logged)
        self.assertIn("ZEILE EINS", logged)
        self.assertNotIn("VORHERIGER VERSUCH", logged)

    def test_a_refusal_is_shown_on_the_tk_thread_and_kept_as_the_outcome(self):
        out = ("EDUBOTICS_REPORT_DISK_ROLE=target\r\n"
               "EDUBOTICS_REPORT_DISK_PATH=C:\\Users\\S\\AppData\\Local\\EduBotics\\wsl\\ext4.vhdx\r\n"
               "EDUBOTICS_REPORT_DISK_OWNER_KIND=other\r\nEDUBOTICS_REPORT_DISK_OWNER=PC01\\Lehrer\r\n")
        method, owner, rec, diag, ns = self._make(rc=13, stdout=out)
        method(owner)
        problem = (ns["DISK_OTHER_PROBLEM_DE"].replace("{ordner}", r"C:\Users\S\AppData\Local\EduBotics\wsl")
                   .replace("{konto}", "PC01\\Lehrer"))
        nxt = ns["DISK_IN_THE_WAY_NEXTSTEP_DE"]
        self.assertEqual(owner._last_setup_outcome, "disk_blocked")
        self.assertEqual(owner._last_setup_detail, (problem, nxt))
        self.assertIn(f"[FEHLER] {problem} {nxt}", rec.logs)
        self.assertEqual(rec.warnings, [(ns["DISTRO_SETUP_DIALOG_TITLE_DE"], f"{problem}\n\n{nxt}")])
        self.assertEqual(rec.warnings_in_after, [True], "every dialog is raised through root.after")
        self.assertEqual(rec.reruns, 0)
        self.assertFalse(owner._import_completed)

    def test_exit_14_goes_to_the_missing_disk_dialog(self):
        path = r"C:\Users\S\AppData\Local\old\ext4.vhdx"
        out = f"EDUBOTICS_REPORT_DISK_ROLE=registered\r\nEDUBOTICS_REPORT_DISK_PATH={path}\r\n"
        method, owner, rec, *_ = self._make(rc=14, stdout=out)
        method(owner, allow_destructive=True)
        self.assertEqual(rec.disk_missing, [path])
        self.assertEqual(rec.warnings, [], "the missing-disk dialog asks; it is not a plain warning")
        self.assertFalse(owner._import_in_progress, "the re-setup it offers must find the runner idle")

    def test_exit_12_opens_the_rebuild_consent(self):
        method, owner, rec, *_ = self._make(rc=12)
        method(owner)
        self.assertEqual(rec.rebuild_prompts, 1)
        self.assertEqual(rec.warnings, [])
        self.assertFalse(owner._import_in_progress, "the consent dialog must find the runner idle")

    def test_the_keepalive_stops_only_for_a_rebuild_or_a_repair(self):
        for kw, stops in (({}, 0), ({"allow_destructive": True}, 1), ({"replace_missing": True}, 1)):
            with self.subTest(**kw):
                method, owner, rec, *_ = self._make(rc=0)
                method(owner, **kw)
                self.assertEqual(rec.keepalive_stops, stops)
                switch = {"allow_destructive": "-AllowDestructiveReimport",
                          "replace_missing": "-ReplaceMissingDisk"}
                for key, flag in switch.items():
                    self.assertEqual(flag in rec.runs[0][0][6], key in kw)

    def test_a_launch_failure_is_not_started(self):
        method, owner, rec, diag, ns = self._make(raises=FileNotFoundError("powershell.exe"))
        method(owner)
        self.assertEqual(owner._last_setup_outcome, "failed")
        self.assertEqual(owner._last_setup_detail, (ns["IMPORT_NOT_STARTED_PROBLEM_DE"],
                                                    ns["IMPORT_NOT_STARTED_NEXTSTEP_DE"]))
        self.assertFalse(owner._import_in_progress)

    def test_the_flag_is_cleared_after_an_unexpected_exception(self):
        method, owner, rec, *_ = self._make(raises=RuntimeError("kaputt"))
        with self.assertRaises(RuntimeError):
            method(owner)
        self.assertFalse(owner._import_in_progress)

    def test_a_second_call_while_one_runs_is_refused(self):
        method, owner, rec, *_ = self._make(rc=0)
        owner._import_in_progress = True
        method(owner)
        self.assertEqual(rec.runs, [])

    def test_a_missing_script_says_so_and_runs_nothing(self):
        method, owner, rec, *_ = self._make(script=None)
        method(owner)
        self.assertEqual(rec.runs, [])
        self.assertTrue(rec.errors)
        self.assertFalse(owner._import_in_progress)

    def test_a_legacy_shared_disk_is_mentioned_once(self):
        progdata = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, progdata, True)
        os.makedirs(os.path.join(progdata, "EduBotics", "wsl"))
        open(os.path.join(progdata, "EduBotics", "wsl", "ext4.vhdx"), "wb").close()
        old = os.environ.get("PROGRAMDATA")
        os.environ["PROGRAMDATA"] = progdata
        try:
            method, owner, rec, diag, ns = self._make(rc=0)
            method(owner)
        finally:
            if old is None:
                os.environ.pop("PROGRAMDATA", None)
            else:
                os.environ["PROGRAMDATA"] = old
        self.assertEqual(rec.logs.count(ns["LEGACY_DISK_INFO_DE"]), 1)


class WslDistroDiskTest(unittest.TestCase):
    """wsl_bridge's disk read (Phase 0 WP-A4): proof-only. Only a file that is
    NOT FOUND is "missing"; a permission or path error is "unknown" — never
    os.path.exists, which hides PermissionError as "not there"."""

    def test_disk_state(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        present = os.path.join(d, "ext4.vhdx")
        open(present, "wb").close()
        self.assertEqual(wsl_bridge.disk_state(present), "present")
        self.assertEqual(wsl_bridge.disk_state(os.path.join(d, "fehlt.vhdx")), "missing")
        self.assertEqual(wsl_bridge.disk_state(os.path.join(d, "nodir", "ext4.vhdx")), "missing")
        self.assertEqual(wsl_bridge.disk_state(""), "unknown")
        if os.name != "nt":
            # Below a regular file: ENOTDIR, which proves nothing about a disk.
            self.assertEqual(wsl_bridge.disk_state(os.path.join(present, "x")), "unknown")

    def test_a_drive_that_does_not_answer_is_unknown(self):
        # The PowerShell twin's Get-Item raises DriveNotFound for a missing drive
        # (Unknown); Windows' own stat reports such a path as not found.
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        target = os.path.join(d, "fehlt", "ext4.vhdx")
        for drive, want in ((os.path.join(d, "kein-laufwerk"), "unknown"), (d, "missing")):
            with self.subTest(drive=drive), \
                    mock.patch.object(wsl_bridge.os.path, "splitdrive", return_value=(drive, "x")):
                self.assertEqual(wsl_bridge.disk_state(target), want)

    def test_no_exists_call_decides(self):
        src = _read(os.path.join(_REPO_ROOT, "gui", "app", "wsl_bridge.py"))
        tree = ast.parse(src)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "disk_state")
        self.assertNotIn("exists", ast.unparse(fn))

    def test_the_disk_path(self):
        p = wsl_bridge.lxss_disk_path
        self.assertEqual(p("\\\\?\\C:\\ProgramData\\EduBotics\\wsl", "ext4.vhdx"),
                         "C:\\ProgramData\\EduBotics\\wsl\\ext4.vhdx")
        self.assertEqual(p("\\\\?\\UNC\\srv\\sh\\a", "ext4.vhdx"), "\\\\srv\\sh\\a\\ext4.vhdx")
        self.assertEqual(p("C:\\a\\b\\", "ext4.vhdx"), "C:\\a\\b\\ext4.vhdx")
        self.assertEqual(p("", "ext4.vhdx"), "")
        # WSL reads an absent VhdFileName as ext4.vhdx and writes it only when a
        # name was given, so an older registration may lack it.
        self.assertEqual(p("C:\\a", ""), "C:\\a\\ext4.vhdx")
        self.assertEqual(p("\\\\?\\C:\\a\\b", " "), "C:\\a\\b\\ext4.vhdx")
        self.assertEqual(p("C:\\a", None), "C:\\a\\ext4.vhdx")
        self.assertEqual(p("   ", ""), "")

    def test_off_windows_the_store_is_unreadable_and_the_state_unknown(self):
        if os.name == "nt":
            self.skipTest("reads the real registry on Windows")
        self.assertEqual(wsl_bridge.distro_disk_state(), ("unknown", ""))


if __name__ == "__main__":
    unittest.main()
