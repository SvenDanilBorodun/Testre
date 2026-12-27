# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""When a reading was true, and not when it came (spec C, C4-09): the arm link stands still for a moment, its readings pile up,
and whoever asks for „a reading after this moment“ gets one from before it. A hand turned the joint in between.

The first test has a real arm link process on spec B's board, stopped and continued. The others have the fake link, whose
readings come by hand here, each with the age the test gives it; one for every place that decides by a reading's age."""

from __future__ import annotations

import multiprocessing
from pathlib import Path
import random
import sys
import threading
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path[:0] = [str(TOOLS), str(TOOLS.parent)]
import family  # noqa: E402
import product_path  # noqa: E402  (the app's roots)

from edubotics_proc import spawn  # noqa: E402
from test_arm_bridge_first_torque import START, energised, rig_at, the_shim, today, with_joint  # noqa: E402,F401

pytestmark = pytest.mark.stack
# No time limit for a write: pyserial's port over a socket or a pseudo-terminal looks at its clock once everything is sent, and a process
# that stood still in between reads „Write timeout“, a port that failed. Its Windows port, the product's, leaves the time to the driver.
# And one over a socket says of whatever lies there that it is one byte, so what had piled up came byte by byte: 0.4 s on a slow PC for
# half a second of readings. The product's port says how much there is.
ARM_LINK = product_path.CODE + ("import select, socket\nimport serial.urlhandler.protocol_socket as url\n"
                                "import edubotics_armlink.transport as port\nport.WRITE_TIMEOUT_S = None\n"
                                "def there(self):\n"
                                "    ready = select.select([self._socket], [], [], 0)[0]\n"
                                "    return len(self._socket.recv(65536, socket.MSG_PEEK)) if ready else 0\n"
                                "url.Serial.in_waiting = property(there)\n"
                                "from edubotics_armlink.__main__ import main\nsys.exit(main())")


class OnAWire:
    """The bridge in this process, the product's arm link in one of its own, the board at the end of its cable."""

    def __init__(self, **how) -> None:
        from bridge_rig import Rig
        from edubotics_robot.arm_bridge.link_adapter import LinkAdapter
        import robot_stand

        self.robot = robot_stand.Robot(START)
        ours, theirs = multiprocessing.Pipe(duplex=True)
        self.arm_link = spawn.spawn_child(
            spawn.python_argv("-c", ARM_LINK, "--ipc-handle", str(theirs.fileno()), "--follower", self.robot.url, "--leader", "none"),
            inherit_handles=[theirs.fileno()])
        theirs.close()
        self.rig = Rig(LinkAdapter.from_connection(ours), **how)
        self._ours = ours

    def __enter__(self) -> "OnAWire":
        self.robot.__enter__()
        try:
            self.rig.__enter__()
        except BaseException:
            self.arm_link.kill()
            self.robot.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        self.arm_link.kill()
        self.arm_link.wait(10)
        self.rig.__exit__(*exc)
        self._ours.close()
        self.robot.__exit__()

    def turn(self, joint: int, tick: int) -> None:
        with self.robot._wire.lock:
            servo = self.robot.arm.servos[joint - 1]
            servo.p += tick - servo.reading()


@pytest.mark.parametrize("stood_s", [0.15, 0.35])
def test_a_joint_that_was_turned_while_the_arm_link_stood_gets_no_torque(today, stood_s):  # noqa: F811
    from std_srvs.srv import SetBool

    with OnAWire(asked_for=False) as there:
        rig = there.rig
        rig.until(lambda: rig.bridge.holds() and rig.bridge.readings.newest and rig.bridge.readings.newest.beaten)
        time.sleep(0.5)
        answers: list = []
        press = threading.Thread(target=lambda: answers.append(rig.call(SetBool, "/v1/set_torque", data=True)))
        with family.standing_still(there.arm_link.pid):
            time.sleep(stood_s)                              # the board goes on saying where the arm stood
            there.turn(2, 50)
            press.start()
            time.sleep(0.05)
        press.join(10)
        time.sleep(0.2)
        assert not any(truth.powered for truth in there.robot.truths), "the servo turned the joint back by half a circle"
        assert (answers[0].success, answers[0].message) == (False, today.says(with_joint(2, 50)))


