# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which torque-on of a limp arm goes unlooked (spec C, C4-09; owner, ``D-20261224-no-look-after-hand-guiding``): the one after the
student's own „off“, and no other. Every story of two requests and of what falls into them: refused and lost answers, a restart, a
reconnection, a dip of the 12 V, a second „off“, at every moment of a request.

The bridge's own parts run here on a clock of the test and a board of a few lines, so a story takes a millisecond. The board knows
who made the arm limp; the bridge has only what it hears. At the end a hand turns joint 2 past its end, and the student asks for the
torque: either the bridge looks, or it does not."""

from __future__ import annotations

import collections
import itertools
from pathlib import Path
import sys
import time
from types import SimpleNamespace

import pytest

TOOLS = Path(__file__).resolve().parent / "tools"
sys.path[:0] = [str(TOOLS), str(TOOLS.parent)]
from test_arm_bridge_first_torque import START, the_shim, with_joint  # noqa: E402,F401

from edubotics_proc import servo_torque  # noqa: E402

pytestmark = pytest.mark.stack
CYCLE_S = 0.01
STUDENT, ITSELF, NOBODY_KNOWS = "the student", "itself", "nobody knows"
TROUBLE = ("restart", "reconnection", "silence", "fault")
ANSWERS = ["ok", "refused", "never arrived", "lost, and seen", "lost, and unseen"]
REQUESTS = [(what, answer) for what in ("off", "on") for answer in ANSWERS]
HAPPENS = ["restart", "reconnection", "dip", "silence", "fault", "five minutes", "behind its back", "one servo", "a lost reply",
           "off", "on"]
MOMENTS = ["while it looks", "before the board does it", "before the answer", "after it"]
BEGINS = ["stiff", "in the student's hand", "limp by itself", "limp, and one servo held", "in the student's hand, and one servo held"]


class World:
    """The board, the arm and the time. ``limp_by``: who made it limp, ``None`` while it is under power. ``one_held``: the claw's servo
    of a limp arm is, by another program. ``state``: what the board believes; it reads one servo in each cycle and says what it read
    in every tenth, and how many of these reads were lost."""

    def __init__(self, patch) -> None:
        from edubotics_robot.arm_bridge.bridge import ArmBridge
        from edubotics_robot.arm_bridge.link_iface import LinkState
        from edubotics_robot.arm_bridge.torque import Services

        self.now, self.boot, self.booted, self.whole, self.state = 1000.0, 1, 990.0, True, "limp"
        self.limp_by, self.position, self.latches, self.stops = ITSELF, list(START), frozenset(), 1000
        self.asked, self.falls, self.answer, self.unseen_for = [], {}, "ok", 0
        self.requests: list = []                 # (what, whether the arm was stiff when it was asked), the newest last
        self.before_it, self.seen_stiff, self.unconfirmed = ITSELF, False, False
        self.fell_in: list = []                  # what fell into the request that is under way
        self.cycle, self.read, self.servos = 0, {}, servo_torque.ServoTorque()
        self.one_held, self.lost_until, self.missed = False, 0, 0
        self.shown, self.unread_until = 0, 0     # the last cycle anybody heard of; until when a loss of power is news to nobody
        self.heard_at, self.finding = (lambda: self.now), (lambda: None)
        self.partial_samples, self.latch_sentence = (lambda: 0), (lambda latch: "Der Arm hat angehalten.")
        self.stopped_sentence = lambda: "Der Arm hat inzwischen angehalten."
        patch.setattr(time, "monotonic", lambda: self.now)
        self.bridge = ArmBridge(self, SimpleNamespace(send=lambda *_, **__: None), False)
        self.bridge.power._held, self.bridge.power._tell = (lambda: True), (lambda within_s: True)
        self.bridge.readings.after = self.after
        self.services = Services(self.bridge.rail, self.bridge.power, self.bridge.motions, self.bridge.events.over)
        self.link_state = LinkState
        self.on_link_state(LinkState("ok", "absent", "ok"))
        self.cycles(30)

    # ── time goes on ───────────────────────────────────────────────────────
    def cycles(self, count: int) -> None:
        from edubotics_robot.arm_bridge.link_iface import Sample

        for _ in range(count):
            self.now += CYCLE_S
            self.unseen_for -= 1
            self.cycle += 1
            number = self.cycle % 6
            on = self.limp_by is None or self.one_held and number == 5
            if self.cycle < self.lost_until:     # it answered its temperature, which makes its age, and not its torque
                on, self.missed = self.read.get(number, (False, None))[0], self.missed + 1
            self.read[number] = on, self.cycle
            if self.cycle - self.shown >= 100 and self.limp_by == STUDENT:
                self.limp_by = ITSELF            # after a second without a reading nobody can say that nothing happened
            if self.whole and self.unseen_for < 0:
                self.shown = self.cycle
                board_s, believed = self.now - self.booted, self.state == "hold"
                on = self.servos.state(board_s, self.boot, 0b111111 if believed else 0)
                self.on_sample(Sample(self.now, board_s, self.boot, self.state, believed, on, self.servos.whole, True, self.latches,
                                      tuple(self.position), (0.0,) * 6, (0.0,) * 6, self.stops))
                self.seen_stiff |= self.servos.whole and not self.bridge.readings.learns
                if self.cycle % 10 == 0:
                    self.servos.health(SimpleNamespace(board_us=board_s * 1e6, bus_missed=self.missed, bus_corrupt=0, cycle_overruns=0,
                                                       servos=[
                        {"torque_enable": int(on), "age_cycles": 0xFFFF if at is None else self.cycle - at}
                        for on, at in (self.read.get(number, (False, None)) for number in range(6))]))
                    self.missed = 0

    def after(self, moment: float, within_s: float, so=lambda sample: True):
        self.fall("while it looks")
        readings, end = self.bridge.readings, self.now + within_s
        while self.now < end:
            self.cycles(1)
            if readings.newest is not None and readings.newest.measured_s > moment and so(readings.newest):
                return readings.newest
        return None

    # ── what the student asks for ──────────────────────────────────────────
    def ask(self, what: str, answer: str = "ok", falls: tuple = ()) -> bool:
        """``falls``: ``(moment, what happens)``."""
        self.answer, self.falls = answer, dict([falls] if falls else [])
        response = SimpleNamespace(success=None, message=None)
        self.fell_in = []
        self.requests.append((what, self.limp_by is None))
        unread, was_stiff = self.cycle <= self.unread_until, self.limp_by is None
        self.services.on_request(SimpleNamespace(data=what == "on"), response)
        self.requests.pop()
        if what == "off":
            if self.unconfirmed and not response.success and self.limp_by == STUDENT:
                self.limp_by = NOBODY_KNOWS
            if response.success and self.limp_by == ITSELF and (unread or was_stiff and self.fell_in):
                self.limp_by = NOBODY_KNOWS      # it had lost its power a moment before, or in this one, and nobody had read it
            if response.success:
                self.seen_stiff = False
            self.unconfirmed = False
        self.answer = "ok"
        self.fall("after it")
        return response.success

    def fall(self, moment: str) -> None:
        if (what := self.falls.pop(moment, None)) is None:
            return
        falls, answer, self.falls, self.answer = self.falls, self.answer, {}, "ok"
        self.happens(what)
        self.falls, self.answer, self.fell_in = falls, answer, [*self.fell_in, what]

    def torque_off(self):
        return self._does("off", self._limp)

    def energise(self, stops, unless=lambda: False):
        from edubotics_robot.arm_bridge.link_iface import Answer

        return Answer(True, overtaken=True) if unless() else self._does("on", self._stiff, stops)

    def _does(self, what: str, act, knew=None):
        from edubotics_robot.arm_bridge.link_iface import Answer

        self.asked.append(what)
        answer = self.answer
        self.fall("before the board does it")
        self.cycles(1)
        if knew not in (None, self.stops):       # the board has stopped or started since the bridge looked
            return Answer(False, "stopped_since", "Nein.")
        if answer in ("ok", "lost, and seen", "lost, and unseen"):
            act()
            self.unseen_for = 60 if answer == "lost, and unseen" else 0
            self.cycles(1)
        self.fall("before the answer")
        self.cycles(1 if answer in ("ok", "refused") else 30)
        if answer not in ("ok", "refused"):      # the arm link has waited 1 s for one and shakes hands with the board anew
            self.on_link_state(self.link_state("connecting", "absent", "busy", "Belegt."))
            self.on_link_state(self.link_state("ok", "absent", "ok"))
        if (what, answer) == ("off", "ok"):
            self.servos.let_go()                 # as ``LinkAdapter.torque_off``
        return Answer(True) if answer == "ok" else Answer(False, "bus_fault" if answer == "refused" else "busy", "Nein.")

    def _limp(self) -> None:
        """By the student, if it was stiff. When it lost its power by itself in that very moment, or something befell the board, or no
        reading of a known age had shown it stiff since, or nobody confirmed it, nobody can tell what made it limp, and a look is as
        good as none. Inside an „on“ it is the bridge, which lets go again of a torque that an „off“ had overtaken: then it is as it was before."""
        what, was_stiff = self.requests[-1]
        if what == "on":
            self.limp_by = self.before_it if self.limp_by is None else self.limp_by
        elif self.limp_by is None:
            self.limp_by = STUDENT if self.seen_stiff and not {*self.fell_in} & {*TROUBLE} else NOBODY_KNOWS
            self.unconfirmed = True
        elif was_stiff and self.fell_in:
            self.limp_by = NOBODY_KNOWS
        self.state, self.one_held = "limp", False            # the other five hang as they hung

    def _stiff(self) -> None:
        self.before_it = self.before_it if self.limp_by is None else self.limp_by
        self.state, self.limp_by, self.latches, self.seen_stiff, self.one_held = "hold", None, frozenset(), False, False

    # ── what happens to the arm ────────────────────────────────────────────
    def loses_its_power(self) -> None:
        by = ITSELF
        if self.limp_by is None and self.state != "hold":    # the board had believed it limp: only reading the servos tells
            self.unread_until = self.cycle + 17
            by = ITSELF if self.seen_stiff else NOBODY_KNOWS
        self.state, self.limp_by, self.one_held = "limp", by, False

    def happens(self, what: str) -> None:
        stiff = self.limp_by is None
        if what in ("off", "on"):
            self.ask(what)
        elif what == "restart":                  # a board that finds its servos under power holds them
            self.cycles(3)
            self.boot, self.booted, self.read, self.stops = self.boot + 1, self.now, {}, self.stops + 1000
            self.state = "hold" if stiff else "limp"
            if not stiff:
                self.limp_by = ITSELF
        elif what == "reconnection":
            self.on_link_state(self.link_state("lost", "absent", "no_board", "Weg."))
            self.now += 0.3
            self.on_link_state(self.link_state("ok", "absent", "ok"))
            if not stiff:
                self.limp_by = ITSELF
        elif what == "silence":                  # the 12 V were gone for longer than a second
            self.now += 1.2
            self.loses_its_power()
        elif what == "fault":                    # the board looks for its servos anew, and that takes a while
            self.state = "provision_fault"
            self.cycles(max(40, self.unseen_for + 5))
            self.loses_its_power()
        elif what == "behind its back":          # another program switches the servos on, and the board does not know of it
            self.limp_by, self.seen_stiff = None, self.seen_stiff and stiff
            self.cycles(20)
        elif what == "one servo":                # one of them alone, and that ends a hand guiding, once anybody has seen it
            self.one_held = not stiff
            self.cycles(20)
            if not stiff and self.limp_by != ITSELF:
                seen = self.unseen_for < 0 and self.bridge.readings.newest.powered
                self.limp_by = ITSELF if seen else NOBODY_KNOWS
        elif what == "a lost reply":             # nothing happens to the arm: a word on its torque is lost, of each servo one
            self.lost_until = self.cycle + 7
        elif stiff and self.state == "limp":     # nor does it know then that they lost their power again
            self.loses_its_power()
        elif stiff:                              # a limp arm shows nothing of either, and it is nothing to one
            self.loses_its_power()
            self.latches |= {{"dip": "servo_torque_lost", "five minutes": "idle_torque_off"}[what]}
            self.stops += 1
        if what in ("restart", "reconnection"):
            self.seen_stiff = False
        self.cycles(2)


def begins(world: World, how: str) -> None:
    if not how.startswith("limp"):
        assert world.ask("on") and world.limp_by is None
        world.cycles(5)
    if how.startswith("in the student's hand"):
        assert world.ask("off") and world.limp_by == STUDENT
        world.cycles(5)
    if how.endswith("one servo held"):
        world.happens("one servo")
        assert world.limp_by == ITSELF


def looked(world: World) -> bool:
    """A hand turns the joint; whether the bridge refuses the torque for it."""
    if world.limp_by is None:                    # nobody turns a stiff arm: it loses its power first
        world.loses_its_power()
        world.cycles(3)
    world.position = with_joint(2, 50)
    world.cycles(3)
    before = len(world.asked)
    said = world.ask("on")
    assert said is (len(world.asked) > before), "it is asked, or it is refused"
    return not said


def wrong(world: World) -> str:
    world.cycles(60)
    by, looks = world.limp_by or ITSELF, looked(world)
    if by == ITSELF and not looks:
        return "a turned joint gets its torque"
    return "a look after hand guiding" if by == STUDENT and looks else ""


def stories(requests: int, plain: int = 0):
    """Every beginning, and that many requests, each with every answer, and nothing or anything falling into any moment of it; then
    ``plain`` more with every answer."""
    fallen = [()] + [(moment, what) for moment in MOMENTS for what in HAPPENS]
    one = [(what, answer, falls) for what, answer in REQUESTS for falls in fallen
           if not (what == "on" and falls[1:] == ("on",) and falls[0] != "after it")               # one torque-on at a time
           and not (what == "off" and answer != "lost, and seen" and falls[:1] == ("while it looks",))]
    return itertools.product(BEGINS, *[one] * requests, *[[(*request, ()) for request in REQUESTS]] * plain)


def play(story, patch) -> str:
    world = World(patch)
    begins(world, story[0])
    for what, answer, falls in story[1:]:
        world.ask(what, answer, falls)
        world.cycles(4)
    return wrong(world)


@pytest.mark.parametrize("begin", BEGINS)
def test_only_the_torque_after_the_student_s_own_off_goes_unlooked(monkeypatch, begin):
    found, count = collections.defaultdict(list), 0
    for story in itertools.chain(stories(1), stories(1, plain=1)):
        if story[0] == begin:
            count += 1
            if says := play(story, monkeypatch):
                found[says].append(story[1:])
    assert not found, {says: (len(these), these[:6]) for says, these in found.items()}
    assert count > 3000
