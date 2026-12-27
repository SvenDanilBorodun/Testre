# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X2: the servo's own position loop, joint by joint, on the assembled arm (spec B, B17; appendix proofs §2.1).

At three poses each joint swings five seconds about its place (up to about 2 rad/s, within 0.35 rad), jumps a quarter of a radian
there and back, and swings once more another way. The research's servo is fitted to the first swing and the jumps
(``lib/servo_model.py``) and judged on the second swing, which it has not seen: at most 8 ticks rms at the gain the arm ships with
(P 32, in all six servos: with another the program does not start). A miss says something about the model and not about the arm: the
joint is recorded, what X4 to X6 compare with it is not judged, and the measuring goes on. With ``--trial p16`` the servos carry
LeRobot's gain (``trial_registers.py``); that run is a comparison and has no bar. How far a joint hangs and trails is what this gate
measures, so the bench's own bars for it (``lib/hat_bars.py``) are only noted here.

The planner and its acceleration are what X1 found on this arm; without X1's answer both models are fitted and the better one is
named, and nothing is claimed about the planner. A motor limit that the motion never came near is „not identified“, not a number.
The loops are written in the simulator's own form (``feetech_sim.INNER_LOOPS``).

    python native/bench/x2_inner_loop.py --bench --port COM5 --arm-serial V1-0001        (image bench-254)
