# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rules of the station's supervisor (spec C, C4-08a acceptance 5 and 9; Appendix 4 B1.4; Appendix 1 R13).

First its machine, which is walked through every state it can reach (``tools/supervisor_walk.py``); then what single
rules say, on the machine alone. The processes themselves are ``test_station_lifecycle.py``'s.
"""

from __future__ import annotations

import functools
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import supervisor_walk as walk  # noqa: E402
from edubotics_station import supervisor as s  # noqa: E402  (supervisor_walk put native/engine on the path)
from edubotics_station import texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
walked = functools.cache(walk.walk)


@pytest.mark.parametrize("has_capture", [True, False])
def test_no_state_that_must_not_be_can_be_reached(has_capture, record_property):
    """An arm link or a tier alone, two of one, a child nobody owns, a camera bridge to a port nobody owns, a request
    nobody answers, a state nothing ends: tried from every state with every event, in any order."""
    states, steps = walked(has_capture)
    record_property("states", len(states))
    record_property("steps", steps)
    wrong = {violation: walk.path(states, key) for key, (world, _) in states.items() for violation in world.violations()}
    assert not wrong
    assert {world.machine.phase for world, _ in states.values()} == {
        s.DOWN, s.LOOKING, s.PREPARING, s.STARTING, s.UP, s.STOPPING, s.ENDING, s.WAITING, s.LEAVING, s.GONE}


@pytest.mark.parametrize("has_capture", [True, False])
def test_every_state_ends_by_itself_when_every_child_hangs(has_capture, record_property):
    """Nobody clicks and no child ever says or does anything: the timers alone lead every state to rest, with a child that
    can be killed and with one a driver holds for good. Where the station leaves, inside its budget (Appendix 4 B1.3)."""
    states, _ = walked(has_capture)
    longest = {}
    for world, _ in states.values():
        for killable in (True, False):
            at_rest, seconds = walk.left_alone(world, killable)
            assert not at_rest.open and not at_rest.wrong
            leaving = world.machine.leaving
            assert not leaving or at_rest.machine.phase is s.GONE
            longest[leaving, killable] = max(seconds, longest.get((leaving, killable), 0.0))
    record_property("longest_s", {str(key): value for key, value in longest.items()})
    assert max(longest[s.ORDERLY, True], longest[s.ORDERLY, False]) < s.STATION_STOP_BUDGET_S
    assert longest[s.SESSION_END, True] <= s.SESSION_END_BUDGET_S >= longest[s.SESSION_END, False]


def test_the_walk_sees_a_fault_in_the_machine(monkeypatch):
    """The two breaks an architect's own model of the spec found, planted in the product's machine: a pair that does not
    end together, and a capture process that is not told of the next tier."""
    def the_arm_link_alone(self, child, number):
        if child is s.ARM_LINK and number == self.number and self.phase is s.UP:
            self.arm_link = False
            return
        ended(self, child, number)
    ended = s.Machine.ended
    monkeypatch.setattr(s.Machine, "ended", the_arm_link_alone)
    assert "a robot tier without an arm link goes on" in {
        violation for world, _ in walk.walk()[0].values() for violation in world.violations()}
    monkeypatch.undo()

    def told_once(self):
        if not self.number > 1:
            hold(self)
    hold = s.Machine._hold_the_bridge
    monkeypatch.setattr(s.Machine, "_hold_the_bridge", told_once)
    monkeypatch.setattr(walk.World, "key", lambda world: (key(world), min(world.machine.number, 3)))
    assert "the capture process was not told of this tier" in {
        violation for world, _ in walk.walk()[0].values() for violation in world.violations()}


key = walk.World.key


@pytest.mark.parametrize("a, b", [(s.NO_READY, s.CRASHED), (s.CRASHED, s.NO_READY), (s.STUCK, s.CRASHED), (s.LOST, s.NOT_PREPARED),
                                  (s.NOT_PREPARED, s.LOST), (s.CANCELLED, s.NOT_READY), (s.NOT_READY, s.CANCELLED),
                                  (s.BROKE, s.STUCK), (s.STUCK, s.BROKE), (s.LOOK_HUNG, s.STUCK)], ids=str)
def test_the_walk_sees_a_reason_told_for_another_one(monkeypatch, a, b):
    unwanted = s.Machine._unwanted
    monkeypatch.setattr(s.Machine, "_unwanted", lambda self, outcome: unwanted(self, b if outcome is a else outcome))
    assert f"it ended {a!r} and is told as {b!r}" in {wrong for world, _ in walk.walk(False)[0].values() for wrong in world.wrong}


class Table:
    """The machine with a clock of its own, and every action it asked for."""

    def __init__(self, has_capture: bool = False) -> None:
        self.machine, self.now, self.did = s.Machine(has_capture), 0.0, []
        self("boot")

    def __call__(self, event: str, *details) -> list:
        actions = self.machine.step(self.now, getattr(self.machine, event), *details)
        self.did += actions
        return actions

    def wait(self, seconds: float) -> list:
        self.now += seconds
        return self("tick")

    def up(self) -> "Table":
        self("looked", True)
        self("start", "a start", True)
        self.pair()
        return self

    def pair(self) -> None:
        self("prepared", self.machine.number, True)
        self("ready", self.machine.number)
        assert self.machine.phase is s.UP

    def the_pair_ends(self, first: str = s.ROBOT_TIER) -> list:
        second = s.ARM_LINK if first is s.ROBOT_TIER else s.ROBOT_TIER
        return [*self("ended", first, self.machine.number), *self("ended", second, self.machine.number)]


def test_three_ends_inside_a_minute_stop_the_respawn_with_one_german_line():
    """Acceptance 5."""
    table = Table().up()
    for _ in range(2):
        table.wait(10)
        assert (s.SAY, texts_de.TIER_KEEPS_ENDING_DE) not in table.the_pair_ends()
        assert table.wait(s.RESPAWN_S - 0.01) == [] and table.wait(0.02) == [(s.PREPARE,)]
        table.pair()
    table.wait(10)
    assert table.the_pair_ends()[-1] == (s.SAY, texts_de.TIER_KEEPS_ENDING_DE)
    assert table.machine.phase is s.DOWN and table.wait(3600) == []
    table("start", "again", True)                          # a click begins anew: the count too
    table.pair()
    table.the_pair_ends()
    assert table.machine.phase is s.WAITING


def test_a_pair_that_stayed_up_begins_the_count_anew():
    table = Table().up()
    for _ in range(6):
        table.wait(s.STABLE_S)
        table.the_pair_ends()
        assert table.machine.phase is s.WAITING
        table.wait(s.RESPAWN_S)
        table.pair()


def test_a_tier_that_dies_every_forty_seconds_is_not_started_for_a_whole_lesson():
    """No three of its ends lie inside a minute; systemd's and the launch's window would start it for ever."""
    table, starts = Table().up(), 0
    while table.machine.phase is not s.DOWN and starts < 100:
        table.wait(40)
        table.the_pair_ends()
        if table.machine.phase is s.WAITING:
            table.wait(s.RESPAWN_S)
            table.pair()
            starts += 1
    assert starts == s.CRASHES - 1


def test_a_dead_arm_link_ends_the_tier_the_way_a_stop_does():
    """The tier may be recording: it is told, never killed, and has its whole budget."""
    table = Table().up()
    assert table("ended", s.ARM_LINK, 1) == [(s.STOP_TIER,)]
    assert table.wait(s.ROBOT_TIER_STOP_BUDGET_S - 0.1) == []
    assert table.wait(0.2) == [(s.KILL_TIER,)]
    assert table("ended", s.ROBOT_TIER, 1) == [(s.TIER_GONE,)] and table.machine.phase is s.WAITING


def test_a_start_that_never_gets_ready_is_not_repeated():
    table = Table()
    table("looked", True)
    table("start", "a start", True)
    table("prepared", 1, True)
    assert table.wait(s.READY_S) == [(s.SAY, texts_de.TIER_NOT_READY_DE), (s.ANSWER, "a start", s.NO_READY), (s.KILL_TIER,)]
    table.the_pair_ends()
    assert table.machine.phase is s.DOWN and table.wait(3600) == []


def test_a_stop_during_a_start_wins():
    """„Stoppen“ is what a student clicks when a start takes too long; the arm that came up after it would be nobody's."""
    table = Table()
    table("start", "a start", False)                       # the station's first look still runs
    assert table("stop", "a stop") == [(s.ANSWER, "a start", s.CANCELLED), (s.ANSWER, "a stop", s.STOPPED)]
    table("looked", True)
    assert table.machine.phase is s.DOWN
    table("start", "a second", True)
    assert table("stop", "a stop") == [(s.ANSWER, "a second", s.CANCELLED), (s.ANSWER, "a stop", s.STOPPED)]
    assert table("prepared", 1, True) == [], "the preparation comes back too late"
    table("start", "a third", True)
    assert table("prepared", 1, True) == [], "the first one's, with the environment of then"
    table("prepared", 2, True)
    assert table("stop", "a stop") == [(s.ANSWER, "a third", s.CANCELLED), (s.STOP_TIER,)]
    assert table("ready", 2) == []
    assert table.the_pair_ends()[-1] == (s.ANSWER, "a stop", s.STOPPED)


