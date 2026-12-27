# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the operator is told before the arm moves, comes under power or falls (spec B, B17).

Every program has an ``announcement(args)``: what moves, how far the claw comes, how fast, where he stands, what lies under the arm,
and what Ctrl+C does in exactly that program. The program asks with it (``Announcement.question``, answered by its own word:
``keyboard.go``), and the sittings' pages print the same object, so no page can say something else. Reach and speed are computed from
the program's own paths with the driver's geometry (``claw``); ``test_native_bench_play.py`` holds every word of it to what the
simulated arm then does.

After any question that may have brought his hands to the arm, the next motion has a question of its own (``again``).
"""

from __future__ import annotations

import functools
import math
from typing import NamedTuple

from . import driver_ast, hat_link, keyboard  # noqa: F401 - hat_link puts the protocol on the path

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402

FREE_CM = 70                     # round the middle of the base. The fingertip cannot come farther than 57 cm anywhere
MICROPHONE_CM = 60               # the sound meter's place, from the axis of the base: the claw sweeps 27 to 32 cm there
CUSHION_CM = 3                   # what may lie under the arm: no part of it comes lower than 3.4 cm on a path that is not a fall
FINGERTIP_IN_FRAME5_M = (0.0, 0.0, 0.1086)      # the closed claw's tip, the solver's TCP
FASTEST_JOINT_RAD_S = spec.GOAL_SPEED_CAP_STEPS * spec.RAD_PER_TICK     # the cap in every goal: how fast a jump can be
STEP_RAD = 0.1                   # between two places the claw is looked at

# Who lets the arm go when this program is not there any more. SW1 decides it.
BOARD, SERVOS, ASKS, LIMP = "the board", "nobody", "nobody but at HOME", "nothing"
CTRL_C = {
    BOARD: "Ctrl+C: the arm stops, holds where it stands for 5 minutes, and then falls limp by itself; what was measured is kept. The same when "
           "the cable is out, the lid is closed or the computer dies.",
    SERVOS: "Ctrl+C: the arm stops, holds where it stands, and NOBODY lets it go; what was measured is kept. Put a hand under the forearm and "
            "switch the 12 V off. The same when the cable is out, the lid is closed or the computer dies.",
    ASKS: "Ctrl+C: the arm stops and holds where it stands; what was measured is kept. At HOME the program then asks before it lets the arm go; anywhere "
          "else NOBODY lets it go: a hand under the forearm, the 12 V off. When the cable is out, the lid is closed or the computer dies, it holds "
          "too, and nobody lets it go.",
    LIMP: "Ctrl+C: the program ends; it switches nothing on.",
}
STAND = (f"Nobody and nothing within {FREE_CM} cm of the middle of its base. You stand outside that, a hand at the 12 V switch.")
UNDER = f"Under the arm lies only the flat cushion, at most {CUSHION_CM} cm high. The camera tower is taken off."
# What nobody may believe in: a stop that is not there.
COLLISION = ("NOTHING STOPS THE ARM WHEN IT MEETS SOMETHING, only you: the board's collision stop is not armed, because it does not know this arm's weight yet."
             if spec.COLLISION_FIT_RECORD is None else
             "The board's collision stop works only in teleoperation, and there only for an arm that stands on something: while the leader moves it, it looks away. In the "
             "motions of this program NOTHING stops the arm when it meets something, only you.")
FIRST_GLIDE = "It comes under power where it lies and glides to HOME in 3 s: the claw ends 30 cm in front of the base, 21 cm high."


class Claw(NamedTuple):
    """Where the fingertip comes to on a program's paths, and how fast."""
    out_cm: int                      # the farthest from the axis of the base
    low_cm: int
    high_cm: int
    m_s: float

    def __str__(self):
        if self.m_s < 0.05:
            return f"the claw stays {self.out_cm} cm from the middle of the base, {self.high_cm} cm above the table"
        return (f"the claw comes up to {self.out_cm} cm from the middle of the base, {self.low_cm} to {self.high_cm} cm above the table, "
                f"as fast as {self.m_s:.1f} m/s")


def fingertip(pose):
    return _fingertip(tuple(pose[:5]))


@functools.lru_cache(maxsize=1 << 16)           # a path is run there and back, and the programs of a sitting share theirs
def _fingertip(pose):
    rotation, origin = driver_ast.load_geometry().link_frames(list(pose))[5]
    return tuple(origin[i] + sum(rotation[i][k] * FINGERTIP_IN_FRAME5_M[k] for k in range(3)) for i in range(3))


