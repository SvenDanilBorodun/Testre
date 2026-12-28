# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the arm's power is, the servos say (spec C, C4-09; ``edubotics_proc.servo_torque``). Whoever reads
„Der Arm ist weich“ takes hold of it, so that is said only when all six were read as off. Mostly on spec B's own board, whose
servos somebody else switches; the truth is their own register."""

from __future__ import annotations

from pathlib import Path
import sys
import time

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path[:0] = [str(TOOLS), str(TOOLS.parent)]
from test_arm_bridge_first_torque import START, energised, rig_at, the_shim, today, with_joint  # noqa: E402,F401
from test_arm_bridge_small_rules import switch  # noqa: E402
from edubotics_boardproto import texts_de  # noqa: E402
from edubotics_proc import servo_torque  # noqa: E402
from edubotics_robot import texts_de as ours  # noqa: E402

pytestmark = pytest.mark.stack
SOON_S = 2.0
FOUND_STIFF_DE = texts_de.sentence("restart_hold")
COMMANDS = {"ENERGISE", "TORQUE_OFF", "TRAJ", "MODE", "STOP", "CLEAR_LATCH", "SETPOINT"}


class OnTheBoard:
    """The bridge on spec B's arm link and board. ``said``: ``torqued`` of each row, and whether a servo held when it went out."""

    def __init__(self, **how) -> None:
        from board_rig import Board
        from bridge_rig import Rig
        from edubotics_robot.arm_bridge.link_adapter import LinkAdapter

        self.board = Board(START)
        adapter = LinkAdapter.from_connection(self.board.connection)
        adapter.close = self.board.close
        self.rig, self.said = Rig(adapter, **how), []
        sends = self.rig.control.send
        self.rig.control.send = lambda event, **row: (sends(event, **row), self.said.append((row["torqued"], self.board.stiff())))

    def __enter__(self) -> "OnTheBoard":
        self.rig.__enter__()
        return self

    def __exit__(self, *exc) -> None:
        self.rig.__exit__(*exc)

    def stands(self):
        """Under power by the start's own try, which is over."""
        power = self.rig.bridge.power
        self.rig.until(lambda: self.rig.bridge.readings.newest and self.rig.bridge.readings.newest.torqued and not power.by_itself)
        return power

    def card(self, message: str) -> None:
        self.rig.until(lambda: self.rig.states and self.rig.states[-1]["message"] == message, SOON_S)

    def commands(self) -> list:
        with self.board.held():
            return [name for _, name, _, _ in self.board.softboard.host_frames if name in COMMANDS]

    def turn(self, joint: int, tick: int) -> None:
        with self.board.held():
            servo = self.board.arm.servos[joint - 1]
            servo.p += tick - servo.reading()


@pytest.mark.parametrize("servos", [(), (4,)])
def test_an_arm_that_somebody_else_switched_on_is_called_stiff_and_nothing_is_done_about_it(servos):
    """One servo is enough: whoever lifts the arm has it in the hand. The board finds them by itself, takes the arm over and holds it."""
    with OnTheBoard(asked_for=False) as there:
        there.card(ours.ARM_IS_LIMP_DE)
        there.rig.row(torqued=False, held=True)              # the first ones are from before the board has heard this session
        there.board.behind_its_back(*servos)
        there.card(FOUND_STIFF_DE)
        assert there.rig.row(torqued=True)["held"]
        with there.board.held():
            assert there.board.softboard.view()["torque_mask"] == sum(1 << servo - 1 for servo in servos or range(1, 7))
        since = len(there.said)
        time.sleep(1.0)
        assert set(there.commands()) <= {"STOP"} and there.board.stiff(), "nobody asked for a torque, nor for an off"
        assert not [torqued for torqued, _ in there.said[since:] if torqued is not True]


@pytest.mark.parametrize("servos", [(), (4,)])
def test_a_state_that_says_limp_beside_a_stiff_arm_is_not_believed(monkeypatch, servos):
    from board_rig import state_says_limp

    state_says_limp(monkeypatch)
    with OnTheBoard(asked_for=False) as there:
        there.rig.row(torqued=False)
        there.board.behind_its_back(*servos)
        there.rig.row(torqued=True)
        since = len(there.said)
        time.sleep(1.0)
        assert not [torqued for torqued, _ in there.said[since:] if torqued is not True], "a row goes out when something changes"
        assert there.rig.bridge.readings.newest.powered and not there.rig.bridge.readings.newest.torqued