class ByHand:
    """The fake arm's readings stop; from then on the test gives each, as the board measured it at a moment it names."""

    def __init__(self, rig) -> None:
        self.rig, self.link = rig, rig.link
        rig.until(lambda: rig.bridge.readings.newest and not rig.bridge.readings.learns)
        self.link.on_its_thread(lambda: setattr(self.link, "sampling", False))
        self.stopped = time.monotonic()

    def comes(self, state: str, measured_s: float, position=START, arrival_s=None) -> None:
        from edubotics_robot.arm_bridge.link_iface import Sample

        on = state not in ("limp", "provision_fault", "boot_probing")
        self.link.on_its_thread(lambda: self.link.on_sample(Sample(
            time.monotonic() if arrival_s is None else arrival_s, measured_s - self.link._booted, self.link.boot_id, state, on, on,
            on, True, self.link.latches, tuple(position), (0.0,) * 6, (0.0,) * 6, self.link.stops)))

    def flow(self, state: str, position=START, times: int = 12) -> None:
        for _ in range(times):
            self.comes(state, time.monotonic(), position)
            time.sleep(0.01)

    def while_it(self, asks, happens, after_s: float = 0.05):
        """The answer to ``asks``, in the middle of which something ``happens``."""
        answers: list = []
        asking = threading.Thread(target=lambda: answers.append(asks()))
        asking.start()
        time.sleep(after_s)
        happens()
        asking.join(10)
        return answers[0]


def switch(rig, on: bool):
    from std_srvs.srv import SetBool

    return rig.call(SetBool, "/v1/set_torque", data=on)


@pytest.mark.parametrize("stood_s", [0.3, 2.3])             # past two seconds ``ClockMap`` has nothing to compare with
def test_the_look_before_the_torque(stood_s):
    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        time.sleep(stood_s)
        said = by_hand.while_it(lambda: switch(rig, True), lambda: by_hand.comes("limp", by_hand.stopped + 0.05))
        assert not said.success and energised(rig) == 0, "it stood well then, and nobody knows where it stands now"
        by_hand.while_it(lambda: switch(rig, True), lambda: by_hand.flow("limp"))
        assert energised(rig) == 1, "a new one is one"


def test_the_start_s_own_try_and_a_board_that_has_just_begun():
    """After a restart nobody knows the board's clock yet, and a backlog of its first readings teaches nothing."""
    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        rig.link.restart(holding=False)
        began = rig.link._booted
        time.sleep(0.4)
        arrival = time.monotonic()
        for number in range(12):
            by_hand.comes("limp", began + 0.03 * number, arrival_s=arrival)
        rig.bridge.power.by_itself = True
        time.sleep(0.15)
        assert rig.bridge.readings.learns and energised(rig) == 0
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))
        rig.until(lambda: energised(rig) == 1, 2)            # it had waited for that, and not looked in vain and paused


def test_readings_that_stop_before_anybody_knows_the_clock_are_none():
    """The start says why it does not switch the arm on, and does not wait for ever for what will not come."""
    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        rig.link.restart(holding=False)
        for _ in range(3):
            by_hand.comes("limp", time.monotonic())
        rig.bridge.power.by_itself = True
        rig.until(lambda: rig.bridge.power.refusal is not None, 3)
        assert energised(rig) == 0 and rig.bridge.readings.shown(1.0) is None


