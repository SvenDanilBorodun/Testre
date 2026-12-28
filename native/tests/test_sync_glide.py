# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""From the way home to a leader that leads (spec C, C5-02; ``sync_glide.py``), on the fake link: what is asked of the arm link and
in which order, what a student reads meanwhile, and how each start ends that is none. The planner's own way is
``test_guarded_glide.py``'s; the whole of it on the real tier and arm link ``test_teleop_gates.py``'s and
``test_v1_records_end_to_end.py``'s."""

from __future__ import annotations

import math
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import bridge_rig  # noqa: E402
from bridge_rig import HOME, Rig  # noqa: E402
from fake_link import FakeLink, sentence  # noqa: E402
from edubotics_robot import texts_de  # noqa: E402
from edubotics_robot.arm_bridge import driver, sync_glide  # noqa: E402

pytestmark = pytest.mark.stack
agent = driver.agent
START = (0.0, 0.9, 0.9, 0.0, 0.0, 0.3)
AWAY = (0.3, 0.9, 0.9, 0.4, -0.2, 0.2)


class Planner(bridge_rig.Server):
    """The node, whose way is a straight line of a second. ``refuses``: what its planner raises instead."""

    refuses = None
    takes_s = 0.0

    def plan_guarded_glide(self, start, target) -> list:
        self.planned = getattr(self, "planned", []) + [(list(start), list(target))]
        time.sleep(self.takes_s)
        if self.refuses is not None:
            raise self.refuses
        return [(n / 10, [a + (b - a) * n / 10 for a, b in zip(start, target)]) for n in range(1, 11)]


@pytest.fixture
def link(monkeypatch):
    bridge_rig.hurries(monkeypatch)
    link = FakeLink(START, leader=True)
    link.hand = lambda _now: AWAY
    return link


@pytest.fixture
def rig(link):
    with Rig(link, server=Planner) as rig:
        yield rig.ready()


def ends(rig, within_s: float = 30.0) -> dict:
    """The card, once the activation is through with it."""
    assert rig.activate().success
    return rig.until(lambda: rig.states[-1]["state"] in ("active", "failed") and rig.states[-1], within_s)


def without_its_leader(rig, sentence_de: str) -> dict:
    """The arm is home and well, and only the leader is not: the robot is active, and its card says so and why."""
    boxes, card = rig.notices(), ends(rig)
    assert (card["state"], card["message"], card["has_leader"]) == ("active", texts_de.lead_again(sentence_de), False)
    assert asked(rig)[-1] == "off" and rig.bridge.rail.shut_de == "" and not rig.bridge.rail.claimed
    assert rig.link.state == "hold" and rig.notices() == boxes, "the card is enough"
    return card


def told(rig) -> list:
    """What the card said, each once, with its step."""
    said: list = []
    for state in rig.states:
        if state["state"] == "activating" and (not said or said[-1] != (state["step"], state["message"])):
            said.append((state["step"], state["message"]))
    return said


def asked(rig) -> list:
    """The way home is ``home``, one to the leader ``glide``."""
    names = {"teleop_prepare": "prepare", "teleop_on": "on", "teleop_off": "off"}
    made = [names.get(what) or {"home": "home", "sync_glide": "glide"}.get(given[2]) for what, given in rig.asked()
            if what in names or what == "trajectory"]
    prepared = False
    for what in made:                            # never an „on“ without a PREPARE since the last one, whatever a test is about
        assert what != "on" or prepared, made
        prepared = what == "prepare" or prepared and what == "glide"
    return made


def test_the_arm_goes_home_then_to_the_leader_and_then_it_follows(rig, link):
    card = ends(rig)
    assert (card["state"], card["message"], card["has_leader"]) == ("active", agent.MSG_ACTIVE_TELEOP, True)
    assert asked(rig) == ["home", "prepare", "glide", "prepare", "on"]
    assert told(rig) == [("home", agent.MSG_STEP_HOME), ("sync", agent.MSG_STEP_SYNC), ("teleop", agent.MSG_STEP_TELEOP)]
    glide = next(given for what, given in rig.asked() if what == "trajectory" and given[2] == "sync_glide")
    assert glide[0] == bridge_rig.NAMES and glide[1][-1][1] == pytest.approx(AWAY), "all six joints, the claw included"
    (start, target), = rig.server.planned
    assert start == pytest.approx(HOME, abs=0.01) and target == pytest.approx(AWAY)
    assert link.state == "teleop"