def test_limp_is_said_once_every_servo_is_off_and_soon_then():
    """Three times on and off, once with the servos under power behind the board's back."""
    with OnTheBoard() as there:
        there.stands()
        for behind in (False, False, True):
            assert switch(there.rig, False).success
            off = time.monotonic()
            if behind:
                there.rig.row(torqued=False)
                there.board.behind_its_back()
                there.rig.row(torqued=True)
                there.rig.until(lambda: there.rig.bridge.readings.newest.whole)      # else it is no arm the student lets go of
                assert switch(there.rig, False).success
                off = time.monotonic()
            there.rig.row(torqued=False)
            assert time.monotonic() - off < SOON_S and there.rig.bridge.power.in_the_hand
            there.card(FOUND_STIFF_DE if behind else ours.ARM_IS_LIMP_DE)            # why it needs an activation stands there until then
            assert switch(there.rig, True).success
            there.rig.row(torqued=True)
        limp = [stiff for torqued, stiff in there.said if torqued is False]
        assert len(limp) >= 4 and not any(limp), "a row said limp beside a servo that held"


def test_an_off_whose_answer_was_lost_is_confirmed_by_the_servos():
    """… well within the 3.0 s the node gives its torque service. The arm link shakes hands anew meanwhile, and that is no reason
    to look before the next torque-on (the owner's decision)."""
    with OnTheBoard() as there:
        power = there.stands()
        there.board.lose("torque_off")
        asked = time.monotonic()
        assert switch(there.rig, False).success and power.in_the_hand and not there.board.stiff()
        assert time.monotonic() - asked < 2.7


def test_a_torque_on_whose_answer_was_lost_is_confirmed_by_the_arm():
    with OnTheBoard() as there:
        there.stands()
        assert switch(there.rig, False).success
        there.rig.row(torqued=False)
        there.board.lose("energise")
        assert switch(there.rig, True).success and there.board.stiff()


def test_a_servo_that_refuses_the_off_keeps_the_arm_stiff():
    with OnTheBoard() as there:
        there.stands()
        with there.board.held():
            refuses = there.board.arm.ignore_writes(4, 40, count=1000)
        assert not switch(there.rig, False).success and not there.rig.bridge.power.in_the_hand
        time.sleep(2 * servo_torque.READ_WITHIN_S)
        assert there.rig.control.rows[-1]["torqued"] is True and there.board.stiff()
        with there.board.held():
            there.board.arm.rules.remove(refuses)
        assert switch(there.rig, False).success
        there.rig.row(torqued=False)


def test_after_the_student_s_off_one_servo_under_power_ends_the_hand_guiding(today):  # noqa: F811
    """Somebody else has had a word with the arm: the next torque-on looks. Without that it does not (the owner's decision)."""
    with OnTheBoard() as there:
        power = there.stands()
        there.board.behind_its_back()
        assert switch(there.rig, False).success
        there.rig.row(torqued=False)
        time.sleep(2 * servo_torque.READ_WITHIN_S)
        assert power.in_the_hand, "it was read as stiff before the off, and that says nothing about after it"
        there.board.behind_its_back(3)
        there.rig.until(lambda: not power.in_the_hand, SOON_S)
        with there.board.held():
            there.board.arm.servos[2].reg[40] = 0
        there.turn(2, 50)
        there.rig.until(lambda: there.rig.bridge.readings.newest.position[1] < -3)
        assert switch(there.rig, True).message == today.says(with_joint(2, 50))


