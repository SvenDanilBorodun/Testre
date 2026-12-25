# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B5: the arm moves on when its computer stalls (spec B, B09; appendix proofs §2 B5, §2.1 X6).

The same 8 s of motion twice over, once as a replay (the whole path is on the board) and once as a 30 Hz SETPOINT
stream (only the row that plays is), each without a stall and with three stalls of the host of 100, 250 and 500 ms.
The error is each joint's goal less its position, cycle by cycle, from the board's own memory.

Proposed bars. Every run, the ones without a stall too: no latch, and every joint follows its goal within what a good
arm's servos lag (``lib/hat_bars.py``: a joint that stands still fails here, whatever the board says). The replay:
every goal is the path's, to the tick, and the p99 error with stalls is at most 1.5 times the one without. The stream:
every goal is its row's for that moment; while no row comes the goal rests at the last row's end
and the arm comes to rest there without swinging back (3 ticks), and once the rows are back for ``CATCH_UP_S`` the
p99 error is again at most 1.5 times the one without. The stream's p99 over the WHOLE run is recorded beside it
and not judged: the rows of the stall are lost, so the arm has their way to catch up, on a perfect board too (3 to
10 times a joint's at 500 ms in simulation, where the replay's is 1.0).

    python native/bench/b5_stall_smoothness.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b4_link_loss as b4  # noqa: E402
from lib import hat_arm, hat_bars, hat_link, keyboard  # noqa: E402
from lib.hat_arm import G, N, STATE_NAME, TICK_US, BenchStop, NotDone, spec  # noqa: E402
from s13c_echo_latency import percentile  # noqa: E402

BAR_RATIO = 1.5
BAR_SWING_TICKS = 3
FLOOR_TICKS = 10                     # an error this small is encoder and rounding: no ratio is taken below it
STALLS_MS = (0, 100, 250, 500)
STALL_AT_S = (2.0, 4.0, 6.0)
CATCH_UP_S = 1.2
MOTIONS = ("replay", "stream")
CASES = tuple(f"{motion}:{ms}" for motion in MOTIONS for ms in STALLS_MS)
HIST_BIN_TICKS = 16
HIST_BINS = 32                       # the last open-ended


def p99(items):
    return [percentile(sorted(e), 99) for e in hat_bars.lags(items)]