def test_what_is_known_of_the_board_s_clock_outlasts_the_connection():
    """The arm link shakes hands anew after each answer it did not get. The first readings after it may be a backlog too."""
    from edubotics_robot.arm_bridge.link_iface import LinkState

    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        time.sleep(0.8)
        for follower in ("connecting", "ok", "lost", "ok"):
            rig.link.on_its_thread(lambda follower=follower: rig.link.on_link_state(LinkState(follower, "absent", "ok")))
        by_hand.comes("limp", by_hand.stopped + 0.05)
        assert not rig.bridge.readings.learns and rig.bridge.readings.now(0.5) is None
        by_hand.comes("limp", time.monotonic())
        assert rig.bridge.readings.now(0.5) is not None


def test_the_arm_counts_as_held_only_by_the_board_s_own_word_from_the_first_reading_on():
    """While nobody knows how old a reading is, what it says of the heartbeats still counts."""
    from edubotics_robot.arm_bridge import link_iface

    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        rig.until(rig.bridge.holds)
        rig.link.restart(holding=False)
        by_hand.comes("limp", time.monotonic())
        assert rig.bridge.readings.learns and rig.bridge.holds()
        silent = rig.bridge.readings.newest._replace(beaten=False)
        assert isinstance(silent, link_iface.Sample)
        rig.link.on_its_thread(lambda: rig.link.on_sample(silent._replace(arrival_s=time.monotonic(), board_s=silent.board_s + 0.01)))
        assert rig.bridge.readings.learns and not rig.bridge.holds(), "it has heard no heartbeat yet"


def test_a_press_while_nobody_knows_the_board_s_clock():
    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        rig.link.restart(holding=False)
        said = by_hand.while_it(lambda: switch(rig, True), lambda: [by_hand.comes("limp", time.monotonic()) for _ in range(3)])
        assert not said.success and said.message and energised(rig) == 0


def test_the_way_home_begins_where_the_arm_stands():
    stood, stands = START, [0.2, 0.9, 0.9, 0.0, 0.0, 0.3]
    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        rig.link.on_its_thread(lambda: setattr(rig.link, "position", list(stands)))
        time.sleep(0.2)

        def both() -> None:
            by_hand.comes("hold", by_hand.stopped + 0.05, stood)
            time.sleep(0.05)
            by_hand.flow("hold", stands)
        assert by_hand.while_it(rig.activate, both).success
        rig.until(lambda: "trajectory" in [what for what, _ in rig.asked()])
        points = next(given for what, given in rig.asked() if what == "trajectory")[1]
        assert points[0][1] == pytest.approx(stands, abs=0.02)


def test_the_arrival_is_judged_by_where_the_arm_is_now(monkeypatch):
    from edubotics_robot.arm_bridge import driver, home

    monkeypatch.setattr(home, "CHECKED_AFTER_S", 0.4)
    far = [0.8, 1.3, 1.3, 0.5, 0.5, 0.3]
    with rig_at(far) as rig:
        by_hand = ByHand(rig.ready())
        asks = threading.Thread(target=rig.activate)
        asks.start()
        rig.until(lambda: "trajectory" in [what for what, _ in rig.asked()] or by_hand.comes("hold", time.monotonic(), far))
        since = time.monotonic()
        time.sleep(0.3)
        by_hand.comes("moving", since + 0.01, far)           # it was on its way, and this comes when it has arrived
        time.sleep(0.2)
        by_hand.flow("hold", driver.node.HOME_JOINTS_RAD)
        asks.join(10)
        assert rig.state("active")["message"] == driver.agent.MSG_ACTIVE
        assert [what for what, _ in rig.asked()].count("trajectory") == 1, "nobody sent it once more"


