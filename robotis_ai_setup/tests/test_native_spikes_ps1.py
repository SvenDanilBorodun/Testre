# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The PowerShell of ``native/`` (spec B, B04 acceptance 2).

Windows PowerShell 5.1 reads a script without a UTF-8 BOM in the system code page (the repo's
``powershell-encoding`` job explains the cost), and ``.gitattributes`` checks every ``*.ps1`` out
with CRLF. The spec's acceptance says "CRLF in the index"; under ``*.ps1 text eol=crlf`` git stores
the BLOB normalised to LF (``i/lf``) and writes CRLF to the working tree (``w/crlf``) — exactly what
every other ``.ps1`` of the repository shows — so the test holds the attribute, the working tree and
the normalised index (and the BOM in the blob). It also holds the harness to its credentials rules:
the passwords never reach an output, a file or a command line, the tasks never run elevated, and
the repository's own PowerShell guards pass over these scripts too (they scan only
``robotis_ai_setup`` and ``physical_ai_tools`` themselves).
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest


def _read(path, encoding="utf-8"):
    with open(path, encoding=encoding) as fh:
        return fh.read()


_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_NATIVE = os.path.join(_REPO, "native")
_HARNESS = os.path.join(_NATIVE, "spikes", "windows", "run_as_standard_user.ps1")
_KIT = os.path.join(_NATIVE, "spikes", "windows", "schoolpc", "run_all.ps1")
BOM = b"\xef\xbb\xbf"


def _ps1_files():
    """Ours: what npm put beside the lessons (``native/tests/e2e``) is Playwright's."""
    found = glob.glob(os.path.join(_NATIVE, "**", "*.ps1"), recursive=True)
    return sorted(path for path in found if "node_modules" not in path.split(os.sep))


def _rel(path):
    return os.path.relpath(path, _REPO).replace(os.sep, "/")


def _git(*args):
    return subprocess.run(["git", "-C", _REPO, *args], capture_output=True, text=True)


def _in_git_checkout():
    try:
        return _git("rev-parse", "--is-inside-work-tree").stdout.strip() == "true"
    except OSError:
        return False


def _code_lines(path):
    """The script's lines without comments (a ``#`` line, and the text after `` # `` outside quotes
    is good enough for these two scripts, which keep comments on lines of their own or at the end)."""
    with open(path, encoding="utf-8-sig") as fh:
        for n, line in enumerate(fh, 1):
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            yield n, line.rstrip("\r\n")


class EveryNativePs1IsBomAndCrlf(unittest.TestCase):
    def test_there_are_scripts(self):
        self.assertGreaterEqual(len(_ps1_files()), 2)

    def test_working_tree_starts_with_the_bom_and_is_crlf(self):
        for path in _ps1_files():
            with self.subTest(file=_rel(path)):
                with open(path, "rb") as fh:
                    data = fh.read()
                self.assertTrue(data.startswith(BOM), "no UTF-8 BOM")
                self.assertNotIn(b"\n", data.replace(b"\r\n", b""), "a line ends in a bare LF")
                data.decode("utf-8")

    @unittest.skipUnless(_in_git_checkout(), "not a git checkout (an archive extract)")
    def test_git_checks_them_out_crlf_and_keeps_the_bom(self):
        for path in _ps1_files():
            rel = _rel(path)
            with self.subTest(file=rel):
                eol = _git("ls-files", "--eol", "--", rel).stdout.split()
                self.assertTrue(eol, f"{rel} is not tracked")
                index, worktree, attr = eol[0], eol[1], " ".join(eol[2:-1])
                self.assertEqual(attr, "attr/text eol=crlf")
                self.assertEqual(worktree, "w/crlf")
                self.assertEqual(index, "i/lf", "git normalises a text file to LF in the index")
                blob = subprocess.run(["git", "-C", _REPO, "show", f":{rel}"], capture_output=True).stdout
                self.assertTrue(blob.startswith(BOM), "the BOM must be in the committed blob")


