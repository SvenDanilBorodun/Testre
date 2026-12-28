# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6's programs (spec B, B16; appendix proofs B6, X11), on simulated arms. ``b6_fit.py`` recovers known model terms from seeded data, a and d from the
cycles at rest, proposes θ by the owner's rule and fails a θ that a collision-free run of 15 cycles would reach; it takes no number over while the model
weighs twice the arm, and replays its proposal on the board's detector. ``b6_collision.py``: the maps on the bench's sound arms and on a servo that
protects itself; the presses and the half hour of teleoperation on a board whose stop is fitted, on one whose stop is not armed, on one that never
trips. What the bench itself must show, the real servos' terms, the force and the half hour, is the owner's record."""

from __future__ import annotations

import contextlib
import gc
import io
import math
import os
import random
import re
import sys
import tempfile
import types
import unittest
from unittest import mock
from xml.etree import ElementTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from native_bench_arms import SHAPES, ArmCase, S, fs, ticks_per_nm, v1  # noqa: E402 - first: the packages on the path
from native_bench_hat import REPO, ImagePort, SimClock  # noqa: E402
from native_bench_pair import PairCase, SimPair, busy, visiting  # noqa: E402
from native_bench_play import LOW  # noqa: E402
from native_collision_arms import RIGHT_WEIGHTS, OnSomething, checkout, hangs  # noqa: E402
from test_native_bench_hil import about, from_rpy  # noqa: E402
from test_native_collision import FIT  # noqa: E402

import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
import b6_poses  # noqa: E402
import shoulder_load  # noqa: E402
import vr_checks  # noqa: E402
import render  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402
from lib import announce, bench_arm, bench_bus, driver_ast, gravity, hat_arm, hat_bars, hat_link, other_stops, pair, payload, record, records, trips  # noqa: E402

try:
    import numpy
except ImportError:
    numpy = None

FITTED = "BP_TEST_FITTED=1"
FIT_RECORD = "B6-20270115-1"
TRUE = model.Model(a=(340.0, 230.0, -190.0, 310.0, 340.0), b=(9.0, -14.0, 22.0, 6.0, -11.0),
                   c=(3.0, -5.0, 8.0, 1.5, -2.5), d=(-4.0, 18.0, -12.0, 6.5, 2.0), theta=(300.0,) * 5,
                   omega0_steps=(19,) * 5, hang=(0.0, -0.07, 0.08, -0.16, 0.0))      # ω0 = 0.03 rad/s (⌊0.03 / RAD_PER_TICK⌋ = 19)
GATE = model.GATE_STEPS


def synthetic_rows(n, noise=3.0, seed=7, outliers=0, outlier=300.0, at=0, spikes=0, dynamic=0.0, stiction=0.0,
                   overloaded=0):
    """STATE rows of a seeded random walk over the windows, speeds about the gate, loads from TRUE plus noise. On
    joint 3 at rest: ``outliers`` cycles from cycle ``at`` carry a systematic ``outlier`` (a model error θ must
    clear), every ``spikes``-th cycle a lone +400 (a single cycle never trips). ``dynamic``: a moving cycle carries
    that share of a·τ more (motion the gravity model leaves out); ``stiction``: a cycle at rest carries that much more
    in the direction the joint last moved; ``overloaded`` cycles from the start report the overload bit on joint 2
    with its output limited to 160."""
    r = random.Random(seed)
    pos = [2048, 2700, 2600, 2048, 2048, 2635]
    came = [0] * 6
    rows = []
    for k in range(n):
        for j in range(5):
            lo, hi = spec.WINDOWS[j]
            pos[j] = max(lo + 50, min(hi - 50, pos[j] + r.randint(-8, 8)))
        vel = [r.choice((0, 0, r.randint(-30, 30), r.randint(-400, 400))) for _ in range(6)]
        if at <= k < at + outliers or (spikes and k % spikes == spikes - 1):
            vel[2] = 0
        tau = model.gravity_tau(model.joint_angles(pos))
        load = [model.predicted_load(TRUE, j, tau[j], vel[j]) + r.gauss(0.0, noise) for j in range(5)] + [0.0]
        status = [0] * 6
        for j in range(5):
            if abs(vel[j]) > GATE:
                came[j] = 1 if vel[j] > 0 else -1
                load[j] += dynamic * TRUE.a[j] * spec.JOINT_SIGNS[j] * tau[j]
            else:
                load[j] += stiction * came[j]
        if at <= k < at + outliers:
            load[2] = model.predicted_load(TRUE, 2, tau[2], 0) + outlier
        elif spikes and k % spikes == spikes - 1:
            load[2] = model.predicted_load(TRUE, 2, tau[2], 0) + 400.0
        if k < overloaded:
            status[1], load[1] = 0x20, 160.0
        rows.append({"t_us": k * 10_000, "missed": 0, "torque_mask": 0x3F, "pose": 0, "speed": 0, "phase": 1,
                     **{f"goal{j + 1}": pos[j] + (round(TRUE.hang[j] * load[j]) if j < 5 else 0) for j in range(6)},
                     **{f"pos{j + 1}": pos[j] for j in range(6)}, **{f"vel{j + 1}": vel[j] for j in range(6)},
                     **{f"load{j + 1}": round(load[j]) for j in range(6)},
                     **{f"status{j + 1}": status[j] for j in range(6)}})
    return rows


class Fit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = synthetic_rows(6000)

    def test_recovers_known_terms(self):
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03)
        for j in range(5):
            row = got["joints"][str(j + 1)]
            with self.subTest(joint=j + 1):
                if j in (0, 4):
                    self.assertFalse(row["a_fitted"], "joints 1 and 5 carry no torque in the model")
                    self.assertEqual(row["a"], spec.COLLISION_A[j])
                else:
                    self.assertTrue(row["a_fitted"])
                    self.assertAlmostEqual(row["a"], TRUE.a[j], delta=abs(TRUE.a[j]) * 0.02)
                self.assertAlmostEqual(row["b"], TRUE.b[j], delta=1.0)
                self.assertAlmostEqual(row["c"], TRUE.c[j], delta=1.0)
                self.assertAlmostEqual(row["d"], TRUE.d[j], delta=1.0)
                self.assertAlmostEqual(row["rest"]["sigma"], 3.0, delta=0.5, msg="the noise, nothing else")

    def test_how_far_each_servo_gives_way(self):
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03)
        for j in range(5):
            self.assertAlmostEqual(got["joints"][str(j + 1)]["hang"], TRUE.hang[j], delta=0.002)
        self.assertLessEqual(got["joints"]["3"]["hang_miss_ticks"], 0.5, "a goal is a whole tick")
        toward = [dict(row, **{"goal3": 2 * row["pos3"] - row["goal3"]}) for row in self.rows]
        self.assertTrue(any(f.startswith("joint 3: its goal does not lie against what it carries") for f in b6_fit.fit([toward], omega0_rad_s=0.03)["failures"]))
        moving = [dict(row, phase=0) for row in self.rows]
        self.assertTrue(any("goal − reading = None" in f for f in b6_fit.fit([moving], omega0_rad_s=0.03)["failures"]), "in a glide the goal runs ahead: nothing to learn from")

    def test_what_a_stop_that_judges_moving_joints_would_need(self):
        """Not what it does: the number for the question at the bench."""
        quiet = b6_fit.fit([self.rows], omega0_rad_s=0.03)["joints"]["2"]["moving_needs_theta"]
        self.assertEqual(list(quiet), ["0.3", "1", "5"])
        rows = [dict(row) for row in self.rows]
        for k in range(3000, 3040):                                              # 0.4 s at 0.5 rad/s in which the load is 200 beside the model
            v = round(0.5 / spec.RAD_PER_TICK)
            tau = model.gravity_tau(model.joint_angles([rows[k][f"pos{j}"] for j in range(1, 7)]))
            rows[k].update(vel2=v, load2=round(model.predicted_load(TRUE, 1, tau[1], v) + 200.0))
        got = b6_fit.fit([rows], omega0_rad_s=0.03)
        self.assertAlmostEqual(got["joints"]["2"]["moving_needs_theta"]["1"], 1.1 * 200.0, delta=20.0, msg="the noise takes a little")
        self.assertEqual(got["joints"]["2"]["moving_needs_theta"]["0.3"], quiet["0.3"])
        self.assertEqual(got["failures"], [], "it is no failure: today's stop looks away there")

    def test_a_and_d_come_from_the_cycles_at_rest(self):
        # Moving cycles carry 15 % more of a·τ than the model (motion the stop never judges): fitted at rest first, a
        # and d are still the true ones.
        got = b6_fit.fit([synthetic_rows(6000, dynamic=0.15)], omega0_rad_s=0.03)
        for j in (1, 2, 3):
            with self.subTest(joint=j + 1):
                self.assertAlmostEqual(got["joints"][str(j + 1)]["a"], TRUE.a[j], delta=abs(TRUE.a[j]) * 0.02)
                self.assertAlmostEqual(got["joints"][str(j + 1)]["d"], TRUE.d[j], delta=1.0)

    def test_the_omega0_scan_finds_the_friction_edge(self):
        got = b6_fit.fit([self.rows], scan=True)
        self.assertEqual({row["omega0_rad_s"] for row in got["joints"].values()}, {0.03})

    def test_theta_is_k_sigma_or_the_floor(self):
        """The room of an empty arm; with a weight in the claw what that asks of the joint is on top of it."""
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03, grams=0)
        self.assertEqual({row["theta"] for row in got["joints"].values()}, {b6_fit.FLOOR}, "6 × 3 < the floor 100")
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03, floor=5.0, grams=0)
        for row in got["joints"].values():
            self.assertAlmostEqual(row["theta"], round(6.0 * row["rest"]["sigma"], 1), delta=0.11)
        self.assertEqual(got["failures"], [], "6 σ clears the noise's largest run at rest")
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03)
        self.assertEqual((got["payload_g"], got["failures"]), (spec.COLLISION_PAYLOAD_G, []))
        for j, row in enumerate(got["joints"].values()):
            self.assertEqual(row["room"], b6_fit.FLOOR)
            self.assertAlmostEqual(row["theta"], b6_fit.FLOOR + abs(row["a"]) * payload.asks_nm(spec.COLLISION_PAYLOAD_G)[j], delta=0.2)
        self.assertEqual([got["joints"][j]["theta"] for j in "15"], [b6_fit.FLOOR] * 2, "a weight asks nothing of the base and of the wrist's roll")
        self.assertGreater(got["joints"]["2"]["theta"], got["joints"]["4"]["theta"] + 50)

    def test_a_theta_a_run_at_rest_reaches_fails(self):
        got = b6_fit.fit([synthetic_rows(6000, outliers=40)], omega0_rad_s=0.03)
        self.assertTrue(any(f.startswith("joint 3:") and "fitted" in f for f in got["failures"]), got["failures"])

    def test_a_lone_spike_cannot_trip_and_does_not_fail(self):
        # A single cycle beyond θ is no trip (15 in a row are): every 50th cycle +400 on joint 3 at rest passes, which
        # a rule on single residuals (θ ≥ 1.1 × the largest) would fail.
        got = b6_fit.fit([synthetic_rows(6000, spikes=50)], omega0_rad_s=0.03)
        row = got["joints"]["3"]
        self.assertGreater(b6_fit.MAX_MARGIN * row["rest"]["max_abs"], row["room"], "the single-sample rule fails")
        self.assertEqual(got["failures"], [])
        self.assertLess(row["sliding"]["window_min_abs"], row["room"] / 1.1)

    def test_what_an_empty_arm_needs_is_not_covered_by_the_weight(self):
        """150 load units with nothing touched and nothing lifted: θ has room for them, but it is the weight's."""
        got = b6_fit.fit([synthetic_rows(6000, outliers=40, outlier=150.0)], omega0_rad_s=0.03)
        self.assertGreater(got["joints"]["3"]["theta"], 1.1 * 150)
        self.assertTrue(any(f.startswith("joint 3: an empty arm's room") for f in got["failures"]), got["failures"])

    def test_the_force_is_held_under_the_bar_over_the_whole_reach(self):
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03, grams=600)
        said, = [f for f in got["failures"] if "a contact would press" in f]
        self.assertRegex(said, r"^a contact would press with up to \d\d\.\d N before the stop trips, 15 is the most: a smaller weight than 600 g\. With \d50|00 g it is under the bar$")
        grams = int(said.split("With ")[1].split(" g")[0])
        self.assertEqual(b6_fit.force_failures(b6_fit.fit([self.rows], omega0_rad_s=0.03, grams=grams)["joints"], grams), [])
        noisy = b6_fit.fit([synthetic_rows(6000, noise=170.0)], omega0_rad_s=0.03)
        said, = [f for f in noisy["failures"] if "a contact would press" in f]
        self.assertIn("even an arm that lifts nothing would. The readings at rest scatter too much", said)

    def test_the_dead_zone_is_no_hang(self):
        """Four ticks short of the goal whatever it carries: counted as hang they lift the claw where the load is high, and a sound soft arm looks too soft."""
        for dead in (0, 4):
            rows = [dict(row, goal3=row["goal3"] + (int(math.copysign(dead, TRUE.hang[2] * row["load3"])) if row["load3"] else 0)) for row in self.rows]
            row = b6_fit.fit([rows], omega0_rad_s=0.03)["joints"]["3"]
            with self.subTest(dead=dead):
                self.assertAlmostEqual(row["hang"], TRUE.hang[2], delta=0.002)
                self.assertAlmostEqual(row["dead_ticks"], dead, delta=0.3)
                self.assertGreaterEqual(row["hang_miss_ticks"], dead, "the hold leaves it out, so the claw sinks by it, and that counts as a miss")
        same = [dict(row, load3=100, goal3=row["pos3"] + 10) for row in self.rows]
        self.assertIsNone(b6_fit.hangs([same], 3)["hang"], "it always carried the same: nothing tells the two apart")
        fewer = [dict(row, goal3=row["pos3"] + round(TRUE.hang[2] * row["load3"] - math.copysign(4, TRUE.hang[2] * row["load3"]))) for row in self.rows]
        self.assertEqual(b6_fit.hangs([fewer], 3)["dead_ticks"], 0.0, "no dead zone pushes")

    def test_the_most_a_joint_may_hang_is_what_the_tower_guard_counts_on(self):
        """Its 2.6 is by its own links' weights; the readings are by the arm's."""
        geometry = driver_ast.load_geometry()
        poses = [q[:5] for block in b6.BLOCKS for q in block]
        guard, real = ([gravity.holding_torques(geometry, q, 0.0, masses) for q in poses] for masses in (geometry.TOWER_DROOP_LINK_MASSES_V1, gravity.CAD_MASSES))
        for k, most in enumerate(render.HANG_MOST):
            times = sum(g[k] * r[k] for g, r in zip(guard, real)) / sum(r[k] ** 2 for r in real)
            self.assertAlmostEqual(most, hat_bars.SAG_FACTOR * times, delta=0.03, msg=f"joint {k + 2}")

    def test_a_servo_that_does_not_hang_by_what_it_carries(self):
        """The hold after a trip rests on that line: readings far beside it would move the claw."""
        r = random.Random(3)
        beside = [dict(row, goal3=row["goal3"] + r.choice((-38, 38))) for row in self.rows]
        some = [dict(row, goal3=row["pos3"] + (0 if k // 100 % 5 < 3 else 3 * (row["goal3"] - row["pos3"]))) for k, row in enumerate(self.rows)]
        for name, rows in (("38 ticks beside it", beside), ("a soft servo that hangs in two poses of five", some)):
            with self.subTest(name):
                failures = b6_fit.fit([rows], omega0_rad_s=0.03)["failures"]
                self.assertTrue(any(re.match(r"joint 3 does not hang by what it carries: .* the hold after a trip would move the claw by \d\.\d cm", f) for f in failures), failures)
        self.assertAlmostEqual(b6_fit.hang_miss_cm(3, 16), 1.0, delta=0.05)

    def test_the_replay_judges_both_ways(self):
        """The board's own detector over what nothing touched, and over what tripped."""
        proposal = b6_fit.fit([self.rows], omega0_rad_s=0.03)
        pressed = [dict(row, pose=0, speed=0) for row in synthetic_rows(400, outliers=60, at=200, outlier=900.0)]
        got = b6_fit.replay(dict(proposal, failures=[]), {"B6-1": self.rows}, {"B6-2": (["tip:1"], pressed)})
        self.assertEqual((got["failures"], got["replay"]), ([], {"collision_free": {"B6-1": 0}, "contact": {"B6-2 tip:1": True}}))
        got = b6_fit.replay(dict(proposal, failures=[]), {"B6-3": pressed}, {"B6-2": (["tip:1"], [dict(row, pose=0, speed=0) for row in self.rows[:400]])})
        self.assertEqual(len(got["failures"]), 2)
        self.assertRegex(got["failures"][0], r"^B6-3: the proposed model trips \d+ time\(s\) with nothing touched")
        self.assertEqual(got["failures"][1], "B6-2: the proposed model does not trip on tip:1, where the board tripped")

    def test_the_two_sides_apart(self):
        for outlier, side in ((300.0, "upper"), (-300.0, "lower")):
            with self.subTest(side=side):
                got = b6_fit.fit([synthetic_rows(6000, outliers=40, outlier=outlier)], omega0_rad_s=0.03)
                window = got["joints"]["3"]["sliding"]
                self.assertAlmostEqual(window[side], outlier, delta=15.0)
                self.assertLess(abs(window["lower" if side == "upper" else "upper"]), 30.0)

    def test_the_rest_residual_by_approach(self):
        got = b6_fit.fit([synthetic_rows(6000, stiction=15.0)], omega0_rad_s=0.03)
        by = got["joints"]["2"]["rest_by_approach"]
        self.assertAlmostEqual(by["+"]["mean"], 15.0, delta=3.0)
        self.assertAlmostEqual(by["-"]["mean"], -15.0, delta=3.0)

    def test_the_held_out_cycles_are_judged_on_their_own(self):
        # The run at rest lies in a held-out block (cycles 2000–2499): the fit never saw it, its check fails it.
        self.assertTrue(b6_fit.held_out(2100) and not b6_fit.held_out(1999))
        got = b6_fit.fit([synthetic_rows(6000, outliers=40, at=2100)], omega0_rad_s=0.03)
        self.assertTrue(any("held-out" in f for f in got["failures"]), got["failures"])
        self.assertFalse(any("fitted" in f for f in got["failures"]), got["failures"])
        self.assertGreater(got["joints"]["3"]["held_out"]["rest"]["n"], 500)

    def test_cycles_with_a_status_bit_are_left_out(self):
        got = b6_fit.fit([synthetic_rows(8000, overloaded=600)], omega0_rad_s=0.03)
        self.assertEqual(got["left_out_cycles"], 600)
        self.assertAlmostEqual(got["joints"]["2"]["a"], TRUE.a[1], delta=abs(TRUE.a[1]) * 0.02)

    def test_too_few_cycles_are_refused(self):
        with self.assertRaises(ValueError):
            b6_fit.fit([self.rows[:1500]])

    def test_the_arm_spec_block(self):
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03)
        names = {}
        exec(b6_fit.arm_spec_block(got, ["B6-20270115-1", "B6-20270115-2"]), {}, names)  # noqa: S102
        self.assertEqual(names["COLLISION_FIT_RECORD"], "B6-20270115-1,B6-20270115-2")
        for key in ("COLLISION_A", "COLLISION_B", "COLLISION_C", "COLLISION_D", "COLLISION_THETA",
                    "COLLISION_OMEGA0_RAD_S", "HANG_TICKS_PER_LOAD"):
            self.assertEqual(len(names[key]), 5)
            self.assertTrue(all(isinstance(v, float) and math.isfinite(v) for v in names[key]))


class Weight(unittest.TestCase):
    """What the claw may carry, by hand: the longest lever times the weight, and what the servos hold."""

    def test_what_a_weight_asks(self):
        self.assertEqual(payload.asks_nm(0), (0.0,) * 5)
        a, b = payload.asks_nm(100), payload.asks_nm(200)
        for k in (1, 2, 3):
            self.assertAlmostEqual(b[k], 2 * a[k], delta=0.02 * b[k], msg="200 g are held everywhere: twice the weight, twice the torque")
        self.assertAlmostEqual(b[1], 0.2 * 9.81 * 0.561, delta=0.03, msg="the claw at the end of the reach")
        self.assertEqual((payload.held_to_cm(200), payload.held_to_cm(300)), (None, 44))
        self.assertLess(payload.asks_nm(300)[1], 1.5 * b[1], "where the shoulder gives way first nothing has to be allowed for")

    def test_what_it_costs(self):
        for grams, home, most in ((0, 1.2, 3.3), (100, 2.2, 6.9), (200, 3.2, 10.6), (300, 4.2, 13.1), (400, 5.1, 15.2)):
            theta = [100.0 + w for w in payload.load(grams, spec.COLLISION_A)]
            with self.subTest(grams=grams):
                for got, right in zip(payload.force_n(theta, spec.COLLISION_A), (home, most)):
                    self.assertAlmostEqual(got, right, delta=0.1)
        # at HOME by hand: joint 3 is the first, 40.3 cm from the claw
        self.assertAlmostEqual(payload.force_n([100.0] * 5, spec.COLLISION_A)[0], 100 / 204 / 0.403, delta=0.02)

    def test_a_finer_grid_says_the_same(self):
        coarse = [payload.asks_nm(g) for g in (200, 300)]
        for cached in (payload.reach, payload.asks_nm, payload.held_to_cm):
            cached.cache_clear()
        try:
            with mock.patch.object(payload, "STEPS", 31):
                for grams, before in zip((200, 300), coarse):
                    for k in (1, 2, 3):
                        self.assertAlmostEqual(payload.asks_nm(grams)[k], before[k], delta=0.02 * before[k])
        finally:
            for cached in (payload.reach, payload.asks_nm, payload.held_to_cm):
                cached.cache_clear()

    def test_the_lifts_ask_the_most_the_bench_allows(self):
        self.assertEqual(b6.LIFT["grams"], spec.COLLISION_PAYLOAD_G, "python native/bench/b6_poses.py writes b6_lift.json anew")
        self.assertEqual(len(b6.LIFT_CASES), 12)
        most = payload.asks_nm(b6.LIFT["grams"])
        for case in b6.LIFT_CASES:
            joint = int(case[0])
            path = b6.lift_way(case)
            asked = abs(payload.pose(path[1][0])[0][joint - 2]) * b6.LIFT["grams"] / 1000
            with self.subTest(case=case):
                self.assertGreater(asked, (0.7 if joint == 2 else 0.99) * most[joint - 1])
                self.assertEqual(path, b6_poses.lift_path(path[1][0]), "what the generator looked at is what moves")
                for t in (k * path[-1][1] / 60 for k in range(61)):
                    self.assertGreaterEqual(announce.fingertip(b6.at(path, t))[2], b6_poses.LIFT_TIP_M - 1e-6, "the bag stays off the table")


class BoardResiduals(unittest.TestCase):
    def test_the_residuals_are_what_the_board_judges(self):
        # Joint 4's reply missed: the board still judges joints 1, 2, 3 and 5 (joint 4's position one cycle old) and pauses joint 4.
        f = {"pos": [2048, 2465, 2465, 2048, 2048, 2635], "vel": [0] * 6, "load": [0, 190, -451, -140, 0, 0], "status": [0] * 6, "torque_mask": 0x3F, "missed_mask": 0}
        seen = b6.residuals([f, f, dict(f, missed_mask=0x08)])
        self.assertEqual([r is None for r in seen[2][1]], [False, False, False, True, False])
        self.assertAlmostEqual(seen[2][1][1], seen[1][1][1], delta=1e-9)


class Poses(unittest.TestCase):
    """``b6_poses.json``, which nobody writes by hand."""

    def setUp(self):
        if numpy is None:
            self.fail("numpy is missing: the poses are not checked") if os.environ.get("GITHUB_ACTIONS") else self.skipTest("numpy is not installed here")

    def test_the_file_is_the_generators(self):
        self.assertEqual(b6_poses.make(blocks=1), b6.BLOCKS[:1], "python native/bench/b6_poses.py writes it anew")
        with open(b6_poses.FILE, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), b6_poses.text(b6.BLOCKS))
        self.assertEqual([len(block) for block in b6.BLOCKS], [b6_poses.POSES_A_BLOCK] * b6_poses.BLOCKS)
        with open(b6_poses.LIFT_FILE, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), b6_poses.lift_text(b6_poses.make_lifts()))

    def test_every_glide_is_clear_and_within_the_load(self):
        """Every one of them, looked at anew; the load with the weights the bench calculates with."""
        geometry, arm, home = driver_ast.load_geometry(), b6_poses.self_collision_model(), list(hat_arm.HOME)
        for k, block in enumerate(b6.BLOCKS):
            for q in block:
                self.assertLessEqual(b6_poses.load_fraction(geometry, q), b6_poses.POSE_FRACTION)
            for a, b in zip([home, *block], [*block, home]):
                with self.subTest(block=k + 1, to=b):
                    self.assertGreaterEqual(geometry.swept_lowest_z(a[:5], b[:5], geometry.V1), b6_poses.FLOOR_CLEARANCE_M)
                    self.assertGreater(arm.swept_self_clearance(a[:5], b[:5]), 0.0)
                    n = max(1, math.ceil(max(abs(y - x) for x, y in zip(a[:5], b[:5])) / 0.05))
                    for i in range(n + 1):
                        taus = gravity.holding_torques(geometry, [x + (y - x) * i / n for x, y in zip(a[:5], b[:5])], masses=gravity.CAD_MASSES_HIGH)
                        for joint, tau, stall in zip((2, 3, 4), taus, (50.0, 50.0, 30.0)):
                            self.assertLessEqual(abs(tau) / (stall * 0.0980665) * 1000, 1.001 * 0.4 * spec.MAX_TORQUE_EXPECTED[joint - 1])

    def test_an_arm_that_is_a_third_heavier_still_does_them_all(self):
        """The maps are of no use when only the lightest arms may run them; and one that is too heavy for its shoulder is not sent there."""
        cases = [shoulder_load.asked(b6.moves_of(case)[1]) for case in b6.CASES]
        sound = shoulder_load.Shoulder(1.0, 60.0, shoulder_load.current_line(), "SHOULDER-1")
        self.assertIsNone(shoulder_load.refusal(sound._replace(times=1.33), cases))
        self.assertIsNotNone(shoulder_load.refusal(sound._replace(times=2.0), cases))
        self.assertLess(b6_poses.LOAD_FRACTION, spec.OVERLOAD_TORQUE / 100)

    def test_each_rule_refuses_alone(self):
        geometry, arm, home = driver_ast.load_geometry(), b6_poses.self_collision_model(), list(hat_arm.HOME)
        through_itself = ((-0.010451, 1.662447, 2.421908, -1.675898, -1.007847), (-0.620821, 0.257867, 0.917351, -1.696601, 1.323489))
        self.assertLess(arm.swept_self_clearance(*map(list, through_itself)), -0.003, "3.1 mm deep")
        self.assertGreaterEqual(geometry.swept_lowest_z(*map(list, through_itself), geometry.V1), b6_poses.FLOOR_CLEARANCE_M)
        self.assertFalse(b6_poses.glide_ok(*through_itself, geometry, arm))
        self.assertFalse(b6_poses.glide_ok(home, [0.0, 2.3, 1.2, 0.0, 0.0, 0.9], geometry, arm), "through the table")
        with mock.patch.object(b6_poses, "LOAD_FRACTION", 0.05):
            self.assertFalse(b6_poses.glide_ok(home, b6.BLOCKS[0][0], geometry, arm))