def test_the_way_home_after_the_pull_in_begins_where_the_arm_stands_then(monkeypatch):
    """The driver waits while a joint is pulled into its window, and has the last reading of that, however old."""
    from edubotics_robot.arm_bridge import driver

    monkeypatch.setenv("EDUBOTICS_SCENE_CAMERA_PROFILE", "tower_v1")
    outside, inside = [0.0, 1.2, 1.2, 0.0, 0.0, -0.05], [0.0, 1.2, 1.2, 0.0, 0.0, 0.1]
    monkeypatch.setattr(driver.node.FeetechArmNode, "_reading_after_pull_in", lambda reader, pose: (time.sleep(0.1), list(outside))[1])
    with rig_at(outside) as rig:
        by_hand = ByHand(rig.ready())
        assert by_hand.while_it(rig.activate, lambda: by_hand.flow("hold", inside, 25), 0.0).success
        rig.until(lambda: "trajectory" in [what for what, _ in rig.asked()])
        assert next(given for what, given in rig.asked() if what == "trajectory")[1][0][1] == pytest.approx(inside, abs=0.02)
    with rig_at(outside) as rig:
        by_hand = ByHand(rig.ready())
        monkeypatch.setattr(driver.node, "boot_home_tower_decision", lambda pose: (True, "", ""))
        by_hand.while_it(rig.activate, lambda: by_hand.flow("hold", outside, 6), 0.0)
        assert rig.state("failed")["message"] == driver.agent.MSG_NO_JOINTS
        assert "trajectory" not in [what for what, _ in rig.asked()], "nobody knows where it stands"


def test_an_off_whose_answer_was_lost():
    """The arm is stiff, and the reading from before its torque says it is limp."""
    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        rig.link.on_its_thread(lambda: setattr(rig.link, "state", "hold"))
        time.sleep(0.2)
        rig.link.answer("torque_off", "busy")
        said = by_hand.while_it(lambda: switch(rig, False), lambda: by_hand.comes("limp", by_hand.stopped + 0.05), 0.03)
        assert not said.success and not rig.bridge.power.in_the_hand


def test_a_torque_on_whose_answer_was_lost():
    """It is in the student's hand, so nobody looks first; and the reading from before the „off“ says it is stiff."""
    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        time.sleep(0.1)
        assert switch(rig, False).success and rig.bridge.power.in_the_hand
        time.sleep(0.2)
        rig.link.answer("energise", "busy")
        rig.link.meanwhile("energise", lambda: threading.Timer(0.05, by_hand.comes, ("hold", by_hand.stopped + 0.05)).start())
        assert not switch(rig, True).success


def test_a_stiff_reading_from_before_the_off_does_not_end_the_hand_guiding():
    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        time.sleep(0.15)
        before = time.monotonic() - 0.05
        assert switch(rig, False).success
        by_hand.comes("hold", before)
        assert rig.bridge.power.in_the_hand, "it was stiff then, and came late"
        time.sleep(0.05)
        by_hand.flow("hold", times=3)
        assert not rig.bridge.power.in_the_hand


def test_a_silence_of_the_board_that_the_line_hides_ends_the_hand_guiding():
    """The 12 V were gone for more than a second. The last reading before came late, so the two arrive close together."""
    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        assert switch(rig, False).success
        time.sleep(0.9)
        by_hand.comes("limp", by_hand.stopped + 0.05)
        assert rig.bridge.power.in_the_hand
        time.sleep(0.4)
        by_hand.comes("limp", time.monotonic(), with_joint(2, 50))
        assert not rig.bridge.power.in_the_hand


def test_a_line_that_stood_still_ends_no_hand_guiding():
    """… and the other way round: the board measured all the time, and nothing happened to the arm."""
    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        assert switch(rig, False).success
        time.sleep(1.3)
        for number in range(13):
            by_hand.comes("limp", by_hand.stopped + 0.1 * number)
        assert rig.bridge.power.in_the_hand


def test_an_off_for_an_arm_that_nobody_has_seen_lately_is_no_hand_guiding(today):  # noqa: F811
    """It had lost its power by itself, and a hand turned it before the student pressed: the next torque-on looks."""
    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        rig.link.on_its_thread(lambda: (setattr(rig.link, "state", "limp"), setattr(rig.link, "position", with_joint(2, 50))))
        time.sleep(0.7)
        by_hand.comes("hold", by_hand.stopped + 0.05)        # it stood then
        assert switch(rig, False).success and not rig.bridge.power.in_the_hand
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))
        assert by_hand.stopped and switch(rig, True).message == today.says(with_joint(2, 50))


