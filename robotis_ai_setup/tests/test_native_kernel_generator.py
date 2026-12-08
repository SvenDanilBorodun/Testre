# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""SETPOINT's acceptance R0–R4 and the target generator (spec B, B08 acceptance 16; owner MD1/MD2).

On the soft board (the kernel through ctypes, the injected clock) and through the vector runner
(``kernel_vectors``, sanitised): the written goal of a SETPOINT row is exactly
``div_round_half_away(q·10⁶ + v_ff·min(max(age, 0), span_us), 10⁶)`` clamped into ``W_j`` and frozen
after ``span``, every exact half included; a rest frame and a TELEOP frame write ``q``; ``age`` counts
from the link task's µs stamp and an older frame never replaces a newer one; every vector of the
``setpoint_validate`` family gets its verdict on the board, a refused frame is dropped, counted and
reported with the previous frame kept; the fuzz finds no target or goal outside ``W_j``; and MODE entry
writes exactly the held goal until the first frame, with and without the tracker.
"""

from __future__ import annotations

import json
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import generator as G  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, Rig  # noqa: E402

VECTORS = os.path.join(_REPO, "native", "protocol", "vectors", "executor")
W = spec.SETPOINT_WINDOWS
TICK = S.TICK_US


def load(family):
    with open(os.path.join(VECTORS, f"{family}.json"), encoding="utf-8") as fh:
        return json.load(fh)


class Base(unittest.TestCase):
    tracker = False

    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")
        self.rigs = []

    def tearDown(self):
        for r in self.rigs:
            rc, out, err = r.replay()
            self.assertEqual(rc, 0, out + err)
            r.close()

    def board(self, mode, tracker=None):
        r = Rig(fs.v1_arm(present=HOME), tracker=self.tracker if tracker is None else tracker)
        self.rigs.append(r)
        r.cycles(2)
        r.session()
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
        return r

    @staticmethod
    def read_offset(r):
        """The µs between a tick's slot and its read completion (the cycle's board_us): constant on the
        simulated bus for an unchanged cycle."""
        st = r.last_state()
        return st["board_us"] % TICK


def expect_row(q, v, span, age):
    return [G.clamp_w(j, G.row_goal(q[j], v[j], span, age)) for j in range(6)]


class RowInterpolation(Base):
    def test_every_cycle_follows_the_formula_and_freezes_after_span(self):
        r = self.board(2)
        q = [2100, 2500, 2400, 2000, 2100, 2700]
        v = [900, -700, 500, -400, 300, 200]
        span = 60_000
        r.cycles(2)
        r.sb.advance_to(r.sb._next_tick - 3_766)  # any µs between ticks: the link task's stamp counts
        arrival = r.now
        since = len(r.states())
        r.setpoint(q, v, span)
        r.cycles(12)
        for st in r.states()[since:]:
            age = st["board_us"] - arrival
            self.assertEqual(list(st["goal"]), expect_row(q, v, span, age), f"age {age}")
        last = r.last_state()
        self.assertEqual(list(last["goal"]), expect_row(q, v, span, span), "frozen after span")

    def test_every_exact_half_rounds_away_from_zero(self):
        # q·10⁶ + v·age lands on x.5 with x even, where half-to-even (np.round, the research's float
        # simulation) would give x: one case per sign of v_ff
        for sign, age, away, even in ((1, 6_750, 2479, 2478), (-1, 6_250, 2453, 2452)):
            with self.subTest(sign=sign):
                r = self.board(2)
                r.cycles(2)
                offset = self.read_offset(r)
                q = list(HOME)
                v = [0, sign * 2000, 0, 0, 0, 0]
                self.assertEqual((HOME[1] * 1_000_000 + v[1] * age) % 1_000_000, 500_000)
                next_read = r.sb._next_tick + offset
                r.sb.advance_to(next_read - age)
                self.assertEqual(r.now, next_read - age, "the frame arrives between two cycles")
                r.setpoint(q, v, 100_000)
                r.cycles(1)
                st = r.last_state()
                self.assertEqual(st["board_us"] - (next_read - age), age, "the cycle read at the planned age")
                self.assertEqual(st["goal"][1], away, "half away from zero")
                self.assertNotEqual(st["goal"][1], even, "never half to even")
                self.assertEqual(st["goal"][1], expect_row(q, v, 100_000, age)[1])

    def test_a_rest_frame_and_a_teleop_frame_write_q(self):
        r = self.board(2)
        q = list(HOME)
        q[0] += 77
        r.setpoint(q)
        r.cycles(3)
        self.assertEqual(list(r.last_state()["goal"]), q)
        t = self.board(1)
        q2 = list(HOME)
        q2[3] -= 55
        t.setpoint(q2, (500, 0, 0, 300, 0, 0), 0)
        t.cycles(2)
        self.assertEqual(list(t.last_state()["goal"]), q2, "a TELEOP frame writes q (tracker off)")


class ArrivalOrder(Base):
    def test_age_counts_from_the_link_stamp_and_the_newest_frame_wins(self):
        r = self.board(2)
        r.cycles(2)
        q1 = [2100, 2500, 2400, 2000, 2100, 2700]
        q2 = [2110, 2510, 2410, 2010, 2110, 2710]
        v = [1000, 1000, 1000, 1000, 1000, 1000]
        r.sb.advance_to(r.sb._next_tick - 7_000)
        t1 = r.now
        r.setpoint(q1, v, 80_000)
        r.sb.advance_to(r.now + 3_000)
        t2 = r.now
        r.setpoint(q2, v, 80_000)  # two frames in one cycle: the later one is used
        since = len(r.states())
        r.cycles(3)
        slot = r.states()[since]["board_us"] // TICK * TICK  # the tick that took the frames
        for st in r.states()[since:]:
            self.assertEqual(list(st["goal"]), expect_row(q2, v, 80_000, st["board_us"] - t2))
            self.assertNotEqual(list(st["goal"]), expect_row(q2, v, 80_000, st["board_us"] - slot),
                                "age is not counted from the cycle that took the frame")
        # the generator's own rule: an earlier stamp never replaces a later one (vector sequences)
        ops = load("generator")["sequences"]
        older = [i for i, op in enumerate(ops) if op[0] == 1 and op[1] < max(
            (o[1] for o in ops[:i] if o[0] == 1 and o[-1] == 255), default=-1)]
        self.assertTrue(older, "the generator family holds an older frame offered after a newer one")


class ValidateFields(Base):
    def test_every_family_vector_on_the_board(self):
        doc = load("setpoint_validate")
        rows = [row for row in doc["cases"] if row[0] in (1, 2)]
        self.assertGreaterEqual(len(rows), 48 + 10)
        boards = {1: self.board(1), 2: self.board(2)}
        base = {1: list(HOME), 2: list(HOME)}
        refused_sent = {1: 0, 2: 0}
        for row in rows:
            mode, q, v, span, rule, mask = row[0], row[1:7], row[7:13], row[13], row[14], row[15]
            r = boards[mode]
            r.setpoint(base[mode])  # the previous frame
            r.cycles(2)
            before = list(r.last_state()["goal"])
            events = len(r.events("setpoint_refused"))
            r.setpoint(q, v, span)
            r.cycles(1)
            if rule == 255:
                if mode == 1 or span == 0:
                    self.assertEqual(list(r.last_state()["goal"]), list(q))
                continue
            refused_sent[mode] += 1
            self.assertEqual(list(r.last_state()["goal"]), before, f"refused {row}: the previous frame is kept")
            # wait out the event's rate limit, the stream kept alive by the previous frame
            for _ in range(11):
                r.setpoint(base[mode])
                r.run_us(100_000)
            new = r.events("setpoint_refused")[events:]
            self.assertTrue(new, f"no setpoint_refused for {row}")
            self.assertEqual(new[-1]["data"][0], rule, f"{row}")
            self.assertEqual(new[-1]["joint_mask"], mask, f"{row}")
        for mode, r in boards.items():
            total = sum(e["data"][1] for e in r.events("setpoint_refused"))
            self.assertEqual(total, refused_sent[mode], "every refused frame is counted")
            self.assertEqual(r.latch, 0)

    def test_fuzz_finds_no_target_or_goal_outside_the_window(self):
        binary = hostbuild.build_kernel_vectors(tracker=False)
        out = hostbuild.run(binary, "setpoint_validate", os.path.join(VECTORS, "setpoint_validate.json"))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        doc = load("setpoint_validate")
        self.assertEqual(doc["fuzz"][0][1], 200_000)
        self.assertEqual(doc["fuzz"][0][3], 0, "P1: no accepted target leaves W_j at any age")
        check = load("generator")["closed_loop_check"]
        for tracker in (False, True):
            with self.subTest(tracker=tracker):
                b = hostbuild.build_kernel_vectors(tracker=tracker)
                res = hostbuild.run(b, "closed_loop", str(check["seed"]), str(check["sequences"]), str(check["frames"]))
                self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
                self.assertIn("violations=0", res.stdout)
                self.assertIn(f"sequences={check['sequences']}", res.stdout)


class ModeEntryNoMotion(Base):
    def test_entry_writes_exactly_the_held_goal_until_the_first_frame(self):
        for tracker in (False, True):
            for mode in (1, 2):
                with self.subTest(tracker=tracker, mode=mode):
                    r = Rig(fs.v1_arm(present=HOME), tracker=tracker)
                    self.rigs.append(r)
                    r.cycles(2)
                    r.session()
                    self.assertEqual(r.do("ENERGISE"), "ok")
                    end = list(HOME)
                    end[0] += 150
                    end[4] -= 90
                    self.assertEqual(r.traj([(0, list(HOME)), (300_000, end)]), "ok")
                    r.run_us(500_000)
                    held = list(r.last_state()["goal"])
                    self.assertEqual(held, end)
                    mark = r.mark()
                    self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                    r.cycles(20 if mode == 2 else 5)
                    writes = r.goal_writes(mark)
                    self.assertTrue(writes)
                    self.assertTrue(all(g == held[sid - 1] for _t, sid, g in writes), "exactly the held goal")


class GeneratorFamily(Base):
    def test_the_c_core_equals_the_reference(self):
        for flags in ((), ("-funsigned-char",)):
            with self.subTest(flags=flags):
                b = hostbuild.build_kernel_vectors(tracker=False, extra_flags=flags)
                out = hostbuild.run(b, "generator", os.path.join(VECTORS, "generator.json"))
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                doc = load("generator")
                self.assertIn(f"family=generator cases={doc['count']} mismatches=0 hash={doc['hash']}", out.stdout)


if __name__ == "__main__":
    unittest.main()
