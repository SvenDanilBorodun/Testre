# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X5: how a running joint stops, from 1, 2 and 3 rad/s (spec B, B17; appendix proofs §2.1; owner MD7).

On an image without the tracker the arm is stopped the way the BOOT key and the screen's stop do it (HOLD_COMMANDED: the last goal
stays, the servo stops there) out of a straight path. On an image with it the stream of rows simply ends while the heartbeats
go on, and the board brakes in place. One table shows both, so run it on both images.

Bars: the joint is at rest at most 1.3 times as far on as this arm's own servo needs (X1's planner, X2's loop: ``lib/stops.py``), and does
not swing back by more than 10 ticks. How many centimetres the claw may run on is the owner's to decide, with these numbers in hand
(``STOP_MOST_CM``): until then they are said and not judged, and the run is no pass. The tracker's stream cannot run a joint faster than
its own limit, so 3 (or 2) rad/s becomes that limit there and the record says so.

    python native/bench/x5_stops.py --bench --port COM5 --arm-serial V1-0001     (the image X1 chose, then bench-254t)
"""

from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import x2_inner_loop as x2  # noqa: E402
from lib import announce, hat_arm, hat_link, keyboard, moves, stops  # noqa: E402
from lib.hat_arm import G, N, STATE_NAME, BenchStop, spec  # noqa: E402

GATE = "X5"
SPEEDS = (1.0, 2.0, 3.0)
BAR_SWING_TICKS = 10
# How far the claw may run on after a stop from full speed, in cm. None: not decided. The owner sets it with the numbers of this program
# in hand; his number gets a decision of its own. As long as it is None it stands in unmeasured.json, and no release may be signed.
DECISION = "D-20261224-stop-distance-after-the-bench"
STOP_MOST_CM = None
AFTER_S = 1.6
CASES = tuple(f"{p.name}:{v:.0f}" for p in moves.FIRST for v in SPEEDS)
# Joint 2 is stopped early: farther forward the arm's links come close to each other, and it runs on after the stop (test_native_bench_moves.py).
PLACES = {p.name: p._replace(hi=1.85) if p.name == "2" else p for p in moves.FIRST}
CATCHES_UP = 1.2                 # it starts behind its goal and runs faster than it for a moment
RUNS_ON_S = 0.12                 # how much longer than its goal a stopped joint may run, for what is said before


def run_up(speed):
    """How long a joint runs before it is stopped (s): today's register needs v / 5000 ticks/s² to get there."""
    return speed * moves.PER_RAD / spec.A_STOP_TICKS_S2 + 0.25


def claw_from_axis(pose, joint):
    """How far the claw's tip is from the axis of ``joint`` (cm); None for the claw's own, which turns a blade."""
    if joint > 4:
        return None
    from lib import driver_ast  # noqa: PLC0415
    fg = driver_ast.load_geometry()
    rotation, origin = fg.link_frames(list(pose[:5]))[joint + 1]
    axis = [sum(rotation[i][k] * fg.V1.axes[joint][k] for k in range(3)) for i in range(3)]
    tip = [t - o for t, o in zip(announce.fingertip(pose), origin)]
    along = sum(t * u for t, u in zip(tip, axis))
    return 100 * math.sqrt(max(0.0, sum(t * t for t in tip) - along ** 2))


def centimetres(ticks, reach_cm):
    return None if reach_cm is None else round(ticks * spec.RAD_PER_TICK * reach_cm, 1)