def test_a_leader_in_its_holder_is_followed_at_once(rig, link):
    link.hand = lambda _now: tuple(q + 0.04 for q in HOME)
    card = ends(rig)
    assert card["message"] == agent.MSG_ACTIVE_TELEOP and asked(rig) == ["home", "prepare", "on"]
    calls = {call.what: call.at for call in link.calls}
    assert calls["teleop_on"] - calls["teleop_prepare"] < 0.5, "nobody waits for a glide that goes nowhere"


def held_up(link) -> None:
    """A hand or a box is in the arm's way home: the first try ends beside it, and the second goes through."""
    moves, begun = link._move, []

    def held(now) -> None:
        if link.state == "moving" and link._begun not in begun:
            begun.append(link._begun)
        moves(now)
        if len(begun) == 1:
            link.position[0] = 0.6
    link._move = held


def test_a_way_home_that_needs_a_second_try_goes_on_to_the_leader(rig, link):
    held_up(link)
    card = ends(rig)
    assert (card["state"], card["message"], card["has_leader"]) == ("active", agent.MSG_ACTIVE_TELEOP, True)
    assert asked(rig) == ["home", "home", "prepare", "glide", "prepare", "on"] and rig.bridge.rail.shut_de == ""


def test_a_stop_during_the_second_try_wins(rig, link):
    held_up(link)
    assert rig.activate().success
    rig.until(lambda: asked(rig) == ["home", "home"])
    link.latch("stop_key")
    assert rig.state("failed")["message"] == sentence("stop_key")
    time.sleep(0.5)
    assert asked(rig) == ["home", "home"] and rig.states[-1]["state"] == "failed" and rig.bridge.rail.shut_de


HANGS = (0.0, 0.029, -0.066, -0.014, 0.0, 0.0)   # beside its goals at HOME: the most weight the tower guard counts on, on the simulated arm


@pytest.fixture
def heavy(rig, link):
    """The arm has weight: what is read of it is beside what its servos are told."""
    link.hangs = HANGS
    return link


def test_an_arm_that_hangs_a_little_is_not_elsewhere(rig, heavy):
    """It went the slow way to a leader in its holder, four seconds, and dropped by five centimetres first."""
    heavy.hand = lambda _now: tuple(HOME)
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP and asked(rig) == ["home", "prepare", "on"]


def test_the_way_to_the_leader_begins_at_what_the_servos_are_told(rig, heavy):
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP and asked(rig) == ["home", "prepare", "glide", "prepare", "on"]
    (start, target), = rig.server.planned
    assert start == pytest.approx(HOME, abs=0.001) and target == pytest.approx(AWAY), "else each joint drops by what it hangs"


def test_a_leader_beyond_the_arm_s_end_is_approached_as_far_as_the_arm_goes(rig, link):
    link.hand = lambda _now: (1.65, *HOME[1:])
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP
    assert rig.server.planned[0][1][0] == pytest.approx(driver.node.JOINT_LIMITS_RAD[0][1])


def test_a_leader_in_a_hand_is_held_still_enough(rig, link):
    """No hand rests: it goes to and fro at 0.2 rad/s, and stays within 0.05 rad of its place."""
    link.hand = lambda now: tuple(q + 0.05 * math.sin(6 * now + joint) for joint, q in enumerate(AWAY))
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP and asked(rig) == ["home", "prepare", "glide", "prepare", "on"]
    assert texts_de.LEADER_HOLD_STILL_DE not in [said for _step, said in told(rig)]


def test_a_leader_that_is_moved_meanwhile_gets_a_second_way(rig, link):
    there = (0.9, *AWAY[1:])
    link.meanwhile("teleop_on", lambda: setattr(link, "hand", lambda _now: there))
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP and [target for _start, target in rig.server.planned][1] == pytest.approx(there)
    assert asked(rig) == ["home", "prepare", "glide", "prepare", "on"] + ["prepare", "glide", "prepare", "on"]
    assert told(rig)[-2:] == [("sync", texts_de.LEADER_HOLD_STILL_DE), ("teleop", agent.MSG_STEP_TELEOP)]


