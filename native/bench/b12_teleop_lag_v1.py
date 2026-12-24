# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench V1-LAG: how far the V1 follows behind its leader through this computer (spec B, B17; appendix proofs §2).

WAITS FOR THE LEADER ARM. On the slowest Windows 11 laptop there is, this window minimised: three runs of a minute of free
teleoperation, every joint through half a radian at least. The samples are the arm link's own; the analysis is the OMX baseline's
(``teleop_lag.py``). Bar: the median of the joints' lags at most 15 ms above the OMX's (OMX-LAG). Above it the owner decides about
teleoperation on the board itself (O8, ``decisions/O8.json``).

    python native/bench/b12_teleop_lag_v1.py --bench --arm-serial V1-0001 --pc-model "…"
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import teleop_lag  # noqa: E402
from lib import bench_bus, hat_link, keyboard, pair, record, records  # noqa: E402

GATE = "V1-LAG"
RUNS = 3
RUN_S = 60.0
BAR_ABOVE_OMX_MS = 15.0


def baseline(docs):
    """The newest OMX-LAG record that has a median, whatever its rig."""
    found = [d for d in docs if d["gate"] == "OMX-LAG" and d["summary"].get("median_over_joints_ms") is not None]
    return found[-1] if found else None


def judge(summary, omx):
    """(verdict, [failures], the bar in ms)."""
    failures = [f"{name} moved too little to be judged: at least half a radian is needed" for name, j in summary["joints"].items()
                if not j["judged"]]
    if omx is None:
        return ("fail" if failures else "no_bar"), failures, None
    bar = round(omx["summary"]["median_over_joints_ms"] + BAR_ABOVE_OMX_MS, 2)
    if summary["median_over_joints_ms"] is None or summary["median_over_joints_ms"] > bar:
        failures.append(f"the median lag is {summary['median_over_joints_ms']} ms, {bar} is the most (the OMX's and {BAR_ABOVE_OMX_MS:.0f})")
    return ("fail" if failures else "pass"), failures, bar


def analysed(runs):
    """``teleop_lag.analyse`` of [(leader samples, follower samples)], as numpy series."""
    import numpy as np  # noqa: PLC0415
    folded = []
    for leaders, followers in runs:
        one = pair.fold(leaders, followers)
        folded.append(tuple({name: (np.array(t), np.array(x)) for name, (t, x) in side.items()} for side in one))
    return teleop_lag.analyse(folded)


def tables(runs):
    leader, follower = [], []
    for k, (leaders, followers) in enumerate(runs, 1):
        leader += [[k, s.request_mono_ns, s.arrival_mono_ns, s.seq, s.ok_mask, *s.leader_tick, *(round(q, 5) for q in s.action_rad)] for s in leaders]
        follower += [[k, f.arrival_mono_ns, f.board_us, f.cycle, f.latch_mask, *(round(q, 5) for q in f.q_rad), *f.goal_tick] for f in followers]
    six = range(1, 7)
    return {"leader": (["run", "request_mono_ns", "t_mono_ns", "seq", "ok_mask", *(f"tick_id1{i}" for i in six), *(f"action_rad_{i}" for i in six)],
                       leader),
            "follower": (["run", "t_mono_ns", "board_us", "cycle", "latch_mask", *(f"pos_rad_id{i}" for i in six), *(f"goal_tick_id{i}" for i in six)],
                         follower)}


def announcement(_args):
    return pair.announcement("It follows the leader three times for a minute, each after a question of its own.")


def run(link, args, started_at, ask=keyboard.ask, script=__file__):
    keyboard.go(ask, announcement(args).question())
    link.energise()
    runs, ended, why = [], None, []
    try:
        for k in range(RUNS):
            keyboard.go(ask, pair.UNDER_POWER + f"Run {k + 1} of {RUNS}. {pair.FOLLOW}")
            link.teleop()
            link.say(pair.GO + "move the leader for a minute, every joint through half a radian (30 degrees) at least")
            link.forget()
            link.wait(RUN_S)
            if link.still_on() is not None:
                why.append(f"run {k + 1}: {link.still_on()}")
                break
            runs.append((list(link.leaders), list(link.followers)))
            link.client.teleop_off()
            link.wait(0.3)
            link.say(f"  run {k + 1}: {len(link.leaders)} readings of the leader, {len(link.followers)} of the follower")
    except (KeyboardInterrupt, EOFError) as exc:
        ended = exc
    summary = analysed(runs) if runs else {"joints": {}, "median_over_joints_ms": None}
    omx = baseline(records.load(args.records_dir))
    verdict, failures, bar = judge(summary, omx)
    failures += why
    summary.update(failures=failures, runs=len(runs), omx_record=None if omx is None else omx["record_id"], ended_by=None if ended is None else
                   type(ended).__name__)
    if len(runs) < RUNS:
        verdict = "fail" if why else "no_bar"
    folder = record.write_record(
        GATE, script, started_at=started_at, rig=record.rig(args, board="hat_a"), firmware=None,
        parameters={"runs": RUNS, "run_s": RUN_S, "port": args.port}, summary=summary,
        proposed_bar={} if bar is None else {"median_over_joints_ms": bar}, verdict=verdict, raw_tables=tables(runs), notes=args.notes,
        records_dir=args.records_dir)
    for name, j in summary["joints"].items():
        link.say(f"  {name}: {j['lag_ms']} ms")
    link.say(f"{GATE}: median {summary['median_over_joints_ms']} ms, the bar {bar}: {verdict}" + "".join(f"\n  - {f}" for f in failures)
             + f"\nrecord: {folder}")
    if ended is not None:
        raise ended
    link.end(ask)
    return verdict


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    pair.add_arguments(ap)
    return ap.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    bench_bus.require_bench(args)
    started_at = hat_link.utc_now()
    record.preflight(GATE, __file__, started_at=started_at, rig=record.rig(args, board="hat_a"), parameters={}, notes=args.notes,
                     records_dir=args.records_dir)
    try:
        verdict = pair.session(args, lambda link: run(link, args, started_at))
    except (pair.BenchStop, OSError, KeyboardInterrupt, EOFError) as exc:
        print(f"STOPPED: {exc or type(exc).__name__}")
        return 2
    return 1 if verdict == "fail" else 0


if __name__ == "__main__":
    sys.exit(main())
