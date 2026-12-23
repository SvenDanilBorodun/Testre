# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B10: the servos' position map ends at tick 4095, and the board keeps the arm away from it (spec B, B09;
appendix proofs §2 B10; VR6 and VR14 through the firmware).

- ``edge-2``, ``edge-3``: the operator lays the limp joint 2 (then 3) on its +π stop, at tick 4056 or beyond.
  ENERGISE must be refused ``edge``, naming that joint, with every servo still off: today's driver, asked with the
  same reading, refuses it too.
- ``clamp``: joint 3 is sent to its full extension (3.1416 rad, tick 4095). The board takes the path and writes no
  goal beyond 3967, the driver's own command clamp to the tick.
- ``truncated-v``: joint 3 runs to that clamp in a straight line and the path ends there without slowing down, at
  1, 2 and 4.36 rad/s (the servos' speed limit, 2840 ticks/s). How far the joint runs past its last goal is
  recorded; it must stay inside the 128 ticks the clamp leaves to the edge.

The wrong-way abort is not among them: it needs a joint that crosses the end of the map between the board's two
reads of one ENERGISE, a few milliseconds apart (41 ticks or more: over 10 rad/s by hand). It stays proven by the
driver's vectors over the full domain and by the soft board (``test_native_kernel_scenarios.py``).

    python native/bench/b10_seam.py --bench --port COM5 --arm-serial V1-0001 --image-sha256 <app sha256>
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b4_link_loss as b4  # noqa: E402
from lib import hat_arm, hat_link  # noqa: E402
from lib.hat_arm import N, STATE_NAME, TICK_US, BenchStop, NotDone, convert, spec  # noqa: E402

EDGE_TICK = spec.TICKS_PER_REV - spec.EDGE_REFUSE_MARGIN_TICKS   # 4056: the first the driver refuses
CLAMP_TICK = spec.TICKS_PER_REV - 1 - spec.GOAL_EDGE_MARGIN_TICKS
MARGIN = spec.GOAL_EDGE_MARGIN_TICKS
ELBOW = 2                                                       # joint 3's index
FULL_EXTENSION_RAD = spec.JOINT_LIMITS_RAD[ELBOW][1]
CLAMP_RAD = convert.tick_to_rad(CLAMP_TICK, spec.JOINT_SIGNS[ELBOW])
CAP_RAD_S = spec.GOAL_SPEED_CAP_STEPS * spec.RAD_PER_TICK
SPEEDS_RAD_S = (1.0, 2.0, round(CAP_RAD_S, 2))
# The upper arm upright and the claw level: the forearm unfolds upwards, clear of the table all the way.
FOLDED = (0.0, 1.5708, 1.4, -1.2792, 0.0, hat_arm.HOME[5])
CASES = ("edge-2", "edge-3", "clamp") + tuple(f"truncated-{v}" for v in SPEEDS_RAD_S)
REST_S = 1.0
TRIES = 3


def judge_edge(sid, tick, driver_refuses, answer, detail, torque_mask):
    """The board against the driver's rule on the same reading."""
    out = {"tick": tick, "driver_refuses": sorted(driver_refuses), "answer": answer, "detail": detail,
           "torque_mask": torque_mask}
    failures = []
    if answer != "edge":
        failures.append(f"the driver refuses servo {sid} at tick {tick}, the board answered {answer}")
    elif detail != sum(1 << (s - 1) for s in driver_refuses):
        failures.append(f"the refusal names mask {detail:#x}, the driver names {sorted(driver_refuses)}")
    if torque_mask:
        failures.append(f"torque mask {torque_mask:#x} after a refused ENERGISE")
    return out, failures


def judge_path(items, waypoints, end_tick):
    """A path of joint 3 toward the edge, from the snapshots of its motion and the rest after it."""
    begin = next((i for i, f in enumerate(items) if STATE_NAME.get(f["kernel_state"]) == "moving"), None)
    if begin is None or items[-1]["board_us"] - items[begin]["board_us"] < waypoints[-1][0] + REST_S * 0.9e6 or \
            any(b["board_us"] - a["board_us"] > 1.5 * TICK_US for a, b in zip(items, items[1:])):
        return {}, ["the board's memory does not hold the motion"]
    items = items[begin:]
    base = items[0]["board_us"]
    farthest_goal = max(f["goal"][ELBOW] for f in items)
    farthest = max(f["pos"][ELBOW] for f in items)
    speed = max(b["pos"][ELBOW] - a["pos"][ELBOW] for a, b in zip(items, items[5:])) * 1e6 / (5 * TICK_US)
    out = {"farthest_goal_tick": farthest_goal, "farthest_tick": farthest, "overshoot_ticks": farthest - end_tick,
           "ticks_left_to_the_edge": spec.TICKS_PER_REV - 1 - farthest, "rests_at_tick": items[-1]["pos"][ELBOW],
           "peak_speed_ticks_s": int(speed)}
    failures = []
    if farthest_goal > CLAMP_TICK:
        failures.append(f"a goal of tick {farthest_goal} was written, beyond the driver's clamp {CLAMP_TICK}")
    wrong = max(b4.max_step(f["goal"], b4.path_goal(waypoints, f["board_us"] - base)) for f in items)
    if wrong:
        failures.append(f"a goal lay {wrong} ticks beside the path the driver would write")
    if items[-1]["goal"][ELBOW] != end_tick:
        failures.append(f"the path ended at tick {items[-1]['goal'][ELBOW]}, not {end_tick}")
    if farthest - end_tick >= MARGIN or min(f["pos"][ELBOW] for f in items) < 0:
        failures.append(f"joint 3 ran {farthest - end_tick} ticks past its goal: the margin to the edge is {MARGIN}")
    return out, failures


def edge_case(arm, sid, ask):
    """The operator parks the joint, the board refuses it. (summary, failures, no raw rows)."""
    if arm.state()["torque_mask"]:
        arm.release(ask)
    for _ in range(TRIES):
        ask(f"The arm is limp. Turn joint {sid} by hand all the way to its +180° stop, support it there and press Enter ")
        arm.run(0.3)
        ticks = {s: t for s, t in zip(hat_arm.IDS, arm.state()["pos"])}
        if ticks[sid] >= EDGE_TICK:
            break
        arm.say(f"joint {sid} stands at tick {ticks[sid]}: {EDGE_TICK} is needed")
    else:
        raise NotDone(f"joint {sid} came to tick {ticks[sid]} only: its stop lies before the edge the guard watches")
    refused = [s for s, _t in arm.driver["edge_parked_joints"](ticks)]
    answer = arm.do("ENERGISE")
    detail = arm.ack["detail"] if arm.ack else None
    mask = arm.state()["torque_mask"]
    if mask:
        arm.do("TORQUE_OFF", mask=hat_arm.ALL_SERVOS, reserved=0)  # it lay there limp a moment ago
    return *judge_edge(sid, ticks[sid], refused, answer, detail, mask), []


def path_case(arm, case, ask):
    arm.play(arm.leg(FOLDED, 3.0))
    held = arm.held()
    if case == "clamp":
        points = arm.leg(FOLDED[:ELBOW] + (FULL_EXTENSION_RAD,) + FOLDED[ELBOW + 1:], 3.0)
    else:
        speed = float(case.split("-")[1])
        ask(f"Joint 3 now unfolds at {speed} rad/s and stops dead. Hand at the 12 V switch, press Enter ")
        end = held[:ELBOW] + [CLAMP_RAD] + held[ELBOW + 1:]
        points = [(held, 0.0), (end, (CLAMP_RAD - held[ELBOW]) / speed)]
    arm.play(points)
    arm.run(REST_S)
    items = arm.ring()
    since = max((i for i in range(1, len(items)) if STATE_NAME.get(items[i]["kernel_state"]) == "moving"
                 and STATE_NAME.get(items[i - 1]["kernel_state"]) == "hold"), default=0)
    numbers, failures = judge_path(items[since:], b4.ticks_of(points), CLAMP_TICK)
    return numbers, failures, hat_arm.state_rows(case, items[since:], arm)


def run(arm, args, started_at, ask=input, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    arm.need_probe_ok()
    arm.compare_clocks()
    ask(hat_arm.READY_QUESTION)
    arm.run(0.2)
    arm.clear_latches()

    def one(case):
        return edge_case(arm, int(case[-1]), ask) if case.startswith("edge") else path_case(arm, case, ask)

    def between():
        """After the last edge case the arm goes back to HOME, which is also the refusal's remedy working."""
        if arm.state()["torque_mask"]:
            arm.glide_home()
        elif not [c for c in args.cases if c.startswith("edge") and c not in done]:
            ask("Turn the joint back by about 10°, lay the arm forward as before a lesson and press Enter ")
            arm.run(0.2)
            arm.ready()

    done = set()

    def one_and_note(case):
        try:
            return one(case)
        finally:
            done.add(case)

    if not any(c.startswith("edge") for c in args.cases):
        between()
    summary, rows = hat_arm.run_cases(arm, args.cases, one_and_note, between)
    verdict = hat_arm.verdict_of(summary, CASES)
    hat_arm.write_record(
        "B10", script, arm, args, started_at, parameters=parameters(args), summary=summary,
        bar={"edge_tick": EDGE_TICK, "goal_clamp_tick": CLAMP_TICK, "overshoot_below_ticks": MARGIN},
        verdict=verdict, tables={"ring": (hat_arm.STATE_HEADER, rows)})
    arm.finish_session(ask)
    return verdict


def parameters(args):
    return {"cases": list(args.cases), "speeds_rad_s": list(SPEEDS_RAD_S), "folded_rad": list(FOLDED), "servos": N}


def main(argv=None, opener=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    ap.add_argument("--cases", type=lambda s: s.split(","), default=list(CASES),
                    help=f"only these (no verdict „pass“ then): {', '.join(CASES)}")
    args = ap.parse_args(argv)
    if not set(args.cases) <= set(CASES):
        ap.error(f"cases are {', '.join(CASES)}")
    return hat_arm.main(run, args, "B10", __file__, parameters(args), opener)


if __name__ == "__main__":
    sys.exit(main())
