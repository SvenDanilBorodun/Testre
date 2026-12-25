# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The two decisions the bench prepares and the owner takes (spec B, B17; owner MD5, OD-E4, OD-E6).

    python native/bench/decisions.py --arm-serial V1-0001            prints them, writes nothing
    python native/bench/decisions.py --arm-serial V1-0001 --write    writes them into native/bench/decisions/

``O8.json``: does teleoperation go through the computer, or on the board itself, and which clock does the relay ship with.
``ACCELERATION.json``: the servo's Acceleration in each of the board's modes.
``STOP_DISTANCE.json``: how many centimetres the claw may run on after a stop at full speed (``x5_stops.STOP_MOST_CM``).

A file holds what the records say (``measured``, ``records``), what follows from it by the written rule (``proposed``, ``why``), what
else has to be true first (``before_it_ships``), and three empty places: ``decided``, ``decided_by``, ``date``. Only the owner fills
them. ``--write`` never touches a file that is decided, and changes no value of the product: the build session does, after the
decision (Rule §2: asked first).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import b12_teleop_lag_v1 as b12  # noqa: E402
import proposed_values as values  # noqa: E402
import x1_planner as x1  # noqa: E402
import x5_stops as x5  # noqa: E402
import x12_leader_noise as x12  # noqa: E402
from lib import bench_bus, records  # noqa: E402
from lib.hat_arm import spec  # noqa: E402

FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "decisions")
KEYS = {"v", "decision", "question", "arm_serial", "measured", "records", "proposed", "why", "otherwise", "before_it_ships", "decided", "decided_by",
        "date"}
OPEN, COMPUTER, BOARD = "open", "through the computer", "on the board"
MODES = {"HOLD": "WRITE_ACCELERATION", "GLIDE": "ACCELERATION_MOVING", "REPLAY": "ACCELERATION_MOVING", "TELEOP": "ACCELERATION_TELEOP",
         "SETPOINT": "ACCELERATION_SETPOINT"}
QUIET_TICKS = 1.0                    # owner MD6: the leader's noise up to which the relay's slope stays as it is


def _draft(decision, question, arm, measured, cited, proposed, why, otherwise, before):
    return {"v": 1, "decision": decision, "question": question, "arm_serial": arm, "measured": measured, "records": sorted(set(cited)),
            "proposed": proposed, "why": why, "otherwise": otherwise, "before_it_ships": before, "decided": None, "decided_by": None, "date": None}


