# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How heavy the arm is for its own shoulder (spec B, B17): what decides whether the steps that stretch it out are run.

Not the weight on the scale, which has the base in it, but what loads the shoulder's servo: its load register, with the arm standing at
RG-H1's „stretched" pose. By the drawing the shoulder holds 31 % of its rated torque there; at the far reach and in the widest places of
the motion gates it holds up to 84 %, and an arm heavier than drawn more.

**The reading and its error.** The gears hold a joint both ways: a joint that was let down onto its place gives its servo less to do than
gravity asks, one that was lifted onto it more. So the pose is come to from both sides, ``ROUNDS`` times each: the mean is gravity's, half
the difference is friction's. What is left: the servo knows its place to one tick, which is about 8 per mille of load, so the mean of
six readings is good to about 3 per mille of 98; and the torque of a full output (4.9 N·m) is the shop's figure. A weaker servo, or a
warm one, shows more load for the same weight: the arm is then taken for heavier than it is, and a step is left out rather than run.

**The rule** (``refusal``), asked of a step along its own paths. What the servo has to give on average (the root of the mean square, which
is what warms it) stays within its rated torque, its continuous duty: for a hold that is the torque of the pose. And the most it
has to give, friction on top, stays under the load at which RG-H1's stop rule fires. Without a reading there is no answer, and no such step.

    python native/bench/shoulder_load.py --bench --port COM7 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import math
import os
import statistics
import sys
from typing import NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import rg_h1_hold_home as rg  # noqa: E402
from lib import announce, bench_arm, bench_bus, driver_ast, gravity, hat_arm, keyboard, record, records  # noqa: E402

GATE = "SHOULDER"
SHOULDER = 2                         # the servo
BESIDE_RAD = 0.06                    # from so far on either side: 39 ticks, several times what friction holds
ROUNDS = 3
MOVE_S, REST_S, READ_S, EVERY_S = 1.0, 1.5, 1.5, 0.1
_JOINT, _MODEL, _RATED = gravity.HOLD_SERVOS[0]
RATED_NM = _RATED * gravity.KGF_CM_NM
STALL_NM = gravity.STALL_KGF_CM[_MODEL] * gravity.KGF_CM_NM
LEAST_TIMES = 0.4                    # an arm this light was never built: something carried it
STRETCHED = rg.STRETCHED_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)


class Shoulder(NamedTuple):
    """``times``: how many times the drawing's torque gravity asks of the shoulder; ``friction``, ``line`` (the lower of RG-H1's two stop rules, the
    load's and the current's): per mille of the servo's output."""
    times: float
    friction: float
    line: float
    record_id: str


def beside(side):
    q = list(STRETCHED)
    q[SHOULDER - 1] += side * BESIDE_RAD
    return q


def permille(nm):
    return 1000.0 * nm / STALL_NM


def current_line():
    """RG-H1's stop rule for this servo's current (1.8 A), per mille of its output."""
    return rg.stop_currents_ma()[SHOULDER] / gravity.STALL_A[_MODEL]


def drawn_nm(pose=STRETCHED):
    """Gravity's torque on the shoulder by the drawing."""
    return gravity.holding_torques(driver_ast.load_geometry(), list(pose)[:5])[0]


# ── the rule ────────────────────────────────────────────────────────────────
def newest(docs, arm_serial):
    """What this arm's shoulder said last, or None."""
    found = [d for d in records.of(docs, GATE, arm_serial) if records.whole(d) and d["verdict_by_script"] != "fail"]
    if not found:
        return None
    s = found[-1]["summary"]
    return Shoulder(s["times_the_drawing"], s["friction_permille"], min(s["stop_line_permille"], current_line()), found[-1]["record_id"])


def asked(paths):
    """[(s, the arm's torque on the shoulder, 100 g's at the fingertip)] along ``paths`` ([(the six joints, s)] each), by the drawing (N·m)."""
    fg, out = driver_ast.load_geometry(), []
    for path in paths:
        for (a, ta), (b, tb) in zip(path, path[1:]) if len(path) > 1 else [(path[0], path[0])]:
            n = max(1, math.ceil(max(abs(y - x) for x, y in zip(a, b)) / announce.STEP_RAD))
            for i in range(n):
                q = [x + (y - x) * (i + 0.5) / n for x, y in zip(a, b)][:5]
                bare, loaded = (gravity.holding_torques(fg, q, grams)[0] for grams in (0.0, 100.0))
                out.append(((tb - ta) / n, bare, loaded - bare))
    return out


