# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``/edubotics/tower_state`` on the board's readings is the driver's own message (spec C, C4-09, acceptance 8; Appendix 2 T14).
What the driver decides in it, ``robotis_ai_setup/tests/test_tower_state_topic.py`` holds."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path[:0] = [str(TOOLS), *(str(TOOLS.parents[1] / name) for name in ("protocol", "armlink", "engine"))]

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
TOPIC = "/edubotics/tower_state"


@pytest.fixture
def tower(monkeypatch):
    """The rig on the tower, what it judged, and what a late page hears."""
    from bridge_rig import LATCHED, Rig
    import fake_link
    from edubotics_robot.arm_bridge import driver
    from std_msgs.msg import String

    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")
    judged: list = []
    monkeypatch.setattr(driver.node, "tower_glide_from", lambda pose, profile=None, whole=driver.node.tower_glide_from:
                        judged.append(list(pose)) or whole(pose))
    with Rig(fake_link.FakeLink(START)) as rig:
        rig.said = []
        rig.page.create_subscription(String, TOPIC, lambda said: rig.said.append((time.monotonic(), json.loads(said.data))), LATCHED)
        rig.judged = judged
        yield rig


def last(rig) -> dict:
    begun = time.monotonic()
    return rig.until(lambda: rig.said and rig.said[-1][0] > begun and rig.said[-1][1])


def test_it_says_twice_a_second_what_the_driver_says(tower):
    from edubotics_robot.arm_bridge import driver

    tower.ready()
    time.sleep(2.2)
    said = [state for _, state in tower.said]
    assert 4 <= len(said) <= 8 and [state["gen"] for state in said] == list(range(said[0]["gen"], said[0]["gen"] + len(said)))
    glide, part = driver.node.tower_glide_state(START)
    assert said[-1] == {"v": 1, "glide": glide, "fall": driver.node.tower_fall(START), "part": part, "gen": said[-1]["gen"]}
    assert said[-1]["glide"] == "clear" and said[-1]["fall"] in ("forward", "back", "unknown")


def test_it_is_judged_once_for_an_arm_that_stands_and_never_while_one_moves(tower):
    from bridge_rig import message

    tower.ready()
    last(tower)
    judged = len(tower.judged)
    time.sleep(1.2)
    assert len(tower.judged) == judged, "it stands"
    away = [1.0, 1.4, 1.4, 0.0, 0.0, 0.3]
    tower.server.rail.publish(message([(0, START), (2.5, away)]))
    tower.until(lambda: tower.bridge.readings.newest.state == "moving")
    moving = 0
    while (last(tower), tower.bridge.readings.newest.state)[1] == "moving":
        moving += 1
        assert len(tower.judged) == judged, "judged while a trajectory executes"
    assert moving >= 3
    tower.until(lambda: len(tower.judged) == judged + 1, 2)
    assert tower.judged[-1] == pytest.approx(away)


def test_a_cloud_run_is_a_motion_too(tower):
    from bridge_rig import message

    tower.ready()
    last(tower)
    judged = len(tower.judged)
    tower.server.start_a_run()
    for step in range(12):
        tower.server.rail.publish(message([(0, [step / 50, *START[1:]])]))
        time.sleep(0.1)
    assert len(tower.judged) == judged


def test_an_arm_nobody_reads_is_unjudgeable_after_a_second(tower):
    tower.ready()
    last(tower)
    tower.link.sampling = False
    time.sleep(0.4)
    assert last(tower)["glide"] == "clear", "the board calls it a fault after 1.0 s, not after one reading"
    tower.until(lambda: tower.said[-1][1]["glide"] == "unjudgeable", 3)
    assert (tower.said[-1][1]["fall"], tower.said[-1][1]["part"]) == ("unknown", None)
    tower.link.sampling = True
    tower.until(lambda: tower.said[-1][1]["glide"] == "clear", 3)


@pytest.mark.parametrize("profile", ["legacy", None])
def test_without_the_tower_there_is_no_topic(monkeypatch, profile):
    from bridge_rig import Rig
    import fake_link

    monkeypatch.delenv("EDUBOTICS_SCENE_CAMERA_PROFILE", raising=False)
    if profile:
        monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", profile)
    with Rig(fake_link.FakeLink(START)) as rig:
        rig.ready()
        time.sleep(0.6)
        assert rig.page.count_publishers(TOPIC) == 0
