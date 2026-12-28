# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The real app where an installer put it, as a pupil (spec C, C7-01): its self-test, and what the pupil reads at an ordinary start when
something is wrong with the PC. ``.github/workflows/native-build.yml`` installs it; ``EDUBOTICS_INSTALLED`` is its folder, or ``user`` for
the one of this account."""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent / "tools"), str(Path(__file__).resolve().parents[1] / "host"),
                str(Path(__file__).resolve().parents[1] / "engine"), str(Path(__file__).resolve().parents[1] / "packaging"),
                str(Path(__file__).resolve().parents[1] / "sandbox")]
import boxes  # noqa: E402
import process_tree  # noqa: E402
import stage_app  # noqa: E402
from edubotics_host import app_window, machine, selftest, single_instance, texts_de  # noqa: E402

pytestmark = pytest.mark.pupil
WITHIN_S = 600.0
# Windows loads them, and an import does not: OpenCV's and torch's own Python has its way to them, and Pillow's is for tkinter, which the app has not.
NO_MODULES = {"site-capture/cv2/cv2.pyd", "site/cv2/cv2.pyd", "site/torchvision/_C.pyd", "site/torchvision/image.pyd",
              "site/functorch/_C.cp313-win_amd64.pyd", "site/PIL/_imagingtk.cp313-win_amd64.pyd"}


@pytest.fixture(scope="module")
def place() -> Path:
    given = os.environ["EDUBOTICS_INSTALLED"]
    return Path(os.environ["LOCALAPPDATA"], "Programs", "EduBotics Station") if given == "user" else Path(given)


@pytest.fixture(scope="module")
def app(place) -> Path:
    return place / ("app-" + (place / "current.txt").read_text("ascii").strip())


def self_test(place: Path, *more) -> tuple:
    begun = time.monotonic()
    done = subprocess.run([str(place / "EduBotics.exe"), "--selftest", *more], capture_output=True, timeout=WITHIN_S)
    said = done.stdout.decode("utf-8")
    print(said, done.stderr.decode("utf-8", "replace")[-3000:], f"{time.monotonic() - begun:.1f} s", sep="\n")
    return done.returncode, said.splitlines()


def test_it_works_whole_and_twice(place, record_property):
    """Acceptance 1 and 2: every module of both folders, the window with its page, the station, one Python and one Java program."""
    own, temporary = Path(os.environ["LOCALAPPDATA"], "EduBoticsStation"), Path(os.environ["TEMP"])
    before = own.exists()
    for number in (1, 2):
        begun = time.monotonic()
        code, lines = self_test(place)
        record_property(f"self_test_{number}_s", round(time.monotonic() - begun, 1))
        version = lines[-1].split()[1]
        assert (code, lines[-1]) == (0, texts_de.WORKS_DE.format(version)), lines
        assert lines[:4] == [f"{texts_de.PARTS_DE[name]}: {texts_de.IN_ORDER_DE}" for name in ("engine", "capture", "window", "programs")], lines
        others = {match[1] for line in lines if (match := re.match(r"\[TECHNIK\] \w+: (\S+) loads and is no module", line))}
        assert others <= NO_MODULES, "something that was a module is none any more"
    assert own.exists() == before, "it left something in the account's own folder"
    assert [path.name for path in temporary.glob("EduBotics-*")] == [], "a browser's folder stays behind with every update"


def test_what_it_says_names_nobody(place):
    _, lines = self_test(place)
    said = "\n".join(lines).lower()
    assert os.environ["USERNAME"].lower() not in said and os.environ["COMPUTERNAME"].lower() not in said and "\\users\\" not in said


def test_it_is_still_what_head_says(app):
    assert stage_app.differences(app) == []


# ── a PC with something wrong, at an ordinary start ──────────────────────────────────────────────────────────

@pytest.fixture
def click(place):
    """A click on the icon: the window's log lines and the box, if one comes."""
    started = []

    def start() -> subprocess.Popen:
        started.append(subprocess.Popen([str(place / "EduBotics.exe")]))
        return started[-1]
    yield start
    for process in started:
        process_tree.end(process.pid)
        process.wait(60)


def panel_of(process) -> str:
    """The texts of the app's own window."""
    for handle in boxes.windows_of(process_tree.pids_of(process.pid), single_instance.WINDOW_CLASS):
        return boxes.text_of(handle)
    return ""


def until_it_says(process, words: str) -> str:
    end = time.monotonic() + 180
    while words not in (said := panel_of(process)):
        assert time.monotonic() < end, f"the window says {said!r}"
        time.sleep(0.2)
    return said


@pytest.fixture
def without(app):
    """A file of the app is not there for the length of a test."""
    gone = []

    def take(name: str) -> None:
        gone.append(app / name)
        gone[-1].rename(gone[-1].with_name(gone[-1].name + ".gone"))
    yield take
    for path in gone:
        path.with_name(path.name + ".gone").rename(path)


@pytest.mark.skipif(os.environ.get("EDUBOTICS_INSTALLED") != "user", reason="a pupil cannot change the app under Program Files")
def test_a_part_that_is_gone_is_named_by_the_self_test(place, without):
    without("site/av/_core.cp313-win_amd64.pyd")
    code, lines = self_test(place)
    assert code == 1 and lines[-1].startswith("Ein Teil von EduBotics fehlt oder ist beschädigt: "), lines


