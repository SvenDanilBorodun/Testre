# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware core's bootstrap: PROBE, HELLO, the sessions and the read-only boot probe
(spec B, B03 acceptance 10; appendix protocol §2, §3.1, §5.1).

The core runs on the host through ``core_harness`` (a recording HAL and a fake servo bus, built
with the sanitisers for each build variant). The arm on the fake bus is a provisioned V1 at rest
in the middle of its windows unless a scenario says otherwise.
"""

from __future__ import annotations

import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_HOST = os.path.join(_REPO, "native", "firmware", "host")
if _HOST not in sys.path:
    sys.path.insert(0, _HOST)

import coreharness as ch  # noqa: E402
from edubotics_boardproto import SCHEMA_HASH, codes  # noqa: E402

PROD, BENCH, DIAG = 1, 2, 3
K_BOOT_PROBING, K_BUS_SILENT, K_PROVISION_FAULT, K_LIMP, K_HOLD, K_MIXED = 0, 1, 2, 3, 4, 5
HELLO_BENCH = {"proto": 1, "host_kind": 3, "session_nonce": 0x1234}


def hello(**changes):
    fields = dict(HELLO_BENCH)
    fields.update(changes)
    return ch.rx("HELLO", fields)


_CODES = {c.name: c.value for c in codes.CODES}


def code(name):
    return _CODES[name]


class BootIdAndKey(unittest.TestCase):
    def test_boot_id_changes_on_every_injected_reset_and_the_schema_hash_is_the_accepted_versions(self):
        lines = []
        for _ in range(20):
            lines += ["boot 3", ch.rx("PROBE", {}), hello()]
        result = ch.run(self, DIAG, lines)
        acks = result.named("HELLO_ACK")
        self.assertEqual(len(acks), 20)
        ids = [a["boot_id"] for a in acks]
        self.assertEqual(len(set(ids)), 20, ids)
        self.assertNotIn(0, ids)
        for ack in acks:
            self.assertEqual(ack["proto_accepted"], 1)
            self.assertEqual(ack["refuse_code"], 0)
            self.assertEqual(bytes(ack["schema_hash"]), SCHEMA_HASH)
            self.assertEqual(ack["session_nonce"], 0x1234)
            self.assertEqual(ack["reset_reason"], 3)
        self.assertEqual(len(result.named("PROBE_ACK")), 20)
        # uptime goes back at every reset (the bench's second reset signal, B3)
        self.assertTrue(all(a["uptime_ms"] < 2000 for a in acks), [a["uptime_ms"] for a in acks])

    def test_update_only_session_is_accepted_at_proto_max_and_refuses_everything_else(self):
        result = ch.run(self, PROD, [
            "boot",
            ch.rx("PROBE", {}),
            hello(proto=1, host_kind=4, session_nonce=77),
            ch.rx("ENERGISE", {"cmd_id": 5, "stops": 1}),
            ch.rx("TORQUE_OFF", {"cmd_id": 6, "mask": 0x3F}),
            ch.rx("SETPOINT", {"seq": 1, "tick": [2048] * 6, "v_ff": [0] * 6, "span_us": 0}),
            ch.rx("DIAG_STATE_RING", {"cmd_id": 7, "from_index": 0, "count": 1}),
            ch.rx("HEARTBEAT", {"session_nonce": 77}),
        ])
        probe_ack = result.named("PROBE_ACK")[0]
        ack = result.named("HELLO_ACK")[0]
        self.assertEqual(ack["proto_accepted"], probe_ack["proto_max"])
        self.assertEqual(ack["refuse_code"], 0)
        acks = {a["cmd_id"]: a for a in result.named("ACK")}
        self.assertEqual(acks[5]["result"], code("update_only_session"))
        self.assertEqual(acks[6]["result"], code("update_only_session"))
        self.assertEqual(acks[7]["result"], code("update_only_session"))
        errors = result.named("ERROR")
        self.assertEqual([(e["code"], e["related_type"]) for e in errors], [(code("update_only_session"), 0x08)])
        self.assertEqual(result.names().count("ACK"), 3)

    def test_a_normal_hello_outside_the_range_is_refused(self):
        result = ch.run(self, PROD, [
            "boot",
            ch.rx("PROBE", {}),
            hello(proto=2),
            ch.rx("DIAG_STATE_RING", {"cmd_id": 9, "from_index": 0, "count": 1}),
            hello(proto=0, session_nonce=8),
        ])
        first, second = result.named("HELLO_ACK")
        self.assertEqual(first["proto_accepted"], 0)
        self.assertEqual(first["refuse_code"], code("firmware_too_old"))
        self.assertEqual(bytes(first["schema_hash"]), bytes(8))
        self.assertEqual(second["proto_accepted"], 0)
        self.assertEqual(second["refuse_code"], code("app_too_old"))
        # A refused HELLO opens no session: the next command is answered ERROR session, never ACKed.
        errors = result.named("ERROR")
        self.assertEqual(errors[0]["code"], code("session"))
        self.assertEqual(errors[0]["related_type"], 0x33)
        self.assertEqual(errors[0]["related_cmd_id"], 9)
        self.assertEqual(result.named("ACK"), [])
        self.assertEqual(result.named("EVENT"), [])

    def test_energise_in_an_update_only_session_at_proto_max_in_every_variant(self):
        for variant in (PROD, BENCH, DIAG):
            with self.subTest(variant=variant):
                result = ch.run(self, variant, ["boot", hello(host_kind=4), ch.rx("ENERGISE", {"cmd_id": 1, "stops": 1})])
                self.assertEqual(result.named("HELLO_ACK")[0]["variant"], variant)
                self.assertEqual(result.named("ACK")[0]["result"], code("update_only_session"))


class Sessions(unittest.TestCase):
    def test_frames_before_hello_are_answered_error_session(self):
        result = ch.run(self, DIAG, [
            "boot",
            ch.rx("DIAG_ECHO", {"cmd_id": 3, "data": b"ab"}),
            ch.rx("HEARTBEAT", {"session_nonce": 1}),
            ch.rx("ENERGISE", {"cmd_id": 4, "stops": 1}),
        ])
        errors = result.named("ERROR")
        self.assertEqual([(e["code"], e["related_type"], e["related_cmd_id"]) for e in errors],
                         [(code("session"), 0x31, 3), (code("session"), 0x03, 0), (code("session"), 0x04, 4)])
        self.assertEqual(result.named("DIAG_ECHO_REPLY"), [])
        self.assertEqual(result.named("ACK"), [])

    def test_probe_ack_and_the_boot_event_once_per_boot(self):
        result = ch.run(self, BENCH, [
            "boot 1", ch.rx("PROBE", {}), hello(), hello(session_nonce=99),
            "boot 3", hello(session_nonce=5),
        ])
        probe_ack = result.named("PROBE_ACK")[0]
        self.assertEqual(probe_ack["magic"], "EDBA")
        self.assertEqual(probe_ack["board_kind"], 1)
        self.assertEqual((probe_ack["proto_min"], probe_ack["proto_max"]), (1, 1))
        self.assertEqual(probe_ack["variant"], BENCH)
        names = result.names()
        # HELLO_ACK, EVENT boot, HELLO_ACK (no second boot event), then after the reset HELLO_ACK, EVENT boot
        self.assertEqual([n for n in names if n in ("HELLO_ACK", "EVENT")],
                         ["HELLO_ACK", "EVENT", "HELLO_ACK", "HELLO_ACK", "EVENT"])
        events = result.named("EVENT")
        self.assertEqual([e["code"] for e in events], [code("boot")] * 2)
        self.assertEqual([e["data"][0] for e in events], [1, 3])
        self.assertEqual([e["data"][1] for e in events], [0, 0])

    def test_a_heartbeat_of_another_session_is_refused(self):
        result = ch.run(self, DIAG, ["boot", hello(session_nonce=10), ch.rx("HEARTBEAT", {"session_nonce": 10}),
                                     ch.rx("HEARTBEAT", {"session_nonce": 11})])
        errors = result.named("ERROR")
        self.assertEqual([(e["code"], e["related_type"]) for e in errors], [(code("session"), 0x03)])

    def test_kernel_commands_are_not_in_this_build(self):
        # B03 has no kernel: every command it does not implement is refused, never acted on.
        result = ch.run(self, PROD, ["boot", hello(), ch.rx("ENERGISE", {"cmd_id": 1, "stops": 1}),
                                     ch.rx("TRAJ", {"cmd_id": 2, "stops": 1, "flags": 0, "purpose": 0, "start_at_us": 0,
                                                    "points": [{"t_us": 10000, "tick": [2048] * 6}]}),
                                     ch.rx("DFU_END", {"cmd_id": 3})])
        acks = {a["cmd_id"]: a["result"] for a in result.named("ACK")}
        self.assertEqual(acks, {1: code("not_in_variant"), 2: code("not_in_variant"), 3: code("not_in_variant")})
        self.assertFalse([p for p in result.bus if p.instr in (0x03, 0x83)])

    def test_malformed_and_unknown_frames(self):
        result = ch.run(self, DIAG, [
            "boot", hello(),
            ch.rx_bytes(ch.frame.encode_wire(ch.frame.Packet(0x31, b"\x01\x00\x00\x00\x05abc"))),  # len 5, 3 bytes
            ch.rx_bytes(ch.frame.encode_wire(ch.frame.Packet(0x7E, b""))),
            ch.rx_bytes(ch.frame.encode_wire(ch.frame.Packet(0x01, b"EDBX"))),
        ])
        errors = [(e["code"], e["related_type"]) for e in result.named("ERROR")]
        self.assertEqual(errors, [(code("bad_length"), 0x31), (code("unknown_type"), 0x7E)])
        self.assertEqual(result.named("PROBE_ACK"), [])


class BootProbe(unittest.TestCase):
    def _ack(self, scenario, variant=DIAG):
        result = ch.run(self, variant, list(scenario) + ["boot", hello()])
        return result, result.named("HELLO_ACK")[0]

    def test_a_provisioned_limp_arm(self):
        result, ack = self._ack([])
        self.assertEqual(ack["probe_code"], code("ok"))
        self.assertEqual(ack["kernel_state"], K_LIMP)
        self.assertEqual(ack["torque_mask"], 0)
        self.assertEqual(ack["seen_ids"], 0x3F)
        self.assertEqual(ack["n_servos"], 6)
        for i, servo in enumerate(ack["servos"]):
            self.assertEqual(servo["id"], i + 1)
            self.assertEqual(servo["present"], 1)
            self.assertEqual(servo["model"], 2825 if i in (1, 2) else 777)
            self.assertEqual(servo["fp_code"], code("ok"))
            self.assertEqual(servo["angular_resolution"], 1)
            self.assertEqual((servo["fw_major"], servo["fw_minor"]), (3, 10))
        self.assertEqual(ack["features"], 0)

    def test_the_probe_writes_nothing_and_pings_ids_1_to_16(self):
        result = ch.run(self, DIAG, ["boot", "tick 300", "absent 3", "boot", "tick 300", hello()])
        self.assertFalse([p for p in result.bus if p.instr in (0x03, 0x83)], "the boot probe must never write")
        pings = [p.id for p in result.bus if p.instr == 0x01]
        self.assertEqual(pings[:16], list(range(1, 17)))
        # The probe reads the fingerprint registers with single READs, like the driver.
        reads = {(p.id, p.params[0], p.params[1]) for p in result.bus if p.instr == 0x02}
        for reg, size in ((3, 2), (33, 1), (18, 1), (9, 2), (11, 2), (56, 2), (0, 2), (30, 1), (16, 2), (28, 2),
                          (36, 1), (8, 1), (40, 1)):
            self.assertIn((1, reg, size), reads)
        # Return_Delay (register 7) is neither judged nor read before B9 enables it (FW-4).
        self.assertFalse([r for r in reads if r[1] == 7], "register 7 is not read while its check is compiled out")
        # A faulty arm is probed again every second (the first boot was healthy: no re-probe there).
        self.assertGreater(pings.count(1), 2)

    def test_a_torqued_arm_is_adopted_and_its_goal_read(self):
        result, ack = self._ack([f"servo {i} 40=1" for i in range(1, 7)])
        self.assertEqual(ack["kernel_state"], K_HOLD)
        self.assertEqual(ack["torque_mask"], 0x3F)
        goal_reads = [p.id for p in result.bus if p.instr == 0x02 and p.params[0] == 42 and p.params[1] == 2]
        self.assertEqual(sorted(goal_reads), [1, 2, 3, 4, 5, 6])
        boot = result.named("EVENT")[0]
        self.assertEqual(boot["data"][1], 0x3F)

    def test_mixed_torque(self):
        result, ack = self._ack(["servo 2 40=1", "servo 5 40=1"])
        self.assertEqual(ack["kernel_state"], K_MIXED)
        self.assertEqual(ack["torque_mask"], 0b010010)
        goal_reads = [p.id for p in result.bus if p.instr == 0x02 and p.params[0] == 42]
        self.assertEqual(sorted(goal_reads), [2, 5])

    def test_probe_codes(self):
        cases = {
            "missing": (["absent 3"], "missing", K_PROVISION_FAULT, 3),
            "all_silent": ([f"absent {i}" for i in range(1, 7)], "all_silent", K_BUS_SILENT, 0),
            "leader": (["add 11"], "leader_ids_present", K_PROVISION_FAULT, 0),
            "leader_only": ([f"absent {i}" for i in range(1, 7)] + ["add 12"], "leader_ids_present",
                            K_BUS_SILENT, 0),
            "extra": (["add 7"], "extra_ids_present", K_PROVISION_FAULT, 0),
            "max_torque": (["servo 2 16=0"], "max_torque", K_PROVISION_FAULT, 2),
            "model": (["servo 4 3=1000"], "model", K_PROVISION_FAULT, 4),
            "mode": (["servo 1 33=1"], "mode", K_PROVISION_FAULT, 1),
            "edge": (["servo 3 56=4080"], "edge_at_boot", K_PROVISION_FAULT, 3),
        }
        for name, (scenario, want, kernel_state, servo) in cases.items():
            with self.subTest(case=name):
                _, ack = self._ack(scenario)
                self.assertEqual(ack["probe_code"], code(want))
                self.assertEqual(ack["kernel_state"], kernel_state)
                if servo:
                    self.assertEqual(ack["servos"][servo - 1]["fp_code"], code(want))
        # The leader on the follower bus outranks a fingerprint fault; ids 11-16 show in seen_ids.
        _, ack = self._ack(["add 13", "absent 2"])
        self.assertEqual(ack["probe_code"], code("leader_ids_present"))
        self.assertEqual(ack["seen_ids"], 0x3D | (1 << 12))

    def test_a_follower_may_still_hold_itself_up_with_a_leader_on_its_bus(self):
        # The board restarted under a held arm. So who is sent to the 12 V then is told to hold it first (texts_de.SWAPPED_DE).
        _, ack = self._ack([f"servo {i} 40=1" for i in range(1, 7)] + ["add 11"])
        self.assertEqual((ack["probe_code"], ack["torque_mask"]), (code("leader_ids_present"), 0x3F))

    def test_an_unreadable_torque_enable_is_a_read_failure(self):
        _, ack = self._ack(["servo 4 noread=40"])
        self.assertEqual(ack["probe_code"], code("read_failed"))
        self.assertEqual(ack["kernel_state"], K_PROVISION_FAULT)
        self.assertEqual(ack["servos"][3]["fp_code"], code("read_failed"))
        self.assertEqual(ack["servos"][3]["fp_register"], 40)

    def test_a_servo_is_read_no_further_after_its_first_failed_read(self):
        # The driver's probe_bus gives a servo up at its first failed read; the verdict is that read.
        result, ack = self._ack(["servo 1 noread=33"])
        self.assertEqual(ack["probe_code"], code("read_failed"))
        self.assertEqual((ack["servos"][0]["fp_code"], ack["servos"][0]["fp_register"]), (code("read_failed"), 33))
        reads_1 = [p.params[0] for p in result.bus if p.instr == 0x02 and p.id == 1]
        self.assertEqual(reads_1[-1], 33, reads_1)
        self.assertNotIn(40, reads_1)

    def test_the_probe_stays_inside_the_task_watchdog_when_no_read_is_answered(self):
        # Six servos that answer their PING and no READ: one 12 ms timeout each, never thirteen,
        # so the boot probe ends far inside the bus task's 1 s watchdog (TWDT panic → reset loop).
        result, ack = self._ack([f"servo {i} reads=0" for i in range(1, 7)])
        self.assertEqual(ack["probe_code"], code("model"))
        boot = [p.t_us for p in result.bus]
        self.assertLess(boot[-1] - boot[0], 400_000)

    def test_a_fault_that_heals_moves_the_board_to_limp(self):
        result = ch.run(self, DIAG, ["absent 3", "boot", hello(), "add 3", "tick 120", hello(session_nonce=2)])
        first, second = result.named("HELLO_ACK")
        self.assertEqual(first["kernel_state"], K_PROVISION_FAULT)
        self.assertEqual(second["kernel_state"], K_LIMP)
        self.assertEqual(second["probe_code"], code("ok"))


if __name__ == "__main__":
    unittest.main()
