# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The installer for one account and the launcher, on a small app (spec C, C7-01; ``tools/small_app.py`` builds the setups): as a standard
user on a desktop, in ``.github/workflows/native-build.yml``. The installer for a whole PC is ``test_installer_machine.py``'s."""

from __future__ import annotations

import contextlib
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent / "tools"), str(Path(__file__).resolve().parents[1] / "host"),
                str(Path(__file__).resolve().parents[1] / "engine")]
import boxes  # noqa: E402
import process_tree  # noqa: E402
import small_app  # noqa: E402
import wizard  # noqa: E402
from edubotics_host import texts_de  # noqa: E402
from edubotics_proc import sandbox  # noqa: E402

pytestmark = pytest.mark.installer
WITHIN_S = 180.0
KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{AC613CC6-06D4-4FAE-8F42-92EF4F5FDE42}_is1"


class Pc:
    """This account: what is installed, and what a person does with it."""

    def __init__(self, place: Path) -> None:
        self.place = place
        self.data = Path(os.environ["LOCALAPPDATA"], "EduBoticsStation")
        self.setups = Path(os.environ["EDUBOTICS_SETUPS"])
        self.started: list = []

    def setup(self, name: str, *more) -> subprocess.Popen:
        log = self.data.parent / "Temp" / f"setup-{name}-{time.monotonic_ns()}.log"
        process = subprocess.Popen([str(self.setups / name / "EduBotics_Setup_User.exe"), *(more or ("/VERYSILENT", "/SUPPRESSMSGBOXES")), "/NORESTART",
                                    f"/DIR={self.place}", f"/LOG={log}"])
        process.log = log
        return process

    def install(self, name: str, ends_with: int = 0) -> str:
        process = self.setup(name)
        code = process.wait(WITHIN_S)
        said = process.log.read_text("utf-8-sig", "replace")
        assert code == ends_with, f"{name} ended with {code}\n{said[-6000:]}"
        return said

    def current(self) -> str:
        with contextlib.suppress(FileNotFoundError):
            text = (self.place / "current.txt").read_text("ascii")
            assert text.endswith("\n") and text.strip(), text
            return text.strip()
        return ""

    def versions(self) -> list:
        return sorted(path.name for path in self.place.glob("app-*"))

    def journal(self) -> list:
        file = self.data / "small-app.jsonl"
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def click(self) -> subprocess.Popen:
        """What the icon starts; it is ended with the test, whatever comes of it."""
        self.started.append(subprocess.Popen([str(self.place / "EduBotics.exe")]))
        return self.started[-1]

    def start(self) -> subprocess.Popen:
        """A click on the icon; the app runs when this is over."""
        before = len(self.journal())
        with contextlib.suppress(FileNotFoundError):
            (self.data / "small-app.end").unlink()
        launcher = self.click()
        self.until(lambda: len(self.journal()) > before, "the app did not start")
        return launcher

    def end(self, code: int = 0) -> None:
        (self.data / "small-app.end").write_text(str(code))

    def starts(self) -> str:
        """Which version a click brings; it is closed again."""
        launcher = self.start()
        self.end()
        assert launcher.wait(WITHIN_S) == 0
        return self.journal()[-1]["app"]

    def uninstall(self, *how) -> int:
        """The uninstaller ends early and goes on in a copy of itself, which asks for the recordings last."""
        process = subprocess.Popen([str(self.place / "unins000.exe"), *(how or ("/VERYSILENT", "/SUPPRESSMSGBOXES")), "/NORESTART"])
        code = process.wait(WITHIN_S)
        self.until(lambda: not process_tree.pids_of(process.pid), "the uninstaller does not end", WITHIN_S)
        return code

    def record(self) -> dict:
        """Two recordings of a pupil, as files of the account's folder: name -> what stands in it."""
        for number in (1, 2):
            take = self.data / "datasets" / f"würfel-{number}" / "videos" / "episode.mp4"
            take.parent.mkdir(parents=True)
            take.write_bytes(os.urandom(5000))
        return self.recordings()

    def recordings(self) -> dict:
        return {path.relative_to(self.data).as_posix(): path.read_bytes() for path in (self.data / "datasets").rglob("*") if path.is_file()}

    def value(self, name: str):
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
                return winreg.QueryValueEx(key, name)[0]
        except FileNotFoundError:
            return None

    @staticmethod
    def until(holds, else_: str, within_s: float = 60.0) -> None:
        end = time.monotonic() + within_s
        while not holds():
            assert time.monotonic() < end, else_
            time.sleep(0.05)


