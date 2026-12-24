# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``edubotics_proc.servo_torque``: an arm is called limp only when its six servos were read as off (spec C, C4-09)."""

from __future__ import annotations

from pathlib import Path
import random
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from edubotics_proc import servo_torque  # noqa: E402

pytestmark = pytest.mark.depsfree
ALL = 0b111111
NEVER_READ = 0xFFFF                          # the firmware's ``age_cycles`` then (``health.c``)


def health(*on, age=1) -> list:
    """Six servos, each read ``age`` cycles ago; ``on``: the numbers of those that said 1."""
    return [{"torque_enable": int(number in on), "age_cycles": age} for number in range(6)]


@pytest.fixture
def arm():
    return servo_torque.ServoTorque()


def test_the_board_s_belief_alone_is_enough_for_yes_and_never_for_no(arm):
    assert arm.state(1.0, 7, 0b100) is True, "one servo that holds is a held arm"
    assert servo_torque.ServoTorque().state(1.0, 7, 0) is None


@pytest.mark.parametrize("stiff", [(0,), (5,), (0, 1, 2, 3, 4, 5)])
def test_a_servo_that_says_so_is_under_power_whatever_the_board_believes(arm, stiff):
    arm.health(1.0, health(*stiff))
    assert arm.state(1.01, 7, 0) is True


def test_all_six_read_as_off_is_limp_and_five_are_not(arm):
    arm.health(1.0, health())
    assert arm.state(1.01, 7, 0) is False
    five = servo_torque.ServoTorque()
    five.health(1.0, [*health()[:5], {"torque_enable": 0, "age_cycles": NEVER_READ}])
    assert five.state(1.01, 7, 0) is None, "a servo nobody has read yet has a 0 in its place"


def test_a_read_from_before_the_off_says_nothing_after_it(arm):
    """Else the arm would be stiff for a moment after every „off“, and the hand guiding over that it had begun."""
    arm.state(1.00, 7, ALL)
    assert arm.state(1.01, 7, 0) is None
    arm.health(1.01, health(0, 1, 2, 3, 4, 5, age=0))        # read in the very cycle that let go of them, before it did
    assert arm.state(1.02, 7, 0) is None
    arm.health(1.11, health(3, age=3))
    assert arm.state(1.12, 7, 0) is True, "this one was read after it, and holds"
    arm.health(1.21, health(age=3))
    assert arm.state(1.22, 7, 0) is False


def test_an_off_for_an_arm_the_board_believed_limp_makes_the_reads_before_it_old_as_well(arm):
    arm.health(1.0, health(0, 1, 2, 3, 4, 5))
    assert arm.state(1.01, 7, 0) is True
    arm.let_go()
    assert arm.state(1.02, 7, 0) is None
    arm.health(1.11, health(age=3))
    assert arm.state(1.12, 7, 0) is False


def test_an_old_read_is_none(arm):
    arm.health(1.0, health(age=0))
    assert arm.state(1.0 + servo_torque.READ_WITHIN_S - 0.01, 7, 0) is False
    assert arm.state(1.0 + servo_torque.READ_WITHIN_S + 0.01, 7, 0) is None
    arm.health(9.0, health(2, age=0))
    assert arm.state(9.0 + servo_torque.READ_WITHIN_S + 0.01, 7, 0) is None


@pytest.mark.parametrize("boot_id, board_s", [(8, 60.0), (7, 0.2)])
def test_what_was_read_before_the_board_began_anew_is_gone(arm, boot_id, board_s):
    arm.health(59.9, health())
    assert arm.state(59.95, 7, 0) is False
    assert arm.state(board_s, boot_id, 0) is None


@pytest.mark.parametrize("seed", range(20))
def test_it_never_calls_a_stiff_arm_limp(seed):
    """A board in cycles as the firmware runs them: one servo read in each, all six sent in every tenth. Drawn: the board's own
    „on“ and „off“, servos that refuse the off, servos somebody else switches, servos and messages that are lost. „Limp“ is right
    when each servo was off at some moment within ``READ_WITHIN_S``, since the board let go of it; and a stiff arm is known as one
    after ``SOON`` cycles without a fault."""
    draw, arm = random.Random(seed), servo_torque.ServoTorque()
    servos, mask, kept, read_at, let_go = [0] * 6, 0, [0] * 6, [None] * 6, -1
    was_off, changed, said = [0] * 6, 0, []
    soon = 27                                                # 6 cycles to read them, 10 to send it, 10 more for a lost message, 1
    for cycle in range(1, 20_000):
        number = cycle % 6
        fault = draw.random() < 0.05
        if not fault:
            kept[number], read_at[number] = servos[number], cycle
        else:
            changed = max(changed, cycle)
        dice = draw.random()
        if dice < 0.002:
            servos, mask, changed = [1] * 6, ALL, cycle
        elif dice < 0.004:
            if mask:
                let_go = cycle
            servos, mask, changed = [int(on and draw.random() < 0.1) for on in servos], 0, cycle
        elif dice < 0.006:
            servos[draw.randrange(6)], changed = draw.randrange(2), cycle
        was_off = [cycle if not on else when for on, when in zip(servos, was_off)]
        says = arm.state(cycle * 0.01, 7, mask)
        said.append(says)
        if says is False:
            assert all(cycle - when <= 50 and when >= let_go for when in was_off), (cycle, servos)
        if says is True and not mask:
            assert any(servos) or cycle - changed <= 51 or fault
        if any(servos) and cycle - changed > soon:
            assert says is True, (cycle, servos)
        if cycle % 10 == 0:
            if draw.random() < 0.05:
                changed = max(changed, cycle)
            else:
                arm.health(cycle * 0.01, [{"torque_enable": on, "age_cycles": NEVER_READ if at is None else cycle - at}
                                          for on, at in zip(kept, read_at)])
    assert min(said.count(says) for says in (True, False)) > 1000