def judge(states, joint, stop, right_goals, servos, speed_ticks_s):
    """``states[stop]`` is the first cycle whose goal no longer runs; ``right_goals``: what a right board writes, one a state."""
    goals = [g[joint] for g in right_goals]
    numbers, failures = stops.judge(states, joint, stop, goals, servos, BAR_SWING_TICKS)
    k = max(0, stop - 8)
    speed = abs(states[stop]["pos"][joint] - states[k]["pos"][joint]) / ((stop - k) * moves.TICK_S)
    reach = claw_from_axis(hat_arm.rad_of(states[stop]["pos"]), joint)
    planner = servos.planner if servos.known else "vc"
    here, today = (stops.computed(goals, stop, a, planner) for a in (servos.acceleration(joint), stops.TODAY))
    went = numbers["went_on_ticks"]
    numbers.update(went_on_degrees=round(went * 360 / 4096, 1), claw_from_the_axis_cm=None if reach is None else round(reach, 1),
                   claw_ran_on_cm=centimetres(went, reach), computed_cm=[centimetres(w, reach) for w in here],
                   computed_today_cm=[centimetres(w, reach) for w in today], speed_at_the_stop_ticks_s=round(speed), asked_ticks_s=round(speed_ticks_s))
    if STOP_MOST_CM is not None and reach is not None and numbers["claw_ran_on_cm"] > STOP_MOST_CM:
        failures.append(f"joint {joint + 1}: the claw ran on for {numbers['claw_ran_on_cm']} cm, {STOP_MOST_CM} is the most ({DECISION})")
    return numbers, failures


def his_to_decide(cases):
    """What the operator reads at the end, in his words, of the fastest stop of every joint: the farthest first."""
    fastest = {}
    for case, n in sorted(cases.items(), key=lambda one: float(one[0].split(":")[1])):       # whatever order they were run in
        if n.get("claw_ran_on_cm") is not None:
            fastest[case.split(":")[0]] = (n["claw_ran_on_cm"], case, n)
    if not fastest:
        return []
    out = ["", "HOW FAR DID THE CLAW RUN ON AFTER A STOP AT FULL SPEED?"]
    for cm, case, n in sorted(fastest.values(), key=lambda row: -row[0]):
        if n["claw_from_the_axis_cm"] < 1:
            out.append(f"  joint {case.split(':')[0]} only turns the claw on the spot ({n['went_on_degrees']:.0f} degrees on).")
            continue
        near, far = n["computed_cm"]
        out.append(f"  joint {case.split(':')[0]}, stopped from {n['speed_rad_s']:g} rad/s: the claw ran on for {cm:.0f} cm ({n['went_on_degrees']:.0f} degrees; it was "
                   f"{n['claw_from_the_axis_cm']:.0f} cm from the joint's axis). Computed before: about {near:.0f} cm, up to {far:.0f} for a slow but sound servo; with "
                   f"today's setting {n['computed_today_cm'][0]:.0f} to {n['computed_today_cm'][1]:.0f}.")
    out.append("  (The numbers you know, 7 cm, up to 17, and 23 to 32 with today's setting, were for a claw 34 cm from the axis; farther out they grow with it.)")
    if STOP_MOST_CM is None:
        out += [f"The farthest is {max(row[0] for row in fastest.values()):.0f} cm. IS THAT ALL RIGHT? This program calls it neither good nor bad: it is yours to decide "
                f"({DECISION}).", "Tell the build session how many centimetres are all right, in every one of these places, like „… cm are all right“, with this record. Until then the new "
                "app cannot be released."]
    return out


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