def jump(begin, end):
    """The path of a goal that jumps: as fast as the speed cap lets a joint run."""
    way = max(abs(b - a) for a, b in zip(begin, end))
    return [(list(begin), 0.0), (list(end), max(way, 1e-6) / FASTEST_JOINT_RAD_S)]


def claw(*paths):
    """The ``Claw`` of ``paths``, each [(the six joints in rad, s)]."""
    out, low, high, fastest = 0.0, math.inf, -math.inf, 0.0
    for path in paths:
        tip = fingertip(path[0][0])
        seen = [tip]
        for (a, ta), (b, tb) in zip(path, path[1:]):
            n = max(1, math.ceil(max(abs(y - x) for x, y in zip(a, b)) / STEP_RAD))
            for i in range(1, n + 1):
                now = fingertip([x + (y - x) * i / n for x, y in zip(a, b)])
                if tb > ta:
                    fastest = max(fastest, math.dist(tip, now) * n / (tb - ta))
                tip = now
                seen.append(now)
        out = max(out, *(math.hypot(p[0], p[1]) for p in seen))
        low, high = min(low, *(p[2] for p in seen)), max(high, *(p[2] for p in seen))
    return Claw(math.ceil(100 * out), max(0, math.floor(100 * low)), math.ceil(100 * high), math.ceil(10 * fastest) / 10)


def joined(claws):
    claws = list(claws)
    return Claw(max(c.out_cm for c in claws), min(c.low_cm for c in claws), max(c.high_cm for c in claws), max(c.m_s for c in claws))


# What follows a leader comes wherever the leader is moved: the arm's whole reach, at the speed cap.
ANYWHERE = Claw(57, 0, 70, math.ceil(10 * 0.57 * FASTEST_JOINT_RAD_S) / 10)


class Announcement(NamedTuple):
    what: str                        # what moves, in a sentence or two
    claw: Claw | None                # None: the arm does not move by itself
    by: str                          # who lets the arm go (BOARD, SERVOS, ASKS, LIMP), or what Ctrl+C does in its own words
    word: str = ""                   # what he types
    first: str = FIRST_GLIDE         # "" when the arm stands already
    stop: str | None = None          # what is true of the collision stop in this program, when it is not ``COLLISION``
    under: str = UNDER               # what lies under the arm

    def lines(self):
        """What is said, a sentence a line; the same on the page and on the screen."""
        if self.claw is None:
            return [self.what, CTRL_C.get(self.by, self.by)]
        where = str(self.claw)
        return [line for line in (f"THE ARM MOVES. {self.what}", self.first, where[0].upper() + where[1:] + ".", STAND, self.under,
                                  (COLLISION if self.stop is None else self.stop) if self.by == BOARD else "", CTRL_C.get(self.by, self.by)) if line]

    def question(self):
        return "\n".join(["", *self.lines(), f"Type {self.word} and Enter to start, or press Ctrl+C to stop: "])


def limp(by, where="from HOME: forward, the claw from 21 cm high"):
    """The question before the torque goes off."""
    left = "it holds on for 5 minutes and then falls by itself" if by == BOARD else "it holds on until you switch the 12 V off"
    return (f"THE ARM FALLS. The torque goes off now and the arm falls limp where it stands ({where}). Support its forearm or clear its "
            f"way, no head and no hand under it. (Ctrl+C: {left}.) Type limp and Enter ")


def by_hand(ask, work, what, word, go=keyboard.go):
    """Work with his hands at the arm, and then the question before the next motion, which is one of its own (``go``: ``HatArm.typed``). What he
    answered to the first („s" to leave it out)."""
    said = ask(f"{work} Press Enter when that is done ").strip().lower()
    if said != "s":
        go(ask, again(what, word))
    return said


# After a question whose answer lets the arm go on.
GOES_ON = "After your answer THE ARM MOVES again: stay outside. "


def again(what, word):
    """The question before a motion in the middle of a program, after his hands were at the arm."""
    return f"THE ARM MOVES. {what} Hands and head away from it, stand outside the {FREE_CM} cm. Type {word} and Enter "


__all__ = ["ANYWHERE", "ASKS", "Announcement", "BOARD", "CTRL_C", "Claw", "FREE_CM", "GOES_ON", "LIMP", "SERVOS", "STAND", "UNDER", "again", "by_hand", "claw", "fingertip", "joined", "jump", "limp"]
