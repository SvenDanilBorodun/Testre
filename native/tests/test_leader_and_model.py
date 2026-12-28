# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One arm, and two who may move it: the leader in the student's hand (spec C, C5-02) and the student's trained model (C5-07). Each
with the other running, on its way, broken, stopped and gone, through every process of the product (``test_v1_runs_a_model.py``'s
lesson and its cloud). Whoever has the arm keeps it, who comes second reads why, and after a „Stopp“ either may have it."""

from __future__ import annotations

from pathlib import Path
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import bridge_rig  # noqa: E402,F401  (the driver's path)
from test_v1_runs_a_model import INFERENCING, Lesson, environment  # noqa: E402,F401
import a_cloud  # noqa: E402
import led_arm  # noqa: E402
from edubotics_robot import texts_de  # noqa: E402
from edubotics_robot.arm_bridge import driver  # noqa: E402
from physical_ai_server.inference import cloud_texts_de  # noqa: E402

pytestmark = pytest.mark.stack
LEADS = {"ok": True, "message": driver.agent.MSG_ACTIVE_TELEOP}


def says(answer: dict) -> dict:
    return {"ok": answer["ok"], "message": answer["message"]}


def follows(lesson) -> bool:
    """By the arm: it goes with the hand."""
    lesson.hand.moves()
    since = time.monotonic()
    time.sleep(1.5)
    return lesson.moved(since) > 0.1


def is_on_its_way(lesson) -> int:
    """„Leader verbinden“ with the leader elsewhere: the number of the press, once the arm has set out."""
    stood, number = lesson.follower[-1][1], lesson.asks_leader("enable")
    lesson.tier.until(lambda: led_arm.furthest(lesson.follower[-1][1], stood) > 0.2)
    return number


def goes_on(lesson) -> bool:
    """The run does, by the cloud and by the arm."""
    looks, since = len(lesson.cloud.seen), time.monotonic()
    time.sleep(1.5)
    return lesson.phase() == INFERENCING and len(lesson.cloud.seen) > looks + 4 and lesson.moved(since) > 0.02


def test_who_leads_keeps_the_arm_and_no_model_starts(environment):  # noqa: F811
    """Refused before the cloud hears of it, on the way to the leader and behind it. With the leader switched off the model runs."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        number = is_on_its_way(lesson)
        assert a_cloud.start(lesson.tier) == {"success": False, "message": texts_de.LEADER_BEGINS_DE}
        assert says(lesson.leader_answers(number)) == LEADS, "and the way went on"
        assert a_cloud.start(lesson.tier) == {"success": False, "message": texts_de.LEADER_LEADS_DE}
        assert follows(lesson) and cloud.hellos == [] and lesson.phase() == led_arm.READY and lesson.tier.notices() == []
        assert lesson.presses_leader("disable")["ok"]
        assert lesson.runs(2.0)["told"] == []


def test_a_model_that_runs_keeps_the_arm(environment):  # noqa: F811
    """While it loads and while it runs: the leader is not connected and not looked at, and no activation begins. None of these presses
    does anything to the run, nor does „Leader abschalten“. Once it is stopped, the leader may have the arm."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud) as lesson:
        tier = lesson.tier

        def nobody_else() -> None:
            for ask in ("enable", "check"):
                assert says(lesson.presses_leader(ask)) == {"ok": False, "message": texts_de.RUN_HAS_THE_ARM_DE}, ask
            assert lesson.presses_leader("disable")["ok"]
            assert tier.call("/edubotics/activate") == {"success": False, "message": texts_de.RUN_IS_ON_DE}
        cloud.silent = True
        assert a_cloud.start(tier)["success"]
        tier.until(lambda: cloud.hellos)
        nobody_else()
        cloud.silent = False
        tier.until(lambda: lesson.phase() == INFERENCING, 20.0)
        nobody_else()
        assert goes_on(lesson) and tier.notices() == [] and len({look.run for look in cloud.seen}) == 1
        assert a_cloud.stop(tier)["success"]
        time.sleep(0.3)                                      # the board leaves the run's mode at the rail's next look
        assert says(lesson.presses_leader("enable")) == LEADS
        assert follows(lesson) and tier.notices() == []


def test_a_leader_that_cannot_lead_keeps_no_model_from_the_arm(environment):  # noqa: F811
    """It is wished for and broken, and the activation says so: the model runs all the same. Repaired, it leads. Its cable is pulled
    while it leads, and is out and in again while the model runs: neither costs the run anything."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud, pressed=False) as lesson:
        tier = lesson.tier
        assert says(lesson.presses_leader("enable")) == {"ok": False, "message": texts_de.ACTIVATE_FIRST_DE}
        broken = lesson.leader.servo(13)
        torque_limit = broken.peek(16, 2)
        broken.poke(16, 1000, 2)
        lesson.activates()
        card = tier.cards()[-1]
        assert card["has_leader"] is False and "Alles, was ohne den Leader-Arm geht, funktioniert." in card["message"]
        assert lesson.runs(2.0)["told"] == []
        broken.poke(16, torque_limit, 2)
        assert says(lesson.presses_leader("enable")) == LEADS and follows(lesson)

        lesson.pulls_the_leader()
        tier.until(lambda: tier.cards()[-1]["has_leader"] is False, 10.0)
        assert tier.cards()[-1]["state"] == "active"
        lesson.works()
        assert goes_on(lesson)
        lesson.plugs_the_leader()
        tier.until(lambda: tier.said("arm_state")[-1]["leader_state"] == "ok", 20.0)
        assert goes_on(lesson)
        lesson.pulls_the_leader()
        tier.until(lambda: tier.said("arm_state")[-1]["leader_state"] != "ok", 20.0)
        assert goes_on(lesson) and len({look.run for look in cloud.seen}) == 2
        assert a_cloud.stop(tier)["success"]


def test_after_a_stopp_on_the_way_to_the_leader(environment):  # noqa: F811
    """Of an activation: it is none, and the model reads that; and before the stop that there is one. Of „Leader verbinden“: the robot
    stays active, and the model may have the arm."""
    with a_cloud.Cloud() as cloud, Lesson(environment, cloud, pressed=False) as lesson:
        tier = lesson.tier
        assert says(lesson.presses_leader("enable")) == {"ok": False, "message": texts_de.ACTIVATE_FIRST_DE}
        assert tier.call("/edubotics/activate")["success"]
        tier.until(lambda: tier.cards()[-1]["step"] == "sync", 30.0)
        assert a_cloud.start(tier) == {"success": False, "message": texts_de.NOT_WHILE_ACTIVATING_DE}
        assert lesson.presses_leader("disable")["ok"]
        tier.state("idle")
        assert a_cloud.start(tier) == {"success": False, "message": texts_de.NOT_ACTIVATED_DE} and cloud.hellos == []
        lesson.activates()
        assert lesson.runs(2.0)["told"] == []

        time.sleep(0.3)
        number = is_on_its_way(lesson)
        assert says(lesson.presses_leader("disable")) == {"ok": True, "message": texts_de.LEADER_IS_OFF_DE}
        assert lesson.leader_answers(number)["ok"] is False and tier.cards()[-1]["state"] == "active"
        assert lesson.runs(2.0)["told"] == []
