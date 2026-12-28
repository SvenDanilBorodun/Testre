# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the records say of every value nobody had measured (spec B, B17).

    python native/bench/proposed_values.py --arm-serial V1-0001

Reads this arm's records and prints, for every entry of ``unmeasured.json``, the value of today beside the one the bench proposes,
with the record it comes from and the reason. It changes nothing: the build session changes the constant, and the entry goes with a
signed-off record (``unmeasured.py``). Four words are answers:

- ``keep``    measured, and today's value is right;
- ``change``  measured, and another value is proposed (it comes from a measurement with the margin the row names);
- ``STOP``    the arm is not what the design assumes. Do not go on with what the row names; call the build session;
- ``decide``  measured, and the number is the owner's to set.

Five are none, and say why: ``missing`` (no record), ``older`` (measured before the arm, or the board's firmware, was changed),
``failed`` (the newest record it rests on failed), ``not run`` (broken off, or this part left out), ``unanswered`` (it ran and does not
say it: a joint that nobody can tell, a number that is not there).

**„keep" is said only when the data show it.** A rule reads through ``Said``, which hands out the newest record of each joint and case
and raises ``NoAnswer`` with one of the five words for everything else; the worst joint decides, and a joint without an answer is never
left out. ``RULES`` holds one row for every entry: the gates it rests on, the field, the rule, and what happens otherwise
(``test_native_bench_values.py`` holds the two lists to each other, and every rule to records that are subtly wrong).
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

import b2_power as b2  # noqa: E402
import b4_link_loss as b4  # noqa: E402
import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
import hil_checklist as hil  # noqa: E402
import p7_ota_power_cut as p7  # noqa: E402
import shoulder_load  # noqa: E402
import unmeasured  # noqa: E402
import x12_leader_noise as x12  # noqa: E402
import x1_planner as x1  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
import x4_jumps as x4  # noqa: E402
import x5_stops as x5  # noqa: E402
import x8_noise_heat as x8  # noqa: E402
import x9_cycle_time as x9  # noqa: E402
import x10_dead_zone as x10  # noqa: E402
from lib import bench_bus, hat_bars, record, records, trips  # noqa: E402

KEEP, CHANGE, STOP, DECIDE = "keep", "change", "STOP", "decide"
MISSING, OLDER, FAILED, NOT_RUN, UNANSWERED = "missing", "older", "failed", "not run", "unanswered"
WORDS = {STOP: "STOP", CHANGE: "to change", DECIDE: "to decide", FAILED: "failed", OLDER: "older than a change", UNANSWERED: "unanswered", NOT_RUN: "not run",
         MISSING: "without a record", KEEP: "kept"}        # in the order of the list
NO_ANSWER = (MISSING, OLDER, FAILED, NOT_RUN, UNANSWERED)
SERVOS = ("1", "2", "3", "4", "5", "6")
CURRENT_MA = 6.5
HELD_CYCLES = 8                      # a top speed kept for so long is the joint's limit
FORCE_MOST_N = 140.0                 # a hand or a finger, quasi-static (ISO/TS 15066 Annex A, an adult's): PF-1's reference
GAP_MS, GAPS_AN_HOUR = (40, 300), 1  # shorter ones the board bridges at any speed of a program; longer ones end a motion by any rule
START_BOUND_TICKS = 195              # 0.30 rad: the step a teleoperation's start may make (edubotics_armlink.teleop)
C1B, C1B_S = [(pose, g) for pose in ("home", "stretched") for g in (0, 20, 50, 100)], 120.0        # the holds, two minutes each
MOST_OF = 0.8                        # of the time a long run is asked to last: less does not answer for it
READINGS = int(100 * (x12.REST_S + x12.HAND_S + x12.MOVE_S))      # of the leader in a whole X12, a hundred a second
IN_TIME_MS, APP_WAITS_S = 20.0, 2.0  # leader_bus.REPLY_TIMEOUT_S, client.REQUEST_TIMEOUT_S (the test holds them)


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


class NoAnswer(Exception):
    """The records do not carry what the rule needs: one of ``NO_ANSWER``, and why."""

    def __init__(self, word, why, *ids):
        super().__init__(why)
        self.word, self.why, self.records = word, why, tuple(ids)


def about(gate, parameters):
    return gate + "".join(f", {k} {v}" for k, v in parameters.items())


def first(sentences, n=2):
    return "; ".join(str(s) for s in list(sentences)[:n]) or "no reason given"


class Said:
    """The records of one arm, asked the way the rules need them: everything but a good answer is a ``NoAnswer``."""

    def __init__(self, docs, arm_serial):
        """``docs``: the oldest first, as ``records.load`` gives them."""
        self.arm, self.docs = arm_serial, records.marked(list(docs))

    def of(self, gate, **parameters):
        """The records that count, oldest first."""
        return records.of(self.docs, gate, self.arm, **parameters)

    def _none(self, gate, **parameters):
        older = records.of(self.docs, gate, self.arm, older=True, **parameters)
        if older:
            return NoAnswer(OLDER, f"{about(gate, parameters)}: {older[-1].get('older')}", older[-1]["record_id"])
        return NoAnswer(MISSING, f"no record of {about(gate, parameters)}")

    def newest(self, gate, failed=False, **parameters):
        """The newest record of the gate, which came to its end and (unless a failure is itself the answer: ``failed``) did not fail."""
        found = self.of(gate, **parameters)
        if not found:
            raise self._none(gate, **parameters)
        return self._good(found[-1], failed)

    @staticmethod
    def _good(doc, failed=False):
        summary, a = doc["summary"], doc["record_id"]
        if not records.whole(doc):
            left = summary.get("not_run") or summary.get("ended_by") or summary.get("stopped_by") or "ended by the operator"
            raise NoAnswer(NOT_RUN, f"{doc['gate']} did not come to its end: {first(left if isinstance(left, dict) else [left])}", a)
        if doc["verdict_by_script"] == "fail" and not failed:
            raise NoAnswer(FAILED, f"the newest {doc['gate']} failed: {first(summary.get('failures', ()))}", a)
        return doc

    def cases(self, gate, names, failed=False, **parameters):
        """{case: (its numbers, its failures, the record's id)}, of every one of ``names`` the newest."""
        docs = self.of(gate, **parameters)
        found, out = records.cases(docs), {}
        for name in names:
            if name not in found:
                why = next((d["summary"]["not_run"][name] for d in reversed(docs) if name in d["summary"].get("not_run", {})), None)
                if why is None:
                    raise self._none(gate, **parameters) if not docs else NoAnswer(NOT_RUN, f"{about(gate, parameters)}: {name} did not run", docs[-1]["record_id"])
                raise NoAnswer(NOT_RUN, f"{about(gate, parameters)}, {name}: {why}", docs[-1]["record_id"])
            numbers, a = found[name]
            wrong = numbers.get("failures", [])
            if wrong and not failed:
                raise NoAnswer(FAILED, f"{about(gate, parameters)}, {name}: {first(wrong)}", a)
            out[name] = (numbers, wrong, a)
        return out

    def hold(self, pose, grams=0.0, seconds=C1B_S, failed=False):
        """The newest hold of this pose and load, held for as long as it was asked, and for ``seconds`` at least."""
        what = f"RG-H1 at {pose} with {grams:.0f} g for {seconds / 60:.0f} minutes"
        def of(older):
            return [d for d in records.holds(self.docs, self.arm, pose, float(grams), older=older) if d["parameters"]["hold_s"] >= seconds]
        found = of(False)
        if not found:
            older = of(True)
            raise NoAnswer(OLDER, f"{what}: {older[-1]['older']}", older[-1]["record_id"]) if older else NoAnswer(MISSING, f"no record of {what}")
        doc = self._good(found[-1], failed)
        held, asked = number(doc["summary"].get("held_s"), f"{what}: how long it was held", doc["record_id"]), doc["parameters"]["hold_s"]
        if held < max(seconds, asked):
            raise NoAnswer(NOT_RUN, f"{what}: held for {held:.0f} of {max(seconds, asked):.0f} s", doc["record_id"])
        other = doc["verdict_by_script"] != "fail" and shoulder_load.not_as_said(self.docs, self.arm, doc)
        if other:
            raise NoAnswer(MISSING, f"{what}, not measured: {other}", doc["record_id"])
        return doc

    def loose(self, prefix):
        """The register dumps of loose servos whose serial begins with ``prefix``."""
        found = [d for d in self.docs if d["gate"] == "B9" and d["rig"]["arm_serial"].startswith(prefix) and d["parameters"].get("servos") == "loose"]
        if not found:
            raise NoAnswer(MISSING, f"no register dump of a loose servo ({prefix}…)")
        return found


def number(value, what, *ids):
    """``value`` when it is a number that means something."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise NoAnswer(UNANSWERED, f"{what} is not known ({value})", *ids)
    return value


def per_servo(table, field, what, *ids):
    """{servo: the number} of all six, none left out."""
    return {sid: number((table.get(sid) or {}).get(field), f"servo {sid}: {what}", *ids) for sid in SERVOS}


def _registers(said, name):
    """(the arm's newest register dump, {servo: its register ``name``}): all six."""
    doc = said.newest("B9", servos="arm")
    return doc, per_servo(doc["summary"]["servos"], name, name.replace("_", " "), doc["record_id"])


# ── the arm itself ──────────────────────────────────────────────────────────
def joint_signs(said, old):
    doc = said.newest("VR3", failed=True)
    moves, a = doc["summary"].get("moves", []), doc["record_id"]
    if [m.get("joint") for m in moves] != [1, 2, 3, 4, 5, 6]:
        raise NoAnswer(NOT_RUN, "not all six joints were turned", a)
    turns = [number(m.get("delta_ticks"), f"how far joint {m['joint']} was turned", a) for m in moves]
    if any(turn == 0 for turn in turns):
        raise NoAnswer(UNANSWERED, "a joint was not turned", a)
    wrong = [m["joint"] for m in moves if m.get("moved_id") != m["joint"]]
    if wrong:
        return Proposal(STOP, old, f"turning joint {wrong[0]} moved servo {moves[wrong[0] - 1].get('moved_id')}: the servos are not in their places", (a,))
    signs = [1 if turn > 0 else -1 for turn in turns]
    if signs == list(old):
        return Proposal(KEEP, old, "every joint's reading rose when it was turned its positive way", (a,))
    return Proposal(STOP, signs, "a joint runs the other way: do not energise the arm (the driver's and the board's signs both change)", (a,))


def joint_limits(said, old):
    docs = said.of("VR11")
    if docs and "contact_plus" in docs[-1]["summary"]:                    # seen by hand, under today's product
        doc = said.newest("VR11", failed=True)
        touched, a = [doc["summary"].get(k) for k in ("contact_plus", "contact_minus")], doc["record_id"]
        gap, ids = doc["summary"].get("gap_plus_mm"), (a,)
        blocked = []
    else:
        found = said.cases("VR11", ("plus", "minus"), failed=True)
        touched, ids = [n.get("contact") for n, _f, _a in found.values()], tuple(sorted({a for _n, _f, a in found.values()}))
        gap, blocked = found["plus"][0].get("gap_mm"), [f for _n, failures, _a in found.values() for f in failures]
    if None in touched:
        raise NoAnswer(UNANSWERED, "nobody said whether something touches at joint 4's ends", *ids)
    if not any(touched) and not blocked:
        return Proposal(KEEP, old, f"joint 4 reaches both limits and nothing touches (gap {gap} mm at +110°)", ids)
    return Proposal(STOP, [*old[:3], [-1.7453, 1.7453], *old[4:]], "joint 4 touches or is blocked at a limit; safe meanwhile: 100 degrees "
                    "either way, and no program that goes beyond", ids)


def goal_speed_cap(said, old):
    """X4's jumps of a radian at Acceleration 254, the only motion of the bench long and hard enough to come to the cap. The slowest joint
    answers: the claw, which carries nothing, comes to it on any arm."""
    found = said.cases("X4", [f"far:{j}" for j in SERVOS], failed=True, acceleration=254, tracker=False)
    ids = tuple(sorted({a for _n, _f, a in found.values()}))
    speeds = {c[-1]: (number(n.get("top_speed_ticks_s"), f"joint {c[-1]}'s top speed", *ids), number(n.get("cycles_at_top_speed"), "how long it kept it", *ids))
              for c, (n, _f, _a) in found.items()}
    slow = {j: v for j, (v, _held) in speeds.items() if v < 0.9 * old}
    limited = {j: v for j, v in slow.items() if speeds[j][1] >= HELD_CYCLES}
    if limited:
        joint = min(limited, key=limited.get)
        return Proposal(CHANGE, int(limited[joint] // 10 * 10), f"joint {joint} runs at {limited[joint]} ticks/s and no faster: a faster goal runs away "
                        "from it", ids)
    if slow:
        raise NoAnswer(UNANSWERED, f"joint(s) {', '.join(sorted(slow))} still sped up after a radian ({min(slow.values())} ticks/s at least): whether they come to "
                       "the cap nobody saw", *ids)
    return Proposal(KEEP, old, f"every joint runs at the cap, the slowest at {min(v for v, _h in speeds.values())} ticks/s", ids)


def _pull_in(said):
    """(the record's id, [(the case, the servo, ticks outside before, ticks outside after)]) of the newest PULL-IN."""
    doc = said.newest("PULL-IN")
    out, a = [], doc["record_id"]
    for name in ("claw_closed", "joint2_back_stop"):
        case = doc["summary"]["cases"].get(name)
        if case is None:
            raise NoAnswer(NOT_RUN, f"PULL-IN: {name} did not run", a)
        if case.get("skipped"):
            if name == "claw_closed":
                raise NoAnswer(NOT_RUN, "PULL-IN: the claw's case was left out", a)
            continue                             # joint 2 cannot reach its rear stop on this arm
        if not case.get("after_pull_in"):
            raise NoAnswer(FAILED, f"PULL-IN, {name}: {(case.get('energised') or {}).get('message') or 'no reading after the torque came on'}", a)
        before, after = (per_servo(case[k] or {}, "excess_ticks", "how far outside its window", a) for k in ("before", "after_pull_in"))
        out += [(name, sid, before[sid], after[sid]) for sid in SERVOS]
    return a, out


def seed_speed(said, old):
    a, rows = _pull_in(said)
    _case, sid, _before, worst = max(rows, key=lambda r: r[3])
    if worst <= 4:
        return Proposal(KEEP, old, f"every joint came into its window, at most {worst} ticks short of it" if any(r[2] > 0 for r in rows) else
                        "no joint can rest outside its window on this arm: there is nothing to pull in", (a,))
    return Proposal(STOP, old, f"servo {sid} stayed {worst} ticks outside its window: the tower check refuses more than 4 "
                    "(a driver rule, the owner's)", (a,))


def boot_tolerance(said, old):
    a, rows = _pull_in(said)
    worst = max(r[2] for r in rows)
    if 2 * worst <= old:
        return Proposal(KEEP, old, f"a limp joint rested at most {worst} ticks outside its window: half of the tolerance is left", (a,))
    return Proposal(STOP, old, f"a limp joint rests {worst} ticks outside its window: a wider tolerance is a safety rule, the owner's. "
                    "Safe meanwhile: lay the arm well inside its range", (a,))


def edge_margin(said, old):
    found = said.cases("B10", ("edge-2", "edge-3"), failed=True)
    ids, wrong = tuple(sorted({a for _n, _f, a in found.values()})), [f for _n, failures, _a in found.values() for f in failures]
    if wrong:
        return Proposal(STOP, old, "; ".join(wrong) + ". Do not energise a joint that stands there", ids)
    for name, (n, _f, a) in found.items():
        if not n.get("stop_before_the_edge") and n.get("answer") != "edge":
            raise NoAnswer(UNANSWERED, f"B10, {name}: neither a refusal nor a stop before the edge", a)
    return Proposal(KEEP, old, "both joints are refused at their stop, or their stop lies before the edge", ids)


def goal_edge(said, old):
    found = said.cases("B10", ("truncated-1.0", "truncated-2.0", "truncated-4.36"), failed=True)
    ids = tuple(sorted({a for _n, _f, a in found.values()}))
    worst = max(0, *(number(n.get("overshoot_ticks"), f"B10, {c}: how far joint 3 ran on", *ids) for c, (n, _f, _a) in found.items()))
    if worst >= old:
        return Proposal(STOP, old, f"joint 3 ran {worst} ticks past the clamp: the margin cannot grow beyond 130. Safe meanwhile: a lower speed cap", ids)
    wrong = [f for _n, failures, _a in found.values() for f in failures]
    if wrong:
        raise NoAnswer(FAILED, f"B10: {first(wrong)}", *ids)
    return Proposal(KEEP, old, f"joint 3 ran at most {worst} ticks past the clamp, " + ("under half of the margin" if 2 * worst <= old else
                    "inside the margin, but more than half of it is used"), ids)


def accepted_models(said, old):
    doc = said.newest("VR1", failed=True)
    a, models = doc["record_id"], doc["summary"].get("models", {})
    found = {sid: number(models.get(sid), f"servo {sid}'s model", a) for sid in SERVOS}
    if set(found.values()) == set(old) and doc["verdict_by_script"] == "pass":
        return Proposal(KEEP, old, f"the six servos say {sorted(set(found.values()))}, each in its place", (a,))
    return Proposal(STOP, sorted(set(found.values())), f"the arm is not as designed ({first(doc['summary'].get('failures', ['another servo model']))}): do not "
                    "energise it", (a,))


# ── torque, current, heat ───────────────────────────────────────────────────
def _holds(said):
    """The eight holds of C1b and the two hours at HOME: an answer about holding needs all of them."""
    return [said.hold(pose, g) for pose, g in C1B] + [said.hold("home", 0.0, 7200.0)]


def _worst(holds, field, what):
    """(the largest ``field``, which servo in which hold, the record): every servo of every hold has it."""
    def where(sid, p):
        return f"servo {sid} (at {p['pose']['name']} with {p['payload_g']:.0f} g)"
    return max((value, where(sid, d["parameters"]), d["record_id"]) for d in holds
               for sid, value in per_servo(d["summary"].get("whole", {}), field, what, d["record_id"]).items())


def arm_torque(said, old):
    found, failed = [], []
    for pose, g in C1B:
        doc = said.hold(pose, g, failed=True)
        found.append(doc)
        if doc["verdict_by_script"] == "fail":
            failed.append(f"{pose} with {g} g")
    ids = tuple(d["record_id"] for d in found)
    if failed:
        return Proposal(STOP, old, f"the arm did not hold {', '.join(failed)}. Safe meanwhile: nothing heavier than the last weight that passed", ids)
    load, sid, _a = _worst(found, "max_load_permille", "its load")
    return Proposal(KEEP, old, f"every payload was held; the hardest worked, {sid}, gave {load} per mille of {old}", ids)


def gripper_torque(said, old):
    doc = said.newest("PF-1", point="claw")
    fit, a = doc["summary"].get("fit"), doc["record_id"]
    if not fit:
        raise NoAnswer(UNANSWERED, f"PF-1: no line through the presses ({doc['summary'].get('fit_note')})", a)
    force = number(fit.get("at_max_torque_limit_n"), "PF-1: the force at the cap", a)
    if fit.get("spread_ok") is not True:
        raise NoAnswer(UNANSWERED, "PF-1: the presses lie too close together to say what the cap gives", a)
    if force <= 0:
        raise NoAnswer(UNANSWERED, f"PF-1: {force} N at the cap is no force", a)
    if force <= FORCE_MOST_N:
        return Proposal(KEEP, old, f"the claw presses {force:.0f} N at its cap; {FORCE_MOST_N:.0f} N is the figure usually quoted for a finger", (a,))
    return Proposal(CHANGE, int(old * FORCE_MOST_N / force // 10 * 10), f"the claw presses {force:.0f} N at its cap: less torque in proportion", (a,))


def _blocked(said):
    """The newest B2c of joints 2 and 3; one in which another servo reset is the answer, one that failed otherwise is none."""
    docs = []
    for joint in (2, 3):
        doc = said.newest("B2c", failed=True, joint=joint)
        wrong = doc["summary"].get("failures", [])
        if doc["verdict_by_script"] == "fail" and not any("reset" in w for w in wrong):
            raise NoAnswer(FAILED, f"B2c, joint {joint}: {first(wrong)}", doc["record_id"])
        docs.append((joint, doc, [w for w in wrong if "reset" in w]))
    return docs


def protection_current(said, old):
    blocked, holds = _blocked(said), _holds(said)
    held, sid, a = _worst(holds, "max_current_ma", "its current")
    trip, ids = old * CURRENT_MA, (a, *(d["record_id"] for _j, d, _w in blocked))
    for joint, _doc, wrong in blocked:
        if wrong:
            return Proposal(STOP, old, f"blocking joint {joint} reset another servo ({first(wrong)}): the supply gives way before this trip. Safe meanwhile: "
                            "nothing the arm can run into", ids)
    if held > 0.75 * trip:
        return Proposal(STOP, old, f"{sid} needs {held:.0f} mA to hold, above three quarters of the {trip:.0f} mA it trips at. Safe "
                        "meanwhile: not that pose, and no payload", ids)
    return Proposal(KEEP, old, f"holding needs {held:.0f} mA at most, the trip lies at {trip:.0f}; no blocked joint reset another servo", ids)


def overload_torque(said, old):
    blocked, holds = _blocked(said), _holds(said)
    load, sid, a = _worst(holds, "max_load_permille", "its load")
    ids = (a, *(d["record_id"] for _j, d, _w in blocked))
    trips_at = old * 8                # of a Max_Torque_Limit of 800 per mille
    for joint, doc, _wrong in blocked:
        if not doc["summary"]["blocked_servo"]["status_bits"]:
            return Proposal(STOP, old, f"joint {joint}, blocked, raised no flag in five seconds: the servo's own protection does not act. Never leave the arm "
                            "alone under power", ids)
    if load > 0.9 * trips_at:
        return Proposal(STOP, old, f"{sid} holds with {load} per mille, it trips at {trips_at}. Safe meanwhile: not that pose, and no payload", ids)
    return Proposal(KEEP, old, f"holding takes {load} per mille at most, the trip lies at {trips_at}; joints 2 and 3 trip when they are blocked", ids)


def _x8(said, acceleration):
    """X8's motion on that image, for long enough: (its numbers, the record)."""
    doc = said.newest("X8", failed=True, acceleration=acceleration)
    motion, a = doc["summary"]["cases"].get("motion", {}), doc["record_id"]
    minutes = number(motion.get("minutes"), "X8: how long it ran", a)
    if minutes < MOST_OF * x8.MINUTES and not motion.get("failures"):
        raise NoAnswer(NOT_RUN, f"X8 at {acceleration} ran for {minutes:.0f} of {x8.MINUTES:.0f} minutes", a)
    return motion, doc


def silent_goal(said, old):
    gaps, hours, ids = [], 0.0, []
    for acceleration in (50, 254):
        motion, doc = _x8(said, acceleration)
        if motion.get("failures"):
            raise NoAnswer(FAILED, f"X8 at {acceleration}: {first(motion['failures'])}", doc["record_id"])
        gaps += [ms for ms in motion["silent_ms"] if GAP_MS[0] <= number(ms, "X8: a gap's length", doc["record_id"]) <= GAP_MS[1]]
        hours += motion["minutes"] / 60.0
        ids.append(doc["record_id"])
    said_so = f"{len(gaps)} gaps of {GAP_MS[0]} to {GAP_MS[1]} ms in the servos' answers in {hours:.1f} hours of motion"
    if len(gaps) <= GAPS_AN_HOUR * max(1.0, hours):
        return Proposal(KEEP, old, said_so, tuple(ids))
    return Proposal(CHANGE, START_BOUND_TICKS, f"{said_so}: too many motions end for nothing. The step a teleoperation may begin with, and look at the cables", tuple(ids))


def warn_temperature(said, old):
    long = said.hold("home", 0.0, 7200.0, failed=True)
    warm, sid, a = _worst([long] + [said.hold(pose, g, failed=True) for pose, g in C1B], "max_temperature_c", "its temperature")
    ids = [a]
    for acceleration in (50, 254):
        motion, x = _x8(said, acceleration)
        ids.append(x["record_id"])
        for name, value in per_servo(motion.get("servos", {}), "max_temperature_c", "its temperature in X8", x["record_id"]).items():
            if value > warm:
                warm, sid = value, f"servo {name} (in X8 at {acceleration})"
    if warm + 5 <= old:
        return Proposal(KEEP, old, f"{sid} came to {warm} °C at most: a warning at {old} means something", tuple(ids))
    if warm <= 60:
        return Proposal(CHANGE, min(65, warm + 5), f"{sid} comes to {warm} °C in ordinary use: 5 above it, under the servos' own 70", tuple(ids))
    return Proposal(STOP, old, f"{sid} came to {warm} °C: HOME or the motion is too much for it. Safe meanwhile: ten minutes under power, "
                    "then a break", tuple(ids))


def _stress(said, failed=False):
    """The newest ten minutes of hard motion, nearly all of them."""
    doc = said.newest("B2b", failed=failed)
    seconds = number(doc["summary"].get("stress_s"), "B2b: how long it ran", doc["record_id"])
    if seconds < MOST_OF * b2.STRESS_S and doc["verdict_by_script"] != "fail":
        raise NoAnswer(NOT_RUN, f"B2b ran for {seconds:.0f} of {b2.STRESS_S:.0f} s", doc["record_id"])
    return doc


def warn_current(said, old):
    stress, holds = _stress(said), _holds(said)
    held, sid, a = _worst(holds, "max_current_ma", "its current")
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
    a = stress["record_id"]
    header, rows = raw_table(stress, "health")
    t, sid, ok, ma = (header.index(k) for k in ("t_s", "sid", "ok", "current_ma"))
    read = [(float(r[t]), r[sid], float(r[ma])) for r in rows if r[ok] == "1"]
    silent = set(SERVOS) - {s for _t, s, _c in read}
    if silent:
        raise NoAnswer(UNANSWERED, f"B2b: the current of servo(s) {', '.join(sorted(silent))} was never read", a)
    seconds = longest_above(read, 1500.0)
    if 2 * seconds <= old / 1e6:
        return Proposal(KEEP, old, f"in ten minutes of hard motion no servo stayed above 1.5 A for longer than {seconds:.1f} s", (a,))
    return Proposal(CHANGE, int(math.ceil(2 * seconds) * 1e6), f"a servo stayed above 1.5 A for {seconds:.1f} s in ordinary motion: twice that", (a,))


def warn_voltage(said, old):
    stress = _stress(said, failed=True)
    a = stress["record_id"]
    low = min(per_servo(stress["summary"].get("servos", {}), "min_voltage_dv", "its voltage", a).values())
    if low < old + 2:
        return Proposal(STOP, old, f"a servo saw {low / 10:.1f} V in motion: a warning there would come every day. The supply, its cable or its plug "
                        "is too weak: change it and run B2b again", (a,))
    if stress["verdict_by_script"] == "fail":
        raise NoAnswer(FAILED, f"the newest B2b failed: {first(stress['summary'].get('failures', ()))}", a)
    return Proposal(KEEP, old, f"the lowest voltage in motion was {low / 10:.1f} V", (a,))


def home_pose(said, old):
    doc = said.hold("home", 0.0, 7200.0, failed=True)
    if doc["verdict_by_script"] == "pass":
        return Proposal(KEEP, old, "held for two hours inside every bar", (doc["record_id"],))
    return Proposal(STOP, old, "HOME was not held for two hours: " + first(doc["summary"].get("failures", ()))
                    + ". Another HOME also moves the tower's distances and the arm check", (doc["record_id"],))


def gripper_open(said, old):
    doc = said.newest("VR16", failed=True)
    ratio, a = number(doc["summary"].get("ratio"), "VR16: the blades' ratio", doc["record_id"]), doc["record_id"]
    if doc["verdict_by_script"] == "pass":
        return Proposal(KEEP, old, f"the blades' ratio is {ratio:.3f}, the CAD's 0.947: 0.9 rad opens the claw as drawn", (a,))
    return Proposal(STOP, old, f"the blades' ratio is {ratio:.3f}: every width the claw is told is another one", (a,))


# ── the motion ──────────────────────────────────────────────────────────────
def _planner(said):
    """(X1's verdict over the newest record of every image, the records): all four images, and an answer for every joint."""
    docs = said.of("X1")
    if not docs:
        raise said._none("X1")                      # noqa: SLF001
    dump, most = _registers(said, "maximum_acceleration")
    verdict = x1.judge(docs, min(most.values()))
    ids = tuple(d["record_id"] for d in docs) + (dump["record_id"],)
    if verdict["missing_images"]:
        raise NoAnswer(NOT_RUN, f"X1 did not run on the image(s) {verdict['missing_images']}", *ids)
    if verdict["planner"] == "can not tell":
        raise NoAnswer(UNANSWERED, f"X1 can not tell: {verdict.get('why')}", *ids)
    untold = [j for j, one in verdict["joints"].items() if one["says"] == "can not tell"]
    if untold:
        raise NoAnswer(UNANSWERED, f"X1 has no answer for joint(s) {', '.join(untold)} ({verdict['joints'][untold[0]].get('why')})", *ids)
    return verdict, ids


def _slowest(verdict, ids):
    """(the joint that brakes with the least at image 50, ticks/s²): every joint has a number."""
    found = {j: number(((one.get("acceleration") or {}).get("50") or {}).get("ticks_s2"), f"joint {j}'s acceleration at 50", *ids)
             for j, one in verdict["joints"].items()}
    joint = min(found, key=found.get)
    return joint, found[joint], found


def write_acceleration(said, old):
    verdict, ids = _planner(said)
    if verdict["planner"] == "none":
        return Proposal(KEEP, old, "the register shapes nothing in this servo: today's value does no harm", ids)
    _joint, _least, found = _slowest(verdict, ids)
    joint = max(found, key=lambda j: abs(found[j] / (old * 100.0) - 1))
    if abs(found[joint] / (old * 100.0) - 1) <= 0.2:
        return Proposal(KEEP, old, f"{old} plans with {min(found.values())} to {max(found.values())} ticks/s² in the six joints, as the vendor's unit says", ids)
    return Proposal(STOP, old, f"at joint {joint}, {old} plans with {found[joint]} ticks/s², not {old * 100}: every distance computed from it is wrong", ids)


def moving_acceleration(said, old):
    first_ = write_acceleration(said, old)
    if first_.word != KEEP:
        return first_
    return Proposal(KEEP, old, "today's value; only X7 (programs beside the tower, on today's product) could ask for 254", first_.records)


def stream_acceleration(said, old):
    verdict, ids = _planner(said)
    if verdict["planner"] == "none":
        return Proposal(KEEP, old, "the servo plans nothing: 254 would change nothing (owner MD5)", ids)
    _motion, quiet = _x8(said, 50)
    _motion, loud = _x8(said, 254)
    ids += (quiet["record_id"], loud["record_id"])
    wrong = loud["summary"].get("failures", [])
    if wrong and all("louder than at 50" in w or "°C" in w for w in wrong):
        return Proposal(KEEP, old, "X8 says no to 254: " + first(wrong), ids)
    if wrong:
        raise NoAnswer(FAILED, f"X8 at 254: {first(wrong)}", *ids)
    if loud["verdict_by_script"] != "pass":
        raise NoAnswer(UNANSWERED, f"X8 at 254 has no verdict: {loud['summary'].get('noise')}", *ids)
    also = " Register 85 caps it: provisioning must raise that too (O-V4)." if verdict.get("bounded_by_register") == 85 else ""
    return Proposal(CHANGE, 254, "the servo plans with it and X8 passed (owner MD5; asked first, with the handover bound of B14's C1)." + also, ids)


def stop_acceleration(said, old):
    verdict, ids = _planner(said)
    if verdict["planner"] == "none":
        return Proposal(KEEP, old, "the servos plan nothing: they follow the board's own braking", ids)
    joint, real, _found = _slowest(verdict, ids)
    if real >= 0.85 * old:
        return Proposal(KEEP, old, f"the weakest, joint {joint}, brakes with {real} ticks/s² at today's register", ids)
    return Proposal(CHANGE, int(real // 100 * 100), f"joint {joint} plans with {real} ticks/s² only: the board must not brake harder", ids)


def _through_the_tracker(said, gate, cases):
    """Every case of the gate on bench-254t: a proposal that stops, or None."""
    found = said.cases(gate, cases, failed=True, tracker=True)
    ids = tuple(sorted({a for _n, _f, a in found.values()}))
    wrong = [f"{c}: {f}" for c, (_n, failures, _a) in found.items() for f in failures]
    return ids, wrong, found


def _stops_through_the_tracker(said):
    ids, wrong, found = _through_the_tracker(said, "X5", x5.CASES)
    if not wrong:
        for case, (n, _f, a) in found.items():
            number(n.get("own_servo_ticks"), f"X5, {case}: what this arm's own servo needs", a)
    return ids, wrong


def tracker_stop(said, old):
    ids, wrong = _stops_through_the_tracker(said)
    if wrong:
        return Proposal(STOP, old, f"the tracker's brake: {first(wrong, 3)}. Safe meanwhile: the tracker stays off", ids)
    return Proposal(KEEP, old, "every joint braked inside the bars", ids)


def tracker_loop(said, old):
    ids, wrong, found = _through_the_tracker(said, "X4", x4.CASES)
    if not wrong and any(n.get("knock") is not False for n, _f, _a in found.values()):
        raise NoAnswer(UNANSWERED, "X4: nobody said of every jump whether the arm knocked", *ids)
    more, stops_wrong = _stops_through_the_tracker(said)
    ids = tuple(sorted({*ids, *more}))
    if wrong or stops_wrong:
        return Proposal(STOP, old, f"a jump or a stop through the tracker is not inside the bars ({first(wrong + stops_wrong)}): it stays off until its limits are fitted "
                        "to X2's servo", ids)
    return Proposal(KEEP, old, "jumps and stops through the tracker lie inside the bars", ids)


def stop_distance(said, _old):
    """The owner's to decide (``x5_stops.DECISION``): the farthest the claw ran on, on both images."""
    worst, ids = [], set()
    for tracker, words in ((False, "after a hold"), (True, "after the tracker's brake")):
        found = said.cases("X5", x5.CASES, failed=True, tracker=tracker, acceleration=254)
        cm = {c: number(n.get("claw_ran_on_cm"), f"X5, {c}: how far the claw ran on", a) for c, (n, _f, a) in found.items() if not c.startswith("6:")}
        case = max(cm, key=cm.get)
        worst.append(f"{cm[case]:.0f} cm {words} (joint {case.split(':')[0]})")
        ids |= {a for _n, _f, a in found.values()}
    return Proposal(DECIDE, None, f"the claw ran on for {' and '.join(worst)} at most. How many centimetres are all right is the owner's to say ({x5.DECISION}); no "
                    "release until then", tuple(sorted(ids)))


# ── the board and its bus ───────────────────────────────────────────────────
def _bus(said, failed=False):
    """(the newest B1, its ten rows: five shapes, the arm limp and moved by hand)."""
    doc = said.newest("B1", failed=failed)
    rows = {(c, s): (doc["summary"].get(c) or {}).get(s) for c in ("limp", "moved_by_hand") for s in "12345"}
    gone = [f"{c} shape {s}" for (c, s), row in rows.items() if not row]
    if gone:
        raise NoAnswer(NOT_RUN, f"B1: {first(gone)} did not run", doc["record_id"])
    return doc, list(rows.values())


def reply_margin(said, old):
    doc, rows = _bus(said, failed=True)
    a = doc["record_id"]
    missed = sum(number(r.get("missed"), "B1: the missed replies", a) for r in rows)
    late = max(number(r.get("max_us"), "B1: the longest cycle", a) - number(r.get("p50_us"), "B1: the usual cycle", a) for r in rows)
    if missed:
        return Proposal(CHANGE, 2 * old, f"{missed} replies did not come in time: twice the window, and B1 again. With slower servos X9's bar opens "
                        "again (owner)", (a,))
    if doc["verdict_by_script"] == "fail":
        raise NoAnswer(FAILED, f"the newest B1 failed: {first(doc['summary'].get('failures', ()))}", a)
    if 2 * late <= old:
        return Proposal(KEEP, old, f"no reply was missed; the latest cycle took {late} µs longer than the usual one", (a,))
    return Proposal(CHANGE, int(math.ceil(2 * late / 100) * 100), f"no reply was missed, but one cycle took {late} µs longer than the usual one, more than half of the "
                    "window: twice that", (a,))


def probe_timeout(said, old):
    found = said.cases("HIL", ("brown-out",), failed=True)["brown-out"]
    doc, rows = _bus(said)
    ids = (doc["record_id"], found[2])
    if found[1]:
        return Proposal(STOP, old, "after the 12 V came back: " + "; ".join(found[1]), ids)
    first_bytes = [[number(t, "B1: how soon a servo answers", doc["record_id"]) for t in r.get("t_first_byte_median_us") or ()] for r in rows]
    if any(len(six) != 6 or not all(0 < t < 65535 for t in six) for six in first_bytes):
        raise NoAnswer(UNANSWERED, "B1: how soon a servo answers was not seen for all six in every shape", doc["record_id"])
    slowest = max(t for six in first_bytes for t in six)
    if 2 * slowest > old:
        return Proposal(CHANGE, 2 * slowest, f"a servo answers only after {slowest} µs: twice that", ids)
    return Proposal(KEEP, old, f"a servo answers within {slowest} µs, and all of them are found again after the 12 V came back", ids)


def link_baud(said, old):
    doc = said.newest("S13c", failed=True)
    s, a = doc["summary"], doc["record_id"]
    if number(s.get("lost"), "S13c: the lost round trips", a):
        return Proposal(CHANGE, old // 2, f"{s['lost']} round trips were lost: half the rate, and S13c again", (a,))
    p99, n = number(s.get("p99_ms"), "S13c: its times", a), number(s.get("round_trips"), "S13c: how many", a)
    if n < 10_000 * MOST_OF:
        raise NoAnswer(NOT_RUN, f"S13c: {n} of 10 000 round trips", a)
    if p99 < 5.0:
        return Proposal(KEEP, old, f"{n} round trips, none lost, 99 in 100 under {p99:.1f} ms", (a,))
    return Proposal(STOP, old, f"99 in 100 round trips take {p99:.1f} ms on this computer, 5 is the most: another computer or its driver", (a,))


def flash_size(said, old):
    doc = said.newest("B9", servos="arm")
    said_by, a = (doc["summary"].get("esptool") or {}).get("flash-id"), doc["record_id"]
    size = re.search(r"flash size:?\s*([0-9]+)\s*MB", (said_by or {}).get("output", ""), re.IGNORECASE)
    if size is None:
        raise NoAnswer(UNANSWERED, "esptool did not name a flash size: run B9 again with --hat-port", a)
    if int(size.group(1)) >= 4:
        return Proposal(KEEP, old, f"the chip has {size.group(1)} MB", (a,))
    return Proposal(STOP, old, f"the chip has {size.group(1)} MB: the image and its spare copy do not fit", (a,))


def _twice(gate, case, key, per_s, value_per_s, what, others=lambda said: []):
    """The rule of a time: at least twice the longest one measured, in whole seconds. ``case`` must have run; what it took is the answer also when it
    failed for being too slow. ``per_s``, ``value_per_s``: how many of the record's units, and of the value's, a second has."""
    def compute(said, old):
        numbers, wrong, a = said.cases(gate, (case,), failed=True)[case]
        worst, by = max([(number(numbers.get(key), f"{gate}, {case}: {what}", a), a), *others(said)])
        if worst <= 0:
            raise NoAnswer(UNANSWERED, f"{what} took no time: that was not measured", by)
        seconds = worst / per_s
        if 2 * seconds > old / value_per_s:
            return Proposal(CHANGE, math.ceil(2 * seconds) * value_per_s, f"{what} took {1000 * seconds:.0f} ms: twice that", (by,))
        if wrong:
            raise NoAnswer(FAILED, f"{gate}, {case}: {first(wrong)}", a)
        return Proposal(KEEP, old, f"{what} took {1000 * seconds:.0f} ms at most", (by,))
    return compute


def _every_cut(key):
    """The same number of every other case of P7 that has it: a cut in the transfer has no end."""
    return lambda said: [(n[key], a) for n, a in records.cases(said.of(p7.GATE)).values() if n.get(key) is not None]


task_watchdog = _twice(p7.GATE, "trials-cut-off", "longest_flash_operation_us", 1_000_000, 1, "the longest flash operation", _every_cut("longest_flash_operation_us"))
end_deadline = _twice(p7.GATE, "trials-cut-off", "end_ms", 1000, 1000, "the check of a whole image", _every_cut("end_ms"))
unlock_deadline = _twice("HIL", "passthrough-idle", "unlock_ms", 1000, 1000, "the check of a signature")


def bus_baud(said, old):
    doc, rows = _bus(said, failed=True)
    a = doc["record_id"]
    corrupt = max(number(r.get("corrupt_fraction"), "B1: the damaged replies", a) for r in rows)
    if corrupt >= 1e-4:
        return Proposal(STOP, 500_000, f"{corrupt:.1e} of the replies were damaged: the line's edges. Half the rate doubles every cycle, so the cable "
                        "and the pull-up come first", (a,))
    if doc["verdict_by_script"] == "fail":
        raise NoAnswer(FAILED, f"the newest B1 failed: {first(doc['summary'].get('failures', ()))}", a)
    return Proposal(KEEP, old, f"{corrupt:.1e} of the replies were damaged at most", (a,))


def return_delay(said, old):
    doc, values = _registers(said, "return_delay")
    a = doc["record_id"]
    if set(values.values()) != {0}:
        return Proposal(KEEP, False, f"the arm's servos read {sorted(set(values.values()))}: provisioning does not stick there, checking "
                        "it would refuse a good arm", (a,))
    dumps = said.loose("loose-")
    factory = {number(s.get("return_delay"), "a loose servo's register 7", d["record_id"]) for d in dumps for s in d["summary"]["servos"].values()}
    ids = (a, *(d["record_id"] for d in dumps))
    if 0 in factory:
        raise NoAnswer(UNANSWERED, "a servo from the shop reads 0 too: whether provisioning wrote it nobody can tell", *ids)
    return Proposal(CHANGE, True, f"all six read the 0 that provisioning wrote, new servos read {sorted(factory)}: the register is real and may be "
                    "checked at the start", ids)


def phase_expected(said, old):
    doc, phases = _registers(said, "phase")
    _doc, models = _registers(said, "model")
    by_model, a = {}, doc["record_id"]
    for sid in SERVOS:
        by_model.setdefault(models[sid], set()).add(phases[sid])
    if any(len(v) != 1 for v in by_model.values()):
        return Proposal(KEEP, old, f"servos of one model differ ({ {m: sorted(v) for m, v in by_model.items()} }): only the multi-turn bit "
                        "stays judged", (a,))
    return Proposal(CHANGE, {m: next(iter(v)) for m, v in sorted(by_model.items())}, "what the provisioned servos read, one byte a model", (a,))


def cycle_bar(said, old):
    found = {**said.cases("X9", x9.CASES, failed=True, tracker=True), **said.cases("HIL", ("cycle-time",), failed=True)}
    ids = tuple(sorted({a for _n, _f, a in found.values()}))
    most = max(number(n.get("max_cycle_us"), f"{c}: its longest cycle", a) for c, (n, _f, a) in found.items())
    if most > old:
        return Proposal(STOP, old, f"a cycle took {most / 1000:.2f} ms: the servos answer more slowly than assumed. The owner's bar opens again; the "
                        "10 ms themselves hold up to about 7", ids)
    wrong = [f"{c}: {f}" for c, (_n, failures, _a) in found.items() for f in failures]
    if wrong:
        raise NoAnswer(FAILED, first(wrong), *ids)
    return Proposal(KEEP, old, f"the longest cycle took {most / 1000:.2f} ms", ids)


# ── the checklist's own ─────────────────────────────────────────────────────
def key_debounce(said, old):
    found = said.cases("HIL", [f"boot-key-{m}" for m in hil.KEY_MOTIONS], failed=True)
    ids = tuple(sorted({a for _n, _f, a in found.values()}))
    wrong = [f for _n, failures, _a in found.values() for f in failures]
    if not wrong:
        return Proposal(KEEP, old, "each press was one press, and seen", ids)
    if any("stop_key events" in f for f in wrong):
        return Proposal(CHANGE, 5, f"one press was several ({first(wrong)}): 50 ms, and the four items again", ids)
    return Proposal(STOP, old, first(wrong) + ". Safe meanwhile: the 12 V switch is the stop, not the key", ids)


def restart_time(said, old):
    numbers, _failures, a = said.cases("HIL", ("probe-while-booting",))["probe-while-booting"]
    slowest = number(numbers.get("slowest_answer_s"), "the slowest start", a)
    if number(numbers.get("starts"), "how many starts", a) < hil.BOOTS:
        raise NoAnswer(NOT_RUN, f"{numbers['starts']} of {hil.BOOTS} starts", a)
    if slowest <= 0:
        raise NoAnswer(UNANSWERED, "a board that answers in no time did not start", a)
    if 2 * slowest <= old:
        return Proposal(KEEP, old, f"the slowest of {numbers['starts']} starts answered after {slowest:.2f} s", (a,))
    return Proposal(CHANGE, float(math.ceil(2 * slowest)), f"a start took {slowest:.2f} s: twice that", (a,))


def rtc_share(said, old):
    name = "idle-across-restart"
    said.cases("HIL", (name,))                 # the newest one is good, or this says what is wrong
    runs = [(d["summary"]["cases"][name], d["record_id"]) for d in said.of("HIL") if name in d["summary"].get("cases", {}) and name not in d["summary"]["not_run"]]
    ids = tuple(a for _n, a in runs)
    if len(runs) < 2:
        raise NoAnswer(NOT_RUN, f"the checklist's {name} ran once: it is needed cold and warm", *ids)
    if any(n["failures"] for n, _a in runs):
        raise NoAnswer(FAILED, f"{name}: {first(f for n, _a in runs for f in n['failures'])}", *ids)
    fast = max(number(n.get("rtc_rate"), "the oscillator's rate", *ids) for n, _a in runs)
    if min(n["rtc_rate"] for n, _a in runs) <= 0.5:
        raise NoAnswer(UNANSWERED, "an oscillator at half its rate is no measurement", *ids)
    if fast <= 1.02:
        return Proposal(KEEP, old, f"the oscillator runs at most {100 * (fast - 1):+.1f} % beside its own measurement; 5.2 % is allowed for", ids)
    value = math.floor(100.0 / (fast + 0.03))
    if value >= 85:
        return Proposal(CHANGE, value, f"the oscillator runs {100 * (fast - 1):+.1f} % fast: that and 3 % more are taken off", ids)
    return Proposal(STOP, old, f"the oscillator runs {100 * (fast - 1):+.1f} % fast: another clock source (sdkconfig)", ids)


def dtr_bar(said, old):
    numbers, failures, a = said.cases("HIL", ("dtr-alone",), failed=True)["dtr-alone"]
    took = number(numbers.get("latched_after_us"), "how soon the board saw the line", a)
    if took <= 0.75 * old:
        if failures:
            raise NoAnswer(FAILED, f"dtr-alone: {first(failures)}", a)
        return Proposal(KEEP, old, f"the board saw the line after {took / 1000:.0f} ms", (a,))
    if took <= 100_000:
        return Proposal(CHANGE, int(math.ceil(1.5 * took / 10_000) * 10_000), f"the line's way took {took / 1000:.0f} ms: half as much again", (a,))
    return Proposal(STOP, old, f"the board saw the line only after {took / 1000:.0f} ms", (a,))


# ── the bench's own bars ────────────────────────────────────────────────────
def rest_ticks(said, old):
    found = said.cases("X10", x10.CASES)
    ids = tuple(sorted({a for _n, _f, a in found.values()}))
    beside = {c: abs(number(n.get("rests_from_its_goal_ticks"), f"joint {c}: where it rests", a) - abs(number(n.get("held_down_ticks"), "what holds it down", a)))
              for c, (n, _f, a) in found.items()}
    joint = max(beside, key=beside.get)
    worst = beside[joint]
    if 1.5 * worst <= old:
        return Proposal(KEEP, old, f"beside gravity a joint rests at most {worst:.1f} ticks from its goal", ids)
    if 2 * worst <= 30:
        return Proposal(CHANGE, math.ceil(2 * worst), f"joint {joint} rests {worst:.1f} ticks from its goal: twice that", ids)
    return Proposal(STOP, old, f"joint {joint} rests {worst:.1f} ticks from its goal, beside what gravity takes: more play than a sound servo has", ids)


def sag_factor(said, old):
    """Of the three joints gravity pulls at, each by its newest fit: X2 may have been broken off and finished on another day."""
    fits = x2.fits_of(said.docs, said.arm)
    docs = said.of("X2", trial=None)
    if not docs:
        raise said._none("X2")                      # noqa: SLF001
    if docs[-1]["verdict_by_script"] == "fail":
        raise NoAnswer(FAILED, f"the newest X2 failed: {first(docs[-1]['summary'].get('failures', ()))}", docs[-1]["record_id"])
    ids = tuple(sorted({a for _fit, a in fits.values()}))
    shares = {}
    for joint in ("2", "3", "4"):
        if joint not in fits:
            raise NoAnswer(NOT_RUN, f"X2 has not measured joint {joint}", *ids)
        fit, a = fits[joint]
        if not x2.explained(fit):
            raise NoAnswer(UNANSWERED, f"X2's model does not explain joint {joint} (it misses by {fit['validation_rms_ticks']} ticks)", a)
        shares[joint] = number(fit.get("sag_share"), f"joint {joint}: how far it hangs", a)
    joint = max(shares, key=shares.get)
    share = shares[joint]
    if min(shares.values()) < 0:
        raise NoAnswer(UNANSWERED, "a joint that hangs upwards is no measurement of its sag", *ids)
    if share <= old:
        return Proposal(KEEP, old, f"joint {joint} hangs {share:.2f} times the tower guard's design, the others less; the guard counts on up to {old}", ids)
    return Proposal(STOP, old, f"joint {joint} hangs {share:.2f} times the tower guard's design, the guard counts on {old} at most: {hat_bars.TOWER_COUNTS_ON_LESS}", ids)


def loop_lag(said, old):
    verdict, ids = _planner(said)
    lags = {j: number(one.get("tau_ms"), f"joint {j}: what its loop trails by", *ids) / 1000 for j, one in verdict["joints"].items()}
    joint = max(lags, key=lags.get)
    slow = lags[joint]
    if slow <= old:
        return Proposal(KEEP, old, f"the slowest loop, joint {joint}'s, trails by {slow * 1000:.0f} ms", ids)
    if slow <= hat_bars.OWN_LAG_MOST_S:
        return Proposal(CHANGE, math.ceil(slow * 1000) / 1000, f"joint {joint}'s loop trails by {slow * 1000:.0f} ms", ids)
    return Proposal(STOP, old, f"joint {joint} trails by {slow * 1000:.0f} ms: its gain, its supply or its gears", ids)


STOPS = tuple(c for c in b4.CASES if not c.endswith(("suspend-0.2", "suspend-0.5")))      # the cases in which the board stops the arm


def _stops(said):
    """[(the case, the numbers of its stop, its failures, the record)] of B4: every one of them."""
    out = []
    for case, (n, failures, a) in said.cases("B4", STOPS, failed=True).items():
        parts = [(case, n)] if case != "setpoint" else [("the gap", n.get("gap") or {}), ("setpoint", n.get("loss") or {})]
        out += [(name, numbers, failures, a) for name, numbers in parts]
    return out


def settle_most(said, old):
    found = _stops(said)
    for name, _n, failures, a in found:
        if any("did not come to rest" in f for f in failures):
            return Proposal(STOP, old, f"{name}: {first(failures)}", (a,))
    most, a = max((number(n.get("settled_after_us"), f"{name}: when the arm stood still", a), a) for name, n, _f, a in found)
    if 2 * most <= old * 1e6:
        return Proposal(KEEP, old, f"the arm stood still {most / 1e6:.2f} s after a stop at most", (a,))
    if most <= 1.5e6:
        return Proposal(CHANGE, math.ceil(2 * most / 1e5) / 10, f"the arm needed {most / 1e6:.2f} s: twice that", (a,))
    return Proposal(STOP, old, f"the arm needed {most / 1e6:.2f} s to stand still after a stop", (a,))


def still_time(said, old):
    found = [(number(n.get("moved_after_hold_ticks", n.get("moved_ticks")), f"{name}: whether the arm moved again", a), a) for name, n, _f, a in _stops(said)]
    most, a = max(found)
    if most <= 3:
        return Proposal(KEEP, old, f"an arm that stood still for {old} s moved by {most} ticks at most after it", (a,))
    return Proposal(CHANGE, 2 * old, f"an arm that seemed to stand moved {most} ticks more: look twice as long", (a,))


def dark_luma(said, old):
    """The scene is called too dark below it, so nothing may be lost above it; and it warns no more than 10 too early."""
    doc = said.newest("S-CAM-9")
    a, seen = doc["record_id"], doc["summary"]
    lost = number(seen.get("tag_lost_at"), "the brightness at which a tag was lost", a)
    worst = max(lost, lost if seen["slow_at"] is None else number(seen["slow_at"], "the brightness at which the pictures came slowly", a))
    if worst <= old <= worst + 10:
        return Proposal(KEEP, old, f"the first tag was lost, or the pictures came slowly, at {worst:g} of 255", (a,))
    return Proposal(CHANGE, math.ceil(worst), f"the first tag was lost, or the pictures came slowly, at {worst:g} of 255", (a,))


# ── the leader ──────────────────────────────────────────────────────────────
def leader_models(said, old):
    docs = said.loose("C0")
    ids = tuple(d["record_id"] for d in docs)
    models = sorted({number(s.get("model"), "a sample's model", *ids) for d in docs for s in d["summary"]["servos"].values()})
    if set(models) <= set(old):
        return Proposal(KEEP, old, f"the samples say {models}", ids)
    return Proposal(CHANGE, models, "what the samples say; only the type that is ordered stays in the list", ids)


def leader_voltage(said, old):
    docs = said.loose("C0")
    ids = tuple(d["record_id"] for d in docs)
    values = [tuple(number(s.get(k), f"a sample's {k.replace('_', ' ')}", *ids) for k in ("min_voltage_limit", "present_voltage", "max_voltage_limit"))
              for d in docs for s in d["summary"]["servos"].values()]
    if all(old[0] <= now <= old[1] and low <= now <= high for low, now, high in values):
        return Proposal(KEEP, old, f"the samples read {sorted({now for _l, now, _h in values})} tenths of a volt on their supply, inside their own limits", ids)
    return Proposal(STOP, old, f"a sample reads (least, now, most) {values} tenths of a volt: the supply is not this servo's. Switch it off", ids)


def _relay(said, field, what):
    """The worst of the relay's two clocks, each by its newest run: either may be the one that ships."""
    found = []
    for tick in ("timer", "state"):
        doc = said.newest("X12", failed=True, relay_tick=tick)
        found.append((number((doc["summary"].get("relay") or {}).get(field), f"X12 ({tick}): {what}", doc["record_id"]), doc["record_id"]))
    return max(v for v, _a in found), tuple(a for _v, a in found)


def grace(said, old):
    late, ids = _relay(said, "p99_9_late_us", "how late a row comes")
    return Proposal(KEEP, old, f"a row came {late / 1000:.1f} ms late once in a thousand", ids) if late <= old else \
        Proposal(CHANGE, int(math.ceil(late / 1000) * 1000), f"a row came {late / 1000:.1f} ms late once in a thousand", ids)


def teleop_age(said, old):
    gap, ids = _relay(said, "p99_9_gap_us", "the gap between two rows")
    if gap <= old:
        return Proposal(KEEP, old, f"999 in 1000 gaps between two rows are under {gap / 1000:.1f} ms: no brake in ordinary teleoperation", ids)
    if gap <= 60_000:
        return Proposal(CHANGE, int(math.ceil(gap / 5000) * 5000), f"one gap in a thousand is {gap / 1000:.1f} ms", ids)
    return Proposal(STOP, old, f"one gap in a thousand is {gap / 1000:.1f} ms: this computer relays too unevenly", ids)


def _patience(field, what, of_the_field):
    """A wait for the leader's answers: twice the latest this computer handed over, and a whole check inside what the app waits for one."""
    def compute(said, old):
        found = []
        for tick in ("timer", "state"):
            doc = said.newest("X12", failed=True, relay_tick=tick)
            a, seen = doc["record_id"], doc["summary"].get("answers") or {}
            n, lost, longest, late, check = (number(seen.get(k), f"X12 ({tick}): {k.replace('_', ' ')}", a) for k in (
                "readings", "with_a_servo_missing", "longest_ms", field, "prepare_longest_s"))
            if n < MOST_OF * READINGS:
                raise NoAnswer(NOT_RUN, f"X12 ({tick}) read the leader {n} times, {READINGS} belong to a whole run", a)
            if lost:
                raise NoAnswer(UNANSWERED, f"X12 ({tick}): in {lost} of {n} readings a servo is missing. Whether its answer was lost or came later than 0.12 s "
                               "nobody can tell: look at the leader's cables and run X12 again", a)
            found.append((max(0.0, of_the_field(late)) / 1000, longest, check, a))
        ids, worst, check = tuple(a for *_n, a in found), max(row[0] for row in found), max(row[2] for row in found)
        why = f"{what} {worst * 1000:.0f} ms (the latest answer after {max(row[1] for row in found):.0f} ms)"
        value = old if 2 * worst <= old else math.ceil(round(2 * worst / 0.05, 6)) * 0.05
        if check + value > APP_WAITS_S:
            return Proposal(STOP, round(value, 2), f"{why}; the longest check took {check:.1f} s, and with a wait of {value:.2f} s the app, which waits "
                            f"{APP_WAITS_S:.0f} s, would not hear its end", ids)
        return Proposal(KEEP, old, f"{why}: twice that fits", ids) if value == old else Proposal(CHANGE, round(value, 2), f"{why}: twice that", ids)
    return compute


def _envelope(key, scale, digits=0):
    def compute(said, old):
        doc = said.newest("X3")
        a, seen = doc["record_id"], (doc["summary"].get("envelope") or {}).get(key) or []
        if len(seen) != 6 or not all(number(v, f"X3: joint {j}'s {key}", a) > 0 for j, v in enumerate(seen, 1)):
            raise NoAnswer(UNANSWERED, f"X3: a joint was not moved, or its {key.split('_')[0]} is not known", a)
        value = [min(int(round(1.25 * v * scale, digits)), cap) for v, cap in zip(seen, _CAPS[key])]
        if all(0.8 * o <= v <= 1.05 * o for v, o in zip(value, old)):
            return Proposal(KEEP, old, "this arm's episodes lie where the public ones did (99.9 in 100, a quarter above)", (a,))
        return Proposal(CHANGE, value, "99.9 in 100 of this arm's episodes, a quarter above", (a,))
    return compute


# ── the collision stop ──────────────────────────────────────────────────────
def _fitted(key):
    """A term of the stop's model, joint by joint, out of the newest evaluation of the maps. Never „keep“ and never „change“: the stop counts as signed only by the
    owner's own word."""
    def compute(said, _old):
        doc = said.newest("B6", run="fit")
        a, summary = doc["record_id"], doc["summary"]
        if summary.get("not_taken_over"):
            raise NoAnswer(UNANSWERED, f"the numbers of the fit are not taken over: {summary['not_taken_over']}", a)
        value = [number((summary.get("joints") or {}).get(j, {}).get(key), f"the fit: joint {j}'s {key}", a) for j in "12345"]
        return Proposal(DECIDE, value, f"the fit says {value}. The stop is yours to sign, with the presses and the half hour", (a,))
    return compute


def _hang(said, old):
    """How far each servo stands off its goal for what it carries; and what the presses say of the hold that is built on it."""
    fit = _fitted("hang")(said, old)
    if len(said.newest("B6", run="fit")["summary"].get("arms", ())) < 2:
        fit = Proposal(NOT_RUN, None, "one arm alone: the load maps of a second arm come first (sitting 8). Every school's arm gets this number, and one that hangs less climbs after a stop",
                       fit.records)
    try:
        presses = said.cases("B6", b6.CONTACT_CASES, run="contact")
    except NoAnswer as none:
        if none.word == MISSING:
            return fit                           # before the first press
        raise
    ways = {case: max((number(numbers.get("sank_cm"), f"{case}: how far the claw went after the trip", a), -number(numbers.get("climbs_cm"), f"{case}: how far it climbs", a)), key=abs)
            for case, (numbers, _f, a) in presses.items()}
    ids = tuple(dict.fromkeys((*fit.records, *(a for _n, _f, a in presses.values()))))
    wrong = {case: cm for case, cm in ways.items() if not -b6.CLIMBS_CM <= cm <= b6.SINKS_CM}
    if wrong:
        case, cm = max(wrong.items(), key=lambda one: abs(one[1]))
        return Proposal(STOP, fit.value, f"after a trip the claw went {'down' if cm > 0 else 'up'} by {abs(cm):g} cm ({case}): it holds neither with these numbers nor by this weight", ids)
    return fit._replace(why=f"{fit.why}; after a trip the claw moved by {max(map(abs, ways.values())):g} cm at the most", records=ids)


def _threshold(said, old):
    """θ is judged by what it does: how hard the arm presses until it trips, and that nothing else trips it. Whether anything else ever did, says the list of trips
    alone (``lib/trips.py``), and he reads every one of them: of every arm, with whatever numbers, also when the same thing was done again and was quiet."""
    fit = _fitted("theta")(said, old)
    presses = said.cases("B6", b6.CONTACT_CASES, failed=True, run="contact")
    these = {"stop_numbers": b6.STOP_NUMBERS}
    lifts = said.cases("B6", b6.LIFT_CASES, failed=True, run="lift", **these)
    # every half hour with the numbers the board has now, B6's or X11's: one that is run until it passes is no bar
    soaks = [d for d in b6_fit.of_run(said.docs, said.arm, "soak") if d["parameters"].get("stop_numbers") == b6.STOP_NUMBERS]
    quiet = [d for d in soaks if not b6_fit.was_touched(d)]
    soak = (quiet or soaks)[-1] if soaks else said.newest("B6", failed=True, run="soak", **these)           # which says why there is none
    ids = tuple(dict.fromkeys((*fit.records, *(a for _n, _f, a in (*presses.values(), *lifts.values())), *(d["record_id"] for d in soaks))))
    alone = [t for t in trips.of(said.docs) if trips.false(t)]
    told = "" if not alone else f" WITH NOTHING TOUCHING THE ARM IT TRIPPED {len(alone)} TIME{'S' * (len(alone) != 1)}, and nothing done since takes that back: " + \
        "; ".join(trips.named(t, fit.value) for t in alone) + "."
    wrong = [f"{case}: {f}" for found in (presses, lifts) for case, (_n, failures, _a) in found.items() for f in failures] + \
        [f"{d['record_id']}: {f}" for d in soaks for f in d["summary"].get("failures", ())] + \
        [f"{t['record_id']}: a false trip" for t in alone if t["parameters"]["run"] == "soak" and t["parameters"]["stop_numbers"] == b6.STOP_NUMBERS]
    if wrong:
        return Proposal(STOP, fit.value, f"with these numbers the stop is not right, and no further half hour makes it so: {first(wrong)}.{told}", ids)
    soaked = number(soak["summary"].get("soaked_s"), "the half hour: how long it was", soak["record_id"])
    if soak["verdict_by_script"] != "pass" or soaked < MOST_OF * 60 * b6.MINUTES:
        raise NoAnswer(NOT_RUN, f"the half hour says nothing: {soak['summary'].get('cannot_say') or f'{soaked / 60:.0f} minutes only'}", soak["record_id"])
    force = max(number(n.get("force_n"), f"{case}: the force", a) for case, (n, _f, a) in presses.items() if case.startswith("tip:"))
    ran = f"{len(quiet)} half hour{'s' if len(quiet) != 1 else ''} and the lifts with {b6.LIFT['grams']} g in the claw ran with the numbers the board has now"
    return Proposal(DECIDE, fit.value, f"the fit says {fit.value}. It tripped at {force:g} N at the claw's tip at most. {ran}.{told or ' With nothing touching the arm it never tripped.'} "
                                       f"More than {b6.LIFT['grams']} g may read as a collision. The stop is yours to sign, and with it that weight", ids)


def _maps(said):
    return said.cases("B6", b6.CASES, run="maps")


def speed_gate(said, old):
    steps, a = max((number(n.get("speed_read_at_rest_steps"), f"the maps, {case}: the speed read at rest", a), a) for case, (n, _f, a) in _maps(said).items())
    now = steps * b6.spec.RAD_PER_TICK
    if steps <= b6.model.GATE_STEPS:
        return Proposal(KEEP, old, f"an arm at rest reads {now:.3f} rad/s at most, 999 times in 1000: the stop judges it", (a,))
    return Proposal(DECIDE, math.ceil(100 * now) / 100, f"an arm at rest reads up to {now:.3f} rad/s: the stop would look away from an arm that stands. A wider gate is a rule of "
                                                        "safety, the owner's, and needs the fit again", (a,))


def stale_cycles(said, old):
    n, a = max((number(n.get("missed_in_a_row"), f"the maps, {case}: the replies lost in a row", a), a) for case, (n, _f, a) in _maps(said).items())
    if n <= old:
        return Proposal(KEEP, old, f"no servo missed more than {n} replies in a row in {b6.minutes_of(b6.CASES)} minutes of motion", (a,))
    return Proposal(STOP, old, f"a servo missed {n} replies in a row: the stop pauses and begins to count again", (a,))


def stop_tail(said, old):
    """From full speed the slowest joint brakes with what X1 found it to plan with (a servo that plans nothing: with the board's own braking), and its loop trails."""
    verdict, ids = _planner(said)
    lags = {j: number(one.get("tau_ms"), f"joint {j}: what its loop trails by", *ids) / 1000 for j, one in verdict["joints"].items()}
    brakes = dict.fromkeys(lags, b6.spec.A_STOP_TICKS_S2) if verdict["planner"] == "none" else _slowest(verdict, ids)[2]
    took = {j: b6.spec.GOAL_SPEED_CAP_STEPS / brakes[j] + lags[j] for j in lags}
    joint = max(took, key=took.get)
    if 2 * took[joint] <= old:
        return Proposal(KEEP, old, f"the slowest, joint {joint}, stands {took[joint]:.2f} s after full speed: half of it", ids)
    return Proposal(CHANGE, math.ceil(40 * took[joint]) / 20, f"joint {joint} needs {took[joint]:.2f} s from full speed to rest: twice that", ids)


# X11's legs, one false trip in any class keeps PROGRAM out (appendix proofs X11; owner M5).
LEGS = {"program_contact": 50, "program_transit": 20, "jog": 20, "replay": 30, "home_glide": 20, "activation_glide": 20, "sync_glide": 20}


def stop_scope(said, old):
    """The app drives X11's 180 legs: a record of the run „legs“ with ``legs`` {class: how many} and ``false_trips`` {class: how many}."""
    doc = said.newest("X11", failed=True, run="legs")
    a, legs, trips = doc["record_id"], doc["summary"].get("legs") or {}, doc["summary"].get("false_trips") or {}
    for name, least in LEGS.items():
        if number(legs.get(name), f"X11: how many legs of „{name}“", a) < least:
            raise NoAnswer(NOT_RUN, f"X11: {legs[name]} of {least} legs of „{name}“", a)
        number(trips.get(name), f"X11: the false trips of „{name}“", a)
    wrong = {name: trips[name] for name in LEGS if trips[name]}
    if wrong:
        return Proposal(KEEP, old, f"false trips in {', '.join(wrong)}: programs stay out of the stop's scope", (a,))
    if doc["verdict_by_script"] == "fail":
        raise NoAnswer(FAILED, f"X11 failed: {first(doc['summary'].get('failures', ()))}", a)
    return Proposal(DECIDE, ["teleop", "program"], f"no false trip on {sum(legs[name] for name in LEGS)} legs in seven classes: that programs are guarded too is yours to sign", (a,))


_CAPS = {"speed_ticks_s": [2840] * 6, "speed_q8": [7270] * 6, "acceleration_q8": [768] * 6, "jerk_q8": [32767] * 6}

RULES = {
    "JOINT_SIGNS": Rule(("VR3",), "summary.moves[].delta_ticks", "+1 where the reading rose when the joint was turned its positive way",
                        "do not energise; call the build session", joint_signs),
    "JOINT_LIMITS_RAD": Rule(("VR11",), "summary.cases.plus/minus: contact, gap_mm, failures", "kept when joint 4 reaches both ends and nothing touches",
                             "joint 4 between ±100 degrees; call the build session", joint_limits),
    "GOAL_SPEED_CAP_STEPS": Rule(("X4",), "summary.cases.far:*.top_speed_ticks_s, cycles_at_top_speed (image 254)", "kept when every joint runs at nine tenths of "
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
    "PROTECTION_CURRENT": Rule(("RG-H1", "B2c"), "summary.whole.*.max_current_ma; B2c's verdict", "kept when holding needs at most three quarters of it and no blocked joint resets another servo",
                               "no payload; call the build session", protection_current),
    "OVERLOAD_TORQUE": Rule(("RG-H1", "B2c"), "summary.whole.*.max_load_permille; summary.blocked_servo.status_bits",
                            "kept when holding stays under nine tenths of the trip and joints 2 and 3 trip when blocked", "no payload, never alone", overload_torque),
    "LEADER_ACCEPTED_MODELS": Rule(("B9",), "summary.servos.*.model of the loose leader samples", "what the samples name", "only the ordered type",
                                   leader_models),
    "LEADER_VOLTAGE_RANGE_DV": Rule(("B9",), "summary.servos.*.present_voltage, min/max_voltage_limit of the samples",
                                    "kept when the samples read inside it and inside their own limits", "switch the supply off", leader_voltage),
    "RETURN_DELAY_CHECKED": Rule(("B9",), "summary.servos.*.return_delay: the arm's and a loose servo's", "true when the arm reads 0 and a new servo does not",
                                 "stays off", return_delay),
    "PHASE_EXPECTED": Rule(("B9",), "summary.servos.*.phase", "the byte of each model when its servos agree", "stays empty", phase_expected),
    "WRITE_ACCELERATION": Rule(("X1", "B9"), "every image's summary.cases.ramps:*.steady", "kept when 50 plans with 5 000 ticks/s² to a fifth in every joint, or plans nothing",
                               "stop: the distances computed from it are wrong", write_acceleration),
    "ACCELERATION_MOVING": Rule(("X1", "B9"), "as WRITE_ACCELERATION", "50 stays until X7", "50", moving_acceleration),
    "ACCELERATION_TELEOP": Rule(("X1", "X8", "B9"), "X1's planner; X8's verdict at 254", "254 when the servo plans and X8 passed, else 50 (owner MD5)", "50",
                                stream_acceleration),
    "ACCELERATION_SETPOINT": Rule(("X1", "X8", "B9"), "X1's planner; X8's verdict at 254", "254 when the servo plans and X8 passed, else 50 (owner MD5)", "50",
                                  stream_acceleration),
    "A_STOP_TICKS_S2": Rule(("X1", "B9"), "the acceleration X1 finds at image 50", "kept when the weakest joint plans with 0.85 of it at least, else what that one plans with",
                            "the lower value", stop_acceleration),
    "HEALTH_WARN_TEMP_C": Rule(("RG-H1", "X8"), "summary.whole.*.max_temperature_c of the 2 hours and C1b's holds; X8's servos at 50 and 254", "5 above the warmest servo in ordinary use, 65 at most",
                               "ten minutes under power, then a break", warn_temperature),
    "HEALTH_WARN_CURRENT_RAW": Rule(("RG-H1", "B2b"), "summary.whole.*.max_current_ma", "kept when holding stays a tenth under it, else a tenth above holding",
                                    "call the build session", warn_current),
    "HEALTH_WARN_CURRENT_US": Rule(("B2b",), "raw/health.csv.gz current_ma", "kept when twice the longest time above 1.5 A fits, else that", "the longer time",
                                   warn_current_time),
    "HEALTH_WARN_VOLTAGE_DV": Rule(("B2b",), "summary.servos.*.min_voltage_dv", "kept when the supply stays 0.2 V above it in hard motion", "another supply or cable",
                                   warn_voltage),
    "GENERATOR_GRACE_US": Rule(("X12",), "summary.relay.p99_9_late_us", "the lateness only one row in a thousand exceeds", "waits for the leader", grace),
    "H_TELE_US": Rule(("X12",), "summary.relay.p99_9_gap_us", "the gap only one pair of rows in a thousand exceeds", "waits for the leader", teleop_age),
    "ANSWER_LATE_S": Rule(("X12",), "summary.answers: longest_ms, with_a_servo_missing", "kept when twice the latest answer's lateness beyond 20 ms fits, else that",
                          "a start says that a servo does not answer: once more, on another computer", _patience(
                              "longest_ms", "an answer came late by at most", lambda ms: ms - IN_TIME_MS)),
    "CHECK_PATIENCE_S": Rule(("X12",), "summary.answers: late_within_2_s_ms, prepare_longest_s", "kept when twice the lateness of any two seconds fits, else that, and "
                             "the whole check stays inside the app's two seconds", "a start says that a servo does not answer: once more, on another computer", _patience(
                                 "late_within_2_s_ms", "in any two seconds the answers were late by at most", lambda ms: ms)),
    "SETPOINT_V_TICKS_S": Rule(("X3",), "summary.envelope.speed_ticks_s", "99.9 in 100 of the episodes' speeds, times 1.25", "waits for the leader",
                               _envelope("speed_ticks_s", 1.0)),
    "TRACKER_VQ": Rule(("X3",), "summary.envelope.speed_q8", "the same, a cycle in 1/256 ticks", "waits for the leader", _envelope("speed_q8", 1.0)),
    "TRACKER_AQ": Rule(("X3",), "summary.envelope.acceleration_q8", "99.9 in 100 of the accelerations, times 1.25", "waits for the leader",
                       _envelope("acceleration_q8", 1.0)),
    "TRACKER_JQ": Rule(("X3",), "summary.envelope.jerk_q8", "99.9 in 100 of the jerks, times 1.25", "waits for the leader", _envelope("jerk_q8", 1.0)),
    "TRACKER_STOP_AQ": Rule(("X5",), "summary.cases.* on bench-254t", "kept when every stop is inside its bars", "the tracker stays off", tracker_stop),
    "TRACKER_STOP_JQ": Rule(("X5",), "summary.cases.* on bench-254t", "kept when every stop is inside its bars", "the tracker stays off", tracker_stop),
    "BP_BUS_REPLY_MARGIN_US": Rule(("B1",), "summary.*.missed, max_us", "kept when no reply was missed and the latest cycle came within half of it, else twice", "the wider window", reply_margin),
    "BP_PROBE_TIMEOUT_US": Rule(("B1", "HIL"), "summary.*.t_first_byte_median_us; the brown-out item", "kept when all servos are found after a power cycle",
                                "call the build session", probe_timeout),
    "LINK_BAUD": Rule(("S13c",), "summary.lost, p99_ms", "kept when nothing was lost, else half", "half the rate", link_baud),
    "CONFIG_ESPTOOLPY_FLASHSIZE_4MB": Rule(("B9",), "summary.esptool.flash-id", "kept when esptool reads 4 MB or more", "no update over the cable", flash_size),
    "CONFIG_ESP_TASK_WDT_TIMEOUT_S": Rule(("P7",), "summary.cases.*.longest_flash_operation_us", "at least twice the longest flash operation", "the longer time",
                                          task_watchdog),
    "END_DEADLINE_MS": Rule(("P7",), "summary.cases.*.end_ms", "at least twice the longest check of an image", "the longer time", end_deadline),
    "UNLOCK_DEADLINE_MS": Rule(("HIL",), "summary.cases.passthrough-idle.unlock_ms", "at least twice the longest check of a signature", "the longer time",
                               unlock_deadline),
    "BUS_BAUD": Rule(("B1",), "summary.*.corrupt_fraction", "kept under one damaged reply in ten thousand", "the cable first, then half the rate", bus_baud),
    "HOME_JOINTS_RAD": Rule(("RG-H1",), "the verdict of the two hours", "kept when it passed", "another HOME; call the build session", home_pose),
    "GRIPPER_OPEN_RAD": Rule(("VR16",), "summary.ratio", "kept when the blades' ratio is the CAD's to 0.03", "call the build session", gripper_open),
    "STOP_KEY_DEBOUNCE_CYCLES": Rule(("HIL",), "summary.cases.boot-key-*", "kept when each press was one, else 5", "the 12 V switch is the stop", key_debounce),
    "SILENT_GOAL_TICKS": Rule(("X8",), "summary.cases.motion.silent_ms, minutes, at 50 and 254", "kept while an hour of motion has at most one gap of 40 to 300 ms",
                              "motions end now and then: activate again", silent_goal),
    "TRACKER_NV": Rule(("X4", "X5"), "summary.cases.* on bench-254t", "kept when every jump and stop is inside its bars", "the tracker stays off", tracker_loop),
    "TRACKER_NLIN": Rule(("X4", "X5"), "summary.cases.* on bench-254t", "kept when every jump and stop is inside its bars", "the tracker stays off", tracker_loop),
    "REST_TICKS": Rule(("X10",), "summary.cases.*.rests_from_its_goal_ticks less held_down_ticks", "kept with half as much room again, else twice the worst",
                       "call the build session", rest_ticks),
    "SAG_FACTOR": Rule(("X2",), "summary.loops.2/3/4.sag_share, each joint's newest", "kept while no joint hangs lower than the tower guard counts on", "no program beside the tower",
                       sag_factor),
    "LOOP_LAG_S": Rule(("X1", "B9"), "the loop's lag of every joint (tau_ms)", "the slowest joint's, today's at least", "call the build session", loop_lag),
    "STILL_S": Rule(("B4",), "summary.cases.*.moved_after_hold_ticks", "kept when an arm that stood still stayed so (3 ticks)", "twice as long", still_time),
    "SETTLE_MOST_S": Rule(("B4",), "summary.cases.*.settled_after_us", "at least twice the longest", "call the build session", settle_most),
    "SETTLES_S": Rule(("B4",), "summary.cases.*.settled_after_us", "at least twice the longest", "call the build session", settle_most),
    "BAR_CYCLE_US": Rule(("X9", "HIL"), "summary.cases.*.max_cycle_us", "kept when no cycle took longer", "the owner's bar opens again", cycle_bar),
    "RESTART_S": Rule(("HIL",), "summary.cases.probe-while-booting.slowest_answer_s", "at least twice the slowest start", "the longer time", restart_time),
    "BP_IDLE_RTC_PCT": Rule(("HIL",), "summary.cases.idle-across-restart.rtc_rate, cold and warm", "kept up to 2 % fast, else that and 3 % off",
                            "another clock source", rtc_share),
    "STOP_MOST_CM": Rule(("X5",), "summary.cases.*.claw_ran_on_cm, on bench-254 and bench-254t", "the owner's number: this list only shows what was measured",
                         "no release", stop_distance),
    "DARK_LUMA": Rule(("S-CAM-9",), "summary.tag_lost_at, slow_at (native/bench/CAMERAS.md, B19)", "kept when it lies up to 10 above the brightness at which a tag was lost or the "
                      "pictures came slowly, else that brightness", "light on the mat", dark_luma),
    **{f"COLLISION_{name}": Rule(("B6",), f"summary.joints.1-5.{key} of the fit", "the fit's number, once the masses are the scale's; the owner signs the stop",
                                 "the stop is armed only where CONFIG asks", _fitted(key))
       for name, key in (("A", "a"), ("B", "b"), ("C", "c"), ("D", "d"), ("OMEGA0_RAD_S", "omega0_rad_s"))},
    "HANG_TICKS_PER_LOAD": Rule(("B6",), "summary.joints.1-5.hang of the fit; summary.cases.*.sank_cm of the presses", "the fit's number, when the claw stays where it is after a trip; the "
                                "owner signs the stop", "the hold after a trip takes the bare reading, and the arm sinks", _hang),
    "COLLISION_THETA": Rule(("B6",), "summary.joints.1-5.theta of the fit; summary.cases.tip:*.force_n of the presses; summary.false_trips of the half hour",
                            "the fit's number, when 15 N at the claw's tip trip it and nothing else does; the owner signs the stop",
                            "the stop is armed only where CONFIG asks", _threshold),
    "COLLISION_VELOCITY_GATE_RAD_S": Rule(("B6",), "summary.cases.*.speed_read_at_rest_steps of the maps", "kept when an arm at rest reads less, 999 times in 1000; a wider one "
                                          "is the owner's", "the stop is armed only where CONFIG asks", speed_gate),
    "COLLISION_STALE_CYCLES": Rule(("B6",), "summary.cases.*.missed_in_a_row of the maps", "kept when no servo misses more replies in a row", "every servo cable first, then the maps "
                                   "again", stale_cycles),
    "COLLISION_TAIL_MAX_S": Rule(("X1", "B9"), "what each joint plans with at image 50, and its loop's lag (tau_ms)", "at least twice the slowest joint's way from full speed to rest",
                                 "the longer time", stop_tail),
    "COLLISION_SCOPE_COMPILED": Rule(("X11",), "summary.legs, summary.false_trips of the 180 legs the app drives", "teleop alone until every class of legs is without a false trip and "
                                     "the owner has signed", "programs are not guarded", stop_scope),
    "DTR_BAR_US": Rule(("HIL",), "summary.cases.dtr-alone.latched_after_us", "kept with a quarter of room, else half as much again", "call the build session",
                       dtr_bar),
}


def answer(said, constant, old):
    """The rule's ``Proposal``, or the word for why there is none. A record that lacks what a rule reads never ends the list."""
    try:
        return RULES[constant].compute(said, old)
    except NoAnswer as no:
        return Proposal(no.word, None, no.why, no.records)
    except (KeyError, IndexError, TypeError, ValueError, AttributeError, OSError) as exc:
        return Proposal(UNANSWERED, None, f"a record does not hold what the rule reads ({type(exc).__name__}: {exc}): tell the build session")


def propose(docs, arm_serial, entries=None):
    """[(the entry of ``unmeasured.json``, its rule, its proposal)]. An entry without a rule is a defect of this program: ``KeyError``."""
    said = Said(docs, arm_serial)
    return [(entry, RULES[entry["constant"]], answer(said, entry["constant"], entry["value"]))
            for entry in (entries if entries is not None else unmeasured.entries())]


def lines(found):
    order = list(WORDS)
    out = []
    for entry, rule, p in sorted(found, key=lambda row: order.index(row[2].word)):
        value = f" -> {json.dumps(p.value)}" if p.word in (CHANGE, STOP) else ""
        out.append(f"{p.word:<10} {entry['constant']} = {json.dumps(entry['value'])}{value}")
        out.append(f"           {p.why}" + (f"  [{', '.join(p.records)}]" if p.records else ""))
        if p.word in NO_ANSWER:
            out.append(f"           measured by {', '.join(rule.gates)}: {rule.field}")
        if p.word == STOP:
            out.append(f"           until then: {rule.otherwise}")
    count = {word: sum(p.word == word for _e, _r, p in found) for word in order}
    out.append(f"{len(found)} values: " + ", ".join(f"{count[word]} {WORDS[word]}" for word in reversed(order) if count[word] or word in (KEEP, STOP)) +
               ". Nothing was changed: send this list to the build session.")
    return out


def arm_named(docs, typed):
    """The arm's serial as its records spell it, whatever the case it was typed in; ``SystemExit`` when no record is of that arm."""
    arms = sorted({d["rig"]["arm_serial"] for d in docs})
    found = [arm for arm in arms if arm.strip().lower() == typed.strip().lower()]
    if not found:
        raise SystemExit(f"no record is of an arm „{typed}“. There are records of: {', '.join(arms) or 'none'}")
    if typed not in found and len(found) > 1:
        raise SystemExit(f"the records spell this arm in {len(found)} ways, and each counts as an arm of its own: {', '.join(found)}. Type the one you mean")
    return typed if typed in found else found[0]


@bench_bus.says_why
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
    docs = records.load(args.records_dir)
    found = propose(docs, arm_named(docs, args.arm_serial))
    if args.json:
        print(json.dumps([dict(e, word=p.word, proposed=p.value, reason=p.why, records=list(p.records)) for e, _r, p in found], indent=2))
    else:
        print("\n".join(lines(found)))
    return 1 if any(p.word == STOP for _e, _r, p in found) else 0


__all__ = ["RULES", "answer", "propose", "lines", "main"]

if __name__ == "__main__":
    sys.exit(main())
