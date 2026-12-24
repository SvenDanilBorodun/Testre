# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X6: a stream that ends while the arm is at its fastest (spec B, B17; appendix proofs §2.1, with B4 and B5).

Every joint swings at once, as in B5. At the fastest moment ``relay-stall`` lets the leader's rows stop for a quarter of a second
and go on; ``teleop-loss`` and ``inference-loss`` let the whole computer fall silent. Bars: no joint swings back by more than 3
ticks while nobody speaks; every joint is at rest at most 1.3 times as far on as this arm's own servo needs (``lib/stops.py``); after a
silence the board latches 1.0 s after the last heartbeat, to the cycle; a stall of a quarter second latches nothing. Any image:
prod for what ships today, then the image that is to ship.

    python native/bench/x6_stall_at_speed.py --bench --port COM5 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b4_link_loss as b4  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
import x5_stops as x5  # noqa: E402
from lib import hat_arm, hat_bars, hat_link, keyboard, moves, stops  # noqa: E402
from lib.hat_arm import G, LATCH, N, TICK_US, convert, spec  # noqa: E402

GATE = "X6"
CASES = ("relay-stall", "teleop-loss", "inference-loss")
STALL_S = 0.25
BAR_SWING_TICKS = 3
LOOK_ON_S = b4.STOP_JUDGED_S


def fastest_moment():
    """When the replay runs fastest, by its own path (s): the largest joint speed, away from its ends."""
    def speed(t):
        a, b = hat_arm.replay_pose(t - 0.01), hat_arm.replay_pose(t + 0.01)
        return max(abs(y - x) for x, y in zip(a, b)) / 0.02
    return max((k / 100 for k in range(150, int(hat_arm.REPLAY_S * 100) - 250)), key=speed)


def judge_swing(states, begin, end):
    """How far a joint came back from the farthest point it had reached since the rows stopped (ticks), the worst of six.
    ``begin``, ``end``: board µs."""
    quiet = [f for f in states if begin <= f["board_us"] < end]
    worst = 0
    for j in range(N):
        way = [f["pos"][j] for f in quiet]
        side = 1 if way[-1] >= way[0] else -1
        worst = max(worst, max((x - way[-1]) * side for x in way))
    return worst