class B6Case(ArmCase):
    """The program on a bench image; ``fitted``: whose collision stop knows the arm the simulator has (``fs.v1_arm`` weighs what today's model expects)."""

    def of(self, run, **more):
        parsed = b6.parse_args([run, "--port", "soft", "--bench", "--arm-serial", "V1-TEST", "--records-dir", more.pop("records_dir", None) or self.tmp()])
        vars(parsed).update(more)
        return parsed

    def play(self, run, bus, *, hand=lambda _text, _bus: None, answer=lambda _prompt, _bus: "", fitted=False, core=None, defines=(), **more):
        """(verdict or what stopped it, the record or None). ``hand`` hears what the program says, ``answer`` what it asks."""
        sb = self.board(bus, variant=S.BENCH, core=core, defines=("BP_BENCH_ACCELERATION=50", *((FITTED,) if fitted else ()), *defines))
        args, self.said, self.asked = self.of(run, **more), [], []

        def say(text):
            self.said.append(text)
            hand(text, bus)

        def ask(prompt):
            self.asked.append(prompt)
            word = hat_arm.keyboard.WORD.search(prompt)
            return answer(prompt, bus) or (word.group(1) if word else "")
        self.sb, self.arm = sb, hat_arm.HatArm(lambda: ImagePort(sb, "b1-bench-50"), clock=SimClock(sb), say=say)
        patched = mock.patch.object(spec, "COLLISION_FIT_RECORD", FIT_RECORD if fitted else spec.COLLISION_FIT_RECORD)
        with patched, self.arm as arm:
            try:
                verdict = b6.run(arm, args, "2026-12-25T00:00:00Z", ask=ask)
            except hat_arm.BenchStop as stop:
                verdict = str(stop)
        docs = [d for d in records.load(args.records_dir) if d["gate"] != trips.GATE]
        self.assertEqual(records.damaged(args.records_dir), [])
        self.trips = trips.of(records.load(args.records_dir))
        return verdict, docs[-1] if docs else None

    def torqued(self):
        return [self.sb.bus.torque(sid) for sid in range(1, 7)]