def test_what_stands_in_the_way_is_not_over_by_a_reading_from_before_it():
    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        rig.link.on_its_thread(lambda: setattr(rig.link, "state", "limp"))
        time.sleep(0.1)
        by_hand.comes("limp", time.monotonic())
        time.sleep(0.1)
        before = time.monotonic() - 0.03
        assert not switch(rig, True).success and (refusal := rig.bridge.power.refusal)
        by_hand.comes("hold", before)
        assert rig.bridge.power.refusal == refusal
        by_hand.flow("hold")
        assert rig.bridge.power.refusal is None


def test_the_station_hears_of_a_torque_that_comes_until_a_reading_from_after_it():
    """``coming`` is over with what the arm did, and not with how it was before somebody asked."""
    with rig_at(START, asked_for=False) as rig:
        by_hand = ByHand(rig)
        power = rig.bridge.power
        time.sleep(0.1)
        power._asked_at, power.coming = time.monotonic(), True
        by_hand.comes("hold", by_hand.stopped + 0.05)
        assert power.coming
        time.sleep(0.05)
        by_hand.comes("hold", time.monotonic())
        assert not power.coming
        time.sleep(0.05)
        power._answered_at, power.coming = time.monotonic(), True
        by_hand.comes("limp", power._answered_at - 0.01)
        assert power.coming
        time.sleep(0.05)
        by_hand.comes("limp", time.monotonic())
        assert not power.coming


def test_an_off_between_the_look_and_the_question_leaves_the_arm_limp():
    """The „off“ takes no number of the rail's, for it waits for nobody. The torque-on went out behind it, and the arm was stiff in the
    student's hand for 40 ms, until the „off“ was said once more."""
    with rig_at(START, asked_for=False) as rig:
        rig.until(lambda: rig.bridge.readings.newest and not rig.bridge.readings.learns)
        power, refusal, looks = rig.bridge.power, rig.bridge.power._refusal, []

        def and_lets_go(reading):
            said = refusal(reading)
            looks.append(said)
            if len(looks) == 2:                  # the look in the rail's turn, the last thing before the question
                power.let_go()
            return said
        power._refusal = and_lets_go
        answer = switch(rig, True)
        assert looks == [None, None] and not answer.success and "energise" not in [call.what for call in rig.link.calls]


def test_a_press_in_a_stand_still_waits_for_the_end_of_the_backlog():
    """The first reading from after the press lies in the middle of what has piled up, and is as old as the rest of the stand-still when it
    comes. It ended the wait, and the look behind it asked for one of the last half second: „keine Gelenkdaten“, on a PC too slow to have
    drained the rest by then (GitHub's Linux, 2026-12-27)."""
    from std_srvs.srv import Trigger

    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        time.sleep(0.6)
        answers: list = []
        pressed = time.monotonic()
        press = threading.Thread(target=lambda: answers.append(rig.call(Trigger, "/edubotics/activate")))
        press.start()
        time.sleep(0.6)                          # the arm link goes on, and what it has read comes 20 ms apart
        measured = pressed - 0.05
        while time.monotonic() - measured > 0.03:
            by_hand.comes("hold", measured)
            measured += 0.05
            time.sleep(0.02)
        rig.link.on_its_thread(lambda: setattr(rig.link, "sampling", True))
        press.join(10)
        assert answers[0].success, answers[0]


def test_the_tower_s_word_is_no_older_than_the_board_s_silence():
    from edubotics_robot.arm_bridge import driver
    from edubotics_robot.arm_bridge.tower_state import TowerState

    with rig_at(START) as rig:
        by_hand = ByHand(rig.ready())
        tower = TowerState(rig.bridge.readings, threading.Event())
        assert not tower._bus_fault
        time.sleep(driver.node.READ_FAIL_STOP_S + 0.1)
        by_hand.comes("hold", by_hand.stopped + 0.05)
        assert tower._bus_fault


