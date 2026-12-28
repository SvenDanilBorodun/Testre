# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One PC of a school for ``e2e/phase4.spec.mjs`` (spec C, C4-12b): the whole station with its own children, a V1 at the end of its
cable (``robot_stand``), the tower's camera before a simulated kit (``kit_camera``) and the real student build. The spec has the browser;
this has everything else, and the truth of it.

    python lesson_rig.py <folder> [--web <the build>] [--window <parts>] [--measured] [--fallen-back] [--leader] [--code]

Its first line is ``{"ready": {"origin": …, "key": …}}``, with the app's own window ``{"origin": …, "tools": …}``. Then a line
``{"id": n, "do": "arm"}`` is answered by ``{"id": n, "said": …}``, what ``does_arm`` returns. The end of its input ends all of it, and its
last line, ``{"left": […]}``, names every process of the app that is still there."""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
import time

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import product_path  # noqa: E402,F401
import beat_path  # noqa: E402
import capture_rig  # noqa: E402
import family  # noqa: E402
import full_pc  # noqa: E402
import kit_camera  # noqa: E402  (it puts today's server package and its tests on the path)
import loopback_hub  # noqa: E402
import robot_stand  # noqa: E402
import station_rig  # noqa: E402
import student_build  # noqa: E402

CAMERA_FPS = 30.0
ENDS_S = 200.0                           # above ``STATION_PARENT_GONE_BUDGET_S`` and its last words
WINDOW_S = 120.0                         # a browser's first start on a machine took 8.3 s
PORT_S = 10.0                            # thrice what the station itself waits for its port (``ports.PORT_RELEASE_S``)
LOOK_S = 3.0                             # at who has the processors
LINES = 80                               # of each log, for whoever reads a red lesson
GOES_S = 10.0                            # a process that was told to end while the station did, the browser's among them
TAKES_S = 300.0                          # 3 s for two takes on a workstation
CUBES = {20: (0.20, 0.05)}               # one, where the arm reaches it: its tag, and where it lies on the mat
FALLEN_BACK = (0.5836, 0.0, 1.4155, 0.5674, 0.0, 0.0)     # toward the tower: one of ``v1_limp_starts_b.json``'s refused starts
STANDS_S = 60.0                          # an arm that was told to stop
CLIPS_S = 1.0                            # the mat check looks at pictures of the last moment, and saw the target 0.2 s after it was gone


class Station(station_rig.StationProcess):
    """This account's own station, as the host starts it. Its page is the spec's: the one-time key is still good."""

    def __enter__(self) -> "Station":
        try:
            self.port = self._event("port")["port"]
            self._event("ready")
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        started = family.started_by(self.process.pid)
        super().__exit__(*exc)
        family.end_these(started)

    def ready(self) -> dict:
        return {"origin": f"http://127.0.0.1:{self.port}", "key": self.key}

    # ── its host, played: what one does at the end of a window ──
    def closes(self) -> dict:
        """The page has ended the environment, and the station says so."""
        self._event("close")
        self.channel.send("shutdown", reason="window_closed")
        return self._ends()

    def logs_off(self) -> dict:
        self.channel.send("shutdown", reason="session_end")
        return self._ends()

    def dies(self) -> dict:
        self.channel.close()
        return self._ends()

    def _ends(self) -> dict:
        begun, started = time.monotonic(), family.started_by(self.process.pid)
        code = self.process.wait(ENDS_S)
        return {"code": code, "seconds": time.monotonic() - begun, "left": who_stays(started)}


class Window:
    """The app itself on Windows, as a click on its icon starts it: the host with its real window and WebView2, and the station it starts.
    The spec comes to its page over the browser's own port for developer tools (Playwright's way to a WebView2). The host takes every
    ``WEBVIEW2_*`` out of its environment, so that no other program can open such a port: here it clears a copy, and ours stays."""

    def __init__(self, folder: Path, home: Path, values: dict, python: Path, web: Path, parts: Path) -> None:
        import host_windows_rig as rig
        import station_children

        self.root = home / "EduBoticsStation"
        self.root.mkdir(parents=True, exist_ok=True)
        self._family: list = []                              # of the host, seen while it lived: one that is gone has no children any more
        self.port, self._tools = station_rig.a_port_of_its_own(), station_rig.a_port_of_its_own()
        (self.root / "settings.json").write_text(json.dumps({"port": self.port}))
        stage = station_children.Stage(folder / "stage")
        # Chromium lets rest what nobody looks at, and a runner has no screen. How it draws without a graphics card is its own choice, as on
        # a school's PC (Microsoft's „Basic Render Driver“): told to take SwiftShader, its graphics process, which stands above normal
        # priority, left the robot tier no processor and the arm no heartbeat (run 51776590609).
        switches = (f"--remote-debugging-port={self._tools}", "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding")
        given = {"station": station_rig.STATION, "before": [str(Path(__file__).resolve().parent), str(stage.folder), json.dumps(values)],
                 "notes": str(folder / "notes.txt"),
                 "more": f"import os; os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = {' '.join(switches)!r}; "
                         "start.os = type('Os', (), {'environ': dict(os.environ)})"}
        environment = {name: value for name, value in os.environ.items() if not name.startswith(("EDUBOTICS_", "HF_"))}
        self.process = subprocess.Popen(
            [str(python), "-X", "utf8", "-I", "-c", rig.HOST, json.dumps(given), "--web", str(web), "--parts", str(parts)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=0x08000000,
            env={**environment, "LOCALAPPDATA": str(home)})
        self._notes = folder / "notes.txt"
        self._said: list = []
        self._reader = threading.Thread(target=lambda: self._said.extend(
            line.decode("utf-8", "replace").rstrip() for line in self.process.stdout), daemon=True, name="host-output")
        self._reader.start()

    def __enter__(self) -> "Window":
        import urllib.request

        end = time.monotonic() + WINDOW_S
        while True:
            with contextlib.suppress(OSError):
                urllib.request.urlopen(f"http://127.0.0.1:{self._tools}/json/version", timeout=5).close()
                return self
            if self.process.poll() is not None or time.monotonic() > end:
                self.__exit__()
                raise AssertionError("\n".join(["no page: ", *self.output]))
            time.sleep(0.1)

    def __exit__(self, *exc) -> None:
        started = family.started_by(self.process.pid)
        self.process.kill()
        self.process.wait(station_rig.WITHIN_S)
        family.end_these(started)
        self._reader.join(station_rig.WITHIN_S)
        self.process.stdout.close()

    def ready(self) -> dict:
        return {"origin": f"http://127.0.0.1:{self.port}", "tools": f"http://127.0.0.1:{self._tools}"}

    @property
    def output(self) -> list:
        """What the host said, what it would have opened or shown in a box, and the logs of all."""
        notes = self._notes.read_text("utf-8").splitlines() if self._notes.exists() else []
        logs = [f"{path.name}: {line}" for path in sorted((self.root / "logs").glob("*.log"))
                for line in path.read_text("utf-8", "replace").splitlines()[-LINES:]]
        return [f"the host, exit {self.process.poll()}:", *self._said, *notes, *logs]

    def _shown(self):
        import host_windows_rig as rig

        return rig.Shown(rig.windows_of(self.process.pid, "EduBoticsStationWindow")[0])

    def x(self) -> None:
        self._family = family.started_by(self.process.pid)
        self._shown().x()

    def closes(self) -> dict:
        return self._ends()

    def logs_off(self) -> dict:
        """What Windows sends to a window at the end of a session, and waits for."""
        shown, self._family = self._shown(), family.started_by(self.process.pid)
        came, answer, _ = shown.send(0x11, 0, 0x80000000)
        assert came and answer == 1, "a yes at once"
        begun = time.monotonic()
        assert shown.send(0x16, 1, 0x80000000)[0]
        waited = time.monotonic() - begun
        return {**self._ends(), "seconds": waited}

    def dies(self) -> dict:
        started = family.started_by(self.process.pid)
        begun = time.monotonic()
        self.process.kill()
        self.process.wait(station_rig.WITHIN_S)
        left = who_stays(started, ENDS_S)                    # the station saves what there is, and only then goes
        return {"code": 0, "seconds": time.monotonic() - begun, "left": left}

    def _ends(self) -> dict:
        begun = time.monotonic()
        code = self.process.wait(ENDS_S)
        return {"code": code, "seconds": time.monotonic() - begun, "left": who_stays(self._family)}


def who_stays(started: list, within_s=None) -> list:
    """Of these processes, once they had time to go; then nobody."""
    import psutil

    left = [family.command_of(process)[-120:] for process in psutil.wait_procs(started, timeout=GOES_S if within_s is None else within_s)[1]]
    family.end_these(started)
    return left


class Lesson:
    def __init__(self, folder: Path, web: Path, python: Path, *, parts=None, measured=False, fallen_back=False, leader=False, code=False) -> None:
        self.folder = folder
        self.target = False                      # is the clip-on target on the arm
        self.pictures: dict = {}                 # when each was made, by the clock on the wall, which the page has as well
        self.began = time.monotonic()
        self.held_still: list = []               # from when to when we kept the robot tier from doing anything
        self.let_go = None                       # when the app was told to let go of the arm
        self.beside = full_pc.Beside(folder)
        self.robot = robot_stand.Apart(*[FALLEN_BACK] if fallen_back else [], leader=leader, cubes=CUBES if code else None)
        self.truth = kit_camera.Truth(self._tells)
        self.pc = capture_rig.Stage(folder / "pc", [{"name": "Turm", "fps": CAMERA_FPS, "kit": self.truth.port}])
        # The account's folder. On Windows as short as a real one: below a longer one no recording would fit, and the station says so.
        self.home = Path(os.path.realpath(tempfile.mkdtemp(prefix="", dir=os.environ["LOCALAPPDATA"]))) if parts else folder / "anna" / "local"
        (folder / "anna").mkdir(exist_ok=True)
        if measured:
            self._was_measured(self.home / "EduBoticsStation" / "kit")
        self._hub = contextlib.nullcontext()
        self.beats = folder / "beats"            # what each hand on a heartbeat's way noted (``beat_path``)
        self.beats.mkdir()
        tools, notes = str(Path(__file__).resolve().parent), f"import beat_path; beat_path.in_the_{{}}({str(self.beats)!r})"
        values = {"ARM_LINK": robot_stand.arm_link_at(self.robot.url, self.robot.leader, f"sys.path.append({tools!r}); {notes.format('arm_link')}"),
                  "CAMERAS": str(folder / "pc"), "TIER": notes.format("tier")}
        if leader:
            (folder / "hub").mkdir()
            self._hub = loopback_hub.server(folder / "hub")
            self.hub = self._hub.__enter__()
            # The station hands no such name on, or a school's variable would get the students' tokens.
            values["TIER"] += f"; import os; os.environ.update(HF_ENDPOINT={self.hub.endpoint!r}, HF_HUB_DISABLE_XET='1')"
        if code:
            import sandbox_rig

            if sys.platform == "win32":
                sandbox_rig.granted_window_station()
                values["SANDBOX_FOLDER"] = os.environ.get("EDUBOTICS_E2E_SANDBOX") or str(sandbox_rig.granted_runtime())
            else:
                values["TIER"] += f"; import lesson_code; lesson_code.serves({str(folder / 'programs')!r}, {sandbox_rig.java_home()!r})"
        self.app = Window(folder / "anna", self.home, values, python, web, parts) if parts else Station(folder / "anna", values, python=python, web=web)

    def _was_measured(self, kit_root: Path) -> None:
        """This account did the arm check of this kit and this arm on another day: what the real ``arm_check.run`` answers for it."""
        import calibrations
        from edubotics_proc import kit_calib
        from edubotics_station import ports

        (kit_root / "calib").mkdir(parents=True)
        own = kit_calib.ensure_own_folder(kit_root, ports.user_sid(), False) / kit_calib.CALIBRATION
        own.mkdir(exist_ok=True)
        record = {**calibrations.an_arm_check(seed=kit_camera.SEED), "board": f"02{self.robot.chip:010x}", "target_removed": True}
        (own / "arm_check.json").write_text(json.dumps(record), "utf-8")

    def _tells(self, number: int) -> dict:
        self.pictures[number] = time.time()
        return {"joints": self.joints()[:5], "target": self.target, "cubes": self.robot.mat and self.robot.mat["lie"]}

    def joints(self) -> list:
        return self.robot.poses[-1][1]

    def __enter__(self) -> "Lesson":
        self.app.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.beside.close()
        self.app.__exit__(*exc)
        self.robot.close()
        self.truth.close()
        self._hub.__exit__(*exc)
        if self.home.parent != self.folder / "anna":         # a runner is thrown away; a workstation is not
            shutil.rmtree(self.home, ignore_errors=True)

    # ── what the spec may ask ──────────────────────────────────────────────
    def does_arm(self) -> dict:
        """How it stands, asked of the servos themselves."""
        *joints, claw = self.joints()
        return {"joints": joints, "claw": claw, "powered": self.robot.now.powered, "held": self.robot.now.beaten}

    def does_near(self, joints: list, within_s: float) -> float:
        """How far the arm was from there at the nearest, in the last ``within_s``: the largest difference of one joint."""
        since = time.monotonic() - within_s
        return min(max(abs(a - b) for a, b in zip(joints, was)) for at, was in list(self.robot.poses) if at >= since)

    def does_hand(self, joints: list) -> None:
        """Somebody takes the limp arm and lays it there, within a second. Nobody turns a stiff one."""
        assert not self.robot.now.powered, "it is under power"
        self.robot.lay(joints)

    def does_close_requested(self) -> str:
        """The script the app's window runs in the page at its X."""
        from edubotics_host import host

        return host.CLOSE_REQUESTED

    def does_x(self) -> None:
        self.app.x()

    def does_lets_go(self) -> None:
        """The app is told now to let go of the arm, by „Stoppen“ or by its end. Until here somebody of it was there for the arm; from here on the
        heartbeats may end."""
        assert self.robot.now.beaten, "the board has heard nobody for a second, and nobody had told the app to let go"
        self.let_go = time.monotonic()

    def does_ends(self, how: str) -> dict:
        """``closes``, ``logs_off`` or ``dies``: the app goes. How it ended, after how many seconds, and whom of its processes it left."""
        from edubotics_proc import net

        ended = getattr(self.app, how)()
        # Nobody has the port any more, once Windows has let go of the last connections; elsewhere it rests for a minute after them.
        end = time.monotonic() + PORT_S
        while sys.platform == "win32":
            try:
                net.listen_exclusive(port=self.app.port).close()
                break
            except OSError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.1)
        return ended

    def does_takes(self) -> dict:
        """``lesson_takes.py``'s look at this account's datasets."""
        found = subprocess.run([sys.executable, str(Path(__file__).with_name("lesson_takes.py")), str(self.app.root / "datasets")],
                               capture_output=True, text=True, encoding="utf-8", timeout=TAKES_S)
        assert found.returncode == 0, found.stderr[-3000:]
        return json.loads(found.stdout.splitlines()[-1])

    def does_claw(self, within_s: float) -> float:
        """How far it was open at the least, in the last ``within_s``."""
        since = time.monotonic() - within_s
        return min(pose[5] for at, pose in list(self.robot.poses) if at >= since)

    def does_reached(self, across: float, down: float, within_s: float) -> dict:
        """Where the fingertips were nearest to that place in the last ``within_s``, in mm (``kit_camera.nearest_mm``). By the servos and by the kit
        as it is, not as the product has measured it."""
        since = time.monotonic() - within_s
        return kit_camera.nearest_mm([pose[:5] for at, pose in list(self.robot.poses) if at >= since], across, down)

    def does_cubes(self) -> dict:
        """Which cubes lie where, which one the claw has, and what was done with them (``lesson_code.mat``)."""
        return self.robot.mat

    def does_calibration(self) -> dict:
        """What the arm check has stored of this kit, held against the kit: how far its camera is from where it stands, in mm, and its focal
        length off in percent."""
        import numpy

        kit = kit_camera.the_kit()
        (stored,) = self.app.root.rglob("arm_check.json")
        found = json.loads(stored.read_text("utf-8"))
        return {"lens_off_mm": 1000 * float(numpy.linalg.norm(numpy.subtract(found["lens_w"], kit.cam.lens))),
                "focal_off_percent": 100 * abs(found["kb"]["f"] / kit.cam.f - 1), "poses": found["quality"]["poses_used"]}

    def does_clip(self, on: bool) -> None:
        """Somebody puts the target on the claw or takes it off, and needs a moment for it: whoever looks next sees no picture from before."""
        self.target = on
        time.sleep(CLIPS_S)

    def does_lead(self, on: bool) -> None:
        """Somebody takes the leader and turns it to and fro, or lays it down. Whether the arm follows is the app's."""
        self.robot.lead(on)

    def does_ages(self, shown: list) -> list:
        """``shown``: ``[when, in ms, and the number of the picture]``. How old each was then, in seconds."""
        return [at / 1000 - self.pictures[number] for at, number in shown]

    def does_places(self) -> dict:
        """Windows: the priority class of each of the app's programs; the browser's are many."""
        import psutil

        browser = {process.nice() for process in psutil.Process().children(recursive=True) if process.name() == "msedgewebview2.exe"}
        tier = _child("--arm-link")
        named = {"arm link": _child("--ipc-handle"), "robot tier": tier, "camera": _child("--pictures"), "station": tier.parent(), "window": tier.parent().parent()}
        return {name: int(process.nice()) for name, process in named.items()} | {"browser": sorted(map(int, browser))}

    def does_goes_on(self, phases: list, seconds: float) -> list:
        """``full_pc.goes_on``: this PC has more or less to do, one phase after the other, while the arm goes on with what it does."""
        import psutil

        def of(process):
            return lambda: sum(process.cpu_times()[:2])
        ours = {"robot tier": of(_child("--arm-link")), "arm link": of(_child("--ipc-handle")), "capture and camera": of(_child("--pictures")),
                "of it the camera": lambda: self.truth.spent_s, "rig": of(psutil.Process()), "its robot": of(psutil.Process(self.robot.process.pid))}
        return full_pc.goes_on(self.beside, self.robot, self.joints, phases, seconds, ours)

    def does_fills_the_pc(self, kind: str) -> None:
        self.beside.turns(kind)

    def does_moves(self, within_s: float = 0.25) -> bool:
        """Whether it moved in the last ``within_s``."""
        return full_pc.span(list(self.robot.poses), time.monotonic() - within_s, time.monotonic()) > full_pc.MOVES_RAD

    def does_stood(self, since: float) -> float:
        """How many seconds after ``since``, by the clock on the wall, the arm moved for the last time. Waits until it stands still."""
        begins, end = time.monotonic() - (time.time() - since), time.monotonic() + STANDS_S
        while True:
            try:
                return full_pc.stood(list(self.robot.poses), begins)
            except ValueError:
                if time.monotonic() > end:
                    raise
                time.sleep(0.05)

    def does_freezes_the_tier(self, seconds: float, into_s: float = 0.0, resting: bool = False) -> dict:
        """The robot tier alone stands still for so long, ``into_s`` after a movement began, or while the arm rests between two: the arm link, the
        station and the page go on. What the servos did, what the board says, and when, counted from the last heartbeat the board got."""
        tier, end = _child("--arm-link"), time.monotonic() + STANDS_S
        while self.does_moves(1.0 if resting else 0.1) == resting:
            if time.monotonic() > end:
                raise TimeoutError("it did not come to that")
            time.sleep(0.005)
        time.sleep(into_s)
        frozen = time.monotonic()
        tier.suspend()
        try:
            time.sleep(seconds)
            beaten = max(at for at in self.robot.beats if at <= frozen + 0.1)
            was, truths = list(self.robot.poses), list(self.robot.truths)
            goes = [at for (at, a), (_, b) in zip(was, was[1:]) if at > frozen and max(abs(x - y) for x, y in zip(a, b)) > full_pc.MOVES_RAD / 20]
            return {"beats_meanwhile": sum(at > beaten for at in self.robot.beats), "moved_until_s": round(max(goes, default=frozen) - beaten, 3),
                    "latched_at_s": next((round(truth.at - beaten, 3) for truth in truths if truth.at > beaten and truth.latch), None),
                    "latch": truths[-1].latch, "state": self.robot.state, "powered": truths[-1].powered}
        finally:
            tier.resume()
            self.held_still.append((frozen, time.monotonic()))

    def does_ended(self, name: str) -> list:
        """The exit code of each of the station's children of that name that is gone, by the station's own log."""
        return [int(code) for line in self.app.output for code in re.findall(rf"the {name} \(process \d+\) ended with code (-?\d+)", line)]

    def does_worked(self) -> list:
        """Who has had this PC's processors since the lesson began, the test's own programs and Windows' scanner among them."""
        return self.beside.during(self.began, time.monotonic())

    def does_log(self) -> list:
        self.beside.marks()
        time.sleep(LOOK_S)
        return [*self.beside.worked(), *self.app.output[-5 * LINES:]]

    def does_alone(self) -> dict:
        """The longest the board was without a heartbeat, in seconds: at 1.0 it stops the arm. It counts up to now, or up to where the app was told to
        let go: one that never came back is no small gap. For as long as we kept the tier from it, it is not the app's. ``at``: when that was, on the
        clock the logs have, ``where``: on which part of its way (``beat_path``), and ``then``: who had the PC's processors."""
        until = self.let_go or time.monotonic()
        beats = [at for at in list(self.robot.beats) if at < until]
        assert beats, "the board has never heard anybody"
        seconds, before, after = max((after - before - sum(max(0.0, min(after, woke) - max(before, froze)) for froze, woke in self.held_still), before, after)
                                     for before, after in zip(beats, [*beats[1:], until]))
        return {"seconds": seconds, "at": time.strftime("%H:%M:%S", time.localtime(time.time() - time.monotonic() + before)),
                "where": beat_path.where(self.beats, before, after), "then": self.beside.during(before, after)}


