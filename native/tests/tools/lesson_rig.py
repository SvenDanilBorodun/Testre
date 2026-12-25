# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One PC of a school for ``e2e/phase4.spec.mjs`` (spec C, C4-12b): the whole station with its own children, a V1 at the end of its
cable (``robot_stand``), the tower's camera before a simulated kit (``kit_camera``) and the real student build. The spec has the browser;
this has everything else, and the truth of it.

    python lesson_rig.py <folder> --web <the build>

Its first line is ``{"ready": {"origin": …, "key": …}}``. Then a line ``{"id": n, "do": …}`` is answered by ``{"id": n, "said": …}``: ``does``'s
methods. The end of its input ends all of it, and its last line says whether anybody of the app is left."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import threading

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1])]
import product_path  # noqa: E402,F401
import capture_rig  # noqa: E402
import kit_camera  # noqa: E402
import robot_stand  # noqa: E402

CAMERA_FPS = 15.0


class Station(robot_stand.Station):
    """Its one page is the spec's: the one-time key is still good."""

    def __enter__(self) -> "Station":
        try:
            self.port = self._event("port")["port"]
            self._event("ready")
        except BaseException:
            self.__exit__()
            raise
        return self


class Lesson:
    def __init__(self, folder: Path, web: Path, python: Path) -> None:
        self.folder = folder
        self.target = False                      # is the clip-on target on the arm
        self.robot = robot_stand.Robot()
        self.truth = kit_camera.Truth(lambda: {"joints": self.joints(), "target": self.target})
        self.pc = capture_rig.Stage(folder / "pc", [{"name": "Turm", "fps": CAMERA_FPS, "kit": self.truth.port}])
        self.station = Station(folder / "anna", self.robot, python, shared=folder / "kit", cameras=folder / "pc", web=web)

    def joints(self) -> list:
        return kit_camera.where_the_arm_stands(self.robot.arm)

    def __enter__(self) -> "Lesson":
        self.robot.__enter__()
        self.station.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.station.__exit__(*exc)
        self.robot.__exit__(*exc)
        self.truth.close()

    # ── what the spec may ask ──────────────────────────────────────────────
    def does_arm(self) -> dict:
        """How it stands, asked of the servos themselves."""
        return {"joints": self.joints(), "powered": self.robot.now.powered, "held": self.robot.now.beaten}

    def does_clip(self, on: bool) -> None:
        self.target = on

    def does_log(self) -> list:
        return self.station.output[-200:]


def main() -> None:
    asked = argparse.ArgumentParser()
    asked.add_argument("folder", type=Path)
    asked.add_argument("--web", type=Path, required=True)
    asked.add_argument("--python", type=Path, default=Path(sys.executable))
    given = asked.parse_args()
    given.folder.mkdir(parents=True, exist_ok=True)
    out, lock = sys.stdout, threading.Lock()

    def say(**what) -> None:
        with lock:
            print(json.dumps(what), file=out, flush=True)
    sys.stdout = sys.stderr
    with Lesson(given.folder, given.web, given.python) as lesson:
        say(ready={"origin": f"http://127.0.0.1:{lesson.station.port}", "key": lesson.station.key})
        for line in sys.stdin:
            order = json.loads(line)
            number, what = order.pop("id"), order.pop("do")
            try:
                say(id=number, said=getattr(lesson, f"does_{what}")(**order))
            except Exception as error:  # noqa: BLE001 - it is the spec's to judge
                say(id=number, failed=f"{type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
