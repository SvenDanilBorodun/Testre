# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Who looks at the arm while a person plays a sitting (spec B, B17; ``native_bench_play.py``).

``Hands`` is the bench's real keyboard (``lib/keyboard.py``) with the person's fingers instead of a terminal: every question of every
program goes through the class the owner's keys go through. ``hasty``: he types everything too early and twice.

``Watch`` looks at the simulated servos, never at what a program says of them: whenever the torque comes on, goes off, or a joint
under power moves, the last question he answered must have said so, and the claw must stay where, and as slow as, he was told.
"""

from __future__ import annotations

import math
import re

from native_bench_hat import free_to_leave, fs  # noqa: F401 - first: it puts the packages on the path

from lib import announce, keyboard
from lib.hat_arm import convert, spec

READS_S = 1.5                    # how long he takes to read a question and to answer
WAY = re.compile(r"by up to (\d+) cm")
SAID_IT_MOVES = re.compile(r"THE ARM MOVES|TORQUE COMES ON|THE TORQUE IS ASKED FOR|may switch itself on")
SAID_IT_FALLS = re.compile(r"THE ARM FALLS|goes limp again at once|the servo goes limp")
CLAW = re.compile(r"claw (?:comes up to|stays) (\d+) cm from the middle of the base, (?:(\d+) to )?(\d+) cm above the table(?:, as fast as ([\d.]+) m/s)?", re.IGNORECASE)
MOVED_TICKS = 30                 # what no resting joint does
CM, SLOW_M_S = 3, 0.25           # the servo runs past its goal a little, and catches up a little faster than its goal ran
FASTER = 1.25


class Fingers:
    """The terminal's side of the keyboard: a line is there once he typed it, and what lies there unread is thrown away by a flush."""

    def __init__(self, hands):
        self.hands, self.typed = hands, []

    def isatty(self):
        return True

    def readline(self):
        return self.typed.pop(0) if self.typed else self.hands.types()


class Hands(keyboard.Keyboard):
    """``table.answer(question)`` is what he does and types."""

    def __init__(self, table, hasty=False):
        self.table, self.hasty = table, hasty
        self.fingers, self.asked_for = Fingers(self), None
        super().__init__(stream=self.fingers, out=self, clock=lambda: table.clock.now_us / 1e6)

    # the terminal
    def write(self, text):
        self.table.hears(text)
        if text != keyboard.TOO_SOON:
            self.asked_for = text

    def flush(self):
        pass

    def _forget(self):
        self.fingers.typed.clear()

    def listen(self):
        """What he types while the arm moves is handed over by ``drain``; there is no thread to race."""

    def drain(self):
        return self.table.drains()

    def _answer(self, question, poll):
        if poll is not None:                # the program goes on with its own work while he reads
            end = self._now() + READS_S
            while self._now() < end:
                poll()
        free_to_leave(question)
        if self.hasty:                      # everything he could have typed before it was asked, a half line too
            self.fingers.typed += ["\n", "y\n", "go\n", (keyboard.WORD.search(question) or [None, "x"])[1] + "\n"]
        return super()._answer(question, None)

    def _typed(self, _number, _poll):       # his fingers are this program's: no thread waits for them
        line = self._line(self.fingers)
        return self._now(), line.strip()

    def types(self):
        question, self.asked_for = self.asked_for, None
        if self.hasty and question is not None and not getattr(self, "bounced", False):
            self.bounced, self.asked_for = True, question       # the second Enter of a double press: too soon to be an answer
            self.table.passes(150_000)
            return (keyboard.WORD.search(question) or [None, "y"])[1] + "\n"
        self.bounced = False
        self.table.passes(int(READS_S * 1e6))
        said = self.table.answer(question)
        if self.hasty:
            self.fingers.typed.append(said + "\n")              # and once more: it lies there for the next question
        return said + "\n"