def moves_of(case):
    """(what moves in a case, its paths). It may run on for a while after the stop, past the place's end too: the tracker brakes for a tenth
    of a second more, and a weak motor swings past that."""
    name, asked = case.split(":")
    place, speed = PLACES[name], float(asked)
    end = min(min(place.lo + speed * (run_up(speed) + 0.4), place.hi) + speed * RUNS_ON_S, spec.JOINT_LIMITS_RAD[place.joint][1])
    return f"joint {place.joint + 1} runs at {asked} rad/s and is stopped", moves.there_and_back(place, end, CATCHES_UP * speed)[:1]


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("One joint after the other runs at 1, 2 and 3 rad/s and is stopped out of it.", "x5", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    hat_arm.need_image(arm)
    register, tracker = hat_arm.acceleration_of(ack), hat_arm.tracker_of(ack)
    servos, verdict = x2.servos_of(args, register)
    say_unknown(arm, servos)
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))

    def one(case):
        arm.need_steady_link()
        name, asked = case.split(":")
        place, asked = PLACES[name], float(asked)
        speed = min(asked, 0.98 * spec.SETPOINT_V_TICKS_S[place.joint] * spec.RAD_PER_TICK) if tracker else asked
        moves.go_to(arm, moves.ready_at(place), 1.5)
        states, stop, right, joint = (stale_stream if tracker else held_stop)(arm, place, speed)
        numbers, failures = judge(states, joint, stop, right, servos, speed * moves.PER_RAD)
        numbers["speed_rad_s"] = round(speed, 2)
        failures += stops.goals_beside(states, joint, [g[joint] for g in right], arm.jitter_us)
        failures += moves.followed(states[:stop], joint, speed * moves.PER_RAD, register, arm.bars)
        return numbers, failures, moves.rows(case, states, arm)

    def between():
        arm.clear_latches()
        arm.compare_clocks()

    def finish(summary, _rows):
        if STOP_MOST_CM is None:
            summary["not_run"]["the most centimetres"] = f"measured; the owner decides ({DECISION})"
        summary["not_run"].update(not_judged(servos, [PLACES[c.split(":")[0]].joint for c in summary["cases"]]))

    word, summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, tells=tells, one=one, between=between, finish=finish, tables=moves.tables,
        parameters=dict(parameters(args), acceleration=register, tracker=tracker, planner=verdict["planner"], stop="the tracker's brake"
                        if tracker else "hold commanded"),
        bar={"distance_times_the_own_servo": stops.FACTOR, "swing_back_ticks": BAR_SWING_TICKS, "claw_ran_on_cm": STOP_MOST_CM})
    for line in table(args) + his_to_decide(summary["cases"]):
        arm.say(line)
    arm.finish_session(ask)
    return word


def say_unknown(arm, servos):
    if not servos.known:
        arm.say("X1 has no answer for this arm yet: how far a joint goes on is recorded, not judged")
    else:
        for joint in range(N):
            if not servos.knows(joint):
                arm.say(f"X1 or X2 has no answer for joint {joint + 1}: how far it goes on is recorded, not judged")


def not_judged(servos, joints):
    """{what was not judged: why}, for the record's ``not_run``: no pass without it."""
    return {f"joint {j + 1}'s distance": "recorded, not judged: " + ("X1 or X2 has no answer for this joint" if servos.known else "X1 has no answer")
            for j in sorted(set(joints)) if not servos.knows(j)}


def table(args):
    """Both ways of stopping side by side, from this arm's newest records."""
    from lib import records  # noqa: PLC0415
    docs = records.of(records.load(args.records_dir), GATE, args.arm_serial)
    held = records.cases([d for d in docs if not d["parameters"]["tracker"]])
    brake = records.cases([d for d in docs if d["parameters"]["tracker"]])
    lines = ["  joint:rad/s   ran on after hold (degrees)   after the tracker's brake"]
    for case in CASES:
        cells = [str(found[case][0].get("went_on_degrees", "-")) if case in found else "-" for found in (held, brake)]
        lines.append(f"  {case:<13} {cells[0]:>27}   {cells[1]:>25}")
    return lines


def parameters(args):
    return {"cases": list(args.cases), "speeds_rad_s": list(SPEEDS)}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--cases", type=lambda s: s.split(","), default=list(CASES),
                    help=f"only these (no verdict „pass“ then): {', '.join(CASES)}")
    args = ap.parse_args(argv)
    if not set(args.cases) <= set(CASES):
        ap.error(f"cases are {', '.join(CASES)}")
    return args


def main(argv=None, opener=None):
    return hat_arm.main(run, args := parse_args(argv), GATE, __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
