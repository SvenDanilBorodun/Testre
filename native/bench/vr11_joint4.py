# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench VR11: joint 4 at both its limits, 110 degrees either way, behind the HAT (spec B, B17; ``docs/v1-hardware-bringup.md`` §6).

By the CAD link 4 passes link 3 with 4.2 mm at +110 degrees; nobody has seen it. The upper arm stands upright; joint 4 goes slowly
(0.3 rad/s) to each limit and waits there while you look. A joint that something blocks stays behind its goal: that fails by
itself. Bars: nothing touches, and the joint rests at its goal as every resting joint does. The same gate can still be run by
hand in Roboter Studio (``vr_checks.py --gate VR11``); this one needs nothing but the HAT.

    python native/bench/vr11_joint4.py --bench --port COM5 --arm-serial V1-0001      (any image)
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from lib import announce, hat_arm, hat_bars, hat_link, keyboard, moves  # noqa: E402
from lib.hat_arm import spec  # noqa: E402

GATE = "VR11"
WRIST = 3
PLACE = moves.Place("4", WRIST, (0.0, 1.5708, 2.2, 0.0, 0.0, 0.3), *spec.JOINT_LIMITS_RAD[WRIST])
NEAR_RAD, SLOW_RAD_S = 1.4, 0.3
CASES = ("plus", "minus")


def gap(text):
    """Millimetres as typed; None for none."""
    try:
        return float(text.strip().lower().replace("mm", "").replace(",", "."))
    except ValueError:
        return None


def moves_of(case):
    """(what moves in a case, its paths)."""
    side = 1 if case == "plus" else -1
    near, end = moves.at(PLACE, side * NEAR_RAD), moves.at(PLACE, PLACE.hi if side > 0 else PLACE.lo)
    return f"joint 4 turns slowly to {side * 110:+d} degrees and waits there", [[(near, 0.0), (end, (PLACE.hi - NEAR_RAD) / SLOW_RAD_S)]]


def tells(case):
    return hat_arm.case_line(moves_of, case)


def announcement(_args):
    return hat_arm.announcement("The upper arm stands upright; joint 4 turns slowly to its ends. There it stands still while you go near and look; it moves on only "
                                "after a question of its own.", "vr11", moves_of, CASES)


def run(arm, args, started_at, ask=keyboard.ask, script=__file__):
    ack = arm.connect()
    arm.say(hat_link.describe_hello(ack))
    arm.compare_clocks()
    ask = arm.asks(ask)
    arm.stand(ask, announcement(args))

    def one(case):
        side = 1 if case == "plus" else -1
        limit = PLACE.hi if side > 0 else PLACE.lo
        moves.go_to(arm, moves.at(PLACE, side * NEAR_RAD))
        states = moves.ramp(arm, PLACE, limit, SLOW_RAD_S, 1.0)
        behind = max(abs(f["goal"][WRIST] - f["pos"][WRIST]) for f in states)
        numbers = {"rests_from_goal_ticks": abs(states[-1]["goal"][WRIST] - states[-1]["pos"][WRIST]), "most_behind_ticks": behind,
                   "tick": states[-1]["pos"][WRIST], "load": states[-1].get("load", [None] * 6)[WRIST]}
        failures = hat_bars.rest_failures(states[-1]["goal"], states[-1]["pos"], arm.bars)
        moves.comes_to_rest(arm)
        numbers["contact"] = keyboard.yes(ask, f"Joint 4 is at {side * 110:+d} degrees and stands still: go near and look, do not touch it. Does anything touch "
                                          "(link 4 and link 3, a cable, the claw)? (y/n) ")
        numbers["gap_mm"] = gap(ask("The smallest gap you see, in mm (a paper sheet is 0.1, the CAD says 4.2 at +110), or Enter: "))
        keyboard.go(ask, announce.again("Joint 4 turns back.", "back"))
        if numbers["contact"]:
            failures.append(arm.sure(f"something touches at {side * 110:+d} degrees"))
        return numbers, failures, moves.rows(case, states, arm)

    def between():
        arm.clear_latches()
        moves.go_to(arm, moves.at(PLACE, 0.0), 2.5)

    word, _summary = hat_arm.cases_run(
        GATE, script, arm, args, started_at, ask, cases=CASES, every_case=CASES, tells=tells, one=one, between=between, tables=moves.tables,
        parameters=parameters(), bar={"contact": False, "rest_ticks": hat_bars.REST_TICKS})
    arm.finish_session(ask)
    return word


def parameters():
    return {"limits_rad": list(spec.JOINT_LIMITS_RAD[WRIST]), "speed_rad_s": SLOW_RAD_S, "by": "the board"}


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    hat_arm.add_arguments(ap)
    return ap.parse_args(argv)


def main(argv=None, opener=None):
    return hat_arm.main(run, parse_args(argv), GATE, __file__, parameters(), opener)


if __name__ == "__main__":
    sys.exit(main())
