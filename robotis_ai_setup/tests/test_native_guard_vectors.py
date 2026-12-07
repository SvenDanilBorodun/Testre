# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware core's ported guards against today's driver: the servo-bus codec, register-40 rule and
boot fingerprint (spec B, B07a acceptance 1; appendix protocol §6.1 G1, G2, G8, G12, §6.2) and the
torque-on guards — edge, its transition gate, wrong way, command clamp, seed, boot band — over every
decoded value (B07 acceptance 1; G3–G7, §6.3, FX-C8).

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
import random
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


# ════════════════════════════════════════════════════════════════════════════
# B07: the torque-on guards over their full domains
# ════════════════════════════════════════════════════════════════════════════
def _cases(doc):
    """Every case of a run-encoded family: [(params, x, outputs)] (the runs decoded, checked contiguous)."""
    return list(gen.expand_runs(doc))


def _params(doc):
    return [tuple(r[:doc["n_params"]]) for r in doc["runs"]]


class _SweepCheck(_FamilyCheck):
    """A full-domain family: its domain, every case re-derived from the driver here, the C runner."""

    lo, hi = -32767, 32767
    param_sets = ()

    def derive(self, params, x):  # the driver's outputs for one case, computed by the test itself
        raise NotImplementedError

    def assert_matches_driver(self):
        doc = _load(self.family)
        self.assertEqual((doc["sweep_lo"], doc["sweep_hi"]), (self.lo, self.hi))
        self.assertEqual(list(dict.fromkeys(_params(doc))), list(self.param_sets))
        cases = _cases(doc)
        self.assertEqual(len(cases), len(self.param_sets) * (self.hi - self.lo + 1))
        self.assertEqual(doc["count"], len(cases))
        hashed = []
        for params, x, outputs in cases:
            want = self.derive(params, x)
            if outputs != want:
                self.fail(f"{self.family} {params} at {x}: file {outputs}, driver {want}")
            hashed.append(want)
        self.assertEqual(doc["hash"], f"{gen.fnv1a(w for o in hashed for w in o):08x}")
        return self.assert_runner_matches(doc=doc)

    def test_unsigned_char(self):
        self.assert_runner_matches(extra_flags=("-funsigned-char",))


class WrongWay(_SweepCheck, unittest.TestCase):
    """G6: the post-energise abort's predicate, ``naive > threshold and wrapped < naive``, over every error."""

    family = "wrong_way"
    lo, hi = -36862, 36862
    param_sets = tuple((t,) for t in (0, 1, 401, 2047, 2048, 2049, 3000, 4094, 4095))

    @classmethod
    def setUpClass(cls):
        cls.ww = staticmethod(driver_ref.load_driver()["wrong_way_joints"])

    def derive(self, params, error):
        goal = min(max(error, 0), 4095)
        present = goal - error
        return (int(bool(self.ww({1: goal}, {1: present}, threshold=params[0]))),)

    def test_c_matches_driver_over_full_error_domain(self):
        # 663 525 cases: error ∈ [−36862, 36862] × thresholds {0, 1, 401, 2047, 2048, 2049, 3000, 4094, 4095}.
        out = self.assert_matches_driver()
        self.assertEqual(out["cases"], 663525)

    def test_the_predicate_depends_on_the_error_alone(self):
        # The file judges one (goal, present) per error; the driver gives every other pair of that error the
        # same verdict, so the one pair stands for all of them.
        rng = random.Random(0xB07)
        for _ in range(4000):
            error = rng.randint(-32767, 36862)
            goal = rng.randint(max(0, error - 32767), min(4095, error + 32767))
            th = rng.choice(self.param_sets)[0]
            other = int(bool(self.ww({1: goal}, {1: goal - error}, threshold=th)))
            self.assertEqual(self.derive((th,), error), (other,))


class Edge(_SweepCheck, unittest.TestCase):
    """G4: a present within ``margin`` ticks of the tick-0/4095 edge (a negative or over-range one too)."""

    family = "edge"
    param_sets = tuple((m,) for m in (0, 1, 39, 40, 41, 2046, 2047))

    @classmethod
    def setUpClass(cls):
        cls.parked = staticmethod(driver_ref.load_driver()["edge_parked_joints"])

    def derive(self, params, tick):
        return (int(bool(self.parked({1: tick}, margin=params[0]))),)

    def test_c_matches_driver_over_every_decoded_tick(self):
        out = self.assert_matches_driver()
        self.assertEqual(out["cases"], 458745)

    def test_an_out_of_register_reading_is_parked(self):
        # The driver refuses a reading it cannot place (appendix protocol §6.3): −1 and 4096 are parked.
        self.assertEqual(self.derive((40,), -1), (1,))
        self.assertEqual(self.derive((40,), 4096), (1,))