def moves_of(case):
    """(what moves in a case, its paths)."""
    if case == "relay-stall":
        return f"every joint swings; at the fastest moment this computer stalls for {STALL_S:g} s, and the arm catches up as fast as it can", \
            [hat_arm.caught_up(fastest_moment(), STALL_S), hat_arm.replay_points()]
    return "every joint swings; at the fastest moment this computer falls silent", [hat_arm.replay_points()]


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("Every joint swings at once for some seconds; at the fastest moment this computer falls silent, and the arm must stop by itself.", "x6", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    register, tracker = hat_arm.acceleration_of(ack), hat_arm.tracker_of(ack)
    servos, verdict = x2.servos_of(args, register)
    arm.bars = servos.bars
    x5.say_unknown(arm, servos)
    arm.compare_clocks()
    if arm.jitter_us > b4.MAX_JITTER_US:
        raise hat_arm.BenchStop(f"the link jitters by {arm.jitter_us} µs: 10 ms cannot be judged on this computer")
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    at_s = fastest_moment()

    def one(case):
        teleop = case != "inference-loss"
        held = arm.state()["goal"]
        arm.must("MODE", mode=G.MODE_TELEOP if teleop else G.MODE_SETPOINT, reserved=0)
        mark, first, begin = arm.mark(), len(arm.sent), arm.clock.now()
        rows = hat_arm.stream_rows(hat_arm.REPLAY_S, begin, teleop=teleop)
        if teleop and tracker:
            rows = with_slopes(rows)
        arm.rows = [r for r in rows if r[0] <= begin + at_s]
        arm.run(at_s)
        last_row = arm.board_time(arm.sent[-1][0])
        numbers, failures = {"stopped_at_s": at_s}, []
        if case == "relay-stall":
            arm.run(STALL_S)
            arm.rows = [r for r in rows if r[0] > arm.clock.now()]
            again = arm.board_time(arm.clock.now())
            arm.run(1.0)
            arm.rows = []
            states = moves.watched(arm, mark)
            arm.must("MODE", mode=G.MODE_HOLD, reserved=0)
            if moves.latched(states):
                failures.append(f"a stall of {STALL_S} s latched {hat_arm.latches(moves.latched(states))}")
            swing = judge_swing(states, last_row, again)
        else:
            beat = arm.board_time(arm.last_heartbeat)
            arm.stall(1.0 + LOOK_ON_S)
            states = hat_arm.newest_motion(arm.ring())
            latch = "teleop_lost" if teleop else "setpoint_lost"
            at = next((i for i, f in enumerate(states) if f["latch_mask"] & LATCH[latch]), None)
            if at is None:
                failures.append(f"no {latch} in the board's memory")
            else:
                numbers["latched_after_us"] = delay = int(states[at]["board_us"] - beat)
                if not -b4.BAR_EARLY_US - arm.jitter_us <= delay - spec.T_LINK_US <= b4.BAR_LATE_US + arm.jitter_us:
                    failures.append(f"{latch} came {delay / 1e6:.4f} s after the last heartbeat")
            numbers["went_on_ticks"], numbers["own_servo_ticks"] = [], []
            swing = 0                     # judged joint by joint
            sent = [(arm.board_time(at), row) for at, row in arm.sent[first:]]
            right = stops.reference_goals(G.MODE_TELEOP if teleop else G.MODE_SETPOINT, held, sent, [f["board_us"] for f in states], tracker)
            stop = next(i for i, f in enumerate(states) if f["board_us"] > last_row)
            for j in range(N):
                one_, found = stops.judge(states, j, stop, [g[j] for g in right], servos, BAR_SWING_TICKS)
                numbers["went_on_ticks"].append(one_["went_on_ticks"])
                numbers["own_servo_ticks"].append(one_["own_servo_ticks"])
                swing = max(swing, one_["swung_back_ticks"])
                failures += found + stops.goals_beside(states, j, [g[j] for g in right], arm.jitter_us)
        numbers["swung_back_ticks"] = swing
        if case == "relay-stall" and swing > BAR_SWING_TICKS:
            failures.append(f"a joint swung back by {swing} ticks while nobody spoke, {BAR_SWING_TICKS} is the most")
        going = [f for f in moves.moving(states) if f["board_us"] <= last_row]
        numbers_, found = hat_bars.follow_failures(going, b4.speeds_of("replay"), register or 254, arm.bars)
        numbers.update(numbers_)
        return numbers, failures + found, moves.rows(case, states, arm)

    def between():
        arm.clear_latches()
        arm.glide_home()
        arm.compare_clocks()

    word, _summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, tells=tells, one=one, between=between, tables=moves.tables,
        finish=lambda summary, _rows: summary["not_run"].update(x5.not_judged(servos, range(N) if set(args.cases) - {"relay-stall"} else ())),
        parameters=dict(parameters(args), acceleration=register, tracker=tracker, planner=verdict["planner"]),
        bar={"swing_back_ticks": BAR_SWING_TICKS, "distance_times_the_own_servo": stops.FACTOR, "latch_us": spec.T_LINK_US,
             "early_us": b4.BAR_EARLY_US, "late_us": b4.BAR_LATE_US})
    arm.finish_session(ask)
    return word


def with_slopes(rows):
    """The relay's rows with the velocity it sends to a board that has the tracker (EMA 0.5 of the readings' differences)."""
    out, slope, before = [], [0.0] * N, None
    for due, fields in rows:
        if before is not None:
            slope = [0.5 * v + 0.5 * (b - a) * 100.0 for v, a, b in zip(slope, before, fields["tick"])]
        before = fields["tick"]
        v_ff = [convert.div_round_half_away(int(v * 1000), 1000) for v in slope]
        ok = convert.slope_refusal(fields["tick"], v_ff, 0, "teleop") is None
        out.append((due, dict(fields, v_ff=v_ff if ok else [0] * N)))
    return out


def parameters(args):
    return {"cases": list(args.cases), "stall_s": STALL_S, "cycle_us": TICK_US}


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