class Maps(B6Case):
    def test_a_block_of_every_sound_arm(self):
        """The bench's seven arms, whose friction, slack and weights the model does not know: recorded whole, nothing judged that is the maps' to find."""
        for shape in SHAPES:
            with self.subTest(shape=shape):
                verdict, doc = self.play("maps", v1(shape), cases=["1.6:1"])
                self.assertEqual((verdict, doc["summary"]["failures"]), ("no_bar", []), "one block is not the maps")
                numbers = doc["summary"]["cases"]["1.6:1"]
                self.assertGreater(numbers["states"], 5000)
                self.assertLessEqual(numbers["speed_read_at_rest_steps"], model.GATE_STEPS)
                self.assertEqual((doc["parameters"]["collision_stop"], doc["parameters"]["true_of"]), ("not armed", records.THE_ARM))
                rows = b6_fit.rows_of(doc, "states-")
                self.assertEqual((len(rows), {r["phase"] for r in rows}), (numbers["states"], {0, 1}))
                self.assertFalse(any(r["flags"] & b6.ARMED for r in rows))
                self.assertFalse(any(r[f"current{j}"] == spec.CURRENT_UNREAD for r in rows for j in range(1, 7)), "in every row, by the bench image")
                self.assertGreater(max(r["current3"] for r in rows), 5)
                self.assertEqual({name["path"] for name in doc["raw_files"]}, {"raw/states-1.6.csv.gz", "raw/health.csv.gz"})
                self.assertEqual(self.torqued(), [0] * 6)

    def test_how_far_a_servo_gives_way_is_in_the_table(self):
        """Ticks below its goal for each per mille it gives: what a hold that neither pushes nor sinks would have to know of every servo."""
        slopes = {}
        for shape, sag in (("plans its goals", 1.0), (LOW, 2.4)):
            _verdict, doc = self.play("maps", v1(shape), cases=["1.6:1"])
            rows = [row for row in b6_fit.rows_of(doc, "states-") if row["phase"] == b6.PHASES["hold"] and not any(row[f"vel{j}"] for j in range(1, 7))]
            for joint in (2, 3, 4):
                pairs = [(row[f"load{joint}"], row[f"goal{joint}"] - row[f"pos{joint}"]) for row in rows]
                slopes[sag, joint] = sum(load * way for load, way in pairs) / sum(load * load for load, _way in pairs)
        for joint in (2, 3, 4):
            self.assertAlmostEqual(slopes[2.4, joint] / slopes[1.0, joint], 2.4, delta=0.25, msg=f"joint {joint}: its friction carries a little")

    def test_a_servo_that_protects_itself_ends_it_and_the_arm_is_not_dropped(self):
        def hand(text, bus):
            if text.startswith("1.6:1 …"):
                bus.force_status_bits(3, 0x20)
        verdict, doc = self.play("maps", fs.v1_arm(present=(2100, 2500, 2400, 2000, 2048, 2300)), hand=hand, cases=["1.6:1", "1.6:2"])
        self.assertIn("It is not moved any more: a hand under the forearm, then the 12 V off", verdict)
        self.assertEqual(doc["verdict_by_script"], "fail")
        self.assertIn("1.6:1: joint 3: its servo protects itself (overload) and gives less than the arm needs, at pose 1", doc["summary"]["failures"][0])
        self.assertIn("1.6:2", doc["summary"]["not_run"], "it goes nowhere any more")
        self.assertGreater(len(b6_fit.rows_of(doc, "states-")), 50, "what was measured is kept")
        self.assertEqual(self.torqued(), [1] * 6, "nobody lets it go but he")
        self.assertIn(hat_arm.HOLDS_ALONE, self.said)

    def test_lost_replies_are_counted_in_a_row(self):
        states = [{"cycle": c, "missed_mask": m} for c, m in ((1, 0), (2, 4), (3, 4), (4, 6), (5, 2), (7, 2), (8, 2), (9, 0))]
        self.assertEqual(b6.lost_in_a_row(states), 3)
        self.assertEqual(b6.lost_in_a_row([]), 0)

    def test_a_board_of_another_checkout_is_refused(self):
        with mock.patch.object(spec, "ARM_SPEC_HASH", bytes(8)):
            verdict, doc = self.play("maps", v1(), cases=["1.6:1"])
        self.assertIn("not of this checkout", verdict)
        self.assertIsNone(doc)
        self.assertEqual(self.torqued(), [0] * 6, "nothing was switched on")

    def test_a_record_stays_under_its_five_megabytes(self):
        """The longest three blocks of the slowest speed, and the half hour, with a real arm's restless numbers in every cell: a record over the limit is refused."""
        r = random.Random(3)
        lasts = sorted(b6.moves_of(case)[1][0][-1][1] + b6.HOLD_S * len(b6.BLOCKS[0]) + 0.3 * 41 for case in b6.CASES if case.startswith("0.3:"))
        seconds = sum(lasts[-b6.BLOCKS_A_RECORD:])
        for cycles in (int(seconds * 100), int(b6.MINUTES * 60 * 100 / b6.SOAK_EVERY)):
            rows = [[k * 10_000, k // 700, 0, 1, 0, 63, 0, 24, *(r.randint(1000, 1003) + k // 9 % 2000 for _ in range(6)), *(r.randint(-60, 60) for _ in range(6)),
                     *(r.randint(150, 200) for _ in range(6)), *[0] * 6, *[1000 + k // 9 % 2000] * 6, *(r.randint(20, 40) for _ in range(6))] for k in range(cycles)]
            self.assertLess(len(record.csv_gz(b6.STATE_COLUMNS, rows)), 0.95 * record.MAX_RAW_BYTES, cycles)

    def test_a_record_for_each_speed(self):
        verdict, _doc = self.play("maps", v1(), cases=["0.8:1", "1.6:1"], records_dir=(folder := self.tmp()))
        self.assertEqual(verdict, "no_bar")
        docs = [d for d in records.load(folder) if d["gate"] == "B6"]
        self.assertEqual([list(d["summary"]["cases"]) for d in docs], [["0.8:1"], ["1.6:1"]])
        self.assertEqual(docs[0]["summary"]["not_run"], {"0.8:2": "not asked for", "0.8:3": "not asked for"}, "three blocks a record")
        self.assertEqual(sum("Type limp" in q for q in self.asked), 1, "one session")


def the_models_arm():
    """An arm that weighs what today's model expects and gives way as its design says."""
    return OnSomething.arm({}, masses=spec.GRAVITY_LINK_MASSES)


class Presses(B6Case):
    SID = {"tip": 2, "forearm": 3, "upper-arm": 2}

    def press(self, permille=400.0, unasked=False):
        """(hand, answer): he presses when he is told, or already when he is asked to come near, and lets go once he is asked for the number."""
        point = [None]

        def hand(text, bus):
            if text.split(":")[0] in b6.POINTS:
                point[0] = text.split(":")[0]
            if "PRESS NOW" in text and permille:
                bus.set_external_load(self.SID[point[0]], permille)

        def answer(prompt, bus):
            if unasked and "Come near" in prompt:
                bus.set_external_load(2, 400.0)
            elif "Come near" not in prompt:
                for sid in (2, 3):
                    bus.set_external_load(sid, 0.0)
            return self.force if "in newtons" in prompt else self.pressed if "(y/n)" in prompt else ""
        return {"hand": hand, "answer": answer}
    force, pressed = "9,5", "y"

    def test_a_stop_that_knows_the_arm(self):
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, **self.press())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("pass", []))
        self.assertEqual((doc["parameters"]["fit_record"], doc["parameters"]["collision_stop"]), (FIT_RECORD, "SETPOINT, by CONFIG"))
        for case, n in doc["summary"]["cases"].items():
            with self.subTest(case=case):
                self.assertEqual((n["force_n"], n["touched"], n["joint_mask"]), (9.5, True, 1 << (self.SID[case.split(":")[0]] - 1)))
                self.assertAlmostEqual(n["latency_ms"], (spec.COLLISION_DEBOUNCE_CYCLES - 1) * 10, delta=10, msg="the 15th candidate: 14 cycles after the first")
                self.assertEqual(len(n["pressed_before_and_after"]), 1)
        self.assertEqual(sum("Type home" in q for q in self.asked), 9, "his hands were at the arm: no way back without a word of its own")
        self.assertEqual(self.torqued(), [0] * 6)

    def test_how_far_it_sinks(self):
        """Nothing pushes any more once the stop has tripped: the claw stays, also a soft arm's, and the record says how far it went. (What the model does not
        know lets it sink, ``test_native_collision_arms.py::AfterATrip``.)"""
        def answer(prompt, _bus):
            return "5" if "in newtons" in prompt else ""

        def hand(text, bus):
            if "PRESS NOW" in text:
                bus.set_external_load(2, 700.0)
        for sag in (1.0, 2.4):
            with self.subTest(sag=sag):
                core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(sag))
                with its_spec(), mock.patch.object(hat_arm.HatArm, "run", self.gone_with_the_trip()):
                    _verdict, doc = self.play("contact", OnSomething.arm({"sag": sag}), core=core, hand=hand, answer=answer, cases=["tip:1"])
                numbers = doc["summary"]["cases"]["tip:1"]
                self.assertEqual(numbers["failures"], [])
                self.assertLess(abs(numbers["sank_cm"]), 0.6)
        sunk = 100 * (announce.fingertip(list(hat_arm.HOME))[2] - announce.fingertip(list(b6.SUNK))[2])
        self.assertAlmostEqual(sunk, b6.SINKS_CM, delta=0.3)

    def gone_with_the_trip(self):
        real = hat_arm.HatArm.run

        def run(arm, *args, **kw):
            done = real(arm, *args, **kw)
            if arm.trips:
                self.sb.bus.set_external_load(2, 0.0)
            return done
        return run

    def test_too_hard(self):
        self.force = "21"
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, cases=["tip:1", "forearm:1"], **self.press())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("fail", ["tip:1: 21 N at the claw's tip, 15 is the most"]), "the bar is the claw's")
        self.assertEqual([(t["parameters"]["case"], t["summary"]["touched"], trips.false(t)) for t in self.trips],
                         [("tip:1", "the gauge, 21 N", False), ("forearm:1", "the gauge, 21 N", False)], "on the list, and no false ones")

    def test_an_enter_alone_does_not_begin(self):
        """The Enter of the question before, or a double one: his hands are still at the gauge, and a touch in the quiet seconds would count against the arm."""
        presses, enters, said_before = self.press(), [], []

        def answer(prompt, bus):
            if "Come near" in prompt and not enters:
                enters.append(prompt)
                return " "
            if "Nothing was done" in prompt:
                said_before.append(any("PRESS NOW" in text for text in self.said))
                return "press"
            return presses["answer"](prompt, bus)
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, cases=["tip:1"], hand=presses["hand"], answer=answer)
        self.assertEqual((verdict, said_before, doc["summary"]["failures"]), ("no_bar", [False], []))

    def test_it_gave_way_and_the_gauge_shows_nothing(self):
        self.force = "0"
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, cases=["forearm:1"], **self.press())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("fail", [f"forearm:1: {b6.UNTOUCHED}"]))
        self.assertEqual([(t["parameters"]["case"], trips.false(t)) for t in self.trips], [("forearm:1", True)])

    def test_a_trip_that_came_too_late(self):
        """150 ms after the debounce at the most, a bar of the spec's: a board that counts to 35."""
        core, = self.broken_cores([[("generated/bp_arm_spec.h", "#define BP_COLLISION_DEBOUNCE_CYCLES 15", "#define BP_COLLISION_DEBOUNCE_CYCLES 35")]], S.BENCH)
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, core=core, cases=["forearm:1"], **self.press())
        self.assertEqual(verdict, "fail")
        self.assertRegex(doc["summary"]["failures"][0], r"^forearm:1: it tripped 3[34]0 ms after it could, 300 is the most$")

    def test_the_claw_is_closed_before_he_comes_near(self):
        seen = []
        press = self.press()

        def answer(prompt, bus):
            seen.append((prompt, announce_claw(bus)))
            return press["answer"](prompt, bus)
        self.play("contact", the_models_arm(), fitted=True, cases=["tip:1"], hand=press["hand"], answer=answer)
        claw = [open_rad for prompt, open_rad in seen if "Come near" in prompt or "Type home" in prompt]
        self.assertEqual(len(claw), 2)
        self.assertLess(max(claw), 0.1)

    def test_the_claw_climbs_after_the_stop(self):
        """Numbers that let the arm hang twice as far as it does. He presses with a real force, straight down, and lets go late: the board's second hold finds the
        claw pressed down, and what is left to see of the rise is less than the bar. It is found all the same."""
        class Pressed(OnSomething):
            begins = goes = None

            def _pull(self):
                now = self._t_phys
                self.payload_g = 0.0 if self.begins is None or self.goes is not None and now >= self.goes else self.payload_g if self.goes else (now - self.begins) / 1e4
                super()._pull()

        def hand(text, bus):
            if "PRESS NOW" in text:
                bus.begins = bus._t_phys
        for times, fails in ((1.0, False), (2.0, True)):
            with self.subTest(times=times):
                core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(times))
                bus, real = Pressed.arm({}), hat_arm.HatArm.run

                def run(arm, *args, **kw):
                    done = real(arm, *args, **kw)
                    if arm.trips and bus.goes is None:
                        bus.goes = bus._t_phys + 600_000                     # he needs so long to let go
                    return done
                with its_spec(), mock.patch.object(hat_arm.HatArm, "run", run):
                    _verdict, doc = self.play("contact", bus, core=core, hand=hand, answer=lambda prompt, _bus: "1,2" if "in newtons" in prompt else "", cases=["tip:1"])
                numbers = doc["summary"]["cases"]["tip:1"]
                self.assertGreater(numbers["sank_cm"], -b6.CLIMBS_CM, "all that the readings after the trip show")
                if fails:
                    self.assertAlmostEqual(numbers["climbs_cm"], 2.1, delta=0.3)
                    self.assertRegex(numbers["failures"][0], r"^after the stop the claw goes UP by 2\.\d cm, 1 is the most: .* Its numbers are another arm's, or one was typed wrong\. ")
                else:
                    self.assertLess(abs(numbers["climbs_cm"]), 0.6)
                    self.assertEqual(numbers["failures"], [])

    def test_nobody_pressed(self):
        self.pressed = "n"
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, cases=["tip:1"], **self.press(permille=0))
        self.assertEqual((verdict, doc["summary"]["not_run"]["tip:1"]), ("no_bar", "it was not pressed"), "that is no fault of the board")

    def test_a_board_that_never_trips(self):
        core, = self.broken_cores([[("collision.c", "if (c->count[j] >= DEBOUNCE)", "if (c->count[j] >= 200)")]], S.BENCH)
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, core=core, cases=["tip:1"], **self.press())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("fail", ["tip:1: pressed, and it did not trip"]))

    def test_a_board_that_trips_by_itself(self):
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, cases=["tip:1"], **self.press(unasked=True))
        self.assertEqual(verdict, "fail")
        self.assertRegex(doc["summary"]["failures"][0], r"the board's collision stop tripped: joint 2 \(\+(39|40)\d ")
        self.assertFalse(any("PRESS NOW" in s for s in self.said))

    def test_a_stop_that_is_not_armed_proves_nothing(self):
        """A board that takes the CONFIG and does not arm: without the board's own word every press would be „no trip“ or, worse, never made."""
        core, = self.broken_cores([[("kernel.c", "k->armed = (uint8_t)((scoped || k->tail)", "k->armed = (uint8_t)(k->board_us < 0 && (scoped || k->tail)")]], S.BENCH)
        verdict, doc = self.play("contact", the_models_arm(), fitted=True, core=core, cases=["tip:1"], **self.press())
        self.assertEqual(verdict, "fail")
        self.assertIn("does not say that its collision stop is armed", doc["summary"]["failures"][0])

    def test_not_before_the_model_is_fitted(self):
        verdict, doc = self.play("contact", fs.v1_arm(), **self.press())
        self.assertEqual((verdict, doc), (b6.FIT_FIRST, None))
        self.assertEqual(self.asked, [], "nothing is asked, nothing moves")


