# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Whether somebody holds the arm (spec C, C4-08b; ``edubotics_station/arm_watch.py``).

First against an arm, a board and a tier that know nothing of the station (``tools/arm_oracle.py``): no arm falls that no
page warned of, and no page warns of one that somebody holds. Then each line of the module's table by itself, and its times
against the board's own constants.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys

import pytest

NATIVE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import arm_oracle  # noqa: E402  (it puts native/engine on the path)
from edubotics_station import arm_watch as w, texts_de  # noqa: E402

pytestmark = pytest.mark.depsfree
KINDS = [(), *((fault,) for fault in arm_oracle.FAULTS), *arm_oracle.HAND_OVERS, arm_oracle.FAULTS]


@pytest.mark.parametrize("faults", KINDS, ids=lambda faults: " and ".join(faults[:2]) or "a normal lesson")
def test_no_arm_falls_unsaid_and_none_that_is_held_is_warned_of(faults):
    assert arm_oracle.walk(faults, 6000, 1) == {}


BROKEN = {
    "it never warns": ("alone", lambda real: lambda self: "", "SILENT", ()),
    "every word is a yes": ("word", lambda real: lambda self, number, event: real(
        self, number, {**event, "held": True, "follower_state": "ok"}), "SILENT", ("cable",)),
    "an end is nothing": ("tier_is_gone", lambda real: lambda self: None, "SILENT", ()),
    "a tier that still counts leaves nothing": ("left_s", lambda real: lambda self: 0.0 if self._tier is not None else real(self), "SILENT", ("station fails",)),
    "it always warns": ("alone", lambda real: lambda self: w.ALONE, "FALSE", ()),
    "it hears no word": ("word", lambda real: lambda self, number, event: None, "FALSE", ()),
    "every look finds power": ("looked", lambda real: lambda self, torqued: real(self, True), "LIMP", ())}


@pytest.mark.parametrize("fault", BROKEN)
def test_the_oracle_sees_a_switch_that_fails(monkeypatch, fault):
    name, broken, kind, faults = BROKEN[fault]
    monkeypatch.setattr(w.ArmWatch, name, broken(getattr(w.ArmWatch, name)))
    assert kind in {found for seed in (1, 2) for found in arm_oracle.walk(faults, 3000, seed)}


class Clocked:
    """A switch, and a clock of the test's."""

    def __init__(self, monkeypatch) -> None:
        self.now = 5000.0
        monkeypatch.setattr(w, "time", self)
        self.arm = w.ArmWatch()

    def monotonic(self) -> float:
        return self.now

    def after(self, seconds: float) -> str:
        self.now += seconds
        return self.arm.alone()

    def says(self, held, number: int = 1, **more) -> str:
        self.arm.word(number, {"event": "arm_state", "held": held, "torqued": True, "follower_state": "ok", **more})
        return self.arm.alone()

    def up(self) -> "Clocked":
        self.arm.tier_starts(1)
        self.arm.tier_is_ready(1)
        assert self.says(True) == ""
        return self


@pytest.fixture
def clocked(monkeypatch) -> Clocked:
    return Clocked(monkeypatch)


def test_a_tier_that_speaks_as_seldom_as_it_may_is_believed(clocked):
    clocked.up()
    for _ in range(200):
        assert clocked.after(w.WORD_S + w.STALL_S) == "" and clocked.says(True) == ""


def test_a_silence_that_nobody_reckoned_with_is_in_the_log(clocked, monkeypatch):
    """``STALL_S`` is assumed: a school's log is what can show that it is too short."""
    said = []
    monkeypatch.setattr(w, "_LOGGER", type("Log", (), {"warning": staticmethod(said.append)}))
    clocked.up()
    clocked.after(w.WORD_S + w.STALL_S)
    clocked.says(True)
    assert said == []
    clocked.after(w.WORD_S + w.STALL_S + 1)
    clocked.says(True)
    assert said == ["the robot tier said nothing of its arm for 16 s"]


def test_a_tier_that_hangs_is_told_while_the_arm_still_has_four_minutes(clocked):
    clocked.up()
    assert clocked.after(w.SILENT_S) == "" and clocked.after(0.1) == w.SILENT
    assert clocked.after(3600) == w.SILENT, "as long as it lives and is silent: nobody knows since when nobody holds the arm"
    assert clocked.says(True) == "", "it was a stall"


def test_a_tier_that_comes_back_without_the_arm_makes_no_pause(clocked):
    """It was warned of a moment ago, for its silence: no five seconds of nothing now."""
    clocked.up()
    assert clocked.after(w.SILENT_S + 1) == w.SILENT and clocked.says(False) == w.ALONE


