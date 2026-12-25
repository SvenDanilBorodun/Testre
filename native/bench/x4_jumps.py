# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X4: a stream that jumps, and how hard the arm answers (spec B, B17; appendix proofs §2.1; owner MD6).

Four jumps a policy can make, each joint for itself, as the engine sends them: ``first-row`` (the first row lies half a radian
away), ``blend`` (a running stream jumps by 0.1 rad), ``after-hold`` (rows stop for a second and go on 0.15 rad further) and
``far`` (a row one radian away). Run it on the image X1 chose, without the tracker, and on bench-254t with it.

Bars: the joint's peak acceleration is at most 1.3 times its bound (without the tracker the servo's register, with it the
tracker's own limit of that joint), it passes its rest by at most 10 ticks, and you hear no knock. A stream that runs is let run out
over ``OUT_S``: one that stops dead makes the tracker's goal itself run 17 ticks past, and that is no answer of the arm to the jump.

**The peak from an encoder.** A tick every 10 ms makes a bare second difference jump by 15 rad/s² on a joint that stands still.
So the acceleration is read by a parabola over nine readings, and the bar goes through the same parabola: the ideal jump at 1.3
times the bound, sampled and rounded like the arm's. What is compared are two readings of the same kind.

When X1 found a servo that plans nothing, the register bounds nothing: then the tracker goes on by the owner's rule, and the run
without it is recorded and not judged.

    python native/bench/x4_jumps.py --bench --port COM5 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import x2_inner_loop as x2  # noqa: E402
from lib import announce, hat_arm, hat_link, keyboard, moves, stops  # noqa: E402
from lib.hat_arm import G, NotDone, convert, spec  # noqa: E402

GATE = "X4"
BAR_FACTOR = 1.3
BAR_PAST_TICKS = 10
KINDS = ("first-row", "blend", "after-hold", "far")
CASES = tuple(f"{kind}:{p.name}" for kind in KINDS for p in moves.FIRST)
PLACES = {p.name: p for p in moves.FIRST}
FPS = 30
RUN_RAD_S = 0.5                      # the stream's own speed where it runs
OUT_S = 0.5                          # and how long it takes to run out
WAYS = {"first-row": 0.5, "blend": 0.1, "after-hold": 0.15, "far": 1.0}
WINDOW = 9
JUMP_AT = 12                         # readings before the jump that a judged track begins with
FLICKER_TICKS = 0.6                  # one reading's error: the rounding and a tick of flicker now and then
KNOCK = f"{announce.GOES_ON}Did the arm knock (a hard metal sound, not the servos' hum) in one of these jumps? {{}} {{}} (y/n) "


# ── the peak, read as an encoder allows ─────────────────────────────────────
def _parabola(window=WINDOW, dt=moves.TICK_S):
    """The weights that give the second derivative of the least-squares parabola through ``window`` readings."""
    m = window // 2
    k = range(-m, m + 1)
    s2, s4 = sum(i * i for i in k), sum(i ** 4 for i in k)
    scale = 2.0 / (dt * dt) / (s4 - s2 * s2 / window)
    return [scale * (i * i - s2 / window) for i in k]


WEIGHTS = _parabola()
NOISE = FLICKER_TICKS * math.sqrt(sum(w * w for w in WEIGHTS))      # one standard deviation of what a resting joint reads


def peak_acceleration(track):
    """The largest acceleration (ticks/s²) a track of readings shows."""
    return max(abs(sum(w * x for w, x in zip(WEIGHTS, track[i:i + WINDOW]))) for i in range(len(track) - WINDOW + 1))


def ideal_jump(way, bound, speed, begin_speed=0.0, phase=0.0, seconds=1.5):
    """The fastest jump of ``way`` ticks at ``bound`` ticks/s² and ``speed`` ticks/s, on top of a run at ``begin_speed``, sampled every
    10 ms from ``phase`` cycles on and rounded."""
    rise = min(speed, math.sqrt(way * bound))
    t1 = rise / bound
    flat = max(0.0, (way - rise * t1) / rise)

    def at(t):
        if t <= 0:
            return 0.0
        if t < t1:
            return 0.5 * bound * t * t
        if t < t1 + flat:
            return 0.5 * bound * t1 * t1 + rise * (t - t1)
        left = 2 * t1 + flat - t
        return way - 0.5 * bound * left * left if left > 0 else way
    return [round(at((k - 10 + phase) * moves.TICK_S) + begin_speed * k * moves.TICK_S) for k in range(int(seconds / moves.TICK_S))]


def most_allowed(way, bound, speed, begin_speed=0.0):
    """What the parabola shows of the jump at ``BAR_FACTOR`` times ``bound``, and three deviations of its noise."""
    seen = max(peak_acceleration(ideal_jump(way, BAR_FACTOR * bound, speed, begin_speed, phase / 4)) for phase in range(4))
    return seen + 3 * NOISE