@pytest.fixture
def pc():
    ours = Pc(Path(os.environ["LOCALAPPDATA"], "Programs", "EduBotics Station"))
    yield ours
    if ours.data.exists():
        ours.end()
    for process in ours.started:
        process_tree.end(process.pid)
        process.wait(30)
    if (ours.place / "unins000.exe").exists():
        ours.uninstall()
    shutil.rmtree(ours.place, ignore_errors=True)
    shutil.rmtree(ours.data, ignore_errors=True)


# ── the ordinary way ─────────────────────────────────────────────────────────────────────────────────────────

def test_a_teacher_installs_starts_and_removes_it(pc):
    said = pc.install("4.0.0")
    assert "Fenster: in Ordnung" in said and "größer" in said, "what the self-test says is in the setup's log, umlauts too"
    assert (pc.current(), pc.versions()) == ("4.0.0", ["app-4.0.0"])
    assert (pc.value("DisplayName"), pc.value("DisplayVersion"), pc.value("Publisher")) == (texts_de.APP_DE, "4.0.0", "EduBotics")
    links = [folder / f"{texts_de.APP_DE}.lnk" for folder in (Path(os.environ["USERPROFILE"], "Desktop"),
                                                             Path(os.environ["APPDATA"], "Microsoft/Windows/Start Menu/Programs"))]
    assert all(link.is_file() for link in links)
    assert pc.starts() == "app-4.0.0"
    given = subprocess.run(["icacls.exe", str(pc.place / "app-4.0.0" / "sandbox")], capture_output=True, text=True, check=True).stdout
    assert sandbox.package_sid() in given or sandbox.CONTAINER_NAME in given, "no start of a program looks for the container's entry: " + given
    assert not (pc.place / "EduBotics.new.exe").exists() and not (pc.place / "current.new.txt").exists()
    old_product = pc.data.parent / "EduBotics"
    old_product.mkdir(exist_ok=True)
    (old_product / ".env").write_text("REGISTRY=x")
    assert pc.uninstall() == 0
    assert not pc.place.exists() and not any(link.exists() for link in links) and pc.value("DisplayName") is None
    assert (old_product / ".env").is_file()
    shutil.rmtree(old_product)


@pytest.mark.parametrize("name, ends_with", [("4.0.0", 0), ("broken", 10)])
def test_what_a_teacher_reads_and_clicks_in_the_setup(pc, name, ends_with):
    """The window itself; every other test here is silent. The pictures are for a person to look at (the run's artifact)."""
    pictures = Path(os.environ["PUBLIC"], "edubotics-setup", name)
    pictures.mkdir(parents=True, exist_ok=True)
    process = pc.setup(name, "/LANG=german")
    pc.started.append(process)
    pages = wizard.go_through(lambda: process_tree.pids_of(process.pid), pictures)
    code = process.wait(WITHIN_S)
    print(*(f"--- page {number}\n{text}" for number, text in enumerate(pages, 1)), sep="\n")
    assert code == ends_with and len(pages) >= 3
    last = " ".join(pages[-1].split())
    if ends_with:
        assert f"{texts_de.APP_DE} {texts_de.INSTALLER_DE['not installed']}" in last and small_app.SAYS_DE in last and pc.current() == ""
    else:
        pc.until(lambda: pc.journal(), "„starten“ is ticked, and nothing started")
        assert texts_de.INSTALLER_DE["not installed"] not in last and pc.current() == "4.0.0"


