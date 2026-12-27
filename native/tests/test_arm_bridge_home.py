# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The way home: today's driver decides, on the board's readings, and what it refuses reaches no board (spec C, C4-09,
acceptance 2; Appendix 2 T13; brief point 7)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
REPO = TOOLS.parents[2]
sys.path.insert(0, str(TOOLS))
import product_path  # noqa: E402,F401  (the app's roots)

pytestmark = pytest.mark.stack
START = [0.0, 0.9, 0.9, 0.0, 0.0, 0.3]
HOME = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
INTO_THE_TABLE = [0.0, 2.9, 0.1, 0.0, 0.0, 0.3]
TICK = 0.0015339807878856412


@pytest.fixture
def tower(monkeypatch):
    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")


def rig_at(pose, **how):
    from bridge_rig import Rig
    import fake_link

    return Rig(fake_link.FakeLink(pose, **how))


def driver():
    from bridge_rig import Rig  # noqa: F401  (the shim first)
    from edubotics_robot.arm_bridge import driver

    return driver.node


def ask_for_home(rig, name="/v1/home"):
    from std_srvs.srv import Trigger

    return rig.call(Trigger, name)


def past_the_tower() -> list:
    """A limp start whose way home the driver's own check refuses at the tower."""
    limp = json.loads((REPO / "robotis_ai_setup/tests/fixtures/v1_limp_starts_b.json").read_text("utf-8"))
    for glide in limp["glides"]:
        pose = [*glide["start"], limp["claw_start"]]
        if glide["refused"] and driver().boot_home_floor_decision(pose)[0] and pose[1] < 3.0:
            assert driver().tower_glide_from(pose)[0] == "refused"
            return pose
    raise AssertionError("no such start in the fixture")


@pytest.mark.parametrize("where", ["at the tower", "in the table"])
@pytest.mark.parametrize("asked_by", ["the student", "/v1/home", "/edubotics/home_arm"])
def test_a_refused_glide_calls_no_link_method_and_keeps_torque(tower, where, asked_by):
    pose = past_the_tower() if where == "at the tower" else INTO_THE_TABLE
    sentence = driver().TOWER_GLIDE_REFUSAL_DE if where == "at the tower" else driver().BOOT_HOME_FLOOR_REFUSAL_DE
    with rig_at(pose) as rig:
        rig.ready()
        rig.link.latch("stop_key")
        rig.until(lambda: rig.states[-1]["state"] == "failed")
        before = rig.asked()
        if asked_by == "the student":
            assert rig.activate().success, "the way home is judged after the press was answered"
            rig.until(lambda: rig.states[-1]["message"] == sentence)
            assert rig.states[-1]["state"] == "failed"
        else:
            answer = ask_for_home(rig, asked_by)
            assert (answer.success, answer.message) == (False, sentence)
        time.sleep(0.2)
        assert rig.asked() == before, "the latch stands: no program moves an arm that no activation has freed"
        now = rig.bridge.readings.newest
        assert now.torqued and now.latches == {"stop_key"} and list(now.position) == pytest.approx(pose)


def test_the_tower_judges_the_reading_after_the_pull_in(tower, monkeypatch):
    """The claw 30 ticks below its window, which is where a limp arm may lie: the torque-on pulls it in."""
    judged: list = []
    node = driver()
    monkeypatch.setattr(node, "tower_glide_from", lambda pose, profile=None, whole=node.tower_glide_from:
                        judged.append(list(pose)) or whole(pose))
    with rig_at([*START[:5], -30 * TICK]) as rig:
        rig.link.answer("energise", "edge")          # nobody holds the arm before the student does
        rig.until(lambda: rig.states and rig.states[-1]["state"] == "failed")
        judged.clear()
        assert rig.activate().success
        rig.until(lambda: rig.asked()[-1][0] == "trajectory")
        assert judged and all(pose[5] >= -node.fg.TOWER_WINDOW_TOLERANCE_TICKS * TICK for pose in judged), judged
        first = rig.asked()[-1][1][1][0][1]
        assert first[5] == pytest.approx(0.0, abs=5 * TICK), "the glide begins where the arm is, not where it lay"


def test_a_joint_that_cannot_be_pulled_in_is_judged_at_once(tower):
    """After hand guiding, the one torque-on nobody looks at first (``torque.Power``): the claw 40° below its window."""
    from std_srvs.srv import SetBool

    with rig_at(START) as rig:
        rig.ready()
        assert rig.call(SetBool, "/v1/set_torque", data=False).success
        rig.link.on_its_thread(lambda: rig.link.position.__setitem__(5, -450 * TICK))
        rig.until(lambda: rig.bridge.readings.newest.position[5] < 0)
        begun = time.monotonic()
        assert rig.activate().success
        rig.until(lambda: rig.states[-1]["message"] == driver().TOWER_GLIDE_UNJUDGEABLE_DE)
        assert time.monotonic() - begun < 1.0
        assert "trajectory" not in [what for what, _ in rig.asked()]


