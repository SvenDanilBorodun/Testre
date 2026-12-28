# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The installer for every account of a PC, on a small app (spec C, C7-01; acceptance 2, 6, 15): as an administrator, in
``.github/workflows/native-build.yml``. What it shares with the one for an account is ``test_installer.py``'s."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent / "tools"), str(Path(__file__).resolve().parents[1] / "host"),
                str(Path(__file__).resolve().parents[1] / "engine"), str(Path(__file__).resolve().parents[1] / "sandbox")]
import boxes  # noqa: E402
import process_tree  # noqa: E402
import small_app  # noqa: E402
from edubotics_host import texts_de  # noqa: E402
from edubotics_proc import kit_calib, sandbox  # noqa: E402

pytestmark = pytest.mark.elevated
WITHIN_S = 300.0
POLICY = r"SOFTWARE\Policies\EduBotics"
UNINSTALL = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{AC613CC6-06D4-4FAE-8F42-92EF4F5FDE42}_is1"
START_MENU = Path(os.environ.get("ProgramData", "/"), "Microsoft/Windows/Start Menu/Programs")


class Pc:
    place = Path(os.environ.get("ProgramFiles", "/"), "EduBotics Station")
    common = Path(os.environ.get("ProgramData", "/"), "EduBoticsStation")
    setups = Path(os.environ.get("EDUBOTICS_SETUPS", ""))

    def install(self, name: str, ends_with: int = 0, kind: str = "Machine") -> str:
        log = Path(os.environ["TEMP"], f"machine-{name}-{time.monotonic_ns()}.log")
        code = subprocess.run([str(self.setups / name / f"EduBotics_Setup_{kind}.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", f"/LOG={log}"],
                              timeout=WITHIN_S).returncode
        said = log.read_text("utf-8-sig", "replace")
        assert code == ends_with, f"{name} ended with {code}\n{said[-6000:]}"
        return said

    def uninstall(self) -> None:
        process = subprocess.Popen([str(self.place / "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
        assert process.wait(WITHIN_S) == 0
        end = time.monotonic() + WITHIN_S
        while process_tree.pids_of(process.pid):       # it goes on in a copy of itself
            assert time.monotonic() < end, "the uninstaller does not end"
            time.sleep(0.05)
        assert not self.place.exists(), "the program is still there"


def value(key: str, name: str):
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as opened:
            return winreg.QueryValueEx(opened, name)[0]
    except FileNotFoundError:
        return None


def lists_of(path: Path, wanted: str) -> tuple:
    """``(what lies on the path, what ``wanted`` is)``, both in the words Windows itself writes for them."""
    script = ("$kind = if (Test-Path -PathType Container -LiteralPath $args[0]) { 'DirectorySecurity' } else { 'FileSecurity' };"
              "$parts = [Security.AccessControl.AccessControlSections]'Owner,Access'; $is = Get-Acl -LiteralPath $args[0];"
              "$should = New-Object \"Security.AccessControl.$kind\"; $should.SetSecurityDescriptorSddlForm($args[1]);"
              "$is.GetSecurityDescriptorSddlForm($parts); $should.GetSecurityDescriptorSddlForm($parts)")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", f"& {{ {script} }} '{path}' '{wanted}'"], capture_output=True, text=True, check=True, timeout=60)
    is_, should = done.stdout.replace("D:PAI(", "D:P(").split()             # „auto-inherited“ is a note of Windows', no right
    return is_, should


@pytest.fixture
def pc():
    ours = Pc()
    yield ours
    if (ours.place / "unins000.exe").exists():
        ours.uninstall()
    shutil.rmtree(ours.place, ignore_errors=True)
    shutil.rmtree(ours.common, ignore_errors=True)


def test_the_it_installs_updates_and_removes_it(pc):
    import winreg

    pc.install("4.0.0")
    assert (pc.place / "current.txt").read_text() == "4.0.0\n" and value(UNINSTALL, "DisplayName") == texts_de.APP_DE
    assert (START_MENU / f"{texts_de.APP_DE}.lnk").is_file() and (START_MENU / f"{texts_de.APP_DE} prüfen.lnk").is_file()
    assert value(POLICY, "UpdateMode") == "managed"
    kit = pc.common / "kit"
    for path, wanted in ((pc.common, kit_calib.KIT_ROOT_SDDL), (kit, kit_calib.KIT_ROOT_SDDL), (kit / "calib", kit_calib.KIT_CALIB_SDDL),
                         *((kit / name, kit_calib.KIT_FILE_SDDL) for name in kit_calib.KIT_FILES)):
        is_, should = lists_of(path, wanted)
        assert is_ == should, path
    given = subprocess.run(["icacls.exe", str(pc.place / "app-4.0.0" / "sandbox")], capture_output=True, text=True, check=True).stdout
    assert sandbox.package_sid() in given or "EduBotics.Station.Sandbox" in given, given

    (kit / "calib" / "S-1-5-21-1-2-3-1001").mkdir()
    (kit / "calib" / "S-1-5-21-1-2-3-1001" / "arm_check.json").write_text("{}")
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY, 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as key:
        winreg.SetValueEx(key, "DataRoot", 0, winreg.REG_SZ, r"D:\EduBotics\%USERNAME%")
    try:
        pc.install("4.0.1")
        assert (pc.place / "current.txt").read_text() == "4.0.1\n" and (kit / "calib" / "S-1-5-21-1-2-3-1001" / "arm_check.json").is_file()
        pc.uninstall()
        assert (kit / "calib").is_dir(), "nobody was asked, so the calibrations stay"
        assert value(POLICY, "UpdateMode") is None and value(POLICY, "DataRoot"), "what the IT wrote is the IT's"
        assert not (START_MENU / f"{texts_de.APP_DE} prüfen.lnk").exists() and value(UNINSTALL, "DisplayName") is None
    finally:
        with contextlib.suppress(OSError):
            winreg.DeleteKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY, winreg.KEY_WOW64_64KEY)


def test_a_first_version_that_does_not_work_leaves_neither_program_nor_folder(pc):
    said = pc.install("broken", ends_with=10)
    assert small_app.SAYS_DE in said and not pc.common.exists() and value(UNINSTALL, "DisplayName") is None
    assert not pc.place.exists(), list(pc.place.rglob("*"))[:5]


def test_a_robot_folder_somebody_holds_stops_it_with_the_sentence_that_helps(pc):
    """Acceptance 15's last part. A folder a user made is moved aside; one he has open cannot be."""
    pc.common.mkdir()
    subprocess.run(["icacls.exe", str(pc.common), "/setowner", "*S-1-5-32-545"], check=True, capture_output=True)      # Users: anybody's
    held = open(pc.common / "held", "w")
    try:
        said = pc.install("4.0.0", ends_with=10)
    finally:
        held.close()
    assert kit_calib.IN_THE_WAY_DE.split("„")[0] in said
    assert not pc.place.exists() and not (pc.common / "kit").exists()


def test_the_one_for_an_account_gives_way(pc):
    pc.install("4.0.0")
    said = pc.install("4.0.1", ends_with=7, kind="User")
    assert texts_de.INSTALLER_DE["for all is there"].split(".")[0] in said


def test_an_account_that_has_it_for_himself_is_named_before_it_is_installed_for_all(pc):
    """That account would go on with its own version and its own calibration of the robot."""
    assert texts_de.INSTALLER_DE["for one is there"].split(".")[0] not in pc.install("4.0.0")
    profile = Path(os.environ["PUBLIC"]).parent / "eb-probe"
    pointer = profile / "AppData/Local/Programs/EduBotics Station/current.txt"
    pointer.parent.mkdir(parents=True)
    pointer.write_text("4.0.0")
    try:
        assert texts_de.INSTALLER_DE["for one is there"].split(".")[0] in pc.install("4.0.1"), "a silent one says it in its log and goes on"
    finally:
        shutil.rmtree(profile)


@pytest.mark.parametrize("state, ends_with", [(1, 7), (2, 7), (0, 0)])
def test_where_smart_app_control_may_stop_it_an_unsigned_one_is_not_installed(pc, state, ends_with):
    """The number is Windows 11's own; whether a real one writes it where it is on, only a school PC shows."""
    import winreg

    from edubotics_host import smart_app_control as sac

    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, sac.KEY, 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY) as key:
        try:
            before = winreg.QueryValueEx(key, sac.NAME)[0]
        except FileNotFoundError:
            before = None
        winreg.SetValueEx(key, sac.NAME, 0, winreg.REG_DWORD, state)
        try:
            said = pc.install("4.0.0", ends_with=ends_with)
        finally:
            winreg.DeleteValue(key, sac.NAME) if before is None else winreg.SetValueEx(key, sac.NAME, 0, winreg.REG_DWORD, before)
    assert (texts_de.SAC_BLOCKS_PILOT_DE in said) is (ends_with == 7) and (pc.place / "current.txt").exists() is (ends_with == 0)


@pytest.mark.parametrize("data_root", ["", r"D:\EduBotics\%USERNAME%"])
def test_a_removal_says_which_recordings_stay_and_where(pc, data_root):
    """Those of the other accounts, and all of them where the IT has named a folder: „wurde erfolgreich entfernt“ was the only word (the check
    of 2026-12-28)."""
    import winreg

    pc.install("4.0.0")
    own = Path(os.environ["LOCALAPPDATA"], "EduBoticsStation")
    probes = [Path(os.environ["PUBLIC"]).parent / f"eb-probe-{number:02}" for number in range(12)]                 # a computer room
    theirs = [probe / "AppData" / "Local" / "EduBoticsStation" for probe in probes]
    for folder in (own, *theirs):
        (folder / "datasets").mkdir(parents=True, exist_ok=True)
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY, 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as key:
        if data_root:
            winreg.SetValueEx(key, "DataRoot", 0, winreg.REG_SZ, data_root)
        process = subprocess.Popen([str(pc.place / "unins000.exe"), "/NORESTART"])
        try:
            said = boxes.answer_all(lambda: process_tree.pids_of(process.pid), lambda text: boxes.YES if "entfernen" in text else boxes.NO if "?" in text else boxes.OK)
        finally:
            process_tree.end(process.pid)
            if data_root:
                winreg.DeleteValue(key, "DataRoot")
            for probe in probes:
                shutil.rmtree(probe)
            shutil.rmtree(own)
    print(*said, sep="\n")
    asked = [text for text in said if texts_de.INSTALLER_DE["delete data"].split("?")[0] in text]
    stays = [text for text in said if texts_de.INSTALLER_DE["these stay"].split(".")[0] in text]
    assert len(stays) == 1 and str(own) in stays[0] and data_root in stays[0]
    assert sum(str(folder) in stays[0] for folder in theirs) == 10 and stays[0].endswith(f"{texts_de.INSTALLER_DE['and more']} 2"), stays[0]
    assert [str(own) in text for text in asked] == ([] if data_root else [True]), "where the IT has them nothing is asked that would be untrue"


@pytest.mark.parametrize("button", [boxes.NO, boxes.YES])
def test_the_one_for_an_account_asks_whose_it_is_when_an_administrator_opens_it(pc, button):
    """„Als Administrator ausführen“ with the IT's password: the IT's account got it, and the teacher found no icon."""
    process = subprocess.Popen([str(pc.setups / "4.0.0" / "EduBotics_Setup_User.exe"), "/NORESTART"])
    try:
        said = " ".join(boxes.answer(lambda: process_tree.pids_of(process.pid), button, enter=boxes.NO).split())
        assert texts_de.INSTALLER_DE["as admin"].split(".")[0] in said and os.environ["USERNAME"].lower() in said.lower()
        if button == boxes.NO:
            assert process.wait(WITHIN_S) != 0 and not Path(os.environ["LOCALAPPDATA"], "Programs", "EduBotics Station").exists()
        else:
            end = time.monotonic() + WITHIN_S
            while not boxes.windows_of(process_tree.pids_of(process.pid), "TWizardForm"):
                assert time.monotonic() < end, "it does not go on"
                time.sleep(0.1)
    finally:
        process_tree.end(process.pid)


def test_the_one_for_an_account_is_not_for_windows_own(pc):
    """SYSTEM got the app into C:\\Windows, for nobody (the check of 2026-12-28)."""
    log = Path(os.environ["TEMP"], "system-user.log")
    task = "EduBotics-User-as-SYSTEM"
    subprocess.run(["schtasks.exe", "/Create", "/F", "/RU", "SYSTEM", "/SC", "ONCE", "/ST", "00:00", "/TN", task,
                    "/TR", f'"{pc.setups / "4.0.0" / "EduBotics_Setup_User.exe"}" /VERYSILENT /SUPPRESSMSGBOXES /LOG="{log}"'], check=True, capture_output=True)
    try:
        subprocess.run(["schtasks.exe", "/Run", "/TN", task], check=True, capture_output=True)
        end = time.monotonic() + WITHIN_S
        while "Log closed." not in (said := log.read_text("utf-8-sig", "replace") if log.exists() else ""):
            assert time.monotonic() < end, said[-3000:]
            time.sleep(0.5)
    finally:
        subprocess.run(["schtasks.exe", "/Delete", "/F", "/TN", task], capture_output=True)
    assert texts_de.INSTALLER_DE["no person"].split(".")[0] in said
    assert not list(Path(os.environ["SystemRoot"]).glob("S*/config/systemprofile/AppData/Local/Programs/EduBotics Station/app-*"))


def test_a_program_of_the_it_installs_it_without_a_desktop(pc):
    """As SYSTEM, which has no desktop and no profile of a person: Intune and its like."""
    log = Path(os.environ["TEMP"], "system.log")
    task = "EduBotics-as-SYSTEM"
    setup = pc.setups / "4.0.0" / "EduBotics_Setup_Machine.exe"
    subprocess.run(["schtasks.exe", "/Create", "/F", "/RU", "SYSTEM", "/SC", "ONCE", "/ST", "00:00", "/TN", task,
                    "/TR", f'"{setup}" /VERYSILENT /SUPPRESSMSGBOXES /LOG="{log}"'], check=True, capture_output=True)
    try:
        subprocess.run(["schtasks.exe", "/Run", "/TN", task], check=True, capture_output=True)
        end = time.monotonic() + WITHIN_S
        while not (pc.place / "current.txt").exists():
            assert time.monotonic() < end, log.read_text("utf-8-sig", "replace")[-4000:] if log.exists() else "it did not start"
            time.sleep(0.5)
        time.sleep(3)
    finally:
        subprocess.run(["schtasks.exe", "/Delete", "/F", "/TN", task], capture_output=True)
    assert (pc.common / "kit" / "calib").is_dir()
