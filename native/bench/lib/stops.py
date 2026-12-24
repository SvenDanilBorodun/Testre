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

**A bar can be missed by a sound arm.** The research's own servos do not all keep to it: its heavy joint swings back by 80 ticks
from 3 rad/s when the servo plans nothing, and the SO-100 it was fitted to answers half as fast as the servo its distances were
computed with; a jump of one radian carries the heavy joint 169 ticks past its goal at Acceleration 254. So what lies beyond a bar and
near what the slowest of the research's servos does, or this arm's own servo as X2 measured it (1.3 times its distance, twice its
swing: a swing is what is left of two large numbers), is written down as „beyond the bar“ — a question about the bar, and the
run is no pass —, and only what none of them would do is a failure.
"""

from __future__ import annotations

import math

from . import servo_model
from .hat_arm import N, spec, convert

FACTOR = 1.3
SWING_FACTOR = 2.0               # for „beyond the bar" alone
HEAVY_JOINTS = (1, 2)            # 0-based: the shoulder and the elbow
FLOOR_TICKS = 4                  # what two readings of a servo in its dead zone may differ by: no bar is taken finer
REST_CYCLES = 20
SOUND = [servo_model.NOMINAL, servo_model.HEAVY, servo_model.SO100, servo_model.SO100_HEAVY]


class Servos:
    """The servo a joint is compared with: ``planner`` ("vc" or "none"), ``acceleration`` ticks/s²."""

    def __init__(self, verdict, register, own):
        """``verdict``: X1's (``x1_planner.judge``); ``register``: the image's Acceleration; ``own``: {joint "1" to "6": this arm's
        loop by X2}."""
        self.planner = verdict["planner"]
        self.own = own
        most = verdict.get("maximum_acceleration_register") or 254
        capped = verdict.get("bounded_by_register") == 85
        self.acceleration = 100.0 * (min(register or most, most) if capped else (register or most))

    @property
    def known(self):
        return self.planner in ("vc", "none")

    def _worst(self, loops, goals, stop):
        found = [servo_model.travel_after(goals, goals[0], stop, self.acceleration, self.planner, loop) for loop in loops]
        return max(way for way, _back in found), max(back for _way, back in found)

    def bar(self, joint, goals, stop):
        """(ticks from where the joint was when the goals of cycle ``stop`` were written to its rest, how far it swings back) of the
        research's servo."""
        return self._worst([servo_model.NOMINAL] + ([servo_model.HEAVY] if joint in HEAVY_JOINTS else []), goals, stop)

    def sound(self, joint):
        return SOUND + [self.own[str(joint + 1)]]

    def slowest(self, joint, goals, stop):
        """The same of the slowest servo that is sound."""
        return self._worst(self.sound(joint), goals, stop)

    def past(self, joint, goals, targets, side):
        """How far the worst sound servo passes ``targets`` when it is given ``goals`` (ticks)."""
        loops = self.sound(joint)
        path = servo_model.run([[g] * len(loops) for g in goals], goals[0], loops, self.acceleration, self.planner)
        return max(0.0, float(max((path[k] - targets[k] - (path[-1] - targets[-1])).max() if side > 0 else
                                  (targets[k] - path[k] - (targets[-1] - path[-1])).max() for k in range(len(goals)))))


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
    """``({numbers}, [failures], [what lies beyond a bar as a sound servo's may])``; ``goals``: what a right board writes for this
    joint, one a state. Without X1's answer the distance is not judged."""
    went, back, _rest = after_stop(states, joint, stop)
    out = {"went_on_ticks": went, "swung_back_ticks": back}
    failures, beyond = [], []
    slow_way = slow_back = 0.0
    if servos.known:
        way, _ = servos.bar(joint, goals, stop)
        slow_way, slow_back = servos.slowest(joint, goals, stop)
        out["research_ticks"] = round(way)
        if went > max(FACTOR * way, way + FLOOR_TICKS):
            sentence = (f"joint {joint + 1} went on for {went} ticks ({went * 360 / 4096:.1f} degrees), {FACTOR * way:.0f} is 1.3 times the "
                        "research's servo")
            (beyond if went <= FACTOR * slow_way + FLOOR_TICKS else failures).append(sentence)
    if back > swing_bar:
        sentence = f"joint {joint + 1} swung back by {back} ticks, {swing_bar} is the most"
        (beyond if back <= SWING_FACTOR * slow_back + FLOOR_TICKS else failures).append(sentence)
    return out, failures, beyond


def note_beyond(summary, beyond):
    """The sentences beyond a bar into the summary, and why the run is no pass."""
    summary["beyond_the_bar"] = beyond
    if beyond:
        summary["not_run"]["a bar to decide"] = f"{len(beyond)} time(s) beyond a bar, as a slow but sound servo may: the owner decides"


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


__all__ = ["FACTOR", "N", "Servos", "after_stop", "goals_beside", "judge", "note_beyond", "reference_goals", "ramp_rows"]