@pytest.mark.parametrize("name", ["/v1/home", "/edubotics/home_arm"])
def test_the_glide_is_the_driver_s_own_and_one_message(name):
    with rig_at(START) as rig:
        rig.ready()
        answer = ask_for_home(rig, name)
        assert (answer.success, answer.message) == (True, "")
        what, (names, points, purpose) = rig.asked()[-1]
        assert (what, purpose, len(points)) == ("trajectory", "home", 150)
        assert names == list(driver().JOINT_NAMES)
        planned = driver().build_boot_home(START)
        assert points == [(at, list(pose)) for pose, at in planned]
        rig.until(lambda: list(rig.bridge.readings.newest.position) == pytest.approx(HOME))
        assert rig.states[-1]["state"] == "idle", "it activates nothing"


def test_a_limp_arm_is_energised_once_and_judged_by_a_new_reading():
    with rig_at(START) as rig:
        from std_srvs.srv import SetBool

        rig.ready()
        assert rig.call(SetBool, "/v1/set_torque", data=False).success
        rig.until(lambda: rig.bridge.readings.newest.state == "limp")
        before = len(rig.asked())
        assert ask_for_home(rig).success
        assert [what for what, _ in rig.asked()[before:]] == ["energise", "trajectory"]


def test_without_a_new_reading_there_is_no_glide():
    """The driver went on with the pose from before the torque-on. A stream that gives nothing for half a second is broken,
    and a limp arm has sunk since."""
    with rig_at(START) as rig:
        rig.ready()
        rig.link.sampling = False
        time.sleep(0.05)
        before = rig.asked()
        answer = ask_for_home(rig)
        from edubotics_robot.arm_bridge import driver as library

        assert (answer.success, answer.message) == (False, library.agent.MSG_NO_JOINTS)
        assert rig.asked() == before


def test_a_program_that_moves_the_arm_meanwhile_is_not_glided_over():
    """The pose the glide was judged from is no longer the arm's."""
    from bridge_rig import message

    with rig_at(START) as rig:
        rig.ready()
        since = rig.bridge.home.set_out()
        refusal = rig.bridge.home.begin(since)
        rig.server.rail.publish(message([(0.5, NEXT := [0.3, *START[1:]])]))
        rig.until(lambda: rig.asked()[-1][0] == "trajectory")
        glide = rig.bridge.home.glide(since)
        assert refusal is None and glide.generation is None and glide.refused_de == ""
        time.sleep(0.6)
        assert [given[2] for what, given in rig.asked() if what == "trajectory"] == ["program"]
        assert list(rig.bridge.readings.newest.position) == pytest.approx(NEXT)


def test_an_arm_that_does_not_arrive_is_sent_once_more_and_then_said(monkeypatch):
    """The driver's check of the arrival, on the card instead of in a log."""
    with rig_at(START) as rig:
        rig.ready()
        stuck = [0.0, 1.2, *START[2:]]
        rig.link._move = lambda now: (setattr(rig.link, "position", list(stuck)),
                                      setattr(rig.link, "state", "hold") if now - rig.link._begun > 1 else None)
        assert rig.activate().success
        state = rig.state("active", 20)
        from edubotics_robot.arm_bridge import driver as library

        assert state["message"] == library.agent.MSG_HOME_INCOMPLETE
        sent = [given for what, given in rig.asked() if what == "trajectory"]
        assert len(sent) == 2 and sent[1][1][0][1] == pytest.approx(library.node.build_boot_home(stuck)[0][0])


def test_the_second_try_is_judged_like_the_first(tower):
    """An arm that was held up stands where nobody judged it."""
    with rig_at(START) as rig:
        rig.ready()
        rig.link._move = lambda now: (setattr(rig.link, "position", list(INTO_THE_TABLE)),
                                      setattr(rig.link, "state", "hold") if now - rig.link._begun > 1 else None)
        rig.link.position = list(START)
        assert rig.bridge.rail.glide([(0.0, START), (0.5, START)], rig.bridge.rail.generation, rig.bridge.readings.stops)[0]
        said = rig.bridge.home.arrived(rig.bridge.rail.generation)
        assert said.startswith("[WARNUNG] Grundstellung nicht erreicht") and "Tischplatte" in said
        assert len([what for what, _ in rig.asked() if what == "trajectory"]) == 1


def stuck_at(rig, position) -> None:
    """The arm ends every glide here."""
    def ends(now) -> None:
        if rig.link.state == "moving":
            rig.link.position = list(position)
            if now - rig.link._begun > 0.2:
                rig.link.state = "hold"
    rig.link._move = ends