def announce_claw(bus):
    """How far the claw is open (rad), by its servo."""
    return (bus.servo(6).reading() - spec.CENTER_TICK) * spec.RAD_PER_TICK * spec.JOINT_SIGNS[5]


class Lift(B6Case):
    """The heaviest object in the claw, on the arm that carries it: the stop must not take it for a push, and says so when it does."""

    def lift(self, theta, grams=None, **more):
        core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(1.0), ("COLLISION_THETA = (300.0, 300.0, 300.0, 300.0, 300.0)", f"COLLISION_THETA = {theta!r}"))
        bus = OnSomething.arm({}, payload_g=float(b6.LIFT["grams"] if grams is None else grams))
        with its_spec():
            return self.play("lift", bus, core=core, **more)

    @staticmethod
    def theta(grams):
        return tuple(round(b6_fit.FLOOR + w, 1) for w in payload.load(grams, spec.COLLISION_A))

    def test_the_weight_that_was_signed_does_not_trip_it(self):
        verdict, doc = self.lift(self.theta(spec.COLLISION_PAYLOAD_G))
        found = doc["summary"]["cases"]
        self.assertEqual((verdict, doc["summary"]["failures"], len(found)), ("pass", [], 12))
        self.assertTrue(all(not n["tripped"] and n["room_left"] > 60 for n in found.values()), found)
        self.assertEqual((doc["parameters"]["grams"], doc["parameters"]["collision_stop"]), (spec.COLLISION_PAYLOAD_G, "SETPOINT, by CONFIG"))
        self.assertEqual(sum("Type" in q for q in self.asked), 2, "to begin and to lay it down: nobody has to come near in between")
        self.assertTrue(b6_fit.rows_of(doc, "states-lift"))

    def test_a_lift_that_tripped_stays_on_the_list(self):
        """The bag swung, he lifts again, and this time it is quiet. He may; but he signs with the first one before his eyes."""
        folder, theta = self.tmp(), self.theta(spec.COLLISION_PAYLOAD_G)
        for grams, tripped in ((2.2 * b6.LIFT["grams"], True), (b6.LIFT["grams"], False)):
            _verdict, doc = self.lift(theta, grams=grams, cases=["3:1"], records_dir=folder)
            self.assertEqual(doc["summary"]["cases"]["3:1"]["tripped"], tripped)
            self.assertEqual(len(self.trips), 1, "a record of its own when the program ends, not one that waits for the next program")
        one, = self.trips
        self.assertTrue(trips.false(one))
        self.assertEqual((one["parameters"]["run"], one["parameters"]["case"], one["parameters"]["grams"]), ("lift", "3:1", b6.LIFT["grams"]))
        self.assertEqual((one["parameters"]["stop_numbers"], one["summary"]["theta"]), (doc["parameters"]["stop_numbers"], list(theta)))
        self.assertRegex(trips.named(one, theta), r"^20\d\d-\d\d-\d\d \d\d:\d\d UTC, arm V1-TEST, the lift 3:1 with 200 g in the claw: joint \d, θ [\d.]+ then and [\d.]+ now.* \(nobody said")

    def test_a_trip_in_a_case_this_computer_held_up(self):
        """Such a case tells nothing and is run again, but a trip in it is the board's word: no silence brings one about. It fails at once, and it is on the list."""
        with mock.patch.object(hat_arm.HatArm, "held_up", lambda _arm, _since=0, _found=(): "the board heard nothing for 1.20 s"):
            verdict, doc = self.lift((100.0,) * 5, cases=["2:1"])
            self.assertEqual((verdict, len(doc["summary"]["held_up"]["2:1"]), doc["summary"]["not_measured"]), ("fail", 1, []))
            self.assertRegex(doc["summary"]["failures"][0], r"^2:1: the board's collision stop tripped: joint 2 ")
            self.assertEqual([(t["parameters"]["case"], trips.false(t)) for t in self.trips], [("2:1", True)])
            verdict, doc = self.lift(self.theta(spec.COLLISION_PAYLOAD_G), cases=["2:1"])
            self.assertEqual((verdict, len(doc["summary"]["held_up"]["2:1"]), doc["summary"]["not_measured"], doc["summary"]["failures"], self.trips), ("no_bar", 3, ["2:1"], [], []))

    def test_what_other_stops_would_have_made_of_it(self):
        """The evaluation looks at the lifts on record: an empty claw's allowance takes the bag for a push, the weight allowed downwards does not."""
        theta, folder = self.theta(spec.COLLISION_PAYLOAD_G), self.tmp()
        core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(1.0), ("COLLISION_THETA = (300.0, 300.0, 300.0, 300.0, 300.0)", f"COLLISION_THETA = {theta!r}"))
        with its_spec():
            self.play("lift", OnSomething.arm({}, payload_g=float(b6.LIFT["grams"])), core=core, cases=["3:1", "4:1"], records_dir=folder)
            joints = {str(j + 1): {"a": spec.COLLISION_A[j], "b": 0.0, "c": 0.0, "d": 0.0, "omega0_rad_s": spec.COLLISION_OMEGA0_RAD_S[j], "theta": theta[j], "room": b6_fit.FLOOR,
                                   "hang": spec.HANG_TICKS_PER_LOAD[j], "rest": {"sigma": 3.0}} for j in range(model.N)}
            found = b6_fit.of_other_stops(records.load(folder), "V1-TEST", {"joints": joints, "payload_g": spec.COLLISION_PAYLOAD_G}, {})
        self.assertEqual({name: (found[name]["lifts"], found[name]["lifts_that_trip"]) for name in (other_stops.TODAY, other_stops.EMPTY, other_stops.DOWN)},
                         {other_stops.TODAY: (2, 0), other_stops.EMPTY: (2, 2), other_stops.DOWN: (2, 0)})

    def test_a_soft_arm_rests_lower_with_the_bag_and_is_sound(self):
        """At HOME between two lifts it still carries the bag. „Joint 2 hangs: the tower protection counts on less" stood under a sound arm, by an empty arm's
        allowance (found by the played sitting)."""
        core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(2.4), ("COLLISION_THETA = (300.0, 300.0, 300.0, 300.0, 300.0)", f"COLLISION_THETA = {self.theta(b6.LIFT['grams'])!r}"))
        for bars, sound in ((hat_bars.BEFORE_X2, True), (hat_bars.own([2.4], [0.04]), True), (hat_bars.own([1.0], [0.04]), False)):
            with self.subTest(bars=bars), its_spec(), mock.patch.object(hat_bars, "of_arm", lambda *_a, bars=bars: bars):
                _verdict, doc = self.play("lift", OnSomething.arm({"sag": 2.4}, payload_g=float(b6.LIFT["grams"])), core=core, cases=["2:1"])
                self.assertEqual(doc["summary"]["failures"] == [], sound, doc["summary"]["failures"])

    def test_the_room_of_an_empty_arm_is_not_enough(self):
        """θ as it was: an apple is a collision."""
        verdict, doc = self.lift((100.0,) * 5, cases=["2:1", "3:1", "4:1"])
        self.assertEqual(verdict, "fail")
        for case in ("2:1", "3:1", "4:1"):
            self.assertTrue(doc["summary"]["cases"][case]["tripped"])
            self.assertIn(f"{case}: the board's collision stop tripped", " ".join(doc["summary"]["failures"]))
        self.assertEqual(sum("Type home" in q for q in self.asked), 3, "after a trip it goes home by a word")

    def test_twice_the_weight_trips(self):
        _verdict, doc = self.lift(self.theta(spec.COLLISION_PAYLOAD_G), grams=2.2 * spec.COLLISION_PAYLOAD_G, cases=["3:1", "4:1"])
        self.assertTrue(all(n["tripped"] for n in doc["summary"]["cases"].values()))

    def test_a_stop_that_is_not_armed_proves_nothing(self):
        verdict, doc = self.play("lift", fs.v1_arm(), fitted=True, cases=["4:1"],
                                 core=self.broken_cores([[("kernel.c", "k->armed = (uint8_t)((scoped || k->tail)", "k->armed = (uint8_t)(k->board_us < 0 && (scoped || k->tail)")]], S.BENCH)[0])
        self.assertEqual(verdict, "fail")
        self.assertIn("does not say that its collision stop is armed", doc["summary"]["failures"][0])


