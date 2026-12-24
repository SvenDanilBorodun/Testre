# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether a camera works or may (``bridge.Seat.may_work``), over whole lives of one camera and under a clock of its own.

Beside a camera whose call hangs that word decides whether the capture process ends itself, which alone gets the hung one back.
Said too soon, a camera that opens slowly never opens. Never said, the hung one is gone for the lesson. So both sides are held
after every second, by what the world knows and not by how ``Seat`` does it:

* **Pictures that flow work**, and so may a try to get them that was begun while there was time: it is waited for to its end.
  The first two of a lesson always are, and what lies between them: whoever needs the second needs it in every process anew.
* **Without pictures that flow it is over** in the second in which the time is up and the try of that moment has ended, whatever
  came in between: one picture, a plug that went and came, an open that failed.
"""

from __future__ import annotations

from pathlib import Path
import random
import sys
import types

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import fake_pc  # noqa: E402,F401  (puts native/capture and native/engine on the path)
from edubotics_capture import bridge, mf_devices, roles  # noqa: E402
from edubotics_capture import cameras as camera_owner  # noqa: E402

pytestmark = pytest.mark.depsfree
FLOW_S, PAUSE_S, TIME_S, TRIES = 5.0, 3.0, 30.0, 2          # what the module promises; its own names are held to it below
DEVICE = mf_devices.Device("link", "Kamera", 1)


class World:
    """One camera, its seat, and the worker's calls in the worker's order. ``flowed_at``: when pictures last flowed, or the first
    try to get some began: its worker may have to wait for Windows' list before it."""

    def __init__(self, monkeypatch) -> None:
        self.now, self.state = 1000.0, roles.HERE
        monkeypatch.setattr(bridge, "time", types.SimpleNamespace(monotonic=lambda: self.now))
        self.opens_s, self.fails = 0.0, False
        self.seat = bridge.Seat("scene", False, self, self, lambda: None)
        self.began, self.flowed_at = self.now, None
        self.run_since = self.last = float("-inf")           # of the pictures that come without a pause
        self.tried, self.try_since, self.out_since, self.is_owed = 0, None, None, False
        self.said: list = []                                  # (second, may_work), for a failure's message

    # what the seat asks its world
    def camera(self, role: str) -> tuple:
        return self.state, DEVICE if self.state == roles.HERE else None

    def open(self, device, tower, stopped):
        self.passes(self.opens_s)
        if self.fails:
            raise camera_owner.Unavailable(camera_owner.IN_USE)
        return types.SimpleNamespace(mode=types.SimpleNamespace(passthrough=True), device=device)

    def passes(self, seconds: float) -> None:
        end = self.now + seconds
        while self.now < end - 1e-6:
            self.now = min(end, self.now + 1.0)
            self.judge()

    def judge(self) -> None:
        may = self.seat.may_work
        self.said.append((round(self.now - self.began, 1), may))
        flows = self.last - self.run_since >= FLOW_S and self.now - self.last < PAUSE_S
        if self.out_since is not None and self.now - self.out_since >= FLOW_S:
            assert not may, ("it is not there", self.said[-12:])
        elif flows or self.is_owed or (self.try_since is None and self.tried < TRIES and self.state == roles.HERE):
            assert may, ("it works, or its try is not over", self.said[-12:])
        elif (self.try_since is not None or self.tried >= TRIES) and self.now - self.flowed_at >= TIME_S:
            assert not may, ("no picture has flowed for so long", self.now - self.flowed_at, self.said[-12:])

    # what happens to it, as its worker finds it out
    def tries(self, opens_s: float = 1.0, fails: bool = False) -> bool:
        assert self.seat.was_there()
        self.opens_s, self.fails, self.try_since = opens_s, fails, self.now
        self.tried += 1
        self.is_owed = self.tried <= TRIES or self.now - self.flowed_at < TIME_S
        self.flowed_at = self.now if self.flowed_at is None else self.flowed_at
        try:
            self.seat.open(None)
        except camera_owner.Unavailable:
            self.ends()
            self.passes(bridge.RETRY_S)
            return False
        return True

    def ends(self) -> None:
        self.try_since, self.is_owed = None, False

    def gives(self, seconds: float, every: float = 0.1) -> None:
        """Pictures for so long; the first one comes now."""
        end = self.now + seconds
        while True:
            if self.now - self.last >= PAUSE_S:
                self.run_since = self.now
                self.is_owed = self.is_owed and self.try_since > self.last       # it gave some before: they do not flow
            self.last = self.now
            if self.now - self.run_since >= FLOW_S:
                self.flowed_at = self.now
            self.seat.gives()
            if self.now + every > end + 1e-6:
                return
            self.passes(every)

    def falls_silent(self, seconds: float = PAUSE_S) -> None:
        self.passes(seconds)
        self.seat.is_given_up()
        self.ends()
        self.passes(0.5)

    def errs(self) -> None:
        """A fault of ours in its worker, before or in a try."""
        self.flowed_at = self.now if self.flowed_at is None else self.flowed_at
        self.tried += self.try_since is None
        self.seat.is_given_up()
        self.ends()
        self.passes(bridge.RETRY_S)

    def is_out(self, seconds: float) -> None:
        self.state, self.out_since = roles.LOST, self.now
        self.ends()
        for _ in range(max(1, round(seconds))):
            self.seat.was_there()
            self.passes(seconds / max(1, round(seconds)))
        self.state, self.out_since = roles.HERE, None

    def is_over_within(self, limit_s: float, life) -> float:
        """How long until it is no camera that may work, two looks a second apart as the process does it."""
        begun, seen = self.now, len(self.said)
        while self.now - begun < limit_s:
            life()
            for (at, one), (_, two) in zip(self.said[seen:], self.said[seen + 1:]):
                if not one and not two:
                    return at - (begun - self.began)
        raise AssertionError(("it counts for ever", self.said[-12:]))


