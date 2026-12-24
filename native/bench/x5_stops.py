# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X5: how a running joint stops, from 1, 2 and 3 rad/s (spec B, B17; appendix proofs §2.1; owner MD7).

On an image without the tracker the arm is stopped the way the BOOT key and the screen's stop do it (HOLD_COMMANDED: the last goal
stays, the servo stops there) out of a straight path. On an image with it the stream of rows simply ends while the heartbeats
go on, and the board brakes in place. One table shows both, so run it on both images.

Bars: the joint is at rest at most 1.3 times as far on as the research's servo (``lib/stops.py``), and does not swing back by more
than 10 ticks. The tracker's stream cannot run a joint faster than its own limit, so 3 (or 2) rad/s becomes that limit there and
the record says so.

    python native/bench/x5_stops.py --bench --port COM5 --arm-serial V1-0001     (the image X1 chose, then bench-254t)
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import x1_planner as x1  # noqa: E402
from lib import hat_arm, hat_link, moves, stops  # noqa: E402
from lib.hat_arm import G, STATE_NAME, BenchStop, spec  # noqa: E402

GATE = "X5"
SPEEDS = (1.0, 2.0, 3.0)
BAR_SWING_TICKS = 10
AFTER_S = 1.6
CASES = tuple(f"{p.name}:{v:.0f}" for p in moves.FIRST for v in SPEEDS)
PLACES = {p.name: p for p in moves.FIRST}


def run_up(speed):
    """How long a joint runs before it is stopped (s): today's register needs v / 5000 ticks/s² to get there."""
    return speed * moves.PER_RAD / spec.A_STOP_TICKS_S2 + 0.25


def judge(states, joint, stop, right_goals, servos, speed_ticks_s):
    """``states[stop]`` is the first cycle whose goal no longer runs; ``right_goals``: what a right board writes, one a state."""
    went, back, _rest = stops.after_stop(states, joint, stop)
    k = max(0, stop - 8)
    speed = abs(states[stop]["pos"][joint] - states[k]["pos"][joint]) / ((stop - k) * moves.TICK_S)
    out = {"went_on_ticks": went, "went_on_mrad": round(went * spec.RAD_PER_TICK * 1000), "swung_back_ticks": back,
           "speed_at_the_stop_ticks_s": round(speed), "asked_ticks_s": round(speed_ticks_s)}
    failures = []
    if servos.known:
        bound = servos.travel(joint, [g[joint] for g in right_goals], stop)
        out["research_ticks"] = round(bound)
        failures += stops.judge_distance(joint, went, bound)
    if back > BAR_SWING_TICKS:
        failures.append(f"joint {joint + 1} swung back by {back} ticks, {BAR_SWING_TICKS} is the most")
    return out, failures


def held_stop(arm, place, speed):
    """Out of a path, by STOP hold-commanded. (states, the first cycle that holds, the goals a right board writes)."""
    joint, seconds = place.joint, run_up(speed)
    end = place.lo + speed * (seconds + 0.4)
    points = moves.ramp_points(arm, place, min(end, place.hi), speed)
    mark = arm.start(points)
    arm.run(min(seconds, points[-1][1] - 0.05))
    arm.must("STOP", kind=G.STOP_KIND_HOLD_COMMANDED, reserved=0)
    arm.run(AFTER_S)
    states = moves.watched(arm, mark)
    begin = next((i for i, f in enumerate(states) if STATE_NAME.get(f["kernel_state"]) == "moving"), None)
    if begin is None:
        raise BenchStop("the board did not start the path")
    states = states[begin:]
    stop = next((i for i, f in enumerate(states) if STATE_NAME.get(f["kernel_state"]) == "hold"), None)
    if stop is None or stop < 10:
        raise BenchStop("the board did not stop the path")
    from b4_link_loss import path_goal, ticks_of  # noqa: PLC0415
    waypoints, base = ticks_of(points), states[0]["board_us"]
    right = [path_goal(waypoints, f["board_us"] - base) for f in states[:stop]]
    return states, stop, right + [right[-1]] * (len(states) - stop), joint