@pytest.mark.skipif(os.environ.get("EDUBOTICS_INSTALLED") != "user", reason="a pupil cannot change the app under Program Files")
@pytest.mark.parametrize("name", ["python/pythonw.exe", "python/python313.dll"])
def test_an_interpreter_that_is_gone_is_said_at_the_click(click, without, name):
    without(name)
    process = click()
    said = boxes.answer(lambda: [process.pid], boxes.OK)
    assert texts_de.APP_DE in said and texts_de.APP_GONE_DE in " ".join(said.split()) and process.wait(60) == 4


@pytest.mark.skipif(os.environ.get("EDUBOTICS_INSTALLED") != "user", reason="a pupil cannot change the app under Program Files")
def test_a_station_that_cannot_start_is_said_in_the_window(click, without):
    without("site/aiohttp/_http_parser.cp313-win_amd64.pyd")
    without("site/multidict/__init__.py")
    print(until_it_says(click(), texts_de.PANELS_DE["keeps ending"][0]))


def test_the_ordinary_start_shows_the_page_and_takes_the_x(place, click):
    log = Path(os.environ["LOCALAPPDATA"], "EduBoticsStation", "logs", "host.log")
    before = len(log.read_bytes()) if log.exists() else 0

    def said() -> str:
        return log.read_bytes()[before:].decode("utf-8", "replace") if log.exists() else ""
    begun = time.monotonic()
    process = click()
    while "-> page" not in said():
        assert time.monotonic() < begun + 180, said()
        time.sleep(0.05)
    shown = time.monotonic()
    code, lines = self_test(place)               # as an update beside a lesson does: it leaves the window and the programs alone
    assert code == 0 and [line for line in lines if texts_de.APP_RUNS_DE in line] == [
        f"{texts_de.PARTS_DE[name]}: {texts_de.APP_RUNS_DE}" for name in ("window", "programs")], lines
    assert process.poll() is None and said().rstrip().endswith("-> page"), said()
    while process.poll() is None:                # as selftest.window: until the page's script runs, the window asks by itself
        assert time.monotonic() < shown + 180, said()
        if selftest.TAKEN not in said():
            asks = said().rstrip().endswith(f"-> {selftest.ASKS}")
            for handle in boxes.windows_of(process_tree.pids_of(process.pid), single_instance.WINDOW_CLASS):
                boxes.press(handle, app_window.BUTTON_IDS[machine.STAY]) if asks else boxes.close(handle)
        time.sleep(selftest.BETWEEN_S)
    print(f"the page {shown - begun:.1f} s after the click\n{said()}")
    assert process.returncode == 0 and selftest.TAKEN in said()
    # What a PC that forgets its accounts at every logoff makes anew: said in the report, judged by nobody.
    root = Path(os.environ["LOCALAPPDATA"], "EduBoticsStation")
    for folder in sorted(path for path in root.iterdir()):
        sizes = []
        for path in [folder] if folder.is_file() else folder.rglob("*"):
            with contextlib.suppress(OSError):   # the browser's last processes are still tidying up
                sizes += [path.stat().st_size] if path.is_file() else []
        print(f"the account's {folder.name}: {len(sizes)} files, {sum(sizes) / 1e6:.1f} MB")


def test_a_pupils_program_reads_nothing_of_a_pupil(app):
    """The wall of the installed app, in both kinds of installation (native-sandbox.md): what the account has written, its browser's session and
    the robot's folder stay shut. Windows opens Program Files to every container, so there the app's own files are readable, and only there."""
    import sandbox_rig
    from edubotics_sandbox import win_spawn

    folders = [Path(os.environ["LOCALAPPDATA"], "EduBoticsStation"), Path(os.environ["ProgramData"], "EduBoticsStation")]
    take = folders[0] / "datasets" / "a-take" / "a pupil's.txt"
    take.parent.mkdir(parents=True, exist_ok=True)
    take.write_text("x")
    files = [take]
    for path in (path for folder in folders for path in sorted(folder.rglob("*"))):
        with contextlib.suppress(OSError):
            if path.is_file() and open(path, "rb").read(1) and len(files) < 600:             # what the account itself reads
                files.append(path)
    assert {path.relative_to(folders[0]).parts[0] for path in files if folders[0] in path.parents} >= {"datasets", "webview", "logs"}
    asked = [("listdir", str(folder)) for folder in (*folders, take.parent) if folder.is_dir()]
    asked += [("open", str(path)) for path in (app / "app" / "VERSION", *files)]
    program = f"""import os
for how, path in {asked!r}:
    try:
        os.listdir(path) if how == 'listdir' else open(path, 'rb').read(1)
        print('open: ' + path)
    except OSError as error:
        print(type(error).__name__)
"""
    rig = sandbox_rig.Rig(win_spawn.open_container(), app / "sandbox")
    try:
        ran = rig.run(program)
    finally:
        rig.close()
        take.unlink()
    print(f"{len(files)} files tried; {sorted(set(ran.said))}")
    assert len(ran.said) == len(asked), ran.story()[-2000:]
    of_the_app = [f"open: {app / 'app' / 'VERSION'}"] if os.environ["EDUBOTICS_INSTALLED"] != "user" else []
    assert [line for line in ran.said if line.startswith("open: ")] == of_the_app and "PermissionError" in ran.said