@pytest.fixture
def world(monkeypatch) -> World:
    return World(monkeypatch)


def one_picture_for_each_open(world: World) -> None:
    world.tries(1.0), world.passes(2.0), world.gives(0.0), world.falls_silent()


def one_at_once_for_each_open(world: World) -> None:
    world.tries(0.2), world.gives(0.0), world.falls_silent()


def four_seconds_for_each_open(world: World) -> None:
    world.tries(1.0), world.gives(4.0), world.falls_silent()


def never_and_a_plug_that_drops_out(world: World) -> None:
    world.tries(0.3), world.passes(2.7), world.is_out(1.0)


def never_and_a_plug_that_blinks(world: World) -> None:
    world.tries(0.3), world.passes(3.4), world.is_out(0.3)


def out_while_it_opens(world: World) -> None:
    world.tries(2.0, fails=True), world.is_out(1.0)


def a_fault_of_ours_before_any_try(world: World) -> None:
    world.errs()


def a_picture_every_four_seconds(world: World) -> None:
    if world.try_since is None:
        world.tries(0.5)
    world.gives(0.0), world.passes(4.0)


@pytest.mark.parametrize("life", [one_picture_for_each_open, one_at_once_for_each_open, four_seconds_for_each_open,
                                  never_and_a_plug_that_drops_out, never_and_a_plug_that_blinks, out_while_it_opens,
                                  a_fault_of_ours_before_any_try, a_picture_every_four_seconds], ids=lambda life: life.__name__)
@pytest.mark.parametrize("worked_before", [False, True])
def test_what_gives_no_pictures_that_flow_is_over_in_time(world, life, worked_before):
    if worked_before:
        world.tries(1.0), world.gives(20.0), world.falls_silent()
    assert world.is_over_within(200.0, lambda: life(world)) <= TIME_S + 12.0


@pytest.mark.parametrize("opens_s, first_s", [(1.0, 0.0), (45.0, 5.0), (100.0, 15.0)])
def test_a_slow_start_is_waited_for_and_then_it_works(world, opens_s, first_s):
    """``judge`` holds every second of it."""
    world.tries(opens_s), world.passes(first_s), world.gives(60.0)
    world.falls_silent()
    world.tries(opens_s), world.passes(first_s), world.gives(10.0)
    assert world.seat.may_work