def o8(docs, arm):
    """The draft of ``O8.json``."""
    lag, omx = records.newest(docs, b12.GATE, arm), b12.baseline(docs)
    runs = {tick: records.newest(docs, x12.GATE, arm, relay_tick=tick) for tick in ("timer", "state")}
    soak = records.newest(docs, "B13", arm)
    cited = [d["record_id"] for d in (lag, omx, *runs.values(), soak) if d is not None]
    ours = None if lag is None else lag["summary"].get("median_over_joints_ms")
    theirs = None if omx is None else omx["summary"]["median_over_joints_ms"]
    measured = {"v1_median_lag_ms": ours, "omx_median_lag_ms": theirs, "bar_ms": None if theirs is None else round(theirs + b12.BAR_ABOVE_OMX_MS, 2),
                "relay": {tick: None if d is None else d["summary"].get("relay") for tick, d in runs.items()},
                "soak": None if soak is None else {k: soak["summary"].get(k) for k in ("gaps_over_250_ms", "ports_that_went_away", "hours")}}
    why, teleop, tick, weight = [], OPEN, None, None
    if ours is None or theirs is None:
        why.append("open: V1-LAG needs the leader arm, OMX-LAG the OMX rig")
    elif ours <= measured["bar_ms"]:
        teleop = COMPUTER
        why.append(f"the V1 lags {ours} ms, at most {measured['bar_ms']} are allowed (the OMX's {theirs} and {b12.BAR_ABOVE_OMX_MS:.0f})")
    else:
        teleop = BOARD
        why.append(f"the V1 lags {ours} ms, more than the {measured['bar_ms']} allowed: the owner has to confirm the trigger")
    judged = {k: d for k, d in runs.items() if d is not None and d["verdict_by_script"] != "no_bar" and d["summary"].get("relay")}
    if len(judged) == 2:
        tick, said = x12.which_clock(*((d["summary"]["relay"], d["verdict_by_script"] == "pass") for d in (judged["timer"], judged["state"])))
        why.append(f"the relay's clock: {tick}; {said}")
        still = max(v for d in judged.values() for part in ("rest", "hand") for v in d["summary"][part]["sigma_ticks"])
        weight = 0.5 if still <= QUIET_TICKS else 0.75
        why.append(f"the leader's noise at rest is {still} ticks: the relay's slope keeps {weight} of the old value (0.5 today)")
    else:
        why.append("the relay's clock: open, X12 is needed with both clocks")
    return _draft("O8", "Does teleoperation go through the computer, or on the board itself?", arm, measured, cited,
                  {"teleop": teleop, "relay_tick": tick, "vff_ema": weight}, why,
                  {"on_the_board_gives": ["the computer's delays no longer reach the arm", "teleoperation goes on while Windows is busy"],
                   "on_the_board_costs": ["one leader bus cable with a small 12 V to 6 V step-down, keyed, for every kit; about 0.2 A from the "
                                          "follower's supply", "the leader may be connected only with the 12 V off",
                                          "a firmware branch of its own and its bench (B2d with that cable)"]},
                  ["the owner's word"] + (["the on-board branch (spec B, B17's conditional half), built and benched"] if teleop == BOARD else []))


def acceleration(docs, arm):
    """The draft of ``ACCELERATION.json``."""
    said = values.Said(docs, arm)
    table, cited, why = {}, [], []
    for mode, constant in MODES.items():
        old = getattr(spec, constant)
        found = values.answer(said, constant, old)
        table[mode] = old if found.word == values.KEEP else found.value if found.word == values.CHANGE else None
        cited += found.records
        line = f"{constant}: {found.word}, {found.why}"
        if line not in why:
            why.append(line)
    verdict = x1.judge(said.of("X1"), x1.maximum_of(docs, arm))
    x8 = records.newest(docs, "X8", arm, acceleration=254)
    measured = {"planner": verdict["planner"], "missing_images": verdict["missing_images"], "capped_by_register_85": verdict.get("bounded_by_register") == 85,
                "x8_at_254": None if x8 is None else x8["verdict_by_script"], "today": {m: getattr(spec, c) for m, c in MODES.items()}}
    before = ["the owner's word (Rule §2)"]
    if 254 in table.values():
        before += ["teleoperation's start allows 0.10 rad between the arms once the register is 254 (the arm link's `handover_bound_rad` does)",
                   "a program move in several pieces is joined without a goal jump (owner OD-E6)", "TELEOP and SETPOINT change together (owner MD5)"]
    return _draft("ACCELERATION", "Which Acceleration do the servos get in each of the board's modes?", arm, measured, cited, table, why,
                  {"stays": "50 in every mode: today's, and the safe one"}, before)


def stop_distance(docs, arm):
    """The draft of ``STOP_DISTANCE.json``: nothing is proposed, the number is the owner's (``x5_stops.DECISION``)."""
    said = values.Said(docs, arm)
    found = values.answer(said, "STOP_MOST_CM", None)
    measured = {("after the tracker's brake" if tracker else "after a hold"): {
        c: {k: n.get(k) for k in ("speed_rad_s", "claw_ran_on_cm", "went_on_degrees", "claw_from_the_axis_cm", "computed_cm", "computed_today_cm")}
        for c, (n, _a) in records.cases(said.of("X5", tracker=tracker, acceleration=254)).items() if n.get("claw_ran_on_cm") is not None} for tracker in (False, True)}
    return _draft("STOP_DISTANCE", "How many centimetres may the claw run on after a stop at full speed?", arm, measured, found.records, {"most_cm": None},
                  [f"{found.word}: {found.why}"], {"until_then": "no release may be signed: STOP_MOST_CM stands in unmeasured.json"},
                  [f"the owner's word ({x5.DECISION}), as a decision of its own", "x5_stops.STOP_MOST_CM is that number"])