def test_an_update_beside_a_running_app(pc):
    """Acceptance 13. Nothing is replaced under the lesson; the next click brings the new version; the third one removes the first."""
    pc.install("4.0.0")
    lesson = pc.start()
    pc.install("4.0.1")
    assert lesson.poll() is None and pc.journal()[-1]["app"] == "app-4.0.0", "the lesson goes on"
    assert (pc.current(), pc.versions()) == ("4.0.1", ["app-4.0.0", "app-4.0.1"])
    another = pc.start()                         # of a second pupil, say: two launchers run now, and neither can be replaced
    pc.install("4.0.2")
    assert pc.current() == "4.0.2" and pc.versions() == ["app-4.0.0", "app-4.0.1", "app-4.0.2"], "what runs is not taken away"
    pc.end()
    assert lesson.wait(WITHIN_S) == 0 and another.wait(WITHIN_S) == 0
    assert pc.starts() == "app-4.0.2"
    pc.install("4.0.1")
    assert (pc.current(), pc.versions()) == ("4.0.1", ["app-4.0.1", "app-4.0.2"]), "one before stays, and an older one can be installed"
    process = pc.setup("slow")
    pc.until(lambda: "app-4.0.3" in pc.versions(), "the setup does not unpack")
    assert pc.versions() == ["app-4.0.1", "app-4.0.3"], "two lie on the disk at the most, also while it unpacks"
    assert process.wait(WITHIN_S) == 0 and pc.versions() == ["app-4.0.1", "app-4.0.3"]
    pc.install("4.0.1")
    assert [path.name for path in pc.place.glob("EduBotics*.exe")] == ["EduBotics.exe"], "what had to step aside stays for ever"
    assert pc.starts() == "app-4.0.1"


def test_a_version_that_does_not_work_here_changes_nothing(pc):
    pc.install("4.0.0")
    said = pc.install("broken", ends_with=10)
    assert small_app.SAYS_DE in said
    assert (pc.current(), pc.versions(), pc.value("DisplayVersion")) == ("4.0.0", ["app-4.0.0"], "4.0.0")
    assert pc.starts() == "app-4.0.0"


def test_a_first_version_that_does_not_work_leaves_nothing(pc):
    pc.install("broken", ends_with=10)
    assert not pc.place.exists(), f"left: {pc.versions()}"
    assert pc.value("DisplayName") is None and not Path(os.environ["USERPROFILE"], "Desktop", f"{texts_de.APP_DE}.lnk").exists()


def test_a_first_installation_that_was_cut_off_and_then_does_not_work_leaves_nothing(pc):
    """Inno Setup's own entry is there before the self-test has passed: it was taken for an app that works (the check of 2026-12-28)."""
    process = pc.setup("slow")
    pc.until(lambda: process.log.exists() and UNPACKED in process.log.read_text("utf-8-sig", "replace"), "the setup does not unpack")
    process_tree.end(process.pid)
    process.wait(30)
    assert pc.current() == "" and pc.value("DisplayName"), "cut off where it was meant to be"
    pc.install("broken", ends_with=10)
    assert not pc.place.exists(), f"left: {pc.versions()}"
    assert pc.value("DisplayName") is None and not Path(os.environ["USERPROFILE"], "Desktop", f"{texts_de.APP_DE}.lnk").exists()


def test_a_version_whose_launcher_a_scanner_took_is_not_deleted_by_one_that_does_not_work(pc):
    pc.install("4.0.0")
    (pc.place / "EduBotics.exe").unlink()
    pc.install("broken", ends_with=10)
    assert (pc.current(), pc.versions(), pc.value("DisplayVersion")) == ("4.0.0", ["app-4.0.0"], "4.0.0")
    pc.install("4.0.1")
    assert pc.starts() == "app-4.0.1"


def test_the_same_version_once_more_repairs_it_beside_the_one_that_starts(pc):
    pc.install("4.0.0")
    (pc.place / "app-4.0.0" / "app" / "edubotics_host" / "__main__.py").unlink()
    pc.install("4.0.0")
    assert (pc.current(), pc.versions()) == ("4.0.0b", ["app-4.0.0", "app-4.0.0b"]) and pc.starts() == "app-4.0.0b"
    pc.install("4.0.0")
    assert pc.current() == "4.0.0" and pc.starts() == "app-4.0.0"