def bound_of(joint, servos, tracker):
    """(ticks/s², ticks/s) that should bound a jump of ``joint``."""
    if tracker:
        return spec.TRACKER_AQ[joint] / spec.TRACKER_Q * 1e4, spec.TRACKER_VQ[joint] / spec.TRACKER_Q * 100.0
    return servos.acceleration(joint), float(spec.GOAL_SPEED_CAP_STEPS)


def top_speed(track, over=5):
    """(the fastest it went, ticks/s, for how many cycles in a row it went within a twentieth of that): many cycles are a limit, a few
    only the turn from speeding up to braking."""
    speeds = [abs(b - a) / (over * moves.TICK_S) for a, b in zip(track, track[over:])]
    peak, held, best = max(speeds), 0, 0
    for v in speeds:
        held = held + 1 if v >= 0.95 * peak else 0
        best = max(best, held)
    return round(peak), best


def judge(track, targets, way_ticks, bound, speed, begin_speed):
    """One joint's readings from just before its jump until it rests, beside where the rows wanted it (``targets``): ``({numbers},
    [failures])``."""
    peak = peak_acceleration(track)
    allowed = most_allowed(abs(way_ticks), bound, speed, abs(begin_speed))
    rest = sorted(track[-20:])[10]
    side = 1 if way_ticks > 0 else -1
    # it rests a little beside its last row (gravity, the dead zone): that much is no overshoot anywhere
    past = max(0, max((x - t - (rest - targets[-1])) * side for x, t in zip(track[JUMP_AT:], targets[JUMP_AT:])))
    out = {"peak_rad_s2": round(peak * spec.RAD_PER_TICK, 1), "allowed_rad_s2": round(allowed * spec.RAD_PER_TICK, 1),
           "bound_rad_s2": round(bound * spec.RAD_PER_TICK, 1), "past_its_rest_ticks": past}
    failures = []
    if peak > allowed:
        failures.append(f"peak acceleration {out['peak_rad_s2']} rad/s², {out['allowed_rad_s2']} is what 1.3 times its bound of "
                        f"{out['bound_rad_s2']} would show")
    if past > BAR_PAST_TICKS:
        failures.append(f"it passed its rest by {past} ticks, {BAR_PAST_TICKS} is the most")
    return out, failures


# ── the streams ─────────────────────────────────────────────────────────────
def rows_of(kind, place, begin_s):
    """[(due s, SETPOINT fields)], and where the joint is told to jump: (s after ``begin_s``, its way in rad, its speed before)."""
    way = WAYS[kind]
    begin = place.lo + 0.1
    values = []                       # (s, rad, runs on to the next row)
    if kind in ("first-row", "far"):
        jump_at, speed = (0.0 if kind == "first-row" else 0.3), 0.0
        values = [(k / FPS, begin + (way if k / FPS >= jump_at else 0.0), False) for k in range(int(1.8 * FPS))]
    else:
        speed = RUN_RAD_S
        jump_at = 0.7 if kind == "blend" else 1.7
        for k in range(int((jump_at + 0.7) * FPS)):
            t = k / FPS
            if kind == "after-hold" and 0.7 <= t < jump_at:
                continue                  # the rows that never came
            run = min(t, 0.7) if kind == "after-hold" else t
            after = t - jump_at if kind == "after-hold" and t >= jump_at else 0.0
            values.append((t, begin + speed * (run + after) + (way if t >= jump_at else 0.0), True))
        t_end, q_end, _runs = values[-1]
        for k in range(1, int((OUT_S + 0.3) * FPS) + 1):      # ever slower, at one braking
            left = min(k / FPS, OUT_S)
            values.append((t_end + k / FPS, q_end + speed * (left - left * left / (2 * OUT_S)), k / FPS < OUT_S))
    rows = []
    for i, (t, q, runs) in enumerate(values):
        here = moves.at(place, q)
        slope = None
        if runs:
            slope = [0.0] * 6
            slope[place.joint] = speed if kind == "after-hold" and values[i + 1][0] - t > 1.5 / FPS else (values[i + 1][1] - q) * FPS
        f = convert.setpoint_frame(here, slope, 1.0 / FPS if runs else 0.0)
        rows.append((begin_s + t, {"seq": i, "tick": f.tick, "v_ff": f.v_ff, "span_us": f.span_us}))
    return rows, (jump_at, way, 0.0 if kind == "after-hold" else speed)


def moves_of(case):
    """(what moves in a case, its paths): the rows as they are due, the jump as fast as a joint can."""
    kind, name = case.split(":")
    place = PLACES[name]
    rows, (_jump_at, way, _speed) = rows_of(kind, place, 0.0)
    begin, end = place.lo + 0.1, max(rad_of_row(row, place.joint) for _due, row in rows)
    a, b = moves.at(place, begin), moves.at(place, end)
    return f"joint {place.joint + 1} jumps by {way:g} rad out of a stream", [announce.jump(a, b)]