class Watch:
    """``table.bus`` watched on its own time line. ``wrong``: what happened unsaid."""

    EVERY_US = 40_000

    def __init__(self, table):
        self.table, self.bus = table, table.bus
        self.wrong, self.moves_said, self.falls_said, self.claw = [], False, False, None
        self.at_us = 0
        self.torque, self.rest, self.tip = (0,) * 6, None, None
        real = self.bus._integrate                  # noqa: SLF001

        def integrate(t_us):
            real(t_us)
            if t_us - self.at_us >= self.EVERY_US and not self.looking:
                self.looking = True
                try:
                    table.work()                    # what his hands were to do by now
                    self.look(t_us)
                finally:
                    self.looking = False
        self.looking = False
        self.bus._integrate = integrate             # noqa: SLF001

    def answered(self, question):
        """He answered this one: what it said is what may happen now. The same question once more (his word was another) changes nothing."""
        if question.startswith("Nothing was done"):
            return
        self.claw_may = self.claw_may and "the line above says" in question
        self.moves_said, self.falls_said = bool(SAID_IT_MOVES.search(question)), bool(SAID_IT_FALLS.search(question))
        self.said = question
        way = WAY.search(question)
        self.way = (int(way.group(1)), self.where()) if way else None      # so far the claw goes, by its own word, until the next question
        found = CLAW.search(question)
        if found:
            out, _low, high, fast = found.groups()
            self.claw = int(out), int(high), float(fast or 0.0)
            if " to start, or press" in question:       # what the whole program does; a question on the way speaks of its own motion
                self.whole = self.claw

    way = None

    def where(self):
        """The claw's tip by the servos' own readings."""
        return announce.fingertip([convert.tick_to_rad(self.bus.servo(sid).reading(), spec.JOINT_SIGNS[sid - 1]) for sid in range(1, 7)])

    said = "(nothing was asked)"
    claw_may = False                                # a line said that the claw alone goes limp

    case, whole = "", None                          # which case a program said it is in, for the note

    def heard(self, line):
        if " …" in line:                            # the line a program writes as each of its cases begins
            self.case, self.claw = line.strip()[:70], self.whole
        self.claw_may = self.claw_may or "the claw goes limp, the rest holds" in line

    def note(self, what):
        line = f"{what}; in {self.case}; the last question: „{self.said.strip()[-160:]}“"
        if line not in self.wrong:
            self.wrong.append(line)

    def look(self, t_us):
        dt, self.at_us = max(1e-3, (t_us - self.at_us) / 1e6), t_us
        servos = [self.bus.servo(sid) for sid in range(1, 7)]
        torque = tuple(int(s.reg[40] == 1) for s in servos)
        at = [s.reading() for s in servos]
        if any(b > a for a, b in zip(self.torque, torque)) and not self.moves_said:
            self.note("the torque came on unsaid")
        off = [k for k, (a, b) in enumerate(zip(self.torque, torque)) if b < a]
        if off and not (self.falls_said or self.table.he_did_it or off == [5] and self.claw_may):
            self.note("the torque went off unsaid")
        if torque != self.torque or self.rest is None:
            self.torque, self.rest, self.tip = torque, at, None
        if not any(torque):
            self.rest, self.tip = at, None
            return
        if any(on and abs(b - a) > MOVED_TICKS for on, a, b in zip(torque, self.rest, at)):
            if not self.moves_said:
                self.note(f"the arm moved unsaid, {[round(b - a) for a, b in zip(self.rest, at)]} ticks")
            self.rest = at
        elif max(abs(b - a) for a, b in zip(self.rest, at)) < 3:
            self.rest = at
        if self.claw is None or not all(torque):
            self.tip = None
            return
        tip = announce.fingertip([convert.tick_to_rad(x, spec.JOINT_SIGNS[j]) for j, x in enumerate(at)])
        out = 100 * math.hypot(tip[0], tip[1])
        if self.way is not None and 100 * math.dist(tip, self.way[1]) > self.way[0] + 1:
            self.note(f"the claw went {100 * math.dist(tip, self.way[1]):.0f} cm, „by up to {self.way[0]} cm“ was said")
        if self.moves_said and self.tip is not None and dt <= 0.2:
            fast = math.dist(tip, self.tip) / dt
            most_out, most_high, most_fast = self.claw
            if out > most_out + CM or 100 * tip[2] > most_high + CM:
                self.note(f"the claw came to {out:.0f} cm out and {100 * tip[2]:.0f} high, {most_out} and {most_high} were said")
            if fast > max(FASTER * most_fast, SLOW_M_S):
                self.note(f"the claw ran at {fast:.2f} m/s, {most_fast} were said")
        self.tip = tip


__all__ = ["Hands", "Watch"]