def test_a_leader_that_is_elsewhere_after_every_way_is_done_without(rig, link):
    link.answer("teleop_on", *["teleop_not_synced"] * 3)
    places = iter([0.3, 0.5, 0.7, 0.9])
    link.hand = lambda _now, where=[next(places)]: (where[0], *AWAY[1:])
    rig.until(lambda: rig.states)

    def steps() -> None:
        where = next(places)
        link.hand = lambda _now: (where, *AWAY[1:])
        link.meanwhile("teleop_on", steps)
    link.meanwhile("teleop_on", steps)
    without_its_leader(rig, texts_de.LEADER_HOLD_STILL_DE)
    assert asked(rig).count("glide") == 3 == 1 + sync_glide.SYNC_RETRIES
    assert [said for said in told(rig) if said[1] == texts_de.LEADER_HOLD_STILL_DE] == [("sync", texts_de.LEADER_HOLD_STILL_DE)] * 2


def test_an_object_in_the_claw_holds_no_start_up(rig, link):
    """The fingers stand on it, 0.7 rad from where the leader's are; the claw has arrived where it was told to go."""
    link.hangs = (0.0,) * 5 + (0.7,)
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP and asked(rig) == ["home", "prepare", "glide", "prepare", "on"]


def refusal(kind: str):
    from physical_ai_server.workflow import home_planner
    from physical_ai_server.workflow.handlers.motion import WorkflowError

    return {"floor": home_planner.FloorRefusal("… Grundstellung …"),
            "tower": home_planner.TowerRefusal(home_planner.TOWER_HOME_REFUSED_DE, "too_close"),
            "beside the tower": home_planner.TowerRefusal("Der Arm steht zu nah am Kameraturm.", "too_close"),
            "unjudged": home_planner.TowerRefusal("Der Abstand zum Kameraturm lässt sich nicht prüfen.", "unjudgeable"),
            "no model": WorkflowError("Roboter-Beschreibung nicht verfügbar.")}[kind]


@pytest.mark.parametrize("kind, says", [("floor", texts_de.LEADER_TOO_LOW_DE), ("tower", texts_de.LEADER_AT_THE_TOWER_DE),
                                        ("beside the tower", "Der Arm steht zu nah am Kameraturm."),
                                        ("unjudged", "Der Abstand zum Kameraturm lässt sich nicht prüfen."),
                                        ("no model", "Roboter-Beschreibung nicht verfügbar.")])
def test_a_way_the_planner_refuses_moves_nothing(rig, link, kind, says):
    rig.server.refuses = refusal(kind)
    without_its_leader(rig, says)
    assert asked(rig) == ["home", "prepare", "off"] and link.position == pytest.approx(HOME)


@pytest.mark.parametrize("asks, code", [("teleop_prepare", "leader_fingerprint"), ("teleop_prepare", "leader_torqued"),
                                        ("teleop_prepare", "leader_out_of_range"), ("teleop_prepare", "follower_on_leader_port"),
                                        ("teleop_on", "leader_out_of_range"), ("teleop_on", "latched"), ("teleop_on", "bad_mode")])
def test_what_no_moment_mends_ends_it_with_spec_bs_sentence(rig, link, asks, code):
    link.answer(asks, code)
    without_its_leader(rig, sentence(code))
    assert asked(rig).count("prepare" if asks == "teleop_prepare" else "on") == 1


@pytest.mark.parametrize("code", ["busy", "leader_lost", "teleop_prepare_stale"])
def test_what_a_busy_pc_misses_is_asked_again(rig, link, code):
    link.answer("teleop_on", code, code)
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP
    assert asked(rig).count("on") == 3 and asked(rig).count("glide") == 1, "the arm is there already"


def test_what_a_busy_pc_misses_three_times_is_said(rig, link):
    link.answer("teleop_on", "busy", "busy", "busy")
    without_its_leader(rig, sentence("busy"))


