# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A pupil's own model drives the V1, every time (spec C, C5-07): through every process of the product, from the page's „In der Cloud
starten“ to the arm's servos, with a cloud on this computer (``tools/a_cloud.py``)."""

from __future__ import annotations

import json
import math
from pathlib import Path
import sys
import tempfile
import time

import numpy as np
import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import test_arm_link_on_a_serial_line  # noqa: E402,F401  (the paths of the board, the arm link and the line)
import product_path  # noqa: E402,F401  (the app's roots)
import a_cloud  # noqa: E402
import family  # noqa: E402
import led_arm  # noqa: E402
import reference_paths  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402

pytestmark = pytest.mark.stack
sys.path.append(reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT))
from edubotics_robot import texts_de  # noqa: E402
from physical_ai_server.inference import cloud_schedule, cloud_texts_de  # noqa: E402

INFERENCING = 6
LOOKS_EVERY_S = cloud_schedule.DEFAULTS["cadence_steps"] / a_cloud.FPS         # a healthy run; 0.1 s more at its start
LOOKS_AGAIN_S = LOOKS_EVERY_S + 0.45                         # what kept the arm waiting took 0.8 s and more
STANDS = 0.01                    # rad: the last of a movement that is being braked; the plan does twenty times that in a second


@pytest.fixture
def environment(tmp_path):
    with tempfile.TemporaryDirectory(prefix="c", ignore_cleanup_errors=True) as cache:
        yield tier_environment(tmp_path, EDUBOTICS_WRIST_CAMERA="1", HF_DATASETS_CACHE=cache)
        family.nobody_is_left(tmp_path)


class Pupil:
    """Holds the leader still, and when it is time turns joint 1 to and fro."""

    def __init__(self) -> None:
        self._since = None

    def at(self, moment: float) -> list:
        moved = 0.2 * math.sin(1.5 * (moment - self._since)) if self._since else 0.0
        return [led_arm.START[0] + moved, *led_arm.START[1:]]

    def rests(self) -> None:
        self._since = None

    def moves(self) -> None:
        self._since = time.monotonic()


class Lesson(led_arm.Lesson):
    """The student has switched the leader off, for a model needs the arm for itself, and has pressed „Roboter aktivieren“, unless
    ``pressed=False``."""

    def __init__(self, environment: dict, cloud: a_cloud.Cloud, pressed: bool = True) -> None:
        super().__init__(environment, hand=Pupil(), before=a_cloud.answers_at(cloud.url))
        self.cloud, self._pressed = cloud, pressed

    def __enter__(self) -> "Lesson":
        super().__enter__()
        try:
            assert self.presses_leader("disable")["ok"]
            if self._pressed:
                self.activates()
        except BaseException:
            self.__exit__()
            raise
        return self

    def activates(self) -> None:
        assert self.tier.call("/edubotics/activate")["success"]
        self.tier.state("active", 60.0)

    def phase(self) -> int:
        return self.tier.heard["/task/status"][-1]["phase"]

    def records(self, name: str) -> None:
        """A take of three seconds, with the leader switched on for it."""
        self.hand.rests()
        assert self.presses_leader("enable")["ok"]
        assert self.starts(name, takes=1, seconds=3)["success"]
        self.hand.moves()
        assert self.ends() == ""
        assert self.presses_leader("disable")["ok"]

    def works(self) -> int:
        """Start, until the arm is at work. How much the student had been told before."""
        told = len(self.tier.notices())
        assert a_cloud.start(self.tier) == {"success": True, "message": cloud_texts_de.STARTED_DE}
        self.tier.until(lambda: self.phase() == INFERENCING, 20.0)
        return told

    def is_over(self, within_s: float) -> float:
        """Waits until the robot has ended the run by itself. When that was."""
        self.tier.until(lambda: self.phase() == led_arm.READY, within_s)
        return time.monotonic()

    def moved(self, since: float) -> float:
        """How far any joint went after that moment, rad."""
        way = np.array([q for at, q in self.follower if at > since])
        return float(np.ptp(way, axis=0).max())

    def runs(self, seconds: float) -> dict:
        """A run from the page's Start to its „Stoppen“, and what the arm did in it against the model's plan."""
        first, began = len(self.cloud.seen), time.monotonic()
        told = self.works()
        works = time.monotonic()
        time.sleep(max(seconds, 4.5 * LOOKS_EVERY_S))        # the plan is known from look to look
        asked = time.monotonic()
        assert a_cloud.stop(self.tier) == {"success": True, "message": cloud_texts_de.STOPPED_DE}
        self.tier.until(lambda: self.phase() == led_arm.READY, 5.0)
        time.sleep(1.0)
        seen = self.cloud.seen[first:]
        assert len({look.run for look in seen}) == 1
        behind, off = self.follows(seen, asked)
        numbers = {"starts after s": round(works - began, 2), "looks": len(seen), "steps": seen[-1].step, "behind the plan ms": behind,
                   "off the plan rad": off, "stands still to rad": round(self.moved(asked + 0.6), 4), "told": self.tier.notices()[told:]}
        print(json.dumps(numbers, ensure_ascii=True))
        return numbers

    def follows(self, seen: list, until: float) -> tuple:
        """``(how many milliseconds the arm is behind the plan, how far off it: half of the time, at most)`` between the first look
        and ``until``. The observation for a step is made in the tick that sends that step's row."""
        clock, steps = np.array([look.at for look in seen]), np.array([look.step for look in seen], float)
        rows = [(at, q) for at, q in self.follower if clock[2] + 0.3 < at < min(until, clock[-1])]
        at, arm = np.array([at for at, _ in rows]), np.array([q for _, q in rows])
        run, best = seen[0].run, None
        for behind in range(0, 200, 5):
            planned = np.interp(at - behind / 1000, clock, steps)
            plan = np.array([self.cloud.model.row(run, step) for step in planned])
            off = np.abs(arm - plan).max(axis=1)
            half = (float(np.median(off)), behind, float(off.max()))
            best = min(best or half, half)
        return best[1], [round(best[0], 4), round(best[2], 4)]