class EdgeGate(_FamilyCheck, unittest.TestCase):
    """G4's transition gate (§5.3(3)): the edge rule judges every joint, only when not every joint is believed
    on or the bus fault is latched — the driver's ``_torque_on and not _bus_fault`` skip, in its own method."""

    family = "edge_gate"

    @classmethod
    def setUpClass(cls):
        cls.doc = _load(cls.family)

    def test_c_matches_the_drivers_transition_gate(self):
        sets = self.doc["sets"]
        hashed = []
        for mask, fault, k, refused in self.doc["cases"]:
            goals, refusal, written, offenders = driver_ref.run_seed(
                {sid: sets[k][i] for i, sid in enumerate(arm_spec.SERVO_IDS)}, (mask & 0x3F) == 0x3F, fault)
            want = sum(1 << arm_spec.SERVO_IDS.index(sid) for sid, _tick in (offenders or []))
            self.assertEqual(refused, want, (mask, fault, sets[k]))
            self.assertEqual(refusal == "edge", bool(want))
            if want:
                self.assertEqual(written, {}, "a refused torque-on writes no seed")
            hashed.append([want])
        self.assertEqual(self.doc["hash"], f"{gen.fnv1a(w for o in hashed for w in o):08x}")
        self.assert_runner_matches(doc=self.doc)

    def test_unsigned_char(self):
        self.assert_runner_matches(extra_flags=("-funsigned-char",))

    def test_the_truth_table_is_covered(self):
        # Every mask byte and fault value on a parked set, and the gate's three outcomes all reached.
        sets = self.doc["sets"]
        parked = {k for k, s in enumerate(sets) if any(min(t, 4095 - t) < 40 for t in s)}
        full = {(m, f) for m, f, k, _r in self.doc["cases"] if k in parked}
        self.assertEqual(full, {(m, f) for m in range(256) for f in (0, 1, 255)})
        held = [r for m, f, k, r in self.doc["cases"] if k in parked and (m & 0x3F) == 0x3F and f == 0]
        self.assertTrue(held and not any(held), "an arm believed on with no fault is never judged")
        judged = [r for m, f, k, r in self.doc["cases"] if k in parked and ((m & 0x3F) != 0x3F or f)]
        self.assertTrue(judged and all(judged), "a transition or a latched fault judges every parked joint")


class Clamp(_SweepCheck, unittest.TestCase):
    """G7: the commanded tick, register-clamped, then kept ``margin`` ticks clear of both register ends."""

    family = "clamp"
    param_sets = tuple((m,) for m in (0, 1, 127, 128, 129, 130))

    @classmethod
    def setUpClass(cls):
        ns = driver_ref.load_driver()
        cls.command, cls.to_rad = staticmethod(ns["rad_to_command_tick"]), staticmethod(ns["tick_to_rad"])

    def derive(self, params, tick):
        return (self.command(self.to_rad(tick, 1), 1, margin=params[0]),)

    def test_c_matches_driver_over_every_tick(self):
        # The spec's domain (tick 0..4095) and every other value a goal could hold.
        out = self.assert_matches_driver()
        self.assertEqual(out["cases"], 393210)

    def test_the_shipped_margin_keeps_the_ceiling(self):
        doc = _load(self.family)
        clamp_128 = {x: o[0] for p, x, o in _cases(doc) if p == (128,)}
        self.assertEqual((clamp_128[0], clamp_128[4095], clamp_128[2048]), (128, 3967, 2048))


class Seed(_SweepCheck, unittest.TestCase):
    """G5: the seed writes ``Goal = Present`` register-clamped (exempt from the command clamp); the effective
    goal is that tick clamped into the joint's EEPROM window."""

    family = "seed"
    param_sets = tuple((i,) for i in range(6))

    @classmethod
    def setUpClass(cls):
        cls.table = {}

    def derive(self, params, present):
        if present not in self.table:
            goals, refusal, written, offenders = driver_ref.run_seed(
                {sid: present for sid in arm_spec.SERVO_IDS}, True, False)
            self.assertIsNone(refusal)
            self.table[present] = [(written[sid], goals[sid]) for sid in arm_spec.SERVO_IDS]
        return self.table[present][params[0]]

    def test_c_matches_driver_over_every_decoded_present(self):
        out = self.assert_matches_driver()
        self.assertEqual(out["cases"], 393210)

    def test_the_seed_is_exempt_from_the_command_clamp(self):
        # Present 5 on joint 4 (window 796–3300) writes 5, not the clamp's 128 (a guard must not create motion).
        self.assertEqual(self.derive((3,), 5), (5, 796))


