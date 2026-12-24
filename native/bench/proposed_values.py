# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the records say of every value nobody had measured (spec B, B17).

    python native/bench/proposed_values.py --arm-serial V1-0001

Reads this arm's records and prints, for every entry of ``unmeasured.json``, the value of today beside the one the bench proposes,
with the record it comes from and the reason. It changes nothing: the build session changes the constant, and the entry goes with a
signed-off record (``unmeasured.py``). Four words:

- ``keep``    measured, and today's value is right;
- ``change``  measured, and another value is proposed (it comes from a measurement with the margin the row names);
- ``open``    no record yet, or it does not carry an answer;
- ``STOP``    the arm is not what the design assumes. Do not go on with what the row names; call the build session.

``RULES`` holds one row for every entry: the gates it rests on, the field, the rule, and what happens otherwise
(``test_native_bench_values.py`` holds the two lists to each other). A run that failed proves nothing: only cases without a
failure are read, except where a failure is itself the answer.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import os
import re
import sys
from typing import Callable, NamedTuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import unmeasured  # noqa: E402
import x1_planner as x1  # noqa: E402
from lib import record, records  # noqa: E402

KEEP, CHANGE, OPEN, STOP = "keep", "change", "open", "STOP"
CURRENT_MA = 6.5
HELD_CYCLES = 8                      # a top speed kept for so long is the joint's limit
FORCE_MOST_N = 140.0                 # a hand or a finger, quasi-static (ISO/TS 15066 Annex A, an adult's): PF-1's reference


class Proposal(NamedTuple):
    word: str
    value: object
    why: str
    records: tuple = ()


class Rule(NamedTuple):
    gates: tuple                     # the records it rests on
    field: str                       # where in them
    rule: str                        # how the value comes out of it
    otherwise: str                   # what is safe when the arm is not as the design assumes
    compute: Callable


class Said:
    """The records of one arm, asked the way the rules need them."""

    def __init__(self, docs, arm_serial):
        self.docs, self.arm = docs, arm_serial

    def of(self, gate, **parameters):
        return records.of(self.docs, gate, self.arm, **parameters)

    def good(self, gate, **parameters):
        """The newest record of the gate that did not fail."""
        found = [d for d in self.of(gate, **parameters) if d["verdict_by_script"] != "fail"]
        return found[-1] if found else None

    def case(self, gate, name, **parameters):
        """(the case's numbers, its failures, the record's id) of its newest record; ({}, None, None) without one."""
        found = records.cases(self.of(gate, **parameters)).get(name)
        return ({}, None, None) if found is None else (found[0], found[0].get("failures", []), found[1])

    def loose(self, gate, prefix):
        """Records of loose servos, whose arm serial begins with ``prefix``."""
        return [d for d in self.docs if d["gate"] == gate and d["rig"]["arm_serial"].startswith(prefix)]


def nothing(*gates):
    return Proposal(OPEN, None, f"no record of {' or '.join(gates)} yet that answers it")


def _all_registers(said, name):
    dump = said.good("B9", servos="arm")
    if dump is None:
        return None, {}
    return dump, {sid: s.get(name) for sid, s in dump["summary"]["servos"].items()}


# ── the arm itself ──────────────────────────────────────────────────────────
def joint_signs(said, old):
    found = said.of("VR3")
    if not found:
        return nothing("VR3")
    moves = found[-1]["summary"]["moves"]
    if any(m["moved_id"] is None for m in moves) or len(moves) != 6:
        return Proposal(OPEN, None, "a joint was not turned far enough: run VR3 again", (found[-1]["record_id"],))
    signs = [1 if m["delta_ticks"] > 0 else -1 for m in moves]
    if signs == list(old):
        return Proposal(KEEP, old, "every joint's reading rose when it was turned its positive way", (found[-1]["record_id"],))
    return Proposal(STOP, signs, "a joint runs the other way: do not energise the arm (the driver's and the board's signs both change)",
                    (found[-1]["record_id"],))


def joint_limits(said, old):
    plus, f_plus, a = said.case("VR11", "plus")
    minus, f_minus, b = said.case("VR11", "minus")
    if a is None or b is None:
        by_hand = said.good("VR11")
        if by_hand is not None and "contact_plus" in by_hand["summary"]:
            return Proposal(KEEP, old, "nothing touched at either limit, seen in Roboter Studio", (by_hand["record_id"],))
        return nothing("VR11")
    if not f_plus and not f_minus:
        return Proposal(KEEP, old, f"joint 4 reaches both limits and nothing touches (gap {plus.get('gap_mm')} mm at +110°)", (a, b))
    return Proposal(STOP, [*old[:3], [-1.7453, 1.7453], *old[4:]], "joint 4 touches or is blocked at a limit; safe meanwhile: 100 degrees "
                    "either way, and no program that goes beyond", (a, b))