def test_an_hour_without_a_reading_teaches_anew():
    """A servo was silent; the two crystals drifted apart meanwhile, and what was the quickest way then is none now."""
    from edubotics_robot.arm_bridge import readings

    taught, now = readings.BoardTime(), 100.0
    for _ in range(200):
        now += 0.01
        taught.of(now + 0.002, now)
    now += 3600.0
    for late in (0.3, 0.25, 0.2):
        assert taught.of(now + 0.3, (now + 0.3 - late) + 0.36) <= now + 0.3 - late, "it is late, and the board's clock runs fast"


@pytest.mark.parametrize("seed", range(40))
def test_no_reading_is_ever_younger_than_it_is(seed):
    """Five minutes of a board, its line and this PC's clock, drawn: the line stands for up to a minute, and what has piled up comes all at
    once or drains slowly; the arm link gets so little of a busy PC that it falls behind, or stays as late as it is; readings are late, the
    clocks drift apart, this PC's leaps ahead. Never younger than it is; and as good as true once all has been well for a while. A monotonic
    clock does not leap: if one did, by less than ``FORGET_S``, a reading would be too old from then on, and never too young."""
    from edubotics_robot.arm_bridge import readings

    draw, now, taught = random.Random(seed), 1000.0, readings.BoardTime()
    drift, behind, quickest = draw.uniform(-1e-4, 1e-4), draw.uniform(-500, 500), draw.uniform(0.001, 0.015)
    stands_until, busy_until, pace, came, well, known, leapt, slow = 0.0, 0.0, 0.0, 0.0, 0.0, 0, False, 0
    for reading in range(30_000):
        now += 0.01
        if draw.random() < 0.0003:
            leap = draw.choice([0.4, 5.0, 60.0])
            now, behind, well, leapt = now + leap, behind + leap, 0.0, True
        if now > busy_until and well > 0.0 and draw.random() < 0.002:
            stands_until = now + draw.choice([0.05, 0.3, 1.0, 2.5, 60.0]) * draw.random()
            pace = draw.choice([0.0, 0.1, 0.5, 0.8, 0.9, 0.99, 1.0] if stands_until - now < 5.0 else [0.0, 0.1, 0.5, 0.8, 0.9])
            busy_until = stands_until + draw.uniform(0.0, 10.0)
        elif now > busy_until and well > 1.0 and (draw.random() < 0.0005 or reading > 15_000 and not slow):
            pace, busy_until = draw.choice([1.1, 1.5, 3.0]), now + draw.uniform(2.0, 4.0)
        before, came = came, max(now + quickest + draw.expovariate(1 / 0.002), stands_until, came + 0.01 * pace if now < busy_until else 0.0)
        leapt = leapt and came - before <= readings.FORGET_S     # else it learns anew
        said = taught.of(came, (now - behind) * (1 + drift))
        slow += came - now > 0.1 and 0.0 < came - before < 0.02
        well = 0.0 if came - now > 0.1 else well + 0.01
        assert said <= now, (now, came, said - now)
        known += said != readings.UNKNOWN
        assert well < 3.0 or leapt or said >= now - 0.045
    assert known > 10_000 and slow > 100


@pytest.mark.parametrize("pace_s", [0.0005, 0.005, 0.008, 0.0099, 0.01, 0.012])
def test_a_backlog_that_drains_slowly_is_as_old_as_it_is(pace_s):
    """The line stood for three seconds, and then a reading came each ``pace_s``: the board makes one in 10 ms. After a second of that they
    were taken for new, and were 1.87 s old."""
    from edubotics_robot.arm_bridge import readings

    taught, now, came = readings.BoardTime(), 100.0, 0.0
    for _ in range(3000):
        now += 0.01
        came = max(now + 0.002, came + pace_s if now > 105.0 else 0.0, 108.0 if 105.0 < now else 0.0)
        assert taught.of(came, now) <= now, f"{came - now:.2f} s old"
