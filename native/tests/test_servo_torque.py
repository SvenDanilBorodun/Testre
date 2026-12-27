# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``edubotics_proc.servo_torque``: an arm is called limp only when its six servos were read as off (spec C, C4-09)."""

from __future__ import annotations

from pathlib import Path
import random
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from edubotics_proc import servo_torque  # noqa: E402

pytestmark = pytest.mark.depsfree
ALL = 0b111111
NEVER_READ = 0xFFFF                          # the firmware's ``age_cycles`` then (``health.c``)


def servos(*on, age=1) -> list:
    """Six, each read ``age`` cycles ago; ``on``: the numbers of those that said 1."""
    return [{"torque_enable": int(number in on), "age_cycles": age} for number in range(6)]


def health(board_s: float, six: list, *, bus_missed=0, bus_corrupt=0, cycle_overruns=0):
    """Spec B's HEALTH, as far as this reads it."""
    return SimpleNamespace(board_us=round(board_s * 1e6), servos=six, bus_missed=bus_missed, bus_corrupt=bus_corrupt,
                           cycle_overruns=cycle_overruns)


def comes(arm, board_s: float, six: list, **wrong) -> None:
    """A HEALTH a tenth of a second after the one before it, which said nothing."""
    arm.health(health(board_s - 0.1, six, bus_missed=1))
    arm.health(health(board_s, six, **wrong))


@pytest.fixture
def arm():
    return servo_torque.ServoTorque()


def test_the_board_s_belief_alone_is_enough_for_yes_and_never_for_no(arm):
    assert arm.state(1.0, 7, 0b100) is True, "one servo that holds is a held arm"
    assert servo_torque.ServoTorque().state(1.0, 7, 0) is None


@pytest.mark.parametrize("stiff", [(0,), (5,), (0, 1, 2, 3, 4, 5)])
def test_a_servo_that_says_so_is_under_power_whatever_the_board_believes(arm, stiff):
    comes(arm, 1.0, servos(*stiff))
    assert arm.state(1.01, 7, 0) is True


def test_all_six_read_as_off_is_limp_and_five_are_not(arm):
    comes(arm, 1.0, servos())
    assert arm.state(1.01, 7, 0) is False
    five = servo_torque.ServoTorque()
    comes(five, 1.0, [*servos()[:5], {"torque_enable": 0, "age_cycles": NEVER_READ}])
    assert five.state(1.01, 7, 0) is None, "a servo nobody has read yet has a 0 in its place"


def test_a_read_from_before_the_off_says_nothing_after_it(arm):
    """Else the arm would be stiff for a moment after every „off“, and the hand guiding over that it had begun."""
    arm.state(1.00, 7, ALL)
    assert arm.state(1.01, 7, 0) is None
    arm.health(health(1.01, servos(0, 1, 2, 3, 4, 5, age=0)))        # read in the very cycle that let go of them, before it did
    assert arm.state(1.02, 7, 0) is None
    comes(arm, 1.11, servos(3, age=3))
    assert arm.state(1.12, 7, 0) is True, "this one was read after it, and holds"
    comes(arm, 1.21, servos(age=3))
    assert arm.state(1.22, 7, 0) is False


def test_an_off_for_an_arm_the_board_believed_limp_makes_the_reads_before_it_old_as_well(arm):
    comes(arm, 1.0, servos(0, 1, 2, 3, 4, 5))
    assert arm.state(1.01, 7, 0) is True
    arm.let_go()
    assert arm.state(1.02, 7, 0) is None
    comes(arm, 1.11, servos(age=3))
    assert arm.state(1.12, 7, 0) is False


def test_an_old_read_is_none(arm):
    comes(arm, 1.0, servos(age=0))
    assert arm.state(1.0 + servo_torque.READ_WITHIN_S - 0.01, 7, 0) is False
    assert arm.state(1.0 + servo_torque.READ_WITHIN_S + 0.01, 7, 0) is None
    comes(arm, 9.0, servos(2, age=0))
    assert arm.state(9.0 + servo_torque.READ_WITHIN_S + 0.01, 7, 0) is None


@pytest.mark.parametrize("boot_id, board_s", [(8, 60.0), (7, 0.2)])
def test_what_was_read_before_the_board_began_anew_is_gone(arm, boot_id, board_s):
    comes(arm, 59.9, servos())
    assert arm.state(59.95, 7, 0) is False
    assert arm.state(board_s, boot_id, 0) is None


@pytest.mark.parametrize("wrong", ["bus_missed", "bus_corrupt", "cycle_overruns"])
def test_a_health_in_whose_ten_cycles_something_went_wrong_says_nothing(arm, wrong):
    """A servo that answered its temperature and not its torque has its old word in there, and a young age; and a cycle that took
    longer than its slot makes an age too young. The one before it stands as long as any other."""
    comes(arm, 1.0, servos())
    comes(arm, 1.1, servos(2), **{wrong: 1})
    assert arm.state(1.11, 7, 0) is False
    assert arm.state(1.0 + servo_torque.READ_WITHIN_S + 0.01, 7, 0) is None
    comes(arm, 1.6, servos(2))
    assert arm.state(1.61, 7, 0) is True