class TheBlades(unittest.TestCase):
    """What the simulation of the contact takes for granted, that the claw is ONE point: from the URDF and its meshes, the claw as the program commands it.
    Open, as HOME has it, the two tips stand 14 cm apart, and the gauge of ``GAUGE_CM`` stood in the gap."""
    HOME_S = os.path.join(REPO, "physical_ai_tools", "physical_ai_manager", "public", "v1-urdf")

    @classmethod
    def setUpClass(cls):
        if numpy is None:
            raise unittest.SkipTest("numpy is not installed here")
        cls.joints = [cls.joint(j) for j in ElementTree.parse(os.path.join(cls.HOME_S, "v1.urdf")).getroot().findall("joint")]
        cls.blades = {link: cls.points(link) for link in ("right_finger", "left_finger")}

    @staticmethod
    def frame(origin):
        out = numpy.eye(4)
        if origin is not None:
            out[:3, :3] = from_rpy([float(v) for v in origin.get("rpy", "0 0 0").split()])
            out[:3, 3] = [float(v) for v in origin.get("xyz", "0 0 0").split()]
        return out

    @classmethod
    def joint(cls, j):
        axis = j.find("axis")
        return (j.get("name"), j.get("type"), j.find("parent").get("link"), j.find("child").get("link"), cls.frame(j.find("origin")),
                None if axis is None else [float(v) for v in axis.get("xyz").split()])

    @classmethod
    def points(cls, link):
        root = ElementTree.parse(os.path.join(cls.HOME_S, "v1.urdf")).getroot()
        visual = next(one for one in root.findall("link") if one.get("name") == link).find("visual")
        with open(os.path.join(cls.HOME_S, "meshes", os.path.basename(visual.find("geometry/mesh").get("filename"))), "rb") as fh:
            raw = fh.read()[84:]
        corners = numpy.frombuffer(raw, dtype=numpy.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))["v"].reshape(-1, 3).astype(float)
        return cls.frame(visual.find("origin")) @ numpy.c_[corners, numpy.ones(len(corners))].T

    def at(self, q):
        """{blade: its corners in the base's frame} with the arm's six joints at ``q``."""
        angle = dict(zip(("joint1", "joint2", "joint3", "joint4", "joint5"), q[:5]), RL_joint=q[5], LF_joint=-q[5])
        frames, left = {"base_link": numpy.eye(4)}, list(self.joints)
        while left:
            for one in [j for j in left if j[2] in frames]:
                name, kind, parent, child, origin, axis = one
                turn = numpy.eye(4)
                if kind != "fixed":
                    turn[:3, :3] = about(axis, angle.get(name, 0.0))
                frames[child] = frames[parent] @ origin @ turn
                left.remove(one)
        return {link: (frames[link] @ corners)[:3] for link, corners in self.blades.items()}

    def lowest_over_the_gauge(self, claw):
        """How low a blade comes over the gauge's head (3 cm wide) on the way of ``touch``, m; None: nothing comes over it."""
        away, lows = b6.GAUGE_CM[0] / 100, []
        for k in range(43):
            q = [*b6.down(k / 42 * b6.TOUCH_DOWN_RAD)[:5], claw]
            for x, y, z in self.at(q).values():
                near = numpy.hypot(numpy.hypot(x, y) - away, y) < 0.015
                lows += [float(z[near].min())] if near.any() else []
        return min(lows, default=None)

    def test_the_closed_claw_comes_down_onto_the_gauge(self):
        _away, low, _high = b6.GAUGE_CM
        self.assertEqual(b6.down(0.1)[5], bench_arm.CLAW_CLOSED_RAD)
        self.assertLess(self.lowest_over_the_gauge(b6.CLOSED[5]), low / 100 - 0.03, "far enough below its head to press")
        self.assertIsNone(self.lowest_over_the_gauge(hat_arm.HOME[5]), "the open claw passes it on both sides")

    def test_the_closed_claw_has_one_tip_where_the_programs_reckon_it(self):
        self.assertGreater(math.dist(*tips_of(self.at(hat_arm.HOME))), 0.12)
        tips = tips_of(self.at(b6.CLOSED))
        self.assertLess(math.dist(*tips), 0.02)
        x, y, z = (sum(v) / 2 for v in zip(*tips))
        self.assertLess(math.dist((-x, -y, z), announce.fingertip(b6.CLOSED)), 0.02, "the URDF looks the other way round the base")