class TheHarnessKeepsItsCredentials(unittest.TestCase):
    PASSWORD_VARS = re.compile(r"\$(pw|Password|passwords)\b", re.IGNORECASE)
    ALLOWED = (
        re.compile(r"^\s*\$pw = New-SpikePassword\s*$"),
        re.compile(r"^\s*if \(\$env:GITHUB_ACTIONS -eq 'true'\) \{ Write-Output \"::add-mask::\$pw\" \}\s*$"),
        re.compile(r"^\s*\$passwords\[\$name\] = \$pw\s*$"),
        re.compile(r"^\s*\$secure = ConvertTo-SecureString -String \$pw -AsPlainText -Force\s*$"),
        re.compile(r"^\s*\$passwords = @\{\}\s*$"),
        re.compile(r"^\s*\$passwords\.Clear\(\)\s*$"),
        re.compile(r"^function Start-SpikeTask\(.*\[string\]\$Password,.*\{\s*$"),
        re.compile(r"^\s*-User \$User -Password \$Password -RunLevel Limited -Force -ErrorAction Stop \| Out-Null\s*$"),
        re.compile(r"^\s*\$started = Start-SpikeTask \$task 'ebspike1' \$passwords\['ebspike1'\] .*$"),
        re.compile(r"^\s*\$cStarted = Start-SpikeTask \(\$task \+ '-companion'\) \$companion\.user "
                   r"\$passwords\[\$companion\.user\] .*$"),
    )

    def test_a_password_appears_only_where_it_is_made_masked_and_handed_to_the_task_scheduler(self):
        offenders = []
        for n, line in _code_lines(_HARNESS):
            if self.PASSWORD_VARS.search(line) and not any(p.match(line) for p in self.ALLOWED):
                offenders.append(f"{n}: {line.strip()}")
        self.assertEqual(offenders, [])

    def test_the_password_alphabet_survives_the_mask_command(self):
        # CI-17: the runner unescapes %25, %0D and %0A in a command's data, so a password holding "%"
        # could register a different mask; "$", a backtick and a quote would bend PowerShell's string.
        m = re.search(r"\$sets = @\(([^)]*)\)", _read(_HARNESS, "utf-8-sig"))
        self.assertIsNotNone(m)
        sets = re.findall(r"'([^']*)'", m.group(1))
        self.assertEqual(len(sets), 4)
        self.assertTrue(all(sets), "every class has characters")
        for forbidden in "%$`\"\\' \t\r\n:,":
            with self.subTest(char=forbidden):
                self.assertNotIn(forbidden, "".join(sets))
        self.assertTrue(set(sets[3]) and not set(sets[3]) & set("".join(sets[:3])), "a symbol class of its own")

    def test_the_mask_comes_before_any_other_use(self):
        lines = [line for _n, line in _code_lines(_HARNESS)]
        made = next(i for i, ln in enumerate(lines) if "$pw = New-SpikePassword" in ln)
        mask = next(i for i, ln in enumerate(lines) if "::add-mask::$pw" in ln)
        others = [i for i, ln in enumerate(lines) if "$pw" in ln and i not in (made, mask)]
        self.assertEqual(mask, made + 1)
        self.assertTrue(all(i > mask for i in others))

    def test_no_password_on_a_command_line_or_in_a_transcript(self):
        text = _read(_HARNESS, "utf-8-sig")
        for forbidden in ("schtasks", "/RP", "Start-Transcript", "Set-PSDebug", "net user", "Export-Clixml"):
            self.assertNotIn(forbidden, text)

    def test_tasks_run_limited_with_a_password_logon(self):
        text = _read(_HARNESS, "utf-8-sig")
        self.assertIn("-RunLevel Limited", text)
        self.assertNotIn("RunLevel Highest", text)
        self.assertRegex(text, r"Register-ScheduledTask [^\n]*\n[^\n]*-User \$User -Password \$Password")

    def test_tasks_run_at_normal_priority(self):
        # Task Scheduler's default priority 7 is BELOW_NORMAL with low I/O and memory priority, inherited by
        # every child: in sandbox run 48867783949 S3's tick and both its loads ran at one priority. 4 is
        # NORMAL_PRIORITY_CLASS with normal I/O and memory priority, what a student's own process has.
        code = "\n".join(line for _n, line in _code_lines(_HARNESS))
        statements = re.findall(r"New-ScheduledTaskSettingsSet (?:[^\n]*`\n)*[^\n]*", code)
        self.assertEqual(len(statements), 1)
        self.assertRegex(statements[0], r"(?<![\w-])-Priority 4(?!\d)")
        self.assertIn("-Settings $settings", code)

    def test_users_are_removed_in_a_finally(self):
        text = _read(_HARNESS, "utf-8-sig")
        self.assertRegex(text, r"\} finally \{\s*\n(?:.*\n){0,6}?\s*foreach \(\$name in \$Users\) \{ Remove-SpikeUser \$name \}")


