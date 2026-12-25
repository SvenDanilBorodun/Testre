# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One PC of a school for ``e2e/phase4.spec.mjs`` (spec C, C4-12b): the whole station with its own children, a V1 at the end of its
cable (``robot_stand``), the tower's camera before a simulated kit (``kit_camera``) and the real student build. The spec has the browser;
this has everything else, and the truth of it.

    python lesson_rig.py <folder> [--web <the build>] [--measured] [--fallen-back] [--leader]

Its first line is ``{"ready": {"origin": …, "key": …}}``. Then a line ``{"id": n, "do": …}`` is answered by ``{"id": n, "said": …}``: ``does``'s
methods. The end of its input ends all of it, and its last line, ``{"left": […]}``, names every process of the app that is still there."""

from __future__ import annotations

import argparse
import collections
import contextlib
import json
from pathlib import Path
import sys
import threading
import time

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import product_path  # noqa: E402,F401
import capture_rig  # noqa: E402
import family  # noqa: E402
import kit_camera  # noqa: E402  (it puts today's server package and its tests on the path)
import loopback_hub  # noqa: E402
import robot_stand  # noqa: E402
import station_rig  # noqa: E402
import student_build  # noqa: E402

CAMERA_FPS = 30.0
ENDS_S = 200.0                           # above ``STATION_PARENT_GONE_BUDGET_S`` and its last words
GOES_S = 2.0                             # a process that was told to end while the station did
TAKES_S = 300.0                          # 3 s for two takes on a workstation
FALLEN_BACK = (0.5836, 0.0, 1.4155, 0.5674, 0.0, 0.0)     # toward the tower: one of ``v1_limp_starts_b.json``'s refused starts
REMEMBERED_S = 10.0                      # how the arm stood, fifty times a second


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


class Lesson:
    def __init__(self, folder: Path, web: Path, python: Path, *, measured=False, fallen_back=False, leader=False) -> None:
        self.folder = folder
        self.target = self.leads = False         # is the clip-on target on the arm; does somebody lead it (``lesson_leader``)
        self.pictures: dict = {}                 # when each was made
        self.robot = robot_stand.Robot(*[FALLEN_BACK] if fallen_back else [])
        self._was: collections.deque = collections.deque(maxlen=int(REMEMBERED_S / 0.02))
        self._over = threading.Event()
        self._watch = threading.Thread(target=self._watches, daemon=True, name="how-it-stood")
        self.truth = kit_camera.Truth(self._tells)
        self.pc = capture_rig.Stage(folder / "pc", [{"name": "Turm", "fps": CAMERA_FPS, "kit": self.truth.port}])
        (folder / "anna").mkdir(exist_ok=True)
        if measured:
            self._was_measured(folder / "anna" / "local" / "EduBoticsStation" / "kit")
        self._hub = contextlib.nullcontext()
        values = {"BOARD": self.robot.url, "CAMERAS": str(folder / "pc")}
        if leader:
            (folder / "hub").mkdir()
            self._hub = loopback_hub.server(folder / "hub")
            self.hub = self._hub.__enter__()
            values["TIER"] = f"import lesson_leader; lesson_leader.takes_the_lead({self.truth.port}, {self.hub.endpoint!r})"
        self.station = Station(folder / "anna", values, python=python, web=web)

    def _was_measured(self, kit_root: Path) -> None:
        """This account did the arm check of this kit and this arm on another day: what the real ``arm_check.run`` answers for it."""
        import calibrations
        from edubotics_proc import kit_calib
        from edubotics_station import ports

        (kit_root / "calib").mkdir(parents=True)
        own = kit_calib.ensure_own_folder(kit_root, ports.user_sid(), False) / kit_calib.CALIBRATION
        own.mkdir(exist_ok=True)
        record = {**calibrations.an_arm_check(seed=kit_camera.SEED), "board": f"02{self.robot.board.chip:010x}", "target_removed": True}
        (own / "arm_check.json").write_text(json.dumps(record), "utf-8")

    def _tells(self, number: int) -> dict:
        self.pictures[number] = time.monotonic()
        return {"joints": self.joints()[:5], "target": self.target, "leads": self.leads}

    def joints(self) -> list:
        return kit_camera.where_the_arm_stands(self.robot.arm)

    def __enter__(self) -> "Lesson":
        self.robot.__enter__()
        self._watch.start()
        self.station.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.station.__exit__(*exc)
        self._over.set()
        self._watch.join(station_rig.WITHIN_S)
        self.robot.__exit__(*exc)
        self.truth.close()
        self._hub.__exit__(*exc)

    def _watches(self) -> None:
        while not self._over.wait(0.02):
            self._was.append((time.monotonic(), self.joints()))

    # ── what the spec may ask ──────────────────────────────────────────────
    def does_arm(self) -> dict:
        """How it stands, asked of the servos themselves."""
        *joints, claw = self.joints()
        return {"joints": joints, "claw": claw, "powered": self.robot.now.powered, "held": self.robot.now.beaten}

    def does_near(self, joints: list, within_s: float) -> float:
        """How far the arm was from there at the nearest, in the last ``within_s``: the largest difference of one joint."""
        since = time.monotonic() - within_s
        return min(max(abs(a - b) for a, b in zip(joints, was)) for at, was in list(self._was) if at >= since)

    def does_hand(self, joints: list) -> None:
        """Somebody takes the limp arm and lays it there, within a second. Nobody turns a stiff one."""
        from edubotics_boardproto import convert

        assert not self.robot.now.powered, "it is under power"
        begins = self.joints()
        for step in range(1, 51):
            for servo, sign, a, b in zip(self.robot.arm.servos, convert.JOINT_SIGNS, begins, joints):
                servo.p += convert.CENTER_TICK + (a + (b - a) * step / 50) * sign / convert.RAD_PER_TICK - servo.p
            time.sleep(0.02)

    def does_close_requested(self) -> str:
        """The script the app's window runs in the page at its X."""
        from edubotics_host import host

        return host.CLOSE_REQUESTED

    # ── the app's window, as far as there is none ──────────────────────────
    def does_window_closes(self) -> dict:
        """What the host does when the page has ended the environment: it hears ``close``, tells the station to end and waits for it."""
        assert self.station._event("close") and self.station.channel.send("shutdown", reason="window_closed") is None
        return self._ends()

    def does_logs_off(self) -> dict:
        self.station.channel.send("shutdown", reason="session_end")
        return self._ends()

    def does_host_dies(self) -> dict:
        self.station.channel.close()
        return self._ends()

    def _ends(self) -> dict:
        """``left``: whom the station itself has not ended; on Windows its job ends them with it."""
        import psutil

        from edubotics_proc import net

        begun, started = time.monotonic(), family.started_by(self.station.process.pid)
        code = self.station.process.wait(ENDS_S)
        seconds = time.monotonic() - begun
        left = [family.command_of(process)[-120:] for process in psutil.wait_procs(started, timeout=GOES_S)[1]]
        family.end_these(started)
        if sys.platform == "win32":              # nobody has the port any more; elsewhere it rests for a minute after its connections
            net.listen_exclusive(port=self.station.port).close()
        return {"code": code, "seconds": seconds, "left": left}

    def does_takes(self) -> dict:
        """``lesson_takes.py``'s look at this account's datasets."""
        import subprocess

        found = subprocess.run([sys.executable, str(Path(__file__).with_name("lesson_takes.py")), str(self.station.root / "datasets")],
                               capture_output=True, text=True, encoding="utf-8", timeout=TAKES_S)
        assert found.returncode == 0, found.stderr[-3000:]
        return json.loads(found.stdout.splitlines()[-1])

    def does_claw(self, within_s: float) -> dict:
        """How far it was open, and how far closed, in the last ``within_s``."""
        since = time.monotonic() - within_s
        was = [pose[5] for at, pose in list(self._was) if at >= since]
        return {"widest": max(was), "narrowest": min(was)}

    def does_calibration(self) -> dict:
        """What the arm check has stored of this kit, held against the kit: how far its camera is from where it stands, in mm, and its focal
        length off in percent."""
        import numpy

        kit = kit_camera.the_kit()
        (stored,) = (self.folder / "anna").rglob("arm_check.json")
        found = json.loads(stored.read_text("utf-8"))
        return {"lens_off_mm": 1000 * float(numpy.linalg.norm(numpy.subtract(found["lens_w"], kit.cam.lens))),
                "focal_off_percent": 100 * abs(found["kb"]["f"] / kit.cam.f - 1), "poses": found["quality"]["poses_used"]}

    def does_clip(self, on: bool) -> None:
        self.target = on

    def does_lead(self, on: bool) -> None:
        self.leads = on

    def does_age(self, number: int) -> float:
        """How old that picture is, in seconds."""
        return time.monotonic() - self.pictures[number]

    def does_log(self) -> list:
        return self.station.output[-200:]


