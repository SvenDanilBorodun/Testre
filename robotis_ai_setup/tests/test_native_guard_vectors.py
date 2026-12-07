# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware core's servo-bus codec, register-40 rule and boot fingerprint against today's driver
(spec B, B07a acceptance 1; appendix protocol §6.1 G1, G2, G8, G12, §6.2, §6.3).

The vectors are generated from the driver, its bus module and the provisioning tool
(``native/protocol/vectors/gen_guard_vectors.py``); here every family is checked twice: the
Python side re-derives each expected output from the reference files ITSELF (so a wrong
generator cannot hide behind its own file), and the C runner, built with the sanitisers
(default ``char`` and ``-funsigned-char``, every build variant for register 40), must report
0 mismatches and the hash the file records. A missing C compiler skips locally and FAILS
under GitHub Actions.
"""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
_VECTORS = os.path.join(_PROTOCOL, "vectors")
_HOST = os.path.join(_REPO, "native", "firmware", "host")
for _p in (_PROTOCOL, _VECTORS, _HOST):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import driver_ref  # noqa: E402
import gen_guard_vectors as gen  # noqa: E402
import hostbuild  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402

GUARDS = os.path.join(_VECTORS, "guards")
LINE = re.compile(r"^family=(\S+) cases=(\d+) mismatches=(\d+) hash=([0-9a-f]{8})$", re.M)
VARIANTS = {"prod": 1, "bench": 2, "diag": 3}


def _load(family):
    with open(os.path.join(GUARDS, f"{family}.json"), encoding="utf-8") as fh:
        return json.load(fh)


def _need_cc(test):
    """A missing C compiler fails under GitHub Actions and skips (with its reason) elsewhere."""
    if hostbuild.compiler() is not None:
        return
    reason = "no C compiler (cc) on PATH: the firmware core is not checked here"
    if os.environ.get("GITHUB_ACTIONS"):
        test.fail(reason)
    print(f"\nSKIP: {reason}", file=sys.stderr)
    test.skipTest(reason)


def run_family(test, family, path=None, extra_flags=(), defines=()):
    """Build the guard runner and run one family: {family, cases, mismatches, hash}."""
    _need_cc(test)
    binary = hostbuild.build_guards(extra_flags, defines)
    args = [family] + ([path or os.path.join(GUARDS, f"{family}.json")] if family != "sm_decode" else [])
    result = hostbuild.run(binary, *args)
    test.assertNotIn("runtime error", result.stderr)
    test.assertNotIn("AddressSanitizer", result.stderr)
    lines = {m.group(1): {"family": m.group(1), "cases": int(m.group(2)), "mismatches": int(m.group(3)),
                          "hash": m.group(4), "returncode": result.returncode, "stderr": result.stderr}
             for m in LINE.finditer(result.stdout)}
    test.assertIn(family, lines, f"no result line: {result.stdout}{result.stderr}")
    out = dict(lines[family])
    out["lines"] = lines
    return out


class _FamilyCheck:
    """0 mismatches and the file's hash, with the default ``char`` and with ``-funsigned-char``."""

    family = ""

    def assert_runner_matches(self, extra_flags=(), defines=(), path=None, doc=None):
        doc = doc or _load(self.family)
        out = run_family(self, self.family, path, extra_flags, defines)
        self.assertEqual(out["cases"], doc["count"])
        self.assertEqual(out["mismatches"], 0, out["stderr"][:4000])
        self.assertEqual(out["returncode"], 0, out["stderr"][:4000])
        self.assertEqual(out["hash"], doc["hash"])
        return out


