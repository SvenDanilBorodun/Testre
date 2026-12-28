# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One joint at a time, behind the HAT: where each joint of the V1 has room to run, ramps and steps there, and what the board
saw of them (spec B, B17: the motion gates X1, X2, X4, X5, X6 and X10).

``PLACES`` holds, per joint, a pose of the others in which it may run from one end to the other: clear of the table by the
driver's box model (``HatArm.judge`` asks it again before every path) and of the arm itself by the server's
(``test_native_bench_moves.py``, which walks every path of these programs).

``watched`` is what a motion leaves behind: the board's STATE of every cycle, with goal, position, speed and load; a cycle
the link lost is filled from the board's own memory.
"""

from __future__ import annotations

from typing import NamedTuple

from . import hat_bars
from .hat_arm import HOME, N, STATE_NAME, BenchStop, NotDone, Uneven, convert, spec

TICK_S = 0.01
PER_RAD = 1.0 / spec.RAD_PER_TICK


class Place(NamedTuple):
    name: str
    joint: int                   # 0 to 5
    pose: tuple                  # the six joints; the joint's own entry is the middle of its run
    lo: float
    hi: float


# The upper arm upright and the forearm high for the joints gravity does not load; joints 2 and 3 at two poses each, because
# what they carry changes with it.
PLACES = (
    Place("1", 0, (0.0, 1.2, 1.6, 0.0, 0.0, 0.9), -1.3, 1.3),
    Place("2", 1, (0.0, 1.1, 2.4, 0.0, 0.0, 0.9), 0.15, 2.05),
    Place("2-folded", 1, (0.0, 0.65, 0.9, 0.0, 0.0, 0.9), 0.15, 1.15),
    Place("3", 2, (0.0, 1.5708, 2.0, 0.6, 0.0, 0.9), 1.05, 2.9),
    Place("3-back", 2, (0.0, 1.0, 1.5, 0.0, 0.0, 0.9), 0.8, 2.2),
    Place("4", 3, (0.0, 1.5708, 1.9, 0.0, 0.0, 0.9), -1.5, 1.5),
    Place("5", 4, (0.0, 1.2, 1.6, 0.0, 0.0, 0.9), -1.4, 1.4),
    Place("6", 5, (0.0, 1.2, 1.6, 0.0, 0.0, 0.8), 0.1, 1.5),
)
FIRST = tuple(p for p in PLACES if "-" not in p.name)     # one place a joint
SETTLE_S = 0.6


def at(place, value):
    """The place's pose with its joint at ``value`` rad."""
    q = list(place.pose)
    q[place.joint] = value
    return q


def go_to(arm, pose, seconds=2.0):
    arm.play(arm.leg(pose, seconds))


def ramp_points(arm, place, end, speed):
    """A goal that runs from where it is to ``end`` at ``speed`` rad/s and stops dead."""
    held = arm.held()
    return [(held, 0.0), (at(place, end), abs(end - held[place.joint]) / speed)]


def there_and_back(place, end, speed):
    """The two paths of a joint that runs from its lower end to ``end`` and back at ``speed``."""
    low, far, seconds = at(place, place.lo), at(place, end), abs(end - place.lo) / speed
    return [[(low, 0.0), (far, seconds)], [(far, 0.0), (low, seconds)]]


def ramp(arm, place, end, speed, settle_s=SETTLE_S):
    """That ramp played, and what the board saw from its begin until the arm had ``settle_s`` to arrive."""
    points = ramp_points(arm, place, end, speed)
    mark = arm.start(points)
    arm.finish(mark, points[-1][1])
    arm.run(max(0.0, settle_s - 0.3))
    return watched(arm, mark)


RESTS_S, RESTS_TICKS = 0.3, 2     # as B4 judges it


def comes_to_rest(arm, within_s=3.0):
    """No joint has moved for ``RESTS_S``, as the servos say now: only then may he go near. ``NotDone`` when one still does."""
    end = arm.clock.now() + within_s
    while arm.clock.now() < end:
        mark = arm.mark()
        arm.run(RESTS_S)
        at = [f["pos"] for f in arm.named("STATE", mark)]
        if len(at) > 1 and all(max(p[j] for p in at) - min(p[j] for p in at) <= RESTS_TICKS for j in range(len(at[0]))):
            return
    raise NotDone("the arm does not come to rest: nobody goes near it")