def histogram(items):
    out = []
    for e in hat_bars.lags(items):
        row = [0] * HIST_BINS
        for ticks in e:
            row[min(ticks // HIST_BIN_TICKS, HIST_BINS - 1)] += 1
        out.append(row)
    return out


def ratios(with_stalls, without):
    return [round(max(a, FLOOR_TICKS) / max(b, FLOOR_TICKS), 2) for a, b in zip(with_stalls, without)]


def inside(items, begin_us, end_us):
    return [f for f in items if begin_us <= f["board_us"] < end_us]


def swing_back(items, what):
    """How far the joint that did it most came back from the farthest point of its way, in ticks."""
    worst = 0
    for j in range(N):
        way = [f[what][j] for f in items]
        worst = max(worst, min(max(way) - way[-1], max(way) - way[0]), min(way[-1] - min(way), way[0] - min(way)))
    return worst


def judge_stall(items, begin_us, end_us, tracker):
    """One stall of the stream: (how far a joint or its goal swung back, [failures])."""
    rest = inside(items, begin_us + 1e6 / hat_arm.REPLAY_FPS + 2 * TICK_US, end_us - 2 * TICK_US)
    if not rest:
        return 0, ["the board's memory does not hold a stall"]
    failures = []
    if not tracker and any(f["goal"] != rest[0]["goal"] for f in rest):  # the tracker brakes its goal instead
        failures.append("the goal moved on while no row came")
    stalled = inside(items, begin_us, end_us)
    swing = max(swing_back(stalled, "pos"), swing_back(stalled, "goal"))
    if swing > BAR_SWING_TICKS:
        failures.append(f"a joint swung back {swing} ticks")
    return swing, failures


def judge(motion, items, stalls_us, baseline, bars, tracker=False):
    """({numbers}, [failures]) of one run; ``baseline`` is the p99 of the same motion without a stall (None: this is
    it, and it is judged by what a good arm's servos lag, like every other run)."""
    failures = []
    whole = p99(items)
    out = {"p99_ticks": whole, "cycles": len(items), "histogram": histogram(items)}
    if any(b["board_us"] - a["board_us"] > 1.5 * TICK_US for a, b in zip(items, items[1:])) or \
            len(items) < 0.95 * hat_arm.REPLAY_S * 1e6 / TICK_US:
        failures.append("the board's memory does not hold the whole run")
    steady = [f for f in items if motion == "replay" or
              not any(b <= f["board_us"] < e + CATCH_UP_S * 1e6 for b, e in stalls_us)]
    numbers, found = hat_bars.follow_failures(steady, b4.speeds_of("replay"), spec.ACCELERATION_MOVING, bars)
    out.update(numbers)
    failures += found
    if baseline is None:
        return out, failures
    out["p99_ratio"] = ratios(whole, baseline)
    judged = out["p99_ratio"]
    if motion == "stream":
        judged = out["p99_ratio_when_caught_up"] = ratios(p99(steady), baseline)
        out["swing_back_ticks"] = 0
        for begin, end in stalls_us:
            swing, found = judge_stall(items, begin, end, tracker)
            out["swing_back_ticks"] = max(out["swing_back_ticks"], swing)
            failures += found
    if max(judged) > BAR_RATIO:
        said = f"p99 error {max(judged)} times the one without a stall"
        failures.append(hat_bars.Timed(said) if motion == "stream" else said)
    return out, failures


def one_run(arm, motion, stall_ms):
    """(the motion's snapshots, the latches from its begin on, the stalls on the board's clock, its path, the first of
    its rows in ``arm.sent``)."""
    points = hat_arm.replay_points()
    begin, first = arm.clock.now(), len(arm.sent)
    if motion == "replay":
        arm.start(points)
    else:
        arm.must("MODE", mode=G.MODE_SETPOINT, reserved=0)
        begin = arm.clock.now()
        arm.rows = hat_arm.stream_rows(hat_arm.REPLAY_S, begin)
    stalls = []
    for at in STALL_AT_S if stall_ms else ():
        arm.run(begin + at - arm.clock.now())
        gone = arm.clock.now()
        arm.stall(stall_ms / 1000.0)
        if motion == "stream":            # a replay is judged by the board's clock alone
            stalls.append((arm.board_time(gone), arm.board_time(arm.clock.now())))
    arm.run(begin + hat_arm.REPLAY_S - arm.clock.now())
    ring = arm.ring()
    if motion == "stream":
        arm.do("MODE", mode=G.MODE_HOLD, reserved=0)
    ring = hat_arm.newest_motion(ring)
    end = next((i for i, f in enumerate(ring) if STATE_NAME.get(f["kernel_state"]) not in ("moving", "setpoint")),
               len(ring))
    items = ring[:end]
    latched = 0
    for f in ring:
        latched |= f["latch_mask"]
    return items, latched, stalls, points, first


def moves_of(case):
    """(what moves in a case, its paths)."""
    motion, ms = case.split(":")
    if ms == "0":
        return "every joint swings", [hat_arm.replay_points()]
    if motion == "replay":                       # the board has the whole path
        return f"every joint swings; this computer stalls three times for {ms} ms", [hat_arm.replay_points()]
    return f"every joint swings; this computer stalls three times for {ms} ms, and the arm catches up as fast as it can", \
        [*(hat_arm.caught_up(at, int(ms) / 1000) for at in STALL_AT_S), hat_arm.replay_points()]


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(_args):
    return hat_arm.announcement(f"Every joint swings at once, {len(CASES)} times for {hat_arm.REPLAY_S:.0f} s, while this computer stalls for moments. After a stall it may "
                                "catch up with a jerk.", "b5", moves_of, CASES)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    if ack["variant"] not in (G.VARIANT_PROD, G.VARIANT_BENCH):
        raise BenchStop("B5 needs the prod or the bench image")
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))
    baseline = {}

    def one(case):
        motion, ms = case.split(":")
        if motion == "stream":
            arm.need_steady_link()
        if ms != "0" and motion not in baseline:
            raise NotDone(f"it is measured against {motion}:0, which was not done")
        items, latched, stalls, points, first = one_run(arm, motion, int(ms))
        if not items:
            raise BenchStop("the board's memory does not hold the motion")
        numbers, failures = judge(motion, items, stalls, None if ms == "0" else baseline[motion], arm.bars,
                                  tracker=bool(ack["features"] >> G.FEATURES_BIT_TRACKER & 1))
        if latched:
            failures.append(hat_arm.early(f"a latch: {hat_arm.latches(latched)}", latched))
        if ms == "0":
            baseline[motion] = numbers["p99_ticks"]
        if motion == "replay":
            base = items[0]["board_us"]
            path = b4.ticks_of(points)
            wrong = max(b4.max_step(f["goal"], b4.path_goal(path, f["board_us"] - base)) for f in items)
            numbers["goal_error_ticks"] = wrong
            if wrong:
                failures.append(hat_arm.early(f"a goal lay {wrong} ticks beside the path", latched))
        else:
            rows, found = b4.judge_rows(arm, items, first)
            numbers.update(rows)
            failures += found
        return numbers, failures, hat_arm.state_rows(case, items, arm)

    def between():
        arm.clear_latches()
        arm.glide_home()
        arm.compare_clocks()

    verdict, _summary = hat_arm.cases_run(
        "B5", script, arm, args, started_at, ask, parameters=PARAMETERS, cases=CASES, every_case=CASES, tells=tells, one=one, between=between,
        bar={"p99_ratio": BAR_RATIO, "ratio_floor_ticks": FLOOR_TICKS, "swing_back_ticks": BAR_SWING_TICKS,
             "latches": 0, "replay_goal_error_ticks": 0})
    arm.finish_session(ask)
    return verdict


PARAMETERS = {"stalls_ms": list(STALLS_MS), "stall_at_s": list(STALL_AT_S), "catch_up_s": CATCH_UP_S,
              "motion_s": hat_arm.REPLAY_S, "rows_hz": hat_arm.REPLAY_FPS, "hist_bin_ticks": HIST_BIN_TICKS,
              "setpoint_v_ticks_s": list(spec.SETPOINT_V_TICKS_S)}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    return ap.parse_args(argv)


def main(argv=None, opener=None):
    return hat_arm.main(run, parse_args(argv), "B5", __file__, PARAMETERS, opener)


if __name__ == "__main__":
    sys.exit(main())
