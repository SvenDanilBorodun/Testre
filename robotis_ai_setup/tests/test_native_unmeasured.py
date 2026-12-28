# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``native/bench/unmeasured.json``: every entry names a real constant with exactly its value, EVERY number of the arm
spec, the core and the HAL is either listed or has its reason here (``ACCOUNTED``), and the one question a release asks of
the list fails safe (spec B, B09).
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "bench"), os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import unmeasured  # noqa: E402
from lib import record  # noqa: E402

ARM_SPEC = "native/protocol/arm_spec.py"
# Words by which a comment says that a value waits: a bench's id, or a proposal's or an assumption's name.
WAITS = re.compile(r"(?<![\w-])(?:B[1-9]|B2[a-d]|B1[0-3]|X\d+|VR\d+|RG-H1|PF-1)\b|\bPROPOSED\b|\bproposal\b|"
                   r"\bPLAUSIBLE\b|\bASSUMPTION\b|\bunmeasured\b")
# Every other number, by the reason why no bench has to measure it. A new number belongs in the list or here.
ACCOUNTED = {
    "the arm's own layout, by definition": """
        SERVO_IDS LEADER_SERVO_IDS TICKS_PER_REV CENTER_TICK RAD_PER_TICK
        SETPOINT_WINDOWS COLLISION_JOINTS GRAVITY_JOINT_XYZ GRAVITY_JOINT_RPY""",
    "the servo's registers and their coding, read back by the probe and by B9": """
        STS3215_MODEL_NUMBER STS3250_MODEL_NUMBER RETURN_DELAY RESPONSE_STATUS_LEVEL ANGULAR_RESOLUTION_SINGLE_TURN
        STS_REGISTERS SIGN_BIT_POSITION SIGN_BIT_HOMING_OFFSET SIGN_BIT_LOAD SAFE_TORQUE_ENABLE_VALUES STATUS_BITS
        FP_WINDOW_TOLERANCE_TICKS PHASE_MULTITURN_BIT FINGERPRINT_SLOTS LEADER_MAX_TORQUE PASSTHROUGH_WRITE_REGISTERS
        PASSTHROUGH_REG40_VALUES CURRENT_UNREAD READ_LEN""",
    "a rule somebody decided, not a fact about the arm": """
        LOOP_HZ TORQUE_ABORT_ERROR_TICKS GOAL_EDGE_MARGIN_MAX_TICKS POST_ENERGISE_READ_ATTEMPTS READ_FAIL_STOP_S
        BOOT_TORQUE_ON_ATTEMPTS BOOT_TORQUE_ON_RETRY_S T_STOP_CAP_US T_LINK_US T_STREAM_US LINK_TIMEOUT_MS_RANGE
        TELEOP_TIMEOUT_MS_RANGE T_IDLE_TORQUE_OFF_US T_IDLE_RETRY_US SPAN_MIN_US SPAN_MAX_US TRACKER_SCALE_PCT_RANGE
        BP_MONITOR_HANG_US BP_HEALTH_EVERY BP_DFU_SILENCE_US BP_DFU_TEST_CYCLES BP_PASS_CHALLENGE_TTL_US BP_PASS_LOCKOUT_US
        BP_PASS_SILENCE_US BP_PASS_TIMEOUT_MS_MAX PAUSE_MS IDLE_WAIT_MS COLLISION_RELAX_SENDS COLLISION_PAYLOAD_G""",
    "today's teleop e-stop on the OMX, held equal by test_native_collision.py; the tail's rest is twice its debounce": """
        COLLISION_DEBOUNCE_CYCLES COLLISION_SETTLE_WINDOW_S COLLISION_RELAX_RESEND_EVERY_S COLLISION_TAIL_REST_S""",
    "how often something is said or asked again": """
        PROBE_RETRY_US SETPOINT_REFUSED_EVENT_US STATUS_BITS_EVENT_US HEALTH_WARN_EVENT_US BP_PROBE_RETRY_US
        BP_MONITOR_SAMPLE_US""",
    "a size or a format; a too small one is refused or counted, and a test fills it": """
        EXECUTOR_QUEUE_POINTS TRACKER_Q BP_REQ_SLOTS BP_OUT_SLOTS BP_OUT_EVENTS BP_OUT_RING_SPARE BP_OUT_PAYLOAD
        BP_RING_PER_TICK BP_RING_ITEMS BP_KCMD_QUEUE BP_KCMD_MEMORY BP_BUS_MAX_READ BP_BUS_MAX_IDS BP_PROBE_PING_IDS
        BP_LATEST_NEW BP_COLLISION_AGE_UNKNOWN BP_FBUS_MAX_PARAMS BP_FBUS_OVERHEAD BP_FBUS_MAX_STATUS_LEN BP_RATE_ONE MILLION
        HEALTH_LEN BP_SP_ACCEPT BP_EXEC_STOP_DONE BP_DIAG_MIN_PERIOD_US BP_DIAG_MAX_PERIOD_US
        BP_DIAG_HIST_BINS BP_DIAG_HIST_BIN_US BP_DIAG_FINE_BIN_US BP_DIAG_FINE_BINS BP_DIAG_TURN_BIN_US
        BP_DIAG_TURN_BINS UNIT BP_DFU_CHUNK BP_DFU_DESC_OFFSET BP_DFU_DESC_SIZE BP_DFU_IMAGE_VARIANT BP_RECORD_REJECTED
        BP_PASS_MESSAGE_SIZE BP_PASS_READ_MAX NONCE REPLY_HEAD""",
    "the wire's and the clock's arithmetic": "BP_BUS_US_PER_BYTE BP_TICK_US LINK_LAST_WORD_MS",
    "a mutant of the host tests, in no image": "READ_FAIL_US",
    "the HAT's schematic, and the HAL's own buffers (QEMU: the flood, the ring download, the stacks)": """
        BUS_TX_PIN BUS_RX_PIN BUS_RX_BUF BUS_STACK LONG_WAIT_US LINK_RX_BUF LINK_TX_BUF LINK_STACK""",
}