def goal_speed_cap(said, old):
    """X4's jumps of a radian at Acceleration 254, the only motion of the bench long and hard enough to come to the cap: B10's way is too
    short for it at 50."""
    found = {c: (n, a) for c, (n, a) in records.cases(said.of("X4", acceleration=254, tracker=False)).items() if "top_speed_ticks_s" in n}
    if len(found) < 6:
        return nothing("X4's far jumps on bench-254")
    ids = tuple(sorted({a for _n, a in found.values()}))
    limited = {c[-1]: n["top_speed_ticks_s"] for c, (n, _a) in found.items() if n["top_speed_ticks_s"] < 0.9 * old and n["cycles_at_top_speed"] >= HELD_CYCLES}
    short = [c[-1] for c, (n, _a) in found.items() if n["top_speed_ticks_s"] < 0.9 * old and n["cycles_at_top_speed"] < HELD_CYCLES]
    if limited:
        joint = min(limited, key=limited.get)
        return Proposal(CHANGE, int(limited[joint] // 10 * 10), f"joint {joint} runs at {limited[joint]} ticks/s and no faster: a faster goal runs away "
                        "from it", ids)
    if len(short) == len(found):
        return Proposal(OPEN, None, "no joint came to a speed it kept: a radian is too short for these servos", ids)
    return Proposal(KEEP, old, "the joints run at the cap" + (f"; joint(s) {', '.join(sorted(short))} still sped up after a radian" if short else ""), ids)


def _pull_in(said):
    """[(the case, the servo, its row before, its row after)] of the newest PULL-IN."""
    found = said.of("PULL-IN")
    if not found:
        return None, []
    out = []
    for name, case in found[-1]["summary"]["cases"].items():
        for sid, before in (case.get("before") or {}).items():
            out.append((name, sid, before, (case.get("after_pull_in") or {}).get(sid)))
    return found[-1]["record_id"], out


def seed_speed(said, old):
    a, rows = _pull_in(said)
    after = [r for r in rows if r[3] is not None]
    if not after:
        return nothing("PULL-IN")
    worst = max(after, key=lambda r: r[3]["excess_ticks"])
    if worst[3]["excess_ticks"] <= 4:
        return Proposal(KEEP, old, f"every joint came into its window, at most {worst[3]['excess_ticks']} ticks short of it", (a,))
    return Proposal(STOP, old, f"servo {worst[1]} stayed {worst[3]['excess_ticks']} ticks outside its window: the tower check refuses more than 4 "
                    "(a driver rule, the owner's)", (a,))


def boot_tolerance(said, old):
    a, rows = _pull_in(said)
    if not rows:
        return nothing("PULL-IN")
    worst = max(r[2]["excess_ticks"] for r in rows)
    if 2 * worst <= old:
        return Proposal(KEEP, old, f"a limp joint rested at most {worst} ticks outside its window: half of the tolerance is left", (a,))
    return Proposal(STOP, old, f"a limp joint rests {worst} ticks outside its window: a wider tolerance is a safety rule, the owner's. "
                    "Safe meanwhile: lay the arm well inside its range", (a,))


def edge_margin(said, old):
    out, ids = [], []
    for name in ("edge-2", "edge-3"):
        numbers, failures, a = said.case("B10", name)
        if a is None:
            short = [d for d in said.of("B10") if "its stop lies before" in d["summary"]["not_run"].get(name, "")]
            if not short:
                return nothing("B10")
            a, failures = short[-1]["record_id"], []
        ids.append(a)
        out += failures
    if out:
        return Proposal(STOP, old, "; ".join(out) + ". Do not energise a joint that stands there", tuple(ids))
    return Proposal(KEEP, old, "both joints are refused at their stop, or their stop lies before the edge", tuple(ids))


def goal_edge(said, old):
    found = [said.case("B10", c) for c in ("truncated-1.0", "truncated-2.0", "truncated-4.36")]
    if any(a is None for _n, _f, a in found):
        return nothing("B10")
    worst = max(0, *(n.get("overshoot_ticks", old) for n, _f, _a in found))
    ids = tuple(sorted({a for _n, _f, a in found}))
    if 2 * worst <= old:
        return Proposal(KEEP, old, f"joint 3 ran at most {worst} ticks past the clamp, under half of the margin", ids)
    if worst < old:
        return Proposal(KEEP, old, f"joint 3 ran {worst} ticks past the clamp: inside the margin, but more than half of it is used", ids)
    return Proposal(STOP, old, f"joint 3 ran {worst} ticks past the clamp: the margin cannot grow beyond 130. Safe meanwhile: a lower speed cap", ids)


def accepted_models(said, old):
    vr1 = said.of("VR1")
    if not vr1:
        return nothing("VR1")
    models = {int(m) for m in vr1[-1]["summary"]["models"].values()}
    ids = (vr1[-1]["record_id"],)
    if models == set(old):
        return Proposal(KEEP, old, f"the six servos say {sorted(models)}", ids)
    return Proposal(STOP, sorted(models), "the arm holds another servo model than the design: do not energise it", ids)


# ── torque, current, heat ───────────────────────────────────────────────────
def _holds(said):
    return [d for d in records.holds(said.docs, said.arm) if d["summary"].get("whole")]


def _worst(holds, key):
    """(the value, which servo and in which hold, the record) of the largest ``key`` over the holds."""
    def where(sid, about):
        pose = about["pose"]["name"].replace("explicit", "the far reach")
        return f"servo {sid} (at {pose} with {about['payload_g']:.0f} g)"
    return max(((s[key], where(sid, d["parameters"]), d["record_id"]) for d in holds for sid, s in d["summary"]["whole"].items() if s[key] is not None),
               default=(None, None, None))


def _hold_of(said, pose, grams):
    found = records.holds(said.docs, said.arm, pose, grams)
    return found[-1] if found else None


def arm_torque(said, old):
    needed = [(pose, g) for pose in ("home", "stretched") for g in (0, 20, 50, 100)]
    found = {key: _hold_of(said, *key) for key in needed}
    failed = [f"{pose} with {g} g" for (pose, g), d in found.items() if d is not None and d["verdict_by_script"] == "fail"]
    ids = tuple(d["record_id"] for d in found.values() if d is not None)
    if failed:
        return Proposal(STOP, old, f"the arm did not hold {', '.join(failed)}. Safe meanwhile: nothing heavier than the last weight that passed", ids)
    if any(d is None for d in found.values()):
        return Proposal(OPEN, None, "C1b is not complete: " + ", ".join(f"{p} {g} g" for (p, g), d in found.items() if d is None), ids)
    load, sid, _a = _worst(list(found.values()), "max_load_permille")
    return Proposal(KEEP, old, f"every payload was held; the hardest worked, {sid}, gave {load} per mille of {old}", ids)


def gripper_torque(said, old):
    found = [d for d in said.of("PF-1") if d["summary"].get("point") == "claw" and d["summary"].get("fit")]
    if not found:
        return nothing("PF-1 at the claw")
    force = found[-1]["summary"]["fit"]["at_max_torque_limit_n"]
    ids = (found[-1]["record_id"],)
    if force <= FORCE_MOST_N:
        return Proposal(KEEP, old, f"the claw presses {force:.0f} N at its cap; {FORCE_MOST_N:.0f} N is the figure usually quoted for a finger", ids)
    return Proposal(CHANGE, int(old * FORCE_MOST_N / force // 10 * 10), f"the claw presses {force:.0f} N at its cap: less torque in proportion", ids)


def _blocked(said):
    found = [d for d in said.of("B2c") if d["verdict_by_script"] == "pass"]
    return found[-1] if found else None


def protection_current(said, old):
    holds, blocked = _holds(said), _blocked(said)
    if not holds or blocked is None:
        return nothing("RG-H1 and B2c")
    held, sid, a = _worst(holds, "max_current_ma")
    trip = old * CURRENT_MA
    ids = (a, blocked["record_id"])
    if held > 0.75 * trip:
        return Proposal(STOP, old, f"{sid} needs {held:.0f} mA to hold, above three quarters of the {trip:.0f} mA it trips at. Safe "
                        "meanwhile: not that pose, and no payload", ids)
    return Proposal(KEEP, old, f"holding needs {held:.0f} mA at most, the trip lies at {trip:.0f}; the blocked joint reset no other servo", ids)


def overload_torque(said, old):
    holds, blocked = _holds(said), _blocked(said)
    if not holds or blocked is None:
        return nothing("RG-H1 and B2c")
    load, sid, a = _worst(holds, "max_load_permille")
    ids = (a, blocked["record_id"])
    trips_at = old * 8                # of a Max_Torque_Limit of 800 per mille
    if not blocked["summary"]["blocked_servo"]["status_bits"]:
        return Proposal(STOP, old, "a blocked joint raised no flag in five seconds: the servo's own protection does not act. Never leave the arm "
                        "alone under power", ids)
    if load > 0.9 * trips_at:
        return Proposal(STOP, old, f"{sid} holds with {load} per mille, it trips at {trips_at}. Safe meanwhile: not that pose, and no payload", ids)
    return Proposal(KEEP, old, f"holding takes {load} per mille at most, the trip lies at {trips_at}; a blocked joint trips", ids)


def warn_temperature(said, old):
    long = [d for d in _holds(said) if d["parameters"]["hold_s"] >= 7200 and d["summary"]["held_s"] >= 7200]
    if not long:
        return nothing("RG-H1's two hours")
    warm, sid, a = _worst(long, "max_temperature_c")
    ids = [a]
    for d in said.of("X8"):
        for number, s in d["summary"]["cases"].get("motion", {}).get("servos", {}).items():
            if s["max_temperature_c"] > warm:
                warm, sid = s["max_temperature_c"], f"servo {number} (in X8)"
                ids.append(d["record_id"])
    if warm + 5 <= old:
        return Proposal(KEEP, old, f"{sid} came to {warm} °C at most: a warning at {old} means something", tuple(ids))
    if warm <= 60:
        return Proposal(CHANGE, min(65, warm + 5), f"{sid} comes to {warm} °C in ordinary use: 5 above it, under the servos' own 70", tuple(ids))
    return Proposal(STOP, old, f"{sid} came to {warm} °C: HOME or the motion is too much for it. Safe meanwhile: ten minutes under power, "
                    "then a break", tuple(ids))


def _stress(said):
    return said.good("B2b")


def warn_current(said, old):
    holds, stress = _holds(said), _stress(said)
    if not holds or stress is None:
        return nothing("RG-H1 and B2b")
    held, sid, a = _worst(holds, "max_current_ma")
    ids = (a, stress["record_id"])
    if held <= 0.9 * old * CURRENT_MA:
        return Proposal(KEEP, old, f"holding takes {held:.0f} mA at most ({sid}), the warning comes at {old * CURRENT_MA:.0f}", ids)
    value = math.ceil(1.1 * held / CURRENT_MA)
    if value * CURRENT_MA <= 1813:
        return Proposal(CHANGE, value, f"{sid} holds with {held:.0f} mA: a tenth above it", ids)
    return Proposal(STOP, old, f"{sid} holds with {held:.0f} mA: no warning fits between that and the trip", ids)


def raw_table(doc, name):
    """(header, rows) of a record's raw table."""
    with gzip.open(os.path.join(doc["folder"], "raw", f"{name}.csv.gz"), "rt", encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    return rows[0], rows[1:]


def longest_above(rows, limit_ma):
    """The longest time (s) a servo's current stayed above ``limit_ma``: rows (t_s, sid, …, current_ma) of B2b's health table."""
    worst, since = 0.0, {}
    for t_s, sid, current in rows:
        if abs(current) > limit_ma:
            since.setdefault(sid, t_s)
            worst = max(worst, t_s - since[sid])
        else:
            since.pop(sid, None)
    return worst


def warn_current_time(said, old):
    stress = _stress(said)
    if stress is None:
        return nothing("B2b")
    header, rows = raw_table(stress, "health")
    t, sid, ok, ma = (header.index(k) for k in ("t_s", "sid", "ok", "current_ma"))
    seconds = longest_above([(float(r[t]), r[sid], float(r[ma])) for r in rows if r[ok] == "1"], 1500.0)
    ids = (stress["record_id"],)
    if 2 * seconds <= old / 1e6:
        return Proposal(KEEP, old, f"in ten minutes of hard motion no servo stayed above 1.5 A for longer than {seconds:.1f} s", ids)
    return Proposal(CHANGE, int(math.ceil(2 * seconds) * 1e6), f"a servo stayed above 1.5 A for {seconds:.1f} s in ordinary motion: twice that", ids)


def warn_voltage(said, old):
    stress = _stress(said)
    if stress is None:
        return nothing("B2b")
    low = min(s["min_voltage_dv"] for s in stress["summary"]["servos"].values() if s["min_voltage_dv"] is not None)
    ids = (stress["record_id"],)
    if low >= old + 2:
        return Proposal(KEEP, old, f"the lowest voltage in motion was {low / 10:.1f} V", ids)
    return Proposal(STOP, old, f"a servo saw {low / 10:.1f} V in motion: a warning there would come every day. The supply, its cable or its plug "
                    "is too weak: change it and run B2b again", ids)


def home_pose(said, old):
    long = [d for d in records.holds(said.docs, said.arm, "home") if d["parameters"]["hold_s"] >= 7200]
    if not long:
        return nothing("RG-H1's two hours")
    doc = long[-1]
    if doc["verdict_by_script"] == "pass":
        return Proposal(KEEP, old, "held for two hours inside every bar", (doc["record_id"],))
    return Proposal(STOP, old, "HOME was not held for two hours: " + "; ".join(doc["summary"].get("failures", []))
                    + ". Another HOME also moves the tower's distances and the arm check", (doc["record_id"],))


def gripper_open(said, old):
    doc = said.of("VR16")
    if not doc:
        return nothing("VR16")
    ratio = doc[-1]["summary"].get("ratio")
    ids = (doc[-1]["record_id"],)
    if doc[-1]["verdict_by_script"] == "pass":
        return Proposal(KEEP, old, f"the blades' ratio is {ratio:.3f}, the CAD's 0.947: 0.9 rad opens the claw as drawn", ids)
    return Proposal(STOP, old, f"the blades' ratio is {ratio}: every width the claw is told is another one", ids)


# ── the motion ──────────────────────────────────────────────────────────────
def _planner(said):
    docs = said.of("X1")
    dump, values = _all_registers(said, "maximum_acceleration")
    known = [v for v in values.values() if v]
    verdict = x1.judge(docs, min(known) if known and len(known) == 6 else None)
    return verdict, tuple(d["record_id"] for d in docs) + ((dump["record_id"],) if dump else ())


def _measured(verdict, image):
    """The acceleration (ticks/s²) the ramps show at an image, the median of the joints."""
    found = sorted(j["acceleration"][str(image)]["ticks_s2"] for j in verdict["joints"].values()
                   if j.get("acceleration", {}).get(str(image), {}).get("ticks_s2"))
    return found[len(found) // 2] if found else None


def write_acceleration(said, old):
    verdict, ids = _planner(said)
    if verdict["planner"] == "can not tell" or verdict["missing_images"]:
        return Proposal(OPEN, None, f"X1: {verdict['planner']} ({verdict.get('why')}), missing images {verdict['missing_images']}", ids)
    if verdict["planner"] == "none":
        return Proposal(KEEP, old, "the register shapes nothing in this servo: today's value does no harm", ids)
    real = _measured(verdict, 50)
    if real and abs(real / (old * 100.0) - 1) <= 0.2:
        return Proposal(KEEP, old, f"{old} plans with {real} ticks/s², as the vendor's unit says", ids)
    return Proposal(STOP, old, f"{old} plans with {real} ticks/s², not {old * 100}: every distance computed from it is wrong", ids)


def moving_acceleration(said, old):
    first = write_acceleration(said, old)
    if first.word != KEEP:
        return first
    return Proposal(KEEP, old, "today's value; only X7 (programs beside the tower, on today's product) could ask for 254", first.records)


def stream_acceleration(said, old):
    verdict, ids = _planner(said)
    if verdict["planner"] == "none":
        return Proposal(KEEP, old, "the servo plans nothing: 254 would change nothing (owner MD5)", ids)
    if verdict["planner"] != "vc" or verdict["missing_images"]:
        return Proposal(OPEN, None, f"X1: {verdict['planner']} ({verdict.get('why')}), missing images {verdict['missing_images']}", ids)
    loud = said.of("X8", acceleration=254)
    if not loud:
        return Proposal(OPEN, None, "X1 says 254 is worth it; X8 (noise and heat) decides", ids)
    ids += (loud[-1]["record_id"],)
    if loud[-1]["verdict_by_script"] == "fail":
        return Proposal(KEEP, old, "X8 failed at 254: " + "; ".join(loud[-1]["summary"]["failures"]), ids)
    if loud[-1]["verdict_by_script"] != "pass":
        return Proposal(OPEN, None, f"X8 at 254 has no verdict: {loud[-1]['summary'].get('noise')}", ids)
    also = " Register 85 caps it: provisioning must raise that too (O-V4)." if verdict.get("bounded_by_register") == 85 else ""
    return Proposal(CHANGE, 254, "the servo plans with it and X8 passed (owner MD5; asked first, with the handover bound of B14's C1)." + also, ids)


def stop_acceleration(said, old):
    verdict, ids = _planner(said)
    if verdict["planner"] == "can not tell":
        return Proposal(OPEN, None, "X1 has no answer", ids)
    real = _measured(verdict, 50) if verdict["planner"] == "vc" else None
    if real is None or real >= 0.85 * old:
        return Proposal(KEEP, old, f"the servos brake with {real} ticks/s² at today's register" if real else "the servos follow the board's own braking", ids)
    return Proposal(CHANGE, int(real // 100 * 100), f"the servos plan with {real} ticks/s² only: the board must not brake harder", ids)


def _tracker_gate(said, gate):
    docs = said.of(gate, tracker=True)
    return docs[-1] if docs else None


def tracker_stop(said, old):
    doc = _tracker_gate(said, "X5")
    if doc is None:
        return nothing("X5 on bench-254t")
    ids = (doc["record_id"],)
    if doc["verdict_by_script"] == "pass":
        return Proposal(KEEP, old, "every joint braked inside the bars", ids)
    more = doc["summary"]["failures"] + doc["summary"].get("beyond_the_bar", [])
    return Proposal(STOP, old, f"the tracker's brake: {'; '.join(more[:3]) or 'not complete'}. Safe meanwhile: the tracker stays off", ids)


def tracker_loop(said, old):
    docs = [_tracker_gate(said, gate) for gate in ("X4", "X5")]
    if None in docs:
        return nothing("X4 and X5 on bench-254t")
    ids = tuple(d["record_id"] for d in docs)
    if all(d["verdict_by_script"] == "pass" for d in docs):
        return Proposal(KEEP, old, "jumps and stops through the tracker lie inside the bars", ids)
    return Proposal(STOP, old, "a jump or a stop through the tracker is not inside the bars: it stays off until its limits are fitted to X2's "
                    "servo", ids)


# ── the board and its bus ───────────────────────────────────────────────────
def _bus(said):
    found = said.of("B1")
    return found[-1] if found else None


def _shapes(doc):
    return [row for name in ("limp", "moved_by_hand") for row in doc["summary"].get(name, {}).values()]


def reply_margin(said, old):
    doc = _bus(said)
    if doc is None:
        return nothing("B1")
    ids = (doc["record_id"],)
    missed = sum(r["missed"] for r in _shapes(doc))
    late = max((max(0, r["max_us"] - r["p50_us"]) for r in _shapes(doc)), default=0)
    if missed:
        return Proposal(CHANGE, 2 * old, f"{missed} replies did not come in time: twice the window, and B1 again. With slower servos X9's bar opens "
                        "again (owner)", ids)
    if doc["verdict_by_script"] == "no_bar":
        return Proposal(OPEN, None, "B1 is not complete", ids)
    return Proposal(KEEP, old, f"no reply was missed; the latest cycle took {late} µs longer than the usual one", ids)


def probe_timeout(said, old):
    doc = _bus(said)
    numbers, failures, a = said.case("HIL", "brown-out")
    if doc is None or a is None:
        return nothing("B1 and the checklist's brown-out")
    first = [t for r in _shapes(doc) for t in r["t_first_byte_median_us"] if t < 65535]
    ids = (doc["record_id"], a)
    if failures:
        return Proposal(STOP, old, "after the 12 V came back: " + "; ".join(failures), ids)
    return Proposal(KEEP, old, f"a servo answers within {max(first, default=0)} µs, and all of them are found again after the 12 V came back", ids)


def link_baud(said, old):
    found = said.of("S13c")
    if not found:
        return nothing("S13c")
    s, ids = found[-1]["summary"], (found[-1]["record_id"],)
    if s["verdict"] == "pass":
        return Proposal(KEEP, old, f"{s['round_trips']} round trips, none lost, 99 in 100 under {s['p99_ms']:.1f} ms", ids)
    if s["lost"]:
        return Proposal(CHANGE, old // 2, f"{s['lost']} round trips were lost: half the rate, and S13c again", ids)
    return Proposal(STOP, old, f"99 in 100 round trips take {s['p99_ms']:.1f} ms on this computer, 5 is the most: another computer or its driver", ids)


def flash_size(said, old):
    docs = [d for d in said.docs if d["gate"] == "B9" and d["summary"].get("esptool", {}).get("flash-id")]
    if not docs:
        return nothing("B9 with --hat-port")
    size = re.search(r"flash size:?\s*([0-9]+)\s*MB", docs[-1]["summary"]["esptool"]["flash-id"]["output"], re.IGNORECASE)
    ids = (docs[-1]["record_id"],)
    if size is None:
        return Proposal(OPEN, None, "esptool did not name a flash size: run B9 again with --hat-port", ids)
    if int(size.group(1)) >= 4:
        return Proposal(KEEP, old, f"the chip has {size.group(1)} MB", ids)
    return Proposal(STOP, old, f"the chip has {size.group(1)} MB: the image and its spare copy do not fit", ids)


def task_watchdog(said, old):
    found = [d for d in said.docs if d["gate"] == "P7" and "longest_flash_operation_us" in d["summary"]]
    if not found:
        return nothing("P7 (the update package's bench: summary.longest_flash_operation_us)")
    longest, ids = found[-1]["summary"]["longest_flash_operation_us"], (found[-1]["record_id"],)
    if 2 * longest <= old * 1_000_000:
        return Proposal(KEEP, old, f"the longest flash operation took {longest / 1000:.0f} ms", ids)
    return Proposal(CHANGE, math.ceil(2 * longest / 1e6), f"a flash operation took {longest / 1000:.0f} ms: twice that", ids)


def bus_baud(said, old):
    doc = _bus(said)
    if doc is None:
        return nothing("B1")
    ids = (doc["record_id"],)
    corrupt = max((r["corrupt_fraction"] or 0.0 for r in _shapes(doc)), default=0.0)
    if corrupt < 1e-4 and doc["verdict_by_script"] != "no_bar":
        return Proposal(KEEP, old, f"{corrupt:.1e} of the replies were damaged at most", ids)
    if corrupt >= 1e-4:
        return Proposal(STOP, 500_000, f"{corrupt:.1e} of the replies were damaged: the line's edges. Half the rate doubles every cycle, so the cable "
                        "and the pull-up come first", ids)
    return Proposal(OPEN, None, "B1 is not complete", ids)


def return_delay(said, old):
    dump, values = _all_registers(said, "return_delay")
    if dump is None:
        return nothing("B9")
    factory = {d["summary"]["servos"][sid]["return_delay"] for d in said.docs if d["gate"] == "B9" and d["parameters"].get("servos") == "loose"
               for sid in d["summary"]["servos"]}
    ids = (dump["record_id"],)
    if None in values.values():
        return Proposal(OPEN, None, "a servo did not give its register 7: run B9 again", ids)
    if set(values.values()) == {0} and factory and 0 not in factory:
        return Proposal(CHANGE, True, f"all six read the 0 that provisioning wrote, new servos read {sorted(factory)}: the register is real and may be "
                        "checked at the start", ids)
    if set(values.values()) != {0}:
        return Proposal(KEEP, False, f"the arm's servos read {sorted(set(values.values()))}: provisioning does not stick there, checking "
                        "it would refuse a good arm", ids)
    return Proposal(OPEN, None, "no loose servo from the shop has been read: 0 may be the factory's too", ids)


def phase_expected(said, old):
    dump = said.good("B9", servos="arm")
    if dump is None:
        return nothing("B9")
    by_model = {}
    for s in dump["summary"]["servos"].values():
        by_model.setdefault(s["model"], set()).add(s["phase"])
    ids = (dump["record_id"],)
    if any(None in v or len(v) != 1 for v in by_model.values()):
        return Proposal(KEEP, old, f"servos of one model differ ({ {m: sorted(v, key=str) for m, v in by_model.items()} }): only the multi-turn bit "
                        "stays judged", ids)
    return Proposal(CHANGE, {m: next(iter(v)) for m, v in sorted(by_model.items())}, "what the provisioned servos read, one byte a model", ids)


def cycle_bar(said, old):
    found = said.of("X9")
    numbers = [(c, n) for d in found for c, n in d["summary"]["cases"].items() if n.get("max_cycle_us")]
    checklist, _failures, a = said.case("HIL", "cycle-time")
    if a is not None:
        numbers.append(("cycle-time", checklist))
    if not found or not numbers:
        return nothing("X9")
    most = max(n["max_cycle_us"] for _c, n in numbers)
    ids = tuple(d["record_id"] for d in found) + ((a,) if a else ())
    if most <= old:
        return Proposal(KEEP, old, f"the longest cycle took {most / 1000:.2f} ms", ids)
    return Proposal(STOP, old, f"a cycle took {most / 1000:.2f} ms: the servos answer more slowly than assumed. The owner's bar opens again; the "
                    "10 ms themselves hold up to about 7", ids)


# ── the checklist's own ─────────────────────────────────────────────────────
def key_debounce(said, old):
    found = [said.case("HIL", f"boot-key-{m}") for m in ("glide", "replay", "teleop", "setpoint")]
    if any(a is None for _n, _f, a in found):
        return nothing("the checklist's four boot-key items")
    ids = tuple(sorted({a for _n, _f, a in found}))
    wrong = [f for _n, failures, _a in found for f in failures]
    if not wrong:
        return Proposal(KEEP, old, "each press was one press, and seen", ids)
    if any("stop_key events" in f for f in wrong):
        return Proposal(CHANGE, 5, f"one press was several ({'; '.join(wrong[:2])}): 50 ms, and the four items again", ids)
    return Proposal(STOP, old, "; ".join(wrong[:2]) + ". Safe meanwhile: the 12 V switch is the stop, not the key", ids)


def restart_time(said, old):
    numbers, failures, a = said.case("HIL", "probe-while-booting")
    if a is None or failures:
        return nothing("the checklist's probe-while-booting")
    slowest = numbers["slowest_answer_s"]
    if 2 * slowest <= old:
        return Proposal(KEEP, old, f"the slowest of {numbers['starts']} starts answered after {slowest:.2f} s", (a,))
    return Proposal(CHANGE, float(math.ceil(2 * slowest)), f"a start took {slowest:.2f} s: twice that", (a,))


def rtc_share(said, old):
    rates = [(n["rtc_rate"], d["record_id"]) for d in said.of("HIL")
             for c, n in d["summary"]["cases"].items() if c == "idle-across-restart" and n.get("rtc_rate")]
    if len(rates) < 2:
        return Proposal(OPEN, None, f"the checklist's idle-across-restart ran {len(rates)} time(s): once cold and once warm", tuple(a for _r, a in rates))
    fast = max(r for r, _a in rates)
    ids = tuple(a for _r, a in rates)
    if fast <= 1.02:
        return Proposal(KEEP, old, f"the oscillator runs at most {100 * (fast - 1):+.1f} % beside its own measurement; 5.2 % is allowed for", ids)
    value = math.floor(100.0 / (fast + 0.03))
    if value >= 85:
        return Proposal(CHANGE, value, f"the oscillator runs {100 * (fast - 1):+.1f} % fast: that and 3 % more are taken off", ids)
    return Proposal(STOP, old, f"the oscillator runs {100 * (fast - 1):+.1f} % fast: another clock source (sdkconfig)", ids)


def dtr_bar(said, old):
    numbers, _failures, a = said.case("HIL", "dtr-alone")
    if a is None or "latched_after_us" not in numbers:
        return nothing("the checklist's dtr-alone")
    took = numbers["latched_after_us"]
    if took <= 0.75 * old:
        return Proposal(KEEP, old, f"the board saw the line after {took / 1000:.0f} ms", (a,))
    if took <= 100_000:
        return Proposal(CHANGE, int(math.ceil(1.5 * took / 10_000) * 10_000), f"the line's way took {took / 1000:.0f} ms: half as much again", (a,))
    return Proposal(STOP, old, f"the board saw the line only after {took / 1000:.0f} ms", (a,))


# ── the bench's own bars ────────────────────────────────────────────────────
def rest_ticks(said, old):
    found = {c: n for c, (n, _a) in records.cases(said.of("X10")).items()}
    if len(found) < 6:
        return nothing("X10 for all six joints")
    ids = tuple(d["record_id"] for d in said.of("X10"))
    worst = max(abs(n["rests_from_its_goal_ticks"] - abs(n["held_down_ticks"])) for n in found.values())
    if 1.5 * worst <= old:
        return Proposal(KEEP, old, f"beside gravity a joint rests at most {worst:.1f} ticks from its goal", ids)
    if 2 * worst <= 30:
        return Proposal(CHANGE, math.ceil(2 * worst), f"a sound joint rests {worst:.1f} ticks from its goal: twice that", ids)
    return Proposal(STOP, old, f"a joint rests {worst:.1f} ticks from its goal, beside what gravity takes: more play than a sound servo has", ids)


def sag_factor(said, old):
    loops = [d for d in said.of("X2") if not d["parameters"].get("trial") and d["summary"].get("loops")]
    if not loops:
        return nothing("X2")
    share = max(loops[-1]["summary"]["loops"].get(j, {}).get("sag_share", 0.0) for j in ("2", "3"))
    ids = (loops[-1]["record_id"],)
    if 1.25 * share <= old:
        return Proposal(KEEP, old, f"the arm hangs {share:.2f} of the design's sag below its goals", ids)
    if share <= 2.6:
        return Proposal(CHANGE, math.ceil(12.5 * share) / 10, f"the arm hangs {share:.2f} of the design's sag: a quarter above it. The tower guard allows "
                        "2.6 of it: tell the build session", ids)
    return Proposal(STOP, old, f"the arm hangs {share:.2f} of the design's sag, the tower guard allows 2.6: no program beside the tower", ids)


def loop_lag(said, old):
    verdict, ids = _planner(said)
    taus = [j["tau_ms"] for j in verdict["joints"].values() if j.get("tau_ms") is not None and j["says"] != "can not tell"]
    if len(taus) < 5:
        return nothing("X1")
    slow = max(taus) / 1000
    if slow <= old:
        return Proposal(KEEP, old, f"the slowest joint's loop trails by {slow * 1000:.0f} ms", ids)
    if slow <= 0.15:
        return Proposal(CHANGE, math.ceil(slow * 1000) / 1000, f"the slowest joint's loop trails by {slow * 1000:.0f} ms", ids)
    return Proposal(STOP, old, f"a joint trails by {slow * 1000:.0f} ms: its gain, its supply or its gears", ids)


def _settled(said):
    found = [(n["settled_after_us"], a) for c, (n, a) in records.cases(said.of("B4")).items() if "settled_after_us" in n]
    gap = [(n["gap"]["settled_after_us"], a) for c, (n, a) in records.cases(said.of("B4")).items() if "settled_after_us" in n.get("gap", {})]
    return found + gap


def settle_most(said, old):
    found = _settled(said)
    if len(found) < 5:
        return nothing("B4")
    most, a = max(found)
    if 2 * most <= old * 1e6:
        return Proposal(KEEP, old, f"the arm stood still {most / 1e6:.2f} s after a stop at most", (a,))
    if most <= 1.5e6:
        return Proposal(CHANGE, math.ceil(2 * most / 1e5) / 10, f"the arm needed {most / 1e6:.2f} s: twice that", (a,))
    return Proposal(STOP, old, f"the arm needed {most / 1e6:.2f} s to stand still after a stop", (a,))


def still_time(said, old):
    found = [(n["moved_after_hold_ticks"], a) for n, a in records.cases(said.of("B4")).values() if "moved_after_hold_ticks" in n]
    if len(found) < 5:
        return nothing("B4")
    most, a = max(found)
    if most <= 3:
        return Proposal(KEEP, old, f"an arm that stood still for {old} s moved by {most} ticks at most after it", (a,))
    return Proposal(CHANGE, 2 * old, f"an arm that seemed to stand moved {most} ticks more: look twice as long", (a,))


# ── the leader ──────────────────────────────────────────────────────────────
def _samples(said):
    return [d for d in said.loose("B9", "C0") if d["parameters"].get("servos") == "loose"]


def leader_models(said, old):
    docs = _samples(said)
    if not docs:
        return nothing("B9 of a loose leader servo (--arm-serial C001-sample)")
    models = sorted({s["model"] for d in docs for s in d["summary"]["servos"].values()})
    ids = tuple(d["record_id"] for d in docs)
    if set(models) <= set(old):
        return Proposal(KEEP, old, f"the samples say {models}", ids)
    return Proposal(CHANGE, models, "what the samples say; only the type that is ordered stays in the list", ids)


def leader_voltage(said, old):
    docs = _samples(said)
    values = [(s.get("min_voltage_limit"), s.get("present_voltage"), s.get("max_voltage_limit")) for d in docs for s in d["summary"]["servos"].values()]
    if not values or any(None in v for v in values):
        return nothing("B9 of a loose leader servo")
    ids = tuple(d["record_id"] for d in docs)
    if all(old[0] <= now <= old[1] and low <= now <= high for low, now, high in values):
        return Proposal(KEEP, old, f"the samples read {sorted({now for _l, now, _h in values})} tenths of a volt on their supply, inside their own limits", ids)
    return Proposal(STOP, old, f"a sample reads (least, now, most) {values} tenths of a volt: the supply is not this servo's. Switch it off", ids)


def _pair(said, gate):
    docs = said.of(gate)
    return docs[-1] if docs else None


def grace(said, old):
    doc = _pair(said, "X12")
    if doc is None:
        return nothing("X12 (with the leader)")
    late = doc["summary"]["relay"]["p99_9_late_us"]
    ids = (doc["record_id"],)
    return Proposal(KEEP, old, f"a row came {late / 1000:.1f} ms late once in a thousand", ids) if late <= old else \
        Proposal(CHANGE, int(math.ceil(late / 1000) * 1000), f"a row came {late / 1000:.1f} ms late once in a thousand", ids)


def teleop_age(said, old):
    doc = _pair(said, "X12")
    if doc is None:
        return nothing("X12 (with the leader)")
    gap, ids = doc["summary"]["relay"]["p99_9_gap_us"], (doc["record_id"],)
    if gap <= old:
        return Proposal(KEEP, old, f"999 in 1000 gaps between two rows are under {gap / 1000:.1f} ms: no brake in ordinary teleoperation", ids)
    if gap <= 60_000:
        return Proposal(CHANGE, int(math.ceil(gap / 5000) * 5000), f"one gap in a thousand is {gap / 1000:.1f} ms", ids)
    return Proposal(STOP, old, f"one gap in a thousand is {gap / 1000:.1f} ms: this computer relays too unevenly", ids)


def _envelope(key, scale, digits=0):
    def compute(said, old):
        doc = _pair(said, "X3")
        if doc is None:
            return nothing("X3 (with the leader)")
        seen = doc["summary"]["envelope"][key]
        value = [min(int(round(1.25 * v * scale, digits)), cap) for v, cap in zip(seen, _CAPS[key])]
        ids = (doc["record_id"],)
        if all(0.8 * o <= v <= 1.05 * o for v, o in zip(value, old)):
            return Proposal(KEEP, old, "this arm's episodes lie where the public ones did (99.9 in 100, a quarter above)", ids)
        return Proposal(CHANGE, value, "99.9 in 100 of this arm's episodes, a quarter above", ids)
    return compute


_CAPS = {"speed_ticks_s": [2840] * 6, "speed_q8": [7270] * 6, "acceleration_q8": [768] * 6, "jerk_q8": [32767] * 6}

RULES = {
    "JOINT_SIGNS": Rule(("VR3",), "summary.moves[].delta_ticks", "+1 where the reading rose when the joint was turned its positive way",
                        "do not energise; call the build session", joint_signs),
    "JOINT_LIMITS_RAD": Rule(("VR11",), "summary.cases.plus/minus: contact, gap_mm, failures", "kept when joint 4 reaches both ends and nothing touches",
                             "joint 4 between ±100 degrees; call the build session", joint_limits),
    "GOAL_SPEED_CAP_STEPS": Rule(("X4",), "summary.cases.far:*.top_speed_ticks_s, cycles_at_top_speed (image 254)", "kept when the joints run at nine tenths of "
                                 "it; else the speed the slowest one keeps",
                                 "a lower cap; program moves at tempo 1", goal_speed_cap),
    "SEED_SPEED_STEPS": Rule(("PULL-IN",), "summary.cases.*.after_pull_in.*.excess_ticks", "kept when every joint comes to within 4 ticks of its window",
                             "stop: the tower check would refuse the activation", seed_speed),
    "BOOT_POSITION_TOLERANCE_TICKS": Rule(("PULL-IN",), "summary.cases.*.before.*.excess_ticks", "kept when twice the worst limp rest fits into it",
                                          "lay the arm well inside its range; the owner decides", boot_tolerance),
    "EDGE_REFUSE_MARGIN_TICKS": Rule(("B10",), "summary.cases.edge-2/edge-3", "kept when the torque-on is refused at the stop, or the stop lies before the edge",
                                     "never energise a joint that stands past its end", edge_margin),
    "GOAL_EDGE_MARGIN_TICKS": Rule(("B10",), "summary.cases.truncated-*.overshoot_ticks", "kept when the worst overshoot is inside it",
                                   "a lower speed cap", goal_edge),
    "STS_ACCEPTED_MODELS": Rule(("VR1",), "summary.models", "the models the arm's six servos name", "do not energise", accepted_models),
    "ARM_MAX_TORQUE": Rule(("RG-H1",), "summary.whole.*.max_load_permille of C1b's eight holds", "kept when every payload was held inside every stop rule",
                           "nothing heavier than the last weight that passed", arm_torque),
    "GRIPPER_MAX_TORQUE": Rule(("PF-1",), "summary.fit.at_max_torque_limit_n at the claw", "kept up to 140 N, else less in proportion", "less torque",
                               gripper_torque),
    "PROTECTION_CURRENT": Rule(("RG-H1", "B2c"), "summary.whole.*.max_current_ma; B2c's verdict", "kept when holding needs at most three quarters of it",
                               "no payload; call the build session", protection_current),
    "OVERLOAD_TORQUE": Rule(("RG-H1", "B2c"), "summary.whole.*.max_load_permille; summary.blocked_servo.status_bits",
                            "kept when holding stays under nine tenths of the trip and a blocked joint trips", "no payload, never alone", overload_torque),
    "LEADER_ACCEPTED_MODELS": Rule(("B9",), "summary.servos.*.model of the loose leader samples", "what the samples name", "only the ordered type",
                                   leader_models),
    "LEADER_VOLTAGE_RANGE_DV": Rule(("B9",), "summary.servos.*.present_voltage, min/max_voltage_limit of the samples",
                                    "kept when the samples read inside it and inside their own limits", "switch the supply off", leader_voltage),
    "RETURN_DELAY_CHECKED": Rule(("B9",), "summary.servos.*.return_delay: the arm's and a loose servo's", "true when the arm reads 0 and a new servo does not",
                                 "stays off", return_delay),
    "PHASE_EXPECTED": Rule(("B9",), "summary.servos.*.phase", "the byte of each model when its servos agree", "stays empty", phase_expected),
    "WRITE_ACCELERATION": Rule(("X1", "B9"), "every image's summary.cases.ramps:*.steady", "kept when 50 plans with 5 000 ticks/s² to a fifth, or plans nothing",
                               "stop: the distances computed from it are wrong", write_acceleration),
    "ACCELERATION_MOVING": Rule(("X1", "B9"), "as WRITE_ACCELERATION", "50 stays until X7", "50", moving_acceleration),
    "ACCELERATION_TELEOP": Rule(("X1", "X8", "B9"), "X1's planner; X8's verdict at 254", "254 when the servo plans and X8 passed, else 50 (owner MD5)", "50",
                                stream_acceleration),
    "ACCELERATION_SETPOINT": Rule(("X1", "X8", "B9"), "X1's planner; X8's verdict at 254", "254 when the servo plans and X8 passed, else 50 (owner MD5)", "50",
                                  stream_acceleration),
    "A_STOP_TICKS_S2": Rule(("X1", "B9"), "the acceleration X1 finds at image 50", "kept when the servos plan with 0.85 of it at least, else what they plan with",
                            "the lower value", stop_acceleration),
    "HEALTH_WARN_TEMP_C": Rule(("RG-H1", "X8"), "summary.whole.*.max_temperature_c of the 2 hours; X8's servos", "5 above the warmest servo in ordinary use, 65 at most",
                               "ten minutes under power, then a break", warn_temperature),
    "HEALTH_WARN_CURRENT_RAW": Rule(("RG-H1", "B2b"), "summary.whole.*.max_current_ma", "kept when holding stays a tenth under it, else a tenth above holding",
                                    "call the build session", warn_current),
    "HEALTH_WARN_CURRENT_US": Rule(("B2b",), "raw/health.csv.gz current_ma", "kept when twice the longest time above 1.5 A fits, else that", "the longer time",
                                   warn_current_time),
    "HEALTH_WARN_VOLTAGE_DV": Rule(("B2b",), "summary.servos.*.min_voltage_dv", "kept when the supply stays 0.2 V above it in hard motion", "another supply or cable",
                                   warn_voltage),
    "GENERATOR_GRACE_US": Rule(("X12",), "summary.relay.p99_9_late_us", "the lateness only one row in a thousand exceeds", "waits for the leader", grace),
    "H_TELE_US": Rule(("X12",), "summary.relay.p99_9_gap_us", "the gap only one pair of rows in a thousand exceeds", "waits for the leader", teleop_age),
    "SETPOINT_V_TICKS_S": Rule(("X3",), "summary.envelope.speed_ticks_s", "99.9 in 100 of the episodes' speeds, times 1.25", "waits for the leader",
                               _envelope("speed_ticks_s", 1.0)),
    "TRACKER_VQ": Rule(("X3",), "summary.envelope.speed_q8", "the same, a cycle in 1/256 ticks", "waits for the leader", _envelope("speed_q8", 1.0)),
    "TRACKER_AQ": Rule(("X3",), "summary.envelope.acceleration_q8", "99.9 in 100 of the accelerations, times 1.25", "waits for the leader",
                       _envelope("acceleration_q8", 1.0)),
    "TRACKER_JQ": Rule(("X3",), "summary.envelope.jerk_q8", "99.9 in 100 of the jerks, times 1.25", "waits for the leader", _envelope("jerk_q8", 1.0)),
    "TRACKER_STOP_AQ": Rule(("X5",), "the verdict on bench-254t", "kept when every stop passed", "the tracker stays off", tracker_stop),
    "TRACKER_STOP_JQ": Rule(("X5",), "the verdict on bench-254t", "kept when every stop passed", "the tracker stays off", tracker_stop),
    "BP_BUS_REPLY_MARGIN_US": Rule(("B1",), "summary.*.missed, max_us", "kept when no reply was missed, else twice it", "the wider window", reply_margin),
    "BP_PROBE_TIMEOUT_US": Rule(("B1", "HIL"), "summary.*.t_first_byte_median_us; the brown-out item", "kept when all servos are found after a power cycle",
                                "call the build session", probe_timeout),
    "LINK_BAUD": Rule(("S13c",), "summary.lost, p99_ms", "kept when nothing was lost, else half", "half the rate", link_baud),
    "CONFIG_ESPTOOLPY_FLASHSIZE_4MB": Rule(("B9",), "summary.esptool.flash-id", "kept when esptool reads 4 MB or more", "no update over the cable", flash_size),
    "CONFIG_ESP_TASK_WDT_TIMEOUT_S": Rule(("P7",), "summary.longest_flash_operation_us", "at least twice the longest flash operation", "the longer time",
                                          task_watchdog),
    "BUS_BAUD": Rule(("B1",), "summary.*.corrupt_fraction", "kept under one damaged reply in ten thousand", "the cable first, then half the rate", bus_baud),
    "HOME_JOINTS_RAD": Rule(("RG-H1",), "the verdict of the two hours", "kept when it passed", "another HOME; call the build session", home_pose),
    "GRIPPER_OPEN_RAD": Rule(("VR16",), "summary.ratio", "kept when the blades' ratio is the CAD's to 0.03", "call the build session", gripper_open),
    "STOP_KEY_DEBOUNCE_CYCLES": Rule(("HIL",), "summary.cases.boot-key-*", "kept when each press was one, else 5", "the 12 V switch is the stop", key_debounce),
    "TRACKER_NV": Rule(("X4", "X5"), "the verdicts on bench-254t", "kept when both passed", "the tracker stays off", tracker_loop),
    "TRACKER_NLIN": Rule(("X4", "X5"), "the verdicts on bench-254t", "kept when both passed", "the tracker stays off", tracker_loop),
    "REST_TICKS": Rule(("X10",), "summary.cases.*.rests_from_its_goal_ticks less held_down_ticks", "kept with half as much room again, else twice the worst",
                       "call the build session", rest_ticks),
    "SAG_FACTOR": Rule(("X2",), "summary.loops.2/3.sag_share", "kept with a quarter of room, else a quarter above the share", "no program beside the tower",
                       sag_factor),
    "LOOP_LAG_S": Rule(("X1", "B9"), "the loop's lag of every joint (tau_ms)", "the slowest joint's, today's at least", "call the build session", loop_lag),
    "STILL_S": Rule(("B4",), "summary.cases.*.moved_after_hold_ticks", "kept when an arm that stood still stayed so (3 ticks)", "twice as long", still_time),
    "SETTLE_MOST_S": Rule(("B4",), "summary.cases.*.settled_after_us", "at least twice the longest", "call the build session", settle_most),
    "BAR_CYCLE_US": Rule(("X9", "HIL"), "summary.cases.*.max_cycle_us", "kept when no cycle took longer", "the owner's bar opens again", cycle_bar),
    "RESTART_S": Rule(("HIL",), "summary.cases.probe-while-booting.slowest_answer_s", "at least twice the slowest start", "the longer time", restart_time),
    "BP_IDLE_RTC_PCT": Rule(("HIL",), "summary.cases.idle-across-restart.rtc_rate, cold and warm", "kept up to 2 % fast, else that and 3 % off",
                            "another clock source", rtc_share),
    "DTR_BAR_US": Rule(("HIL",), "summary.cases.dtr-alone.latched_after_us", "kept with a quarter of room, else half as much again", "call the build session",
                       dtr_bar),
}


def propose(docs, arm_serial, entries=None):
    """[(the entry of ``unmeasured.json``, its rule, its proposal)]. An entry without a rule is a defect of this program: ``KeyError``.
    A record that lacks a field a rule reads leaves that value open; it never ends the list."""
    said, out = Said(docs, arm_serial), []
    for entry in entries if entries is not None else unmeasured.entries():
        rule = RULES[entry["constant"]]
        try:
            found = rule.compute(said, entry["value"])
        except (KeyError, IndexError, TypeError, ValueError, OSError) as exc:
            found = Proposal(OPEN, None, f"a record does not hold what the rule reads ({type(exc).__name__}: {exc}): tell the build session")
        out.append((entry, rule, found))
    return out


def lines(found):
    order = {STOP: 0, CHANGE: 1, OPEN: 2, KEEP: 3}
    out = []
    for entry, rule, p in sorted(found, key=lambda row: order[row[2].word]):
        value = "" if p.word in (OPEN, KEEP) else f" -> {json.dumps(p.value)}"
        out.append(f"{p.word:<7} {entry['constant']} = {json.dumps(entry['value'])}{value}")
        out.append(f"        {p.why}" + (f"  [{', '.join(p.records)}]" if p.records else ""))
        if p.word == OPEN:
            out.append(f"        measured by {', '.join(rule.gates)}: {rule.field}")
        if p.word == STOP:
            out.append(f"        until then: {rule.otherwise}")
    count = {word: sum(p.word == word for _e, _r, p in found) for word in order}
    out.append(f"{len(found)} values: {count[KEEP]} kept, {count[CHANGE]} to change, {count[OPEN]} open, {count[STOP]} STOP. Nothing was changed: send "
               "this list to the build session.")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--arm-serial", required=True)
    ap.add_argument("--records-dir", default=None)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    for folder in record.adopt_open(args.records_dir):
        print(f"an earlier run ended without a word; its record up to then: {folder}")
    broken = records.damaged(args.records_dir)
    if broken:
        print(f"DAMAGED RECORDS, not read: {', '.join(broken)}")
    found = propose(records.load(args.records_dir), args.arm_serial)
    if args.json:
        print(json.dumps([dict(e, word=p.word, proposed=p.value, reason=p.why, records=list(p.records)) for e, _r, p in found], indent=2))
    else:
        print("\n".join(lines(found)))
    return 1 if any(p.word == STOP for _e, _r, p in found) else 0


__all__ = ["RULES", "propose", "lines", "main"]

if __name__ == "__main__":
    sys.exit(main())