def refusal(found, cases, grams=0.0):
    """Why a step whose ``cases`` (``asked`` of each) hang ``grams`` at the claw is not for this shoulder, or None."""
    for case in cases:
        torques = [(s, found.times * bare + grams / 100.0 * bag) for s, bare, bag in case]
        whole = sum(s for s, _nm in torques)
        mean = math.sqrt(sum(s * nm * nm for s, nm in torques) / whole) if whole else abs(torques[0][1])
        most = max(abs(nm) for _s, nm in torques)
        if mean > RATED_NM:
            return f"the shoulder would hold {mean:.2f} N·m, {RATED_NM:.2f} is its rated torque"
        if permille(most) + found.friction > found.line:
            return f"the shoulder would come to {(permille(most) + found.friction) / 10:.0f} % of its output, the stop rule is at {found.line / 10:.0f} %"
    return None


# ── was the bag on? ─────────────────────────────────────────────────────────
SEEN_FROM_PERMILLE = 50.0            # what a bag must add to the loads of joints 2 to 4 before anything is said: six ticks of an encoder
SEEN = (0.6, 1.6)                    # of the computed rise: half the bag, and twice, is another bag
LEFT_ON_G = 100.0                    # what a hold with nothing on the claw is asked for: was the heaviest bag still there


def rise(pose, grams):
    """[what ``grams`` at the fingertip add to the load of joints 2, 3 and 4], per mille of each servo's output."""
    fg, out = driver_ast.load_geometry(), []
    bare, loaded = (gravity.holding_torques(fg, pose[:5], g) for g in (0.0, grams))
    for (_joint, model, _rated), a, b in zip(gravity.HOLD_SERVOS, bare, loaded):
        out.append(1000.0 * (abs(b) - abs(a)) / (gravity.STALL_KGF_CM[model] * gravity.KGF_CM_NM))
    return out


def loads(hold):
    """The mean loads of joints 2, 3 and 4 in RG-H1's record of a hold, or None."""
    whole = hold["summary"].get("whole") or {}
    found = [whole.get(str(joint), {}).get("mean_load_permille") for joint, _model, _rated in gravity.HOLD_SERVOS]
    return None if None in found else found


def not_as_said(docs, arm_serial, hold):
    """Why the loads of a hold do not fit the bag its record names, or None: they rise as computed over the same pose with nothing on the claw, and with
    nothing on it the shoulder holds no more than this arm's own weight. A bag too light to be told from the encoder's own steps may be missing, but
    no heavier one may hang there."""
    pose, grams, mine = hold["parameters"]["pose"]["arm_rad"], hold["parameters"]["payload_g"], loads(hold)
    if mine is None:
        return "the record does not hold the loads"
    if not grams:
        found, more = newest(docs, arm_serial), rise(pose, LEFT_ON_G)[0]
        if found is None:
            return None
        own = found.times * permille(abs(gravity.holding_torques(driver_ast.load_geometry(), pose[:5])[0])) + found.friction
        return f"the shoulder held {mine[0]:.0f} per mille, this arm alone asks {own:.0f}: was a bag still on the claw?" if mine[0] > own + more / 2 else None
    expected = sum(rise(pose, grams))
    bare = [loads(d) for d in records.holds(docs, arm_serial, payload_g=0.0) if d["parameters"]["pose"]["arm_rad"] == pose and records.whole(d)]
    if not bare or bare[-1] is None:
        return "the same pose with nothing on the claw was not held before"
    seen = sum(mine) - sum(bare[-1])
    light = expected < SEEN_FROM_PERMILLE
    if (light or SEEN[0] * expected <= seen) and seen <= max(SEEN[1] * expected, SEEN_FROM_PERMILLE if light else 0.0):
        return None
    return f"{grams:.0f} g make the loads of joints 2 to 4 rise by {expected:.0f} per mille together, they rose by {seen:.0f}: was that bag on the claw?"


# ── the bench ───────────────────────────────────────────────────────────────
def announcement(_args):
    path, at = [], list(hat_arm.HOME)
    for target in (beside(-1), STRETCHED, beside(1), STRETCHED, hat_arm.HOME):
        path.append([(list(at), 0.0)] + bench_arm.quintic_leg(at, list(target), MOVE_S))
        at = list(target)
    return announce.Announcement(f"It goes from HOME to the pose „stretched“ and nods there {ROUNDS} times by a few centimetres, to feel its own weight; then it goes "
                                 "back to HOME. A minute.", announce.claw(*path), announce.SERVOS, "nod")