def accounted():
    return {name for names in ACCOUNTED.values() for name in names.split()}


def plain(value):
    """As JSON carries it."""
    return json.loads(json.dumps(value))


def value_in(text, name):
    """The value of ``#define NAME …`` or ``NAME=…`` in a source, or None."""
    found = re.findall(rf"(?m)^(?:#define {re.escape(name)}[ \t]+|{re.escape(name)} ?= ?)([^\s/]+)", text)
    if len(found) != 1:
        return None
    number = re.fullmatch(r"\(?(-?\d[\d_]*)[uUlL]*\)?", found[0])
    if number:
        return int(number.group(1))
    return float(found[0]) if re.fullmatch(r"\d+\.\d+", found[0]) else found[0].strip('"')


def numbers_of_spec(source):
    """The upper-case names a Python source gives a value with a number in it."""
    out = set()
    for node in ast.parse(source).body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(x, ast.Constant) and type(x.value) in (int, float) for x in ast.walk(node)):
            out |= {t.id for t in targets if isinstance(t, ast.Name) and t.id.isupper()}
    return out


def numbers_of_c(source):
    """The macros of a C source defined as a plain decimal number above 3 (0 to 3 are answers, flags and indices)."""
    found = re.findall(r"(?m)^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+\(?(\d+)[uUlL]*\)?[ \t]*(?:/\*.*)?$", source)
    return {name for name, value in found if int(value) > 3}


def every_number():
    """{constant: file} of the arm spec, the core and the HAL."""
    out = {}
    with open(os.path.join(_REPO, ARM_SPEC), encoding="utf-8") as fh:
        out.update(dict.fromkeys(numbers_of_spec(fh.read()), ARM_SPEC))
    for folder in ("core", os.path.join("hat_a", "main")):
        path = os.path.join(_REPO, "native", "firmware", folder)
        for name in sorted(os.listdir(path)):
            if name.endswith((".c", ".h")):
                with open(os.path.join(path, name), encoding="utf-8") as fh:
                    out.update(dict.fromkeys(numbers_of_c(fh.read()), name))
    return out


def waiting_constants(source):
    """The names assigned in ``source`` whose comment (on the line, or in the block above their group) waits."""
    out, waits = set(), False
    for line in source.splitlines():
        name = re.match(r"([A-Z][A-Z0-9_]*) = ", line)
        if name:
            if waits or WAITS.search(line.partition("#")[2]):
                out.add(name.group(1))
        elif line.startswith("#"):
            waits = bool(WAITS.search(line)) or (waits and previous.startswith("#"))
        elif not line.startswith((" ", ")", "}")):
            waits = False
        previous = line
    return out


