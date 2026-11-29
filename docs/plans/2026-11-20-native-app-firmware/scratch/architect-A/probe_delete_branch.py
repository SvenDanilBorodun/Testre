"""Throwaway probe (architect A, 2026-11-25): does TODAY's import delete a disk
that is not its own?  Reuses tests/test_installer_pwsh_executed.py's sandbox and
swaps in a fake wsl whose `--import` behaves like WSL's CreateVhd on an existing
file (ERROR_FILE_EXISTS, nothing created, nothing deleted by WSL itself).

Two harness gaps of the shipped test module had to be patched here, and both
are findings: its Get-Item mock rejects `-Force` (so the importer's
pre-existing-InstallRoot branch has never executed under the mocks), and its
fake wsl ignores the --import target directory entirely.

Run inside a container that has pwsh + python3, repo mounted read-only:
  docker run --rm -v "$PWD":/repo:ro -w /repo/robotis_ai_setup review-pwsh-own:local \
    python3 /repo/docs/plans/2026-11-20-native-app-firmware/scratch/architect-A/probe_delete_branch.py -v
"""
import importlib.util
import os
import sys
import unittest

REPO_TESTS = "/repo/robotis_ai_setup/tests"
spec = importlib.util.spec_from_file_location(
    "exe", os.path.join(REPO_TESTS, "test_installer_pwsh_executed.py"))
exe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exe)

FS_BRANCH = r'''
if args[:1] == ["--import"] and rd("import_mode") == "fs":
    target_dir = args[2].replace("\\", "/")
    target = os.path.join(target_dir, "ext4.vhdx")
    if os.path.exists(target):
        emit("Die Datei ist bereits vorhanden.\r\n"
             "Fehlercode: Wsl/Service/RegisterDistro/ERROR_FILE_EXISTS\r\n")
        sys.exit(255)
    os.makedirs(target_dir, exist_ok=True)
    with open(target, "wb") as fh:
        fh.write(b"NEW-DISK-OF-THE-IMPORTER")
    open(p("registered"), "w").close()
    sys.exit(0)
'''
NEEDLE = 'if args[:1] == ["--import"]:'
assert exe._FAKE_WSL.count(NEEDLE) == 1
FAKE = exe._FAKE_WSL.replace(NEEDLE, FS_BRANCH + NEEDLE)

OLD_GETITEM = "param([Parameter(Position = 0)][string[]]$Path, [string[]]$LiteralPath)\n    Microsoft.PowerShell.Management\\Get-Item @PSBoundParameters -Force"
NEW_GETITEM = ("param([Parameter(Position = 0)][string[]]$Path, [string[]]$LiteralPath, [switch]$Force)\n"
               "    $null = $PSBoundParameters.Remove('Force')\n"
               "    Microsoft.PowerShell.Management\\Get-Item @PSBoundParameters -Force")
assert exe._WRAPPER_PS.count(OLD_GETITEM) == 1, "Get-Item mock moved"
WRAPPER = exe._WRAPPER_PS.replace(OLD_GETITEM, NEW_GETITEM)
FOREIGN = b"OTHER-ACCOUNTS-DATASETS-AND-CALIBRATION"


class ProbeDeleteBranch(exe._InstallerSandbox):

    def _fs_sandbox(self, **kw):
        sb = self._sandbox(import_mode="fs", **kw)
        with open(os.path.join(sb["base"], "bin", "wsl"), "w") as fh:
            fh.write(f"#!{sys.executable}\n{FAKE}\n")
        root = os.path.join(sb["env"]["ProgramData"], "EduBotics", "wsl")
        os.makedirs(root)
        self.vhdx = os.path.join(root, "ext4.vhdx")
        with open(self.vhdx, "wb") as fh:
            fh.write(FOREIGN)
        return sb

    def _disk_after(self):
        if not os.path.exists(self.vhdx):
            return None
        with open(self.vhdx, "rb") as fh:
            return fh.read()

    def test_A_finalize_on_a_second_account_keeps_the_other_accounts_disk(self):
        """Sequence A: this account has no registration, another account's
        disk sits at the shared default InstallRoot, finalize runs."""
        sb = self._fs_sandbox(flag=None, boot_age=600, hv="true", vfe="true")
        log = os.path.join(sb["logs"], "edubotics_finalize.log")
        marker = os.path.join(sb["logs"], "edubotics_finalize.marker")
        r = self._ps("wrapper.ps1", WRAPPER, "-Script",
                     os.path.join(sb["scripts"], "finalize_install.ps1"),
                     "-LogPath", log, "-MarkerPath", marker, env=sb["env"])
        transcript = open(log, encoding="utf-8", errors="replace").read() if os.path.exists(log) else ""
        mark = open(marker, encoding="utf-8-sig").read() if os.path.exists(marker) else ""
        print("\n[A] finalize rc =", r.returncode)
        print("[A] wsl calls  =", self._calls(sb))
        print("[A] ERROR_FILE_EXISTS echoed:", "ERROR_FILE_EXISTS" in transcript)
        print("[A] triad shown:", "Antivirus-Ausnahme" in transcript)
        print("[A] marker     =", mark.replace("\n", " | "))
        print("[A] disk after =", self._disk_after())
        self.assertEqual(self._disk_after(), FOREIGN, "the other account's disk was deleted")

    def test_B_installer_step4_keeps_the_other_accounts_disk(self):
        """Sequence B: the installer's Step 4 (-AllowDestructiveReimport)."""
        sb = self._fs_sandbox(flag=None, boot_age=600, hv="true", vfe="true")
        r = self._ps("wrapper.ps1", WRAPPER, "-Script",
                     os.path.join(sb["scripts"], "import_edubotics_wsl.ps1"),
                     "-Destructive", env=sb["env"])
        out = r.stdout.decode("utf-8", "replace")
        print("\n[B] stdout tail =", out[-900:])
        print("[B] import rc  =", r.returncode)
        print("[B] wsl calls  =", self._calls(sb))
        print("[B] disk after =", self._disk_after())
        self.assertEqual(self._disk_after(), FOREIGN, "the other account's disk was deleted")

    def test_C_classifier_calls_error_file_exists_nothing(self):
        """Research 03 (f): Get-WslFailureClass returns "" for the
        RegisterDistro/ERROR_FILE_EXISTS text; the Python twin agrees."""
        text = ("Die Datei ist bereits vorhanden.\r\n"
                "Fehlercode: Wsl/Service/RegisterDistro/ERROR_FILE_EXISTS\r\n")
        body = ("param([string]$Helper, [string]$Text)\n. $Helper\n"
                "'{0}|{1}' -f (Get-WslFailureClass -Text $Text), (Get-WslFailureCode -Text $Text)\n")
        r = self._ps("cls.ps1", body, "-Helper", exe._VIRT_PS1, "-Text", text)
        got = r.stdout.decode().strip()
        sys.path.insert(0, "/repo/robotis_ai_setup")
        from gui.app import wsl_bridge
        print("\n[C] ps1 class|code =", got, " python twin =", wsl_bridge.classify_wsl_failure(text))
        self.assertEqual(got, "|ERROR_FILE_EXISTS")


if __name__ == "__main__":
    unittest.main()
