# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How far a joint may go on after its goal stopped, and how it comes to rest (spec B, B17: X5, X6).

The bars say „1.3 times the research's“. The research's distances belong to its own motions, so the bound here is 1.3 times what
its servo does (``servo_model``, held to the research's table by ``test_native_bench_servo_model.py``) on the goals this program asked
for: never on the goals the board reports, which would let a board that runs on set its own bound. Joints 2 and 3 have two
servos in the research, the nominal and the heavy one; for them the longer distance counts. Which planner, and which
acceleration, is what X1 found on this arm.
"""

from __future__ import annotations

from . import servo_model
from .hat_arm import N, spec, convert

FACTOR = 1.3
HEAVY_JOINTS = (1, 2)            # 0-based: the shoulder and the elbow
FLOOR_TICKS = 10                 # a distance this short is rounding: no factor is taken of it
REST_CYCLES = 20


class Servos:
    """The servo a joint is compared with: ``planner`` ("vc" or "none"), ``acceleration`` ticks/s²."""

    def __init__(self, verdict, register):
        """``verdict``: X1's (``x1_planner.judge``); ``register``: the image's Acceleration."""
        self.planner = verdict["planner"]
        most = verdict.get("maximum_acceleration_register") or 254
        capped = verdict.get("bounded_by_register") == 85
        self.acceleration = 100.0 * (min(register or most, most) if capped else (register or most))

    @property
    def known(self):
        return self.planner in ("vc", "none")

    def loops(self, joint):
        return [servo_model.NOMINAL] + ([servo_model.HEAVY] if joint in HEAVY_JOINTS else [])

    def travel(self, joint, goals, stop):
        """Ticks from where the joint was when the goals of cycle ``stop`` were written to its rest."""
        return max(servo_model.travel_after(goals, goals[0], stop, self.acceleration, self.planner, loop)[0]
                   for loop in self.loops(joint))


def after_stop(states, joint, stop):
    """What a joint did from ``states[stop]`` on: (ticks to its rest, how far it swung back, where it rests)."""
    way = [f["pos"][joint] for f in states[stop:]]
    rest = sorted(way[-REST_CYCLES:])[REST_CYCLES // 2]
    side = 1 if rest >= way[0] else -1
    return abs(rest - way[0]), max(0, max((x - rest) * side for x in way)), rest


def judge_distance(joint, went, bound_ticks):
    """[] or the sentence."""
    most = max(FACTOR * bound_ticks, FLOOR_TICKS)
    return [] if went <= most else [f"joint {joint + 1} went on for {went} ticks ({went * 360 / 4096:.1f} degrees), {most:.0f} is "
                                    "1.3 times the research's servo"]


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


__all__ = ["FACTOR", "N", "Servos", "after_stop", "judge_distance", "reference_goals", "ramp_rows"]
