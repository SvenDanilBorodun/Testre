# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the records say of every value nobody had measured (``proposed_values.py``), and the two decisions drawn from them
(``decisions.py``). Every entry of ``unmeasured.json`` has a rule, every rule its words; what the records look like is proven by
``test_native_bench_play.py``, which runs the rules on records the real programs wrote."""

from __future__ import annotations

import argparse
import contextlib
import copy
import csv
import gzip
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import loads_of  # noqa: E402 - first: the paths

import b6_collision as b6  # noqa: E402
import decisions  # noqa: E402
import hil_checklist as hil  # noqa: E402
import proposed_values as values  # noqa: E402
import rg_h1_hold_home as rg  # noqa: E402
import unmeasured  # noqa: E402
import x1_planner as x1  # noqa: E402
from lib import moves, record, records, trips  # noqa: E402

ARM = "V1-0001"
KEEP, CHANGE, STOP, DECIDE = values.KEEP, values.CHANGE, values.STOP, values.DECIDE
MISSING, OLDER, FAILED, NOT_RUN, UNANSWERED = values.NO_ANSWER
OLD = {e["constant"]: e["value"] for e in unmeasured.entries()}
SIX = range(1, 7)
_count = [0]


def doc(gate_, summary, verdict="pass", arm=ARM, folder=None, firmware=None, **parameters):
    _count[0] += 1
    k = _count[0]
    return {"gate": gate_, "record_id": f"{gate_}-20261224-{k}", "rig": {"arm_serial": arm}, "firmware": firmware, "folder": folder, "older": None,
            "parameters": parameters, "summary": summary, "verdict_by_script": verdict,
            "started_at": f"2026-12-24T{8 + k // 3600:02d}:{k // 60 % 60:02d}:{k % 60:02d}Z"}


def cases(gate, found, verdict="pass", failures=None, not_run=None, notes=None, more=None, **parameters):
    """A record of a gate that runs cases: ``found`` {case: its numbers}."""
    failures = failures or {}
    return doc(gate, dict({"cases": {c: dict(n, failures=list(failures.get(c, []))) for c, n in found.items()}, "not_run": dict(not_run or {}),
                           "failures": [f"{c}: {f}" for c, fs in failures.items() for f in fs], "notes": list(notes or [])}, **(more or {})), verdict, **parameters)


def hold(load=300, ma=600.0, warm=45, pose="home", grams=0.0, hold_s=120.0, held=None, verdict="pass", part="hold", failures=(), who="3", really=None, **more):
    whole = loads_of(rg.HOLD_POSES[pose], grams if really is None else really)
    for servo in whole.values():
        servo["max_load_permille"] = 90
    whole[who].update(max_load_permille=load, max_current_ma=ma, max_temperature_c=warm)
    return doc("RG-H1", dict({"whole": whole, "held_s": hold_s if held is None else held, "failures": list(failures), "interrupted": False}, **more), verdict,
               part=part, hold_s=hold_s, payload_g=grams, pose={"name": pose, "arm_rad": list(rg.HOLD_POSES[pose])})


TWO_HOURS = dict(hold_s=7200.0, part="both")


def all_holds(at=("stretched", 50), long=None, **odd):
    """C1b's holds, and the two hours, which are the one at HOME without a load; ``odd`` in the one ``at``."""
    return [hold(pose=p, grams=float(g), **(odd if (p, g) == at else {})) for p in ("home", "stretched") for g in (0, 20, 50, 100) if (p, g) != ("home", 0)] + \
        [hold(**dict(TWO_HOURS, **(long or {})))]


def ramps(image, planner="vc", unit=100.0, tau=0.040, trial=None, joints=None, drop=()):
    """X1's record of an image, by the law it is judged by: a ramp's lag is v tau, and v² over twice the acceleration. ``joints``: {joint:
    (share of the unit, tau)} of those that are unlike the rest; ``drop``: joints without a steady ramp."""
    made = {}
    for place in moves.PLACES:
        share, own_tau = (joints or {}).get(place.joint + 1, (1.0, tau))
        steady = []
        for speed in x1.SPEEDS:
            for sign in (1, -1):
                v = sign * speed * moves.PER_RAD
                lag = v * own_tau + (v * abs(v) / (2 * unit * share * (image or 254)) if planner == "vc" else 0.0)
                steady.append({"v": v, "e": lag + sign * 1.5, "sag": 0.0, "sag_rate": 0.0})
        made[f"ramps:{place.name}"] = {"steady": [] if place.joint + 1 in drop else steady}
    return cases("X1", made, acceleration=image, trial=trial, image=f"b1-bench-{image}")


def x1s(**kw):
    return [dump()] + [ramps(i, **kw) for i in x1.IMAGES]


def dump(serial=ARM, servos="arm", size="4MB", who=None, **registers):
    """A register dump; ``who``: only that servo has ``registers``."""
    sound = {"model": 777, "phase": 12, "return_delay": 0, "maximum_acceleration": 254}
    ids = SIX if servos == "arm" else (1,)
    found = {str(i): {**sound, "model": 2825 if servos == "arm" and i in (2, 3) else 777, **(registers if who in (None, i) else {})} for i in ids}
    esp = {"flash-id": {"exit_code": 0, "output": f"Manufacturer: 5e\nDetected flash size: {size}\n"}} if servos == "arm" else {}
    return doc("B9", {"servos": found, "esptool": esp}, "no_bar", arm=serial, servos=servos)


def bus(missed=0, late=60, corrupt=0.0, verdict="pass", first=40, failures=(), shape="4", half="moved_by_hand"):
    row = {"missed": 0, "max_us": 1560, "p50_us": 1500, "corrupt_fraction": 0.0, "t_first_byte_median_us": [40] * 6}
    summary = {c: {str(k): dict(row) for k in range(1, 6)} for c in ("limp", "moved_by_hand")}
    summary[half][shape] = {"missed": missed, "max_us": 1500 + late, "p50_us": 1500, "corrupt_fraction": corrupt, "t_first_byte_median_us": [first] * 6}
    return doc("B1", dict(summary, failures=list(failures)), verdict)


def pull(before=0, after=0, who="6", case="claw_closed", second=True):
    six = {str(i): {"excess_ticks": 0} for i in SIX}
    found = {"claw_closed": {"before": copy.deepcopy(six), "after_pull_in": copy.deepcopy(six), "energised": {"ok": True}},
             "joint2_back_stop": {"before": copy.deepcopy(six), "after_pull_in": copy.deepcopy(six), "energised": {"ok": True}} if second else {"skipped": True}}
    found[case]["before"][who]["excess_ticks"], found[case]["after_pull_in"][who]["excess_ticks"] = before, after
    return doc("PULL-IN", {"cases": found, "not_run": {}}, "no_bar")


def far(speeds=(2840,) * 6, held=20, **kw):
    return cases("X4", {f"far:{j}": {"top_speed_ticks_s": v, "cycles_at_top_speed": held} for j, v in enumerate(speeds, 1)}, acceleration=254, tracker=False, **kw)


def seam(past=30, edge=(), other=()):
    refused = {"answer": "edge", "tick": 4080}
    return cases("B10", {"edge-2": refused, "edge-3": {"tick": 4021, "stop_before_the_edge": True}, "truncated-1.0": {"overshoot_ticks": 9},
                         "truncated-2.0": {"overshoot_ticks": 15}, "truncated-4.36": {"overshoot_ticks": past}},
                 failures={"edge-2": edge, "truncated-2.0": other})


def turned(turns=(230,) * 6, ids=SIX, gate="VR3", verdict="pass", models=None, failures=()):
    return doc(gate, {"moves": [{"joint": k, "moved_id": sid, "delta_ticks": t} for k, (sid, t) in enumerate(zip(ids, turns), 1)], "failures": list(failures),
                      "models": models or {"1": 777, "2": 2825, "3": 2825, "4": 777, "5": 777, "6": 777}}, verdict)


def vr11(plus=False, minus=False, failures=None, by_hand=False):
    if by_hand:
        return doc("VR11", {"contact_plus": plus, "contact_minus": minus, "gap_plus_mm": 4.2}, "fail" if plus or minus else "pass", gate="VR11")
    return cases("VR11", {"plus": {"contact": plus, "gap_mm": 4.2}, "minus": {"contact": minus, "gap_mm": None}}, failures=failures)


def x10(play=1.0, held=0.0, joint=3):
    return cases("X10", {str(j): {"rests_from_its_goal_ticks": play + held if j == joint else 1.0, "held_down_ticks": held if j == joint else 0.2} for j in SIX}, "no_bar")


def x12(late=2000, gap=12_000, verdict="pass", hand=None, tick="timer", **answers):
    still = {"sigma_ticks": [0.4] * 6}
    said = dict({"readings": 69_000, "with_a_servo_missing": 0, "longest_ms": 41.0, "later_than_20_ms": 9, "late_within_2_s_ms": 60.0, "prepare_longest_s": 0.9}, **answers)
    return doc("X12", {"relay": {"p99_9_late_us": late, "p99_9_gap_us": gap, "uneven_share": 0.0005}, "rest": still, "hand": hand or still, "answers": said},
               verdict, relay_tick=tick)


def relays(**kw):
    return [x12(), x12(tick="state", **kw)]


def x3(factor=1.0):
    seen = {"speed_ticks_s": [v / 1.25 * factor for v in OLD["SETPOINT_V_TICKS_S"]], "speed_q8": [v / 1.25 * factor for v in OLD["TRACKER_VQ"]],
            "acceleration_q8": [v / 1.25 * factor for v in OLD["TRACKER_AQ"]], "jerk_q8": [v / 1.25 * factor for v in OLD["TRACKER_JQ"]]}
    return doc("X3", {"envelope": seen})


def x4(tracker=True, failures=None, knock=False):
    return cases("X4", {c: {"top_speed_ticks_s": 2840, "cycles_at_top_speed": 20, "knock": knock if c == "far:3" else False} for c in values.x4.CASES},
                 "fail" if failures else "pass", failures, tracker=tracker, acceleration=254)


