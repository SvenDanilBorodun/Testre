# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How the leader stops leading (spec C, C5-02): the arm holds, the student reads one true sentence, and nothing goes on before he
presses. First what the bridge makes of each word of the arm link's, on the fake link; then the two that happen in a school, a cable
and a PC that stands still, in a whole lesson on the real robot tier, spec B's arm link and serial lines (``tools/led_arm.py``)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tools"), str(HERE)]
import test_arm_link_on_a_serial_line  # noqa: E402,F401  (the paths of the board, the arm link and the line)
import bridge_rig  # noqa: E402
import family  # noqa: E402
import led_arm  # noqa: E402
from bridge_rig import HOME, Rig  # noqa: E402
from edubotics_robot import texts_de  # noqa: E402
from edubotics_robot.arm_bridge import driver  # noqa: E402
from edubotics_robot.arm_bridge.link_iface import Answer  # noqa: E402
from fake_link import FakeLink, sentence  # noqa: E402
from test_robot_tier_boot import tier_environment  # noqa: E402
from test_v1_records_end_to_end import holds_what_was_done  # noqa: E402

pytestmark = pytest.mark.stack
agent = driver.agent
FOLLOWS = agent.MSG_ACTIVE_TELEOP


# ── on the fake link ────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def led(monkeypatch):
    """An active robot whose arm follows a leader in its holder."""
    bridge_rig.hurries(monkeypatch)
    link = FakeLink((0.0, 0.9, 0.9, 0.0, 0.0, 0.3), leader=True)
    link.hand = lambda _now: tuple(HOME)
    with Rig(link) as rig:
        rig.ready()
        assert rig.activate().success
        rig.until(lambda: rig.states[-1]["state"] == "active" and rig.states[-1]["message"] == FOLLOWS)
        yield rig


def card_says(rig, message: str) -> dict:
    """The page hears of it a moment after whoever did it."""
    return rig.until(lambda: rig.states[-1]["message"] == message and rig.states[-1])


def begins_again_by_itself(rig, heard: int, for_s: float = 1.5) -> list:
    time.sleep(for_s)
    return [what for what, _ in rig.asked()[heard:] if what in ("teleop_prepare", "teleop_on", "clear_latch", "trajectory", "energise")]


def test_a_leader_whose_cable_is_out_leaves_the_robot_active(led):
    link, heard = led.link, len(led.asked())
    link.pull_the_leader_out()
    says = texts_de.lead_again(sentence("leader_lost"))
    card = led.until(lambda: led.states[-1]["message"] == says and led.states[-1])
    assert (card["state"], card["has_leader"]) == ("active", False)
    led.until(lambda: link.state == "hold")
    assert begins_again_by_itself(led, heard) == [] and link.latches == frozenset()
    assert led.notices() == [says], "one box, though the arm link says it three times"
    led.row(leader_state="lost", follower_only=True, leader_busy=False)
    link.plug_the_leader_in()
    assert begins_again_by_itself(led, heard) == [], "a cable that is back is no press"
    assert led.bridge.teleop.enable().ok and link.state == "teleop"
    assert card_says(led, FOLLOWS) and led.notices() == [says]


def test_a_leader_that_stands_where_the_arm_cannot_go_is_named_with_its_joint(led):
    link = led.link

    def beyond() -> None:
        from edubotics_robot.arm_bridge.link_iface import Event

        link._says_teleop("lost", "leader_out_of_range")
        link.on_event(Event("leader_out_of_range", sentence("leader_out_of_range")))
    link.on_its_thread(beyond)
    says = texts_de.lead_again(sentence("leader_out_of_range"))
    assert led.until(lambda: led.states[-1]["message"] == says and led.states[-1])["state"] == "active"
    led.until(lambda: link.state == "hold")
    assert "Gelenk 2" in says and led.notices() == [says] and link.latches == frozenset()


def test_a_leader_without_power_is_told_as_one(led):
    """Its adapter answers and its servos do not: the board stops after its second without a reading, and knows no more."""
    led.link.on_its_thread(lambda: setattr(led.link, "leader_misses_a_servo", True))
    says = texts_de.over(texts_de.LEADER_SILENT_DE)
    assert led.state("failed")["message"] == says and led.notices() == [says]
    assert led.link.state == "hold" and "6-V-Netzteil (runder Stecker)" in says


def test_a_pc_that_stood_still_is_told_as_one(led):
    heard = len(led.asked())
    led.server.sees = False                      # the node's loop does not turn: no heartbeat
    says = texts_de.over(texts_de.PC_STOOD_STILL_DE)
    assert led.state("failed")["message"] == says
    led.server.sees = True
    assert begins_again_by_itself(led, heard) == [] and led.notices() == [says] and led.link.latches == {"teleop_lost"}
    led.link.hand = lambda _now: tuple(q + 0.02 for q in HOME)
    assert led.activate().success
    led.until(lambda: led.states[-1]["message"] == FOLLOWS)
    assert [what for what, _ in led.asked()[heard:]].count("clear_latch") == 1 and led.link.latches == frozenset()