class Band(_SweepCheck, unittest.TestCase):
    """G3: the boot plausibility band, ``lo − tolerance ≤ present ≤ hi + tolerance``, per joint window."""

    family = "band"
    param_sets = tuple((j, t) for j in range(6) for t in (0, 400, 4096))

    @classmethod
    def setUpClass(cls):
        ns, fb = driver_ref.load_driver(), driver_ref.load_bus()
        cls.windows = [fb.position_limit_window(*ns["JOINT_LIMITS_RAD"][i], ns["JOINT_SIGNS"][i]) for i in range(6)]
        cls.refuses = staticmethod(driver_ref.band_refuses())

    def derive(self, params, present):
        lo, hi = self.windows[params[0]]
        return (0 if self.refuses(present, lo, hi, params[1]) else 1,)

    def test_c_matches_driver_over_every_decoded_present(self):
        out = self.assert_matches_driver()
        self.assertEqual(out["cases"], 1179630)

    def test_the_band_test_is_the_one_probe_bus_applies(self):
        # The test taken out of probe_bus agrees with probe_bus itself at every boundary of every window.
        self.assertGreater(gen.check_band_against_probe(), 150)

    def test_a_tolerance_of_4096_still_refuses_far_readings(self):
        # The driver's comment says a tolerance ≥ 4096 disables the check; its code does not: a decoded
        # reading beyond hi + 4096 is still refused. The port follows the code.
        lo, hi = self.windows[0]
        self.assertEqual(self.derive((0, 4096), hi + 4096), (1,))
        self.assertEqual(self.derive((0, 4096), hi + 4097), (0,))
        self.assertEqual(self.derive((0, 4096), 32767), (0,))


class RunEncoding(unittest.TestCase):
    """The run encoding of the full-domain files is lossless and refuses a broken run set."""

    def test_round_trip(self):
        rng = random.Random(7)
        for _ in range(200):
            n = rng.randint(1, 40)
            values = [(rng.choice((0, 1, 5)), rng.randint(-3, 3)) for _ in range(n)]
            doc = {"n_params": 1, "n_outputs": 2, "sweep_lo": -5, "sweep_hi": -5 + n - 1,
                   "runs": gen.encode_runs((9,), -5, -5 + n - 1, values)}
            self.assertEqual([o for _p, _x, o in gen.expand_runs(doc)], values)

    def test_the_c_runner_refuses_a_broken_run_set(self):
        # A run set that skips, repeats or leaves out values is an unreadable file to the runner, never
        # a smaller domain it passes.
        _need_cc(self)
        binary = hostbuild.build_guards()
        with open(os.path.join(GUARDS, "edge.json"), encoding="utf-8") as fh:
            text = fh.read()
        self.assertIn("[1,1,4094,0,0],\n[1,4095,32767,1,0],", text)
        broken = {"gap": text.replace("[1,1,4094,0,0],", "[1,2,4094,0,0],"),
                  "overlap": text.replace("[1,1,4094,0,0],", "[1,0,4094,0,0],"),
                  "short": text.replace("[1,4095,32767,1,0],", "[1,4095,32766,1,0],"),
                  "missing": text.replace("[1,4095,32767,1,0],\n", "")}
        with tempfile.TemporaryDirectory() as tmp:
            for name, body in broken.items():
                with self.subTest(case=name):
                    path = os.path.join(tmp, f"{name}.json")
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(body)
                    result = hostbuild.run(binary, "edge", path)
                    self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                    self.assertIn("edge: unreadable vector file", result.stderr)
                    self.assertNotIn("family=edge", result.stdout)

    def test_a_gap_or_overlap_is_refused(self):
        base = {"n_params": 1, "n_outputs": 1, "sweep_lo": 0, "sweep_hi": 9}
        for runs in ([[1, 0, 4, 0, 0], [1, 6, 9, 0, 0]], [[1, 0, 4, 0, 0], [1, 4, 9, 0, 0]],
                     [[1, 0, 8, 0, 0]], [[1, 1, 9, 0, 0]], [[1, 0, 9, 0, 0], [2, 0, 8, 0, 0]]):
            with self.subTest(runs=runs):
                with self.assertRaises(ValueError):
                    list(gen.expand_runs(dict(base, runs=runs)))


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