def x5(tracker=True, failures=None, cm=8.0, own=120):
    found = {c: {"own_servo_ticks": own if c == "3:2" else 120, "claw_ran_on_cm": None if c.startswith("6") else cm if c == "2:3" else 4.0} for c in values.x5.CASES}
    return cases("X5", found, "fail" if failures else "no_bar", failures, not_run={"the most centimetres": "the owner decides"}, tracker=tracker, acceleration=254)


def fit(share=0.9, rms=2.0):
    return {"sag_share": share, "validation_rms_ticks": rms, "loop": {}, "lag_ms": 40.0}


def x2(share=1.1, joint="3", joints="123456", rms=2.0):
    return doc("X2", {"loops": {j: fit(share if j == joint else 0.9 if j in "234" else 0.0, rms if j == joint else 2.0) for j in joints}, "cases": {}, "not_run": {}},
               "no_bar", trial=None)


def b4(settled=250_000, moved=1, case="replay:unplug", failures=None):
    stop = {"settled_after_us": 240_000, "moved_after_hold_ticks": 0}
    found = {c: dict(stop) for c in values.STOPS if c != "setpoint"}
    found["setpoint"] = {"gap": {"settled_after_us": 240_000, "moved_ticks": 0}, "loss": dict(stop)}
    found[case].update({"settled_after_us": settled, "moved_after_hold_ticks": moved})
    return cases("B4", found, failures=failures)


def x9(most=2100, case="leader-stream", failures=None):
    return [cases("X9", {c: {"max_cycle_us": most if c == case else 2000} for c in values.x9.CASES}, failures=failures, tracker=True),
            cases("HIL", {"cycle-time": {"max_cycle_us": most if case == "cycle-time" else 2000}})]


def x8(acceleration=254, minutes=30.0, warm=44, failures=(), verdict="pass", who="4", silent_ms=(10, 20)):
    servos = {str(j): {"max_temperature_c": warm if str(j) == who else 40} for j in SIX}
    return cases("X8", {"quiet": {"room_db": 31.0}, "motion": {"minutes": minutes, "servos": servos, "silent_ms": list(silent_ms)}}, verdict, {"motion": list(failures)}, more={"noise": {}},
                 acceleration=acceleration)


def loose(**registers):
    return dump("C001-sample", "loose", **dict({"min_voltage_limit": 40, "present_voltage": 60, "max_voltage_limit": 80}, **registers))


def blocked(joint, bits=("overload",), failures=()):
    return doc("B2c", {"blocked_servo": {"status_bits": list(bits)}, "failures": list(failures)}, "fail" if failures else "pass", joint=joint)


def pinch(force=95.0, **more):
    return doc("PF-1", {"point": "claw", "fit": dict({"at_max_torque_limit_n": force, "spread_ok": True}, **more)}, "no_bar", point="claw")


def item(name, numbers=None, failures=()):
    return cases("HIL", {name: numbers or {}}, "fail" if failures else "no_bar", {name: list(failures)})


def updates(longest=380_000, end=900, failures=(), cut=None):
    """P7: the case with four whole updates, and one cut of another day."""
    return cases("P7", {"trials-cut-off": {"longest_flash_operation_us": longest, "end_ms": end}, **({"cut-01": cut} if cut else {})},
                 "fail" if failures else "no_bar", {"trials-cut-off": list(failures)})


def keys(**failures):
    return cases("HIL", {f"boot-key-{m}": {} for m in hil.KEY_MOTIONS}, "fail" if failures else "no_bar", {f"boot-key-{m}": f for m, f in failures.items()})


def dark(tag=33.0, slow=36.0):
    return doc("S-CAM-9", {"tag_lost_at": tag, "slow_at": slow}, "no_bar")


def rtc(cold, warm):
    return [item("idle-across-restart", {"rtc_rate": r}) for r in (cold, warm)]


BLOCKED = [blocked(2), blocked(3)]
HEALTH = ["t_s", "sid", "ok", "load", "current_ma"]


