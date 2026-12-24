# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How far a joint may go on after its goal stopped, and how it comes to rest (spec B, B17: X5, X6).

A stop needs v² / 2A + v · tau: what the servo's planner brakes with, and what its loop trails by; and where gravity pulls a joint less, or the
other way, at its rest than where it was stopped, it goes on for that too. Healthy servos differ in all of it, so the
distance the research computed for one of them is no bar for another. **The bar is this arm's own servo**: 1.3 times what a servo with the
planner X1 found and the loop X2 measured does (``servo_model``) on the goals this program asked for, never on the goals the board
reports, which would let a board that runs on set its own bound. It finds a board or a servo that stops worse than this arm can. A joint
whose loop X2 could not explain is recorded and not judged.

How far the claw may run on in centimetres is another question, and the owner's (``x5_stops.STOP_MOST_CM``). For it the research's servos
are computed beside the measured ones: the one the distances of the smooth-motion work rest on, and the slowest that is sound.
"""

from __future__ import annotations

import math

from . import hat_bars, servo_model
from .hat_arm import N, spec, convert

FACTOR = 1.3
FLOOR_TICKS = 4                  # what two readings of a servo in its dead zone may differ by: no bar is taken finer
REST_CYCLES = 20
SOUND = [servo_model.NOMINAL, servo_model.HEAVY, servo_model.SO100, servo_model.SO100_HEAVY]
TODAY = 100.0 * spec.ACCELERATION_MOVING      # ticks/s²: what the servos of today's product are told


class Servos:
    """This arm's servos: ``planner`` ("vc" or "none"), ``acceleration(joint)`` (ticks/s² at the image's register), ``own``: {joint "1" to "6": its
    fit by X2 (the loop, and its share of the design's sag)}, without the joints whose loop X2 could not explain; ``bars``: what this arm may
    hang and trail by."""

    def __init__(self, verdict, register, own, bars=hat_bars.AS_DRAWN):
        """``verdict``: X1's (``x1_planner.judge``); ``register``: the image's Acceleration."""
        self.planner = verdict["planner"]
        self.own, self.bars = own, bars
        most = verdict.get("maximum_acceleration_register") or 254
        capped = verdict.get("bounded_by_register") == 85
        self.register = min(register or most, most) if capped else register or most
        self.units = verdict.get("units_ticks_s2", {})
        self.untold = {joint for joint, j in verdict.get("joints", {}).items() if j["says"] == "can not tell"}

    def acceleration(self, joint):
        return self.units.get(str(joint + 1), 100.0) * self.register

    @property
    def known(self):
        return self.planner in ("vc", "none")

    def knows(self, joint):
        return self.known and str(joint + 1) in self.own and str(joint + 1) not in self.untold

    def needs(self, joint, goals, stop, poses):
        """The ticks this arm's own servo goes on for, from where the joint was when the goal of cycle ``stop`` was written to its rest;
        ``poses``: how the arm stood in each cycle (six ticks), which is what gravity goes by."""
        fit = self.own[str(joint + 1)]
        pull = [-fit["sag_share"] * hat_bars.sag_signed(pose)[joint] for pose in poses] if fit["sag_share"] else [0.0] * len(poses)
        return servo_model.travel_after(goals, goals[0] + pull[0], stop, self.acceleration(joint), self.planner, fit["loop"], pull)[0]


def computed(goals, stop, acceleration, planner):
    """(the research's servo, the slowest that is sound): how far each goes on, in ticks."""
    ways = [servo_model.travel_after(goals, goals[0], stop, acceleration, planner, loop)[0] for loop in SOUND]
    return ways[0], max(ways)


def after_stop(states, joint, stop):
    """What a joint did from ``states[stop]`` on: (ticks to its rest, how far it swung back, where it rests)."""
    way = [f["pos"][joint] for f in states[stop:]]
    rest = sorted(way[-REST_CYCLES:])[REST_CYCLES // 2]
    side = 1 if rest >= way[0] else -1
    return abs(rest - way[0]), max(0, max((x - rest) * side for x in way)), rest


def goals_beside(states, joint, goals, jitter_us):
    """[a failure when the board wrote other goals than its own rule gives for the rows it got (``goals``, one a state)]. A row may
    have come a cycle earlier or later than the two clocks say. What a slow servo makes of a right goal is a question about a bar;
    a wrong goal is the board's fault, whatever the servo makes of it."""
    wide = 1 + math.ceil(jitter_us / 10_000)
    worst = 0
    for k, f in enumerate(states):
        near = goals[max(0, k - wide):k + wide + 1]
        worst = max(worst, min(near) - f["goal"][joint], f["goal"][joint] - max(near))
    return [f"joint {joint + 1}: the board wrote goals up to {worst:.0f} ticks beside those its own rule gives"] if worst > FLOOR_TICKS else []


def judge(states, joint, stop, goals, servos, swing_bar):
    """``({numbers}, [failures])``; ``goals``: what a right board writes for this joint, one a state. The distance of a joint whose servo is
    not known is not judged."""
    went, back, _rest = after_stop(states, joint, stop)
    out = {"went_on_ticks": went, "swung_back_ticks": back, "own_servo_ticks": None}
    failures = []
    if servos.knows(joint):
        way = servos.needs(joint, goals, stop, [f["pos"] for f in states])
        out["own_servo_ticks"] = round(way)
        if went > max(FACTOR * way, way + FLOOR_TICKS):
            failures.append(f"joint {joint + 1} went on for {went} ticks ({went * 360 / 4096:.1f} degrees), {FACTOR * way:.0f} is {FACTOR} times what this "
                            "arm's own servo needs")
    if back > swing_bar:
        failures.append(f"joint {joint + 1} swung back by {back} ticks, {swing_bar} is the most")
    return out, failures


def reference_goals(mode, held, sent, times_us, tracker):
    """The goals a right board writes at ``times_us`` (board µs) for the rows ``sent`` [(their arrival there, the SETPOINT's fields)]:
    the generator's Python reference (``edubotics_boardproto.reference``), the tracker with it."""
    from edubotics_boardproto.reference import generator as reference  # noqa: PLC0415
    g = reference.Generator(tracker=tracker)
    g.enter(mode, held)
    out, k = [], 0
    for t in times_us:
        while k < len(sent) and sent[k][0] <= t:
            row = sent[k][1]
            g.offer(row["tick"], row["v_ff"], row["span_us"], int(sent[k][0]))
            k += 1
        out.append(g.cycle(int(t)))
    return out


def ramp_rows(place, begin_rad, end_rad, speed, begin_s, teleop, tracker):
    """A stream that runs one joint at ``speed`` rad/s, as the relay sends it (``teleop``: 100 bare rows a second, with the
    slope when the board has the tracker) or as the engine does (30 rows a second with their successor's slope); the last row lies
    where the goal still runs: [(due s, SETPOINT fields)]."""
    from . import moves  # noqa: PLC0415
    fps = 100 if teleop else 30
    side = 1 if end_rad > begin_rad else -1
    n = int(abs(end_rad - begin_rad) / speed * fps)
    rows = []
    for i in range(n + 1):
        here = moves.at(place, begin_rad + side * speed * i / fps)
        after = moves.at(place, begin_rad + side * speed * (i + 1) / fps)
        slope = [(b - a) * fps for a, b in zip(here, after)]
        if teleop:
            per_s = [round(v * spec.JOINT_SIGNS[j] / spec.RAD_PER_TICK) if tracker else 0 for j, v in enumerate(slope)]
            fields = {"tick": convert.command_ticks(here), "v_ff": per_s, "span_us": 0}
        else:
            f = convert.setpoint_frame(here, slope, 1.0 / fps)
            fields = {"tick": f.tick, "v_ff": f.v_ff, "span_us": f.span_us}
        rows.append((begin_s + i / fps, dict(fields, seq=i)))
    return rows


__all__ = ["FACTOR", "N", "Servos", "after_stop", "computed", "goals_beside", "judge", "reference_goals", "ramp_rows"]
