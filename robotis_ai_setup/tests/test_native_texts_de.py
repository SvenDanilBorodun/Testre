# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The German sentences of every code (spec B, B13 acceptance 5; appendix protocol §4.1, §4.3; FX-G5, FX-E7).

1. Every code whose ``displayed`` flag is set has a sentence and the not-displayed codes have none — exactly
   ``empty_trajectory``, ``traj_done``, ``stop_done``, ``probe_result``, ``boot``, ``leader_ok``,
   ``ipc_overflow`` and ``ok``. An arm-link code the protocol schema does not number yet (``PENDING_CODES``,
   empty today) has its sentence already, and only until the schema numbers it; the rail's ``traj_aborted``
   and the board client's ``arm_spec_missing`` were ones and are numbered now (codes 126 and 74).
2. Every sentence passes the rules of ``.github/scripts/german_detail_lint.py`` — ``TRANSLITERATIONS`` on every
   sentence, before the language test, then no English sentence — and every sentence written for the native
   product (not ported) classifies as German by ``GERMAN_CHARS`` / ``GERMAN_WORDS``.
3. The ported sentences equal today's V1 driver's for the same inputs: the driver's own functions and
   methods run (``driver_harness``, by AST) against simulated buses that trigger each refusal; ``read_failed``
   is ``probe_bus``'s string without the exception text, the cabling remedy kept; ``mode``, ``phase``,
   ``window`` and the angular-resolution note keep the driver's first clause; ``edge_at_boot`` and ``band``
   keep the self-healing tail.