def tips_of(blades):
    out = []
    for x, y, z in blades.values():
        k = int(numpy.hypot(x, y).argmax())
        out.append((float(x[k]), float(y[k]), float(z[k])))
    return out


class Touch(B6Case):
    """The arm itself comes down onto the gauge, with the physics of ``OnSomething``: the stop looks away while it is led."""
    HEAD_M = 0.14
    THETA = ("COLLISION_THETA = (300.0, 300.0, 300.0, 300.0, 300.0)", "COLLISION_THETA = (100.0, 100.0, 100.0, 100.0, 100.0)")

    def came_down(self, sag=1.0, says="y", head=HEAD_M, faults=(), **more):
        core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(sag), self.THETA)
        for name, old, new in faults:
            path = os.path.join(core, name)
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
            self.assertEqual(source.count(old), 1, old)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(source.replace(old, new))
        bus = OnSomething.arm({"sag": sag}, stiff=20_000.0 if sag >= 1.0 else 2000.0)

        self.ways_home, self.pressed_on = [], []

        def answer(prompt, arm):
            if "Bring it in from the side" in prompt:
                arm.top, arm.peak = head, 0.0
            if "Type home" in prompt:
                self.ways_home.append((100 * (announce.fingertip(b6.CLOSED)[2] - arm.z), prompt))
            self.pressed_on.append((prompt, arm.force))
            return f"{arm.peak:.2f}" if "in newtons" in prompt else says if "(y/n)" in prompt else ""
        with its_spec():
            return self.play("touch", bus, core=core, answer=answer, **more)

    def test_the_arm_comes_down_on_the_gauge(self):
        verdict, doc = self.came_down()
        found = doc["summary"]["cases"]
        self.assertEqual((verdict, doc["summary"]["failures"], list(found)), ("pass", [], ["0.1", "0.3", "1.0"]))
        self.assertEqual([(t["parameters"]["case"], t["parameters"]["run"], trips.false(t)) for t in self.trips], [(case, "touch", False) for case in found])
        self.assertTrue(all(n["tripped"] and n["touched"] for n in found.values()))
        self.assertLess(found["0.1"]["force_n"], 6.0)
        self.assertGreater(found["0.3"]["force_n"], 2 * found["0.1"]["force_n"], "it looked away while the goal ran on")
        self.assertLess(found["1.0"]["force_n"], b6.BAR_FORCE_N)
        self.assertAlmostEqual(found["0.1"]["looked_away_ms"], 150.0, delta=40.0, msg="slow enough: judged at once, the debounce and no more")
        self.assertGreater(found["0.3"]["looked_away_ms"], 600.0)
        self.assertLess(max(abs(n["sank_cm"]) for n in found.values()), 1.0)
        self.assertEqual(sum("Type down" in q for q in self.asked), 3, "each with a word of its own, after his hands were there")
        self.assertEqual(sum("Type home" in q for q in self.asked), 3)
        for q, (went, _case) in zip([q for q in self.asked if "Type home" in q], self.ways_home):
            said = int(re.search(r"by up to (\d+) cm", q).group(1))
            self.assertTrue(6.0 < went <= said <= went + 2.5, (went, said))      # „by up to 3 cm“ was said, and it went seven
        self.assertTrue(all("Nobody's hand is at the gauge" in q for q in self.asked if "Type down" in q))
        self.assertEqual((doc["parameters"]["run"], doc["parameters"]["collision_stop"]), ("touch", "SETPOINT, by CONFIG"))
        self.assertGreater(len(b6_fit.rows_of(doc, "states-touch")), 1000)
        self.assertEqual(self.torqued(), [0] * 6)

    def test_too_hard_and_the_brisker_one_is_not_offered(self):
        """An arm that gives way less presses harder with the same way too far."""
        verdict, doc = self.came_down(sag=0.45, records_dir=(folder := self.tmp()))
        self.assertEqual(verdict, "fail")
        self.assertRegex(doc["summary"]["failures"][0], r"^0\.3: \d+\.?\d* N at the claw's tip, 15 is the most: no brisker one$")
        self.assertEqual(doc["summary"]["not_run"], {"1.0": "first the slower one, 0.3 rad/s, under 15 N"})
        self.assertEqual(sum("Type down" in q for q in self.asked), 2)
        _verdict, doc = self.came_down(sag=0.45, cases=["1.0"], records_dir=folder)
        self.assertEqual(doc["summary"]["not_run"]["1.0"], "first the slower one, 0.3 rad/s, under 15 N", "nor on another evening")

    def test_what_an_earlier_evening_found_counts(self):
        folder = self.tmp()
        _verdict, doc = self.came_down(cases=["0.3"], records_dir=folder)
        self.assertEqual(doc["summary"]["not_run"]["0.3"], "first the slower one, 0.1 rad/s, under 15 N")
        self.came_down(cases=["0.1"], records_dir=folder)
        _verdict, doc = self.came_down(cases=["0.3"], records_dir=folder)
        self.assertEqual((doc["summary"]["cases"]["0.3"]["tripped"], doc["summary"]["failures"]), (True, []))

    def test_no_trip_and_the_claw_does_not_press_on(self):
        """A board that never trips: its goal lies 9 cm under the gauge, and he is asked three questions, five minutes each at the most."""
        never = [("collision.c", "if (c->count[j] >= DEBOUNCE)", "if (c->count[j] > DEBOUNCE)"), ("collision.c", "if (status[j] & BP_STATUS_BIT_OVERLOAD)", "if (status[j] & 0u)")]
        _verdict, doc = self.came_down(cases=["0.1"], faults=never)
        numbers = doc["summary"]["cases"]["0.1"]
        self.assertEqual((numbers["tripped"], numbers["failures"]), (False, ["it came down on the gauge, and the stop did not trip"]))
        force = {words: next(f for q, f in self.pressed_on if words in q) for words in ("Did the claw come down", "in newtons", "Type home")}
        self.assertGreater(numbers["force_n"], 5.0, "it had pressed")
        self.assertLess(max(force["in newtons"], force["Type home"]), 1.0, force)

    def test_a_slower_one_that_told_nothing_lets_no_brisker_one_through(self):
        """This computer stood still in it, three times over: 15 N at 0.1 rad/s is not measured, so the claw does not come down at 0.3."""
        with mock.patch.object(hat_arm.HatArm, "held_up", lambda _arm, _since=0, _found=(): "the board heard nothing for 1.20 s"):
            _verdict, doc = self.came_down(cases=["0.1", "0.3"])
        self.assertEqual((doc["summary"]["not_measured"], doc["summary"]["failures"]), (["0.1"], []))
        self.assertEqual(doc["summary"]["not_run"]["0.3"], "first the slower one, 0.1 rad/s, under 15 N")

    def test_it_met_nothing(self):
        _verdict, doc = self.came_down(says="n", head=None, cases=["0.1"])
        self.assertEqual((doc["summary"]["not_run"]["0.1"], doc["summary"]["failures"]), ("it met nothing: is the gauge under the claw?", []))

    def test_it_trips_in_the_air(self):
        """On the way down, with nothing there: the gauge shows nothing, and that is an answer."""
        core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(1.0), self.THETA)
        bus = OnSomething.arm({})
        real, pushed = OnSomething._pull, []

        def pull(arm):
            real(arm)
            if arm.z is not None and arm.z < 0.18 and not pushed:                # a jammed gear, a knock at the table: no gauge
                pushed.append(True)
                arm.servo(2).external = 700.0
        with its_spec(), mock.patch.object(OnSomething, "_pull", pull):
            verdict, doc = self.play("touch", bus, core=core, cases=["0.1", "0.3"], answer=lambda prompt, _bus: "0" if "in newtons" in prompt else "")
        numbers = doc["summary"]["cases"]["0.1"]
        self.assertEqual((numbers["tripped"], numbers["touched"], numbers["failures"]), (True, False, [b6.UNTOUCHED]))
        self.assertEqual(doc["summary"]["not_run"]["0.3"], "first the slower one, 0.1 rad/s, under 15 N")

    def test_a_board_that_does_not_trip(self):
        """The count that never fills: the servo's own overload trips it in the end, and says so. Without that, too: he read „pressed“, and it is a failure."""
        never = ("if (c->count[j] >= DEBOUNCE)", "if (c->count[j] > DEBOUNCE)")
        for faults, failures, overload in (((never,), [], 0x04), ((never, ("if (status[j] & BP_STATUS_BIT_OVERLOAD)", "if (status[j] & 0u)")),
                                                                 ["0.1: it came down on the gauge, and the stop did not trip"], None)):
            with self.subTest(faults=len(faults)):
                core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(1.0), self.THETA)
                path = os.path.join(core, "collision.c")
                with open(path, encoding="utf-8") as fh:
                    source = fh.read()
                for old, new in faults:
                    self.assertEqual(source.count(old), 1, old)
                    source = source.replace(old, new)
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(source)
                bus = OnSomething.arm({})
                bus.top = 0.17                                                   # met early on the way: two seconds beyond the servo's overload are left
                with its_spec():
                    end, doc = self.play("touch", bus, core=core, cases=["0.1"], answer=lambda prompt, _bus: "7" if "in newtons" in prompt else "y" if "(y/n)" in prompt else "")
                self.assertEqual((doc["summary"]["failures"], doc["summary"]["cases"]["0.1"].get("overload_mask")), (failures, overload))
                self.assertIn("its servo protects itself (overload)", end, "and the arm is moved no more")