def test_a_click_beside_another_one():
    table = Table()
    table("looked", True)
    table("start", "first", True)
    assert table("start", "second", True) == [(s.ANSWER, "second", s.BUSY)]
    table.pair()
    assert table("start", "third", True) == [(s.ANSWER, "third", s.ALREADY_UP)]
    assert table("look", "a look") == [(s.ANSWER, "a look", s.TIER_UP)]
    assert table("stop", "one page") == [(s.STOP_TIER,)] and table("stop", "the other page") == []
    assert table("start", "fourth", True) == [(s.ANSWER, "fourth", s.BUSY)]
    assert table("look", "a look") == [(s.ANSWER, "a look", s.BUSY)]
    assert table.the_pair_ends()[-2:] == [(s.ANSWER, "one page", s.STOPPED), (s.ANSWER, "the other page", s.STOPPED)]


def test_a_start_while_a_crashed_pair_comes_back_waits_for_it():
    table = Table().up()
    table.the_pair_ends()
    assert table("start", "a click", True) == [] and table.machine.phase is s.WAITING
    table.wait(s.RESPAWN_S)
    assert table("prepared", 2, True) == [(s.START_PAIR, True)]
    assert table("ready", 2) == [(s.ANSWER, "a click", s.STARTED)]


def test_only_the_pair_of_a_click_may_stiffen_a_limp_arm():
    """The check's finding m5: a crash of our own process must not stiffen an arm a student had made limp and holds."""
    table = Table()
    table("boot")
    table("looked", False)
    assert table("start", "a click", True) == [(s.PREPARE,)] and table("prepared", 1, True) == [(s.START_PAIR, True)]
    table("ready", 1)
    for number in (2, 3):                        # it ends by itself, and again
        table.the_pair_ends()
        table.wait(s.RESPAWN_S)
        assert table("prepared", number, True) == [(s.START_PAIR, False)], "nobody asked for this one"
        table("ready", number)