"""

from __future__ import annotations

import importlib.util
import inspect
import itertools
import os
import sys
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import rail  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402
from edubotics_devboard import armlink_rig  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402

LINT = os.path.join(_REPO, ".github", "scripts", "german_detail_lint.py")
NOT_DISPLAYED = {"empty_trajectory", "traj_done", "stop_done", "probe_result", "boot", "leader_ok", "ipc_overflow",
                 "ok"}
# The keys whose sentence is today's driver's (byte for byte or by its first clause).
PORTED = {"torque_off", "bus_fault", "edge", "read", "wrongway", "read_after_energise", "torque_off_failed",
          "non_finite", "unknown_joints", "bus_fault_latched", "bus_ok", "status_bits", "fw_note", "missing", "model",
          "read_failed", "mode", "phase", "window", "band", "edge_at_boot", "all_silent", "remedy_edge",
          "remedy_wrongway"}
# Parameters each parametrised sentence is rendered with for the lint.
PARAMS = {
    "edge": {"offenders": [(2, 4070)]},
    "read": {"missing": [3]},
    "wrongway": {"offenders": [(2, 4000, 60, 3940)]},
    "read_after_energise": {"missing": [4]},
    "provision_fault": {"probe_code": "window", "sid": 2, "lo": 2040, "hi": 4095, "lo_exp": 2048, "hi_exp": 4095},
    "leader_fingerprint": {"sid": 13},
    "leader_silent": {"sid": 13},
    "unknown_joints": {"names": ["shoulder"]},
    "leader_out_of_range": {"joint": 4},
    "bus_fault_latched": {"missing": [5]},
    "servo_torque_lost": {"ids": [2, 3]},
    "servo_torque_unexpected": {"ids": [1]},
    "collision": {"joints": 2},
    "runaway_torque_off": {"joint": 4},
    "tracking_stop": {"joint": 3},
    "status_bits": {"sid": 2, "error": 0x24},
    "health_warn": {"kind": "voltage", "sid": 1, "volts": 10.6},
    "fw_note": {"versions": {1: (3, 10), 2: (3, 9)}, "resolution": [(4, 2)]},
    "missing": {"missing": [6]},
    "model": {"wrong": [(3, 1234)]},
    "read_failed": {"sid": 2},
    "mode": {"sid": 5, "mode": 1},
    "phase": {"sid": 4},
    "window": {"sid": 2, "lo": 2040, "hi": 4095, "lo_exp": 2048, "hi_exp": 4095},
    "band": {"sid": 1, "present": 300, "lo_exp": 1024, "hi_exp": 3072},
    "edge_at_boot": {"offenders": [(3, 20), (2, 4080)]},
    "max_torque": {"sid": 6, "reg": 16, "read": 1000, "expected": 150},
    "protection_current": {"sid": 6, "reg": 28, "read": 500, "expected": 310},
    "overload_torque": {"sid": 6, "reg": 36, "read": 25, "expected": 80},
    "return_delay": {"sid": 6, "reg": 7, "read": 250, "expected": 0},
    "response_level": {"sid": 6, "reg": 8, "read": 0, "expected": 1},
    "extra_ids_present": {"ids": [7]},
    "torque_limit_ram": {"sid": 12, "read": 1000},
}


def _lint():
    spec = importlib.util.spec_from_file_location("_b13_german_lint", LINT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# What a key says besides, for other parameters: every form is read by the fences, not only the first.
OTHER_FORMS = {
    "wrongway": ({"offenders": [(2, 4000, 60, 3940)], "torque_off_ok": False},),
    "read_after_energise": ({"missing": [4], "torque_off_ok": False},),
    "provision_fault": ({},),
    "fw_note": ({"versions": {1: (3, 10), 2: (3, 9)}}, {"resolution": [(4, 2)]}),
    "dfu_state": ({"silent": (4, 5)},),
    "dfu_unconfirmed": ({"probe_code": "missing", "missing": [4]},),
}


def rendered():
    """``{key: [sentence, …]}`` of every key, rendered with its parameters (health_warn in all three kinds)."""
    out = {}
    for key in texts_de.keys():
        if key == "health_warn":
            out[key] = [texts_de.sentence(key, kind="temperature", sid=2, temp=63),
                        texts_de.sentence(key, kind="current", sid=3, amps=1.6),
                        texts_de.sentence(key, **PARAMS[key])]
        else:
            out[key] = [texts_de.sentence(key, **params) for params in (PARAMS.get(key, {}), *OTHER_FORMS.get(key, ()))]
    return out


class EveryForm(unittest.TestCase):
    def test_what_a_key_can_say_besides_is_rendered_too(self):
        """A parameter that may be left out makes another sentence, and a fence that never sees it holds nothing. (Until 2026-12-25 two
        sentences about the 12 V of an update stood in none.)"""
        for key in texts_de.keys():
            say = texts_de._SENTENCES.get(key)                       # noqa: SLF001
            optional = [p for p in inspect.signature(say).parameters.values() if p.default is not p.empty] if callable(say) else []
            with self.subTest(key=key):
                if optional and key != "health_warn":                # that one: all three kinds, above
                    self.assertGreater(len(rendered()[key]), 1, f"OTHER_FORMS: {', '.join(str(p) for p in optional)}")
                    self.assertEqual(len(set(rendered()[key])), len(rendered()[key]), "the same sentence twice")


class Displayed(unittest.TestCase):
    def test_every_displayed_code_has_a_sentence(self):
        displayed = {c.name for c in codes.CODES if c.displayed}
        self.assertEqual(set(texts_de.keys()) - set(texts_de.EXTRA_KEYS) - texts_de.PENDING_CODES, displayed)
        for name in displayed:
            with self.subTest(name):
                self.assertTrue(rendered()[name][0])
        self.assertEqual(set(texts_de.EXTRA_KEYS), {"remedy_edge", "remedy_wrongway", "leader_silent"})

    def test_a_pending_code_has_its_sentence_until_the_schema_numbers_it(self):
        # An arm-link code bp_schema does not number yet is answered by name. Once the schema numbers it, this
        # test fails: the code then leaves PENDING_CODES and is displayed like any other.
        for name in texts_de.PENDING_CODES:
            with self.subTest(name):
                self.assertNotIn(name, codes.BY_NAME, "numbered now: remove it from PENDING_CODES")
                self.assertTrue(texts_de.sentence(name))
                self.assertIn(name, texts_de.keys())

    def test_the_reminder_fires_once_a_pending_code_is_numbered(self):
        # The mechanism for the next pending code: answered by name while bp_schema lacks it, and the test above
        # fails the moment the schema numbers it while it is still listed as pending.
        fake = "future_armlink_code"
        text = "[WARNUNG] Eine künftige Meldung des Roboterarms."
        with mock.patch.dict(texts_de._SENTENCES, {fake: text}), \
                mock.patch.object(texts_de, "PENDING_CODES", frozenset({fake})):
            self.assertEqual(texts_de.sentence(fake), text)
            self.assertIn(fake, texts_de.keys())
            self.assertEqual(self._run_reminder(), 0)
            numbered = codes.Code(250, fake, "event", True, fake)
            with mock.patch.dict(codes.BY_NAME, {fake: numbered}), mock.patch.dict(codes.BY_VALUE, {250: numbered}):
                self.assertEqual(self._run_reminder(), 1)

    @staticmethod
    def _run_reminder():
        result = unittest.TestResult()
        Displayed("test_a_pending_code_has_its_sentence_until_the_schema_numbers_it").run(result)
        return len(result.failures) + len(result.errors)

    def test_the_rails_abort_is_numbered_and_displayed(self):
        entry = codes.BY_NAME[rail.ABORTED]
        self.assertEqual((entry.value, entry.kind, entry.displayed), (126, "event", True))
        self.assertNotIn(rail.ABORTED, texts_de.PENDING_CODES)
        self.assertEqual(texts_de.sentence(126), texts_de.sentence(rail.ABORTED))
        self.assertTrue(texts_de.sentence(126).startswith("[WARNUNG] "))

    def test_the_not_displayed_codes_have_none(self):
        self.assertEqual({c.name for c in codes.CODES if not c.displayed}, NOT_DISPLAYED)
        for name in NOT_DISPLAYED:
            with self.subTest(name):
                with self.assertRaises(ValueError):
                    texts_de.sentence(name)
                with self.assertRaises(ValueError):
                    texts_de.sentence(codes.BY_NAME[name].value)

    def test_codes_by_number_and_by_name_agree(self):
        for code in codes.CODES:
            if code.displayed:
                with self.subTest(code.name):
                    params = PARAMS.get(code.name, {})
                    if code.name == "health_warn":
                        continue
                    self.assertEqual(texts_de.sentence(code.value, **params), texts_de.sentence(code.name, **params))


class GermanLint(unittest.TestCase):
    def setUp(self):
        self.lint = _lint()

    def test_every_sentence_passes_the_lint(self):
        for key, sentences in rendered().items():
            for text in sentences:
                with self.subTest(key=key, text=text[:60]):
                    self.assertIsNone(self.lint.TRANSLITERATIONS.search(text), text)
                    german = bool(self.lint.GERMAN_CHARS.search(text) or self.lint.GERMAN_WORDS.search(text))
                    self.assertFalse(not german and self.lint.ENGLISH_WORDS.search(text), text)
                    if key not in PORTED:
                        self.assertTrue(german, f"a new sentence must read as German: {text}")

    def test_the_lint_catches_a_transliteration(self):
        # The check above has teeth: a sentence spelt with "ue" for "ü" fails it.
        self.assertIsNotNone(self.lint.TRANSLITERATIONS.search(
            texts_de.sentence("leader_absent").replace("prüfen", "pruefen")))


class _ReplyBus:
    """The bus the seed, the energise and the torque-off paths of ``set_torque`` talk to: positions answer,
    the torque-on write and the torque-off write that follows it raise."""

    def __init__(self, fb, ticks):
        self.fb = fb
        self.ticks = ticks
        self.writes = []

    def sync_read(self, addr, length, ids):
        data = {sid: (0, self.fb.le16(self.fb.encode_sign_magnitude(self.ticks[i], 15)) + b"\x00" * (length - 2))
                for i, sid in enumerate(ids)}
        return data

    def sync_write(self, addr, payload):
        self.writes.append(addr)
        if addr == self.fb.REG_TORQUE_ENABLE:
            raise OSError("the bus is gone")


class PortedSentences(unittest.TestCase):
    """The driver's own text for the same inputs."""

    def setUp(self):
        self.clock = fs.SimClock()
        self.h = dh.DriverHarness(self.clock)
        self.ns = self.h.ns

    def probe(self, configure):
        bus = fs.v1_arm(clock=self.clock)
        configure(bus)
        ok, message, _notes = self.h.probe(self.h.open_bus(bus))
        self.assertFalse(ok)
        return message

    def test_the_torque_on_guards(self):
        offenders = ([(2, 4070)], [(3, 20), (2, 4080)])
        for o, healing in itertools.product(offenders, (False, True)):
            with self.subTest(offenders=o, self_healing=healing):
                self.assertEqual(texts_de.sentence("edge_at_boot" if healing else "edge", offenders=o),
                                 self.ns["edge_refusal_message"](o, self_healing=healing))
        for o, flag in itertools.product(([(2, 4000, 60, 3940)], [(2, 4000, 60, 3940), (3, 10, 4090, -4080)]),
                                         (True, False)):
            with self.subTest(wrongway=o, torque_off_ok=flag):
                self.assertEqual(texts_de.sentence("wrongway", offenders=o, torque_off_ok=flag),
                                 self.ns["wrong_way_abort_message"](o, torque_off_ok=flag))
        for flag in (True, False):
            with self.subTest(read_after_energise=flag):
                self.assertEqual(texts_de.sentence("read_after_energise", missing=[2, 5], torque_off_ok=flag),
                                 self.ns["post_energise_read_failure_message"]([2, 5], torque_off_ok=flag))

    def test_the_seed_read(self):
        sim = fs.v1_arm(clock=self.clock)
        sim.set_silent(6)        # the SYNC_READ chain ends at the first silent servo: the last one names only itself
        node = self.h.node(self.h.open_bus(sim))
        self.assertIsNone(node._seed_goal_from_present_locked())
        self.assertEqual(node._torque_refusal[0], "read")
        self.assertEqual(texts_de.sentence("read", missing=[6]), node._torque_refusal[1])

    def test_the_failed_torque_off(self):
        node = self.h.node(_ReplyBus(self.h.fb, [2048, 2465, 2465, 2048, 2048, 2635]))
        self.assertFalse(node.set_torque(True))
        self.assertIn(texts_de.sentence("torque_off_failed"), node.errors)

    def test_the_boot_probe(self):
        self.assertEqual(texts_de.sentence("all_silent"),
                         self.probe(lambda bus: [bus.set_silent(sid) for sid in range(1, 7)]))
        self.assertEqual(texts_de.sentence("missing", missing=[3, 5]),
                         self.probe(lambda bus: [bus.set_silent(3), bus.set_silent(5)]))
        self.assertEqual(texts_de.sentence("model", wrong=[(4, 1234)]),
                         self.probe(lambda bus: bus.servo(4).poke_u16(3, 1234)))
        lo, hi = 1024, 3072
        self.assertEqual(texts_de.sentence("band", sid=1, present=300, lo_exp=lo, hi_exp=hi),
                         self.probe(lambda bus: bus.place(1, 300)))

    def test_read_failed_keeps_the_cabling_remedy(self):
        # FX-E7: only the exception text goes.
        message = self.probe(lambda bus: bus.drop_replies(2, count=100, addr=33))
        prefix = "[FEHLER] Servo 2: EEPROM-Kontrolle fehlgeschlagen ("
        self.assertTrue(message.startswith(prefix), message)
        without = prefix[:-2] + message[message.index(") — ") + 1:]
        self.assertEqual(texts_de.sentence("read_failed", sid=2), without)
        self.assertIn("Verkabelung prüfen", texts_de.sentence("read_failed", sid=2))

    def test_the_reworded_provisioning_sentences_keep_the_first_clause(self):
        cases = [
            ("mode", dict(sid=5, mode=1), lambda bus: bus.servo(5).poke(33, 1), "nicht provisioniert. "),
            ("phase", dict(sid=4), lambda bus: bus.servo(4).poke(18, 0x10), "Kinematik. "),
            ("window", dict(sid=2, lo=2040, hi=4095, lo_exp=2048, hi_exp=4095),
             lambda bus: bus.servo(2).poke_u16(9, 2040), "[2048, 4095]"),
        ]
        for code, params, configure, clause_end in cases:
            with self.subTest(code):
                driver = self.probe(configure)
                first = driver[:driver.index(clause_end) + len(clause_end)].rstrip()
                ours = texts_de.sentence(code, **params)
                self.assertTrue(ours.startswith(first), (ours, first))
                self.assertTrue(ours.endswith(texts_de.REPROVISION_DE))
                self.assertNotIn("feetech_provision", ours)
                self.assertNotIn("EDUBOTICS_", ours)

    def test_the_rail_refusals(self):
        nan = float("nan")
        cases = [
            ("torque_off", dict(torque_on=False), ["joint1"], [([0.2], 0, 0)]),
            ("bus_fault", dict(bus_fault=True), ["joint1"], [([0.2], 0, 0)]),
            ("non_finite", {}, ["joint1"], [([nan], 0, 0)]),
            ("unknown_joints", {}, ["x", "y"], [([0.2, 0.2], 0, 0)]),
        ]
        for code, state, names, points in cases:
            with self.subTest(code):
                driver = armlink_rig.DriverRail([0.0] * 6, **state)
                self.assertEqual(driver.receive(names, points), code)
                expected = (texts_de.sentence(code, names=names) if code == "unknown_joints"
                            else texts_de.sentence(code))
                self.assertEqual(driver.node.warnings, [expected])

    def test_the_bus_fault_latch_and_its_end(self):
        sim = fs.v1_arm(clock=self.clock)
        node = self.h.node(self.h.open_bus(sim))
        sim.set_silent(6)
        node._read_tick()
        self.clock.advance(1_100_000)
        node._read_tick()
        self.assertIn(texts_de.sentence("bus_fault_latched", missing=[6]), node.errors)
        sim.set_silent(6, False)
        node._read_tick()
        self.assertIn(texts_de.sentence("bus_ok"), node.infos)

    def test_the_status_bits(self):
        for error in (0x01, 0x24, 0x12, 0xC0):
            with self.subTest(error=error):
                sim = fs.v1_arm(clock=self.clock)
                sim.force_status_bits(2, error)
                node = self.h.node(self.h.open_bus(sim))
                self.clock.advance(6_000_000)
                node._read_tick()
                self.assertIn(texts_de.sentence("status_bits", sid=2, error=error), node.warnings)
        for error in range(256):
            self.assertEqual(texts_de.describe_error_bits(error), self.h.fb.describe_error_bits(error))

    def test_the_firmware_notes(self):
        for versions in ({1: (3, 10), 2: (3, 10)}, {1: (3, 10), 2: (3, 9)}, {1: (3, 9), 2: (3, 9)}):
            with self.subTest(versions=versions):
                notes = self.ns["firmware_fingerprint_notes"](versions)
                if notes:
                    self.assertEqual(texts_de.sentence("fw_note", versions=versions), "\n".join(notes))
        driver = self.ns["angular_resolution_note"]([(4, 2)])
        first = driver[:driver.index("Der Arm startet trotzdem")]
        ours = texts_de.sentence("fw_note", resolution=[(4, 2)])
        self.assertTrue(ours.startswith(first))
        self.assertTrue(ours.endswith(texts_de.REPROVISION_DE))
        self.assertNotIn("feetech_provision", ours)

    def test_the_boot_remedies(self):
        remedies = self.ns["BOOT_PHYSICAL_REMEDY_DE"]
        self.assertEqual(texts_de.sentence("remedy_edge"), remedies["edge"])
        self.assertEqual(texts_de.sentence("remedy_wrongway"), remedies["wrongway"])
        self.assertEqual(set(remedies), {"edge", "wrongway"})

    def test_the_self_healing_tails(self):
        self.assertTrue(texts_de.sentence("edge_at_boot", offenders=[(2, 4080)]).endswith(
            "Die Umgebung startet dann von selbst weiter."))
        self.assertTrue(texts_de.sentence("band", **PARAMS["band"]).endswith(
            "die Umgebung startet dann von selbst weiter."))


if __name__ == "__main__":
    unittest.main()