def _child(word: str):
    """The one process of this lesson that was started with that word."""
    import psutil

    found = []
    for process in psutil.Process().children(recursive=True):
        # One of the browser's, or gone by now; of one that is just ending macOS makes psutil say SystemError.
        with contextlib.suppress(psutil.Error, OSError, SystemError):
            found += [process] if word in process.cmdline() else []
    assert len(found) == 1, (word, found)
    return found[0]


def who_is_left(mark: Path) -> list:
    """Every process whose environment names that folder, the account's."""
    import psutil

    end = time.monotonic() + family.WITHIN_S
    while True:
        found = []
        for process in psutil.process_iter():
            with contextlib.suppress(psutil.Error, OSError):             # another account's, or gone by now
                if any(str(mark) in value for value in process.environ().values()):
                    found.append(family.command_of(process)[-200:])
        if not found or time.monotonic() > end:
            return found
        time.sleep(0.1)


def main() -> None:
    from edubotics_proc import spawn

    spawn.this_process_goes(spawn.HIGH)          # nor is this one a program of this PC (``lesson.mjs``)
    asked = argparse.ArgumentParser()
    asked.add_argument("folder", type=Path)
    asked.add_argument("--web", type=Path, help="without it the student build is made here")
    asked.add_argument("--window", type=Path, metavar="PARTS", help="Windows: the app with its own window; what stage_host.py staged for it")
    asked.add_argument("--measured", action="store_true", help="the arm check was done on another day")
    asked.add_argument("--fallen-back", action="store_true", help="the arm lies toward the tower")
    asked.add_argument("--leader", action="store_true", help="the arm has a leader, which lies in its holder until somebody takes it (robot_stand.py)")
    asked.add_argument("--code", action="store_true", help="a class that writes code: a cube lies on the mat, and Python and Java run (lesson_code)")
    asked.add_argument("--python", type=Path, default=Path(sys.executable))
    given = asked.parse_args()
    given.folder = given.folder.resolve()
    given.folder.mkdir(parents=True, exist_ok=True)
    out, lock = sys.stdout, threading.Lock()

    def say(**what) -> None:
        with lock:
            print(json.dumps(what), file=out, flush=True)
    sys.stdout = sys.stderr
    # A .venv-native that was copied with its tree still starts the app of the first one: a fault planted in the copy would not be in it.
    theirs = subprocess.run([str(given.python), "-X", "utf8", "-I", "-c", "import edubotics_robot; print(*edubotics_robot.__path__)"],
                            stdout=subprocess.PIPE, text=True, encoding="utf-8", check=True, timeout=station_rig.WITHIN_S).stdout.strip()
    ours = product_path.REPO / "native"
    assert os.path.samefile(theirs, ours / "engine" / "edubotics_robot"), (
        f"this Python starts {theirs}. Once: {given.python} -I {ours / 'packaging' / 'import_roots.py'} --write-pth")
    web = given.web or student_build.build(given.folder / "web")
    with Lesson(given.folder, web, given.python, parts=given.window, measured=given.measured, fallen_back=given.fallen_back,
                leader=given.leader, code=given.code) as lesson:
        say(ready=lesson.app.ready())
        for line in sys.stdin:
            order = json.loads(line)
            number, what = order.pop("id"), order.pop("do")
            try:
                say(id=number, said=getattr(lesson, f"does_{what}")(**order))
            except Exception as error:  # noqa: BLE001 - it is the spec's to judge
                say(id=number, failed=f"{type(error).__name__}: {error}")
    say(left=who_is_left(lesson.home))


if __name__ == "__main__":
    main()