class TheList(unittest.TestCase):
    def test_every_entry_names_a_real_constant_with_exactly_its_value(self):
        entries = unmeasured.entries()
        self.assertGreater(len(entries), 30)
        names = [(e["file"], e["constant"]) for e in entries]
        self.assertEqual(len(names), len(set(names)))
        for e in entries:
            with self.subTest(constant=e["constant"]):
                if e["file"] == ARM_SPEC:
                    actual = plain(getattr(arm_spec, e["constant"]))
                else:
                    self.assertRegex(e["file"], r"^native/(firmware/(core|hat_a)|bench|capture|armlink|protocol|engine)/")
                    with open(os.path.join(_REPO, e["file"]), encoding="utf-8") as fh:
                        actual = value_in(fh.read(), e["constant"])
                self.assertIsNotNone(actual, "no such constant")
                if e["value"] is None:          # the owner has not decided it: the source says so too
                    self.assertEqual(actual, "None")
                else:
                    self.assertEqual((type(actual), actual), (type(e["value"]), e["value"]))
                self.assertGreater(len(e["why"]), 20)

    def test_every_bench_named_is_one_the_records_know(self):
        gates = set(record.load_schema(record.RECORD_SCHEMA)["properties"]["gate"]["enum"])
        for e in unmeasured.entries():
            for bench in e["bench"].split(", "):
                self.assertIn(bench, gates, e["constant"])

    def test_no_constant_whose_comment_waits_for_a_bench_is_missing(self):
        with open(os.path.join(_REPO, ARM_SPEC), encoding="utf-8") as fh:
            waiting = waiting_constants(fh.read())
        listed = {e["constant"] for e in unmeasured.entries()}
        self.assertLessEqual({"JOINT_SIGNS", "PHASE_EXPECTED", "ACCELERATION_SETPOINT", "HEALTH_WARN_TEMP_C",
                              "LEADER_VOLTAGE_RANGE_DV", "SETPOINT_V_TICKS_S"}, waiting, "the reading of the comments")
        # under such a comment, and not itself the value waited for
        self.assertEqual(sorted(waiting - listed), [
            "COLLISION_DEBOUNCE_CYCLES", "COLLISION_FIT_RECORD", "COLLISION_JOINTS", "COLLISION_RELAX_RESEND_EVERY_S",
            "COLLISION_RELAX_SENDS", "COLLISION_SETTLE_WINDOW_S", "COLLISION_TAIL_REST_S", "HEALTH_WARN_EVENT_US",
            "LEADER_JOINT_LIMITS_RAD", "LEADER_MAX_TORQUE", "PASSTHROUGH_REG40_VALUES", "PASSTHROUGH_WRITE_REGISTERS",
            "TRACKER_Q"])

    def test_every_number_is_listed_or_has_its_reason(self):
        numbers = every_number()
        listed = {e["constant"] for e in unmeasured.entries()}
        self.assertGreater(len(numbers), 100)
        self.assertEqual({n: f for n, f in sorted(numbers.items()) if n not in listed | accounted()}, {},
                         "a number nobody has a source for: into unmeasured.json, or its reason into ACCOUNTED")
        self.assertEqual(sorted(accounted() - set(numbers)), [], "a reason for a number that is gone")
        self.assertEqual(sorted(accounted() & listed), [], "listed and excused")


class TheTestSeesAWrongList(unittest.TestCase):
    def test_a_wrong_value_a_wrong_name_and_a_new_waiting_constant(self):
        text = "#define BP_X 500 /* note */\nCONFIG_Y=y\n#define BP_Z 12000u\n"
        self.assertEqual([value_in(text, n) for n in ("BP_X", "CONFIG_Y", "BP_Z", "BP_NONE")], [500, "y", 12000, None])
        self.assertEqual(waiting_constants("# 5 until X4\nA_B = 5\nC = 6\n\nD = 7\nE = 8  # PROPOSED\n# package B08\nF = 1\n"),
                         {"A_B", "C", "E"})


    def test_a_new_number_is_seen_wherever_it_is_written(self):
        self.assertEqual(numbers_of_spec("A_B = (1, 2.5)\nC: int = 7\nD = A_B\nE = 'x'\nlow = 4\nF = 3 * C\n"), {"A_B", "C", "F"})
        self.assertEqual(numbers_of_c("#define A 5\n#define B (12u) /* note */\n# define C 0x20\n#define D 3\n#define E A\n"
                                      "#define F(x) 9\n#if X\n#define G 40\n#endif\n"), {"A", "B", "G"})


class TheOneQuestion(unittest.TestCase):
    def file(self, text):
        fd, path = tempfile.mkstemp(suffix=".json")
        self.addCleanup(os.unlink, path)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def test_only_an_empty_list_is_empty(self):
        self.assertFalse(unmeasured.is_empty())
        self.assertIs(unmeasured.is_empty(self.file("[]")), True)
        one = json.dumps([{"constant": "A", "file": "f", "value": 1, "why": "w", "bench": "B1"}])
        self.assertIs(unmeasured.is_empty(self.file(one)), False)

    def test_a_limit_the_owner_has_not_decided_holds_the_release(self):
        """How far the claw may run on after a stop (D-20261224-stop-distance-after-the-bench): X5 measures it, he decides it. While
        ``x5_stops.STOP_MOST_CM`` is None its entry stands, and with one entry the list is not empty, which is what the signing (B10) and
        the installer (C7-01) have to ask before a release."""
        (entry,) = [e for e in unmeasured.entries() if e["constant"] == "STOP_MOST_CM"]
        self.assertEqual((entry["value"], entry["bench"], entry["file"]), (None, "X5", "native/bench/x5_stops.py"))
        self.assertIn("D-20261224-stop-distance-after-the-bench", entry["why"])
        self.assertTrue(os.path.exists(os.path.join(_REPO, "docs", "decisions", "D-20261224-stop-distance-after-the-bench.md")))
        self.assertIs(unmeasured.is_empty(self.file(json.dumps([entry]))), False)

    def test_a_missing_or_broken_file_is_never_an_empty_list(self):
        for text in ("", "{}", "null", '{"entries": []}', '[{"constant": "A"}]', "[1]"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    unmeasured.is_empty(self.file(text))
        with self.assertRaises(OSError):
            unmeasured.is_empty(os.path.join(tempfile.gettempdir(), "no-such-unmeasured.json"))


if __name__ == "__main__":
    unittest.main()
