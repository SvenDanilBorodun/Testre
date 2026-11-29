"""Probe (architect A): today's finalize has no -SkipDistroWork; and with the
flag cleared after the verdict a distro-less run still imports. Run in the pwsh
container like probe_delete_branch.py."""
import importlib.util, os, sys, unittest
spec = importlib.util.spec_from_file_location("exe", "/repo/robotis_ai_setup/tests/test_installer_pwsh_executed.py")
exe = importlib.util.module_from_spec(spec); spec.loader.exec_module(exe)
WRAPPER = exe._WRAPPER_PS.replace("[switch]$PostReboot)", "[switch]$PostReboot, [switch]$Skip)").replace(
    "if ($PostReboot) { $splat[\"PostReboot\"] = $true }",
    "if ($PostReboot) { $splat[\"PostReboot\"] = $true }\nif ($Skip) { $splat[\"SkipDistroWork\"] = $true }")
assert WRAPPER != exe._WRAPPER_PS

class ProbeSkip(exe._InstallerSandbox):
    def test_skip_mode_never_touches_a_distro(self):
        sb = self._sandbox(flag="1", flag_age=7200, boot_age=600, hv="true", vfe="true", import_mode="ok", images=True)
        log = os.path.join(sb["logs"], "edubotics_finalize.log"); marker = os.path.join(sb["logs"], "edubotics_finalize.marker")
        r = self._ps("w.ps1", WRAPPER, "-Script", os.path.join(sb["scripts"], "finalize_install.ps1"),
                     "-LogPath", log, "-MarkerPath", marker, "-Skip", env=sb["env"])
        calls = self._calls(sb)
        print("\nrc =", r.returncode, "calls =", calls)
        print("stderr tail:", r.stderr.decode("utf-8", "replace")[-400:])
        self.assertEqual(r.returncode, 0)
        self.assertFalse(any(c.startswith(("--import", "--unregister", "-d ", "--list")) for c in calls), calls)
        self.assertFalse(os.path.exists(sb["flag"]))

if __name__ == "__main__":
    unittest.main()