@pytest.mark.parametrize("servos", [(6,), (1, 3, 4, 5, 6)])
def test_letting_go_of_an_arm_of_which_some_servos_held_is_no_hand_guiding(today, servos):  # noqa: F811
    """The others were limp by themselves: nobody had let go of them, nobody had looked at them, and joint 2 hangs past its end. The
    student reads „stiff“, presses „weich“, and switches the arm on."""
    with OnTheBoard(asked_for=False) as there:
        there.card(ours.ARM_IS_LIMP_DE)
        there.board.behind_its_back(*servos)
        there.turn(2, 50)
        there.card(FOUND_STIFF_DE)
        assert switch(there.rig, False).success and not there.rig.bridge.power.in_the_hand
        there.rig.row(torqued=False)
        assert switch(there.rig, True).message == today.says(with_joint(2, 50))
        assert "ENERGISE" not in there.commands() and not there.board.stiff()


@pytest.mark.parametrize("lost", [1, 2, None])
def test_a_lost_word_on_a_servo_s_torque_ends_no_hand_guiding(lost):
    """Servo 3 answers its temperature, so the age of its old „on“ is young, and its torque not: once, twice, or never again."""
    with OnTheBoard() as there:
        power = there.stands()
        for wait in (0.0, 0.013, 0.031, 0.047):              # wherever in the round of the six the „off“ falls
            time.sleep(0.2 + wait)
            assert switch(there.rig, False).success
            with there.board.held():
                rules = there.board.arm.rules[:]
                there.board.arm.drop_replies(3, lost, 40)
            since = len(there.said)
            time.sleep(0.8)
            assert power.in_the_hand and not [torqued for torqued, _ in there.said[since:] if torqued]
            assert there.rig.control.rows[-1]["torqued"] is (None if lost is None else False), "nobody knows, or it is limp"
            with there.board.held():
                there.board.arm.rules[:] = rules
            assert switch(there.rig, True).success


def test_a_servo_whose_torque_nobody_can_read_is_never_called_limp():
    """It holds, by another program; the board started anew since and never had a word on its torque: there stands a 0."""
    with OnTheBoard(asked_for=False) as there:
        there.card(ours.ARM_IS_LIMP_DE)
        with there.board.held():
            there.board.arm.drop_replies(3, None, 40)
        there.rig.row(torqued=None)
        there.board.behind_its_back(3)
        since = len(there.said)
        time.sleep(2 * servo_torque.READ_WITHIN_S)
        there.board.restart()
        time.sleep(4 * servo_torque.READ_WITHIN_S)
        assert there.board.stiff() and False not in [torqued for torqued, _ in there.said[since:]]


@pytest.mark.parametrize("unread", [True, False])
def test_an_off_without_an_answer_is_confirmed_by_nobody_who_has_not_read_the_servos(unread):
    with rig_at(START) as rig:
        rig.ready()
        rig.link.unread = unread
        rig.link.lose("torque_off")
        assert switch(rig, False).success is not unread
        assert rig.bridge.power.in_the_hand is not unread


def test_what_was_said_of_the_arm_stands_until_somebody_has_read_it():
    """For a moment after an „off“ nobody knows. The card says no „limp“ then, and the station hears that nobody knows."""
    with rig_at(START) as rig:
        rig.ready()
        rig.until(lambda: rig.states[-1]["message"] == ours.ARM_IS_STIFF_DE)
        rig.link.unread = True
        assert switch(rig, False).success
        rig.row(torqued=None)
        time.sleep(1.2)
        assert rig.states[-1]["message"] == ours.ARM_IS_STIFF_DE
        rig.link.unread = False
        rig.row(torqued=False)
        rig.until(lambda: rig.states[-1]["message"] == ours.ARM_IS_LIMP_DE)


def test_at_the_beginning_nothing_is_said_of_an_arm_nobody_has_read(capfd):
    from edubotics_robot.arm_bridge import driver
    import fake_link
    from bridge_rig import Rig

    link = fake_link.FakeLink(START)
    link.unread = True
    with Rig(link, asked_for=False) as rig:
        rig.until(lambda: rig.bridge.readings.newest and rig.states)
        time.sleep(0.3)
        assert rig.states[-1]["message"] == driver.agent.MSG_IDLE and rig.control.rows[-1]["torqued"] is None
        assert ours.CAME_BACK_DE not in capfd.readouterr().err
        link.behind_its_back = True
        rig.row(torqued=True)
        time.sleep(0.2)
        assert f"{ours.CAME_BACK_DE} {ours.ARM_IS_STIFF_DE}" in capfd.readouterr().err
        assert energised(rig) == 0