@pytest.mark.parametrize("arrives", [True, False])
def test_a_way_home_that_a_service_asked_for_is_checked_in_the_protokoll(monkeypatch, capfd, arrives):
    """Nobody waits for the service that long, and no card is about it."""
    from edubotics_robot.arm_bridge import home

    monkeypatch.setattr(driver().build_boot_home, "__defaults__", (0.2, 50.0))
    monkeypatch.setattr(home, "CHECKED_AFTER_S", 0.4)
    with rig_at(START) as rig:
        rig.ready()
        if not arrives:
            stuck_at(rig, [0.0, 1.2, *START[2:]])
        assert ask_for_home(rig).success
        time.sleep(1.6)
        from edubotics_robot.arm_bridge import driver as library

        incomplete = library.agent.MSG_HOME_INCOMPLETE
    assert capfd.readouterr().err.count(incomplete) == (0 if arrives else 1)


@pytest.mark.parametrize("second, said", [("latched", "its sentence"), ("overtaken", None)])
def test_a_second_try_the_board_does_not_take_ends_the_check(monkeypatch, second, said):
    import fake_link
    from edubotics_robot.arm_bridge import home

    monkeypatch.setattr(home, "CHECKED_AFTER_S", 0.4)
    with rig_at(START) as rig:
        rig.ready()
        stuck_at(rig, [0.0, 1.2, *START[2:]])
        generation, refusal = rig.bridge.rail.glide([(0.0, START), (0.2, START)], rig.bridge.rail.generation, rig.bridge.readings.stops)
        assert refusal is None
        rig.link.answer("trajectory", second)
        assert rig.bridge.home.arrived(generation) == (said and fake_link.sentence(second))
        assert sum(what == "trajectory" for what, _ in rig.asked()) == 2


def test_whoever_takes_the_rail_ends_the_check_of_the_arrival():
    from bridge_rig import message

    with rig_at(START) as rig:
        rig.ready()
        assert ask_for_home(rig).success
        generation = rig.bridge.rail.generation
        ended: list = []
        thread = threading.Thread(target=lambda: ended.append(rig.bridge.home.arrived(generation)))
        thread.start()
        rig.server.rail.publish(message([(0.5, START)]))
        thread.join(1.5)
        assert ended == [None]


def test_what_stops_the_arm_while_its_glide_is_asked_for_ends_the_check_at_once():
    with rig_at(START) as rig:
        rig.ready()
        rig.link.meanwhile("trajectory", rig.bridge.rail.interrupted)
        generation, refusal = rig.bridge.rail.glide([(0.0, START), (0.5, START)], rig.bridge.rail.generation, rig.bridge.readings.stops)
        begun = time.monotonic()
        assert refusal is None and rig.bridge.home.arrived(generation) is None
        assert time.monotonic() - begun < 1.0


@pytest.mark.parametrize("profile", ["legacy", "tower_v1"])
def test_the_real_board_goes_home(monkeypatch, profile):
    """Spec B's client, arm link and board on a simulated arm that sinks when it is limp (acceptance 13)."""
    from board_rig import Board
    from bridge_rig import Rig
    from edubotics_robot.arm_bridge.link_adapter import LinkAdapter

    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", profile)
    board = Board(START)
    adapter = LinkAdapter.from_connection(board.connection)
    adapter.close = board.close
    with Rig(adapter) as rig:
        rig.until(lambda: rig.bridge.readings.newest and rig.bridge.readings.newest.state == "hold")
        assert rig.activate().success
        assert rig.state("active")["message"] == "Der Roboter ist aktiv."
        assert board.goals() == pytest.approx(HOME, abs=0.002)
        assert list(rig.bridge.readings.newest.position) == pytest.approx(HOME, abs=0.05)


def test_an_arm_that_does_not_come_off_its_path_is_sent_nowhere():
    """It trails its goal by up to half a radian. A way home from such a reading threw the goal back by that, once at a load of 60: 0.446."""
    names = driver().JOINT_NAMES
    from edubotics_robot import texts_de
    from edubotics_robot.arm_bridge import home as way_home

    with rig_at(START) as rig:
        rig.ready()
        rig.link.trajectory(names, [(0.0, START), (60.0, [0.9, *START[1:]])], "program", rig.link.stops)
        rig.until(lambda: rig.bridge.readings.newest.state == "moving")
        rig.link.answer("stop_on_path", *["ok"] * 1000)            # the board says so and goes on
        before = rig.asked("stop_on_path")
        since = rig.bridge.home.set_out()
        glide = rig.bridge.home.glide(since)
        assert glide == way_home.Glide(refused_de=texts_de.MOTION_STAYS_DE) and rig.asked("stop_on_path") == before
        rig.until(lambda: rig.states)
        assert rig.activate().success
        rig.until(lambda: rig.states[-1]["state"] == "failed", 20.0)
        assert rig.states[-1]["message"].startswith(texts_de.MOTION_STAYS_DE[:40])
        assert not [given for what, given in rig.asked() if what == "trajectory" and "home" in given]