def test_a_first_try_that_begins_late_is_waited_for_too(world):
    """Windows' list took 35 s: no camera could be tried before, and each process anew would have given up all of them."""
    world.passes(35.0), world.tries(45.0), world.passes(5.0), world.gives(10.0)
    assert world.seat.may_work


def test_an_open_that_is_refused_once_ends_nothing_and_a_long_one_does(world):
    world.tries(1.0), world.gives(8.0), world.is_out(1.0), world.tries(1.0, fails=True)
    assert world.seat.may_work, "another program let it go a moment later"
    world.tries(45.0, fails=True)
    assert not world.seat.may_work


@pytest.mark.parametrize("opens_s", [12.0, 45.0, 100.0])
@pytest.mark.parametrize("fails", [False, True])
def test_the_second_try_is_waited_for_whatever_the_first_took(world, opens_s, fails):
    """A camera that works at its second open only. ``judge`` holds what lies between the two as well."""
    if world.tries(opens_s, fails):
        world.falls_silent(20.0)
    world.tries(opens_s), world.passes(5.0), world.gives(10.0)
    assert world.seat.may_work


@pytest.mark.parametrize("fails", [False, True])
@pytest.mark.parametrize("pictures_s", [None, 0.0, 20.0])
def test_and_the_third_is_not(world, fails, pictures_s):
    """Neither a picture nor a refused open gives a camera two more: it would count for ever."""
    for _ in range(TRIES):
        if world.tries(40.0, fails and pictures_s is None):
            if pictures_s is not None:
                world.gives(pictures_s)
            world.falls_silent(30.0)
    assert not world.seat.may_work
    world.tries(40.0, fails)
    assert not world.seat.may_work


def test_a_new_lesson_has_two_of_its_own(monkeypatch):
    before = World(monkeypatch)
    for _ in range(TRIES + 1):
        before.tries(40.0, fails=True)
    test_the_second_try_is_waited_for_whatever_the_first_took(World(monkeypatch), 45.0, False)


def test_a_second_try_after_a_quick_one_that_gave_nothing(world):
    """Two reads of ten seconds, as Media Foundation's: there is time for another try, and that is waited for to its end."""
    world.tries(1.0), world.falls_silent(20.0)
    assert world.seat.may_work
    world.tries(20.0), world.passes(8.0), world.gives(6.0)
    assert world.seat.may_work


def test_a_cable_that_goes_back_and_one_that_does_not(world):
    world.tries(1.0), world.gives(8.0), world.is_out(4.0)
    assert world.seat.may_work
    world.is_out(8.0)
    assert not world.seat.may_work, "it is not there"


def test_a_picture_that_comes_late_once_ends_nothing(world):
    world.tries(1.0), world.gives(8.0), world.passes(7.0), world.gives(1.0)
    assert world.seat.may_work


def test_random_lives(monkeypatch):
    for seed in range(1000):
        dice, world = random.Random(seed), World(monkeypatch)
        world.passes(dice.choice((0.0, 0.0, 0.0, 35.0)))
        while world.now - world.began < 400.0:
            if world.tries(dice.choice((0.2, 1.0, 1.0, 8.0, 45.0)), fails=dice.random() < 0.2):
                if dice.random() < 0.7:
                    world.passes(dice.choice((0.0, 0.5, 2.0, 9.0)))
                    for _ in range(dice.choice((1, 1, 2, 5))):
                        world.gives(dice.choice((0.0, 0.0, 1.0, 4.0, 7.0, 40.0)), dice.choice((0.05, 1.2, 2.5)))
                        world.passes(dice.choice((0.5, 2.0, 2.9, 3.5, 7.0)))
                if dice.random() < 0.5:
                    world.falls_silent(dice.choice((3.0, 10.0, 20.0)))
            if world.try_since is not None or dice.random() < 0.4:
                world.is_out(dice.choice((0.3, 1.0, 3.0, 12.0)))


def test_the_numbers_are_the_module_s():
    assert (bridge.DELIVERS_S, bridge.camera_bridge._SILENCE_REOPEN_S, bridge.TRIED_S, bridge.TRIES) == (FLOW_S, PAUSE_S, TIME_S, TRIES)
