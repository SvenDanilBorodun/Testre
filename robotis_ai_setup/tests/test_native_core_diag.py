# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The diagnostic commands of the firmware core (spec B, B03 acceptance 2; appendix protocol §3.7).

``DIAG_BUS_TIMING`` measures the bus cycle shapes of bench B1, ``DIAG_ECHO`` the host link's
round trip (S13c), ``DIAG_STATE_RING`` reads the RAM ring (every variant). The diagnostics are
read-only: the one write any of them sends is shapes 4 and 5's 1-byte SYNC_WRITE of
``Acceleration`` (register 41), with the value read back from each servo first.
"""

from __future__ import annotations

import os
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
if _TESTS not in sys.path:
    sys.path.insert(0, _TESTS)

from test_native_core_boot import BENCH, DIAG, PROD, ch, code, hello  # noqa: E402

GOAL_AND_TORQUE = set(range(42, 48)) | {40}
HIST_BIN_US = 250  # DIAG_RESULT.hist: 32 bins of 250 µs, the last one open-ended (see diag.h)


def timing(cmd_id, shape, cycles=20, period_us=10_000):
    return ch.rx("DIAG_BUS_TIMING", {"cmd_id": cmd_id, "shape": shape, "cycles": cycles, "period_us": period_us})


def touched_registers(packet):
    out = set()
    for _, (addr, data) in packet.written_registers().items():
        out |= set(range(addr, addr + len(data)))
    return out


class DiagIsReadOnly(unittest.TestCase):
    def test_diag_never_writes_goal_or_torque(self):
        for variant in (DIAG, BENCH):
            with self.subTest(variant=variant):
                lines = ["servo 1 41=50", "servo 2 41=33", "boot", ch.rx("PROBE", {}), hello()]
                for shape in range(1, 6):
                    lines += [timing(shape, shape), "tick 25"]
                result = ch.run(self, variant, lines)
                self.assertEqual(len(result.named("PROBE_ACK")), 1)
                self.assertEqual(len(result.named("HELLO_ACK")), 1)
                acks = {a["cmd_id"]: a["result"] for a in result.named("ACK")}
                self.assertEqual(acks, {s: 0 for s in range(1, 6)})
                diag = {r["cmd_id"]: r for r in result.named("DIAG_RESULT")}
                self.assertEqual(sorted(diag), [1, 2, 3, 4, 5])
                for shape, res in diag.items():
                    self.assertEqual(res["shape"], shape)
                    self.assertEqual(res["n"], 20)
                    self.assertEqual(res["missed"], 0)
                    self.assertEqual(res["corrupt"], 0)
                writes = [p for p in result.bus if p.instr in (0x03, 0x83)]
                for p in writes:
                    self.assertFalse(touched_registers(p) & GOAL_AND_TORQUE, p)
                    self.assertEqual(p.instr, 0x83, "the only write is a SYNC_WRITE")
                    self.assertEqual((p.params[0], p.params[1]), (41, 1), "1 byte at register 41")
                # Shapes 4 and 5 write each servo the Acceleration it reported (50 here, 33 for id 2).
                self.assertEqual(len(writes), 40)
                for p in writes:
                    values = {sid: data[0] for sid, (_, data) in p.written_registers().items()}
                    self.assertEqual(values, {1: 50, 2: 33, 3: 50, 4: 50, 5: 50, 6: 50})
                reads_41 = sorted(p.id for p in result.bus if p.instr == 0x02 and p.params[0] == 41)
                self.assertEqual(reads_41, [1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6])

    def test_a_shape_that_cannot_read_back_writes_nothing(self):
        result = ch.run(self, DIAG, ["servo 5 noread=41", "boot", hello(), timing(1, 4, cycles=5), "tick 10"])
        self.assertEqual(result.named("ACK")[0]["result"], 0)
        res = result.named("DIAG_RESULT")[0]
        self.assertEqual(res["n"], 0)
        self.assertEqual(res["missed"], 1)
        self.assertFalse([p for p in result.bus if p.instr in (0x03, 0x83)])


class Variants(unittest.TestCase):
    def test_prod_has_only_the_state_ring(self):
        result = ch.run(self, PROD, ["boot", hello(), timing(1, 1), ch.rx("DIAG_ECHO", {"cmd_id": 2, "data": b"x"}),
                                     ch.rx("DIAG_STATE_RING", {"cmd_id": 3, "from_index": 0, "count": 5}), "tick 30"])
        acks = {a["cmd_id"]: a for a in result.named("ACK")}
        self.assertEqual(acks[1]["result"], code("not_in_variant"))
        self.assertEqual(acks[2]["result"], code("not_in_variant"))
        self.assertEqual(acks[3]["result"], 0)
        self.assertEqual(result.named("DIAG_RESULT"), [])
        self.assertEqual(result.named("DIAG_ECHO_REPLY"), [])
        self.assertFalse([p for p in result.bus if p.instr in (0x03, 0x83)])


class Echo(unittest.TestCase):
    def test_echo_replies_with_the_same_bytes_then_acks(self):
        payload = bytes(range(64))
        result = ch.run(self, DIAG, ["boot", hello(), ch.rx("DIAG_ECHO", {"cmd_id": 41, "data": payload}),
                                     ch.rx("DIAG_ECHO", {"cmd_id": 42, "data": b""})])
        replies = result.named("DIAG_ECHO_REPLY")
        self.assertEqual([(r["cmd_id"], r["data"]) for r in replies], [(41, payload), (42, b"")])
        names = [n for n in result.names() if n in ("DIAG_ECHO_REPLY", "ACK")]
        self.assertEqual(names, ["DIAG_ECHO_REPLY", "ACK", "DIAG_ECHO_REPLY", "ACK"])


class BusTiming(unittest.TestCase):
    def test_parameters_are_checked_and_one_run_at_a_time(self):
        result = ch.run(self, DIAG, [
            "boot", hello(),
            timing(1, 0), timing(2, 6), timing(3, 1, cycles=0), timing(4, 1, period_us=5_000),
            timing(5, 1, period_us=15_000), timing(6, 1, period_us=1_010_000),
            timing(7, 1, cycles=50), timing(8, 2), "tick 60",
        ])
        acks = {a["cmd_id"]: a["result"] for a in result.named("ACK")}
        for cmd in (1, 2, 3, 4, 5, 6):
            self.assertEqual(acks[cmd], code("out_of_window"), cmd)
        self.assertEqual(acks[7], 0)
        self.assertEqual(acks[8], code("busy"))
        self.assertEqual([r["cmd_id"] for r in result.named("DIAG_RESULT")], [7])

    def test_the_statistics_match_the_bus_arithmetic(self):
        # t_turn 30 µs on every servo; SYNC_READ(56,6) of six: request 14 B, six replies of 12 B.
        result = ch.run(self, DIAG, ["turn all 30", "boot", hello(), timing(1, 1, cycles=100), "tick 110"])
        res = result.named("DIAG_RESULT")[0]
        expected = 14 * 10 + 6 * (30 + 12 * 10)
        self.assertEqual(res["n"], 100)
        self.assertLessEqual(abs(res["max_us"] - expected), 10, res)
        self.assertLessEqual(res["p50_us"] - expected, 10)
        self.assertGreaterEqual(res["p50_us"], expected)
        self.assertGreaterEqual(res["p99_us"], res["p50_us"])
        self.assertEqual(sum(res["hist"]), 100)
        self.assertEqual(res["hist"][expected // HIST_BIN_US], 100)
        # the turnaround plus the first byte's own 10 µs (diag.h), in 5 µs steps
        for median in res["t_first_byte_median_us"]:
            self.assertTrue(40 <= median <= 45, res["t_first_byte_median_us"])

    def test_missing_and_corrupt_replies_are_counted(self):
        result = ch.run(self, DIAG, ["absent 4", "corrupt 2", "boot", hello(), timing(1, 1, cycles=10), "tick 20"])
        res = result.named("DIAG_RESULT")[0]
        self.assertEqual(res["n"], 10)
        # The driver's sync_read rule (FW-10, one parser): servo 2's bad checksum ends the transaction
        # there, so 3, 4, 5 and 6 are missing in every cycle (and 2 is the corrupt one)
        self.assertEqual(res["missed"], 40)
        self.assertEqual(res["corrupt"], 10)
        self.assertEqual(res["t_first_byte_median_us"][3], 0xFFFF)
        # a silent servo alone ends nothing: 5 and 6 still answer (a reply belongs to the id it
        # carries), and the transaction ends at the sixth wait, which gets nothing
        result = ch.run(self, DIAG, ["absent 4", "boot", hello(), timing(1, 1, cycles=10), "tick 20"])
        res = result.named("DIAG_RESULT")[0]
        self.assertEqual((res["n"], res["missed"], res["corrupt"]), (10, 10, 0))
        self.assertEqual(res["t_first_byte_median_us"][3], 0xFFFF)

    def test_period_and_one_servo_shape(self):
        result = ch.run(self, DIAG, ["boot", hello(), timing(1, 3, cycles=12, period_us=20_000), "tick 30"])
        res = result.named("DIAG_RESULT")[0]
        self.assertEqual(res["n"], 12)
        reads = [p for p in result.bus if p.instr == 0x02 and p.params[0] == 62]
        self.assertEqual([p.id for p in reads], [1, 2, 3, 4, 5, 6] * 2)
        self.assertTrue(all(p.params[1] == 9 for p in reads))
        times = [p.t_us for p in reads]
        steps = {b - a for a, b in zip(times, times[1:])}
        self.assertEqual(steps, {20_000})


class StateRing(unittest.TestCase):
    def test_the_ring_is_read_only_and_answers_what_it_holds(self):
        result = ch.run(self, PROD, [
            "boot", hello(),
            ch.rx("DIAG_STATE_RING", {"cmd_id": 1, "from_index": 0, "count": 10}), "tick",
            "ring 5",
            ch.rx("DIAG_STATE_RING", {"cmd_id": 2, "from_index": 0, "count": 10}), "tick",
            ch.rx("DIAG_STATE_RING", {"cmd_id": 3, "from_index": 3, "count": 10}), "tick",
            "ring 1200",
            ch.rx("DIAG_STATE_RING", {"cmd_id": 4, "from_index": 0, "count": 3}), "tick",
        ])
        items = result.named("DIAG_STATE_RING_ITEM")
        by_cmd = {}
        for item in items:
            by_cmd.setdefault(item["cmd_id"], []).append(item["index"])
        self.assertNotIn(1, by_cmd)
        self.assertEqual(by_cmd[2], [0, 1, 2, 3, 4])
        self.assertEqual(by_cmd[3], [3, 4])
        # 1205 snapshots appended, 1000 kept: index 0 is gone, the oldest held is 205
        self.assertEqual(by_cmd[4], [205, 206, 207])
        acks = {a["cmd_id"]: (a["result"], a["detail"]) for a in result.named("ACK")}
        self.assertEqual(acks, {1: (0, 0), 2: (0, 5), 3: (0, 2), 4: (0, 3)})


if __name__ == "__main__":
    unittest.main()