class Reg40(_FamilyCheck, unittest.TestCase):
    """G8: register 40 takes only {0, 1}, judged on the byte that LANDS there (a span rule)."""

    family = "reg40_span"

    def test_c_matches_driver_span_rule(self):
        doc = _load(self.family)
        # The expected column, re-derived here from the bus module's own rule.
        fb = driver_ref.load_bus()
        hashed = []
        for addr, length, byte, allowed in doc["cases"]:
            buf = gen.reg40_buffer(addr, byte)
            try:
                fb.assert_safe_torque_enable(addr, bytes(buf[:length]))
                want = 1
            except ValueError:
                want = 0
            self.assertEqual(allowed, want, (addr, length, byte))
            hashed.append([want])
        self.assertEqual(doc["hash"], f"{gen.fnv1a(w for o in hashed for w in o):08x}")
        self.assert_runner_matches()

    def test_the_domain_is_the_specified_one(self):
        doc = _load(self.family)
        domain = {(a, n, b) for a, n, b, _ in doc["cases"]}
        self.assertEqual(domain, {(a, n, b) for a in range(61) for n in range(1, 9) for b in (0, 1, 2, 127, 128, 255)})
        self.assertEqual(len(doc["cases"]), 61 * 8 * 6)
        refused = [c for c in doc["cases"] if not c[3]]
        self.assertTrue(refused and all(c[2] not in (0, 1) and 0 <= 40 - c[0] < c[1] for c in refused))
        self.assertTrue(any(c[2] == 128 and 40 - c[0] == c[1] and c[3] == 1 for c in doc["cases"]),
                        "a forbidden byte just past the payload must be in the domain (mutant 7)")

    def test_unsigned_char(self):
        self.assert_runner_matches(extra_flags=("-funsigned-char",))

    def test_every_variant_allows_only_0_and_1(self):
        # Owner R5: the bench damping value is gone; {0, 1} in prod, bench and diag alike.
        for name, number in VARIANTS.items():
            with self.subTest(variant=name):
                self.assert_runner_matches(defines=(f"BP_VARIANT={number}",))