def test_a_cable_that_is_pulled_is_told_until_the_board_has_let_go(clocked):
    clocked.up()
    assert clocked.says(False, torqued=None, follower_state="absent") == ""
    clocked.after(w.BLIP_S - 0.1)
    assert clocked.says(False, torqued=None, follower_state="absent") == "", "it may be mended"
    seen = []
    for _ in range(400):
        clocked.now += 1.0
        seen.append(clocked.says(False, torqued=None, follower_state="absent"))
    assert set(seen) == {w.CUT_OFF, ""} and seen == sorted(seen, reverse=True), "from the blip on without a gap, and then over"
    assert 317 < seen.count(w.CUT_OFF) + w.BLIP_S < 331


def test_a_node_that_no_longer_turns_is_no_cut_cable(clocked):
    clocked.up()
    clocked.says(False)
    clocked.after(w.BLIP_S)
    assert clocked.says(False) == w.ALONE


def test_a_link_that_never_was_is_not_cut_either(clocked):
    """The first words of a start, minutes after „Stoppen“ left an arm that is held."""
    clocked.arm.looked(True)
    clocked.arm.tier_starts(1)
    assert clocked.says(False, torqued=None, follower_state="connecting") == w.ALONE


def test_a_word_without_held_is_no_yes(clocked):
    clocked.up()
    clocked.arm.word(1, {"event": "arm_state", "torqued": True})
    assert clocked.after(w.BLIP_S) == w.ALONE


def test_nobody_holds_an_arm_over_a_link_that_is_lost(clocked):
    """Whatever else the tier believes: its follower is not there."""
    clocked.up()
    clocked.says(True, follower_state="lost")
    assert clocked.after(w.BLIP_S) == w.CUT_OFF


def test_what_a_tier_that_is_gone_still_says_counts_for_nothing(clocked):
    clocked.up()
    clocked.arm.tier_is_gone()
    assert clocked.says(True) == w.ALONE and clocked.says(True, number=2) == w.ALONE
    clocked.arm.tier_starts(2)
    assert clocked.says(True) == w.ALONE and clocked.says(True, number=2) == ""


def test_the_time_of_a_cable_goes_on_over_the_end_of_its_tier(clocked):
    clocked.up()
    for _ in range(300):
        clocked.now += 1.0
        clocked.says(False, torqued=None, follower_state="absent")
    clocked.arm.tier_is_gone()
    clocked.arm.pair_is_gone()
    assert clocked.after(20) and not clocked.after(12), "the board has let go long before five minutes from now"


def test_the_time_of_a_tier_that_fell_silent_counts_from_its_end(clocked):
    """It said that it holds nothing, and then nothing any more: nobody knows whether it held the arm again meanwhile."""
    clocked.up()
    clocked.says(False, torqued=None, follower_state="absent")
    assert clocked.after(100) == w.SILENT
    clocked.arm.tier_is_gone()
    clocked.arm.pair_is_gone()
    assert clocked.after(320) == w.ALONE and clocked.after(20) == "", "of the cable nobody knows any more either"


@pytest.mark.parametrize("quiet_s, goes_on", [(w.WORD_S, True), (w.WORD_S + 1, False)])
def test_a_last_no_counts_no_longer_than_a_word(clocked, quiet_s, goes_on):
    """A tier that keeps its rhythm would have said by then that it holds the arm again; one that did not may have."""
    clocked.up()
    for _ in range(30):
        clocked.says(False)
        clocked.now += w.WORD_S
    clocked.says(False)
    clocked.now += quiet_s
    clocked.arm.tier_is_gone()
    clocked.arm.pair_is_gone()
    assert clocked.after(320 - 150 - quiet_s) == w.ALONE and (clocked.after(20) == "") is goes_on


@pytest.mark.parametrize("last", [None, True])
def test_a_limp_arm_is_warned_of_by_no_end(clocked, last):
    """Tiers that die before they put it under power (``None``: they said nothing), after a look that found it limp."""
    clocked.arm.looked(False)
    for number in range(1, 4):
        clocked.arm.tier_starts(number)
        if last is not None:
            clocked.says(last, number=number, torqued=None)
        clocked.arm.tier_is_gone()
        clocked.arm.pair_is_gone()
        assert clocked.after(2) == ""


def test_a_torque_on_begins_the_board_s_time_anew(clocked):
    clocked.arm.tier_starts(1)
    for _ in range(20):
        clocked.says(False, torqued=None)
        clocked.now += 10
    clocked.says(False, torqued=False)
    clocked.now += 10
    clocked.says(False)
    assert clocked.arm.alone() == w.ALONE, "it was warned of a moment ago: no pause now"
    clocked.arm.tier_is_gone()
    assert clocked.after(320) == w.ALONE and clocked.after(20) == ""


def test_a_look_is_no_heartbeat(clocked):
    clocked.arm.looked(True)
    clocked.after(200)
    clocked.arm.looked(True)
    assert clocked.after(129) == w.ALONE and clocked.after(2) == ""
    clocked.arm.looked(None)
    assert clocked.arm.alone() == ""
    clocked.arm.looked(True)
    assert clocked.arm.alone() == w.ALONE, "it is held against the clock: the board was started anew"
    clocked.arm.looked(False)
    assert clocked.arm.alone() == ""


