# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``native/protocol/arm_spec.py`` equals today's driver, its bus module and the provisioning tool
(spec B, B07a acceptance 3, the arm-spec half).

The driver node cannot be imported (rclpy), so its module-level assignments are taken from its
source by AST and executed with an EMPTY environment (``native/protocol/vectors/driver_ref.py``):
what is compared is the driver's default, never a developer's env knob. The tool's safety
literals are ``ast.literal_eval``-ed; the register writes of its ``provision`` are read from the
AST of its calls. Every reference path comes from ``reference_paths.py``.
"""

from __future__ import annotations

import ast
import json
import os
import random
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
_VECTORS = os.path.join(_PROTOCOL, "vectors")
for _p in (_PROTOCOL, _VECTORS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import driver_ref  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402

# arm_spec name → the driver node's name. The driver's env-parsed knobs are compared by their
# defaults (_DEFAULT_*): the native stack has no env, every knob is a compiled constant (D-B10).
DRIVER_EQUAL = {
    "ARM_PROFILE": "ARM_PROFILE",
    "SERVO_IDS": "SERVO_IDS",
    "JOINT_NAMES": "JOINT_NAMES",
    "JOINT_LIMITS_RAD": "JOINT_LIMITS_RAD",
    "HOME_JOINTS_RAD": "HOME_JOINTS_RAD",
    "GRIPPER_OPEN_RAD": "GRIPPER_OPEN_RAD",
    "JOINT_SIGNS": "_DEFAULT_SIGNS",
    "TICKS_PER_REV": "TICKS_PER_REV",
    "CENTER_TICK": "CENTER_TICK",
    "RAD_PER_TICK": "RAD_PER_TICK",
    "WRITE_ACCELERATION": "WRITE_ACCELERATION",
    "GOAL_SPEED_CAP_STEPS": "GOAL_SPEED_CAP_STEPS",
    "SEED_SPEED_STEPS": "SEED_SPEED_STEPS",
    "BOOT_POSITION_TOLERANCE_TICKS": "_DEFAULT_BOOT_POSITION_TOLERANCE_TICKS",
    "EDGE_REFUSE_MARGIN_TICKS": "_DEFAULT_EDGE_REFUSE_MARGIN_TICKS",
    "TORQUE_ABORT_ERROR_TICKS": "_DEFAULT_TORQUE_ABORT_ERROR_TICKS",
    "GOAL_EDGE_MARGIN_TICKS": "_DEFAULT_GOAL_EDGE_MARGIN_TICKS",
    "GOAL_EDGE_MARGIN_MAX_TICKS": "_GOAL_EDGE_MARGIN_MAX_TICKS",
    "POST_ENERGISE_READ_ATTEMPTS": "POST_ENERGISE_READ_ATTEMPTS",
    "READ_FAIL_STOP_S": "READ_FAIL_STOP_S",
    "BOOT_TORQUE_ON_ATTEMPTS": "BOOT_TORQUE_ON_ATTEMPTS",
    "BOOT_TORQUE_ON_RETRY_S": "BOOT_TORQUE_ON_RETRY_S",
    "PHYSICAL_TORQUE_REFUSALS": "PHYSICAL_TORQUE_REFUSALS",
}
# The one deliberate difference (D-B5: the board loops at 100 Hz; 50 Hz was a usbipd/WSL artefact).
DELIBERATE = {"LOOP_HZ": (100, 50.0)}
# Driver defaults with no board counterpart, each with the reason.
NOT_THE_BOARDS = {
    "_DEFAULT_BOOT_HOME_FLOOR_TOL_M": "the boot-home floor check is the engine's: spec C's home.py calls the driver's "
                                      "boot_home_floor_decision as a library (SPEC-C appendix tower kit T13)",
}
# arm_spec name → the provisioning tool's module literal of the same meaning.
TOOL_EQUAL = {
    "ARM_MAX_TORQUE": "ARM_MAX_TORQUE",
    "GRIPPER_MAX_TORQUE": "GRIPPER_MAX_TORQUE",
    "PROTECTION_CURRENT": "PROTECTION_CURRENT",
    "OVERLOAD_TORQUE": "OVERLOAD_TORQUE",
    "RETURN_DELAY": "RETURN_DELAY",
}
# arm_spec.STS_REGISTERS name → the bus module's REG_* name.
BUS_REGISTER = {name: f"REG_{name}" for name in arm_spec.STS_REGISTERS}


class DriverLiterals(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ns = driver_ref.load_driver()

    def test_every_mapped_value_equals_the_driver(self):
        for ours, theirs in DRIVER_EQUAL.items():
            with self.subTest(arm_spec=ours, driver=theirs):
                self.assertEqual(getattr(arm_spec, ours), self.ns[theirs])
                self.assertEqual(type(getattr(arm_spec, ours)), type(self.ns[theirs]))

    def test_the_driver_runs_its_defaults_here(self):
        # The comparison is against the driver's defaults: with no environment, its live knobs equal them.
        for live, default in (("JOINT_SIGNS", "_DEFAULT_SIGNS"),
                              ("BOOT_POSITION_TOLERANCE_TICKS", "_DEFAULT_BOOT_POSITION_TOLERANCE_TICKS"),
                              ("EDGE_REFUSE_MARGIN_TICKS", "_DEFAULT_EDGE_REFUSE_MARGIN_TICKS"),
                              ("TORQUE_ABORT_ERROR_TICKS", "_DEFAULT_TORQUE_ABORT_ERROR_TICKS"),
                              ("GOAL_EDGE_MARGIN_TICKS", "_DEFAULT_GOAL_EDGE_MARGIN_TICKS")):
            with self.subTest(live=live):
                self.assertEqual(self.ns[live], self.ns[default])

    def test_loop_hz_is_the_one_deliberate_difference(self):
        for name, (ours, theirs) in DELIBERATE.items():
            self.assertEqual(getattr(arm_spec, name), ours)
            self.assertEqual(self.ns[name], theirs)

    def test_every_driver_default_is_accounted_for(self):
        defaults = [n for n in driver_ref.driver_assignment_names() if n.startswith("_DEFAULT_")]
        self.assertGreaterEqual(len(defaults), 6)
        mapped = set(DRIVER_EQUAL.values()) | set(NOT_THE_BOARDS)
        self.assertEqual([n for n in defaults if n not in mapped], [],
                         "a new driver default: add it to arm_spec.py (or say here why the board has none)")

    def test_the_mapped_names_are_still_the_drivers(self):
        names = set(driver_ref.driver_assignment_names())
        for theirs in list(DRIVER_EQUAL.values()) + list(DELIBERATE) + list(NOT_THE_BOARDS):
            self.assertIn(theirs, names)


class ToolLiterals(unittest.TestCase):
    def test_the_safety_eeprom_equals_the_provisioning_tool(self):
        for ours, theirs in TOOL_EQUAL.items():
            with self.subTest(arm_spec=ours):
                self.assertEqual(getattr(arm_spec, ours), driver_ref.tool_literal(theirs))

    def test_response_status_level_is_what_provision_writes(self):
        writes = driver_ref.tool_provision_writes()
        level = [value for addr, size, value in writes if addr == arm_spec.STS_REGISTERS["RESPONSE_STATUS_LEVEL"][0]]
        self.assertEqual(level, [arm_spec.RESPONSE_STATUS_LEVEL])

    def test_the_claw_gets_the_gripper_torque(self):
        # The tool: GRIPPER_MAX_TORQUE if sid == SERVO_IDS[-1] else ARM_MAX_TORQUE.
        self.assertEqual(arm_spec.MAX_TORQUE_EXPECTED, (800, 800, 800, 800, 800, 150))
        self.assertEqual(driver_ref.tool_literal("SERVO_IDS")[-1], arm_spec.SERVO_IDS[-1])

    def test_leader_max_torque_is_the_literal_zero(self):
        # Owner Q-B2 = (a): a compile-time literal 0, never an expression or an option (D-B20).
        with open(os.path.join(_PROTOCOL, "arm_spec.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        node = next(n for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "LEADER_MAX_TORQUE" for t in n.targets))
        self.assertIsInstance(node.value, ast.Constant)
        self.assertIs(type(node.value.value), int)
        self.assertEqual(node.value.value, 0)

    def test_the_passthrough_allowlist_is_exactly_what_provision_writes(self):
        # FX-C17: the WRITE allowlist of appendix protocol §3.5 = the register bytes the tool writes.
        written = set()
        for addr, size, _value in driver_ref.tool_provision_writes():
            written |= set(range(addr, addr + size))
        self.assertEqual(set(arm_spec.PASSTHROUGH_WRITE_REGISTERS), written)
        self.assertEqual(sorted(arm_spec.PASSTHROUGH_WRITE_REGISTERS), list(arm_spec.PASSTHROUGH_WRITE_REGISTERS))
        self.assertEqual(set(arm_spec.PASSTHROUGH_WRITE_REGISTERS),
                         {7, 8, 9, 10, 11, 12, 16, 17, 18, 28, 29, 30, 31, 32, 33, 36, 40, 55})

    def test_register_40_is_written_only_with_zero_by_provision(self):
        torque = arm_spec.STS_REGISTERS["TORQUE_ENABLE"][0]
        values = {value for addr, size, value in driver_ref.tool_provision_writes() if addr <= torque < addr + size}
        self.assertEqual(values, set(arm_spec.PASSTHROUGH_REG40_VALUES))
        self.assertEqual(arm_spec.PASSTHROUGH_REG40_VALUES, (0,))


class BusModule(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fb = driver_ref.load_bus()

    def test_position_limit_window_equals_the_bus_module_on_every_limit_and_sign(self):
        pairs = list(arm_spec.JOINT_LIMITS_RAD) + list(arm_spec.LEADER_JOINT_LIMITS_RAD)
        rng = random.Random(0xA11)
        pairs += [tuple(sorted((rng.uniform(-4.0, 4.0), rng.uniform(-4.0, 4.0)))) for _ in range(20000)]
        pairs += [(k * arm_spec.RAD_PER_TICK / 2, (k + 1) * arm_spec.RAD_PER_TICK / 2) for k in range(-9000, 9000)]
        for lo, hi in pairs:
            for sign in (-1, 1):
                self.assertEqual(arm_spec.position_limit_window(lo, hi, sign),
                                 self.fb.position_limit_window(lo, hi, sign), (lo, hi, sign))

    def test_the_designed_windows(self):
        # Spec B §12 P11 / CLAUDE.md: the windows at sign +1.
        self.assertEqual(arm_spec.WINDOWS, ((1024, 3072), (2048, 4095), (2048, 4095), (796, 3300), (1024, 3072),
                                            (2048, 3072)))
        for i, window in enumerate(arm_spec.WINDOWS):
            self.assertEqual(window, self.fb.position_limit_window(*arm_spec.JOINT_LIMITS_RAD[i],
                                                                   arm_spec.JOINT_SIGNS[i]))

    def test_register_addresses_equal_the_bus_module(self):
        for name, (addr, _size) in arm_spec.STS_REGISTERS.items():
            with self.subTest(register=name):
                self.assertEqual(addr, getattr(self.fb, BUS_REGISTER[name]))

    def test_every_fingerprint_slot_reads_a_bus_module_register(self):
        regs = {addr for name, (addr, _s) in arm_spec.STS_REGISTERS.items()}
        for slot, addr, size in arm_spec.FINGERPRINT_SLOTS[1:]:
            with self.subTest(slot=slot):
                self.assertIn(addr, regs)
                self.assertGreater(size, 0)

    def test_models_register_40_status_bits_and_resolution(self):
        self.assertEqual(set(arm_spec.STS_ACCEPTED_MODELS), set(self.fb.STS_ACCEPTED_MODELS))
        # The O4 leader is one variant on every joint (ST3215-C001, LEADER-DESIGN-O4 §9.2).
        self.assertEqual(arm_spec.LEADER_ACCEPTED_MODELS, (self.fb.STS3215_MODEL_NUMBER,))
        self.assertEqual(arm_spec.STS3215_MODEL_NUMBER, self.fb.STS3215_MODEL_NUMBER)
        self.assertEqual(arm_spec.STS3250_MODEL_NUMBER, self.fb.STS3250_MODEL_NUMBER)
        self.assertEqual(set(arm_spec.SAFE_TORQUE_ENABLE_VALUES), set(self.fb.SAFE_TORQUE_ENABLE_VALUES))
        self.assertEqual([m for m, _ in arm_spec.STATUS_BITS], [m for m, _ in self.fb.ERROR_BITS_DE])
        self.assertEqual(arm_spec.ANGULAR_RESOLUTION_SINGLE_TURN, self.fb.ANGULAR_RESOLUTION_SINGLE_TURN)
        self.assertEqual(arm_spec.CENTER_TICK, self.fb.CENTER_TICK)
        self.assertEqual(arm_spec.TICKS_PER_REV, self.fb.TICKS_PER_REV)


class ProbeFamilyCarriesTheLeaderValue(unittest.TestCase):
    def test_max_torque_zero_on_every_follower_id_is_refused(self):
        # Acceptance 3: the probe family includes Max_Torque_Limit 0 on every follower id, refused max_torque.
        with open(os.path.join(_VECTORS, "guards", "probe.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        slot = doc["slots"].index("max_torque")
        for index, sid in enumerate(arm_spec.SERVO_IDS):
            rows = [r for r in doc["cases"] if r[6] == 1 and r[7:10] == [index, slot, arm_spec.LEADER_MAX_TORQUE]]
            with self.subTest(servo=sid):
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][:3], [0, sid, codes.PROBE_MAX_TORQUE])


if __name__ == "__main__":
    unittest.main()