def test_a_version_that_still_runs_is_not_unpacked_over(pc):
    """A lesson on 4.0.0, an update to 4.0.1, and 4.0.0 is wanted back at once: it would be written into the folder that runs."""
    pc.install("4.0.0")
    lesson = pc.start()
    pc.install("4.0.1")
    said = pc.install("4.0.0", ends_with=7)
    assert texts_de.INSTALLER_DE["runs"] in said
    assert (pc.current(), pc.versions()) == ("4.0.1", ["app-4.0.0", "app-4.0.1"]) and lesson.poll() is None
    assert (pc.place / "app-4.0.0" / "app" / "edubotics_host" / "selftest.py").is_file(), "what runs was taken apart"
    pc.end()
    assert lesson.wait(WITHIN_S) == 0 and pc.starts() == "app-4.0.1"


def held_by_nobody_else(path: Path):
    """The file as a scanner or a backup has it for a moment: nobody else may open it. What is returned lets go."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateFileW.restype = wintypes.HANDLE
    kernel32.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel32.CreateFileW(str(path), 0x80000000, 0, None, 3, 0, None)              # GENERIC_READ, shared with nobody, OPEN_EXISTING
    assert handle and handle != wintypes.HANDLE(-1).value, ctypes.get_last_error()
    return lambda: kernel32.CloseHandle(handle)


@pytest.mark.parametrize("held_from, seconds, ends_with", [("the start", None, 7), ("the start", 2.0, 10), ("it unpacks", None, 10)])
def test_a_line_that_cannot_be_read_for_a_while_costs_no_version(pc, held_from, seconds, ends_with):
    """„No line“ and „a line nobody can read“ were one answer, and the version that starts was deleted (the check of 2026-12-28)."""
    pc.install("4.0.0")
    pc.install("4.0.1")
    let_go = held_by_nobody_else(pc.place / "current.txt") if held_from == "the start" else None
    process = pc.setup("broken")
    if let_go is None:
        pc.until(lambda: "app-4.0.9" in pc.versions(), "the setup does not unpack")
        let_go = held_by_nobody_else(pc.place / "current.txt")
    elif seconds:
        time.sleep(seconds)
        let_go()
    assert process.wait(WITHIN_S) == ends_with
    if not seconds:
        let_go()
    if ends_with == 7:
        assert texts_de.INSTALLER_DE["in use"].split(".")[0] in process.log.read_text("utf-8-sig", "replace")
    assert pc.current() == "4.0.1" and "app-4.0.1" in pc.versions() and pc.value("DisplayVersion") == "4.0.1" and pc.starts() == "app-4.0.1"
    pc.install("4.0.2")
    assert pc.starts() == "app-4.0.2"


@pytest.mark.parametrize("there, apart", [(there, apart) for there in ("", "4.0.0") for apart in (0.0, 0.5, 2.0)])
def test_of_three_setups_at_once_one_goes_through(pc, there, apart):
    """Three clicks of somebody who waits. All three ended without the app (the check of 2026-12-28)."""
    if there:
        pc.install(there)
    setups = []
    for _ in range(3):
        setups.append(pc.setup("slow"))
        time.sleep(apart)
    codes = [setup.wait(WITHIN_S) for setup in setups]
    assert codes.count(0) == 1, codes
    assert pc.current() == "4.0.3" and pc.starts() == "app-4.0.3"


# ── cut off ──────────────────────────────────────────────────────────────────────────────────────────────────

CUTS = 12                # while it unpacks, and as many from there to its end
BEGINS, UNPACKED, TESTED = "Starting the installation process", "Installation process succeeded", "edubotics_host.selftest: "


def lasts_of(log: str) -> tuple:
    """How long that installation unpacked, and how long it took from there to its last line, by its own log."""
    when = {name: next(datetime.fromisoformat(line[:23]) for line in log.splitlines() if name in line) for name in (BEGINS, UNPACKED, "Log closed.")}
    return (when[UNPACKED] - when[BEGINS]).total_seconds(), (when["Log closed."] - when[UNPACKED]).total_seconds()


def test_wherever_it_is_cut_off_the_old_version_starts(pc, record_property):
    """The whole tree of processes killed at moments spread over the whole installation: a power cut, as far as a program can play one."""
    pc.install("4.0.0")
    lasts = {name: lasts_of(pc.install(name)) for name in ("slow", "4.0.0", "slow")}
    met, phases = [], []
    for cut in range(2 * CUTS):
        before = pc.current()
        other = "slow" if before.startswith("4.0.0") else "4.0.0"
        unpacks, goes_on = lasts[other]
        process = pc.setup(other)
        pc.until(lambda: process.log.exists() and BEGINS in process.log.read_text("utf-8-sig", "replace"), "the setup does not begin")
        time.sleep(unpacks * (cut + 0.5) / CUTS if cut < CUTS else unpacks + goes_on * (cut - CUTS + 0.5) / CUTS)
        process_tree.end(process.pid)
        process.wait(30)
        said = process.log.read_text("utf-8-sig", "replace")
        phases.append("unpacking" if UNPACKED not in said else "self-test" if TESTED not in said else "after")
        after = pc.current()
        there = pc.versions()
        met.append((before, after, there))
        assert after and f"app-{after}" in there, met
        if after != before:
            assert after.startswith({"slow": "4.0.3", "4.0.0": "4.0.0"}[other]), met
        assert pc.starts() == f"app-{after}", met
    print("cut off:", {phase: phases.count(phase) for phase in ("unpacking", "self-test", "after")}, lasts, met)
    assert phases.count("unpacking") > CUTS // 3 and phases.count("self-test") > 2, phases
    pc.install("4.0.2")
    assert pc.current() == "4.0.2" and len(pc.versions()) == 2 and pc.starts() == "app-4.0.2"


def test_a_setup_window_that_is_closed_leaves_the_old_version(pc):
    pc.install("4.0.0")
    process = pc.setup("slow", "/SILENT")

    def pids() -> list:
        return process_tree.pids_of(process.pid)
    pc.until(lambda: len(pc.versions()) > 1 and boxes.windows_of(pids(), "TWizardForm"), "the setup does not unpack")
    boxes.close(boxes.windows_of(pids(), "TWizardForm")[0])
    said = boxes.answer(pids, boxes.YES)
    print(said)
    assert process.wait(WITHIN_S) != 0
    assert (pc.current(), pc.versions(), pc.value("DisplayVersion")) == ("4.0.0", ["app-4.0.0"], "4.0.0") and pc.starts() == "app-4.0.0"


def test_a_full_disk_leaves_the_old_version(pc):
    """On a volume of its own (native-build.yml makes it): once there is no room before it begins, and once it gets full in the middle."""
    volume = Path(os.environ["EDUBOTICS_SMALL_DISK"])
    ours = Pc(volume / "EduBotics Station")
    ours.install("4.0.0")
    size = sum(path.stat().st_size for path in ours.place.rglob("*") if path.is_file())
    with open(volume / "full", "wb") as file:
        while shutil.disk_usage(volume).free > size // 2:
            file.write(bytes(1 << 20))
            file.flush()
    said = ours.install("4.0.1", ends_with=7)
    assert texts_de.INSTALLER_DE["no room"].split(".")[0] in said and BEGINS not in said, "it says so before it begins"
    assert (ours.current(), ours.versions()) == ("4.0.0", ["app-4.0.0"]) and ours.starts() == "app-4.0.0"
    (volume / "full").unlink()
    process = ours.setup("4.0.1")
    ours.until(lambda: process.log.exists() and BEGINS in process.log.read_text("utf-8-sig", "replace"), "the setup does not begin")
    with open(volume / "full", "wb") as file:                                  # another program takes the rest, at once
        while shutil.disk_usage(volume).free > 2 << 20:
            with contextlib.suppress(OSError):           # the setup writes meanwhile, and has taken some of it
                file.truncate(os.fstat(file.fileno()).st_size + shutil.disk_usage(volume).free - (1 << 20))
    assert process.wait(WITHIN_S) not in (0, 7), process.log.read_text("utf-8-sig", "replace")[-3000:]
    assert (ours.current(), ours.versions()) == ("4.0.0", ["app-4.0.0"]) and ours.starts() == "app-4.0.0"
    (volume / "full").unlink()
    ours.install("4.0.1")
    assert ours.starts() == "app-4.0.1"
    assert ours.uninstall() == 0


# ── the launcher ─────────────────────────────────────────────────────────────────────────────────────────────

def test_an_end_nobody_spoke_of_is_asked_about_and_only_a_click_opens_it_again(pc):
    pc.install("4.0.0")
    launcher = pc.start()
    pc.end(1)
    before = len(pc.journal())
    assert texts_de.VANISHED_DE.split(". ")[0] in " ".join(boxes.answer(lambda: [launcher.pid], boxes.NO).split())
    assert launcher.wait(WITHIN_S) == 0 and len(pc.journal()) == before
    launcher = pc.start()
    pc.end(1)
    pc.until(lambda: boxes.windows_of([launcher.pid], boxes.BOX), "no box came")
    (pc.data / "small-app.end").unlink()
    before = len(pc.journal())
    boxes.answer(lambda: [launcher.pid], boxes.YES)
    pc.until(lambda: len(pc.journal()) > before, "it was not opened again")
    pc.end()
    assert launcher.wait(WITHIN_S) == 0


@pytest.mark.parametrize("code", [0, 3])
def test_an_end_that_was_spoken_of_gets_no_box(pc, code):
    pc.install("4.0.0")
    launcher = pc.start()
    pc.end(code)
    assert launcher.wait(WITHIN_S) == 0


@pytest.mark.parametrize("line", [None, "", "9.9.9\n", "..\\..\\evil\n", "4.0.0 \n", "x" * 100])
def test_a_line_that_names_no_version_is_said_and_nothing_is_guessed(pc, line):
    pc.install("4.0.0")
    file = pc.place / "current.txt"
    file.unlink() if line is None else file.write_text(line)
    launcher = pc.click()
    said = boxes.answer(lambda: [launcher.pid], boxes.OK)
    assert launcher.wait(WITHIN_S) == 4 and texts_de.APP_GONE_DE.split(". ")[0] in " ".join(said.split()) and texts_de.APP_DE in said
    assert pc.journal() == []


def test_a_teacher_repairs_it_while_the_message_is_still_there(pc):
    """The box says that EduBotics is damaged, the teacher clicks once more, leaves both boxes where they are and installs it again. That was
    refused in trial 6: two programs of one name ran, and only one could step aside."""
    pc.install("4.0.0")
    (pc.place / "current.txt").unlink()
    messages = [pc.click(), pc.click()]
    for each in messages:
        pc.until(lambda: boxes.windows_of([each.pid], boxes.BOX), "no box came")
    pc.install("4.0.1")
    messages.append(pc.click())                  # the new one, and it works: the app runs, and no box comes
    pc.until(lambda: pc.journal(), "the app did not start")
    pc.install("4.0.2")
    pc.end()
    assert [boxes.answer(lambda: [each.pid], boxes.OK) and each.wait(WITHIN_S) for each in messages[:2]] == [4, 4]
    assert messages[2].wait(WITHIN_S) == 0 and pc.starts() == "app-4.0.2"


def test_the_self_test_is_handed_on_with_its_words_and_its_code(pc):
    pc.install("4.0.0")
    done = subprocess.run([str(pc.place / "EduBotics.exe"), "--selftest"], capture_output=True, text=True, encoding="utf-8", timeout=WITHIN_S)
    assert (done.returncode, done.stdout.splitlines()[-1]) == (0, small_app.SAYS_DE)


@pytest.mark.skipif(not Path(os.environ.get("EDUBOTICS_SETUPS", "."), "signed").is_dir(), reason="a step of its own, with a certificate of its own")
def test_a_signed_one_is_signed_through(pc):
    """Acceptance 5: the installer, the launcher, the uninstaller and every program of the app, by a certificate that lives on this machine."""
    pc.install("signed")
    files = [pc.setups / "signed" / "EduBotics_Setup_User.exe", *(path for path in pc.place.rglob("*") if path.suffix in (".exe", ".dll", ".pyd"))]
    names = pc.data.parent / "Temp" / "signed.txt"
    names.write_text("\n".join(map(str, files)), encoding="utf-8")
    done = subprocess.run(["powershell.exe", "-NoProfile", "-Command", f"Get-Content -Encoding UTF8 '{names}' | ForEach-Object {{ "
                           "$s = Get-AuthenticodeSignature -LiteralPath $_; if ($s.Status -ne 'Valid') { \"$($s.Status) $_\" } }"],
                          capture_output=True, text=True, timeout=WITHIN_S)
    assert len(files) > 20 and {path.name for path in files} >= {"EduBotics.exe", "unins000.exe", "python.exe", small_app.UNSIGNED} and done.stdout == "", done.stdout
    assert pc.starts() == "app-4.0.5"


# ── the end ──────────────────────────────────────────────────────────────────────────────────────────────────

def test_a_running_app_is_not_removed(pc):
    pc.install("4.0.0")
    launcher = pc.start()
    assert pc.uninstall() != 0 and pc.versions() == ["app-4.0.0"] and launcher.poll() is None
    pc.end()
    assert launcher.wait(WITHIN_S) == 0 and pc.uninstall() == 0 and not pc.place.exists()


def test_an_update_and_a_repair_ask_nothing_and_leave_the_recordings(pc):
    pc.install("4.0.0")
    recorded = pc.record()
    for name in ("4.0.1", "4.0.1", "4.0.0", "broken"):                 # newer, once more, older, and one that does not work here
        assert pc.setup(name, "/SILENT").wait(WITHIN_S) == (10 if name == "broken" else 0), "a box would wait for ever"
        assert pc.recordings() == recorded and len(recorded) == 2, name


@pytest.mark.parametrize("how", [("/SILENT",), ("/VERYSILENT",), ("/VERYSILENT", "/SUPPRESSMSGBOXES")])
def test_a_silent_removal_asks_nothing_and_leaves_the_recordings(pc, how):
    """What a program of the IT does; Windows' own word for it is the first of the three."""
    pc.install("4.0.0")
    recorded = pc.record()
    assert pc.value("QuietUninstallString").endswith(" /SILENT")
    assert pc.uninstall(*how) == 0 and not pc.place.exists()
    assert pc.recordings() == recorded and len(recorded) == 2


