# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the records say of every value nobody had measured (``proposed_values.py``), and the two decisions drawn from them
(``decisions.py``). Every entry of ``unmeasured.json`` has a rule, every rule its four words; what the records look like is proven by
``test_native_bench_play.py``, which runs the rules on records the real programs wrote."""

from __future__ import annotations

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

import native_bench_hat  # noqa: E402,F401 - the paths

import decisions  # noqa: E402
import hil_checklist as hil  # noqa: E402
import proposed_values as values  # noqa: E402
import unmeasured  # noqa: E402
import x1_planner as x1  # noqa: E402
from lib import moves  # noqa: E402

ARM = "V1-0001"
KEEP, CHANGE, OPEN, STOP = values.KEEP, values.CHANGE, values.OPEN, values.STOP
OLD = {e["constant"]: e["value"] for e in unmeasured.entries()}
_count = [0]


def doc(gate, summary, verdict="pass", arm=ARM, folder=None, **parameters):
    _count[0] += 1
    return {"gate": gate, "record_id": f"{gate}-20261224-{_count[0]}", "rig": {"arm_serial": arm}, "firmware": None, "folder": folder,
            "parameters": parameters, "summary": summary, "verdict_by_script": verdict, "started_at": f"2026-12-24T08:{_count[0] % 60:02d}:00Z"}


def cases(gate, verdict="pass", failures=None, **numbers):
    failures = failures or {}
    parameters = numbers.pop("parameters", {})
    return doc(gate, {"cases": {c.replace("__", ":").replace("_", "-") if gate == "HIL" else c.replace("__", ":"): dict(n, failures=failures.get(c, []))
                                for c, n in numbers.items()}, "not_run": {}}, verdict, **parameters)


def hold(load=300, ma=600.0, warm=45, pose="home", grams=0.0, hold_s=120.0, verdict="pass", part="hold", failures=()):
    return doc("RG-H1", {"whole": {"3": {"max_load_permille": load, "max_current_ma": ma, "max_temperature_c": warm},
                                   "1": {"max_load_permille": 10, "max_current_ma": None, "max_temperature_c": 30}},
                         "held_s": hold_s, "failures": list(failures)}, verdict,
               part=part, hold_s=hold_s, payload_g=grams, pose={"name": pose, "arm_rad": [0.0]})


TWO_HOURS = dict(hold_s=7200.0, part="both")


def all_holds(**odd):
    return [hold(pose=p, grams=float(g), **(odd if (p, g) == ("stretched", 50) else {})) for p in ("home", "stretched") for g in (0, 20, 50, 100)]


def ramps(image, planner="vc", unit=100.0, tau=0.040, trial=None):
    """X1's record of an image, by the law it is judged by: a ramp's lag is v tau, and v² over twice the acceleration."""
    made = {}
    for place in moves.PLACES:
        steady = []
        for speed in x1.SPEEDS:
            for sign in (1, -1):
                v = sign * speed * moves.PER_RAD
                lag = v * tau + (v * abs(v) / (2 * unit * (image or 254)) if planner == "vc" else 0.0)
                steady.append({"v": v, "e": lag + sign * 1.5, "sag": 0.0, "sag_rate": 0.0})
        made[f"ramps:{place.name}"] = {"steady": steady, "failures": []}
    return doc("X1", {"cases": made, "not_run": {}}, "pass", acceleration=image, trial=trial)


def dump(serial=ARM, servos="arm", **registers):
    found = dict({"model": 777, "phase": 12, "return_delay": 0, "maximum_acceleration": 254}, **registers)
    ids = range(1, 7) if servos == "arm" else (1,)
    return doc("B9", {"servos": {str(i): dict(found, model=2825 if servos == "arm" and i in (2, 3) else found["model"]) for i in ids}}, "no_bar", arm=serial,
               servos=servos)


def bus(missed=0, late=60, corrupt=0.0, verdict="pass"):
    row = {"missed": missed, "max_us": 1500 + late, "p50_us": 1500, "corrupt_fraction": corrupt, "t_first_byte_median_us": [40] * 6}
    return doc("B1", {"limp": {"1": row}, "moved_by_hand": {"1": dict(row)}, "failures": []}, verdict)


def pull(before=0, after=0):
    return doc("PULL-IN", {"cases": {"claw_closed": {"before": {"6": {"excess_ticks": before}}, "after_pull_in": {"6": {"excess_ticks": after}}},
                                     "joint2_back_stop": {"skipped": True}}}, "no_bar")


def far(speeds=(2840,) * 6, held=20):
    return cases("X4", parameters={"acceleration": 254, "tracker": False}, **{f"far__{j}": {"top_speed_ticks_s": v, "cycles_at_top_speed": held}
                                                                             for j, v in enumerate(speeds, 1)})


def seam(past=30, edge=()):
    top = {"overshoot_ticks": past}
    return cases("B10", failures={"edge-2": list(edge)}, **{"edge-2": {}, "edge-3": {}, "truncated-1.0": dict(top, overshoot_ticks=9),
                                                            "truncated-2.0": dict(top, overshoot_ticks=15), "truncated-4.36": top})


def vr3(turns=(230,) * 6):
    return doc("VR3", {"moves": [{"moved_id": k + 1, "delta_ticks": t} for k, t in enumerate(turns)]})


def esptool(size):
    return doc("B9", {"servos": {}, "esptool": {"flash-id": {"output": f"Manufacturer: 5e\nDetected flash size: {size}\n"}}}, "no_bar", servos="arm")


def x10(play=1.0, held=0.0):
    return cases("X10", "no_bar", **{str(j): {"rests_from_its_goal_ticks": play + held, "held_down_ticks": held} for j in range(1, 7)})


def x12(late=2000, gap=12_000, **more):
    relay = {"p99_9_late_us": late, "p99_9_gap_us": gap, "uneven_share": 0.0005}
    still = {"sigma_ticks": [0.4] * 6}
    return doc("X12", {"relay": relay, "rest": still, "hand": more.pop("hand", still)}, more.pop("verdict", "pass"), **dict({"relay_tick": "timer"}, **more))


def x3(factor=1.0):
    seen = {"speed_ticks_s": [v / 1.25 * factor for v in OLD["SETPOINT_V_TICKS_S"]], "speed_q8": [v / 1.25 * factor for v in OLD["TRACKER_VQ"]],
            "acceleration_q8": [v / 1.25 * factor for v in OLD["TRACKER_AQ"]], "jerk_q8": [v / 1.25 * factor for v in OLD["TRACKER_JQ"]]}
    return doc("X3", {"envelope": seen})


def tracker(gate, verdict="pass", **summary):
    return doc(gate, dict({"failures": [], "beyond_the_bar": [], "cases": {}, "not_run": {}}, **summary), verdict, tracker=True)


def x2(share):
    return doc("X2", {"loops": {"2": {"sag_share": share}, "3": {"sag_share": 0.9}}, "simulator": {}}, trial=None)


def b4(settled=250_000, moved=1):
    names = ("glide__kill", "glide__unplug", "glide__suspend-2.0", "replay__kill", "replay__unplug")
    return cases("B4", **{n: {"settled_after_us": settled, "moved_after_hold_ticks": moved} for n in names})


def loose(**registers):
    return dump("C001-sample", "loose", **dict({"min_voltage_limit": 40, "present_voltage": 60, "max_voltage_limit": 80}, **registers))


IMAGES = [ramps(i) for i in x1.IMAGES]
BLOCKED = doc("B2c", {"blocked_servo": {"status_bits": ["overload"]}}, joint=3)
X8_OK = doc("X8", {"cases": {"motion": {"servos": {"3": {"max_temperature_c": 44}}}}, "failures": [], "noise": {}}, "pass", acceleration=254)
KEYS = {f"boot_key_{m}": {} for m in ("glide", "replay", "teleop", "setpoint")}
RTC = [cases("HIL", idle_across_restart={"rtc_rate": r}) for r in (1.004, 1.012)]


def rtc(cold, warm):
    return [cases("HIL", idle_across_restart={"rtc_rate": r}) for r in (cold, warm)]


# constant: [(records, the word, the value proposed (None: any))]
TABLE = {
    "JOINT_SIGNS": [([vr3()], KEEP, None), ([vr3((230, -230, 230, 230, 230, 230))], STOP, [1, -1, 1, 1, 1, 1])],
    "JOINT_LIMITS_RAD": [([cases("VR11", plus={"gap_mm": 4.2}, minus={})], KEEP, None),
                         ([cases("VR11", failures={"plus": ["touches"]}, plus={}, minus={})], STOP, None),
                         ([doc("VR11", {"contact_plus": False, "contact_minus": False})], KEEP, None), ([cases("VR11", plus={})], OPEN, None)],
    "GOAL_SPEED_CAP_STEPS": [([far()], KEEP, None), ([far((2840, 2304, 2204, 2840, 2840, 2840))], CHANGE, 2200),
                             ([far((2840, 2300, 2840, 2840, 2840, 2840), held=3)], KEEP, None), ([far((2000,) * 6, held=3)], OPEN, None)],
    "SEED_SPEED_STEPS": [([pull(after=1)], KEEP, None), ([pull(after=9)], STOP, None)],
    "BOOT_POSITION_TOLERANCE_TICKS": [([pull(before=40)], KEEP, None), ([pull(before=OLD["BOOT_POSITION_TOLERANCE_TICKS"])], STOP, None)],
    "EDGE_REFUSE_MARGIN_TICKS": [([seam()], KEEP, None), ([seam(edge=["it was energised"])], STOP, None)],
    "GOAL_EDGE_MARGIN_TICKS": [([seam()], KEEP, None), ([seam(past=100)], KEEP, None), ([seam(past=140)], STOP, None)],
    "STS_ACCEPTED_MODELS": [([doc("VR1", {"models": {str(k): m for k, m in enumerate(OLD["STS_ACCEPTED_MODELS"])}})], KEEP, None),
                            ([doc("VR1", {"models": {"1": 1}})], STOP, [1])],
    "ARM_MAX_TORQUE": [(all_holds(), KEEP, None), (all_holds(verdict="fail"), STOP, None), (all_holds()[:5], OPEN, None)],
    "GRIPPER_MAX_TORQUE": [([doc("PF-1", {"point": "claw", "fit": {"at_max_torque_limit_n": n}}, "no_bar")], w, v)
                           for n, w, v in ((95.0, KEEP, None), (280.0, CHANGE, OLD["GRIPPER_MAX_TORQUE"] // 20 * 10))],
    "PROTECTION_CURRENT": [([hold(), BLOCKED], KEEP, None), ([hold(ma=1700.0), BLOCKED], STOP, None), ([hold()], OPEN, None)],
    "OVERLOAD_TORQUE": [([hold(), BLOCKED], KEEP, None), ([hold(load=620), BLOCKED], STOP, None),
                        ([hold(), doc("B2c", {"blocked_servo": {"status_bits": []}}, joint=3)], STOP, None)],
    "LEADER_ACCEPTED_MODELS": [([loose()], KEEP, None), ([loose(model=1030)], CHANGE, [1030])],
    "LEADER_VOLTAGE_RANGE_DV": [([loose()], KEEP, None), ([loose(present_voltage=120)], STOP, None), ([loose(present_voltage=None)], OPEN, None)],
    "RETURN_DELAY_CHECKED": [([dump(), dump("loose-STS3215", "loose", return_delay=250)], CHANGE, True), ([dump(return_delay=250)], KEEP, None),
                             ([dump()], OPEN, None), ([dump(return_delay=None)], OPEN, None)],
    "PHASE_EXPECTED": [([dump()], CHANGE, {777: 12, 2825: 12}), ([dump(phase=None)], KEEP, None)],
    "WRITE_ACCELERATION": [(IMAGES, KEEP, None), ([ramps(i, "none") for i in x1.IMAGES], KEEP, None), (IMAGES[:2], OPEN, None)],
    "ACCELERATION_MOVING": [(IMAGES, KEEP, None), (IMAGES[:1], OPEN, None)],
    "ACCELERATION_TELEOP": [([*IMAGES, X8_OK], CHANGE, 254), (IMAGES, OPEN, None), ([ramps(i, "none") for i in x1.IMAGES], KEEP, None),
                            ([*IMAGES, dict(X8_OK, verdict_by_script="fail")], KEEP, None)],
    "ACCELERATION_SETPOINT": [([*IMAGES, X8_OK], CHANGE, 254)],
    "A_STOP_TICKS_S2": [(IMAGES, KEEP, None), ([ramps(i, "none") for i in x1.IMAGES], KEEP, None), ([], OPEN, None)],
    "HEALTH_WARN_TEMP_C": [([hold(**TWO_HOURS)], KEEP, None), ([hold(warm=57, **TWO_HOURS)], CHANGE, 62), ([hold(warm=62, **TWO_HOURS)], STOP, None),
                           ([hold()], OPEN, None)],
    "GENERATOR_GRACE_US": [([x12()], KEEP, None), ([x12(late=14_200)], CHANGE, 15_000)],
    "H_TELE_US": [([x12()], KEEP, None), ([x12(gap=41_000)], CHANGE, 45_000), ([x12(gap=90_000)], STOP, None)],
    "SETPOINT_V_TICKS_S": [([x3()], KEEP, None), ([x3(0.5)], CHANGE, None)],
    "TRACKER_VQ": [([x3()], KEEP, None)], "TRACKER_AQ": [([x3()], KEEP, None), ([x3(1.4)], CHANGE, None)], "TRACKER_JQ": [([x3()], KEEP, None)],
    "TRACKER_STOP_AQ": [([tracker("X5")], KEEP, None), ([tracker("X5", "fail", failures=["joint 2"])], STOP, None)],
    "TRACKER_STOP_JQ": [([tracker("X5")], KEEP, None), ([tracker("X5", "no_bar", beyond_the_bar=["joint 2"])], STOP, None)],
    "TRACKER_NV": [([tracker("X4"), tracker("X5")], KEEP, None), ([tracker("X4")], OPEN, None)],
    "TRACKER_NLIN": [([tracker("X4", "no_bar"), tracker("X5")], STOP, None)],
    "BP_BUS_REPLY_MARGIN_US": [([bus()], KEEP, None), ([bus(missed=3, verdict="fail")], CHANGE, 2 * OLD["BP_BUS_REPLY_MARGIN_US"]),
                               ([bus(verdict="no_bar")], OPEN, None)],
    "BP_PROBE_TIMEOUT_US": [([bus(), cases("HIL", brown_out={})], KEEP, None), ([bus()], OPEN, None),
                            ([bus(), cases("HIL", failures={"brown_out": ["servo 3 is missing"]}, brown_out={})], STOP, None)],
    "LINK_BAUD": [([doc("S13c", {"verdict": v, "round_trips": 10_000, "lost": lost, "p99_ms": p99})], w, None)
                  for v, lost, p99, w in (("pass", 0, 1.8, KEEP), ("fail", 2, 1.8, CHANGE), ("fail", 0, 9.0, STOP))],
    "CONFIG_ESPTOOLPY_FLASHSIZE_4MB": [([esptool("4MB")], KEEP, None), ([esptool("16MB")], KEEP, None), ([esptool("2MB")], STOP, None),
                                       ([esptool("?")], OPEN, None)],
    "CONFIG_ESP_TASK_WDT_TIMEOUT_S": [([doc("P7", {"longest_flash_operation_us": 380_000})], KEEP, None),
                                      ([doc("P7", {"longest_flash_operation_us": 1_400_000})], CHANGE, 3)],
    "BUS_BAUD": [([bus()], KEEP, None), ([bus(corrupt=3e-4, verdict="fail")], STOP, 500_000)],
    "HOME_JOINTS_RAD": [([hold(**TWO_HOURS)], KEEP, None), ([hold(verdict="fail", failures=["servo 3"], **TWO_HOURS)], STOP, None)],
    "GRIPPER_OPEN_RAD": [([doc("VR16", {"ratio": 0.95})], KEEP, None), ([doc("VR16", {"ratio": 0.8}, "fail")], STOP, None)],
    "STOP_KEY_DEBOUNCE_CYCLES": [([cases("HIL", **KEYS)], KEEP, None), ([cases("HIL", failures={"boot_key_glide": ["2 stop_key events"]}, **KEYS)], CHANGE, 5),
                                 ([cases("HIL", failures={"boot_key_glide": ["the board did not notice"]}, **KEYS)], STOP, None),
                                 ([cases("HIL", boot_key_glide={})], OPEN, None)],
    "REST_TICKS": [([x10()], KEEP, None), ([x10(play=9.0, held=20.0)], CHANGE, 18), ([x10(play=16.0)], STOP, None)],
    "SAG_FACTOR": [([x2(1.1)], KEEP, None), ([x2(1.9)], CHANGE, 2.4), ([x2(2.9)], STOP, None)],
    "LOOP_LAG_S": [(IMAGES, KEEP, None), ([ramps(i, tau=0.09) for i in x1.IMAGES], CHANGE, 0.09), ([ramps(i, tau=0.2) for i in x1.IMAGES], STOP, None)],
    "STILL_S": [([b4()], KEEP, None), ([b4(moved=7)], CHANGE, None), ([cases("B4", glide__kill={"moved_after_hold_ticks": 1})], OPEN, None)],
    "SETTLE_MOST_S": [([b4()], KEEP, None), ([b4(settled=1_200_000)], CHANGE, 2.4), ([b4(settled=1_900_000)], STOP, None)],
    "BAR_CYCLE_US": [([cases("X9", path={"max_cycle_us": 2100})], KEEP, None), ([cases("X9", path={"max_cycle_us": 3600})], STOP, None)],
    "RESTART_S": [([cases("HIL", probe_while_booting={"slowest_answer_s": 0.9, "starts": 20})], KEEP, None),
                  ([cases("HIL", probe_while_booting={"slowest_answer_s": 2.2, "starts": 20})], CHANGE, 5.0)],
    "BP_IDLE_RTC_PCT": [(RTC, KEEP, None), (RTC[:1], OPEN, None), (rtc(1.01, 1.04), CHANGE, 93), (rtc(1.0, 1.3), STOP, None)],
    "DTR_BAR_US": [([cases("HIL", dtr_alone={"latched_after_us": 31_000})], KEEP, None),
                   ([cases("HIL", dtr_alone={"latched_after_us": 52_000})], CHANGE, 80_000), ([cases("HIL", dtr_alone={"latched_after_us": 400_000})], STOP, None)],
}


def health_table(case, rows):
    """A B2b record with its raw health table on the disk."""
    folder = tempfile.mkdtemp(prefix="bench_values_")
    case.addCleanup(shutil.rmtree, folder, True)
    os.makedirs(os.path.join(folder, "raw"))
    with gzip.open(os.path.join(folder, "raw", "health.csv.gz"), "wt", encoding="utf-8", newline="") as fh:
        csv.writer(fh).writerows([["t_s", "sid", "ok", "load", "current_ma"], *rows])
    return folder


def stress(folder=None, volts=118, verdict="pass"):
    return doc("B2b", {"servos": {"3": {"min_voltage_dv": volts}, "4": {"min_voltage_dv": None}}}, verdict, folder=folder)


class Rules(unittest.TestCase):
    def one(self, constant, docs):
        return values.RULES[constant].compute(values.Said(docs, ARM), OLD[constant])

    def test_every_entry_has_a_row_and_every_row_an_entry(self):
        self.assertEqual(set(values.RULES), set(OLD))
        for constant, rule in values.RULES.items():
            self.assertTrue(rule.gates and rule.field and rule.rule and rule.otherwise, constant)
        self.assertEqual({e["constant"]: e["bench"] for e in unmeasured.entries()}, {c: ", ".join(r.gates) for c, r in values.RULES.items()},
                         "unmeasured.json names the gates its rule reads")

    def test_the_table(self):
        self.assertEqual(set(TABLE) | {"HEALTH_WARN_CURRENT_RAW", "HEALTH_WARN_CURRENT_US", "HEALTH_WARN_VOLTAGE_DV"}, set(OLD))
        for constant, rows in TABLE.items():
            for docs, word, value in rows:
                with self.subTest(constant=constant, expected=word):
                    found = self.one(constant, docs)
                    self.assertEqual(found.word, word, found)
                    if value is not None:
                        self.assertEqual(found.value, value)
                    if word in (CHANGE, STOP):
                        self.assertTrue(found.records, "it names the record it comes from")
                        json.dumps(found.value)

    def test_the_warnings_from_the_stress(self):
        quiet = stress(health_table(self, [[k / 10, 3, 1, 5, 1600 if 100 <= k < 110 else 700] for k in range(600)]))
        long = stress(health_table(self, [[k / 10, 3, 1, 5, 1600 if 100 <= k < 220 else 700] for k in range(600)]))
        self.assertEqual(self.one("HEALTH_WARN_CURRENT_US", [quiet]).word, KEEP)
        found = self.one("HEALTH_WARN_CURRENT_US", [long])
        self.assertEqual((found.word, found.value), (CHANGE, 24_000_000))
        self.assertEqual(self.one("HEALTH_WARN_CURRENT_RAW", [hold(), quiet]).word, KEEP)
        self.assertEqual(self.one("HEALTH_WARN_CURRENT_RAW", [hold(ma=1450.0), quiet]).word, CHANGE)
        self.assertEqual(self.one("HEALTH_WARN_CURRENT_RAW", [hold(ma=1700.0), quiet]).word, STOP)
        self.assertEqual(self.one("HEALTH_WARN_VOLTAGE_DV", [quiet]).word, KEEP)
        self.assertEqual(self.one("HEALTH_WARN_VOLTAGE_DV", [stress(volts=OLD["HEALTH_WARN_VOLTAGE_DV"])]).word, STOP)
        self.assertEqual(self.one("HEALTH_WARN_VOLTAGE_DV", [stress(verdict="fail")]).word, OPEN, "a run that failed is no measurement")

    def test_nothing_measured_is_open_and_another_arms_records_are_not_this_ones(self):
        every = [dict(copy.deepcopy(d), rig={"arm_serial": "V1-OTHER"}) for rows in TABLE.values() for docs, _w, _v in rows for d in docs
                 if d["gate"] != "P7" and not d["rig"]["arm_serial"].startswith(("C0", "loose"))]      # the board's own, the loose servos'
        for docs in ([], every):
            for entry, _rule, found in values.propose(docs, ARM):
                self.assertEqual(found.word, OPEN, (entry["constant"], found))

    def test_a_record_that_lacks_a_field_opens_its_value_and_no_other(self):
        broken = doc("VR3", {})
        found = {e["constant"]: p for e, _r, p in values.propose([broken, *IMAGES], ARM)}
        self.assertEqual(found["JOINT_SIGNS"].word, OPEN)
        self.assertIn("does not hold what the rule reads", found["JOINT_SIGNS"].why)
        self.assertEqual(found["WRITE_ACCELERATION"].word, KEEP)
        with self.assertRaises(KeyError, msg="an entry without a rule is this program's defect"):
            values.propose([], ARM, [{"constant": "NEW", "value": 1}])

    def test_the_list_puts_a_stop_first_and_changes_nothing(self):
        with open(unmeasured.PATH, "rb") as fh:
            before = fh.read()
        said = values.lines(values.propose([vr3((-230,) * 6), far((2204,) * 6)], ARM))
        self.assertTrue(said[0].startswith("STOP    JOINT_SIGNS"))
        self.assertIn("until then: do not energise", said[2])
        self.assertTrue(any(line.startswith("change  GOAL_SPEED_CAP_STEPS = 2840 -> 2200") for line in said))
        self.assertIn("Nothing was changed", said[-1])
        with open(unmeasured.PATH, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_the_program_itself(self):
        folder = tempfile.mkdtemp(prefix="bench_values_")
        self.addCleanup(shutil.rmtree, folder, True)
        os.makedirs(os.path.join(folder, "B1-20261224-1"))
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(values.main(["--arm-serial", ARM, "--records-dir", folder]), 0)
        self.assertIn("DAMAGED RECORDS, not read: B1-20261224-1", out.getvalue())
        self.assertIn(f"{len(OLD)} values: 0 kept, 0 to change, {len(OLD)} open", out.getvalue())


class Decisions(unittest.TestCase):
    OMX = doc("OMX-LAG", {"median_over_joints_ms": 62.0}, "no_bar", arm="OMX-1")

    def lag(self, ms):
        return doc("V1-LAG", {"median_over_joints_ms": ms, "runs": 3}, "no_bar")

    def test_o8(self):
        self.assertEqual(decisions.o8([], ARM)["proposed"], {"teleop": "open", "relay_tick": None, "vff_ema": None})
        clocks = [x12(relay_tick="timer"), x12(relay_tick="state")]
        for ms, teleop in ((74.0, decisions.COMPUTER), (78.0, decisions.BOARD)):
            found = decisions.o8([self.OMX, self.lag(ms), *clocks], ARM)
            self.assertEqual(found["proposed"], {"teleop": teleop, "relay_tick": "timer", "vff_ema": 0.5})
            self.assertEqual(len(found["records"]), 4)
            self.assertEqual(decisions.problems(found), [])
        loud = {"sigma_ticks": [1.8] * 6}
        found = decisions.o8([x12(relay_tick="timer", verdict="fail", hand=loud), x12(relay_tick="state")], ARM)["proposed"]
        self.assertEqual((found["relay_tick"], found["vff_ema"]), ("state", 0.75))

    def test_the_accelerations(self):
        found = decisions.acceleration([*IMAGES, X8_OK, dump()], ARM)
        self.assertEqual(found["proposed"], {"HOLD": 50, "GLIDE": 50, "REPLAY": 50, "TELEOP": 254, "SETPOINT": 254})
        self.assertIn("goal jump", " ".join(found["before_it_ships"]))
        stays = decisions.acceleration([ramps(i, "none") for i in x1.IMAGES], ARM)
        self.assertEqual(set(stays["proposed"].values()), {50})
        self.assertEqual(set(decisions.acceleration([], ARM)["proposed"].values()), {None})

    def test_a_decision_is_the_owners_and_rests_on_records_that_are_there(self):
        docs = [*IMAGES, X8_OK, dump()]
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
        o8 = decisions.o8([self.OMX, self.lag(70.0), x12(relay_tick="timer"), x12(relay_tick="state")], ARM)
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