class PowerShellHygiene(unittest.TestCase):
    def test_continue_never_a_file_level_stop(self):
        for path in _ps1_files():
            with self.subTest(file=_rel(path)):
                text = _read(path, "utf-8-sig")
                self.assertIn("$ErrorActionPreference = 'Continue'", text)
                self.assertNotRegex(text, r"(?m)^\s*\$ErrorActionPreference\s*=\s*['\"]Stop['\"]")

    def test_every_native_call_is_followed_by_its_exit_code_check(self):
        # icacls and tar change files; the very next line judges $LASTEXITCODE (EAP Continue never throws).
        seen = set()
        for path in _ps1_files():
            lines = _read(path, "utf-8-sig").splitlines()
            calls = [i for i, line in enumerate(lines) if re.search(r"& (icacls|tar)\.exe ", line)]
            seen.update({path} if calls else ())
            for i in calls:
                with self.subTest(file=_rel(path), line=i + 1):
                    self.assertRegex(lines[i + 1], r"^\s*if \(\$LASTEXITCODE -ne 0\) \{ throw ")
        self.assertLessEqual({_HARNESS, _KIT}, seen, "both scripts unpack the interpreter with tar.exe")

    def test_the_kit_refuses_an_administrator(self):
        text = _read(_KIT, "utf-8-sig")
        self.assertIn("S-1-5-32-544", text)
        self.assertRegex(text, r"if \(Test-AdminAccount\) \{[^}]*exit 2")
        self.assertNotIn("RunAs", text)
        self.assertNotIn("-Verb", text)


class TheRepositorysPowerShellGuardsPassOverTheseScripts(unittest.TestCase):
    """``.github/scripts/ps_*.py`` scan ``robotis_ai_setup``/``physical_ai_tools`` only; run them over a
    scratch tree holding copies of the native scripts (``PS_LINT_ROOT``), read-only use."""

    GUARDS = ("ps_native_stderr_lint.py", "ps_readiness_retry_lint.py", "ps_temp_cmdlet_lint.py",
              "ps_cleanup_exit_guard.py", "ps_temp_path_normalize_lint.py")

    def test_every_guard_is_clean(self):
        scratch = tempfile.mkdtemp(prefix="native-ps-guards-")
        try:
            for sub in ("robotis_ai_setup", "physical_ai_tools"):
                dst = os.path.join(scratch, sub, "native_spikes")
                os.makedirs(dst)
                for path in _ps1_files():
                    shutil.copy(path, os.path.join(dst, os.path.basename(path)))
            for guard in self.GUARDS:
                script = os.path.join(_REPO, ".github", "scripts", guard)
                with self.subTest(guard=guard):
                    self.assertTrue(os.path.isfile(script))
                    env = dict(os.environ, PS_LINT_ROOT=scratch)
                    res = subprocess.run([sys.executable, script], capture_output=True, text=True, env=env,
                                         cwd=scratch, timeout=120)
                    self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                    self.assertNotIn("::error", res.stdout)
                    self.assertNotIn("::warning", res.stdout)
        finally:
            shutil.rmtree(scratch, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