def test_a_click_that_comes_while_a_pair_starts_by_itself_is_not_this_pair_s():
    """Its command line is written; a click „Umgebung starten“ is answered by its ``ready`` and changes nothing in it."""
    table = Table().up()
    table.the_pair_ends()
    table.wait(s.RESPAWN_S)
    assert table("prepared", 2, True) == [(s.START_PAIR, False)]
    table("start", "a click", True)
    assert table("ready", 2) == [(s.ANSWER, "a click", s.STARTED)] and table.machine.asked_for is False


def test_a_child_no_kill_ends_is_never_joined_by_a_second_one():
    table = Table().up()
    table("stop", "a stop")
    table.wait(s.ROBOT_TIER_STOP_BUDGET_S)
    said = (s.SAY, texts_de.STUCK_DE)
    assert table.wait(s.KILL_WAIT_S) == [(s.ANSWER, "a stop", s.STUCK), said, (s.KILL_TIER,)]
    assert table("start", "a start", True) == [(s.ANSWER, "a start", s.BUSY)]
    assert table.wait(s.KILL_WAIT_S) == [(s.KILL_TIER,)], "it is tried again, and said once"
    table.the_pair_ends()
    assert table.machine.phase is s.DOWN


def test_a_pair_that_would_not_end_does_not_come_back_by_itself():
    """Its arm link died, its tier hung: the start would have gone on, but whoever waited was told that it is stuck."""
    table = Table().up()
    table("ended", s.ARM_LINK, 1)
    table("start", "a click", True)
    table.wait(s.ROBOT_TIER_STOP_BUDGET_S)
    assert table.wait(s.KILL_WAIT_S) == [(s.ANSWER, "a click", s.STUCK), (s.SAY, texts_de.STUCK_DE), (s.KILL_TIER,)]
    assert table("ended", s.ROBOT_TIER, 1) == [(s.TIER_GONE,)]
    assert table.machine.phase is s.DOWN and table.wait(3600) == []


