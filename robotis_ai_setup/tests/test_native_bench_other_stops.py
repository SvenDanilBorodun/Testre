# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""``native/bench/lib/other_stops.py``: what another collision stop would have done with the same records. Its counting is the board's (held against the reference of
the board's detector), a push and a weight are reckoned by hand from the geometry, and each of the other stops is shown where it is better and where it is worse."""

from __future__ import annotations

import math
import os
import random
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from test_native_collision_bench import TRUE, synthetic_rows  # noqa: E402 - first: the packages on the path

import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec, convert  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402
from lib import other_stops as O, payload  # noqa: E402

M = model.COMPILED
GRAMS = 200


def with_theta(m, theta):
    return model.Model(m.a, m.b, m.c, m.d, tuple(theta), m.omega0_steps, m.hang)


NEWTON = GRAMS / 1000.0 * O.gravity.GRAVITY_M_S2
ROOM = [100.0] * model.N
ALLOWED = [r + w for r, w in zip(ROOM, payload.load(GRAMS, M.a))]
POSES = [q for block in b6.BLOCKS for q in block]
TODAYS = with_theta(M, ALLOWED)
NOTHING = ([0.0] * model.N, 0x3F)


def at(q, k=0, **more):
    ticks = convert.waypoint_ticks(q)
    row = {"t_us": 10_000 * k, "missed": 0, "torque_mask": 0x3F, "latch": 0}
    for j in range(6):
        row.update({f"pos{j + 1}": ticks[j], f"vel{j + 1}": 0, f"load{j + 1}": 0, f"status{j + 1}": 0})
    return dict(row, **more)


def pushed(newton, row):
    """The residuals that a force at the claw (x, y, z) leaves."""
    ways = O.pulls(row)[1]
    return [M.a[j] * spec.JOINT_SIGNS[j] * sum(w * f for w, f in zip(ways[j], newton)) for j in range(model.N)]


def ramp(newton_a_second, q=b6.HOME, seconds=4.0):
    """A push straight up that grows."""
    out = []
    for k in range(int(100 * seconds)):
        row = at(q, k)
        out.append((row, pushed((0.0, 0.0, newton_a_second * k / 100), row), 0x3F))
    return out


class Counting(unittest.TestCase):
    def test_it_counts_as_the_board_does(self):
        """Today's rule in here and the reference of the board's detector: the same trips, over noise, readings that got lost, overloads and moving joints."""
        for seed in range(6):
            rows = synthetic_rows(3000, noise=60.0, seed=seed, outliers=60, at=900, overloaded=2)
            pushed_again = synthetic_rows(1200, noise=60.0, seed=seed + 50, outliers=1200)
            lost = random.Random(seed)
            for row in pushed_again:                                    # joint 3 is pushed all the time, and its replies get lost: one, four and seven in a row
                row["missed"] = 1 << 2 if lost.random() < 0.12 else 0
            for at_, n in ((200, 4), (400, 7), (600, 4), (800, 7)):
                for row in pushed_again[at_:at_ + n]:
                    row["missed"] = 1 << 2
            rows += [dict(row, t_us=row["t_us"] + 30_000_000) for row in pushed_again]
            tight = with_theta(TRUE, (60.0, 60.0, 120.0, 60.0, 60.0))
            board = [k for k, _mask in b6_fit.replay_trips(tight, rows)]
            mine = O.trips(b6_fit.through(tight, rows), O.either_way(tight.theta))
            with self.subTest(seed=seed):
                self.assertGreater(sum(k > 3000 for k in board), 20, "it trips beside lost replies, too")
                self.assertEqual(mine, board)

    def test_the_largest_run(self):
        self.assertEqual(O.largest_run([5.0] * 14 + [None] * model.STALE + [5.0]), 5.0, "a lost reply holds the count")
        self.assertEqual(O.largest_run([5.0] * 14 + [None] * (model.STALE + 1) + [5.0] * 14), 0.0, "more of them begin it anew")
        self.assertEqual(O.largest_run([1.0] * 20 + [7.0] * 15 + [9.0] * 14), 7.0)


class AForceAtTheClaw(unittest.TestCase):
    def test_a_weight_pulls_as_a_force_downwards(self):
        """Two ways to the same number: the geometry's torques, and how the claw's tip moves with each joint."""
        for q in (b6.HOME, *POSES[::7]):
            row = at(q)
            per_kg = O.pulls(row)[0]
            for by_weight, by_force in zip([M.a[j] * spec.JOINT_SIGNS[j] * per_kg[j] * GRAMS / 1000.0 for j in range(model.N)], pushed((0.0, 0.0, -NEWTON), row)):
                self.assertAlmostEqual(by_weight, by_force, delta=0.2)

    def test_it_is_found_again(self):
        """Everywhere it explains what the joints read. The force itself comes out whole only where the arm is bent, as at HOME: along a stretched arm no joint feels it."""
        r = random.Random(3)
        for q in (b6.HOME, *POSES[::5]):
            row, f = at(q), [r.uniform(-5, 5) for _ in range(3)]
            found = O.force(M, [3.0] * 5, row, pushed(f, row))
            for read, explained in zip(pushed(f, row), pushed(found, row)):
                self.assertAlmostEqual(read, explained, delta=2.0 + 0.02 * max(map(abs, pushed(f, row))))
            if q is b6.HOME:
                self.assertLess(math.dist(found, f), 0.25)

    def test_a_joint_that_is_noisy_counts_less(self):
        """Joint 4 reads 60 units of nothing: a fit that knows it to be noisy says less of a force."""
        row, push = at(b6.HOME), (0.0, 0.0, 3.0)
        reads = [r + wrong for r, wrong in zip(pushed(push, row), (0.0, 0.0, 0.0, 60.0, 0.0))]
        trusting, knowing = (math.dist(O.force(M, noise, row, reads), push) for noise in ([3.0] * 5, [3.0, 3.0, 3.0, 60.0, 3.0]))
        self.assertLess(knowing, 0.4 * trusting)
        self.assertLess(knowing, 0.6, "the others say what the push is")