def who_is_left(mark: Path) -> list:
    """Every process whose environment names that folder."""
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
    asked = argparse.ArgumentParser()
    asked.add_argument("folder", type=Path)
    asked.add_argument("--web", type=Path, help="without it the student build is made here")
    asked.add_argument("--measured", action="store_true", help="the arm check was done on another day")
    asked.add_argument("--fallen-back", action="store_true", help="the arm lies toward the tower")
    asked.add_argument("--leader", action="store_true", help="somebody can lead the arm, and the V1 records (lesson_leader)")
    asked.add_argument("--python", type=Path, default=Path(sys.executable))
    given = asked.parse_args()
    given.folder = given.folder.resolve()
    given.folder.mkdir(parents=True, exist_ok=True)
    out, lock = sys.stdout, threading.Lock()

    def say(**what) -> None:
        with lock:
            print(json.dumps(what), file=out, flush=True)
    sys.stdout = sys.stderr
    web = given.web or student_build.build(given.folder / "web")
    with Lesson(given.folder, web, given.python, measured=given.measured, fallen_back=given.fallen_back, leader=given.leader) as lesson:
        say(ready={"origin": f"http://127.0.0.1:{lesson.station.port}", "key": lesson.station.key})
        for line in sys.stdin:
            order = json.loads(line)
            number, what = order.pop("id"), order.pop("do")
            try:
                say(id=number, said=getattr(lesson, f"does_{what}")(**order))
            except Exception as error:  # noqa: BLE001 - it is the spec's to judge
                say(id=number, failed=f"{type(error).__name__}: {error}")
    say(left=who_is_left(given.folder))


if __name__ == "__main__":
    main()