class HalfHour(PairCase):
    """The soak, on the arm link; half a minute here."""

    def soak(self, hand=visiting, defines=(FITTED,), press_at=None, fitted=True, gate="B6", answers=None, variant=S.PROD, passes_on=None, **more):
        """``passes_on(callback, sample)``: the line between the arm link and the program, for the currents."""
        sim = SimPair(hand, sb_kw={"defines": defines, "variant": variant})
        if passes_on is not None:
            engine, call = sim.rig.engine, sim.rig.engine._call                 # noqa: SLF001
            engine._call = lambda callback, *said: passes_on(callback, *said) if type(said[0]).__name__ == "Currents" else call(callback, *said)      # noqa: SLF001
        parsed = b6.parse_args(["soak", "--bench", "--arm-serial", "V1-TEST", "--records-dir", self.tmp(), "--gate", gate])
        vars(parsed).update(dict({"minutes": 0.5}, **more))
        if press_at is not None:
            sim.push(press_at)
        program = types.SimpleNamespace(run=b6.run_soak, GATE=gate)
        with mock.patch.object(spec, "COLLISION_FIT_RECORD", FIT_RECORD if fitted else None):
            return self.on_pair(program, sim=sim, args=parsed, answer=lambda prompt: next((said for words, said in (answers or {}).items() if words in prompt), ""))

    def test_nothing_touched(self):
        verdict, doc, said = self.soak()
        self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"]["false_trips"]), ("pass", [], 0), said[-1])
        self.assertGreater(doc["summary"]["armed_share"], 0.99)
        self.assertGreater(doc["summary"]["came_to_rest"], 5)
        self.assertEqual((doc["parameters"]["run"], doc["parameters"]["collision_stop"]), ("soak", "TELEOP, by its fit"))
        self.assertAlmostEqual(len(b6_fit.rows_of(doc, "soak_states")), doc["summary"]["samples"] / 2, delta=1)
        free, _pressed, _missing = b6_fit.collected([doc], "V1-TEST")
        self.assertAlmostEqual(len(free[doc["record_id"]]), doc["summary"]["samples"], delta=2)

    def test_every_current_stands_beside_its_cycle(self):
        """The half hour runs on the bench image, for them. The arm link sends them behind later samples when the line is busy, and some not at all."""
        said, waiting = {}, []

        def late(callback, sample):
            if sample.cycle % 10 == 3:                                          # servo 3's reply got lost: it and all behind it are unread
                sample = sample._replace(current=(*sample.current[:2], None, None, None, None))
            waiting.append(sample)
            if sample.cycle % 25 == 0:                                          # a quarter of a second in one heap, the newest first
                for one in reversed(waiting):
                    if one.cycle % 7:                                           # and every seventh never
                        said[one.board_us] = [spec.CURRENT_UNREAD if c is None else c for c in one.current]
                        callback(one)
                waiting.clear()
        verdict, doc, words = self.soak(variant=S.BENCH, passes_on=late)
        self.assertEqual((verdict, doc["summary"]["failures"]), ("pass", []), words[-1])
        rows = b6_fit.rows_of(doc, "soak_states")
        held = [[row[f"current{j}"] for j in range(1, 7)] for row in rows]
        self.assertEqual(held[:-25], [said.get(row["t_us"], [spec.CURRENT_UNREAD] * 6) for row in rows[:-25]])        # the last heap comes after the end
        unread = sum(one == [spec.CURRENT_UNREAD] * 6 for one in held) / len(held)
        self.assertTrue(0.1 < unread < 0.2, unread)
        self.assertGreater(len({tuple(one) for one in held}), 20, "it carries itself and moves: not the same six all the time")

    def test_every_trip_is_counted_and_it_goes_on(self):
        verdict, doc, said = self.soak(press_at=6.7, answers={"Did something touch the arm": "n"})      # seven seconds after every start, while the arm rests
        self.assertEqual((verdict, doc["summary"]["false_trips"], doc["summary"]["failures"]), ("fail", 4, ["4 false trip(s): nothing touched the arm"]))
        self.assertEqual(doc["summary"]["trips"][0]["joint_mask"], 0x02)
        self.assertAlmostEqual(doc["summary"]["trips"][0]["residuals"][1], 400, delta=3)
        self.assertEqual(sum("Type follow" in s for s in said), 5, "the arm moves to the leader again only after a word of its own")
        self.assertAlmostEqual(doc["summary"]["soaked_s"], 30.0, delta=1.5)
        free, _pressed, _missing = b6_fit.collected([doc], "V1-TEST")
        self.assertIn(doc["record_id"], free, "its cycles are the ones θ has to clear")

    def test_every_trip_is_on_the_list(self):
        """Written down as it happens, each with what the board said, what the stop ran with, and what he said of it."""
        folder = self.tmp()
        with mock.patch.object(self, "tmp", lambda: folder):
            _verdict, doc, _said = self.soak(press_at=6.7, minutes=0.3, answers={"Did something touch the arm": "n"})
            self.soak(press_at=6.7, minutes=0.3, answers={"Did something touch the arm": "y"})
        *alone, touched = trips.of(records.load(folder))
        self.assertEqual([t["summary"]["residuals"] for t in alone], [t["residuals"] for t in doc["summary"]["trips"]])
        self.assertEqual(({t["summary"]["touched"] for t in alone}, touched["summary"]["touched"]), ({trips.NOTHING}, "something, as he said"))
        self.assertEqual([trips.false(t) for t in (*alone, touched)], [True] * len(alone) + [False])
        for one in alone:
            self.assertEqual((one["summary"]["joints"], one["summary"]["theta"], one["parameters"]["grams"]), ([2], list(spec.COLLISION_THETA), 0.0))
            self.assertEqual((one["parameters"]["in"], one["parameters"]["run"], one["parameters"]["stop_numbers"]), ("B6", "soak", b6.STOP_NUMBERS))

    def test_a_window_closed_at_the_question_loses_no_trip(self):
        """The half hour's own record is written at its end. The trip is saved before he is asked; the next program puts it on the list, without his word (here he
        has said it, and the window closes before it is written)."""
        class Closed(BaseException):
            """Nothing of the program runs after it."""
        folder = self.tmp()

        def closes(_self, _touched):
            raise Closed
        with mock.patch.object(self, "tmp", lambda: folder), mock.patch.object(trips.Trip, "was", closes), self.assertRaises(Closed):
            self.soak(press_at=6.7, minutes=0.3, answers={"Did something touch the arm": "n"})
        self.assertEqual(records.load(folder), [])
        gc.collect()                                                            # the lock of a process that is gone
        record.adopt_open(folder)
        one, = trips.of(records.load(folder))
        self.assertEqual((one["summary"]["touched"], one["summary"]["joints"], trips.false(one)), (None, [2], True))

    def test_whenever_the_push_comes_the_evaluation_sees_the_trip(self):
        """A push of a bare moment: fifteen cycles, and of every other one kept seven or eight are left. Around a trip every cycle is kept."""
        numbers = model.COMPILED
        for k in range(6):
            with self.subTest(moment=k):
                _verdict, doc, _said = self.soak(press_at=6.70 + 0.013 * k, minutes=0.13, answers={"Did something touch the arm": "n"})
                rows = b6_fit.half_hour_rows(doc)
                self.assertEqual(len(b6_fit.replay_trips(numbers, rows)), doc["summary"]["false_trips"])
                times = [row["t_us"] for row in b6_fit.rows_of(doc, "soak_trips")]
                self.assertEqual({b - a for a, b in zip(times, times[1:])}, {10_000}, "every cycle")
                self.assertEqual(rows, sorted(rows, key=lambda row: row["t_us"]))
                self.assertLess(abs(len(rows) - doc["summary"]["samples"]), 4, "none twice, none left out")

    def test_something_touched_it(self):
        """The cushion, a sleeve: no false trip, and no proof either. The half hour ends there and is run again."""
        verdict, doc, said = self.soak(press_at=6.7, answers={"Did something touch the arm": "y"})
        self.assertEqual((verdict, doc["summary"]["false_trips"], doc["summary"]["touched_trips"], doc["summary"]["failures"]), ("no_bar", 0, 1, []))
        self.assertIn("something touched the arm", doc["summary"]["cannot_say"])
        self.assertLess(doc["summary"]["soaked_s"], 10.0)
        free, _pressed, _missing = b6_fit.collected([doc], "V1-TEST")
        self.assertEqual(free, {}, "a push is nothing the model has to learn")

    def test_the_record_names_the_image_and_the_numbers(self):
        """Without them a quiet half hour on yesterday's numbers counted for today's."""
        _verdict, doc, _said = self.soak(minutes=0.05)
        self.assertRegex(doc["parameters"]["git_sha"], r"^[0-9a-f]{40}$")
        self.assertTrue(doc["parameters"]["image"])
        self.assertEqual(doc["parameters"]["stop_numbers"], b6.STOP_NUMBERS)

    def test_a_stop_that_is_not_armed_has_not_passed(self):
        """The board of today, whose model nobody has fitted: no trip in half an hour, and nothing proven."""
        verdict, doc, _said = self.soak(defines=())
        self.assertEqual((verdict, doc["summary"]["false_trips"], doc["summary"]["armed_share"]), ("fail", 0, 0.0))
        self.assertIn("armed in 0 % of the time", doc["summary"]["failures"][0])

    def test_an_arm_that_never_rests_was_never_judged(self):
        verdict, doc, _said = self.soak(hand=busy)
        self.assertEqual((verdict, doc["summary"]["failures"]), ("no_bar", []))
        self.assertIn("came to rest", doc["summary"]["cannot_say"])

    def test_x11_adds_programs(self):
        verdict, doc, said = self.soak(gate="X11", program_scope=True)
        self.assertEqual((verdict, doc["gate"], doc["parameters"]["collision_stop"]), ("pass", "X11", "TELEOP, by its fit, and PROGRAM, by CONFIG"), said[-1])

    def test_not_before_the_model_is_fitted(self):
        verdict, doc, _said = self.soak(fitted=False)
        self.assertEqual((verdict, doc), (f"BenchStop: {b6.FIT_FIRST}", None))


class FromTheMapsToAModel(B6Case):
    """The whole way of an arm: its weight, two blocks of its maps, its presses, the evaluation, and the board's detector with what came out."""

    def evaluated(self, folder):
        said = []
        args = b6_fit.parse_args(["--arm-serial", "V1-TEST", "--records-dir", folder])
        with mock.patch.object(b6_fit, "MIN_CYCLES", 500), mock.patch.object(b6, "CASES", ("1.6:1",)):
            verdict = b6_fit.run(args, "2026-12-25T01:00:00Z", say=said.append)
        return verdict, b6_fit.of_run(records.load(folder), "V1-TEST", "fit")[-1], "\n".join(said)

    def weighed(self, folder):
        args = self.of("maps", records_dir=folder)
        return record.write_record("C0", vr_checks.__file__, started_at="2026-12-24T00:00:00Z", rig=record.rig(args), firmware=None, parameters={"gate": "C0", "port": None},
                                   summary={"arm_g": 1180.0, "others": ""}, proposed_bar={}, verdict="no_bar", records_dir=folder)

    def test_an_arm_of_the_models_weight(self):
        """An arm that weighs what the model of today expects: a is the gain of its servos. And the weights of the model are still the URDF's."""
        folder = self.tmp()
        self.play("maps", OnSomething.arm({}, masses=spec.GRAVITY_LINK_MASSES), cases=["1.6:1"], records_dir=folder)
        presses = Presses()
        self.play("contact", fs.v1_arm(), fitted=True, cases=["tip:1", "forearm:1"], records_dir=folder, **presses.press())
        verdict, doc, said = self.evaluated(folder)
        self.assertEqual(verdict, "no_bar")
        self.assertIn("NOT TAKEN OVER: this arm has not been on the scale", said)
        self.weighed(folder)
        verdict, doc, said = self.evaluated(folder)
        self.assertEqual((verdict, doc["summary"]["arm_spec"], doc["parameters"]["model_kg"]), ("no_bar", None, 1.5219))
        self.assertIn("NOT TAKEN OVER: the stop's model takes 1.52 kg for the links that move, the weight calculation says 0.71 to 0.86", said)
        for joint, gain in ((2, 204.0), (3, 204.0), (4, 340.0)):
            self.assertAlmostEqual(doc["summary"]["joints"][str(joint)]["a"], gain, delta=0.02 * gain)
        self.assertEqual(set(doc["summary"]["replay"]["collision_free"].values()), {0})
        self.assertEqual(list(doc["summary"]["replay"]["contact"].values()), [True, True])
        with mock.patch.object(b6_fit, "MOVING_KG", (0.6, 2.0)):               # as if these were the right ones
            verdict, doc, said = self.evaluated(folder)
        self.assertEqual((verdict, doc["summary"]["not_taken_over"]), ("pass", None))
        names = {}
        exec(doc["summary"]["arm_spec"], {}, names)                            # noqa: S102
        self.assertEqual(names["COLLISION_FIT_RECORD"], next(d for d in records.load(folder) if d["parameters"].get("run") == "maps")["record_id"])
        self.assertIn("Tell the build session", said)
        for joint, found in zip((2, 3, 4), names["HANG_TICKS_PER_LOAD"][1:4]):
            self.assertAlmostEqual(found, -ticks_per_nm(joint, 1.0) / spec.COLLISION_A[joint - 1], delta=0.012)
        self.assertRegex(said, r"joint 3: .*; -0\.0\d+ ticks off its goal a load unit")
        self.assertRegex(said, r"after a trip the claw went down by -?[\d.]+ to -?[\d.]+ cm")
        others = doc["summary"]["other_stops"]
        self.assertEqual({others[name]["trips_untouched"] for name in (other_stops.TODAY, other_stops.EMPTY, other_stops.DOWN, other_stops.AS_ONE)}, {0})
        for name in (other_stops.TODAY, other_stops.EMPTY, other_stops.DOWN, other_stops.AS_ONE):
            of_each = others[name]["contacts"]["the presses"]
            self.assertEqual((len(of_each), None in of_each.values()), (2, False), f"{name}: {of_each}")
        self.assertRegex(said, r"the weight only downwards: with nothing touched 0 trips; no lift on record; the presses: 2 of 2 no later than the board")
        self.assertRegex(said, r"Were it to judge joints that move, too \(it does not\), θ would have to be, up to 0\.3 rad/s, 1 rad/s, 5 rad/s: joint 1 ")

    def test_without_maps_there_is_nothing_to_reckon(self):
        folder = self.tmp()
        args = b6_fit.parse_args(["--arm-serial", "V1-TEST", "--records-dir", folder])
        said = []
        self.assertEqual(b6_fit.run(args, "2026-12-25T01:00:00Z", say=said.append), "stopped")
        self.assertIn("First the load maps", said[-1])


