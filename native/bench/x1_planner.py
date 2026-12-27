# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X1: what the servo does with its ``Acceleration`` register (spec B, B17; appendix proofs §2.1; owner MD5, MD6).

Run it once on each of the four ``bench`` images 0, 50, 150 and 254. On each, every joint runs ramps at 0.5, 1, 2 and 3 rad/s
both ways, jumps of 0.1 and 0.5 rad, and a jump that gets a new target on its way; joints 2 and 3 in two poses. A run prints what
the images so far say together; the answer needs all four.

**How it is answered.** Two models of the closed servo are left (``docs/specs/2026-12-02-smooth-motion/RESEARCH.md`` §2.4):
one plans every goal with the register's acceleration (``vc``: behind a running goal it trails by v² / 2A more than its loop
does), one does not (``none``). What a count of the register is worth, 100 steps/s², is the vendor's word; nobody has measured it. So
the first is tried twice, with the vendor's unit and with one of the servo's own: a single factor for all images, named with its number. So the following error of a steady ramp is

    e = v · tau + v|v| · x(register) + friction · sign(v) + sag · gravity(pose) + offset

(v: the servo's own reference, which is the joint's speed and what gravity takes from it on the way), and only x tells them
apart: 1 / (2 · 100 · register) or 0. It comes out of the DIFFERENCE between images at one speed, so
neither the loop nor gravity nor friction can pass for it, and no number of the simulator is used. A model is taken when it
explains every ramp to within 10 ms of lag (beside 4 ticks of play in the gears and the dead zone, which are no lag) and the other
does not. How far a joint hangs and trails is what this gate measures: the bench's own bars for it are only noted here. The jumps are a second witness: under ``vc`` the half-radian
jump takes clearly longer at 50 than at 254. When the two disagree, or neither fits, the answer is „can not tell“.

**Which register bounds it.** ``Maximum_Acceleration`` (85) may cap register 41. Its value is read from this arm's register dump
(B9); when it is below an image's, both readings are tried on the ramps. With ``--trial acc85`` the image 254 runs once more
while register 85 holds 254 (``trial_registers.py``).

    python native/bench/x1_planner.py --bench --port COM5 --arm-serial V1-0001
    python native/bench/x1_planner.py --judge --arm-serial V1-0001            (no arm: reads the records and says it again)