def test_after_a_stop_the_arm_is_moved_again_without_its_leader(rig, link):
    """What the STOP key has shut only an activation opens, and one whose leader cannot lead is one: „aktiv“ on the card, and each step by
    hand refused, would be the worst of both."""
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP
    link.latch("stop_key")
    rig.state("failed")
    link.answer("teleop_prepare", "leader_fingerprint")
    without_its_leader(rig, sentence("leader_fingerprint"))
    there = [*HOME[:4], 0.2, HOME[5]]
    rig.server.rail.publish(bridge_rig.message([(0.5, there)]))
    rig.until(lambda: link.position == pytest.approx(there))


def test_an_arm_nobody_sees_any_more_is_no_active_one(rig, link):
    """No reading comes behind the way home: that is the arm's, and nothing works without it."""
    link.meanwhile("teleop_prepare", lambda: setattr(link, "sampling", False))
    card = ends(rig)
    assert (card["state"], card["message"]) == ("failed", agent.MSG_NO_JOINTS)


def test_what_was_said_of_a_leader_is_over_with_the_next_activation(rig, link):
    link.answer("teleop_prepare", "leader_fingerprint")
    without_its_leader(rig, sentence("leader_fingerprint"))
    link.pull_the_leader_out()
    heard = len(rig.states)
    assert rig.activate().success
    rig.until(lambda: any(state["state"] == "activating" for state in rig.states[heard:]) and rig.states[-1]["state"] == "active")
    assert rig.states[-1]["message"] == "Der Roboter ist aktiv.", "there is none any more"


def test_the_arm_link_s_word_counts_and_not_a_lost_answer(rig, link):
    """SPEC-B §8.12: the answer says „busy“, and the arm follows."""
    link.lose("teleop_on")
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP
    assert asked(rig).count("on") == 1 and link.state == "teleop"


def test_an_ok_behind_which_the_arm_does_not_follow_is_none(rig, link):
    """The leader's cable, between the arm link's word and its answer."""
    link.answer("teleop_on", "ok")
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP
    assert asked(rig).count("on") == 2 and link.state == "teleop", "it is asked for again, and nobody was told that the arm follows"


def test_an_arm_that_something_holds_up_is_not_blamed_on_the_leader(rig, link):
    link.hand = lambda _now: (1.2, *AWAY[1:])

    def is_held() -> None:
        rig.until(lambda: link.state == "moving" and link.position[0] > 0.3)
        link.on_its_thread(lambda: link._path.__setitem__(slice(None), [(0.0, list(link.position)), (0.01, list(link.position))]))
    rig.until(lambda: True)
    import threading
    link.meanwhile("teleop_prepare", lambda: threading.Thread(target=is_held, daemon=True).start())
    without_its_leader(rig, texts_de.FOLLOWER_HELD_UP_DE)
    assert "on" not in asked(rig)


# ── what stops the arm meanwhile wins ───────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("moment", ["the first PREPARE", "the planning", "the way", "the second PREPARE", "the start"])
def test_the_stop_key_wins_at_every_moment(rig, link, moment):
    def key() -> None:
        link.latch("stop_key")
    if moment == "the first PREPARE":
        link.meanwhile("teleop_prepare", key)
    elif moment == "the start":
        link.meanwhile("teleop_on", key)
    elif moment == "the planning":
        plans = rig.server.plan_guarded_glide
        rig.server.plan_guarded_glide = lambda *given: (key(), plans(*given))[1]
    else:
        import threading

        def later() -> None:
            rig.until(lambda: len(rig.asked()) and any(what == "trajectory" and given[2] == "sync_glide" for what, given in rig.asked()))
            if moment == "the way":
                key()
            else:
                link.meanwhile("teleop_prepare", key)
        threading.Thread(target=later, daemon=True).start()
    card = ends(rig)
    assert (card["state"], card["message"]) == ("failed", sentence("stop_key"))
    time.sleep(0.3)
    assert link.state == "hold" and rig.states[-1]["state"] == "failed" and not rig.bridge.teleop.follows
    assert link._teleop != "on" and asked(rig)[-1] == "off"


def test_an_activation_after_that_leads_again(rig, link):
    link.meanwhile("teleop_on", lambda: link.latch("stop_key"))
    assert ends(rig)["state"] == "failed"
    assert ends(rig)["message"] == agent.MSG_ACTIVE_TELEOP
