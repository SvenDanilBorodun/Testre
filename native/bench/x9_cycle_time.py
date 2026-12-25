# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench X9: how long the board's cycle takes when it works hardest (spec B, B17; appendix proofs §2.1; owner,
D-20261223-bench-bars-cycle-and-stream).

The checklist's item ``cycle-time`` plays a path, in which neither the target generator nor the tracker runs. Here the same half
minute runs as a path, as the engine's stream and as a leader's stream, on whatever image is on the board; the one that counts for
the tracker is bench-254t. Bar: at most 3.0 ms, judged in the tenths of a second without a lost reply.

    python native/bench/x9_cycle_time.py --bench --port COM5 --arm-serial V1-0001
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import hil_checklist as hil  # noqa: E402
from lib import hat_arm, hat_link, keyboard  # noqa: E402
from lib.hat_arm import G  # noqa: E402

GATE = "X9"
CASES = ("path", "engine-stream", "leader-stream")
TIMES = 2


def moves_of(case):
    """(what moves in a case, its paths)."""
    return f"every joint swings for {TIMES * hat_arm.REPLAY_S:.0f} seconds", [hat_arm.replay_points()]


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(args):
    return hat_arm.announcement("Every joint swings at once, three times a quarter of a minute.", "x9", moves_of, args.cases)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))

    def one(case):
        health, rows = [], []
        for _ in range(TIMES):
            if case == "path":
                points = hat_arm.replay_points()
                start = arm.start(points, G.TRAJ_PURPOSE_REPLAY)
                mark = arm.mark()
                arm.finish(start, points[-1][1])
            else:
                teleop = case == "leader-stream"
                arm.must("MODE", mode=G.MODE_TELEOP if teleop else G.MODE_SETPOINT, reserved=0)
                arm.rows = hat_arm.stream_rows(hat_arm.REPLAY_S, arm.clock.now(), teleop=teleop)
                mark = arm.mark()
                arm.run(hat_arm.REPLAY_S)
                arm.must("MODE", mode=G.MODE_HOLD, reserved=0)
            health += arm.named("HEALTH", mark)[1:]      # the first one still counts the commands' cycles
        rows = [[case, h["board_us"], h["max_cycle_us"], h["cycle_overruns"], h["bus_missed"], h["bus_corrupt"]] for h in health]
        return *hil.judge_cycles(health), rows

    def between():
        arm.clear_latches()
        arm.glide_home()

    word, _summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=args.cases, every_case=CASES, tells=tells, one=one, between=between,
        tables=lambda rows: {"health": (["part", "board_us", "max_cycle_us", "cycle_overruns", "bus_missed", "bus_corrupt"], rows)},
        parameters=dict(parameters(args), tracker=hat_arm.tracker_of(ack), acceleration=hat_arm.acceleration_of(ack)),
        bar={"cycle_us": hil.BAR_CYCLE_US, "cycle_overruns": 0})
    arm.finish_session(ask)
    return word


def parameters(args):
    return {"cases": list(args.cases), "seconds_a_case": TIMES * hat_arm.REPLAY_S}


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