"""

from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import x1_planner as x1  # noqa: E402
from lib import announce, hat_arm, hat_bars, hat_link, keyboard, moves, records, trial  # noqa: E402
from lib.hat_arm import N, spec  # noqa: E402
from lib.hat_bars import BAR_RMS_TICKS, explained, fits_of  # noqa: E402

GATE = "X2"
SHIPPED_P = 32
SWING_S = 5.0
SWING_FPS = 30
JUMP_RAD = 0.25
# Three poses of the arm, the joints' own places in them: upright, reaching out, folded back (rad).
POSES = {
    "upright": (0.0, 1.5708, 2.0, 0.0, 0.0, 0.8),
    "reaching": (0.4, 1.7, 2.3, -0.8, 0.3, 0.6),
    "folded": (-0.4, 0.8, 1.1, 0.5, -0.3, 0.9),
}
CASES = tuple(f"{pose}:{joint + 1}" for joint in range(N) for pose in POSES)      # a joint's poses together: one fit
# (hertz, rad) of what a swing is made of; the second one is what the fit has not seen
SWINGS = {"first": ((0.4, 0.16), (1.1, 0.11), (2.4, 0.055)), "second": ((0.55, 0.15), (0.9, 0.12), (1.9, 0.07))}
PHASE = {"first": 0.0, "second": 1.3}


def swing(name, t):
    ease = min(1.0, 2.0 * t, 2.0 * (SWING_S - t))
    return max(0.0, ease) * sum(a * math.sin(2 * math.pi * f * t + PHASE[name] * k) for k, (f, a) in enumerate(SWINGS[name], 1))


def swing_points(pose, joint, name):
    points = []
    for i in range(int(SWING_S * SWING_FPS) + 1):
        q = list(pose)
        q[joint] += swing(name, i / SWING_FPS)
        points.append((q, i / SWING_FPS))
    return points


def track(states, joint):
    """(goals, positions, the design's sag there) of one joint, a cycle each, from a STATE list."""
    return [f["goal"][joint] for f in states], [f["pos"][joint] for f in states], [hat_bars.sag_signed(f["pos"])[joint] for f in states]


def fit_joint(tracks, acceleration, planners):
    """One joint's loop from ``[(what, goals, positions, sag)]``: ``servo_model.fit``'s answer with the planner that explains it best and
    the rms on the unseen swings."""
    from lib import servo_model  # noqa: PLC0415 - numpy, after the arm has been measured
    best = None
    for planner in planners:
        def parts(seen):
            return [servo_model.Part(g, p, acceleration, planner, sag) for what, g, p, sag in tracks if (what != "second") == seen]
        found = servo_model.fit(parts(True))
        found.update(planner=planner, validation_rms_ticks=round(servo_model.validate(parts(False), found), 2))
        if best is None or found["validation_rms_ticks"] < best["validation_rms_ticks"]:
            best = found
    best["lag_ms"] = round(1000.0 * servo_model.trails_s(best["loop"], best["planner"]), 1)
    return best


def planner_of(args):
    """((the planners to fit, ticks/s² of a register count), what X1 says)."""
    verdict = x1.judge_records(args)
    if verdict["planner"] == "can not tell":
        return ("vc", "none"), verdict
    return (verdict["planner"],), verdict


def loops_of(docs, arm_serial, trial=None):
    """{joint: the loop X2 found}, of the joints its model explains."""
    return {joint: fit["loop"] for joint, (fit, _id) in fits_of(docs, arm_serial, trial).items() if explained(fit)}


def cases_left(docs, arm_serial, trial=None):
    """The cases of every joint without a fit: a joint is fitted from one run, so an interrupted one is asked for whole."""
    known = fits_of(docs, arm_serial, trial)
    return [c for c in CASES if c.split(":")[1] not in known]


def servos_of(args, register):
    """What the stops and jumps of this arm are compared with (``stops.Servos``): X1's planner, and the loops X2 measured at the gain it
    ships with. (servos, X1's verdict)."""
    from lib import stops  # noqa: PLC0415 - numpy
    docs = records.load(args.records_dir)
    left = cases_left(docs, args.arm_serial)
    if left:
        raise hat_arm.BenchStop(f"X2 has not measured this arm's servos yet: run x2_inner_loop.py --cases {','.join(left)} first")
    verdict = x1.judge_records(args)
    return stops.Servos(verdict, register, {joint: fit for joint, (fit, _id) in fits_of(docs, args.arm_serial).items() if explained(fit)}), verdict


def evaluate(tracks_of, acceleration, planners, bar=BAR_RMS_TICKS):
    """``acceleration(joint)``: ticks/s² of its planner. ``{joint: the fit}``, and {what is not judged: why} for the joints the model does not explain."""
    out, not_judged = {}, {}
    for joint in range(N):
        tracks = tracks_of.get(joint, [])
        if len([1 for what, *_series in tracks if what == "second"]) < len(POSES):
            continue
        fit = out[str(joint + 1)] = fit_joint(tracks, acceleration(joint), planners)
        if bar is not None and fit["validation_rms_ticks"] > bar:
            not_judged[f"joint {joint + 1}'s loop"] = (f"recorded, not judged: the servo model misses an unseen swing by {fit['validation_rms_ticks']} ticks rms, "
                                                       f"{bar:.0f} is the most")
    return out, not_judged


def ill(loops):
    """What he reads at once of a joint no sound servo has, and not at the end of the day (``proposed_values.py`` says STOP to both)."""
    out = []
    for joint, fit in sorted(loops.items()):
        if explained(fit) and fit["lag_ms"] > 1000 * hat_bars.OWN_LAG_MOST_S:
            out.append(f"JOINT {joint} IS ILL: it trails its goal by {fit['lag_ms']:.0f} ms, a sound one by {1000 * hat_bars.OWN_LAG_MOST_S:.0f} at most: its gain, its supply "
                       "or its gears. After a stop it runs on far. Leave the stops, jumps and stalls out today (s), and tell the build session.")
        if explained(fit) and fit["sag_share"] > hat_bars.SAG_FACTOR:
            out.append(f"JOINT {joint} HANGS LOW: {fit['sag_share']} times the tower protection's own drawing, it counts on {hat_bars.SAG_FACTOR} at most: "
                       f"{hat_bars.TOWER_COUNTS_ON_LESS}.")
    return out


def moves_of(case):
    """(what moves in a case, its paths)."""
    name, number = case.split(":")
    pose, joint = list(POSES[name]), int(number) - 1
    there = [jumped(pose, joint, way) for way in (JUMP_RAD, 0.0, -JUMP_RAD, 0.0)]
    return (f"joint {number} swings and jumps by {JUMP_RAD:g} rad, the arm {name}",
            [swing_points(pose, joint, "first"), swing_points(pose, joint, "second")] + [announce.jump(a, b) for a, b in zip([pose] + there, there)])


def jumped(pose, joint, way):
    target = list(pose)
    target[joint] = min(max(pose[joint] + way, spec.JOINT_LIMITS_RAD[joint][0]), spec.JOINT_LIMITS_RAD[joint][1])
    return target


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("One joint after the other swings to and fro, the arm upright, reaching out and folded back.", "x2", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    hat_arm.need_image(arm, tracker=False)
    acceleration = hat_arm.acceleration_of(ack)
    planners, verdict = planner_of(args)
    dump = records.newest(records.load(args.records_dir), "B9", args.arm_serial, servos="arm")
    if dump is None:
        raise hat_arm.BenchStop(f"no register dump of {args.arm_serial} yet: run b9_register_dump.py --servos arm first")
    gains = {s.get("p_coefficient") for s in dump["summary"]["servos"].values()}
    other = {sid: s.get("p_coefficient") for sid, s in dump["summary"]["servos"].items() if s.get("p_coefficient") != SHIPPED_P}
    if other:
        raise hat_arm.BenchStop(f"the register dump {dump['record_id']} shows a position gain other than the {SHIPPED_P} the arm ships with: "
                                f"{', '.join(f'servo {sid}: {p}' for sid, p in other.items())}. This is not the arm that ships: call the build session")
    arm.say(f"X1 says of this arm's planner: {verdict['planner']}. The servos' P is " +
            ("16 (the trial)" if args.trial == "p16" else f"{sorted(g for g in gains if g is not None)} by the dump {dump['record_id']}"))
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    tracks_of, notes = {}, []
    most = [254 if a is None else a for a in (verdict["maximum_acceleration_register"],)][0]
    register = min(acceleration or most, most) if verdict.get("bounded_by_register") == 85 else acceleration or most

    def one(case):
        name, number = case.split(":")
        pose, joint = POSES[name], int(number) - 1
        moves.go_to(arm, pose, 1.5)
        rows, kept = [], []
        for what in ("first", "second"):
            points = swing_points(pose, joint, what)
            mark = arm.start(points)
            arm.finish(mark, SWING_S)
            states = moves.watched(arm, mark)
            kept.append((what, *track(states, joint)))
            fastest = max(abs(b[0][joint] - a[0][joint]) * SWING_FPS for a, b in zip(points, points[1:])) * moves.PER_RAD
            notes.extend(f"{case}: {what} swing: {f}" for f in moves.followed(states, joint, fastest, acceleration, arm.bars))
            rows += moves.rows(f"{case}:{what}", states, arm)
        mark = arm.mark()
        for way in (JUMP_RAD, 0.0, -JUMP_RAD, 0.0):
            moves.jump(arm, jumped(pose, joint, way))
            arm.run(0.8)
        states = moves.watched(arm, mark)
        kept.append(("jumps", *track(states, joint)))
        rows += moves.rows(f"{case}:jumps", states, arm)
        tracks_of[case] = kept
        return {"cycles": sum(len(goals) for _what, goals, _p, _s in kept)}, [], rows

    def between():
        arm.clear_latches()

    def finish(summary, _rows):
        arm.say("  working out the servos' loops; this takes a minute or two …")
        measured = {}
        for case, kept in tracks_of.items():
            if case not in summary["not_run"]:
                measured.setdefault(int(case.split(":")[1]) - 1, []).extend(kept)
        loops, not_judged = evaluate(measured, lambda joint: x1.unit(verdict, joint) * register, planners, None if args.trial else BAR_RMS_TICKS)
        summary.update(loops=loops, simulator={joint: fit["loop"] for joint, fit in loops.items()}, x1=verdict["planner"])
        summary["notes"] += notes
        summary["not_run"].update(not_judged)
        for joint, fit in loops.items():
            unknown = [k for k, known in fit["identified"].items() if not known]
            arm.say(f"  joint {joint}: {fit['loop']}, {fit['sag_share']} of the design's sag, misses the unseen swings by {fit['validation_rms_ticks']} ticks rms"
                    + (f"; not identified: {', '.join(unknown)}" if unknown else ""))
        summary["ill"] = [] if args.trial else ill(loops)
        for line in summary["ill"]:
            arm.say(f"\a{line}")

    def judged(summary, every_case):
        verdict_now = hat_arm.verdict_of(summary, every_case)
        return "no_bar" if verdict_now == "pass" and args.trial else verdict_now

    verdict_word, _summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, tells=tells, one=one, between=between, measures=True,
        done=lambda: arm.finish_session(ask), finish=finish,           # nothing is left for the arm: it need not stand under power while this counts
        judge=judged, tables=moves.tables,
        parameters=dict(parameters(args), acceleration=acceleration, registers_from=dump["record_id"], p=16 if args.trial == "p16" else None,
                        registers={sid: {k: v for k, v in s.items() if k in x1.REGISTERS} for sid, s in dump["summary"]["servos"].items()}),
        bar={} if args.trial else {"validation_rms_ticks": BAR_RMS_TICKS})
    return verdict_word


def parameters(args):
    return {"cases": list(args.cases), "poses_rad": {k: list(v) for k, v in POSES.items()}, "swing_s": SWING_S, "jump_rad": JUMP_RAD}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    trial.add_argument(ap)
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