class TwoArms(unittest.TestCase):
    """Every school's arm gets one arm's numbers: what they do on another one, and that the smaller hang ships."""
    CASES = ("0.3:1", "0.8:1")

    def setUp(self):
        self.docs, self.rows = [], {}
        for name, value in (("CASES", self.CASES),):
            patch = mock.patch.object(b6, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for name, value in (("rows_of", lambda doc, _prefix: self.rows[doc["record_id"]]), ("not_taken_over", lambda _docs, _arm: None)):
            patch = mock.patch.object(b6_fit, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def measured(self, serial, times=1.0, cases=CASES, gain=1.0, run="maps", outliers=0):
        k = len(self.docs) + 1
        rows = synthetic_rows(6000, seed=k, outliers=outliers, outlier=900.0)
        for row in rows:
            for j in range(1, 6):
                row[f"load{j}"] = round(gain * row[f"load{j}"])
                row[f"goal{j}"] = row[f"pos{j}"] + round(times * TRUE.hang[j - 1] * row[f"load{j}"] / gain)
        self.rows[f"B6-20261225-{k}"] = rows
        self.docs.append({"gate": "B6", "record_id": f"B6-20261225-{k}", "rig": {"arm_serial": serial}, "started_at": f"2026-12-25T10:{k:02d}:00Z", "folder": None, "older": None,
                          "parameters": {"run": run}, "summary": {"cases": {c: {"failures": []} for c in cases}, "not_run": {}, "failures": []}, "verdict_by_script": "no_bar"})

    def evaluated(self, serial):
        said, wrote = [], {}
        args = b6_fit.parse_args(["--arm-serial", serial, "--records-dir", tempfile.gettempdir()])
        with mock.patch.object(records, "load", lambda _folder: self.docs), mock.patch.object(record, "write_record", lambda *_a, **kw: wrote.update(kw) or "the record"):
            verdict = b6_fit.run(args, "2026-12-25T11:00:00Z", say=said.append)
        return verdict, wrote, "\n".join(said)

    def test_the_smaller_hang_ships(self):
        """The second arm hangs half as far, and its servos read a third more for the same torque."""
        self.measured("V1-0001", 2.0)
        self.measured("V1-0002", 1.0, gain=1.3)
        verdict, wrote, said = self.evaluated("V1-0001")
        self.assertEqual((verdict, wrote["summary"]["arms"]), ("pass", ["V1-0001", "V1-0002"]))
        names = {}
        exec(wrote["summary"]["arm_spec"], {}, names)                          # noqa: S102
        self.assertEqual(names["COLLISION_FIT_RECORD"], "B6-20261225-1,B6-20261225-2")
        for j in (1, 2, 3):
            self.assertAlmostEqual(names["COLLISION_A"][j], TRUE.a[j], delta=0.02 * abs(TRUE.a[j]), msg="everything but the hang is the pressed arm's")
            self.assertAlmostEqual(names["HANG_TICKS_PER_LOAD"][j], TRUE.hang[j], delta=0.004, msg="as many ticks a N·m as the second arm")
            self.assertAlmostEqual(wrote["summary"]["joints"][str(j + 1)]["hang_own"], 2 * TRUE.hang[j], delta=0.004)
        up, = re.findall(r"V1-0001's numbers on V1-0002: \+(\d+\.\d) cm at HOME", said)
        down, = re.findall(r"V1-0002's numbers on V1-0001: -(\d+\.\d) cm at HOME", said)
        self.assertGreater(float(up), 1.0)
        self.assertAlmostEqual(float(up), float(down), delta=0.4)
        on_the_first, on_the_second = (float(cm) for cm in re.findall(r"what ships, .*, on V1-000\d: [+-]\d+\.\d cm at HOME, .* to ([+-]\d+\.\d) over", said))
        self.assertLess(max(on_the_first, on_the_second), 0.5, "nowhere does it lift an arm")
        self.assertEqual(set(wrote["summary"]["replay"]["collision_free"]), {"B6-20261225-1", "B6-20261225-2"})

    def test_the_second_arm_prints_no_block(self):
        """Two blocks, and somebody takes the wrong one: a and θ of an arm nobody has pressed."""
        self.measured("V1-0002", 1.0)
        self.measured("V1-0001", 2.0)
        self.assertIn("COLLISION_A", self.evaluated("V1-0002")[2], "measured first, and nothing pressed yet")
        self.measured("V1-0001", cases=("tip:1",), run="contact")
        verdict, wrote, said = self.evaluated("V1-0002")
        self.assertEqual((verdict, wrote["summary"]["arm_spec"]), ("pass", None))
        self.assertNotIn("COLLISION_A", said)
        self.assertIn("What ships is reckoned on V1-0001, the arm that is pressed", said)
        self.assertEqual(wrote["parameters"]["other_maps"], ["B6-20261225-2"])

    def test_an_arm_that_hangs_too_low(self):
        """No image may be built for it, so its evaluation does not pass. With a second arm the smaller hang ships, and that one may."""
        self.measured("V1-0001", 4.0)
        verdict, wrote, said = self.evaluated("V1-0001")
        self.assertEqual((verdict, wrote["summary"]["arm_spec"]), ("fail", None))
        self.assertRegex(wrote["summary"]["failures"][0], r"^joint 2 hangs \d\.\d times as far as designed, 2\.88 is the most")
        self.assertNotIn("COLLISION_A", said)
        self.measured("V1-0002", 1.0)
        self.assertEqual(self.evaluated("V1-0001")[0], "pass")

    def test_one_arm_alone(self):
        self.measured("V1-0001")
        _verdict, wrote, said = self.evaluated("V1-0001")
        self.assertEqual(wrote["summary"]["arms"], ["V1-0001"])
        self.assertIn("before the first school gets the stop, the load maps of a second arm", said)

    def test_a_second_arm_that_is_not_whole_is_said(self):
        self.measured("V1-0001", 2.0)
        self.measured("V1-0002", 1.0, cases=("0.3:1",))
        _verdict, wrote, said = self.evaluated("V1-0001")
        self.assertIn("V1-0002 is not compared: 1 of 2 blocks of its maps are missing", said)
        self.assertEqual(wrote["summary"]["arms"], ["V1-0001"])
        self.assertAlmostEqual(wrote["summary"]["joints"]["3"]["hang"], 2 * TRUE.hang[2], delta=0.004)

    def test_a_stop_that_trips_on_the_second_arm(self):
        self.measured("V1-0001")
        self.measured("V1-0002", outliers=40)
        verdict, wrote, _said = self.evaluated("V1-0001")
        self.assertEqual((verdict, wrote["summary"]["arm_spec"]), ("fail", None))
        self.assertRegex(wrote["summary"]["failures"][0], r"^B6-20261225-2: the proposed model trips \d+ time\(s\) with nothing touched")


class WhoseNumbers(unittest.TestCase):
    def test_every_rule_it_judges_by_is_in_the_word_for_them(self):
        """A half hour belongs to the stop it ran with: another gate, debounce or weight of a link is another stop. Not so the name of the records, nor the modes."""
        same = {"COLLISION_FIT_RECORD": "B6-20270101-1", "COLLISION_SCOPE_COMPILED": ("teleop", "program")}
        names = [name for name in vars(spec) if name.startswith(("COLLISION_", "GRAVITY_", "HANG_"))]
        self.assertGreater(len(names), 20)
        for name in names:
            with self.subTest(name=name), mock.patch.object(spec, name, same.get(name, "another")):
                self.assertEqual(trips.numbers_of(spec) == b6.STOP_NUMBERS, name in same)


class ATripNobodyAskedFor(unittest.TestCase):
    def ran(self, trips_in, stops=False):
        """``run_cases`` over two cases; the stop trips in ``trips_in`` („one:1“, or „between:1“ on the way back from it)."""
        arm = hat_arm.HatArm(lambda: None, say=lambda _text: None)
        arm.link, arm.run, arm.rest_failures = object(), lambda *_a, **_kw: False, lambda: []
        event = {"joint_mask": 0x04, "data": [0, 150, 0, 0]}                    # r3 in the lower half of the second word

        def here(place):
            if place == trips_in:
                arm.trips.append(trips.Trip(event, None))
                if stops:
                    raise hat_arm.BenchStop("the glide was refused: latched")
        at = []

        def one(case):
            at.append(case)
            here(f"one:{case}")
            return {}, [], []
        summary, _rows = hat_arm.run_cases(arm, ["1", "2"], one, lambda: here(f"between:{at[-1]}"))
        return summary["failures"]

    def test_it_is_named_where_it_came(self):
        for place, stops, begins in (("one:1", False, ["1: "]), ("one:2", True, ["2: ", "2: the glide"]), ("between:1", False, ["after 1: "]),
                                     ("between:1", True, ["after 1: ", "after 1: the glide"]), ("nowhere", False, [])):
            with self.subTest(place=place, stops=stops):
                said = self.ran(place, stops)
                self.assertEqual(len(said), len(begins), said)
                for text, begin in zip(said, begins):
                    self.assertTrue(text.startswith(begin), said)
                if said:
                    self.assertIn("the board's collision stop tripped: joint 3 (+150", said[0])


class Programs(unittest.TestCase):
    def test_nothing_is_opened_without_the_bench_flag(self):
        opened = AssertionError("opened")
        with mock.patch.object(hat_link, "open_port", side_effect=opened), mock.patch.object(pair, "session", side_effect=opened):
            for run in b6.RUNS:
                with self.subTest(run=run), self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
                    b6.main([run, "--port", "COM99"])
                self.assertEqual(str(ctx.exception), bench_bus.BENCH_FLAG_REFUSAL)

    def test_the_cases(self):
        self.assertEqual((len(b6.CASES), len(b6.CONTACT_CASES)), (15, 9))
        self.assertEqual(b6.parse_args(["contact", "--port", "x", "--arm-serial", "V1-1"]).cases, list(b6.CONTACT_CASES))
        self.assertEqual(b6.parse_args(["touch", "--port", "x", "--arm-serial", "V1-1", "--cases", "1.0,0.1"]).cases, ["0.1", "1.0"], "the slowest first, whatever he types")
        for wrong in (["touch", "--cases", "2.0"], ["maps", "--cases", "tip:1"], ["contact", "--cases", "0.3:1"], ["soak", "--cases", "0.3:1"]):
            with self.subTest(wrong), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                b6.parse_args([*wrong, "--port", "x", "--arm-serial", "V1-1"])


if __name__ == "__main__":
    unittest.main()
