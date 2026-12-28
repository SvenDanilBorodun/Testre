# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Does this app work on this PC (spec C, C7-01)? ``python -X utf8 -I -m edubotics_host.selftest``: the installer asks before the new
version becomes the one that starts, and so do the IT („EduBotics prüfen“) and GitHub's Windows.

* **Every compiled file of both package folders is loaded**, and every module among them imported: a file that is missing, damaged or
  blocked by Windows has its name here, and is not met in a lesson.
* **What loads more only when it is used is used**: the robot's node with LeRobot and torch, a film written and read, a pass through torch
  without a model, a table, a tag detector; and in the capture process its own OpenCV.
* **The app is started as a pupil starts it**, its page has to come up and take the X, and everything has to be gone after it.
* **One Python and one Java program run in the container and into its wall** (the broker's own test). Where they cannot, the app works all
  the same and says so; that fails nothing.

The last two belong to an account and a desktop. Where there is none (an IT tool installs as SYSTEM), or where the app is running, which
both would disturb, the station alone is started and ended, and the ordinary start says the rest: the window's panels, and the broker at
every start of the environment.

Everything the app writes goes into a folder of its own that is deleted again; only where the IT has named the account's folder (``DataRoot``)
it is that one, as in a lesson, and the self-test sees whether it can be used. What is printed holds no name of a person, a PC or a
folder of theirs: a teacher sends it on. German, then ``[TECHNIK]`` lines, and last one sentence that stands for itself, which the installer
shows. Exit 0: it works; 1: it does not.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
from typing import NamedTuple

HOME = Path(sys.executable).parents[1]
BLOCKED = (1260, 4551)   # ERROR_ACCESS_DISABLED_BY_POLICY, ERROR_SYSTEM_INTEGRITY_POLICY_VIOLATION
FILES_S = 600.0          # 400 files behind a virus scanner, on a disk that has never seen them
WINDOW_S = 300.0         # machine.START_S, PAGE_S and app_window.BROWSER_S, one after the other, ANSWERS_S, and room
ANSWERS_S = 60.0         # from the moment the page is there until its script hears the X: 0.5 s and more on GitHub's Windows
BETWEEN_S = 1.5          # two of our clicks: above host.DEAF_S
PROGRAMS_S = 300.0       # twice self_test.TRIAL_S for each of the two
STATION_S = 60.0
WAITING = ("starting", "still looking", "late")          # of machine.Screen.name; the page comes after them
ASKS = "close question"                                  # the host's own: the page did not take the X
LEAVING = ("page", "closing", "closing soon")
TAKEN, SAID = "the page takes the X", "the station said: "                   # host.py's
FOLDER_GONE_S = 20.0            # the browser's last processes still hold their folder for a moment


class Part(NamedTuple):
    name: str                                # a key of texts_de.PARTS_DE
    says: str = ""                           # German: what is wrong, or why it was left out; nothing: it is in order
    fails: bool = False
    details: tuple = ()                      # English


# ── the four parts ───────────────────────────────────────────────────────────────────────────────────────────

class Lines:
    """What a child says, from the moment it says it; ``None`` when the last of its streams has ended."""

    def __init__(self, *streams) -> None:
        self.said: queue.Queue = queue.Queue()
        readers = [threading.Thread(target=self._read, args=(stream,), daemon=True, name="self-test-output") for stream in streams]
        for reader in readers:
            reader.start()
        threading.Thread(target=self._end, args=(readers,), daemon=True, name="self-test-output-end").start()

    def _read(self, stream) -> None:
        for line in stream:
            self.said.put(line.decode("utf-8", "replace").rstrip())

    def _end(self, readers: list) -> None:
        for reader in readers:
            reader.join()
        self.said.put(None)


def _child_of(name: str) -> list:
    """Each of the two tries what is its own, on its own interpreter, and says it in the words of ``edubotics_proc/loaded.py``."""
    from edubotics_proc import spawn

    interpreter, *rest = spawn.python_argv("-m", {"engine": "edubotics_robot.self_test", "capture": "edubotics_capture.self_test"}[name])
    return [interpreter if name == "engine" else str(HOME / "python-capture" / "python.exe"), *rest]


def files(name: str) -> Part:
    from edubotics_host import texts_de
    from edubotics_proc import spawn

    child = spawn.spawn_child(_child_of(name))
    out, errors = Lines(child.stdout), Lines(child.stderr)
    end, at, refused, notes, says = time.monotonic() + FILES_S, "its first line", [], [], ""
    while (line := _next(out.said, end)) is not None:
        try:
            fact = json.loads(line)
        except ValueError:                       # a library that writes
            continue
        if not isinstance(fact, dict):
            continue
        at, says = fact.get("at", at), fact.get("says", says)
        if "refused" in fact:
            refused.append((fact["refused"], fact["error"]))
        if "no_module" in fact:
            notes.append(f"{fact['no_module']} loads and is no module of its own ({_without_folders(fact['why'])})")
    hangs = child.poll() is None and time.monotonic() >= end
    if hangs:
        child.kill()
    code = child.wait()
    if refused:
        file, _ = refused[0]
        blocked = any(error in BLOCKED for _, error in refused)
        return Part(name, texts_de.POLICY_BLOCK_DE if blocked else texts_de.INSTALL_DAMAGED_DE.format(file), True,
                    tuple(f"Windows does not load {file}: error {error}" for file, error in refused))
    if hangs or code != 0:
        last = [line for line in iter(lambda: _next(errors.said, time.monotonic() + 5.0), None)][-1:]
        why = "no end within its time" if hangs else f"exit code {code:#x}"
        return Part(name, _damaged(name, at), True, (f"{at}: {why}", *map(_without_folders, last)))
    return Part(name, says, False, tuple(notes))


def _damaged(name: str, at: str) -> str:
    """The file, or where it is none, the part as the self-test's own lines call it: a step of the child has an English name."""
    from edubotics_host import texts_de

    return texts_de.INSTALL_DAMAGED_DE.format(at if "/" in at else texts_de.PARTS_DE[name])


def _next(lines: queue.Queue, end: float):
    try:
        return lines.get(timeout=max(0.0, end - time.monotonic()))
    except queue.Empty:
        return None


def _without_folders(text: str) -> str:
    """An error's text may name a folder, and that names a person, in as many words as he likes: it goes up to the quote behind it, or the end."""
    text = text.replace(str(HOME), "…").replace(str(HOME).replace("\\", "\\\\"), "…")
    return " ".join(re.sub(r"""(?:[A-Za-z]:|\\)[\\/].*?(?=['"]|$)""", "…", text).split())[:300]


def _without_the_name(sentence: str) -> str:
    """The station may name the account's folder; what stands here is sent on. In a path alone: an account may be called „IT“."""
    return re.sub(r"([\\/][^\\/\s]*?)" + re.escape(os.environ.get("USERNAME") or "\0"), r"\1%USERNAME%", sentence, flags=re.I)


def station() -> Part:
    """Up and down again, without a window: what an account without a desktop can try."""
    from edubotics_host import host, texts_de
    from edubotics_proc import spawn

    heard: queue.Queue = queue.Queue()

    class Alone:                                 # what host.Station needs of its host
        window = type("Window", (), {"soon": staticmethod(lambda task: task())})
        log = staticmethod(lambda line: None)
        told = staticmethod(lambda station, name, event: heard.put(name))
        station_ended = staticmethod(lambda station, code: heard.put(code))
    ours = host.Station(Alone, lambda control: spawn.python_argv("-m", "edubotics_station", "--control", str(control), "--web", str(HOME / "web")),
                        secrets.token_urlsafe(32))
    end, said = time.monotonic() + STATION_S, []
    while (event := _next(heard, end)) is not None and event != "ready" and not isinstance(event, int):
        said.append(event)
    if event == "ready":
        ours.tell("shutdown")
        while (event := _next(heard, end)) is not None and not isinstance(event, int):
            pass
    if event == 0:
        return Part("station")
    if event is None:
        ours.process.kill()
    last, ended = list(ours.lines)[-1:], f"the station said {said} and ended with {event}"
    if event == 4 and last:                      # as machine.ended: its last line is for the user
        return Part("station", _without_the_name(last[0]), True, (ended,))
    return Part("station", texts_de.NOT_STARTED_DE, True, (ended, *map(_without_folders, last)))


def window() -> Part:
    """The app as the icon starts it, and its X, which only a page whose script runs takes: a white one would be „shown“ as well. The host
    writes each of its screens into its log. The script runs a moment after the page is there; until then the window itself asks, and is
    answered „Abbrechen“."""
    from edubotics_host import app_window, machine, texts_de
    from edubotics_proc import spawn

    app = spawn.spawn_child(spawn.python_argv("-m", "edubotics_host"))
    lines, begun, screen, taken, shown, sentence = Lines(app.stdout, app.stderr), time.monotonic(), "starting", None, None, ""
    end = begun + WINDOW_S
    try:
        while (line := _next(lines.said, end)) is not None:
            before, screen = screen, _screen(line, screen)
            if TAKEN in line:
                taken = time.monotonic()
            sentence = line.partition(SAID)[2] or sentence
            if screen == before:
                continue
            if screen == machine.PAGE:
                shown = shown or time.monotonic()
                time.sleep(BETWEEN_S)
                tell_window_of(app.pid, app_window.WM_CLOSE)
            elif screen == ASKS and time.monotonic() - shown < ANSWERS_S:
                time.sleep(BETWEEN_S)
                tell_window_of(app.pid, app_window.WM_COMMAND, app_window.BUTTON_IDS[machine.STAY])
            elif screen not in (*WAITING, *LEAVING):
                break
        if taken and screen in LEAVING and _ends_within(app, max(1.0, end - time.monotonic())) == 0:
            return Part("window", details=(f"the page after {shown - begun:.1f} s; its script heard the X {taken - shown:.1f} s later, asked every "
                                           f"{2 * BETWEEN_S:.0f} s",))
        says = (texts_de.NOT_STARTED_DE if screen in (*WAITING, *LEAVING, ASKS) else _without_the_name(sentence) if screen == "sentence" and sentence
                else _words_of(screen))
        return Part("window", says, True, (f"the window's last screen: {screen}; its page took the X: {taken is not None}; exit code {app.poll()}",))
    finally:
        app.kill()
        app.wait()


def _words_of(panel: str) -> str:
    from edubotics_host import texts_de

    said = ". ".join(texts_de.PANELS_DE[panel]).replace("{}", "")
    for with_a_button, without in texts_de.WITHOUT_BUTTONS_DE:
        said = said.replace(with_a_button, without)
    return texts_de.NOT_STARTED_DE if any(f"„{button}“" in said for button in texts_de.BUTTONS_DE.values()) else said


def _screen(line: str, before: str) -> str:
    _, found, after = line.rpartition(" -> ")
    return after if found and "the window: " in line else before


def _ends_within(process, seconds: float):
    from subprocess import TimeoutExpired

    try:
        return process.wait(seconds)
    except TimeoutExpired:
        return None


def tell_window_of(pid: int, message: int, button: int = 0) -> None:
    """The X or a button, from outside."""
    from ctypes import wintypes

    from edubotics_host.single_instance import WINDOW_CLASS

    user32 = ctypes.WinDLL("user32")
    user32.FindWindowExW.restype = wintypes.HWND
    user32.FindWindowExW.argtypes = (wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
    user32.PostMessageW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
    handle, owner = None, wintypes.DWORD()
    while handle := user32.FindWindowExW(None, handle, WINDOW_CLASS, None):
        user32.GetWindowThreadProcessId(handle, ctypes.byref(owner))
        if owner.value == pid:
            user32.PostMessageW(handle, message, button, 0)


def programs() -> Part:
    """The broker as the station starts it. What it says of this PC is the sentence a pupil would read."""
    from edubotics_host import texts_de
    from edubotics_proc import channel, sandbox, spawn

    control, theirs = channel.pair()
    try:
        broker = spawn.spawn_child(sandbox.broker_argv(theirs.number, HOME / "sandbox"), inherit_handles=[theirs.number],
                                   env={**os.environ, **sandbox.named_pipe()})
    finally:
        theirs.close()
    Lines(broker.stdout, broker.stderr)
    try:
        said = control.receive(PROGRAMS_S) or {"event": "nothing", "message": texts_de.PROGRAMS_SILENT_DE}
        control.send("shutdown")
    except (EOFError, OSError):
        said = {"event": "nothing", "message": texts_de.PROGRAMS_SILENT_DE}
    _ends_within(broker, 30.0)
    broker.kill()
    broker.wait()
    return Part("programs", said.get("message", ""), False, () if said == {"event": "ready", "message": ""} else (_without_folders(json.dumps(said, ensure_ascii=False)),))


# ── all of it ────────────────────────────────────────────────────────────────────────────────────────────────

def there_is_a_desktop() -> bool:
    """Whether anybody could see a window of this process: a service and a task without a logon have none."""
    user32, flags, size = ctypes.WinDLL("user32"), (ctypes.c_uint32 * 3)(), ctypes.c_uint32()
    user32.GetProcessWindowStation.restype = ctypes.c_void_p
    user32.GetUserObjectInformationW.argtypes = (ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p)
    asked = user32.GetUserObjectInformationW(user32.GetProcessWindowStation(), 1, flags, ctypes.sizeof(flags), ctypes.byref(size))   # UOI_FLAGS
    return bool(asked and flags[2] & 1)                      # WSF_VISIBLE


@contextlib.contextmanager
def a_folder_of_its_own():
    """In the place of the account's ``%LOCALAPPDATA%`` for all that is started here, and gone afterwards."""
    own, folder = os.environ["LOCALAPPDATA"], tempfile.mkdtemp(prefix="EduBotics-")
    os.environ["LOCALAPPDATA"] = folder
    try:
        yield
    finally:
        os.environ["LOCALAPPDATA"] = own
        end = time.monotonic() + FOLDER_GONE_S
        while Path(folder).exists() and time.monotonic() < end:
            shutil.rmtree(folder, ignore_errors=True)
            time.sleep(0.2)


def lock_of_the_app() -> tuple:
    """This account's (``single_instance.HostLock``), and nothing is made for it: where there is no file nobody runs. And whether the account's
    folder is ``a_folder_of_its_own`` for what is started here. One the IT has named stays the real one: the window we start needs its lock."""
    from edubotics_host.single_instance import HostLock
    from edubotics_station import policy, ports

    root = policy.read(Path(__file__).resolve(), os.environ, policy.Account(ports.user_sid(), ports.account_name())).user_root
    path = root / "run" / "host.lock"
    return HostLock(path) if path.is_file() else None, root == Path(os.environ["LOCALAPPDATA"], policy.STATION)


def run(desktop: bool) -> list:
    from edubotics_host import single_instance, texts_de

    parts = [files("engine"), files("capture")]
    if any(part.fails for part in parts):
        return parts
    lock, ours, app_runs, apart = None, False, False, True
    try:
        lock, apart = lock_of_the_app()
        ours = lock is not None and lock.take()  # held while this runs, so that nobody's click comes in between
        app_runs = lock is not None and not ours
        if ours and not apart:
            lock.over()
            ours = False
    except Exception:   # noqa: BLE001 - the school's policy, a disk: the app meets the same and has the sentence for it
        pass
    app_runs = app_runs or single_instance.somebody_has_the_name()
    try:
        with a_folder_of_its_own():
            if desktop and not app_runs:
                return [*parts, window(), programs()]
            why = texts_de.APP_RUNS_DE if app_runs else texts_de.NO_DESKTOP_DE
            alone = station() if apart or not app_runs else Part("station", why)             # never a second one in the folder of a lesson
            return [*parts, alone, Part("window", why), Part("programs", why)]
    finally:
        if ours:                                 # what stands in another one's is that one's
            lock.over()


def report(parts: list, version: str, seconds: float) -> str:
    from edubotics_host import texts_de

    bad = next((part.says for part in parts if part.fails), "")
    lines = [f"{texts_de.PARTS_DE[part.name]}: {part.says or texts_de.IN_ORDER_DE}" for part in parts]
    lines += [f"[TECHNIK] {part.name}: {detail}" for part in parts for detail in part.details]
    return "\n".join([*lines, f"[TECHNIK] EduBotics {version}, {seconds:.0f} s", bad or texts_de.WORKS_DE.format(version)])


def main() -> int:
    from edubotics_station.__main__ import _version

    begun = time.monotonic()
    parts = run(there_is_a_desktop())
    print(report(parts, _version(), time.monotonic() - begun), flush=True)
    return 1 if any(part.fails for part in parts) else 0


if __name__ == "__main__":
    sys.exit(main())
