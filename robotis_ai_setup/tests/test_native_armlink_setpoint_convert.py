# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The SETPOINT a row becomes (spec B, B13 acceptance 7; main spec §8.3, §11 C31–C32; appendix protocol §5.4).

For 10⁵ seeded rows ``(q, v_ff, span_s)`` inside and beyond every joint's limits, the frame ``convert`` builds
has the ticks today's driver writes for ``q`` — its own ``_write_targets`` (``driver_harness``, by AST): the
radian clamp, then ``rad_to_command_tick`` — and passes the board's rules R0–R4 in their Python reference
(``edubotics_boardproto.reference.generator.validate``, held bit for bit to the C kernel by B08's vectors),
every time. A slope the board would refuse never costs the row: it goes out as a rest frame at the clamped
``q``, counted ``sp_slope_dropped``.
"""

from __future__ import annotations

import math
import os
import random
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_boardproto.reference import generator as ref  # noqa: E402
from edubotics_devboard import armlink_rig  # noqa: E402

SEED = 0xB13
CASES = 100_000
POSE = [0.1, 0.95, 1.05, -0.4, 0.1, 0.6]


def _rows(rng):
    """Seeded rows: joints up to 0.6 rad beyond their limits, slopes up to ±7 rad/s (every V_j is below
    4.4), spans from 1 ms to 1 s (the recorder's 1–60 fps), some none, some non-finite."""
    nan, inf = float("nan"), float("inf")
    for i in range(CASES):
        q = [rng.uniform(lo - 0.6, hi + 0.6) for lo, hi in spec.JOINT_LIMITS_RAD]
        pick = i % 10
        if pick == 0:
            yield q, None, 0.0
            continue
        v = [rng.uniform(-7.0, 7.0) if rng.random() < 0.3 else rng.uniform(-0.8, 0.8) for _ in q]
        if pick == 1:
            span = rng.choice((0.0, 0.0049, 0.005, 0.1, 0.1001, 1.0, -0.02))
        elif pick == 2:
            v[rng.randrange(6)] = rng.choice((nan, inf, -inf))
            span = 1 / 30
        elif pick == 3:
            span = rng.choice((nan, inf))
        else:
            span = rng.uniform(0.001, 0.25) if pick < 7 else 1 / rng.choice((10, 15, 25, 30, 50, 60))
        yield q, v, span


class SetpointConvert(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = armlink_rig.DriverRail(POSE)

    def test_every_frame_is_the_drivers_tick_and_passes_r0_to_r4(self):
        rng = random.Random(SEED)
        stats = {}
        outcomes = {}
        for q, v, span in _rows(rng):
            frame = convert.setpoint_frame(q, v, span, stats=stats)
            self.assertEqual(frame.tick, self.driver.write_ticks(q), (q, v, span))
            verdict = ref.validate(frame.tick, frame.v_ff, frame.span_us, ref.SETPOINT)
            self.assertEqual(verdict, (ref.OK, 0), (q, v, span, frame))
            outcomes[frame.outcome] = outcomes.get(frame.outcome, 0) + 1
            if frame.outcome == "row":
                self.assertEqual(frame.span_us, convert.to_us(span))
                successor = self.driver.write_ticks([x + d * span for x, d in zip(q, v)])
                at_span = [ref.row_goal(t, d, frame.span_us, frame.span_us) for t, d in zip(frame.tick, frame.v_ff)]
                self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(at_span, successor)), (frame, successor))
            else:
                self.assertEqual((frame.v_ff, frame.span_us), ([0] * 6, 0))
        self.assertEqual(sum(outcomes.values()), CASES)
        self.assertEqual(stats.get("sp_slope_dropped", 0), outcomes.get("slope_dropped", 0))
        self.assertGreater(outcomes.get("row", 0), CASES // 10)
        self.assertGreater(outcomes.get("slope_dropped", 0), CASES // 10)
        self.assertGreater(outcomes.get("rest", 0), CASES // 20)

    def assert_rest_counted(self, q, v, span, label):
        stats = {}
        frame = convert.setpoint_frame(q, v, span, stats=stats)
        self.assertEqual(frame.outcome, "slope_dropped", label)
        self.assertEqual(frame.tick, self.driver.write_ticks(q), label)
        self.assertEqual((frame.v_ff, frame.span_us), ([0] * 6, 0), label)
        self.assertEqual(stats, {"sp_slope_dropped": 1}, label)
        return frame

    def test_a_slope_the_board_would_refuse_is_a_rest_frame(self):
        slow = [0.1] * 6
        self.assert_rest_counted(POSE, slow, 0.2, "a 5 fps row (R2)")
        fast = list(slow)
        fast[0] = spec.SETPOINT_V_TICKS_S[0] * spec.RAD_PER_TICK * 1.2
        self.assert_rest_counted(POSE, fast, 1 / 30, "a slope beyond V_j (R1)")
        self.assert_rest_counted(POSE, [0.1, float("nan"), 0.1, 0.1, 0.1, 0.1], 1 / 30, "a non-finite v_ff")
        # joint 3, 3 ticks from the band's edge (tick 3967), moving outward: with the grace the board extrapolates
        # it past W_j (R4)
        near_edge = list(POSE)
        near_edge[2] = convert.tick_to_rad(spec.SETPOINT_WINDOWS[2][1] - 3, 1)
        frame = self.assert_rest_counted(near_edge, [0, 0, 0.3, 0, 0, 0], 1 / 30, "3 ticks from the band edge")
        self.assertEqual(frame.tick[2], spec.SETPOINT_WINDOWS[2][1] - 3)
        moving_in = convert.setpoint_frame(near_edge, [0, 0, -0.3, 0, 0, 0], 1 / 30)
        self.assertEqual(moving_in.outcome, "row", "moving away from the edge keeps its slope")

    def test_beyond_the_band_inside_the_limits_is_clamped_never_refused(self):
        q = list(POSE)
        q[1] = 3.0                          # tick 4004: beyond W_j's 3967, inside JOINT_LIMITS_RAD
        frame = convert.setpoint_frame(q)
        self.assertEqual(frame.tick[1], 3967)
        self.assertEqual(frame.outcome, "rest")
        self.assertEqual(ref.validate(frame.tick, frame.v_ff, frame.span_us, ref.SETPOINT), (ref.OK, 0))
        beyond = list(POSE)
        beyond[3] = -2.5                    # beyond the limit: the arm goes to the limit, as today
        self.assertEqual(convert.setpoint_frame(beyond).tick[3], self.driver.write_ticks(beyond)[3])

    def test_a_row_without_a_slope_is_a_rest_frame_not_counted(self):
        stats = {}
        for v, span in ((None, 0.0), (None, 1 / 30), ([0.1] * 6, 0.0)):
            frame = convert.setpoint_frame(POSE, v, span, stats=stats)
            self.assertEqual((frame.outcome, frame.v_ff, frame.span_us), ("rest", [0] * 6, 0))
        self.assertEqual(stats, {})

    def test_a_q_that_is_not_six_finite_numbers_sends_nothing(self):
        stats = {}
        for q in ([0.1] * 5, [0.1] * 7, [0.1, float("nan"), 0, 0, 0, 0], [float("inf")] * 6, None, ["a"] * 6):
            with self.subTest(q=q):
                self.assertIsNone(convert.setpoint_frame(q, [0.0] * 6, 1 / 30, stats=stats))
        self.assertEqual(stats, {"sp_invalid": 6})

    def test_a_row_carries_the_slope_to_its_clamped_successor(self):
        v = [0.2, -0.3, 0.25, 0.1, -0.15, 0.3]
        frame = convert.setpoint_frame(POSE, v, 1 / 30)
        self.assertEqual(frame.outcome, "row")
        self.assertEqual(frame.span_us, 33_333)
        successor = self.driver.write_ticks([q + d / 30 for q, d in zip(POSE, v)])
        for j in range(6):
            self.assertEqual(frame.v_ff[j], convert.div_round_half_away(
                (successor[j] - frame.tick[j]) * 1_000_000, 33_333))

    def test_a_row_at_the_band_edge_moving_outward_holds_there(self):
        # The successor beyond the band is clamped into it like the row, so the slope is 0 and legal; taken
        # from the unclamped successor the slope would leave the band and the board's R4 would drop it.
        q = list(POSE)
        q[1] = convert.tick_to_rad(3969, convert.JOINT_SIGNS[1])
        v = [0.0, 0.5, 0.0, 0.0, 0.0, 0.0]
        frame = convert.setpoint_frame(q, v, 0.02)
        self.assertEqual((frame.tick[1], frame.v_ff, frame.outcome), (3967, [0] * 6, "row"))
        self.assertEqual(ref.validate(frame.tick, frame.v_ff, frame.span_us, ref.SETPOINT), (ref.OK, 0))

    def test_teleop_rows_have_no_span(self):
        frame = convert.setpoint_frame(POSE, [0.1] * 6, 0.0, mode="teleop")
        self.assertEqual((frame.outcome, frame.span_us), ("row", 0))
        self.assertEqual(ref.validate(frame.tick, frame.v_ff, 0, ref.TELEOP), (ref.OK, 0))
        stats = {}
        dropped = convert.setpoint_frame(POSE, [0.1] * 6, 1 / 30, mode="teleop", stats=stats)
        self.assertEqual((dropped.outcome, stats), ("slope_dropped", {"sp_slope_dropped": 1}))
        huge = convert.setpoint_frame(POSE, [1e308] * 6, 0.0, mode="teleop", stats=stats)
        self.assertEqual((huge.outcome, huge.v_ff, stats["sp_slope_dropped"]), ("slope_dropped", [0] * 6, 2))

    def test_the_rule_check_is_the_boards(self):
        rng = random.Random(SEED + 1)
        for _ in range(20_000):
            tick = [rng.randint(lo - 40, hi + 40) for lo, hi in spec.SETPOINT_WINDOWS]
            v = [rng.randint(-3200, 3200) if rng.random() < 0.3 else rng.randint(-300, 300) for _ in tick]
            span = rng.choice((0, 0, rng.randint(0, 120_000), 4_999, 5_000, 100_000, 100_001))
            for mode, ref_mode in (("setpoint", ref.SETPOINT), ("teleop", ref.TELEOP)):
                verdict, _mask = ref.validate(tick, v, span, ref_mode)
                ours = convert.slope_refusal(tick, v, span, mode)
                self.assertEqual(ours, None if verdict == ref.OK else verdict, (tick, v, span, mode))


class Rounding(unittest.TestCase):
    def test_div_round_half_away_is_the_boards(self):
        for a in range(-50, 51):
            for b in (1, 2, 3, 7, 10):
                self.assertEqual(convert.div_round_half_away(a, b), ref.div_rha(a, b))
        self.assertTrue(math.isclose(convert.tick_to_rad(convert.rad_to_tick(0.5, 1), 1), 0.5,
                                     abs_tol=spec.RAD_PER_TICK))


if __name__ == "__main__":
    unittest.main()