def reading(arm, rows, k, way):
    """(the shoulder's load, per mille of its output at 12 V, its sign with it; what the drawing asks where the arm really stands: it hangs a
    little, and so farther out) at „stretched", or None."""
    loads = []

    def look(_arm, _k, t_s):
        if t_s >= REST_S + len(loads) * EVERY_S:
            h = arm.feedback(SHOULDER)
            if h.ok and h.torque_enable == 1:
                loads.append(h.load_raw * h.voltage_dv / 120.0)
                rows.append([k, way, round(t_s, 3), h.position_raw, h.load_raw, h.voltage_dv, h.temperature_c])
    arm.run(REST_S + READ_S, on_tick=look)
    stands = arm.read_positions()
    if stands is None or len(loads) < READ_S / EVERY_S / 2:
        return None
    return statistics.mean(loads), permille(abs(drawn_nm(stands)))


def judged(downs, ups):
    """The summary of the readings from above and from below."""
    if None in downs or None in ups or not downs or not ups:
        return {"not_run": {"the load": "the shoulder's load could not be read"}}
    (down, up), drawn = (statistics.mean(load for load, _drawn in x) for x in (downs, ups)), statistics.mean(drawn for _load, drawn in downs + ups)
    mean = abs(down + up) / 2
    out = {"let_down_permille": round(abs(down), 1), "lifted_permille": round(abs(up), 1), "load_permille": round(mean, 1),
           "friction_permille": round(abs(up - down) / 2, 1), "drawn_permille": round(drawn, 1), "times_the_drawing": round(mean / drawn, 3),
           "spread_permille": round(max(max(x)[0] - min(x)[0] for x in (downs, ups)), 1)}
    if out["times_the_drawing"] < LEAST_TIMES:
        out["not_run"] = {"the load": f"the shoulder feels {out['times_the_drawing']:.2f} of the drawn weight: something carries the arm, or the register says nothing"}
    return out


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    parameters = {"port": args.port, "pose": list(STRETCHED), "beside_rad": BESIDE_RAD, "rounds": ROUNDS}
    record.preflight(GATE, script, started_at=started_at, rig=record.rig(args), parameters=parameters, notes=args.notes)
    probe = arm.probe()
    if not probe.ok:
        raise SystemExit(probe.message)
    protection = rg.servo_protection(arm)[SHOULDER]
    keyboard.go(ask, announcement(args).question())
    summary, rows, ended, readings = {}, [], None, {"let down": [], "lifted": []}
    try:
        for step in (arm.energise, arm.glide_home):
            did = step()
            if not did.ok:
                raise SystemExit(did.message)
        for k in range(ROUNDS):
            for way, side in (("let down", -1), ("lifted", 1)):
                for target in (beside(side), STRETCHED):
                    glide = arm.glide_to(target, rg.MOVE_DURATION_S if k == 0 and side < 0 and target is not STRETCHED else MOVE_S, from_held=True)
                    if not glide.ok:
                        raise SystemExit(glide.message)
                readings[way].append(reading(arm, rows, k, way))
        glide = arm.glide_to(hat_arm.HOME, rg.MOVE_DURATION_S, from_held=True)
        if not glide.ok:
            raise SystemExit(glide.message)
        summary = judged(readings["let down"], readings["lifted"])
        print("  the shoulder: " + ", ".join(f"{key} {value}" for key, value in summary.items() if key != "not_run"), flush=True)
    except BaseException as exc:  # noqa: BLE001 - the record of what is done comes first
        arm.halt()
        ended = exc
        summary = {"stopped_by" if isinstance(exc, SystemExit) else "ended_by": str(exc) if isinstance(exc, SystemExit) else hat_arm.ended_by(exc),
                   "readings": readings}
    summary["stop_line_permille"] = rg.load_line_permille(protection)
    folder = record.write_record(GATE, script, started_at=started_at, rig=record.rig(args), firmware=None, parameters=parameters, summary=summary,
                                 proposed_bar={}, verdict="no_bar", raw_tables={"load": (["round", "way", "t_s", "tick", "load_permille", "voltage_dv",
                                                                                          "temperature_c"], rows)},
                                 notes=args.notes, records_dir=args.records_dir)
    print("".join(f"not measured: {why}\n" for why in summary.get("not_run", {}).values()) + f"record: {folder}", flush=True)
    if ended is not None:
        raise ended
    keyboard.go(ask, bench_arm.LIMP_AT_END)
    arm.torque_off()
    return summary


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    bench_bus.add_port_arguments(ap)
    record.add_rig_arguments(ap)
    return ap.parse_args(argv)


@bench_bus.says_why
def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = record.utc_now()
    arm = bench_arm.protect(bench_arm.BenchArm(bench_bus.open_servos(args.port, bench_bus.ARM_IDS)))
    try:
        with arm:
            summary = run(arm, args, started_at)
    except (KeyboardInterrupt, EOFError):
        return 130
    return 1 if summary.get("not_run") else 0


if __name__ == "__main__":
    sys.exit(main())