def test_record_run_stop_and_again(environment):
    """A recording, three runs, a recording into the same dataset, two runs: nothing the student does before changes what comes."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        did = []
        for runs in (3, 2):
            lesson.records("beides")
            did += [lesson.runs(3.0) for _ in range(runs)]
        assert led_arm.Dataset(environment, "beides").num_episodes == 2
        assert [run["told"] for run in did] == [[]] * 5
        assert [reason for reason, _ in cloud.byes] == ["robot_stop"] * 5
        # The plan moves at 0.2 rad/s at most: a PC that stands still for half a second is off by a tenth of a radian.
        assert all(run["off the plan rad"][0] < 0.02 and run["off the plan rad"][1] < 0.1 for run in did), did
        assert all(run["stands still to rad"] < STANDS for run in did), did


def test_the_arm_does_not_wait_for_the_hugging_face_helper(environment):
    """The robot starts a helper for every upload and puts it away 2.5 s after its end, which used to take a second. All of it
    happens in this run, twice, and the arm goes on meanwhile."""
    environment["HF_ENDPOINT"] = "http://127.0.0.1:9"            # nobody is there: the upload is over soon
    folder = Path(environment["EDUBOTICS_DATA_ROOT"]) / "anna" / "v1_studio_wuerfel"
    (folder / "meta").mkdir(parents=True)
    (folder / "meta" / "info.json").write_text("{}", "utf-8")
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        lesson.tier.subscribes("/huggingface/status", "physical_ai_interfaces/msg/HFOperationStatus")
        lesson.works()
        for _ in range(2):
            heard = len(lesson.tier.heard.get("/huggingface/status", []))
            assert lesson.tier.call("/huggingface/control", mode="upload", repo_id="anna/v1_studio_wuerfel", local_dir=str(folder),
                                    repo_type="dataset", author="")["success"]
            lesson.tier.until(lambda: any(said["status"] == "Failed" for said in lesson.tier.heard.get("/huggingface/status", [])[heard:]), 60.0)
            time.sleep(4.0)
        assert lesson.phase() == INFERENCING
        asked = time.monotonic()
        assert a_cloud.stop(lesson.tier)["success"]
        looks = [look.at for look in cloud.seen]
        gaps = {round(look - looks[0], 1): round(later - look, 2) for look, later in zip(looks, [*looks[1:], asked])}
        longest = sorted(gaps.items(), key=lambda gap: -gap[1])[:3]
        print(json.dumps({"seconds of the run": round(asked - looks[0], 1), "the longest times without a look (when, s)": longest}))
        assert longest[0][1] < LOOKS_AGAIN_S, longest


def test_another_robot_s_model_moves_nothing_and_the_next_start_works(environment):
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        stood = lesson.follower[-1][1]
        for model, says in ((a_cloud.OMX, cloud_texts_de.OTHER_ROBOT_DE), ({}, cloud_texts_de.OTHER_ROBOT_UNKNOWN_DE)):
            assert a_cloud.start(lesson.tier, model) == {"success": False, "message": says}
        time.sleep(0.5)
        assert cloud.hellos == [] and lesson.follower[-1][1] == pytest.approx(stood, abs=0.002) and lesson.tier.notices() == []
        assert lesson.runs(2.0)["told"] == []


def test_before_the_press_no_model_starts(environment):
    """Refused with the button's name before the arm is claimed, and the cloud hears nothing of it. After the press it runs."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud, pressed=False) as lesson:
        stood = lesson.follower[-1][1]
        assert a_cloud.start(lesson.tier) == {"success": False, "message": texts_de.NOT_ACTIVATED_DE}
        time.sleep(1.0)
        lesson.tier.until(lambda: lesson.tier.heard.get("/task/status"))
        assert cloud.hellos == [] and lesson.phase() == led_arm.READY and lesson.follower[-1][1] == pytest.approx(stood, abs=0.002)
        assert lesson.tier.call("/edubotics/activate")["success"]
        assert a_cloud.start(lesson.tier) == {"success": False, "message": texts_de.NOT_WHILE_ACTIVATING_DE}
        lesson.tier.state("active", 60.0)
        assert lesson.runs(2.0)["told"] == [] and len(cloud.hellos) == 1