class Probe(_FamilyCheck, unittest.TestCase):
    """G1, G2 and §6.2: the boot fingerprint in the driver's verdict order, then the extended EEPROM set."""

    family = "probe"

    @classmethod
    def setUpClass(cls):
        cls.doc = _load(cls.family)
        cls.slots = cls.doc["slots"]
        cls.base = [dict(zip(cls.slots, row)) for row in cls.doc["base"]]

    def _arm(self, row):
        arm = [dict(s) for s in self.base]
        n = row[6]
        for k in range(n):
            i, slot, value = row[7 + 3 * k: 10 + 3 * k]
            arm[i][self.slots[slot]] = value
        return arm

    def test_c_matches_the_driver_verdict_order(self):
        extended = {codes.PROBE_MAX_TORQUE, codes.PROBE_PROTECTION_CURRENT, codes.PROBE_OVERLOAD_TORQUE,
                    codes.PROBE_RESPONSE_LEVEL, codes.PROBE_READ_FAILED}
        driver_refusals = 0
        for row in self.doc["cases"]:
            ok, servo, code = row[0], row[1], row[2]
            arm = self._arm(row)
            servos = {arm_spec.SERVO_IDS[i]: s for i, s in enumerate(arm)}
            d_ok, message, _notes = driver_ref.run_probe(servos, arm_spec.FINGERPRINT_SLOTS)
            if not d_ok:
                driver_refusals += 1
                d_code, d_servo, _groups = gen.classify_driver(message)
                # Wherever the driver refuses, the firmware refuses the same servo for the same reason.
                self.assertEqual((ok, servo, code), (0, d_servo, d_code), message)
                continue
            if ok:
                self.assertEqual((servo, code), (0, codes.PROBE_OK))
                continue
            # The driver accepted: only an extended (§6.2) finding may refuse, on the named servo, and
            # only where that servo's register really differs from the provisioned value.
            self.assertIn(code, extended, row)
            index = arm_spec.SERVO_IDS.index(servo)
            reg, read, expected = row[3], row[4], row[5]
            name = next(n for n, a, s in arm_spec.FINGERPRINT_SLOTS if a == reg and s)
            if code == codes.PROBE_READ_FAILED:
                self.assertEqual(arm[index][name], -1)
            else:
                self.assertEqual(arm[index][name], read)
                self.assertNotEqual(read, expected)
        self.assertGreater(driver_refusals, 5000)
        self.assert_runner_matches()

    def test_unsigned_char(self):
        out = self.assert_runner_matches(extra_flags=("-funsigned-char",))
        self.assertEqual(out["lines"]["probe_servo"]["hash"], self.doc["servo_hash"])

    def test_every_servo_has_its_own_verdict(self):
        # HELLO_ACK's per-servo fp fields: each servo judged on its own, the arm's finding always
        # equal to its servo's own verdict, the C hash equal to the reference's.
        hashed = []
        for row in self.doc["cases"]:
            arm = self._arm(row)
            per = [gen.reference_servo_verdict(i, s) for i, s in enumerate(arm)]
            for i, v in enumerate(per):
                self.assertEqual(v[1], arm_spec.SERVO_IDS[i])
            if row[0] == 1:
                self.assertTrue(all(v[0] == 1 for v in per))
            elif row[2] != codes.PROBE_ALL_SILENT:
                self.assertEqual(list(per[arm_spec.SERVO_IDS.index(row[1])]), row[:6])
            hashed.append([w for v in per for w in v])
        self.assertEqual(self.doc["servo_hash"], f"{gen.fnv1a(w for o in hashed for w in o):08x}")
        servo = run_family(self, self.family)["lines"]["probe_servo"]
        self.assertEqual((servo["cases"], servo["mismatches"], servo["hash"]),
                         (6 * self.doc["count"], 0, self.doc["servo_hash"]))

    def test_every_verdict_is_reached(self):
        reached = {row[2] for row in self.doc["cases"]}
        want = {codes.PROBE_OK, codes.PROBE_MISSING, codes.PROBE_MODEL, codes.PROBE_READ_FAILED, codes.PROBE_MODE,
                codes.PROBE_PHASE, codes.PROBE_WINDOW, codes.PROBE_BAND, codes.PROBE_EDGE_AT_BOOT,
                codes.PROBE_MAX_TORQUE, codes.PROBE_PROTECTION_CURRENT, codes.PROBE_OVERLOAD_TORQUE,
                codes.PROBE_RESPONSE_LEVEL, codes.PROBE_ALL_SILENT}
        self.assertEqual(reached, want)

    def test_a_follower_with_the_leader_torque_never_boots(self):
        # Owner Q-B2 = (a): Max_Torque_Limit 0 on any follower id is refused max_torque (§6.2).
        max_torque_slot = self.slots.index("max_torque")
        for index, sid in enumerate(arm_spec.SERVO_IDS):
            rows = [r for r in self.doc["cases"]
                    if r[6] == 1 and r[7:10] == [index, max_torque_slot, arm_spec.LEADER_MAX_TORQUE]]
            self.assertEqual(len(rows), 1, sid)
            self.assertEqual(rows[0][:6], [0, sid, codes.PROBE_MAX_TORQUE, 16, 0, arm_spec.MAX_TORQUE_EXPECTED[index]])

    def test_the_extended_checks_never_reorder_a_driver_refusal(self):
        # A max_torque finding on servo 1 and a band finding on servo 3: the driver's band wins.
        rows = [r for r in self.doc["cases"] if r[6] == 2 and r[7] == 0 and r[8] == self.slots.index("max_torque")
                and r[10] == 2 and r[11] == self.slots.index("present") and r[2] == codes.PROBE_BAND]
        self.assertTrue(rows)

    def test_return_delay_is_compiled_out_until_b9(self):
        # FX-C9: register 7 is not judged (its read included) until B9 has read it on both models.
        self.assertFalse(arm_spec.RETURN_DELAY_CHECKED)
        slot = self.slots.index("return_delay")
        rows = [r for r in self.doc["cases"] if r[6] == 1 and r[8] == slot]
        self.assertTrue(rows)
        self.assertTrue(all(r[:3] == [1, 0, codes.PROBE_OK] for r in rows))

    def test_the_return_delay_switch_works_when_b9_turns_it_on(self):
        # Built with the test-only switch, the C core judges register 7 exactly like the reference does.
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "probe_rd.json")
            text = gen.render_probe(return_delay_checked=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            doc = json.loads(text)
            self.assertIn(codes.PROBE_RETURN_DELAY, {r[2] for r in doc["cases"]})
            self.assert_runner_matches(defines=("BP_TEST_CHECK_RETURN_DELAY=1",), path=path, doc=doc)
            # ... and the default build does not: it refuses no register-7 deviation.
            out = run_family(self, self.family, path)
            self.assertGreater(out["mismatches"], 0)


class StatusBits(_FamilyCheck, unittest.TestCase):
    """G12: every set bit is reported — the named ones in the table's order, the rest by value."""

    family = "status_bits"

    def test_c_matches_describe_error_bits(self):
        doc = _load(self.family)
        fb = driver_ref.load_bus()
        german = dict(fb.ERROR_BITS_DE)
        self.assertEqual([m for m, _ in arm_spec.STATUS_BITS], [m for m, _ in fb.ERROR_BITS_DE])
        self.assertEqual([r[0] for r in doc["cases"]], list(range(256)))
        for row in doc["cases"]:
            status, n, named, unnamed = row[0], row[1], row[2:2 + row[1]], row[-1]
            words = [german[m] for m in named] + ([f"unbekanntes Statusbit {unnamed:#04x}"] if unnamed else [])
            self.assertEqual(", ".join(words), fb.describe_error_bits(status), status)
            self.assertEqual(sum(named) | unnamed, status)
            self.assertEqual(row[2 + n:-1], [0] * (len(arm_spec.STATUS_BITS) - n))
        self.assert_runner_matches()

    def test_unsigned_char(self):
        self.assert_runner_matches(extra_flags=("-funsigned-char",))


class FbusCodec(_FamilyCheck, unittest.TestCase):
    """The servo-bus codec: every packet built and every reply parsed, byte for byte against FeetechBus."""

    family = "fbus"

    def test_c_builds_and_parses_like_the_driver(self):
        doc = _load(self.family)
        self.assertEqual(doc["hash"], f"{gen.fnv1a(w for o in gen.fbus_rows()[1] for w in o):08x}")
        ops = {r[0] for r in doc["cases"]}
        self.assertEqual(ops, set(doc["ops"].values()))
        self.assert_runner_matches()

    def test_unsigned_char(self):
        self.assert_runner_matches(extra_flags=("-funsigned-char",))

    def test_register_40_refusals_frame_nothing(self):
        # WRITE and every SYNC_WRITE block are judged before framing: a refusal sends no byte.
        doc = _load(self.family)
        ops, results = doc["ops"], doc["build_results"]
        outcome = {ops["write"]: 0, ops["sync_write"]: 0}
        for r in doc["cases"]:
            if r[0] == ops["write"]:
                at = 4 + r[3]
            elif r[0] == ops["sync_write"]:
                at = 4 + r[3] * (1 + r[2])
            else:
                continue
            if r[at] == results["torque_enable"]:
                outcome[r[0]] += 1
                self.assertEqual(r[at + 1:], [0], r)
        self.assertGreater(outcome[ops["write"]], 10)
        self.assertGreater(outcome[ops["sync_write"]], 3)

    def test_contract_units(self):
        # API rules no driver vector expresses: a refused SYNC_WRITE or a too-small buffer leaves the
        # output untouched; SYNC_WRITE ids must be strictly ascending.
        _need_cc(self)
        result = hostbuild.run(hostbuild.build_guards(), "unit")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("unit: 0 failures", result.stdout)


class SignMagnitude(unittest.TestCase):
    """The full decode domain: every raw u16 at sign bits 10, 11 and 15 (−32767 … 32767 for a position)."""

    def test_c_decode_equals_the_driver_over_every_raw_word(self):
        fb = driver_ref.load_bus()
        expected = gen.fnv1a(fb.decode_sign_magnitude(raw, bit) for bit in (10, 11, 15) for raw in range(65536))
        for flags in ((), ("-funsigned-char",)):
            with self.subTest(flags=flags):
                out = run_family(self, "sm_decode", extra_flags=flags)
                self.assertEqual(out["cases"], 3 * 65536)
                self.assertEqual(out["hash"], f"{expected:08x}")
        values = [fb.decode_sign_magnitude(raw, 15) for raw in range(65536)]
        self.assertEqual((min(values), max(values)), (-32767, 32767))


class VectorsAreCurrent(unittest.TestCase):
    def test_every_file_equals_its_rendering(self):
        for rel, text in gen.render_all().items():
            with self.subTest(file=rel):
                with open(os.path.join(_REPO, rel), "rb") as fh:
                    self.assertEqual(fh.read(), text.encode("utf-8"), f"{rel} is stale: run render.py")

    def test_the_generator_refuses_a_reference_that_disagrees_with_the_driver(self):
        # The generator's own cross-check has teeth: a reference that skips the band check is caught.
        original = gen.reference_verdict

        def skips_band(arm, return_delay_checked=False):
            saved = arm_spec.BOOT_POSITION_TOLERANCE_TICKS
            arm_spec.BOOT_POSITION_TOLERANCE_TICKS = 1 << 20
            try:
                return original(arm, return_delay_checked)
            finally:
                arm_spec.BOOT_POSITION_TOLERANCE_TICKS = saved

        gen.reference_verdict = skips_band
        try:
            with self.assertRaises(AssertionError):
                gen.probe_rows()
        finally:
            gen.reference_verdict = original


if __name__ == "__main__":
    unittest.main()