def test_when_the_board_has_let_go_somebody_looks_once(clocked):
    """Not while a tier lives, and not at an arm that is known to be limp."""
    clocked.up()
    for _ in range(68):
        clocked.says(False, torqued=None, follower_state="absent")
        clocked.now += w.WORD_S
    assert not clocked.arm.alone() and not clocked.arm.over()
    clocked.arm.tier_is_gone()
    assert clocked.arm.over() and not clocked.arm.over()
    clocked.arm.looked(True)
    assert not clocked.arm.over() and clocked.after(w.LETS_GO_S - 1) == w.ALONE and not clocked.arm.over()
    clocked.arm.looked(False)
    clocked.after(2)
    assert not clocked.arm.over()


def test_an_arm_that_was_left_is_warned_of_until_somebody_finds_it_limp(clocked):
    """By another account's station, or by one that died: whoever takes the robot over is told for how long yet."""
    clocked.arm.looked(False)
    clocked.arm.was_left(0.0)
    assert clocked.arm.alone() == "" and clocked.arm.left_s() == 0.0
    clocked.arm.was_left(230.0)
    assert clocked.arm.alone() == w.ALONE and clocked.arm.left_s() == 230.0
    clocked.arm.looked(None)
    assert clocked.after(229) == w.ALONE and clocked.arm.left_s() == 1.0
    assert clocked.after(2) == "" and clocked.arm.left_s() == 0.0
    clocked.arm.was_left(230.0)
    clocked.arm.looked(False)
    assert clocked.arm.alone() == "" and clocked.arm.left_s() == 0.0


@pytest.mark.parametrize("before, left", [
    (lambda c: c.up(), w.LETS_GO_S),                                                       # held, a moment ago
    (lambda c: (c.up(), c.after(100)), w.LETS_GO_S),                                       # silent since
    (lambda c: (c.up(), c.says(False), c.after(3)), w.LETS_GO_S - 3),                      # it said that it lets go
    (lambda c: (c.up(), c.says(False), c.after(60)), w.LETS_GO_S),                         # and nothing since: nobody knows
    (lambda c: (c.up(), c.says(True, torqued=False), c.after(100)), 0.0),                  # limp, and then silent
    (lambda c: c.arm.tier_starts(1), w.LETS_GO_S),                                         # no word yet, and no look knew
    (lambda c: (c.arm.looked(True), c.after(10), c.arm.tier_starts(1)), w.LETS_GO_S - 10), # one that never had the arm
    (lambda c: (c.arm.looked(False), c.arm.tier_starts(1)), 0.0),
    (lambda c: (c.up(), c.arm.tier_is_gone(), c.after(20)), w.LETS_GO_S),                  # its arm link is there yet
    (lambda c: (c.up(), c.arm.tier_is_gone(), c.arm.pair_is_gone(), c.after(20)), w.LETS_GO_S - 20),
    (lambda c: c.arm.looked(None), 0.0)], ids=range(11))
def test_whoever_comes_next_is_told_as_if_the_pair_ended_now(clocked, before, left):
    """A station that lets go of the robot has no tier any more, whether or not anybody saw it end. Asking changes nothing."""
    before(clocked)
    says = clocked.arm.alone()
    assert clocked.arm.left_s() == clocked.arm.left_s() == left and clocked.arm.alone() == says


def test_the_times_are_the_board_s():
    """Longer than the longest the board holds on, so no sentence goes before its arm; and a silence is told so early that a
    student has most of the shortest."""
    spec = (NATIVE / "protocol" / "arm_spec.py").read_text("utf-8")
    believed = (NATIVE / "firmware" / "core" / "watchdog.h").read_text("utf-8")
    shortest = int(re.search(r"^T_IDLE_TORQUE_OFF_US = ([\d_]+)$", spec, re.MULTILINE)[1]) / 1_000_000
    longest = shortest * 100 / int(re.search(r"^#define BP_IDLE_RTC_PCT (\d+)$", believed, re.MULTILINE)[1])
    assert 315 < longest < 316 and longest + 10 < w.LETS_GO_S < longest + 20
    page_s = 15 + 6                              # utils/piMode.js: how often it asks, and how long it waits
    assert w.SILENT_S == 2 * (w.WORD_S + w.STALL_S) and w.SILENT_S + page_s < shortest / 5


def test_every_reason_has_its_sentence():
    assert set(texts_de.ARM_DE) == {w.ALONE, w.CUT_OFF, w.SILENT}
    for sentence in texts_de.ARM_DE.values():
        assert "Halte ihn fest oder lege ihn ab, keine Hand darunter." in sentence