def jump(arm, target):
    """The goal is ``target`` from the next cycle on: a path of one point. The way there is judged as a path is. The index in
    ``heard`` before it."""
    arm.judge([(arm.held(), 0.0), (list(target), 1.0)])
    return arm.send_path([(list(target), 0.0)], purpose=1)


def step(arm, target, seconds):
    mark = jump(arm, target)
    arm.run(seconds)
    return watched(arm, mark)


def watched(arm, mark):
    """The STATEs from ``mark`` on, one a cycle, their positions counted from their goals."""
    states = arm.named("STATE", mark)
    if len(states) < 2:
        raise BenchStop("the board sends no STATE")
    if states[-1]["cycle"] - states[0]["cycle"] != len(states) - 1:
        have = {f["board_us"] for f in states}
        kept = [f for f in arm.ring() if f["board_us"] not in have and states[0]["board_us"] < f["board_us"] < states[-1]["board_us"]]
        states = sorted(states + kept, key=lambda f: f["board_us"])
        if any(b["board_us"] - a["board_us"] > 1.5e6 * TICK_S for a, b in zip(states, states[1:])):
            raise Uneven("some of the board's STATEs got lost on the way, and its memory does not hold them any more")
    return states


def series(states, joint, what="pos"):
    """[(s from the first, ticks)] of one joint."""
    begin = states[0]["board_us"]
    return [((f["board_us"] - begin) / 1e6, f[what][joint]) for f in states if what in f]


def latched(states):
    mask = 0
    for f in states:
        mask |= f["latch_mask"]
    return mask


def silences(states):
    """How long the servos did not answer, ms by the board's own cycles: one number for every gap of every servo."""
    out, since, last = [], {}, None
    for f in states:
        for joint in range(N):
            if f["missed_mask"] & 1 << joint:
                since.setdefault(joint, f["cycle"])
            elif joint in since:
                out.append((f["cycle"] - since.pop(joint)) * 10)
        last = f["cycle"]
    return out + [(last + 1 - cycle) * 10 for cycle in since.values()]


def moving(states):
    return [f for f in states if STATE_NAME.get(f["kernel_state"]) in ("moving", "teleop", "setpoint")]


def followed(states, joint, speed_ticks_s, acceleration, bars):
    """What a good arm's joints lag at this image's ``Acceleration`` (``hat_bars``): the failures."""
    speeds = [0.0] * N
    speeds[joint] = speed_ticks_s
    _numbers, failures = hat_bars.follow_failures(states, speeds, acceleration or 254, bars)       # 0: the servo's most
    return failures


HEADER = ["part", "t_mono_ns", "board_us", "kernel_state", "latch_mask"] + \
    [f"{what}_id{sid}" for sid in spec.SERVO_IDS for what in ("pos_tick", "pos_rad", "goal_tick", "goal_rad", "speed", "load")]


def rows(part, states, arm):
    out = []
    for f in states:
        row = [part, int((f["board_us"] + arm._offset_us) * 1000), f["board_us"], STATE_NAME.get(f["kernel_state"]), f["latch_mask"]]
        for j in range(N):
            for ticks in (f["pos"][j] % spec.TICKS_PER_REV, f["goal"][j]):
                row += [ticks, round(convert.tick_to_rad(ticks, spec.JOINT_SIGNS[j]), 5)]
            row += [f["vel"][j], f["load"][j]] if "vel" in f else ["", ""]
        out.append(row)
    return out


def tables(all_rows):
    return {"motion": (HEADER, all_rows)}


def ready_at(place):
    """The pose a program goes to before it runs the place's joint: at the lower end."""
    return at(place, place.lo)


__all__ = ["HOME", "PLACES", "FIRST", "Place", "at", "go_to", "ramp", "ramp_points", "there_and_back", "jump", "step", "watched", "series", "latched",
           "moving", "followed", "rows", "tables", "HEADER", "ready_at", "TICK_S", "PER_RAD"]