def test_a_slow_answer_and_a_lost_line(environment):
    """Slow: the arm stops when the plan runs out and goes on with the next one. Lost: after 15 s the run is over, the arm stands where
    it was, the student reads what it was, and once the line is back the next start works."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        lesson.tier.subscribes("/edubotics/cloud_inference_state", "std_msgs/msg/String")
        told = lesson.works()
        cloud.takes_s = 1.3                                  # half a plan lasts 0.8 s
        lesson.tier.until(lambda: a_cloud.states(lesson.tier)[-1]["phase"] == "holding", 10.0)
        cloud.takes_s = 0.08
        time.sleep(1.5)
        assert (lesson.phase(), lesson.tier.notices()[told:], a_cloud.states(lesson.tier)[-1]["phase"]) == (INFERENCING, [], "running")

        cloud.silent, gone = True, time.monotonic()
        over = lesson.is_over(30.0)
        assert 13.0 < over - gone < 17.0 and lesson.tier.notices()[told:] == [cloud_texts_de.stall_de(15.0)]
        assert lesson.moved(gone + 3.0) < STANDS, "a plan lasts 1.7 s, and after it the arm stands"
        assert cloud.byes == [] or cloud.byes[-1][0] == "stall"
        cloud.silent = False
        assert lesson.runs(2.0)["told"] == []


@pytest.mark.parametrize("role, named", [("scene", "Die Szenen-Kamera"), ("gripper", "Die Greifer-Kamera")])
def test_a_camera_that_is_gone(environment, role, named):
    """The run ends and says which; a start before the plug is back is refused in a moment and asks the cloud for nothing."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        told = lesson.works()
        time.sleep(0.5)
        which = led_arm.CAMERAS.index(role)
        gone = time.monotonic()
        lesson.cameras[which].close()
        over = lesson.is_over(10.0)
        assert 1.8 < over - gone < 4.0 and lesson.tier.notices()[told:] == [cloud_texts_de.source_stopped_de("camera", named)]
        time.sleep(0.5)
        assert lesson.moved(over + 0.3) < STANDS
        runs = len(cloud.hellos)
        assert a_cloud.start(lesson.tier) == {"success": False, "message": cloud_texts_de.source_silent_de("camera", named)}
        assert len(cloud.hellos) == runs and lesson.phase() == led_arm.READY
        lesson.cameras[which] = led_arm.Camera(role, lesson.tier.said("ready")[0]["ingest_port"], 30.0)
        time.sleep(1.0)
        assert lesson.runs(2.0)["told"] == []


def test_a_pause_of_the_computer(environment):
    """Under a second the run goes on. Over a second the board holds the arm and the run is over: nothing goes on by itself, and a new
    start needs „Roboter aktivieren“ first, as after everything the board ends."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        told = lesson.works()
        time.sleep(0.5)
        with family.standing_still(lesson.tier.process.pid):
            time.sleep(0.6)
        back = time.monotonic()
        time.sleep(2.0)
        assert (lesson.phase(), lesson.tier.notices()[told:]) == (INFERENCING, []) and lesson.moved(back + 1.0) > 0.02

        with family.standing_still(lesson.tier.process.pid):
            time.sleep(2.0)
        back = lesson.is_over(10.0)
        lesson.tier.until(lambda: texts_de.CLOUD_ARM_LINK_LOST_DE in lesson.tier.notices(), 5.0)
        time.sleep(3.0)
        assert lesson.phase() == led_arm.READY and lesson.moved(back + 0.3) < STANDS
        assert lesson.tier.notices()[told:] == [texts_de.CLOUD_ARM_LINK_LOST_DE], "one sentence, and nothing that says it goes on"
        lesson.activates()
        assert lesson.runs(2.0)["told"] == []