@pytest.mark.parametrize("button, held, stays", [(boxes.YES, False, False), (boxes.NO, False, True), (boxes.YES, True, True)])
def test_the_recordings_go_only_with_a_yes(pc, button, held, stays):
    pc.install("4.0.0")
    recorded = pc.record()
    in_use = open(pc.data / next(iter(recorded)), "rb")
    if not held:
        in_use.close()
    other = pc.data.parent / "EduBotics"
    other.mkdir(exist_ok=True)
    process = subprocess.Popen([str(pc.place / "unins000.exe"), "/NORESTART"])
    pc.started.append(process)

    def answers(press: int, **more) -> str:
        return " ".join(boxes.answer(lambda: process_tree.pids_of(process.pid), press, **more).split())
    assert "entfernen" in answers(boxes.YES), "Windows' own question comes first"
    assert texts_de.INSTALLER_DE["delete data"].split("?")[0] in answers(button, enter=boxes.NO), "one question, at the uninstall"
    assert not pc.versions() and pc.value("DisplayName") is None, "the program is gone before anybody is asked"
    if held:
        assert texts_de.INSTALLER_DE["not all deleted"].split(".")[0] in answers(boxes.OK)
    answers(boxes.OK)                            # Inno Setup's last word
    pc.until(lambda: not process_tree.pids_of(process.pid), "the uninstaller does not end")
    in_use.close()
    assert not pc.place.exists() and pc.data.exists() is stays and other.is_dir()
    assert held or pc.recordings() == (recorded if stays else {})
    other.rmdir()
