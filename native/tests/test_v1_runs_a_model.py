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
from physical_ai_server.inference import cloud_texts_de  # noqa: E402

INFERENCING = 6


@pytest.fixture
def environment(tmp_path):
    with tempfile.TemporaryDirectory(prefix="c", ignore_cleanup_errors=True) as cache:
        yield tier_environment(tmp_path, EDUBOTICS_WRIST_CAMERA="1", HF_DATASETS_CACHE=cache)
        family.nobody_is_left(tmp_path)


class Pupil:
    """Holds the leader where the arm stands, and from there moves joint 1 to and fro."""

    def __init__(self) -> None:
        self._pose, self._since = list(led_arm.START), None

    def at(self, moment: float) -> list:
        moved = 0.2 * math.sin(1.5 * (moment - self._since)) if self._since else 0.0
        return [self._pose[0] + moved, *self._pose[1:]]

    def takes(self, pose) -> None:
        self._pose, self._since = list(pose), None

    def moves(self) -> None:
        self._since = time.monotonic()


class Lesson(led_arm.Lesson):
    def __init__(self, environment: dict, cloud: a_cloud.Cloud) -> None:
        super().__init__(environment, hand=Pupil(), before=a_cloud.answers_at(cloud.url))
        self.cloud = cloud

    def phase(self) -> int:
        return self.tier.heard["/task/status"][-1]["phase"]

    def records(self, name: str) -> None:
        """A take of three seconds, led from where the arm stands."""
        self.hand.takes(self.follower[-1][1])
        time.sleep(0.2)
        self.leads()
        assert self.starts(name, takes=1, seconds=3)["success"]
        self.hand.moves()
        assert self.ends() == ""
        assert self.teleop(False)["success"]

    def runs(self, seconds: float) -> dict:
        """A run from the page's Start to its „Stoppen“, and what the arm did in it against the model's plan."""
        told, first = len(self.tier.notices()), len(self.cloud.seen)
        began = time.monotonic()
        said = a_cloud.start(self.tier)
        assert said == {"success": True, "message": cloud_texts_de.STARTED_DE}
        self.tier.until(lambda: self.phase() == INFERENCING, 20.0)
        works = time.monotonic()
        time.sleep(seconds)
        asked = time.monotonic()
        assert a_cloud.stop(self.tier) == {"success": True, "message": cloud_texts_de.STOPPED_DE}
        self.tier.until(lambda: self.phase() == led_arm.READY, 5.0)
        time.sleep(1.0)
        seen = self.cloud.seen[first:]
        assert len({look.run for look in seen}) == 1
        behind, off = self.follows(seen, asked)
        way = np.array([q for at, q in self.follower if at > asked + 0.4])
        numbers = {"starts after s": round(works - began, 2), "looks": len(seen), "steps": seen[-1].step, "behind the plan ms": behind,
                   "off the plan rad": off, "stands still to rad": round(float(np.ptp(way, axis=0).max()), 4), "told": self.tier.notices()[told:]}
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
        assert led_arm.dataset(environment, "beides").num_episodes == 2
        assert [run["told"] for run in did] == [[]] * 5
        assert [reason for reason, _ in cloud.byes] == ["robot_stop"] * 5
        # The plan moves at 0.2 rad/s at most: a PC that stands still for half a second is off by a tenth of a radian.
        assert all(run["off the plan rad"][0] < 0.02 and run["off the plan rad"][1] < 0.1 for run in did), did
        assert all(run["stands still to rad"] < 0.005 for run in did), did


def test_another_robot_s_model_moves_nothing_and_the_next_start_works(environment):
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        stood = lesson.follower[-1][1]
        for model, says in ((a_cloud.OMX, cloud_texts_de.OTHER_ROBOT_DE), ({}, cloud_texts_de.OTHER_ROBOT_UNKNOWN_DE)):
            assert a_cloud.start(lesson.tier, model) == {"success": False, "message": says}
        time.sleep(0.5)
        assert cloud.hellos == [] and lesson.follower[-1][1] == pytest.approx(stood, abs=0.002) and lesson.tier.notices() == []
        assert lesson.runs(2.0)["told"] == []