def stale_stream(arm, place, speed):
    """Out of a relay's stream, by its silence: the board brakes 30 ms later."""
    joint, seconds = place.joint, run_up(speed)
    held = arm.state()["goal"]
    arm.must("MODE", mode=G.MODE_TELEOP, reserved=0)
    mark, first = arm.mark(), len(arm.sent)
    end = min(place.lo + speed * seconds, place.hi)
    arm.rows = stops.ramp_rows(place, place.lo, end, speed, arm.clock.now() + 0.02, True, True)
    arm.run(arm.rows[-1][0] - arm.clock.now() + 0.8)       # before the stream's own watchdog, 1.0 s
    states = moves.watched(arm, mark)
    arm.must("MODE", mode=G.MODE_HOLD, reserved=0)
    arm.run(AFTER_S - 0.8)
    sent = [(arm.board_time(at), row) for at, row in arm.sent[first:]]
    right = stops.reference_goals(G.MODE_TELEOP, held, sent, [f["board_us"] for f in states], True)
    last_row = sent[-1][0] + spec.H_TELE_US
    stop = next(i for i, f in enumerate(states) if f["board_us"] > last_row)
    return states, stop, right, joint


def run(arm, args, started_at, ask=input, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    hat_arm.need_image(arm)
    register, tracker = hat_arm.acceleration_of(ack), hat_arm.tracker_of(ack)
    verdict = x1.judge_records(args)
    servos = stops.Servos(verdict, register)
    if not servos.known:
        arm.say("X1 has no answer for this arm yet: the distances are recorded, not judged")
    arm.compare_clocks()
    ask = arm.asks(ask)
    ask(hat_arm.READY_QUESTION)
    arm.ready()

    def one(case):
        name, asked = case.split(":")
        place, asked = PLACES[name], float(asked)
        speed = min(asked, 0.98 * spec.SETPOINT_V_TICKS_S[place.joint] * spec.RAD_PER_TICK) if tracker else asked
        moves.go_to(arm, moves.ready_at(place), 1.5)
        states, stop, right, joint = (stale_stream if tracker else held_stop)(arm, place, speed)
        numbers, failures = judge(states, joint, stop, right, servos, speed * moves.PER_RAD)
        numbers["speed_rad_s"] = round(speed, 2)
        failures += moves.followed(states[:stop], joint, speed * moves.PER_RAD, register)
        return numbers, failures, moves.rows(case, states, arm)

    def between():
        arm.clear_latches()

    def judged(summary, every_case):
        word = hat_arm.verdict_of(summary, every_case)
        return "no_bar" if word == "pass" and not servos.known else word

    word, summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, one=one, between=between, judge=judged,
        tables=moves.tables,
        parameters=dict(parameters(args), acceleration=register, tracker=tracker, planner=verdict["planner"], stop="the tracker's brake"
                        if tracker else "hold commanded"),
        bar={"distance_times_the_research": stops.FACTOR, "swing_back_ticks": BAR_SWING_TICKS})
    for line in table(args, summary, tracker):
        arm.say(line)
    arm.finish_session(ask)
    return word


def table(args, _summary, _tracker):
    """Both ways of stopping side by side, from this arm's newest records."""
    from lib import records  # noqa: PLC0415
    docs = records.of(records.load(args.records_dir), GATE, args.arm_serial)
    held = records.cases([d for d in docs if not d["parameters"]["tracker"]])
    brake = records.cases([d for d in docs if d["parameters"]["tracker"]])
    lines = ["  joint:rad/s   hold (mrad)   tracker's brake (mrad)"]
    for case in CASES:
        cells = [str(found[case][0].get("went_on_mrad", "-")) if case in found else "-" for found in (held, brake)]
        lines.append(f"  {case:<13} {cells[0]:>11}   {cells[1]:>22}")
    return lines


def parameters(args):
    return {"cases": list(args.cases), "speeds_rad_s": list(SPEEDS)}


def main(argv=None, opener=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--cases", type=lambda s: s.split(","), default=list(CASES),
                    help=f"only these (no verdict „pass“ then): {', '.join(CASES)}")
    args = ap.parse_args(argv)
    if not set(args.cases) <= set(CASES):
        ap.error(f"cases are {', '.join(CASES)}")
    return hat_arm.main(run, args, GATE, __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