DRAFTS = {"O8": o8, "ACCELERATION": acceleration, "STOP_DISTANCE": stop_distance}


def problems(doc, docs=None):
    """What is wrong with a decision file ([]: nothing). ``docs``: the records, when they are at hand."""
    if not isinstance(doc, dict) or set(doc) != KEYS or doc.get("v") != 1 or doc.get("decision") not in DRAFTS:
        return [f"a decision has exactly {sorted(KEYS)}"]
    out = []
    if doc["decided"] is None:
        if doc["decided_by"] is not None or doc["date"] is not None:
            out.append("a name or a date without a decision")
        return out
    if not doc["decided_by"] or not isinstance(doc["date"], str) or not re.fullmatch(r"\d{4}-\d\d-\d\d", doc["date"]):
        out.append("a decision needs who took it and when (YYYY-MM-DD)")
    if not isinstance(doc["decided"], dict) or set(doc["decided"]) != set(doc["proposed"]):
        return out + [f"„decided“ has the places of „proposed“: {sorted(doc['proposed'])}"]
    if doc["decision"] == "O8":
        if doc["decided"]["teleop"] not in (COMPUTER, BOARD) or doc["decided"]["relay_tick"] not in ("timer", "state"):
            out.append("teleop is „through the computer“ or „on the board“, relay_tick is timer or state")
        needs = {b12.GATE, "OMX-LAG", x12.GATE}
    elif doc["decision"] == "STOP_DISTANCE":
        most = doc["decided"]["most_cm"]
        if isinstance(most, bool) or not isinstance(most, (int, float)) or not 0 < most < 100:
            out.append("most_cm is a number of centimetres")
        needs = {"X5"}
    else:
        if any(type(v) is not int or not 1 <= v <= 254 for v in doc["decided"].values()):
            out.append("an Acceleration is a whole number from 1 to 254 (0 is no limit at all)")
        if doc["decided"]["TELEOP"] != doc["decided"]["SETPOINT"]:
            out.append("TELEOP and SETPOINT change together (owner MD5)")
        needs = {"X1", "X8"} if any(v != 50 for v in doc["decided"].values()) else set()
    cited = {r.rsplit("-", 2)[0] for r in doc["records"]}
    if needs - cited:
        out.append(f"it rests on no record of {', '.join(sorted(needs - cited))}")
    if docs is not None:
        missing = set(doc["records"]) - {d["record_id"] for d in docs}
        if missing:
            out.append(f"records that are not there: {', '.join(sorted(missing))}")
    return out


@bench_bus.says_why
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arm-serial", required=True)
    ap.add_argument("--records-dir", default=None)
    ap.add_argument("--write", action="store_true", help="write the drafts into native/bench/decisions/")
    ap.add_argument("--folder", default=FOLDER, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    docs, wrong = records.load(args.records_dir), False
    for name, make in DRAFTS.items():
        path, now = os.path.join(args.folder, f"{name}.json"), None
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                now = json.load(fh)
        if now is not None and now.get("decided") is not None:
            found = problems(now, docs)
            wrong = wrong or bool(found)
            print(f"{name}: decided on {now['date']}, left as it is" + "".join(f"\n  - {p}" for p in found))
            continue
        draft = make(docs, args.arm_serial)
        print(json.dumps(draft, indent=2, ensure_ascii=False))
        if args.write:
            os.makedirs(args.folder, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(draft, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            print(f"written: {path}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