@pytest.mark.parametrize("after_s, counts", [(0.1, True), (0.104, True), (0.11, False), (0.2, False), (-59.0, False)])
def test_a_health_counts_only_a_tenth_of_a_second_after_the_one_before_it(arm, after_s, counts):
    """A cycle that began too late, and nobody counts those, or a message that was lost: the ages in it are too young."""
    arm.state(60.0, 7, 0)
    arm.health(health(60.0, servos(), bus_missed=1))
    arm.health(health(60.0 + after_s, servos()))
    assert arm.state(max(60.0, 60.0 + after_s), 7, 0) is (False if counts else None)


def test_a_health_of_the_start_before_that_comes_after_the_new_one_s_first_state_says_nothing(arm):
    arm.state(60.0, 7, 0)
    arm.state(0.2, 8, 0)
    comes(arm, 60.0, servos())
    assert arm.state(0.21, 8, 0) is None, "its reads lie in the future"


def test_an_arm_is_under_power_as_a_whole_by_the_belief_or_by_what_all_six_say(arm):
    """What the hand guiding begins with: an „off“ for an arm of which one servo held lets go of that one, and of no other."""
    arm.state(1.0, 7, ALL)
    assert arm.whole
    arm.state(1.01, 7, 0b011111)
    assert not arm.whole
    other = servo_torque.ServoTorque()
    for board_s, on in ((1.0, range(5)), (1.1, range(6)), (1.2, ())):
        comes(other, board_s, servos(*on))
        other.state(board_s + 0.01, 7, 0)
        assert other.whole is (len(on) == 6)
    five = servo_torque.ServoTorque()
    comes(five, 1.0, [*servos(*range(6))[:5], {"torque_enable": 1, "age_cycles": NEVER_READ}])
    five.state(1.01, 7, 0)
    assert not five.whole


@pytest.mark.parametrize("seed", range(20))
def test_it_never_calls_a_stiff_arm_limp(seed):
    """A board in cycles as the firmware runs them (``health.c``): of one servo in each it reads the temperature, which makes the
    age, and then the torque; it counts what it did not get, and every tenth cycle it sends all six and the counts. Drawn: the
    board's own „on“ and „off“, servos that refuse the off, servos somebody else switches, one or the other read that is lost, for
    a while or for once, messages that are lost, cycles that take two slots of time and cycles that begin a slot late. „Limp“ is
    right when each servo was off at some moment within ``READ_WITHIN_S``, since the board let go of it; and what the arm is is
    known after ``soon`` slots without a fault."""
    draw, arm = random.Random(seed), servo_torque.ServoTorque()
    on, mask, kept, read_at, let_go = [0] * 6, 0, [0] * 6, [None] * 6, -1
    was_off, changed, said, missed, overruns, deaf, slot = [0] * 6, 0, [], 0, 0, (None, 0), 0
    soon = 27                                                # 9 to the end of a spoilt message, 10 for a sound one, and some
    for cycle in range(1, 20_000):
        slot += 1
        if draw.random() < 0.002:                            # the board stood still: the next cycle begins a slot later
            slot, overruns, changed = slot + 1, overruns + 1, slot + 1
        if draw.random() < 0.002:                            # a cycle begins too late, and nobody counts that
            slot, changed = slot + 1, slot + 1
        number = cycle % 6
        if draw.random() < 0.003:
            deaf = number, cycle + draw.choice([6, 60, 600])  # this servo keeps its torque to itself for a while
        for what, lost in (("temperature", draw.random() < 0.02),
                           ("torque", draw.random() < 0.02 or number == deaf[0] and cycle < deaf[1])):
            if lost:
                missed, changed = missed + 1, slot
            elif what == "temperature":
                read_at[number] = cycle
            else:
                kept[number] = on[number]
                mask &= ALL if on[number] else ~(1 << number)                  # ``servo_torque_lost``
        dice = draw.random()
        if dice < 0.002:
            on, mask, changed = [1] * 6, ALL, slot
        elif dice < 0.004:
            if mask:
                let_go = slot
            on, mask, changed = [int(one and draw.random() < 0.1) for one in on], 0, slot
        elif dice < 0.006:
            on[draw.randrange(6)], changed = draw.randrange(2), slot
        was_off = [slot if not one else when for one, when in zip(on, was_off)]
        if cycle % 10 == 0:
            if draw.random() < 0.05:
                changed = slot
            else:
                arm.health(health(slot * 0.01, [{"torque_enable": one, "age_cycles": NEVER_READ if at is None else cycle - at}
                                                for one, at in zip(kept, read_at)], bus_missed=missed, cycle_overruns=overruns))
            missed = overruns = 0
        says = arm.state(slot * 0.01, 7, mask)
        said.append(says)
        if says is False:
            assert all(slot - when <= 51 and when >= let_go for when in was_off), (cycle, on)
        if says is True and not mask:
            assert any(on) or slot - changed <= 51
        if slot - changed > soon:
            assert says is any(on) and (not arm.whole or all(on)), (cycle, on)
    assert min(said.count(says) for says in (True, False)) > 1000 and said.count(None) > 100