"""

from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, hat_arm, hat_bars, hat_link, keyboard, moves, records, trial  # noqa: E402
from lib.hat_arm import N, convert, spec  # noqa: E402

GATE = "X1"
IMAGES = (50, 254, 150, 0)
SPEEDS = (0.5, 1.0, 2.0, 3.0)
STEPS = (0.1, 0.5)
RETARGET_AFTER_S = 0.12
UNIT = 100.0                          # register 41: 100 steps/s² a count (the vendor's 8.7 °/s²)
BAR_MS = 10.0                         # „within ± 10 ms"
PLAY_TICKS = 4.0                      # what a servo may stop short by (the driver's TOWER_WINDOW_TOLERANCE_TICKS): at 0.5 rad/s, 12 ms
STEADY_CYCLES = 8
SPEED_WINDOW = 8                      # cycles over which a speed is read: a tick there is 12.5 ticks/s
SPEED_SHARE, EVEN_SHARE = 0.10, 0.04   # how far from its goal's speed, and how evenly it runs
SLOW_WITNESS, FAST_WITNESS = 1.15, 1.10   # the half-radian jump at 50 over the one at 254
UNIT_LEAST, UNIT_MOST = 25.0, 400.0   # steps/s² a count: a factor of four about the vendor's; outside it another servo stands there
OWN_UNIT = "vc, a unit of its own"
CASES = tuple(f"ramps:{p.name}" for p in moves.PLACES) + tuple(f"jumps:{p.name}" for p in moves.FIRST)


# ── one motion (pure) ───────────────────────────────────────────────────────
def speed_at(track, k):
    """Ticks/s over the ``SPEED_WINDOW`` cycles before ``k``."""
    (ta, a), (tb, b) = track[k - SPEED_WINDOW], track[k]
    return (b - a) / (tb - ta)


def steady(states, joint, speed):
    """The last cycles of a ramp in which the joint runs on evenly behind its goal: ``{v, e, sag, sag_rate, cycles}`` (its own
    ticks/s, the goal less the position in ticks, the design's sag where it is and how fast that changes; means over them), or
    None when it never does for ``STEADY_CYCLES``. ``speed``: the goal's ticks/s with its sign. The joint need not be as fast as its goal: gravity that
    changes on the way holds it back or pushes it by a few per cent."""
    states = moves.moving(states)
    goals, track = moves.series(states, joint, "goal"), moves.series(states, joint)
    a_tick = 1.0 / (SPEED_WINDOW * moves.TICK_S)
    good = [k for k in range(SPEED_WINDOW, len(track)) if abs(speed_at(goals, k) - speed) < 2 * a_tick
            and abs(speed_at(track, k) - speed) <= SPEED_SHARE * abs(speed) + a_tick]
    run = []
    for k in reversed(good):
        if run and run[-1] - k != 1:
            break
        run.append(k)
    run = run[:3 * STEADY_CYCLES]
    if len(run) < STEADY_CYCLES or \
            abs(speed_at(track, run[0]) - speed_at(track, run[-1])) > EVEN_SHARE * abs(speed) + a_tick:
        return None
    e = sum(goals[k][1] - track[k][1] for k in run) / len(run)
    begin, end = run[-1] - SPEED_WINDOW, run[0]
    first, last = track[begin], track[end]
    sag = [hat_bars.sag_signed(states[k]["pos"])[joint] for k in (begin, run[len(run) // 2], end)]
    return {"v": round((last[1] - first[1]) / (last[0] - first[0]), 1), "e": round(e, 2), "sag": round(sag[1], 2),
            "sag_rate": round((sag[2] - sag[0]) / (last[0] - first[0]), 1), "cycles": len(run)}


def jump_numbers(states, joint, target):
    """A jump: when nine tenths of it were done (s), the most it passed its goal (ticks), where it rests from it."""
    track = moves.series(states, joint)
    begin, way = track[0][1], target - track[0][1]
    side = 1 if way > 0 else -1
    done = next((t for t, x in track if (x - begin) * side >= 0.9 * abs(way)), None)
    last = [x for _t, x in track[-10:]]
    return {"way": way, "t90_s": done, "past": max(0, max((x - target) * side for _t, x in track)),
            "rests": round(sum(last) / len(last) - target, 1)}


def never_stopped(states, joint, at_s):
    """The least speed in the tenth of a second after a new target came, over the speed when it came: a servo that starts its
    plan afresh with every goal drops to nothing."""
    track = moves.series(states, joint)
    k = next(i for i, (t, _x) in enumerate(track) if t >= at_s)
    before = abs(track[k][1] - track[k - 3][1])
    after = min(abs(track[i][1] - track[i - 3][1]) for i in range(k + 3, min(k + 11, len(track))))
    return round(after / before, 2) if before else None


# ── the answer from all images (pure) ───────────────────────────────────────
class Ramp:
    def __init__(self, image, trialled, joint, numbers):
        self.image, self.trialled, self.joint = image, trialled, joint
        self.v, self.e, self.sag, self.sag_rate = numbers["v"], numbers["e"], numbers["sag"], numbers["sag_rate"]


def _columns(ramps, x_of, share):
    """The regressors of ``ramps`` of one joint; ``x_of(ramp)`` gives a fixed x, or (the name of a free factor, what it multiplies);
    ``share``: how much of the design's sag this arm has, by the solution before."""
    import numpy as np  # noqa: PLC0415
    free = sorted({x_of(r)[0] for r in ramps if isinstance(x_of(r), tuple)})
    rows, right = [], []
    for r in ramps:
        x, v = x_of(r), r.v + share * r.sag_rate
        known, (name_of, weight) = (0.0, x) if isinstance(x, tuple) else (x, (None, 0.0))
        rows.append([v, math.copysign(1.0, v), r.sag, 1.0] + [weight * v * abs(v) if name == name_of else 0.0 for name in free])
        right.append(r.e - known * v * abs(v))
    a = np.array(rows, float)
    keep = [k for k in range(a.shape[1]) if np.any(a[:, k])]
    scale = np.abs(a[:, keep]).max(axis=0)
    return a[:, keep] / scale, np.array(right, float), scale, ["tau", "friction", "sag", "offset"] + free, keep


def solve(ramps, x_of):
    """``({name: (value, standard error)}, worst misfit in ms of lag)`` of the model on one joint's ramps."""
    import numpy as np  # noqa: PLC0415
    share = 1.0
    for _ in range(6):
        a, b, scale, names, keep = _columns(ramps, x_of, share)
        found, _res, rank, _sv = np.linalg.lstsq(a, b, rcond=1e-9)
        before, share = share, float(found[keep.index(2)] / scale[keep.index(2)]) if 2 in keep else 0.0
        share = min(max(share, -4.0), 4.0)
        if abs(share - before) < 0.01:
            break
    left = b - a @ found
    free = max(1, len(b) - rank)
    # an encoder's tick is the least a mean is good to, however well a line may pass through few points
    sigma = math.sqrt(max(float(left @ left) / free, 0.25))
    cov = np.linalg.pinv(a.T @ a)
    out = {names[k]: (float(found[i] / scale[i]), sigma * math.sqrt(max(0.0, float(cov[i, i]))) / scale[i])
           for i, k in enumerate(keep)}
    misfit = max(max(0.0, abs(float(x)) - PLAY_TICKS) / abs(r.v) for x, r in zip(left, ramps)) * 1000.0
    return out, misfit


def x_vc(register):
    return 1.0 / (2.0 * UNIT * register) if register else 0.0


def models(maximum):
    """{name: x of a ramp}: what the servo may be. Image 0 is left free in each: what „0“ means is itself a question. ``maximum``:
    register 85 as the arm has it (None: not known)."""
    free = ("image 0", 1.0)

    def by_41(r):
        return free if r.image == 0 else x_vc(r.image)

    def by_85(r):
        return free if r.image == 0 else x_vc(min(r.image, 254 if r.trialled else maximum))

    def own(x_of):
        return lambda r: free if r.image == 0 else ("unit", x_of(r))

    out = {"vc": by_41, "none": lambda r: 0.0, OWN_UNIT: own(by_41)}
    if maximum and maximum < 254:
        out.update({"vc, capped by 85": by_85, OWN_UNIT + ", capped by 85": own(by_85)})
    return out


def unit_of(found):
    """Steps/s² that a count of the register is worth, by a solution with a unit of its own; None when it shows none that a servo has."""
    share, se = found["unit"]
    return UNIT / share if share > 3 * se and UNIT_LEAST <= UNIT / share <= UNIT_MOST else None


def judge_joint(ramps, maximum):
    """One joint: what each model misses by, and the accelerations found when nothing is assumed of them."""
    out = {"ramps": len(ramps), "misfit_ms": {}, "acceleration": {}}
    images = sorted({(r.image, r.trialled) for r in ramps})
    if 50 not in {i for i, _t in images} or 254 not in {i for i, _t in images} or len(ramps) < 12:
        return dict(out, says="can not tell", why="too few steady ramps")
    units = {}
    for name, x_of in models(maximum).items():
        solution, misfit = solve(ramps, x_of)
        if name.startswith(OWN_UNIT):
            units[name] = unit_of(solution)
            if units[name] is None:
                continue
        out["misfit_ms"][name] = round(misfit, 1)
    found, _misfit = solve(ramps, lambda r: (f"image {r.image}" + (" trial" if r.trialled else ""), 1.0))
    for name, (x, se) in found.items():
        if name.startswith("image"):
            # an acceleration too high to be told from „no limit": the lowest it can be
            sure = x > 3 * se
            out["acceleration"][name[6:]] = {"ticks_s2": round(1 / (2 * x)) if sure else None,
                                             "at_least_ticks_s2": round(1 / (2 * (x + 3 * se))) if x + 3 * se > 0 else None}
    out["tau_ms"] = round(found["tau"][0] * 1000, 1)
    out["friction_ticks"] = round(found["friction"][0], 1)
    fits = sorted((ms, name) for name, ms in out["misfit_ms"].items() if ms <= BAR_MS)
    if not fits:
        return dict(out, says="can not tell", why="no model explains every ramp to within 10 ms")
    kinds = {name.split(",")[0] for _ms, name in fits}
    if len(kinds) > 1:
        return dict(out, says="can not tell", why="the ramps do not tell the two apart")
    # the simplest that explains the ramps as well as the best does: the vendor's unit before one of its own, no cap before a cap
    best = next(name for name in models(maximum) if out["misfit_ms"].get(name, BAR_MS + 1) <= BAR_MS and out["misfit_ms"][name] - fits[0][0] < 2.0)
    if best != "none":
        out["unit_ticks_s2"] = round(units.get(OWN_UNIT + (", capped by 85" if best.endswith("capped by 85") else "")) or UNIT, 1)
    return dict(out, says=best)


def witness(jumps):
    """{joint: the half-radian jump's time at 50 over that at 254}, and what they say together."""
    ratios = {}
    for joint in range(N):
        times = {image: sorted(j["t90_s"] for j in jumps.get((image, joint), ()) if j["t90_s"]) for image in (50, 254)}
        if times[50] and times[254]:
            ratios[joint + 1] = round(times[50][len(times[50]) // 2] / times[254][len(times[254]) // 2], 2)
    if not ratios:
        return {}, None
    middle = sorted(ratios.values())[len(ratios) // 2]
    return ratios, "vc" if middle >= SLOW_WITNESS else "none" if middle <= FAST_WITNESS else None


def judge(docs, maximum=None):
    """The X1 records of one arm (their summaries) together: the planner, the register that bounds it, what is still missing."""
    ramps, jumps, images, restarts = [], {}, set(), []
    for doc in docs:
        about = doc["parameters"]
        key = about["acceleration"]
        if about.get("trial") and about["trial"] != "acc85":
            continue                     # at another gain the servo is another one
        for case, numbers in doc["summary"]["cases"].items():
            joint = next(p.joint for p in moves.PLACES if p.name == case.split(":")[1])
            if case.startswith("ramps"):
                ramps += [Ramp(key, about.get("trial") == "acc85", joint, r) for r in numbers.get("steady", ())]
            else:
                jumps.setdefault((key, joint), []).extend(j for j in numbers.get("jumps", ()) if abs(j["way"]) > 200)
                if numbers.get("after_new_target") is not None:
                    restarts.append(numbers["after_new_target"])
        images |= {key} if set(doc["summary"]["cases"]) - set(doc["summary"].get("not_run", ())) else set()
    out = {"images": sorted(images), "missing_images": [i for i in IMAGES if i not in images], "maximum_acceleration_register": maximum,
           "joints": {}}
    for joint in range(N):
        out["joints"][str(joint + 1)] = judge_joint([r for r in ramps if r.joint == joint], maximum)
    out["jump_ratios"], seen = witness(jumps)
    says = [j["says"] for j in out["joints"].values()]
    told = [s for s in says if s != "can not tell"]
    out["restarts_its_plan"] = bool(restarts) and sorted(restarts)[len(restarts) // 2] < 0.3
    kinds = {s.split(",")[0] for s in told}
    if out["restarts_its_plan"]:
        out.update(planner="can not tell", why="the servo stops when a new goal comes: neither of the two models")
    elif len(told) < N - 1 or len(kinds) != 1:
        out.update(planner="can not tell", why=f"the joints say {says}")
    elif seen is not None and seen != next(iter(kinds)):
        out.update(planner="can not tell", why=f"the ramps say {next(iter(kinds))}, the jumps {seen}")
    else:
        out.update(planner=next(iter(kinds)), why="the ramps, and the jumps do not disagree")
        if out["planner"] == "vc":
            capped = sum(s.endswith("capped by 85") for s in told)
            out["units_ticks_s2"] = {joint: j["unit_ticks_s2"] for joint, j in out["joints"].items() if "unit_ticks_s2" in j}
            out["own_unit"] = any(s.startswith(OWN_UNIT) for s in told)
            out["bounded_by_register"] = 85 if capped > len(told) // 2 else 41
            if out["bounded_by_register"] == 85 and not any(r.trialled for r in ramps):
                out["next"] = "run the image 254 once more with --trial acc85"
    return out


def unit(verdict, joint):
    """What a count of the register is worth for a joint (0 to 5), as the ramps show it; the vendor's word where they do not."""
    return verdict.get("units_ticks_s2", {}).get(str(joint + 1), UNIT)


def sentences(verdict):
    out = [f"X1 so far: images {verdict['images']}" + (f", still missing {verdict['missing_images']}" if verdict["missing_images"] else "")]
    out.append(f"  planner: {verdict['planner']} ({verdict['why']})")
    if verdict.get("own_unit"):
        out.append(f"  WITH A UNIT OF ITS OWN: a count of register 41 is worth {verdict['units_ticks_s2']} steps/s² (by joint), the vendor says {UNIT:.0f}")
    if verdict.get("bounded_by_register"):
        out.append(f"  bounded by register {verdict['bounded_by_register']}")
    if verdict.get("next"):
        out.append(f"  next: {verdict['next']}")
    return out


# ── the run ─────────────────────────────────────────────────────────────────
def reach(speed):
    """How far a ramp at ``speed`` runs (rad): until a servo with today's 50 has caught up with the speed, and then a while."""
    return speed * (speed * moves.PER_RAD / (UNIT * 50) + 0.65)


def ramps_case(arm, place, acceleration, notes):
    moves.go_to(arm, moves.ready_at(place))
    rows, found, unsteady = [], [], []
    for speed in SPEEDS:
        far = min(place.hi, place.lo + max(0.6, reach(speed)))
        for end, sign in ((far, 1), (place.lo, -1)):
            states = moves.ramp(arm, place, end, speed)
            ticks_s = speed * moves.PER_RAD * sign * spec.JOINT_SIGNS[place.joint]
            one = steady(states, place.joint, ticks_s)
            (unsteady if one is None else found).append(sign * speed if one is None else dict(one, commanded=round(ticks_s, 1)))
            notes.extend(f"ramps:{place.name}: at {sign * speed} rad/s: {f}" for f in moves.followed(states, place.joint, abs(ticks_s), acceleration, arm.bars))
            rows += moves.rows(f"ramps:{place.name}:{sign * speed}", states, arm)
    return {"steady": found, "never_steady_rad_s": unsteady}, [], rows


def jumps_case(arm, place):
    middle = place.pose[place.joint]
    moves.go_to(arm, moves.at(place, middle))
    rows, jumps = [], []
    for way in STEPS:
        for to in (middle + way, middle, middle - way, middle):
            target = moves.at(place, min(max(to, place.lo), place.hi))
            states = moves.step(arm, target, 1.2)
            jumps.append(jump_numbers(states, place.joint, convert.waypoint_ticks(target)[place.joint]))
            rows += moves.rows(f"jumps:{place.name}:{way}", states, arm)
    away = 1 if place.hi - middle > middle - place.lo else -1
    mark = moves.jump(arm, moves.at(place, middle + 0.25 * away))
    arm.run(RETARGET_AFTER_S)
    came = arm.state()["board_us"]
    moves.jump(arm, moves.at(place, middle + 0.5 * away))
    arm.run(1.2)
    states = moves.watched(arm, mark)
    rows += moves.rows(f"jumps:{place.name}:new-target", states, arm)
    return {"jumps": jumps, "after_new_target": never_stopped(states, place.joint, (came - states[0]["board_us"]) / 1e6)}, [], rows


def maximum_of(docs, arm_serial):
    """Register 85 of this arm, from its newest register dump: the least of the six (None: no dump, or it does not say)."""
    dump = records.newest(docs, "B9", arm_serial, servos="arm")
    values = [] if dump is None else [s.get("maximum_acceleration") for s in dump["summary"]["servos"].values()]
    return min(values) if values and None not in values and all(values) else None


def judge_records(args):
    docs = records.load(args.records_dir)
    return judge(records.of(docs, GATE, args.arm_serial), maximum_of(docs, args.arm_serial))


def moves_of(case):
    """(what moves in a case, its paths)."""
    what, name = case.split(":")
    place = next(p for p in moves.PLACES if p.name == name)
    if what == "ramps":
        return (f"joint {place.joint + 1} runs there and back at {', '.join(f'{v:g}' for v in SPEEDS)} rad/s",
                [path for v in SPEEDS for path in moves.there_and_back(place, min(place.hi, place.lo + max(0.6, reach(v))), v)])
    middle, away = place.pose[place.joint], max(STEPS)
    ends = [moves.at(place, min(max(middle + d, place.lo), place.hi)) for d in (0.0, away, -away)]
    return (f"joint {place.joint + 1} jumps by up to {away:g} rad, as fast as it can",
            [announce.jump(ends[0], ends[1]), announce.jump(ends[1], ends[0]), announce.jump(ends[0], ends[2]), announce.jump(ends[2], ends[0])])


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("One joint after the other runs from end to end, ever faster, and jumps.", "x1", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    hat_arm.need_image(arm, tracker=False)
    acceleration = hat_arm.acceleration_of(ack)
    if acceleration not in IMAGES:
        raise hat_arm.BenchStop(f"this image writes Acceleration {acceleration}: X1 needs {sorted(IMAGES)}")
    dump = records.newest(records.load(args.records_dir), "B9", args.arm_serial, servos="arm")
    if dump is None:
        raise hat_arm.BenchStop(f"no register dump of {args.arm_serial} yet: run b9_register_dump.py --servos arm first (SW1 in the "
                                "set-up position, the arm limp)")
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    places, notes = {p.name: p for p in moves.PLACES}, []

    def one(case):
        what, name = case.split(":")
        return ramps_case(arm, places[name], acceleration, notes) if what == "ramps" else jumps_case(arm, places[name])

    def between():
        arm.clear_latches()
        arm.glide_home()

    verdict, _summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, tells=tells, one=one, between=between, tables=moves.tables,
        measures=True, finish=lambda summary, _rows: summary["notes"].extend(notes),
        parameters=dict(parameters(args), acceleration=acceleration, registers_from=dump["record_id"],
                        registers={sid: {k: v for k, v in s.items() if k in REGISTERS} for sid, s in dump["summary"]["servos"].items()}),
        bar={"lag_within_ms": BAR_MS})
    for line in sentences(judge_records(args)):
        arm.say(line)
    arm.finish_session(ask)
    return verdict


# What X1, X2 and X10 write down beside their numbers (appendix proofs §2.1, revision 7).
REGISTERS = ("p_coefficient", "d_coefficient", "i_coefficient", "minimum_startup_force", "cw_dead_zone", "ccw_dead_zone",
             "speed_loop_p", "overcurrent_protection_time", "speed_loop_i", "maximum_velocity_limit", "maximum_acceleration",
             "acceleration_multiplier")


def parameters(args):
    return {"cases": list(args.cases), "speeds_rad_s": list(SPEEDS), "steps_rad": list(STEPS)}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap, port_required=False)
    trial.add_argument(ap)
    ap.add_argument("--cases", type=lambda s: s.split(","), default=list(CASES),
                    help=f"only these (no verdict „pass“ then): {', '.join(CASES)}")
    ap.add_argument("--judge", action="store_true", help="read this arm's X1 records and say what they say; no arm is touched")
    args = ap.parse_args(argv)
    if not set(args.cases) <= set(CASES):
        ap.error(f"cases are {', '.join(CASES)}")
    if args.port is None and not args.judge:
        ap.error("--port is required")
    return args


def main(argv=None, opener=None):
    args = parse_args(argv)
    if args.judge:
        print("\n".join(sentences(judge_records(args))))
        return 0
    return hat_arm.main(run, args, GATE, __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
