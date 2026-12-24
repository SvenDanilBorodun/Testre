# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every state ``edubotics_station.supervisor.Machine`` can reach (spec C, C4-08a; the brief's „model it").

The machine is the product's own. Beside it stands the WORLD: which processes really live, changed only by what the
machine asks for and by what a child does on its own - end at any moment, say ``ready``, hang, refuse to be killed. Every
event is tried in every state, in any order, the two timers independent of each other; so an order that could never
happen on a real clock is tried as well, and none that can is left out. ``violations`` says what must never be. How a
start came to its end the world remembers by itself (``remembers``), from the events and the processes and never from what
the machine noted: a reason that is told for another one is a violation.

    python native/tests/tools/supervisor_walk.py            the numbers
"""

from __future__ import annotations

import collections
import copy
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_station import supervisor as s  # noqa: E402

LOOK_LINK = "the look's arm link"
MOST_REQUESTS = 2                      # of one kind that wait at once: „two clicks, two pages“
MOST_STATES = 60_000                   # it has 13 138 today
SETTLED = (s.DOWN, s.UP, s.GONE)


class World:
    """The machine, the living processes, and which of them the machine has told what."""

    def __init__(self, has_capture: bool) -> None:
        self.machine = s.Machine(has_capture)
        self.alive: frozenset = frozenset()
        self.bridge = None             # the pair the living capture process sends pictures to
        self.asked = 0                 # requests get numbers; which one is which does not change a state
        self.open: tuple = ()          # requests that nobody has answered
        self.clicked = False           # „Umgebung starten“, and no pair since
        self.wrong: tuple = ()
        self.on = False                # somebody started an environment, and nothing ended it for good
        self.ends = 0                  # of a pair, in a row
        self.overdue = False           # what this phase waits for was killed once
        self.how = None                # it came to its end, as a page has to say it

    def key(self) -> tuple:
        m = self.machine
        return (m.phase, m.deadline is not None, m.arm_link, m.robot_tier, m.wanted, m.asked_for, self.clicked, m.killed, m.stuck, m.crashes, m.leaving,
                m.starting is not None, len(m.stopping), len(m.looking), m.capture, m.bridge, m.capture_crashes,
                m.capture_deadline is not None, self.alive, self.bridge == m.number if self.bridge else None,
                tuple(sorted(kind for kind, _ in self.open)), self.wrong, m.end, self.on, self.ends, self.overdue, self.how)

    def request(self, kind: str) -> tuple:
        self.asked += 1
        self.open += ((kind, self.asked),)
        return self.open[-1]

    def after(self, name: str, event, *details, now: float = 0.0) -> tuple:
        """This world after one event, and the actions the machine asked for."""
        world = copy.copy(self)
        world.machine = copy.copy(self.machine)
        for waiting in ("stopping", "looking"):
            setattr(world.machine, waiting, list(getattr(self.machine, waiting)))
        told = False
        for given, change in event(world, *details):
            if given is not None:
                world.alive -= {given}
                if given is s.CAPTURE:
                    world.bridge = None
            method, *arguments = change
            if method == "start" and world.machine.starting is None:
                world.clicked = True
            actions = world.machine.step(now, getattr(world.machine, method), *arguments)
            told = told or bool({action for action, *_ in actions} & {s.ANSWER, s.SAY, s.NOT_BACK})
            world.did(actions)
        if self.machine.wanted and not world.machine.wanted and not (
                told or world.machine.stopping or world.machine.leaving):
            world.wrong += ("an environment that is gone and told nobody",)
        self.remembers(world, name)
        if world.machine.end is not world.how:
            world.wrong += (f"it ended {world.how!r} and is told as {world.machine.end!r}",)
        if world.machine.wanted is not world.on:
            world.wrong += ("the machine and the world do not agree whether somebody wants an environment",)
        if self.machine.phase is s.GONE is not world.machine.phase:
            world.wrong += ("the station came back from its end",)
        return world, name

    def remembers(self, after: "World", event: str) -> None:
        """What the world knows of the environment after ``event``, from what happened and who lives; of the machine only the
        phase it was in, which says what its timer waited for."""
        phase, pending = self.machine.phase, "start" in {kind for kind, _ in self.open}
        what = event.partition(" ")[0]

        def over(how) -> None:
            if after.on:
                after.on, after.how = False, how
        after.overdue = self.overdue and after.machine.phase is phase
        if what == "leave":
            after.on = False
        elif what == "stop" and not self.machine.leaving:
            over(s.CANCELLED if pending else None)
        elif what == "start" and not self.on and len(after.open) > len(self.open):       # taken: it waits for its answer
            after.on, after.ends, after.how = True, 0, None
        elif what == "looked" and phase is s.LOOKING:
            if self.how is s.NOT_READY:
                after.how = None                                      # the arms are what they are now
            if event != "looked True":
                over(s.NOT_READY)
        elif phase is s.PREPARING and event in ("prepared False", "deadline"):
            over(s.NOT_PREPARED if pending else s.LOST)
        elif event == "deadline" and phase is s.STARTING:
            over(s.NO_READY)
        elif event == "deadline" and phase is s.UP:
            after.ends = 0
        elif event == "deadline" and phase in (s.LOOKING, s.STOPPING, s.ENDING):
            if self.overdue:
                over(s.LOOK_HUNG if phase is s.LOOKING else s.STUCK if pending else s.BROKE)
            after.overdue = True
        elif {s.ARM_LINK, s.ROBOT_TIER} & self.alive and not {s.ARM_LINK, s.ROBOT_TIER} & after.alive and self.on:
            after.ends = self.ends + 1
            if after.ends == s.CRASHES:
                over(s.CRASHED)

    def did(self, actions) -> None:
        m = self.machine
        for action, *given in actions:
            if action is s.ANSWER:
                if given[0] not in self.open:
                    self.wrong += ("a request was answered twice",)
                self.open = tuple(request for request in self.open if request != given[0])
            elif action is s.LOOK:
                if self.alive & {LOOK_LINK, s.ARM_LINK, s.ROBOT_TIER}:
                    self.wrong += ("a look beside another arm link",)
                self.alive |= {LOOK_LINK}
            elif action is s.START_PAIR:
                if self.alive & {LOOK_LINK, s.ARM_LINK}:
                    self.wrong += ("two arm links",)
                if s.ROBOT_TIER in self.alive:
                    self.wrong += ("two robot tiers",)
                if given[0] and not self.clicked:
                    self.wrong += ("a pair nobody clicked for switches the arm on",)
                self.clicked = False
                self.alive |= {s.ARM_LINK, s.ROBOT_TIER}
            elif action is s.START_CAPTURE:
                if s.CAPTURE in self.alive:
                    self.wrong += ("two capture processes",)
                self.alive |= {s.CAPTURE}
            elif action is s.BRIDGE_START:
                if s.ROBOT_TIER not in self.alive or self.bridge:
                    self.wrong += ("a bridge without a new tier",)
                self.bridge = m.number
            elif action is s.BRIDGE_STOP:
                if s.ROBOT_TIER in self.alive:
                    self.wrong += ("the bridge ended before the recorder",)
                self.bridge = None

    def events(self):
        """``(name, event, details)`` for everything that can happen now."""
        m = self.machine
        waiting = collections.Counter(kind for kind, _ in self.open)
        for kind, details in (("start", (True,)), ("start", (False,)), ("stop", ()), ("look", ())):
            if waiting[kind] < MOST_REQUESTS:
                yield f"{kind} {details}", lambda w, kind=kind, details=details: [
                    (None, (kind, w.request(kind), *details))]
        for how in (s.ORDERLY, s.SESSION_END):
            yield f"leave {how}", lambda w, how=how: [(None, ("leave", how))]
        if m.deadline is not None:
            yield "deadline", lambda w: [(None, w.timer("deadline"))]
        if m.capture_deadline is not None:
            yield "capture deadline", lambda w: [(None, w.timer("capture_deadline"))]
        if LOOK_LINK in self.alive:
            for ready in (True, False):
                yield f"looked {ready}", lambda w, ready=ready: [(LOOK_LINK, ("looked", ready))]
        if m.phase is s.PREPARING:
            for done in (True, False):
                yield f"prepared {done}", lambda w, done=done: [(None, ("prepared", w.machine.number, done))]
        yield "an old preparation", lambda w: [(None, ("prepared", w.machine.number - 1, True))]
        yield "an old end", lambda w: [(None, ("ended", s.ROBOT_TIER, w.machine.number - 1))]
        if s.ROBOT_TIER in self.alive:
            yield "ready", lambda w: [(None, ("ready", w.machine.number))]
            yield "the tier ends", lambda w: [(s.ROBOT_TIER, ("ended", s.ROBOT_TIER, w.machine.number))]
        if s.ARM_LINK in self.alive:
            yield "the arm link ends", lambda w: [(s.ARM_LINK, ("ended", s.ARM_LINK, w.machine.number))]
        if s.CAPTURE in self.alive:
            yield "the capture process ends", lambda w: [(s.CAPTURE, ("ended", s.CAPTURE, w.machine.capture_number))]
            yield "the capture process is silent", lambda w: [(None, ("capture_silent", w.machine.capture_number))]

    def timer(self, which: str) -> tuple:
        """Only this one runs out: the machine's now is its deadline, the other's lies after it."""
        m = self.machine
        other = "capture_deadline" if which == "deadline" else "deadline"
        setattr(m, which, 0.0)
        if getattr(m, other) is not None:
            setattr(m, other, 1.0)
        return ("tick",)

    def violations(self):
        """What must never be, in the state after an event."""
        m, alive = self.machine, self.alive
        yield from self.wrong
        for ours, name in ((m.arm_link, s.ARM_LINK), (m.robot_tier, s.ROBOT_TIER), (m.capture, s.CAPTURE)):
            if ours is not (name in alive) and m.phase is not s.GONE:
                yield f"the {name} lives without an owner" if name in alive else f"a dead {name} is believed alive"
        if LOOK_LINK in alive and m.phase not in (s.LOOKING, s.GONE):
            yield "the look's arm link lives without an owner"
        tier, link = s.ROBOT_TIER in alive, s.ARM_LINK in alive
        if tier and not link and m.phase not in (s.STOPPING, s.LEAVING, s.GONE):
            yield "a robot tier without an arm link goes on"
        if link and not tier and m.phase not in (s.ENDING, s.GONE):
            yield "an arm link without a robot tier goes on"
        if (tier or link) and m.phase in (s.DOWN, s.LOOKING, s.PREPARING, s.WAITING):
            yield "a child of a pair lives while there is none"
        if m.phase is s.UP and s.CAPTURE in alive and self.bridge != m.number:
            yield "the capture process was not told of this tier"
        if self.bridge and not tier and m.phase is not s.GONE:
            yield "pictures go to a port nobody owns any more"
        if m.phase not in SETTLED and m.deadline is None:
            yield f"nothing ends {m.phase}"
        if m.phase in SETTLED and self.open:
            yield f"a request nobody answers in {m.phase}"
        if m.leaving and m.wanted:
            yield "the station leaves and starts"
        if m.capture is False and m.has_capture and not m.leaving and m.capture_deadline is None and m.phase is not s.GONE \
                and self.machine.capture_number:
            yield "the capture process never comes back"


def first(has_capture: bool = True) -> World:
    return World(has_capture).after("boot", lambda w: [(None, ("boot",))])[0]


def walk(has_capture: bool = True) -> tuple:
    """``{key: (world, how: (the key before, the event's name))}`` for every reachable state, and the number of steps."""
    begin = first(has_capture)
    seen = {begin.key(): (begin, None)}
    waiting, steps = collections.deque([begin]), 0
    while waiting:
        world = waiting.popleft()
        if world.wrong:                       # what follows a wrong state says nothing
            continue
        for name, event in world.events():
            after, _ = world.after(name, event)
            steps += 1
            if after.key() not in seen:
                assert len(seen) < MOST_STATES, "the machine's states have no end"
                seen[after.key()] = (after, (world.key(), name))
                waiting.append(after)
    return seen, steps


def path(seen: dict, key: tuple) -> list:
    """The events that lead to a state."""
    names = []
    while seen[key][1] is not None:
        key, name = seen[key][1]
        names.append(name)
    return names[::-1]


def left_alone(world: World, killable: bool) -> tuple:
    """What becomes of a state when every child hangs and nobody clicks: only timers run out, and a killed child ends
    (``killable``) or a driver keeps it for good. ``(the world at the end, seconds)``; the end is a settled state, or for
    an unkillable child the first one in which nobody waits any more."""
    world, _ = world.after("copy", lambda w: [])
    world.machine.capture_deadline = None
    seconds = 0.0
    for _ in range(40):
        m = world.machine
        if m.phase in SETTLED or (not killable and not world.open and not m.leaving):
            return world, seconds
        now = m.deadline
        seconds += now - m._now
        actions = m.step(now, m.tick)
        world.did(actions)
        m._now = now
        for action, *_ in actions:
            who = {s.KILL_TIER: s.ROBOT_TIER, s.KILL_ARM_LINK: s.ARM_LINK, s.KILL_LOOK: LOOK_LINK,
                   s.KILL_CAPTURE: s.CAPTURE}.get(action)
            if killable and who in world.alive and m.phase is not s.GONE:
                world.alive -= {who}
                event = (m.looked, False) if who is LOOK_LINK else (
                    m.ended, who, m.capture_number if who is s.CAPTURE else m.number)
                world.did(m.step(now, *event))
    raise AssertionError(f"still {world.machine.phase} after {seconds} s")


if __name__ == "__main__":
    for has_capture in (True, False):
        states, steps = walk(has_capture)
        wrong = {}
        for key, (world, _) in states.items():
            for violation in world.violations():
                wrong.setdefault(violation, path(states, key))
        phases = collections.Counter(world.machine.phase for world, _ in states.values())
        print(f"capture process: {has_capture}; {len(states)} states, {steps} steps; {dict(phases)}")
        for violation, how in sorted(wrong.items()):
            print(f"  WRONG: {violation}: {' -> '.join(how)}")