@pytest.mark.parametrize("latch", ["stop_key", "tracking_stop", "servo_torque_lost", "runaway", "restart_hold", "link_lost", "collision"])
def test_whatever_stops_the_board_has_its_own_sentence_once_and_needs_the_activation(led, latch):
    link, heard = led.link, len(led.asked())
    link.latch(latch)
    card = led.state("failed")
    assert led.notices() == [card["message"]] and card["has_leader"] is True, "the next activation lets it lead again"
    assert card["message"] == texts_de.over(sentence({"runaway": "runaway_torque_off"}.get(latch, latch)))
    assert begins_again_by_itself(led, heard) == [] and link.latches == {latch}
    refused = led.bridge.teleop.enable()
    assert (refused.ok, refused.sentence_de) == (False, texts_de.ACTIVATE_FIRST_DE)


def test_a_bus_fault_and_an_arm_link_that_is_gone_end_it_too(led):
    led.link.die()
    assert led.state("failed")["message"] == texts_de.over(sentence("armlink_gone"))
    assert not led.bridge.teleop.follows and led.row(follower_only=False if led.bridge.teleop.wanted else True)


def test_switching_off_holds_the_arm_and_says_what_it_has_seen(led):
    assert led.bridge.teleop.disable().sentence_de == texts_de.LEADER_IS_OFF_DE
    assert led.link.state == "hold" and card_says(led, "Der Roboter ist aktiv.")["has_leader"] is False
    assert led.row(follower_only=True)
    assert led.notices() == []


def test_a_look_at_the_leader_reads_it_and_leaves_everything_as_it_is(led):
    """„Leader prüfen“, with the leader in its holder, or a little beside the pose the holder has."""
    teleop, link = led.bridge.teleop, led.link
    heard = len(led.asked())
    assert teleop.check() == Answer(True, "ok", texts_de.LEADER_IS_RIGHT_DE)
    assert led.asked()[heard:] == [] and link.state == "teleop", "one that leads is read already"
    assert teleop.disable().ok
    for off, says in ((0.04, texts_de.LEADER_IS_RIGHT_DE), (0.3, texts_de.LEADER_IS_OFF_BY_DE.format(joint=3, degrees=17))):
        link.hand = lambda _now, off=off: (*HOME[:2], HOME[2] - off, *HOME[3:])
        heard = len(led.asked())
        found = teleop.check()
        assert (found.ok, found.sentence_de) == (off < 0.05, says)
        assert [what for what, _ in led.asked()[heard:]] == ["teleop_prepare", "teleop_off"] and link.state == "hold"
    link.hand = lambda _now: (*HOME[:5], HOME[5] - 0.6)
    assert teleop.check().ok, "the claw is held by nobody's holder"
    assert card_says(led, "Der Roboter ist aktiv.") and led.notices() == []


def test_the_station_knows_how_it_is_before_the_page_has_its_answer(led):
    """Else the page asks right behind its answer, and still shows the way there."""
    said: list = []
    pressed = led.bridge.teleop.asked_by(SimpleNamespace(send=lambda event, **fields: said.append((event, fields["id"], fields["ok"]))),
                                         lambda: said.append(led.bridge.teleop.follows))
    pressed({"id": 7, "ask": "disable"})
    led.until(lambda: len(said) == 2)
    assert said == [False, ("leader_answer", 7, True)]


def test_an_off_nobody_answers_says_nothing_it_has_not_seen(led, monkeypatch):
    """„busy“ says nothing about the arm: the next readings do."""
    led.link.lose("teleop_off")
    assert led.bridge.teleop.disable().sentence_de == texts_de.LEADER_IS_OFF_DE, "the answer was lost, and the arm stands"
    assert led.bridge.teleop.enable().ok
    led.link.answer("teleop_off", "busy")        # and here nothing reached the board, the stop behind it neither
    led.link.answer("stop_on_path", *["busy"] * 100)
    refused = led.bridge.teleop.disable()
    assert (refused.ok, refused.sentence_de) == (False, texts_de.LEADER_OFF_UNSEEN_DE)


def test_who_has_switched_the_leader_off_gets_the_way_home_alone(led):
    assert led.bridge.teleop.disable().ok
    heard, cards = len(led.asked()), len(led.states)
    assert led.activate().success
    led.until(lambda: any(state["state"] == "activating" for state in led.states[cards:]) and led.states[-1]["state"] == "active")
    assert "teleop_prepare" not in [what for what, _ in led.asked()[heard:]] and led.states[-1]["message"] == "Der Roboter ist aktiv."
    assert led.bridge.teleop.enable().ok and card_says(led, FOLLOWS)