def health(case, above=(100, 110), who=3, sids=SIX):
    """B2b's raw table on the disk: every servo read ten times a second, ``who`` above 1.5 A from one reading to the other."""
    folder = tempfile.mkdtemp(prefix="bench_values_")
    case.addCleanup(shutil.rmtree, folder, True)
    os.makedirs(os.path.join(folder, "raw"))
    with gzip.open(os.path.join(folder, "raw", "health.csv.gz"), "wt", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([HEALTH, *([k / 10, sid, 1, 5, 1600 if sid == who and above[0] <= k < above[1] else 700] for k in range(600) for sid in sids)])
    return folder


def stress(folder=None, volts=118, verdict="pass", seconds=600.0, who="5", failures=()):
    return doc("B2b", {"stress_s": seconds, "servos": {str(j): {"min_voltage_dv": volts if str(j) == who else 119} for j in SIX}, "failures": list(failures)}, verdict,
               folder=folder)


TERMS = {"hang": [0.0, -0.071, -0.079, -0.17, 0.0], "a": [320.0, 210.0, 205.0, 335.0, 320.0], "b": [4.0] * 5, "c": [1.0] * 5, "d": [-3.0] * 5, "theta": [100.0, 118.0, 131.0, 100.0, 100.0], "omega0_rad_s": [0.05] * 5}


def fitted(why=None, verdict="pass", failures=(), arms=("V1-TEST", "V1-TOO"), **other):
    """B6's evaluation of the maps."""
    return doc("B6", {"joints": {str(j + 1): {key: found[j] for key, found in dict(TERMS, **other).items()} for j in range(5)}, "not_taken_over": why, "arms": list(arms),
                      "failures": list(failures)}, "no_bar" if why else verdict, run="fit")


def maps(still=11, lost=2, **more):
    return cases("B6", {case: {"speed_read_at_rest_steps": still, "missed_in_a_row": lost} for case in b6.CASES}, run="maps", **more)


def presses(force=9.5, sank=0.3, climbs=-0.2, **more):
    return cases("B6", {case: {"tripped": True, "touched": True, "force_n": force, "sank_cm": sank, "climbs_cm": climbs} for case in b6.CONTACT_CASES}, run="contact", **more)


def lifts(failures=None, numbers=b6.STOP_NUMBERS):
    return cases("B6", {case: {"tripped": False, "grams": b6.LIFT["grams"], "room_left": 90} for case in b6.LIFT_CASES}, "fail" if failures else "pass", failures, run="lift",
                 stop_numbers=numbers)


def half_hour(soaked=1800.0, failures=(), why=None, numbers=b6.STOP_NUMBERS, gate="B6", touched=0):
    return doc(gate, {"soaked_s": soaked, "false_trips": len(failures), "touched_trips": touched, "failures": list(failures), "cannot_say": why}, "fail" if failures else "no_bar" if why else "pass", run="soak", stop_numbers=numbers)


def trip(run="soak", touched=trips.NOTHING, joints=(2,), numbers=b6.STOP_NUMBERS, grams=0.0, case=None, gate="B6", arm=ARM, theta=250.0):
    """An entry of the list of trips."""
    return doc(trips.GATE, {"joints": list(joints), "theta": [theta] * 5, "touched": touched}, "no_bar", arm=arm, run=run, case=case, grams=grams, stop_numbers=numbers, **{"in": gate})


def legs(**false):
    return doc("X11", {"legs": dict(values.LEGS), "false_trips": dict(dict.fromkeys(values.LEGS, 0), **false)}, "fail" if any(false.values()) else "pass", run="legs")


def sound(case):
    """{constant: the records that answer it} of an arm that is what the design assumes: today's value is right, or the word is ``GOOD``'s."""
    volts = [stress(health(case))]
    return {
        "JOINT_SIGNS": [turned()], "JOINT_LIMITS_RAD": [vr11()], "GOAL_SPEED_CAP_STEPS": [far()], "SEED_SPEED_STEPS": [pull(3, 1)],
        "BOOT_POSITION_TOLERANCE_TICKS": [pull(3, 1)], "EDGE_REFUSE_MARGIN_TICKS": [seam()], "GOAL_EDGE_MARGIN_TICKS": [seam()],
        "STS_ACCEPTED_MODELS": [turned(gate="VR1")], "ARM_MAX_TORQUE": all_holds(), "GRIPPER_MAX_TORQUE": [pinch()], "PROTECTION_CURRENT": all_holds() + BLOCKED,
        "OVERLOAD_TORQUE": all_holds() + BLOCKED, "LEADER_ACCEPTED_MODELS": [loose()], "LEADER_VOLTAGE_RANGE_DV": [loose()],
        "RETURN_DELAY_CHECKED": [dump(), dump("loose-STS3215", "loose", return_delay=250)], "PHASE_EXPECTED": [dump()], "WRITE_ACCELERATION": x1s(),
        "ACCELERATION_MOVING": x1s(), "ACCELERATION_TELEOP": x1s() + [x8(50), x8()], "ACCELERATION_SETPOINT": x1s() + [x8(50), x8()], "A_STOP_TICKS_S2": x1s(),
        "HEALTH_WARN_TEMP_C": all_holds() + [x8(50), x8()], "HEALTH_WARN_CURRENT_RAW": all_holds() + volts, "HEALTH_WARN_CURRENT_US": volts,
        "HEALTH_WARN_VOLTAGE_DV": volts, "GENERATOR_GRACE_US": relays(), "H_TELE_US": relays(), "ANSWER_LATE_S": relays(), "CHECK_PATIENCE_S": relays(), "SETPOINT_V_TICKS_S": [x3()], "TRACKER_VQ": [x3()],
        "TRACKER_AQ": [x3()], "TRACKER_JQ": [x3()], "TRACKER_STOP_AQ": [x5()], "TRACKER_STOP_JQ": [x5()], "TRACKER_NV": [x4(), x5()], "TRACKER_NLIN": [x4(), x5()],
        "BP_BUS_REPLY_MARGIN_US": [bus()], "BP_PROBE_TIMEOUT_US": [bus(), item("brown-out")],
        "LINK_BAUD": [doc("S13c", {"round_trips": 10_000, "lost": 0, "p99_ms": 1.8})], "CONFIG_ESPTOOLPY_FLASHSIZE_4MB": [dump()],
        "CONFIG_ESP_TASK_WDT_TIMEOUT_S": [updates()], "END_DEADLINE_MS": [updates()],
        "UNLOCK_DEADLINE_MS": [item("passthrough-idle", {"unlock_ms": 700})], "BUS_BAUD": [bus()], "HOME_JOINTS_RAD": [hold(**TWO_HOURS)],
        "GRIPPER_OPEN_RAD": [doc("VR16", {"ratio": 0.95})], "STOP_KEY_DEBOUNCE_CYCLES": [keys()], "SILENT_GOAL_TICKS": [x8(50), x8()], "REST_TICKS": [x10()], "SAG_FACTOR": [x2()], "LOOP_LAG_S": x1s(),
        "STILL_S": [b4()], "SETTLE_MOST_S": [b4()], "SETTLES_S": [b4()], "BAR_CYCLE_US": x9(), "RESTART_S": [item("probe-while-booting", {"slowest_answer_s": 0.9, "starts": 20})],
        "BP_IDLE_RTC_PCT": rtc(1.004, 1.012), "DTR_BAR_US": [item("dtr-alone", {"latched_after_us": 31_000})], "STOP_MOST_CM": [x5(False), x5()],
        "DARK_LUMA": [dark()], **{f"COLLISION_{name}": [fitted()] for name in ("A", "B", "C", "D", "OMEGA0_RAD_S")},
        "HANG_TICKS_PER_LOAD": [fitted(), presses()], "COLLISION_THETA": [fitted(), presses(), lifts(), half_hour()], "COLLISION_VELOCITY_GATE_RAD_S": [maps()], "COLLISION_STALE_CYCLES": [maps()], "COLLISION_TAIL_MAX_S": x1s(),
        "COLLISION_SCOPE_COMPILED": [legs()],
    }


# What a sound arm gets where it is not „keep".
GOOD = {"RETURN_DELAY_CHECKED": (CHANGE, True), "PHASE_EXPECTED": (CHANGE, {777: 12, 2825: 12}), "ACCELERATION_TELEOP": (CHANGE, 254),
        "ACCELERATION_SETPOINT": (CHANGE, 254), "STOP_MOST_CM": (DECIDE, None),
        **{f"COLLISION_{name}": (DECIDE, TERMS[key]) for name, key in (("A", "a"), ("B", "b"), ("C", "c"), ("D", "d"), ("OMEGA0_RAD_S", "omega0_rad_s"), ("THETA", "theta"))},
        "HANG_TICKS_PER_LOAD": (DECIDE, TERMS["hang"]),
        "COLLISION_SCOPE_COMPILED": (DECIDE, ["teleop", "program"])}
NONE_AT_ALL = [ramps(i, "none") for i in x1.IMAGES]
# constant: [(records, the word, the value proposed (None: any))], beside ``sound``
TABLE = {
    "JOINT_SIGNS": [([turned((230, -230, 230, 230, 230, 230))], STOP, [1, -1, 1, 1, 1, 1]), ([turned(ids=(1, 3, 2, 4, 5, 6))], STOP, None),
                    ([turned((230, 230, 230))], NOT_RUN, None)],
    "JOINT_LIMITS_RAD": [([vr11(plus=True, failures={"plus": ["touches"]})], STOP, None), ([vr11(by_hand=True)], KEEP, None),
                         ([vr11(minus=True, by_hand=True)], STOP, None), ([vr11(failures={"minus": ["joint 4 rests 90 ticks from its goal"]})], STOP, None),
                         ([cases("VR11", {"plus": {"contact": False}}, not_run={"minus": "the program was ended in it"})], NOT_RUN, None),
                         ([vr11(minus=None)], UNANSWERED, None)],
    "GOAL_SPEED_CAP_STEPS": [([far((2840, 2304, 2204, 2840, 2840, 2840))], CHANGE, 2200), ([far((2840, 1900, 2840, 2840, 2840, 2840), held=3)], UNANSWERED, None),
                             ([far((1900, 1900, 2000, 1900, 1900, 2840), held=3)], UNANSWERED, None), ([x4(tracker=True)], MISSING, None)],
    "SEED_SPEED_STEPS": [([pull(after=9, before=30)], STOP, None), ([pull(second=False)], KEEP, None), ([pull(after=5, before=5, who="2", case="joint2_back_stop")], STOP, None)],
    "BOOT_POSITION_TOLERANCE_TICKS": [([pull(before=OLD["BOOT_POSITION_TOLERANCE_TICKS"] // 2)], KEEP, None), ([pull(before=OLD["BOOT_POSITION_TOLERANCE_TICKS"])], STOP, None)],
    "EDGE_REFUSE_MARGIN_TICKS": [([seam(edge=["it was energised"])], STOP, None),
                                 ([cases("B10", {"edge-2": {"answer": "edge"}}, not_run={"edge-3": "joint 3 was not turned to its stop"})], NOT_RUN, None)],
    "GOAL_EDGE_MARGIN_TICKS": [([seam(past=100)], KEEP, None), ([seam(past=140)], STOP, None), ([seam(other=["a goal lay 9 ticks beside the path"])], FAILED, None)],
    "STS_ACCEPTED_MODELS": [([turned(gate="VR1", models=dict.fromkeys("123456", 1), verdict="fail")], STOP, [1]),
                            ([turned(gate="VR1", verdict="fail", failures=["joint 2: servo 3 moved"])], STOP, None),
                            ([turned(gate="VR1", models={"1": 777, "2": 2825}, verdict="fail")], UNANSWERED, None)],
    "ARM_MAX_TORQUE": [(all_holds(verdict="fail"), STOP, None), (all_holds()[:4], MISSING, None), (all_holds(interrupted=True, held=3.0, verdict="fail"), NOT_RUN, None),
                       (all_holds(held=3.0, verdict="no_bar"), NOT_RUN, None), (all_holds(hold_s=3.0), MISSING, None)],
    "GRIPPER_MAX_TORQUE": [([pinch(280.0)], CHANGE, OLD["GRIPPER_MAX_TORQUE"] // 20 * 10), ([pinch(spread_ok=False)], UNANSWERED, None),
                           ([doc("PF-1", {"point": "claw", "fit": None, "fit_note": "one level"}, "no_bar", point="claw")], UNANSWERED, None),
                           ([doc("PF-1", {"point": "elbow", "fit": {"at_max_torque_limit_n": 9.0}}, "no_bar", point="elbow")], MISSING, None)],
    "PROTECTION_CURRENT": [(all_holds(ma=1700.0) + BLOCKED, STOP, None), (all_holds(), MISSING, None), (BLOCKED, MISSING, None), (all_holds() + BLOCKED[:1], MISSING, None),
                           (all_holds() + [blocked(2, failures=["servo 5 reset or went silent while joint 2 was blocked"]), blocked(3)], STOP, None),
                           (all_holds() + [blocked(2, failures=["joint 2 was not blocked"]), blocked(3)], FAILED, None),
                           (all_holds(long={"ma": 1700.0}) + BLOCKED, STOP, None)],
    "OVERLOAD_TORQUE": [(all_holds(load=620) + BLOCKED, STOP, None), (all_holds() + [blocked(2, bits=()), blocked(3)], STOP, None),
                        (all_holds() + [blocked(2), blocked(3, bits=())], STOP, None)],
    "LEADER_ACCEPTED_MODELS": [([loose(model=1030)], CHANGE, [1030])],
    "LEADER_VOLTAGE_RANGE_DV": [([loose(present_voltage=120)], STOP, None), ([loose(present_voltage=None)], UNANSWERED, None), ([loose(), loose(present_voltage=120)], STOP, None)],
    "RETURN_DELAY_CHECKED": [([dump(return_delay=250)], KEEP, None), ([dump(return_delay=250, who=4)], KEEP, None), ([dump()], MISSING, None),
                             ([dump(return_delay=None, who=4)], UNANSWERED, None), ([dump(), dump("loose-STS3215", "loose")], UNANSWERED, None)],
    "PHASE_EXPECTED": [([dump(phase=13, who=4)], KEEP, None), ([dump(phase=None, who=4)], UNANSWERED, None)],
    "WRITE_ACCELERATION": [([dump(), *NONE_AT_ALL], KEEP, None), (x1s()[:3], NOT_RUN, None), (x1s(joints={3: (0.6, 0.04)}), STOP, None), (x1s(unit=70.0), STOP, None),
                           (x1s(joints={3: (0.85, 0.04)}), KEEP, None), (x1s()[1:], MISSING, None)],
    "ACCELERATION_MOVING": [(x1s()[:2], NOT_RUN, None), (x1s(joints={2: (0.6, 0.04)}), STOP, None)],
    "ACCELERATION_TELEOP": [(x1s() + [x8(50)], MISSING, None), ([dump(), *NONE_AT_ALL], KEEP, None),
                            (x1s() + [x8(50), x8(failures=["4.1 dB(A) louder than at 50, 3 is the most"], verdict="fail")], KEEP, None),
                            (x1s() + [x8(50), x8(minutes=1.0)], NOT_RUN, None), (x1s() + [x8(50, minutes=1.0), x8()], NOT_RUN, None),
                            (x1s() + [x8(50), x8(failures=["round 3: joint 2 lags its goal"], verdict="fail")], FAILED, None), (x1s() + [x8(50), x8(verdict="no_bar")], UNANSWERED, None)],
    "ACCELERATION_SETPOINT": [(x1s()[:4] + [x8(50), x8()], NOT_RUN, None)],
    "A_STOP_TICKS_S2": [([dump(), *NONE_AT_ALL], KEEP, None), ([], MISSING, None), (x1s(joints={3: (0.6, 0.04)}), CHANGE, 3000), (x1s(unit=80.0), CHANGE, 4000),
                        (x1s(joints={3: (0.88, 0.04)}), KEEP, None), (x1s(drop=(3,)), UNANSWERED, None)],
    "HEALTH_WARN_TEMP_C": [(all_holds(long={"warm": 57}) + [x8(50), x8()], CHANGE, 62), (all_holds(long={"warm": 62, "verdict": "fail"}) + [x8(50), x8()], STOP, None),
                           (all_holds()[:-1] + [x8(50), x8()], MISSING, None), (all_holds() + [x8(50), x8(warm=58)], CHANGE, 63), (all_holds() + [x8()], MISSING, None),
                           (all_holds(long={"held": 900.0, "interrupted": True}) + [x8(50), x8()], NOT_RUN, None)],
    "GENERATOR_GRACE_US": [(relays(late=14_200), CHANGE, 15_000), ([x12()], MISSING, None)],
    "H_TELE_US": [(relays(gap=41_000), CHANGE, 45_000), (relays(gap=90_000), STOP, None)],
    "ANSWER_LATE_S": [(relays(longest_ms=70.0), KEEP, 0.1), (relays(longest_ms=71.0), CHANGE, 0.15), (relays(longest_ms=3.0), KEEP, 0.1), (relays(longest_ms=620.0), STOP, None),
                      ([x12()], MISSING, None), (relays(with_a_servo_missing=1), UNANSWERED, None), (relays(readings=9000), NOT_RUN, None)],
    "CHECK_PATIENCE_S": [(relays(late_within_2_s_ms=250.0), KEEP, 0.5), (relays(late_within_2_s_ms=251.0), CHANGE, 0.55), (relays(late_within_2_s_ms=560.0), STOP, None),
                         (relays(prepare_longest_s=1.6), STOP, 0.5), (relays(with_a_servo_missing=2), UNANSWERED, None)],
    "SETPOINT_V_TICKS_S": [([x3(0.5)], CHANGE, None)], "TRACKER_VQ": [([x3(1.5)], CHANGE, None)], "TRACKER_AQ": [([x3(1.4)], CHANGE, None)], "TRACKER_JQ": [([x3(0.6)], CHANGE, None)],
    "TRACKER_STOP_AQ": [([x5(failures={"2:3": ["joint 2 went on for 400 ticks"]})], STOP, None), ([x5(False)], MISSING, None), ([x5(own=None)], UNANSWERED, None)],
    "TRACKER_STOP_JQ": [([x5(failures={"3:1": ["joint 3 swung back by 30 ticks"]})], STOP, None)],
    "TRACKER_NV": [([x4()], MISSING, None), ([x5()], MISSING, None), ([x4(failures={"blend:5": ["it passed its rest by 40 ticks"]}), x5()], STOP, None)],
    "TRACKER_NLIN": [([x4(), x5(failures={"3:1": ["joint 3 swung back by 30 ticks"]})], STOP, None), ([x4(knock=None), x5()], UNANSWERED, None)],
    "BP_BUS_REPLY_MARGIN_US": [([bus(missed=3, verdict="fail", failures=["3 missed replies"])], CHANGE, 2 * OLD["BP_BUS_REPLY_MARGIN_US"]), ([bus(late=495)], CHANGE, 1000),
                               ([bus(verdict="fail", failures=["shape 4: p99 3400 µs"])], FAILED, None)],
    "BP_PROBE_TIMEOUT_US": [([bus()], MISSING, None), ([bus(), item("brown-out", failures=["servo 3 is missing"])], STOP, None), ([bus(first=9000), item("brown-out")], CHANGE, 18_000)],
    "LINK_BAUD": [([doc("S13c", {"round_trips": 10_000, "lost": lost, "p99_ms": p99}, "fail")], w, None) for lost, p99, w in ((2, 1.8, CHANGE), (0, 9.0, STOP))] +
    [([doc("S13c", {"round_trips": 40, "lost": 0, "p99_ms": 1.8})], NOT_RUN, None)],
    "CONFIG_ESPTOOLPY_FLASHSIZE_4MB": [([dump(size="16MB")], KEEP, None), ([dump(size="2MB")], STOP, None), ([dump(size="?")], UNANSWERED, None)],
    "CONFIG_ESP_TASK_WDT_TIMEOUT_S": [([updates(1_400_000)], CHANGE, 3), ([updates(cut={"longest_flash_operation_us": 1_400_000})], CHANGE, 3),
                                      ([updates(cut={"longest_flash_operation_us": None})], KEEP, None), ([updates(failures=["it did not answer"])], FAILED, None)],
    "END_DEADLINE_MS": [([updates(end=2600)], CHANGE, 6000), ([updates(end=5200, failures=["the check of the image took 5.2 s"])], CHANGE, 11000),
                        ([updates(cut={"end_ms": 2600})], CHANGE, 6000), ([cases("P7", {"cut-01": {"end_ms": 900}}, "no_bar")], NOT_RUN, None)],
    "UNLOCK_DEADLINE_MS": [([item("passthrough-idle", {"unlock_ms": 1600})], CHANGE, 4000), ([item("dfu-signature")], NOT_RUN, None)],
    "BUS_BAUD": [([bus(corrupt=3e-4, verdict="fail")], STOP, 500_000), ([bus(verdict="fail", failures=["shape 4: p99 3400 µs"])], FAILED, None)],
    "HOME_JOINTS_RAD": [([hold(verdict="fail", failures=["servo 3"], **TWO_HOURS)], STOP, None), ([hold()], MISSING, None),
                        ([hold(held=3000.0, verdict="fail", interrupted=True, **TWO_HOURS)], NOT_RUN, None)],
    "GRIPPER_OPEN_RAD": [([doc("VR16", {"ratio": 0.8}, "fail")], STOP, None), ([doc("VR16", {"ratio": None}, "fail")], UNANSWERED, None)],
    "STOP_KEY_DEBOUNCE_CYCLES": [([keys(glide=["2 stop_key events for one press"])], CHANGE, 5), ([keys(teleop=["the board did not notice"])], STOP, None),
                                 ([cases("HIL", {"boot-key-glide": {}})], NOT_RUN, None)],
    "SILENT_GOAL_TICKS": [([x8(50, silent_ms=[60]), x8(silent_ms=[30, 310, 900])], KEEP, None), ([x8(50, silent_ms=[60]), x8(silent_ms=[300])], CHANGE, 195),
                          ([x8(50), x8(minutes=2.0)], NOT_RUN, None), ([x8()], MISSING, None)],
    "REST_TICKS": [([x10(play=9.0, held=20.0)], CHANGE, 18), ([x10(play=16.0)], STOP, None), ([x10(play=16.0, joint=6)], STOP, None)],
    "SAG_FACTOR": [([x2(2.5)], KEEP, 2.6), ([x2(2.7)], STOP, None), ([x2(2.7, joint="4")], STOP, None), ([x2(rms=9.0)], UNANSWERED, None),
                   ([x2(2.7, joints="123"), x2(joints="456")], STOP, None), ([x2(joints="12")], NOT_RUN, None), ([x2(2.4), x2(1.2)], KEEP, None)],
    "LOOP_LAG_S": [(x1s(tau=0.09), CHANGE, 0.09), (x1s(tau=0.2), STOP, None), (x1s(joints={3: (1.0, 0.14)}), CHANGE, 0.14), (x1s(joints={3: (1.0, 0.14)}, drop=(3,)), UNANSWERED, None)],
    "STILL_S": [([b4(moved=7)], CHANGE, None), ([cases("B4", {"glide:kill": {"moved_after_hold_ticks": 1}})], NOT_RUN, None)],
    "SETTLES_S": [([b4(settled=400_000)], CHANGE, 0.8), ([b4(settled=1_900_000)], STOP, None)],
    "SETTLE_MOST_S": [([b4(settled=1_200_000)], CHANGE, 2.4), ([b4(settled=1_900_000)], STOP, None),
                      ([b4(settled=None, failures={"replay:unplug": ["the arm did not come to rest within 1.5 s of the hold"]})], STOP, None)],
    "BAR_CYCLE_US": [(x9(3600), STOP, None), (x9(3600, case="cycle-time"), STOP, None), (x9()[:1], MISSING, None),
                     (x9(failures={"path": ["only 3 of 80 tenths of a second without a lost reply"]}), FAILED, None)],
    "RESTART_S": [([item("probe-while-booting", {"slowest_answer_s": 2.2, "starts": 20})], CHANGE, 5.0), ([item("probe-while-booting", {"slowest_answer_s": 0.4, "starts": 3})], NOT_RUN, None)],
    "BP_IDLE_RTC_PCT": [(rtc(1.004, 1.0)[:1], NOT_RUN, None), (rtc(1.01, 1.04), CHANGE, 93), (rtc(1.0, 1.3), STOP, None),
                        ([cases("HIL", {}, not_run={"idle-across-restart": "not needed yet: this firmware has no REBOOT"})], NOT_RUN, None)],
    "DTR_BAR_US": [([item("dtr-alone", {"latched_after_us": 52_000})], CHANGE, 80_000), ([item("dtr-alone", {"latched_after_us": 400_000}, ["400 ms"])], STOP, None),
                   ([item("dtr-alone", {"latched_after_us": 31_000}, ["2 stop_key events for one press"])], FAILED, None)],
    "DARK_LUMA": [([dark(33.0, None)], KEEP, 40), ([dark(41.0, None)], CHANGE, 41), ([dark(20.0, 44.5)], CHANGE, 45), ([dark(20.0, 12.0)], CHANGE, 20)],
    "STOP_MOST_CM": [([x5(False)], MISSING, None), ([x5(False, cm=None), x5()], UNANSWERED, None)],
    "COLLISION_A": [([fitted("the stop's model takes 1.52 kg")], UNANSWERED, None), ([fitted(verdict="fail", failures=["joint 2: θ does not clear"])], FAILED, None), ([maps()], MISSING, None)],
    "HANG_TICKS_PER_LOAD": [([fitted()], DECIDE, None), ([maps()], MISSING, None), ([fitted(), presses(sank=3.4)], STOP, None), ([fitted(), presses(sank=-1.6)], STOP, None),
                            ([fitted(), presses(sank=0.6, climbs=2.1)], STOP, None),            # a hand that let go late: only the second number shows it
                            ([fitted(arms=("V1-TEST",)), presses()], NOT_RUN, None),              # one arm alone is no number for every school
                            ([fitted("the stop's model takes 1.52 kg"), presses()], UNANSWERED, None)],
    "COLLISION_THETA": [([fitted()], MISSING, None), ([fitted(), presses(), lifts()], MISSING, None), ([fitted(), lifts(), half_hour()], MISSING, None),
                        ([fitted(), presses(), half_hour()], MISSING, None),
                        ([fitted(), presses(failures={"tip:2": ["21 N at the claw's tip, 15 is the most"]}), lifts(), half_hour()], STOP, None),
                        ([fitted(), presses(), lifts({"3:1": ["the board's collision stop tripped: joint 3"]}), half_hour()], STOP, None),
                        ([fitted(), presses(), lifts(), half_hour(failures=["1 false trip(s)"])], STOP, None),
                        # tried until it passed: four half hours, and the quiet one is the newest
                        ([fitted(), presses(), lifts(), *(half_hour(failures=["1 false trip(s)"]) for _ in range(3)), half_hour()], STOP, None),
                        # on other numbers: those count no more, and these have no half hour yet
                        ([fitted(), presses(), lifts(), half_hour(failures=["1 false trip(s)"], numbers="0ld"), half_hour()], DECIDE, None),
                        ([fitted(), presses(), lifts(), half_hour(numbers="0ld"), half_hour(gate="X11")], DECIDE, None),          # X11 ran what ships
                        ([fitted(), presses(), lifts(), half_hour(), half_hour(failures=["1 false trip(s)"], gate="X11")], STOP, None),
                        ([fitted(), presses(), lifts(), half_hour(), half_hour(9.0, why="something touched the arm", touched=1)], DECIDE, None),
                        ([fitted(), presses(), lifts(), half_hour(9.0, why="something touched the arm", touched=1)], NOT_RUN, None),
                        ([fitted(), presses(), lifts(), half_hour(9.0, ["1 false trip(s)"], touched=1), half_hour()], STOP, None),
                        ([fitted(), presses(), lifts(), trip(), half_hour()], STOP, None),           # only the list has it: the window was closed
                        ([fitted(), presses(), lifts(), trip(touched="something, as he said"), half_hour()], DECIDE, None),
                        ([fitted(), presses(), lifts(), trip(numbers="0ld"), half_hour()], DECIDE, None),
                        ([fitted(), presses(), lifts(), half_hour(numbers="0ld")], MISSING, None), ([fitted(), presses(), lifts(numbers="0ld"), half_hour()], MISSING, None),
                        ([fitted(), presses(), lifts(), half_hour(300.0, why="5 of 30 minutes")], NOT_RUN, None),
                        ([fitted(), cases("B6", {"tip:1": {"force_n": 9.0}}, not_run={"tip:2": "it was not pressed"}, run="contact"), lifts(), half_hour()], NOT_RUN, None),
                        ([fitted("the stop's model takes 1.52 kg"), presses(), lifts(), half_hour()], UNANSWERED, None)],
    "COLLISION_VELOCITY_GATE_RAD_S": [([maps(still=32)], KEEP, None), ([maps(still=33)], DECIDE, 0.06), ([maps(failures={"0.3:1": ["joint 2: its servo protects itself"]})], FAILED, None)],
    "COLLISION_STALE_CYCLES": [([maps(lost=3)], KEEP, None), ([maps(lost=4)], STOP, None)],
    "COLLISION_TAIL_MAX_S": [(x1s(joints={3: (0.85, 0.04)}), CHANGE, None), ([dump(), *NONE_AT_ALL], KEEP, None), (x1s()[:3], NOT_RUN, None)],
    "COLLISION_SCOPE_COMPILED": [([legs(jog=1)], KEEP, None), ([half_hour()], MISSING, None),
                                 ([doc("X11", {"legs": dict(values.LEGS, replay=12), "false_trips": dict.fromkeys(values.LEGS, 0)}, "no_bar", run="legs")], NOT_RUN, None)],
}
# An oracle of its own, written from the gates' texts and not from the rules: the numbers each value rests on, and one bad reading for each. Every
# single one of them, at every servo, joint and case, must take „keep" (or ``GOOD``) away when it is not there, and the bad one too.
NEEDS = {
    "JOINT_SIGNS": [("VR3", "moves.*.delta_ticks", -230), ("VR3", "moves.*.moved_id", 9)], "JOINT_LIMITS_RAD": [("VR11", "cases.*.contact", True)],
    "GOAL_SPEED_CAP_STEPS": [("X4", "cases.*.top_speed_ticks_s", 2300)], "SEED_SPEED_STEPS": [("PULL-IN", "cases.*.after_pull_in.*.excess_ticks", 5)],
    "BOOT_POSITION_TOLERANCE_TICKS": [("PULL-IN", "cases.*.before.*.excess_ticks", 900)], "EDGE_REFUSE_MARGIN_TICKS": [("B10", "cases.edge-2.answer", "ok")],
    "GOAL_EDGE_MARGIN_TICKS": [("B10", "cases.truncated-*.overshoot_ticks", 140)], "STS_ACCEPTED_MODELS": [("VR1", "models.*", 1030)],
    "ARM_MAX_TORQUE": [("RG-H1", "whole.*.max_load_permille", None)], "GRIPPER_MAX_TORQUE": [("PF-1", "fit.at_max_torque_limit_n", 900.0), ("PF-1", "fit.spread_ok", False)],
    "PROTECTION_CURRENT": [("RG-H1", "whole.*.max_current_ma", 1700.0)], "OVERLOAD_TORQUE": [("RG-H1", "whole.*.max_load_permille", 620), ("B2c", "blocked_servo.status_bits", [])],
    "LEADER_ACCEPTED_MODELS": [("B9", "servos.*.model", 1030)], "LEADER_VOLTAGE_RANGE_DV": [("B9", "servos.*.present_voltage", 120), ("B9", "servos.*.max_voltage_limit", 55)],
    "RETURN_DELAY_CHECKED": [("B9", "servos.*.return_delay", None)], "PHASE_EXPECTED": [("B9", "servos.*.phase", None)],
    "WRITE_ACCELERATION": [("X1", "cases.ramps:5.steady", [])], "ACCELERATION_MOVING": [("B9", "servos.*.maximum_acceleration", None)],
    "ACCELERATION_TELEOP": [("X8", "cases.motion.minutes", 1.0)], "ACCELERATION_SETPOINT": [("X8", "cases.motion.minutes", 1.0)],
    "A_STOP_TICKS_S2": [("B9", "servos.*.maximum_acceleration", None)],
    "HEALTH_WARN_TEMP_C": [("RG-H1", "whole.*.max_temperature_c", 58), ("X8", "cases.motion.servos.*.max_temperature_c", 58), ("X8", "cases.motion.minutes", 2.0)],
    "HEALTH_WARN_CURRENT_RAW": [("RG-H1", "whole.*.max_current_ma", 1450.0)], "HEALTH_WARN_CURRENT_US": [("B2b", "stress_s", 60.0)],
    "HEALTH_WARN_VOLTAGE_DV": [("B2b", "servos.*.min_voltage_dv", 99)], "GENERATOR_GRACE_US": [("X12", "relay.p99_9_late_us", 14_000)],
    "H_TELE_US": [("X12", "relay.p99_9_gap_us", 41_000)],
    "ANSWER_LATE_S": [("X12", "answers.longest_ms", 95.0), ("X12", "answers.with_a_servo_missing", 1), ("X12", "answers.readings", 5000), ("X12", "answers.prepare_longest_s", 1.95)],
    "CHECK_PATIENCE_S": [("X12", "answers.late_within_2_s_ms", 300.0), ("X12", "answers.with_a_servo_missing", 1), ("X12", "answers.readings", 5000),
                         ("X12", "answers.prepare_longest_s", 1.95)], "SETPOINT_V_TICKS_S": [("X3", "envelope.speed_ticks_s.*", 100.0)], "TRACKER_VQ": [("X3", "envelope.speed_q8.*", 100.0)],
    "TRACKER_AQ": [("X3", "envelope.acceleration_q8.*", 10.0)], "TRACKER_JQ": [("X3", "envelope.jerk_q8.*", 1.0)], "TRACKER_STOP_AQ": [("X5", "cases.*.own_servo_ticks", None)],
    "TRACKER_STOP_JQ": [("X5", "cases.*.own_servo_ticks", None)], "TRACKER_NV": [("X4", "cases.*.knock", True)], "TRACKER_NLIN": [("X4", "cases.*.knock", True)],
    "BP_BUS_REPLY_MARGIN_US": [("B1", "*.*.missed", 1), ("B1", "*.*.max_us", 1995)], "BP_PROBE_TIMEOUT_US": [("B1", "*.*.t_first_byte_median_us", [9000] * 6)],
    "LINK_BAUD": [("S13c", "lost", 1), ("S13c", "p99_ms", 9.0), ("S13c", "round_trips", 100)], "CONFIG_ESPTOOLPY_FLASHSIZE_4MB": [("B9", "esptool.flash-id.output", "size: 2MB")],
    "CONFIG_ESP_TASK_WDT_TIMEOUT_S": [("P7", "cases.*.longest_flash_operation_us", 1_100_000)], "END_DEADLINE_MS": [("P7", "cases.*.end_ms", 2_600)],
    "UNLOCK_DEADLINE_MS": [("HIL", "cases.*.unlock_ms", 1_600)], "BUS_BAUD": [("B1", "*.*.corrupt_fraction", 1e-3)],
    "HOME_JOINTS_RAD": [("RG-H1", "held_s", 600.0)], "GRIPPER_OPEN_RAD": [("VR16", "ratio", None)], "REST_TICKS": [("X10", "cases.*.rests_from_its_goal_ticks", 16.0),
                                                                                                                    ("X10", "cases.*.held_down_ticks", 40.0)],
    "SAG_FACTOR": [("X2", "loops.2.sag_share", 2.7), ("X2", "loops.3.sag_share", 2.7), ("X2", "loops.4.sag_share", 2.7)], "LOOP_LAG_S": [("X1", "cases.ramps:5.steady", [])],
    "STILL_S": [("B4", "cases.*.moved_after_hold_ticks", 7), ("B4", "cases.setpoint.gap.moved_ticks", 7), ("B4", "cases.setpoint.loss.moved_after_hold_ticks", 7)],
    "SETTLE_MOST_S": [("B4", "cases.*.settled_after_us", 1_300_000), ("B4", "cases.setpoint.gap.settled_after_us", 1_300_000)],
    "SETTLES_S": [("B4", "cases.*.settled_after_us", 1_300_000), ("B4", "cases.setpoint.gap.settled_after_us", 1_300_000)],
    "BAR_CYCLE_US": [("X9", "cases.*.max_cycle_us", 3600), ("HIL", "cases.*.max_cycle_us", 3600)],
    "RESTART_S": [("HIL", "cases.*.slowest_answer_s", 2.2), ("HIL", "cases.*.starts", 2)], "BP_IDLE_RTC_PCT": [("HIL", "cases.*.rtc_rate", 1.3)],
    "DTR_BAR_US": [("HIL", "cases.*.latched_after_us", 90_000)], "STOP_MOST_CM": [("X5", "cases.*.claw_ran_on_cm", None)], "STOP_KEY_DEBOUNCE_CYCLES": [],
    "SILENT_GOAL_TICKS": [("X8", "cases.motion.silent_ms", [50, 60, 70]), ("X8", "cases.motion.minutes", 2.0)],
    "DARK_LUMA": [("S-CAM-9", "tag_lost_at", 60.0)],
    **{f"COLLISION_{name}": [("B6", f"joints.*.{key}", None)] for name, key in (("A", "a"), ("B", "b"), ("C", "c"), ("D", "d"), ("OMEGA0_RAD_S", "omega0_rad_s"))},
    "HANG_TICKS_PER_LOAD": [("B6", "joints.*.hang", None), ("B6", "cases.*.sank_cm", 4.0), ("B6", "cases.*.climbs_cm", 1.4)],
    "COLLISION_THETA": [("B6", "joints.*.theta", None), ("B6", "cases.tip:*.force_n", None), ("B6", "soaked_s", 600.0)],
    "COLLISION_VELOCITY_GATE_RAD_S": [("B6", "cases.*.speed_read_at_rest_steps", 40)], "COLLISION_STALE_CYCLES": [("B6", "cases.*.missed_in_a_row", 5)],
    "COLLISION_TAIL_MAX_S": [("X1", "cases.ramps:5.steady", [])], "COLLISION_SCOPE_COMPILED": [("X11", "legs.*", 3), ("X11", "false_trips.*", 1)],
}


def leaves(tree, pattern):
    """[(the container, the key)] of everything ``pattern`` names in ``tree``; a ``*`` is any key, a ``word-*`` any that begins so."""
    found = [(None, None, tree)]
    for part in pattern.split("."):
        out = []
        for _box, _key, node in found:
            keys_ = range(len(node)) if isinstance(node, list) else list(node) if isinstance(node, dict) else ()
            out += [(node, k, node[k]) for k in keys_ if part == "*" or str(k) == part or part.endswith("*") and str(k).startswith(part[:-1])]
        found = out
    return [(box, key) for box, key, _node in found]


class Rules(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sound = {}

    def setUp(self):
        self.sound = sound(self)

    def one(self, constant, docs):
        return values.answer(values.Said(docs, ARM), constant, OLD[constant])

    def test_every_entry_has_a_row_and_every_row_an_entry(self):
        self.assertEqual(set(values.RULES), set(OLD))
        for constant, rule in values.RULES.items():
            self.assertTrue(rule.gates and rule.field and rule.rule and rule.otherwise, constant)
        self.assertEqual({e["constant"]: e["bench"] for e in unmeasured.entries()}, {c: ", ".join(r.gates) for c, r in values.RULES.items()},
                         "unmeasured.json names the gates its rule reads")
        for table in (self.sound, NEEDS):
            self.assertEqual(set(table), set(OLD))

    def good(self, constant):
        return GOOD.get(constant, (KEEP, None))

    def test_a_sound_arm(self):
        for constant, docs in self.sound.items():
            word, value = self.good(constant)
            found = self.one(constant, docs)
            with self.subTest(constant=constant):
                self.assertEqual(found.word, word, found)
                self.assertTrue(found.records)
                if value is not None:
                    self.assertEqual(found.value, value)

    def test_the_table(self):
        for constant, rows in TABLE.items():
            for k, (docs, word, value) in enumerate(rows):
                with self.subTest(constant=constant, row=k, expected=word):
                    found = self.one(constant, docs)
                    self.assertEqual(found.word, word, found)
                    if value is not None:
                        self.assertEqual(found.value, value)
                    if word in (CHANGE, STOP):
                        self.assertTrue(found.records, "it names the record it comes from")
                        json.dumps(found.value)

    def test_a_touched_half_hour_is_none_of_the_quiet_ones(self):
        """He signs on this sentence."""
        docs = [fitted(), presses(), lifts(), half_hour(9.0, why="something touched the arm", touched=1), half_hour(), half_hour(gate="X11")]
        why = self.one("COLLISION_THETA", docs).why
        self.assertIn("2 half hours and the lifts with 200 g in the claw ran with the numbers the board has now. With nothing touching the arm it never tripped.", why)

    def test_he_reads_every_trip_with_nothing_touching_the_arm(self):
        """Whatever numbers it had, whichever arm, however often the same thing was quiet since, and from before the arm was changed. Not the presses: those are its work."""
        before = trip(numbers="0ld")
        before["older"] = "measured before the arm was changed: servo 3"
        lost = [before, trip(numbers="0ld", gate="X11", joints=(3,)), trip("lift", None, case="3:1", grams=200.0, joints=(3, 4)), trip("soak", numbers="0ld", arm="V1-0002")]
        docs = [fitted(), presses(), *lost, trip("contact", "the gauge, 7 N", case="tip:1"), lifts(), half_hour(), half_hour(gate="X11")]
        found = self.one("COLLISION_THETA", docs)
        self.assertEqual(found.word, DECIDE)
        self.assertIn("WITH NOTHING TOUCHING THE ARM IT TRIPPED 4 TIMES, and nothing done since takes that back: ", found.why)
        self.assertNotIn("never tripped", found.why)
        now = found.value
        for words in (f"arm {ARM}, the half hour: joint 2, θ 250 then and " + f"{now[1]:g} now", "the lift 3:1 with 200 g in the claw: joint 3, θ 250 then and " + f"{now[2]:g} now; joint 4",
                      "arm V1-0002, the half hour"):
            self.assertIn(words, found.why)
        self.assertNotIn("the press", found.why)
        self.assertIn("WITH NOTHING TOUCHING THE ARM IT TRIPPED 1 TIME, ", self.one("COLLISION_THETA", [fitted(), presses(), lifts(), trip(), half_hour()]).why, "also when it says stop")

    def answers(self, constant, docs, but):
        """The word must not be the one of a sound arm any more."""
        found = self.one(constant, docs)
        self.assertNotEqual((found.word, found.word == CHANGE and found.value), (self.good(constant)[0], self.good(constant)[0] == CHANGE and self.good(constant)[1]),
                            f"{constant} after {but}: {found}")
        return found

    def test_without_one_of_its_gates_no_value_is_kept(self):
        for constant, docs in self.sound.items():
            for gate in values.RULES[constant].gates:
                with self.subTest(constant=constant, without=gate):
                    self.assertTrue(any(d["gate"] == gate for d in docs), "the sound arm has it")
                    found = self.answers(constant, [d for d in docs if d["gate"] != gate], f"{gate} was taken away")
                    self.assertEqual(found.word, MISSING, found)

    def test_what_was_not_measured_keeps_nothing(self):
        """Every record of a gate that has cases, with each of its cases held up three times; one after the other."""
        tried = 0
        for constant, docs in self.sound.items():
            for gate in {d["gate"] for d in docs if d["summary"].get("cases")} & set(values.RULES[constant].gates):
                held = copy.deepcopy(docs)
                for d in held:
                    if d["gate"] == gate and d["summary"].get("cases"):
                        names = list(d["summary"]["cases"])
                        d["summary"].update(cases={c: {"failures": []} for c in names}, not_run={c: "NOT MEASURED (3 of 3 tries): it stood still" for c in names}, not_measured=names)
                        d["verdict_by_script"] = "no_bar"
                with self.subTest(constant=constant, gate=gate):
                    self.answers(constant, held, f"{gate} was not measured")
                    tried += 1
        self.assertGreater(tried, 20)

    def test_a_number_that_is_not_there_or_wrong_keeps_nothing(self):
        """``NEEDS``: at every servo, joint and case alone."""
        tried = 0
        for constant, needed in NEEDS.items():
            for gate, pattern, bad in needed:
                for which, one in enumerate(self.sound[constant]):
                    if one["gate"] != gate:
                        continue
                    for at in range(len(leaves(one["summary"], pattern))):
                        if gate == "X1" and one["parameters"]["acceleration"] not in (50, 254):
                            continue                    # the other two images only confirm what these two say
                        for value in ("gone", None, float("nan"), bad) if bad != [] else ("gone", None, bad):
                            docs = copy.deepcopy(self.sound[constant])
                            box, key = leaves(docs[which]["summary"], pattern)[at]
                            if value == "gone":
                                if isinstance(box, list):
                                    continue
                                del box[key]
                            elif value is None and box[key] is None:
                                continue                # what the sound arm lacks too: joint 6 has no centimetres
                            else:
                                box[key] = value
                            if constant == "STOP_MOST_CM" and str(self.case_of(docs[which], box)).startswith("6"):
                                continue
                            with self.subTest(constant=constant, gate=gate, pattern=pattern, at=at, value=str(value)):
                                self.answers(constant, docs, f"{gate} {pattern}[{at}] = {value}")
                                tried += 1
        self.assertGreater(tried, 700)

    @staticmethod
    def case_of(one, box):
        return next((c for c, n in one["summary"].get("cases", {}).items() if n is box), None)

    def test_after_the_arm_was_changed_nothing_is_kept(self):
        """The board's own bench and the loose servos have nothing to do with this arm."""
        for constant, docs in self.sound.items():
            if constant in ("CONFIG_ESP_TASK_WDT_TIMEOUT_S", "END_DEADLINE_MS", "LEADER_ACCEPTED_MODELS", "LEADER_VOLTAGE_RANGE_DV"):
                continue
            with self.subTest(constant=constant):
                changed = [*copy.deepcopy(docs), doc(records.CHANGED, {"what": "servo 3 replaced"}, "no_bar")]
                found = self.answers(constant, records.marked(changed), "a servo was replaced")
                self.assertEqual(found.word, OLDER, found)
                self.assertIn("servo 3 replaced", found.why)

    def test_another_servo_in_the_dump_is_a_change_too(self):
        docs = [dump(), *[ramps(i) for i in x1.IMAGES], dump(phase=9, who=3, homing_offset=77)]
        found = self.one("WRITE_ACCELERATION", records.marked(docs))
        self.assertEqual(found.word, OLDER, found)
        self.assertIn("servo 3 phase", found.why)
        again = records.marked([dump(), *[ramps(i) for i in x1.IMAGES], dump(present_voltage=121)])
        self.assertEqual(self.one("WRITE_ACCELERATION", again).word, KEEP, "the voltage of the day is no other servo")

    def test_an_older_build_says_nothing_of_the_new_one(self):
        def built(commit, sha, most=2000):
            return [dict(d, parameters=dict(d["parameters"], image="b1-bench-254t" if d["gate"] == "X9" else "b1", git_sha=commit),
                         firmware={"variant": "prod", "build_number": 1, "sha256": sha}) for d in x9(most)]
        self.assertEqual(self.one("BAR_CYCLE_US", built("aa", "1")).word, KEEP)
        new = built("bb", "2")
        found = self.one("BAR_CYCLE_US", built("aa", "1") + new[:1] + [dict(new[1], summary=dict(new[1]["summary"], cases={}, not_run={"cycle-time": "ended"}))])
        self.assertEqual(found.word, NOT_RUN, found)
        self.assertEqual(self.one("BAR_CYCLE_US", built("aa", "1", 3600) + new).word, KEEP, "the build that was repaired is the one that counts")
        self.assertEqual(self.one("BAR_CYCLE_US", built("aa", "1") + built("aa", "9", 3600)).word, STOP, "two builds of one commit are two builds")

    def test_the_maps_outlive_the_images_that_are_built_from_them(self):
        """What the servos' loads say in 200 poses is true of the arm, and so are B6's presses, which the numbers are reckoned from; X11's are true of the image
        they ran on."""
        def ran(one, commit, **more):
            return dict(copy.deepcopy(one), parameters=dict(one["parameters"], image="b1-bench-50", git_sha=commit, **more), firmware={"variant": "bench", "build_number": 1, "sha256": commit})

        def b6_says(*argv):
            return {k: v for k, v in b6.parameters(b6.parse_args([*argv, "--port", "x", "--arm-serial", "V1-TEST"])).items() if k == "true_of"}
        docs = records.marked([ran(maps(), "aa", **b6_says("maps")), ran(presses(), "aa", **b6_says("contact")), ran(presses(), "aa", **b6_says("contact", "--gate", "X11")),
                               ran(x9()[0], "bb")])
        self.assertEqual([bool(d["older"]) for d in docs], [False, False, True, False])
        changed = records.marked([ran(maps(), "aa", **b6_says("maps")), doc(records.CHANGED, {"what": "servo 3 replaced"}, "no_bar")])
        self.assertTrue(changed[0]["older"], "but not another arm")

    def test_a_joint_x1_has_no_answer_for_keeps_nothing(self):
        """Whatever else a value rests on: with one joint untold, none of X1's values is kept or changed."""
        rests = [c for c, rule in values.RULES.items() if "X1" in rule.gates]
        self.assertIn("ACCELERATION_SETPOINT", rests)
        for constant in rests:
            for joint in (1, 3, 6):
                with self.subTest(constant=constant, joint=joint):
                    beside = [d for d in self.sound[constant] if d["gate"] not in ("X1", "B9")]
                    self.assertIn(self.one(constant, x1s() + beside).word, (KEEP, CHANGE))
                    found = self.one(constant, x1s(drop=(joint,)) + beside)
                    self.assertIn(found.word, values.NO_ANSWER, found)
                    self.assertIn(f"joint(s) {joint}", found.why)

    def test_a_payload_that_was_not_there_is_not_measured(self):
        """The grams of a record come from the command line; whether the bag was on, the loads say."""
        self.assertEqual(self.one("ARM_MAX_TORQUE", all_holds()).word, KEEP)
        for at, really, says in ((("home", 100), 0.0, "100 g make the loads of joints 2 to 4 rise by 200 per mille together, they rose by 0: was that bag on the claw?"),
                                 (("stretched", 50), 0.0, "they rose by 0"), (("stretched", 50), 100.0, "was that bag on the claw?")):
            with self.subTest(at=at, really=really):
                found = self.one("ARM_MAX_TORQUE", all_holds(at=at, really=really))
                self.assertEqual(found.word, MISSING, found)
                self.assertIn("not measured: ", found.why)
                self.assertIn(says, found.why)

    def test_now_is_the_commit_that_ran_last_whatever_the_image_was_called(self):
        """X1 on the bench images of build a; then the checklist signs prod of build b off: what a said about the servos is older. It stays so
        while only one of the four images has run again."""
        def built(docs, commit):
            return [dict(d, parameters=dict(d["parameters"], image=f"b1-{d['gate']}-{d['parameters'].get('acceleration')}", git_sha=commit * 20),
                         firmware={"variant": "bench", "build_number": 1, "sha256": commit * 32}) if d["gate"] != "B9" else d for d in docs]
        a = built(x1s(), "aa")
        rests_on_x1 = [c for c, rule in values.RULES.items() if rule.gates == ("X1", "B9")]
        self.assertGreater(len(rests_on_x1), 3)
        for constant in rests_on_x1:
            with self.subTest(constant=constant):
                self.assertEqual(self.one(constant, a).word, KEEP)
                b = built([cases("HIL", {})], "bb")
                found = self.one(constant, a + b)
                self.assertEqual(found.word, OLDER, found)
                self.assertIn("another build of the firmware (aaaaaaaa); the one that ran last is bbbbbbbb", found.why)
                again = built([d for d in x1s() if d["gate"] == "X1"], "bb")
                self.assertIn(self.one(constant, a + b + again[:1]).word, values.NO_ANSWER, "one image of the new build is not four")
                self.assertEqual(self.one(constant, a + b + again).word, KEEP)
        other = built([cases("HIL", {})], "bb")[0]
        other["rig"] = {"arm_serial": "V1-0002"}
        self.assertEqual(self.one("A_STOP_TICKS_S2", [*a, other]).word, KEEP, "another arm's board says nothing of this one")

    def test_the_newest_run_decides_and_a_failed_one_keeps_nothing(self):
        for constant, docs in self.sound.items():
            for gate in values.RULES[constant].gates:
                old = [d for d in docs if d["gate"] == gate][-1]
                new = copy.deepcopy(old)
                again = doc(gate, new["summary"], "fail", arm=old["rig"]["arm_serial"], folder=old["folder"], **new["parameters"])
                again["summary"]["failures"] = ["something else went wrong"]
                for numbers in again["summary"].get("cases", {}).values():
                    if isinstance(numbers, dict):
                        numbers["failures"] = ["something else went wrong"]
                if gate in ("B9", "X12", "PULL-IN") or constant in ("GOAL_SPEED_CAP_STEPS", "WRITE_ACCELERATION", "ACCELERATION_MOVING", "A_STOP_TICKS_S2", "LOOP_LAG_S", "COLLISION_TAIL_MAX_S",
                                                                    "STILL_S", "SETTLE_MOST_S", "SETTLES_S", "STOP_MOST_CM", "HEALTH_WARN_TEMP_C") or \
                        constant in ("LINK_BAUD", "JOINT_SIGNS") or (constant, gate) in (("ACCELERATION_TELEOP", "X1"), ("ACCELERATION_SETPOINT", "X1")):
                    continue                          # no bar, or the number is the answer whatever else failed (NEEDS holds that number)
                with self.subTest(constant=constant, failed=gate):
                    self.answers(constant, [*docs, again], f"a newer {gate} failed")

    def test_the_warnings_from_the_stress(self):
        self.assertEqual(self.one("HEALTH_WARN_CURRENT_US", [stress(health(self, (100, 220)))]).value, 24_000_000)
        self.assertEqual(self.one("HEALTH_WARN_CURRENT_US", [stress(health(self, sids=(1, 2, 3, 4, 5)))]).word, UNANSWERED, "servo 6 was never read")
        self.assertEqual(self.one("HEALTH_WARN_CURRENT_RAW", [*all_holds(ma=1700.0), *self.sound["HEALTH_WARN_VOLTAGE_DV"]]).word, STOP)
        found = self.one("HEALTH_WARN_CURRENT_RAW", [*all_holds(ma=1450.0), *self.sound["HEALTH_WARN_VOLTAGE_DV"]])
        self.assertEqual((found.word, found.value), (CHANGE, 246))
        for volts, verdict, word in ((OLD["HEALTH_WARN_VOLTAGE_DV"], "pass", STOP), (99, "fail", STOP), (118, "fail", FAILED)):
            self.assertEqual(self.one("HEALTH_WARN_VOLTAGE_DV", [stress(volts=volts, verdict=verdict)]).word, word)
        self.assertEqual(self.one("HEALTH_WARN_VOLTAGE_DV", [stress(), stress(volts=99, verdict="fail")]).word, STOP, "the supply of today, not the one of before")

    def test_nothing_measured_is_missing_and_another_arms_records_are_not_this_ones(self):
        every = [dict(copy.deepcopy(d), rig={"arm_serial": "V1-OTHER"}) for docs in self.sound.values() for d in docs
                 if not d["rig"]["arm_serial"].startswith(("C0", "loose"))]
        for docs in ([], every):
            for entry, _rule, found in values.propose(docs, ARM):
                self.assertEqual(found.word, MISSING, (entry["constant"], found))

    def test_a_record_that_lacks_a_field_opens_its_value_and_no_other(self):
        broken = doc("VR16", {"ratio": "0.95"})
        found = {e["constant"]: p for e, _r, p in values.propose([broken, doc("PULL-IN", {}), *x1s()], ARM)}
        self.assertEqual((found["GRIPPER_OPEN_RAD"].word, found["SEED_SPEED_STEPS"].word), (UNANSWERED, UNANSWERED))
        self.assertIn("does not hold what the rule reads", found["SEED_SPEED_STEPS"].why)
        self.assertEqual(found["WRITE_ACCELERATION"].word, KEEP)
        with self.assertRaises(KeyError, msg="an entry without a rule is this program's defect"):
            values.propose([], ARM, [{"constant": "NEW", "value": 1}])

    def test_the_list_puts_a_stop_first_and_changes_nothing(self):
        with open(unmeasured.PATH, "rb") as fh:
            before = fh.read()
        said = values.lines(values.propose([turned((-230,) * 6), far((2204,) * 6), x5(False), x5()], ARM))
        self.assertTrue(said[0].startswith("STOP       JOINT_SIGNS"))
        self.assertIn("until then: do not energise", said[2])
        self.assertTrue(any(line.startswith("change     GOAL_SPEED_CAP_STEPS = 2840 -> 2200") for line in said))
        decide = next(k for k, line in enumerate(said) if line.startswith("decide     STOP_MOST_CM"))
        self.assertIn("8 cm after a hold (joint 2) and 8 cm after the tracker's brake (joint 2)", said[decide + 1])
        self.assertIn("no release until then", said[decide + 1])
        self.assertIn(f"{len(OLD)} values: 2 kept, ", said[-1])
        self.assertIn("1 to decide, 1 to change, 1 STOP. Nothing was changed", said[-1])
        with open(unmeasured.PATH, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_the_program_itself(self):
        folder = tempfile.mkdtemp(prefix="bench_values_")
        self.addCleanup(shutil.rmtree, folder, True)
        args = argparse.Namespace(arm_serial=ARM, supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains", notes="")
        for ratio in (0.95, 0.95):
            written = record.write_record("VR16", values.__file__, started_at="2026-12-24T08:00:00Z", rig=record.rig(args), firmware=None, parameters={},
                                          summary={"ratio": ratio}, proposed_bar={}, verdict="pass", raw_tables={"moves": (["a"], [[1]])}, records_dir=folder)
        (raw,) = os.listdir(os.path.join(written, "raw"))
        with open(os.path.join(written, "raw", raw), "ab") as fh:
            fh.write(b"x")

        def run(serial):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = values.main(["--arm-serial", serial, "--records-dir", folder])
            return code, out.getvalue()
        code, said = run(ARM.lower())
        self.assertEqual(code, 0)
        self.assertIn(f"DAMAGED RECORDS, not read: {os.path.basename(written)}", said)
        self.assertEqual([d["record_id"] for d in records.load(folder)], ["VR16-20261224-1"], "and it is not read")
        self.assertIn("keep       GRIPPER_OPEN_RAD", said)
        self.assertIn(f"{len(OLD)} values: 1 kept, {len(OLD) - 1} without a record, 0 STOP", said)
        with self.assertRaisesRegex(SystemExit, "no record is of an arm „V1-0002“. There are records of: V1-0001"):
            run("V1-0002")


class Decisions(unittest.TestCase):
    OMX = doc("OMX-LAG", {"median_over_joints_ms": 62.0}, "no_bar", arm="OMX-1")

    def lag(self, ms):
        return doc("V1-LAG", {"median_over_joints_ms": ms, "runs": 3}, "no_bar")

    def test_o8(self):
        self.assertEqual(decisions.o8([], ARM)["proposed"], {"teleop": "open", "relay_tick": None, "vff_ema": None})
        clocks = [x12(tick="timer"), x12(tick="state")]
        for ms, teleop in ((74.0, decisions.COMPUTER), (78.0, decisions.BOARD)):
            found = decisions.o8([self.OMX, self.lag(ms), *clocks], ARM)
            self.assertEqual(found["proposed"], {"teleop": teleop, "relay_tick": "timer", "vff_ema": 0.5})
            self.assertEqual(len(found["records"]), 4)
            self.assertEqual(decisions.problems(found), [])
        loud = {"sigma_ticks": [1.8] * 6}
        found = decisions.o8([x12(tick="timer", verdict="fail", hand=loud), x12(tick="state")], ARM)["proposed"]
        self.assertEqual((found["relay_tick"], found["vff_ema"]), ("state", 0.75))

    def test_the_accelerations(self):
        found = decisions.acceleration([*x1s(), x8(50), x8()], ARM)
        self.assertEqual(found["proposed"], {"HOLD": 50, "GLIDE": 50, "REPLAY": 50, "TELEOP": 254, "SETPOINT": 254})
        self.assertIn("goal jump", " ".join(found["before_it_ships"]))
        stays = decisions.acceleration([dump(), *NONE_AT_ALL], ARM)
        self.assertEqual(set(stays["proposed"].values()), {50})
        self.assertEqual(set(decisions.acceleration([], ARM)["proposed"].values()), {None})

    def test_how_far_the_claw_may_run_on_is_measured_and_never_proposed(self):
        """D-20261224-stop-distance-after-the-bench: his number, with the measured ones beside it."""
        docs = [x5(False), x5()]
        found = decisions.stop_distance(docs, ARM)
        self.assertEqual((found["proposed"], found["decided"]), ({"most_cm": None}, None))
        for brake in ("after a hold", "after the tracker's brake"):
            self.assertEqual(max(n["claw_ran_on_cm"] for n in found["measured"][brake].values()),
                             max(n["claw_ran_on_cm"] for n in docs[0]["summary"]["cases"].values() if n["claw_ran_on_cm"] is not None))
        self.assertIn("decide", found["why"][0])
        self.assertEqual(decisions.problems(found, docs), [])
        his = dict(found, decided_by="the owner", date="2027-01-08")
        self.assertEqual(decisions.problems(dict(his, decided={"most_cm": 12}), docs), [])
        for wrong in (None, True, 0, "12 cm", 170):
            self.assertTrue(decisions.problems(dict(his, decided={"most_cm": wrong}), docs), wrong)
        self.assertEqual(decisions.stop_distance([], ARM)["measured"], {"after a hold": {}, "after the tracker's brake": {}})

    def test_a_decision_is_the_owners_and_rests_on_records_that_are_there(self):
        docs = [*x1s(), x8(50), x8()]
        draft = decisions.acceleration(docs, ARM)
        good = dict(draft, decided=dict(draft["proposed"]), decided_by="the owner", date="2027-01-08")
        self.assertEqual(decisions.problems(good, docs), [])
        for wrong, says in ((dict(good, decided_by=None), "who took it"), (dict(good, date="8 January"), "when"),
                            (dict(good, decided=dict(good["decided"], TELEOP=50)), "change together"),
                            (dict(good, decided=dict(good["decided"], HOLD=0)), "from 1 to 254"),
                            (dict(good, records=[r for r in good["records"] if not r.startswith("X8")]), "no record of X8"),
                            (dict(good, decided={"HOLD": 50}), "the places"), (dict(draft, date="2027-01-08"), "without a decision"),
                            ({k: v for k, v in good.items() if k != "why"}, "exactly")):
            self.assertIn(says, " ".join(decisions.problems(wrong, docs)))
        self.assertIn("not there", " ".join(decisions.problems(good, docs[1:])))
        o8 = decisions.o8([self.OMX, self.lag(70.0), x12(tick="timer"), x12(tick="state")], ARM)
        o8.update(decided=dict(o8["proposed"], teleop="maybe"), decided_by="the owner", date="2027-01-08")
        self.assertIn("through the computer", " ".join(decisions.problems(o8)))

    def test_what_is_decided_is_never_written_over(self):
        folder, records_dir = (tempfile.mkdtemp(prefix="bench_decisions_") for _ in range(2))
        self.addCleanup(shutil.rmtree, folder, True)
        self.addCleanup(shutil.rmtree, records_dir, True)
        args = ["--arm-serial", ARM, "--records-dir", records_dir, "--folder", folder]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(decisions.main(args), 0)
            self.assertEqual(os.listdir(folder), [], "without --write nothing is written")
            decisions.main([*args, "--write"])
            path = os.path.join(folder, "ACCELERATION.json")
            with open(path, encoding="utf-8") as fh:
                mine = json.load(fh)
            mine.update(decided=dict.fromkeys(mine["proposed"], 50), decided_by="the owner", date="2027-01-08")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(mine, fh)
            self.assertEqual(decisions.main([*args, "--write"]), 0)
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), mine)

    def test_every_decision_in_the_repository_is_whole(self):
        for name in sorted(os.listdir(decisions.FOLDER)) if os.path.isdir(decisions.FOLDER) else ():
            if name.endswith(".json"):
                with open(os.path.join(decisions.FOLDER, name), encoding="utf-8") as fh:
                    self.assertEqual(decisions.problems(json.load(fh)), [], name)


class Names(unittest.TestCase):
    def test_the_checklists_items_the_rules_read_exist(self):
        for item in ("brown-out", "probe-while-booting", "idle-across-restart", "dtr-alone", *(f"boot-key-{m}" for m in ("glide", "replay", "teleop",
                                                                                                                       "setpoint"))):
            self.assertIn(item, hil.ITEMS)


if __name__ == "__main__":
    unittest.main()