class TheThreeOthers(unittest.TestCase):
    def rules(self):
        return {O.TODAY: O.either_way(ALLOWED), O.EMPTY: O.either_way(ROOM), O.DOWN: O.only_downwards(M, ROOM, GRAMS)}

    def first_newton(self, rule, sign, q=b6.HOME):
        row = at(q)
        return next((n / 20 for n in range(1, 1000) if any(rule(row, pushed((0.0, 0.0, sign * n / 20), row)))), math.inf)

    def test_a_hand_under_the_claw_and_one_on_it(self):
        found = {name: (self.first_newton(rule, 1), self.first_newton(rule, -1)) for name, rule in self.rules().items()}
        self.assertEqual(found, {O.TODAY: (3.2, 3.2), O.EMPTY: (1.25, 1.25), O.DOWN: (1.25, 3.2)})

    def test_what_may_be_carried_trips_it_nowhere(self):
        for q in (b6.HOME, *POSES):
            row = at(q)
            for share in (0.25, 1.0):
                reads = pushed((0.0, 0.0, -share * NEWTON), row)
                self.assertFalse(any(self.rules()[O.DOWN](row, reads)), q)
                self.assertLess(O.beside_the_weight(O.force(M, [3.0] * 5, row, reads), GRAMS), 0.25)
        self.assertTrue(any(any(self.rules()[O.EMPTY](at(q), pushed((0.0, 0.0, -NEWTON), at(q)))) for q in POSES), "an empty claw's allowance does not know the weight")

    def test_in_no_direction_is_it_less_careful_than_todays(self):
        """Wherever today's stop trips on a push straight up or down, the one that allows the weight downwards only does, too."""
        for q in (b6.HOME, *POSES):
            for sign in (1, -1):
                self.assertLessEqual(self.first_newton(self.rules()[O.DOWN], sign, q), self.first_newton(self.rules()[O.TODAY], sign, q), q)

    def test_how_much_earlier(self):
        """A push that grows by 2 N a second: 3.2 N are there after 1.6 s, 1.25 N 1 s earlier."""
        cycles = ramp(2.0)
        board = O.trips(cycles, O.either_way(ALLOWED))[0]
        ms, share = O.earlier(cycles, board, O.only_downwards(M, ROOM, GRAMS), model.N)
        self.assertAlmostEqual(ms, 975, delta=30)
        self.assertAlmostEqual(share, 0.44, delta=0.03, msg="15 cycles after 1.25 of 3.2 N, both: 1.53 of 3.48")
        self.assertEqual(O.earlier(cycles, board, O.either_way(ALLOWED), model.N), [0, 1.0], "the board's own, at the same cycle")
        self.assertIsNone(O.earlier(cycles, board, O.either_way([999.0] * 5), model.N))

    def test_as_one_force_has_its_bar_from_what_nothing_touched(self):
        r = random.Random(5)
        still = [(at(POSES[k // 200 % len(POSES)], k), [r.gauss(0.0, 4.0) for _ in range(model.N)], 0x3F) for k in range(2000)]
        cycles = ramp(2.0)
        board = O.trips(cycles, O.either_way(ALLOWED))[0]
        found = O.compare(TODAYS, ROOM, [4.0] * 5, GRAMS, b6_fit.MAX_MARGIN, {"a": still}, [], {"the presses": {"one": (cycles, board)}})
        self.assertEqual(found[O.AS_ONE]["trips_untouched"], 0)
        self.assertGreater(found["one_force_bar_n"], 0.0)
        self.assertLess(found[O.AS_ONE]["contacts"]["the presses"]["one"][1], found[O.DOWN]["contacts"]["the presses"]["one"][1], "with so little noise the joints together say it first")
        said = "\n".join(O.lines(found))
        self.assertIn("nothing of it is armed", said)
        self.assertRegex(said, r"the weight only downwards: with nothing touched 0 trips; no lift on record; the presses: 1 of 1 no later than the board, 9\d\d ms earlier, at 4\d % of its force")

    def test_a_lift_trips_the_empty_claws_and_not_the_other(self):
        q = b6.LIFT["poses"]["3"][0]
        lift = [(at(q, k), pushed((0.0, 0.0, -NEWTON), at(q)), 0x3F) for k in range(50)]
        found = O.compare(TODAYS, ROOM, [4.0] * 5, GRAMS, b6_fit.MAX_MARGIN, {"a": [(at(q, k), *NOTHING) for k in range(50)]}, [lift], {})
        self.assertEqual({name: found[name]["lifts_that_trip"] for name in (O.TODAY, O.EMPTY, O.DOWN)}, {O.TODAY: 0, O.EMPTY: 1, O.DOWN: 0})


if __name__ == "__main__":
    unittest.main()
