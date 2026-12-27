# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X10: the smallest goal step that moves a joint, and what it rests beside its goal (spec B, B17; appendix proofs §2.1).

Each joint, from below and from above: it comes to a goal over 40 ticks, rests, and its goal then moves on by 1, 2, 3, 4 or 5
ticks, or back by as many (one tick, 0.09 degrees, is the smallest goal there is; the half tick of the research does not exist).
Then a slow ramp of 0.2 rad/s both ways. Positions are means of twenty readings, so a flicker of the encoder is not a move.

What comes out, per joint: the smallest step onward and the smallest step back after which every larger one moves it too; how far
apart it rests at the SAME goal when it comes from below and from above (its hysteresis: twice the dead zone, and the gears);
how far from its goal it rests at most; and the slow ramp's error. (The bench's own bar for that rest is only noted here: this gate
measures it.) No bar: more than 2 ticks means the tracker's small movements
are lost in the servo, and the dead zone goes into the simulator (``feetech_sim``'s ``db``).

    python native/bench/x10_dead_zone.py --bench --port COM5 --arm-serial V1-0001     (any image)
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import x1_planner as x1  # noqa: E402
from lib import hat_arm, hat_link, keyboard, moves, records  # noqa: E402
from lib.hat_arm import convert, spec  # noqa: E402

GATE = "X10"
CASES = tuple(p.name for p in moves.FIRST)
PLACES = {p.name: p for p in moves.FIRST}
STEPS_TICKS = (1, 2, 3, 4, 5)
COME_TICKS = 40
AFTER_A_STEP_S = 0.45
READINGS = 20
MOVED_TICKS = 0.5
SLOW_RAD_S, SLOW_RAD = 0.2, 0.3
MORE_THAN = 2                        # ticks: beyond it the tracker's small signals are lost


def rest_of(arm, joint):
    """Where the joint rests: the mean of its newest readings (ticks)."""
    mark = arm.mark()
    arm.run((READINGS + 2) * moves.TICK_S)
    readings = [f["pos"][joint] for f in arm.named("STATE", mark)][-READINGS:]
    return sum(readings) / len(readings)


def to_goal(arm, joint, goal, seconds=AFTER_A_STEP_S):
    """The joint's goal is ``goal`` ticks from the next cycle on; the others keep theirs."""
    ticks = list(arm.state()["goal"])
    ticks[joint] = goal
    arm.must("TRAJ", **convert.traj_frames([(0, ticks)], 1)[0])
    arm.run(seconds)


def smallest(trials):
    """The least step from which on every trial moved (None: not even the largest did): ``trials`` [(ticks asked, moved)]."""
    best = None
    for step in sorted({k for k, _m in trials}, reverse=True):
        if not all(moved for k, moved in trials if k == step):
            break
        best = step
    return best


def judge(trials, rests, ramps):
    """One joint: ``trials`` {"onward": [(ticks, how far it moved that way)], "back": …}; ``rests`` {"below": [goal − rest, …],
    "above": …}; ``ramps`` [(side, mean of goal − position, least, most)]."""
    out = {f"smallest_step_{way}_ticks": smallest([(k, went >= MOVED_TICKS) for k, went in found]) for way, found in trials.items()}
    below, above = (sorted(rests[side])[len(rests[side]) // 2] for side in ("below", "above"))
    out["hysteresis_ticks"] = round(below - above, 1)
    out["dead_zone_ticks"] = round(abs(below - above) / 2, 1)
    out["rests_from_its_goal_ticks"] = round(max(abs(x) for side in rests.values() for x in side), 1)
    out["held_down_ticks"] = round((below + above) / 2, 1)
    out["slow_ramp_error_ticks"] = [round(mean, 1) for _side, mean, _lo, _hi in ramps]
    out["slow_ramp_unevenness_ticks"] = max(hi - lo for _side, _mean, lo, hi in ramps)
    steps = [out["smallest_step_onward_ticks"], out["smallest_step_back_ticks"]]
    out["small_signals_lost"] = any(s is None or s > MORE_THAN for s in steps)
    return out


def one_joint(arm, place):
    joint = place.joint
    middle = place.pose[joint]
    moves.go_to(arm, moves.at(place, middle), 1.5)
    goal = convert.waypoint_ticks(moves.at(place, middle))[joint]
    trials, rests, rows = {"onward": [], "back": []}, {"below": [], "above": []}, []
    for from_side, side in (("below", 1), ("above", -1)):
        for step in STEPS_TICKS:
            for way, sign in (("onward", side), ("back", -side)):
                to_goal(arm, joint, goal - side * COME_TICKS)
                to_goal(arm, joint, goal)
                before = rest_of(arm, joint)
                to_goal(arm, joint, goal + sign * step)
                after = rest_of(arm, joint)
                rests[from_side].append(goal - before)
                trials[way].append((step, (after - before) * sign))
                rows.append([place.name, from_side, way, step, goal, round(before, 2), round(after, 2)])
    ramps = []
    here = moves.at(place, middle)
    moves.go_to(arm, here, 0.5)
    motion = []
    for end in (middle + SLOW_RAD, middle):
        states = moves.moving(moves.ramp(arm, place, min(end, place.hi), SLOW_RAD_S))
        errors = [f["goal"][joint] - f["pos"][joint] for f in states[len(states) // 3:]]
        ramps.append((1 if end > middle else -1, sum(errors) / len(errors), min(errors), max(errors)))
        motion += moves.rows(f"slow:{place.name}", states, arm)
    return judge(trials, rests, ramps), rows, motion


def moves_of(case):
    """(what moves in a case, its paths)."""
    place = PLACES[case]
    middle = place.pose[place.joint]
    a, b = moves.at(place, middle), moves.at(place, min(middle + SLOW_RAD, place.hi))
    return f"joint {place.joint + 1} moves by a few ticks, then slowly by {SLOW_RAD:g} rad and back", [[(a, 0.0), (b, SLOW_RAD / SLOW_RAD_S)]]


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("One joint after the other moves by steps you hardly see. Between two joints the arm goes back to HOME.", "x10", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    dump = records.newest(records.load(args.records_dir), "B9", args.arm_serial, servos="arm")
    if dump is None:
        raise hat_arm.BenchStop(f"no register dump of {args.arm_serial} yet: run b9_register_dump.py --servos arm first")
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    motion = {}

    def one(case):
        numbers, rows, motion[case] = one_joint(arm, PLACES[case])
        failures = [] if numbers["smallest_step_onward_ticks"] is not None else \
            [f"joint {case}: not even a step of {STEPS_TICKS[-1]} ticks moves it onward"]
        return numbers, failures, rows

    def between():
        arm.clear_latches()
        arm.glide_home()

    word, _summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, tells=tells, one=one, between=between, measures=True,
        judge=lambda summary, every: "no_bar" if hat_arm.verdict_of(summary, every) == "pass" else hat_arm.verdict_of(summary, every),
        tables=lambda rows: {"steps": (["joint", "came_from", "way", "step_ticks", "goal_tick", "rest_before_tick", "rest_after_tick"],
                                       rows), **moves.tables([row for ramps in motion.values() for row in ramps])},
        parameters=dict(parameters(args), acceleration=hat_arm.acceleration_of(ack), registers_from=dump["record_id"],
                        registers={sid: {k: v for k, v in s.items() if k in x1.REGISTERS} for sid, s in dump["summary"]["servos"].items()}),
        bar={})
    arm.finish_session(ask)
    return word


def parameters(args):
    return {"cases": list(args.cases), "steps_ticks": list(STEPS_TICKS), "slow_rad_s": SLOW_RAD_S, "rad_per_tick": spec.RAD_PER_TICK}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--cases", type=lambda s: s.split(","), default=list(CASES), help=f"only these joints: {', '.join(CASES)}")
    args = ap.parse_args(argv)
    if not set(args.cases) <= set(CASES):
        ap.error(f"cases are {', '.join(CASES)}")
    return args


def main(argv=None, opener=None):
    return hat_arm.main(run, args := parse_args(argv), GATE, __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