def test_no_end_that_nobody_waits_for_is_silent():
    """A restart nobody clicked: that the arm may be under power, or that it does not come back, is a line of its own."""
    table = Table().up()
    table("ended", s.ARM_LINK, 1)
    table.wait(s.ROBOT_TIER_STOP_BUDGET_S)
    assert table.wait(s.KILL_WAIT_S) == [(s.SAY, texts_de.STUCK_DE), (s.KILL_TIER,)]
    for late in (False, True):
        table = Table().up()
        table.the_pair_ends()
        table.wait(s.RESPAWN_S)
        assert table.machine.phase is s.PREPARING
        said = table.wait(s.PREPARE_S) if late else table("prepared", 2, False)
        assert said == [(s.TOO_SLOW,)] * late + [(s.NOT_BACK,)] and table.machine.phase is s.DOWN


def never_ready(table):
    table("start", "a start", True)
    table("prepared", table.machine.number, True)
    table.wait(s.READY_S)
    table.the_pair_ends()


def three_ends(table):
    table("start", "a start", True)
    for _ in range(s.CRASHES):
        table.pair()
        table.the_pair_ends()
        table.wait(s.RESPAWN_S)


def lost(table):
    table("start", "a start", True)
    table.pair()
    table.the_pair_ends()
    table.wait(s.RESPAWN_S)
    table("prepared", table.machine.number, False)


def stuck_at_the_start(table):
    table("start", "a start", True)
    table("prepared", table.machine.number, True)
    does_not_end(table)


def broke(table):
    table("start", "a start", True)
    table.pair()
    does_not_end(table)


def look_hung(table):
    table("start", "a start", False)
    table.wait(s.LOOK_S)
    assert table.wait(s.KILL_WAIT_S) == [(s.ANSWER, "a start", s.LOOK_HUNG), (s.KILL_LOOK,)]
    table("looked", False)


def does_not_end(table):
    table("ended", s.ARM_LINK, table.machine.number)
    table.wait(s.ROBOT_TIER_STOP_BUDGET_S)
    table.wait(s.KILL_WAIT_S)
    assert table.machine.stuck
    table("ended", s.ROBOT_TIER, table.machine.number)
    assert not table.machine.stuck


ENDS = {
    s.NOT_READY: lambda table: (table("start", "a start", False), table("looked", False)),
    s.NOT_PREPARED: lambda table: (table("start", "a start", True), table("prepared", table.machine.number, False)),
    s.NO_READY: never_ready, s.CRASHED: three_ends, s.LOST: lost, s.STUCK: stuck_at_the_start,
    s.BROKE: broke, s.LOOK_HUNG: look_hung,
    s.CANCELLED: lambda table: (table("start", "a start", True), table("stop", "a stop")),
}