def rad_of_row(row, joint):
    return convert.tick_to_rad(row["tick"][joint], spec.JOINT_SIGNS[joint])


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("One joint after the other gets a stream of goals that jumps, up to a radian, as fast as the servo can. Listen for a knock from "
                                "where you stand.", "x4", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    hat_arm.need_image(arm)
    register, tracker = hat_arm.acceleration_of(ack), hat_arm.tracker_of(ack)
    servos, verdict = x2.servos_of(args, register)
    judged_here = tracker or verdict["planner"] == "vc"
    if not judged_here:
        arm.say(f"X1 says „{verdict['planner']}“: without the tracker nothing of this image bounds a jump. The run is recorded, not judged"
                + (", and by the owner's rule the tracker goes on" if verdict["planner"] == "none" else ""))
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    notes = []

    def one(case):
        arm.need_steady_link()
        kind, name = case.split(":")
        place = PLACES[name]
        moves.go_to(arm, moves.at(place, place.lo + 0.1), 1.2)
        held = arm.state()["goal"]
        arm.must("MODE", mode=G.MODE_SETPOINT, reserved=0)
        mark, first = arm.mark(), len(arm.sent)
        arm.rows, (jump_at, way, speed) = rows_of(kind, place, arm.clock.now() + 0.05)
        begin = arm.rows[0][0]
        arm.run(arm.rows[-1][0] - arm.clock.now() + 0.4)
        states = moves.watched(arm, mark)
        arm.must("MODE", mode=G.MODE_HOLD, reserved=0)
        failures = ["the board refused a row"] if any(n == "setpoint_refused" for n, _f in arm.events(mark)) else []
        jumped = arm.board_time(next(at for at, row in arm.sent[first:] if at >= begin + jump_at - 1e-3))
        k = next(i for i, f in enumerate(states) if f["board_us"] >= jumped)
        sent = [(arm.board_time(at), row) for at, row in arm.sent[first:]]
        times = [f["board_us"] for f in states]       # from the first row on: the tracker's goal rests on all before it
        begin_at = max(0, k - JUMP_AT)
        targets, goals = ([g[place.joint] for g in stops.reference_goals(G.MODE_SETPOINT, held, sent, times, with_tracker)][begin_at:]
                          for with_tracker in (False, tracker))
        states = states[begin_at:]
        track = [f["pos"][place.joint] for f in states]
        bound, most_speed = bound_of(place.joint, servos, tracker)
        way_ticks = way * moves.PER_RAD * spec.JOINT_SIGNS[place.joint]
        numbers, found = judge(track, targets, way_ticks, bound, most_speed, speed * moves.PER_RAD)
        if kind == "far":
            numbers["top_speed_ticks_s"], numbers["cycles_at_top_speed"] = top_speed(track)
        failures += stops.goals_beside(states, place.joint, goals, arm.jitter_us)
        if judged_here:
            failures += found
        else:
            numbers["not_judged"] = found
        return numbers, failures, moves.rows(case, states, arm)

    heard, made = {}, {}                     # {jump: whether it knocked}, {jump: made}

    def between():
        arm.clear_latches()
        arm.compare_clocks()

    def ask_about(but=None):
        """One question for each kind of jump, when the next kind begins or all is over: a jump may be made more than once."""
        for kind in dict.fromkeys(c.split(":")[0] for c in made):
            jumps = [c for c in made if c.startswith(kind + ":") and c not in heard]
            if jumps and kind != but:
                heard.update(dict.fromkeys(jumps, keyboard.yes(ask, KNOCK.format(kind, ", ".join(c.split(":")[1] for c in jumps)))))

    def one_and_ask(case):
        ask_about(but=case.split(":")[0])
        result = one(case)
        made[case] = True
        return result

    def ask_the_last():
        try:
            ask_about()
        except NotDone as exc:
            arm.say(f"  {exc}")

    def finish(summary, _rows):
        summary["notes"] += notes
        for case in made:
            numbers = summary["cases"].get(case)
            if numbers is None or case in summary["not_run"]:
                continue
            numbers["knock"] = heard.get(case)
            if case not in heard:         # a run that was broken off
                summary["not_run"][case] = "nobody was asked whether the arm knocked in it"
            elif heard[case]:
                said = "the operator heard a knock at one of these jumps"
                if judged_here:
                    numbers["failures"].append(said)
                    summary["failures"].append(f"{case}: {said}")
                else:
                    summary["notes"].append(f"{case}: {said}")
        summary["passes"] = bool(judged_here and not summary["failures"] and not summary["not_run"])

    def judged(summary, every_case):
        word = hat_arm.verdict_of(summary, every_case)
        return "no_bar" if word == "pass" and not judged_here else word

    word, summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, tells=tells, one=one_and_ask, between=between, done=ask_the_last, finish=finish,
        judge=judged, tables=moves.tables,
        parameters=dict(parameters(args), acceleration=register, tracker=tracker, planner=verdict["planner"]),
        bar={"peak_times_the_bound": BAR_FACTOR, "past_its_rest_ticks": BAR_PAST_TICKS, "knock": False} if judged_here else {})
    arm.finish_session(ask)
    return word


def parameters(args):
    return {"cases": list(args.cases), "ways_rad": WAYS, "rows_hz": FPS, "running_rad_s": RUN_RAD_S}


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