def test_the_wish_for_the_leader_stands_until_it_leads_or_is_switched_off(led):
    """„Leader verbinden“ on a robot that has to be activated first: who does as he is told has his leader then."""
    teleop = led.bridge.teleop
    for changes_his_mind in (False, True):
        assert teleop.disable().ok
        led.link.latch("stop_key")
        assert led.state("failed")["has_leader"] is False
        refused = teleop.enable()
        assert (refused.ok, refused.sentence_de) == (False, texts_de.ACTIVATE_FIRST_DE)
        led.until(lambda: led.states[-1]["has_leader"] is True)          # the card and the switch know of it before the activation
        led.row(follower_only=False)
        if changes_his_mind:
            assert teleop.disable().ok
        assert led.activate().success
        card_says(led, "Der Roboter ist aktiv." if changes_his_mind else FOLLOWS)


def test_a_press_while_the_arm_follows_is_refused_as_today(led):
    answer = led.activate()
    assert (answer.success, answer.message) == (False, agent.MSG_TELEOP_ALREADY_RUNNING)
    assert led.link.state == "teleop" and card_says(led, FOLLOWS)


# ── a whole lesson ──────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def environment(tmp_path):
    with tempfile.TemporaryDirectory(prefix="c", ignore_cleanup_errors=True) as cache:
        yield tier_environment(tmp_path, EDUBOTICS_WRIST_CAMERA="1", HF_DATASETS_CACHE=cache)
        family.nobody_is_left(tmp_path)


def test_the_leader_s_cable_comes_out_in_the_middle_of_a_take(environment):
    """The arm holds, the robot stays active, the take ends as C5-01 has it, and after the press the lesson goes on."""
    from physical_ai_server.data_processing import record_texts_de

    with led_arm.Lesson(environment) as lesson:
        tier = lesson.tier
        lesson.leads()
        assert lesson.starts("kabel", takes=3, seconds=3)["success"]
        lesson.hand.begins()
        lesson.reaches(led_arm.RECORDING, 2)
        time.sleep(0.8)
        lesson.pulls_the_leader()
        out = time.monotonic()
        tier.until(lambda: tier.cards()[-1]["has_leader"] is False)
        assert tier.cards()[-1]["state"] == "active"
        lesson.ends()
        ended = "[WARNUNG] " + record_texts_de.source_stop_de("leader", None, take_dropped=True)
        says = texts_de.lead_again(sentence("leader_lost"))
        assert sorted(dict.fromkeys(tier.notices())) == sorted([ended, says]), "what became of the arm, and of the take"
        stood = [pose for at, pose in lesson.follower if at > out + 0.5]
        assert max(led_arm.furthest(stood[0], pose) for pose in stood) < 0.01, "the arm holds"
        data = led_arm.dataset(environment, "kabel")
        assert data.num_episodes == 1
        holds_what_was_done(lesson, data, [0])

        assert tier.call("/workshop/jog", mode="joint", index=0, delta=0.1, target_x=0.0, target_y=0.0, target_z=0.0,
                         duration_s=0.5)["success"], "the robot is as good as one without a leader"
        lesson.hand.rests()
        lesson.plugs_the_leader()
        tier.until(lambda: tier.said("arm_state")[-1]["leader_state"] == "ok")
        time.sleep(1.0)
        assert tier.said("arm_state")[-1]["follower_only"] is True, "a cable that is back is no press"
        assert lesson.presses_leader("enable")["ok"]
        assert lesson.starts("kabel", takes=1, seconds=3)["success"]
        lesson.hand.begins()
        assert lesson.ends() == ""
        data = led_arm.dataset(environment, "kabel")
        assert data.num_episodes == 2
        holds_what_was_done(lesson, data, [1])


def test_a_pc_that_stands_still_ends_nothing_under_a_second_and_everything_behind_it(environment):
    """``D-20261225-an-interrupted-motion-is-over`` and its other side. How fast the arm catches up is a table in
    ``docs/KNOWN-ISSUES.md``: no code of ours bounds it, and nobody has decided yet whether some should."""
    with led_arm.Lesson(environment) as lesson:
        lesson.leads()
        lesson.hand.begins()
        time.sleep(1.0)
        for still_s in (0.2, 0.5):
            lesson.stands_still(still_s)
            assert lesson.behind() > 0.6 * still_s * led_arm.Hand.SPEED or still_s < 0.5, "the arm waited"
            lesson.tier.until(lambda: lesson.behind() < 0.3, 5.0)
            time.sleep(1.0)
            assert lesson.tier.cards()[-1]["has_leader"] is True and lesson.tier.said("arm_state")[-1]["follower_only"] is False
        assert lesson.tier.notices() == []
        lesson.stands_still(1.6)
        says = texts_de.over(texts_de.PC_STOOD_STILL_DE)
        assert lesson.tier.state("failed")["message"] == says
        lesson.tier.until(lambda: lesson.tier.notices())
        assert lesson.tier.notices() == [says]
        since = lesson.follower[-1][0]
        time.sleep(1.0)
        assert max(led_arm.furthest(lesson.follower[-1][1], pose) for at, pose in lesson.follower if at > since) < 0.01, "it holds"
        lesson.hand.rests()
        assert lesson.leads()["message"] == FOLLOWS, "home, to the leader, and on"