@pytest.mark.parametrize("how", ENDS, ids=str)
def test_how_it_ended_is_there_until_the_next_start(how):
    """For whoever opens the page later, in any window: no other click takes it away, and no time (M1, N2)."""
    table = Table()
    table("looked", True)
    assert table.machine.end is None
    ENDS[how](table)
    assert table.machine.phase is s.DOWN and table.machine.end is how
    table("stop", "a stop at rest")
    table.wait(3600)
    table("look", "a look")
    assert table.machine.end is how
    table("looked", True)
    assert table.machine.end is (None if how is s.NOT_READY else how), "a look alone says anew what the arms are"
    table("start", "the next", True)
    assert table.machine.end is None
    table.pair()
    table("stop", "a stop")
    table.the_pair_ends()
    assert table.machine.phase is s.DOWN and table.machine.end is None, "as asked: nothing to say"


def test_a_stop_that_ends_nothing_says_so():
    table = Table()
    assert table("stop", "during the first look") == [(s.ANSWER, "during the first look", s.NOTHING_RAN)]
    table("looked", True)
    assert table("stop", "at rest") == [(s.ANSWER, "at rest", s.NOTHING_RAN)] and table.machine.phase is s.DOWN


def test_a_logoff_in_the_middle_of_an_orderly_end_has_its_own_budget():
    table = Table(has_capture=True).up()
    table("leave", s.ORDERLY)
    table.wait(1.0)
    assert table("leave", s.SESSION_END) == [(s.END_SESSION,)]
    assert table.wait(s.SESSION_END_BUDGET_S) == [(s.KILL_TIER,), (s.DONE,)]
    assert table("leave", s.ORDERLY) == [] == table("leave", s.SESSION_END)


def test_a_capture_process_that_ends_first_cuts_no_recording_short():
    """At a logoff Windows ends whom it likes: the recorder's four seconds are the recorder's."""
    table = Table(has_capture=True).up()
    assert table("leave", s.SESSION_END) == [(s.END_SESSION,)]
    assert table("ended", s.CAPTURE, 1) == [] and table.machine.phase is s.LEAVING
    assert table("ended", s.ROBOT_TIER, 1)[-1] == (s.DONE,)


def test_nothing_is_started_for_a_station_that_ends():
    table = Table(has_capture=True).up()
    table("ended", s.CAPTURE, 1)
    table("leave", s.ORDERLY)
    assert table.machine.capture_deadline is None and (s.START_CAPTURE,) not in table.wait(s.RESPAWN_S + 0.1)


def test_the_capture_process_comes_back_for_the_whole_session_but_seldom():
    table = Table(has_capture=True)
    table("looked", True)
    for number, pause in enumerate((s.RESPAWN_S, s.RESPAWN_S, s.CAPTURE_PAUSE_S, s.CAPTURE_PAUSE_S), 1):
        said = table("ended", s.CAPTURE, number)
        assert ((s.SAY, texts_de.CAPTURE_KEEPS_ENDING_DE) in said) is (number == s.CRASHES), "said once"
        assert table.wait(pause - 0.1) == [] and table.wait(0.2) == [(s.START_CAPTURE,)]
    table.wait(s.STABLE_S)
    table("ended", s.CAPTURE, 5)
    assert table.wait(s.RESPAWN_S) == [(s.START_CAPTURE,)]


def test_the_clock_stands_still_while_the_pc_sleeps():
    """The lid closes while a recording is finalized: an hour later the tier still has its budget."""
    seen = [100.0]
    clock = s.AwakeClock(lambda: seen[0])
    for step in (1.0, 1.0, 3600.0, 0.5):
        seen[0] += step
        now = clock.now()
    assert now == 1.0 + 1.0 + 2 * s.SLICE_S + 0.5
