# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``native/bench/unmeasured.json``: every entry names a real constant with exactly its value, no constant whose
own comment says it waits for a bench is missing, and the one question a release asks of it fails safe (spec B, B09).
"""

from __future__ import annotations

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
# Constants under such a comment that are not themselves the value waited for.
NOT_THE_VALUE = {
    "PASSTHROUGH_WRITE_REGISTERS": "waits for the package B10, not for the bench",
    "PASSTHROUGH_REG40_VALUES": "waits for the package B10, not for the bench",
    "HEALTH_WARN_EVENT_US": "how often the event may be sent",
    "TRACKER_NV": "a design constant of the tracker's law", "TRACKER_NLIN": "a design constant of the tracker's law",
    "TRACKER_Q": "the fixed point",
    "LEADER_JOINT_LIMITS_RAD": "the follower's, whose entry covers them",
    "LEADER_MAX_TORQUE": "0 is the rule (D-B20), nothing to measure",
}


def plain(value):
    """As JSON carries it."""
    return json.loads(json.dumps(value))


def value_in(text, name):
    """The value of ``#define NAME …`` or ``NAME=…`` in a source, or None."""
    found = re.findall(rf"(?m)^(?:#define {re.escape(name)}[ \t]+|{re.escape(name)}=)([^\s/]+)", text)
    if len(found) != 1:
        return None
    number = re.fullmatch(r"\(?(-?\d+)[uUlL]*\)?", found[0])
    return int(number.group(1)) if number else found[0].strip('"')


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
                    self.assertRegex(e["file"], r"^native/firmware/(core|hat_a)/")
                    with open(os.path.join(_REPO, e["file"]), encoding="utf-8") as fh:
                        actual = value_in(fh.read(), e["constant"])
                self.assertIsNotNone(actual, "no such constant")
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
        self.assertEqual(sorted(waiting - listed - set(NOT_THE_VALUE)), [])
        self.assertLessEqual(set(NOT_THE_VALUE), waiting, "an exemption nothing needs")


class TheTestSeesAWrongList(unittest.TestCase):
    def test_a_wrong_value_a_wrong_name_and_a_new_waiting_constant(self):
        text = "#define BP_X 500 /* note */\nCONFIG_Y=y\n#define BP_Z 12000u\n"
        self.assertEqual([value_in(text, n) for n in ("BP_X", "CONFIG_Y", "BP_Z", "BP_NONE")], [500, "y", 12000, None])
        self.assertEqual(waiting_constants("# 5 until X4\nA_B = 5\nC = 6\n\nD = 7\nE = 8  # PROPOSED\n# package B08\nF = 1\n"),
                         {"A_B", "C", "E"})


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

    def test_a_missing_or_broken_file_is_never_an_empty_list(self):
        for text in ("", "{}", "null", '{"entries": []}', '[{"constant": "A"}]', "[1]"):
            with self.subTest(text=text):
                with self.assertRaises(ValueError):
                    unmeasured.is_empty(self.file(text))
        with self.assertRaises(OSError):
            unmeasured.is_empty(os.path.join(tempfile.gettempdir(), "no-such-unmeasured.json"))


if __name__ == "__main__":
    unittest.main()
