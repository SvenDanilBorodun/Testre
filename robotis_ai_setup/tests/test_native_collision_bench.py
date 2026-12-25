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
import io
import math
import os
import random
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from native_bench_arms import SHAPES, ArmCase, S, fs, ticks_per_nm, v1  # noqa: E402 - first: the packages on the path
from native_bench_hat import ImagePort, SimClock  # noqa: E402
from native_bench_pair import PairCase, SimPair, busy  # noqa: E402
from native_bench_play import LOW  # noqa: E402
from native_collision_arms import RIGHT_WEIGHTS, OnSomething, checkout, hangs  # noqa: E402
from test_native_collision import FIT  # noqa: E402

import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
import b6_poses  # noqa: E402
import shoulder_load  # noqa: E402
import vr_checks  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402
from lib import announce, bench_bus, driver_ast, gravity, hat_arm, hat_link, pair, record, records  # noqa: E402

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
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03)
        self.assertEqual({row["theta"] for row in got["joints"].values()}, {b6_fit.FLOOR}, "6 × 3 < the floor 100")
        got = b6_fit.fit([self.rows], omega0_rad_s=0.03, floor=5.0)
        for row in got["joints"].values():
            self.assertAlmostEqual(row["theta"], round(6.0 * row["rest"]["sigma"], 1), delta=0.11)
        self.assertEqual(got["failures"], [], "6 σ clears the noise's largest run at rest")

    def test_a_theta_a_run_at_rest_reaches_fails(self):
        got = b6_fit.fit([synthetic_rows(6000, outliers=40)], omega0_rad_s=0.03)
        self.assertTrue(any(f.startswith("joint 3:") and "fitted" in f for f in got["failures"]), got["failures"])

    def test_a_lone_spike_cannot_trip_and_does_not_fail(self):
        # A single cycle beyond θ is no trip (15 in a row are): every 50th cycle +400 on joint 3 at rest passes, which
        # a rule on single residuals (θ ≥ 1.1 × the largest) would fail.
        got = b6_fit.fit([synthetic_rows(6000, spikes=50)], omega0_rad_s=0.03)
        row = got["joints"]["3"]
        self.assertGreater(b6_fit.MAX_MARGIN * row["rest"]["max_abs"], row["theta"], "the single-sample rule fails")
        self.assertEqual(got["failures"], [])
        self.assertLess(row["sliding"]["window_min_abs"], row["theta"] / 1.1)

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
        docs = records.load(args.records_dir)
        self.assertEqual(records.damaged(args.records_dir), [])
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
        """The slowest speed, all five blocks, with a real arm's restless numbers in every cell."""
        r = random.Random(3)
        seconds = sum(b6.moves_of(case)[1][0][-1][1] + b6.HOLD_S * len(b6.BLOCKS[0]) + 0.3 * 41 for case in b6.CASES if case.startswith("0.3:"))
        rows = [[k * 10_000, k // 700, 0, 1, 0, 63, 0, 24, *(r.randint(1000, 1003) + k // 9 % 2000 for _ in range(6)), *(r.randint(-60, 60) for _ in range(6)),
                 *(r.randint(150, 200) for _ in range(6)), *[0] * 6, *[1000 + k // 9 % 2000] * 6] for k in range(int(seconds * 100))]
        self.assertLess(len(record.csv_gz(b6.STATE_COLUMNS, rows)), 0.95 * record.MAX_RAW_BYTES)

    def test_a_record_a_speed(self):
        verdict, _doc = self.play("maps", v1(), cases=["0.8:1", "1.6:1"], records_dir=(folder := self.tmp()))
        self.assertEqual(verdict, "no_bar")
        docs = [d for d in records.load(folder) if d["gate"] == "B6"]
        self.assertEqual([list(d["summary"]["cases"]) for d in docs], [["0.8:1"], ["1.6:1"]])
        self.assertEqual(docs[0]["summary"]["not_run"], {f"0.8:{k}": "not asked for" for k in range(2, 6)})
        self.assertEqual(sum("Type limp" in q for q in self.asked), 1, "one session")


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
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, **self.press())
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
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, cases=["tip:1", "forearm:1"], **self.press())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("fail", ["tip:1: 21 N at the claw's tip, 15 is the most"]), "the bar is the claw's")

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
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, cases=["tip:1"], hand=presses["hand"], answer=answer)
        self.assertEqual((verdict, said_before, doc["summary"]["failures"]), ("no_bar", [False], []))

    def test_it_gave_way_and_the_gauge_shows_nothing(self):
        self.force = "0"
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, cases=["forearm:1"], **self.press())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("fail", [f"forearm:1: {b6.UNTOUCHED}"]))

    def test_nobody_pressed(self):
        self.pressed = "n"
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, cases=["tip:1"], **self.press(permille=0))
        self.assertEqual((verdict, doc["summary"]["not_run"]["tip:1"]), ("no_bar", "it was not pressed"), "that is no fault of the board")

    def test_a_board_that_never_trips(self):
        core, = self.broken_cores([[("collision.c", "if (c->count[j] >= DEBOUNCE)", "if (c->count[j] >= 200)")]], S.BENCH)
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, core=core, cases=["tip:1"], **self.press())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("fail", ["tip:1: pressed, and it did not trip"]))

    def test_a_board_that_trips_by_itself(self):
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, cases=["tip:1"], **self.press(unasked=True))
        self.assertEqual(verdict, "fail")
        self.assertIn("the board's collision stop tripped: joint 2 (+4", doc["summary"]["failures"][0])
        self.assertFalse(any("PRESS NOW" in s for s in self.said))

    def test_a_stop_that_is_not_armed_proves_nothing(self):
        """A board that takes the CONFIG and does not arm: without the board's own word every press would be „no trip“ or, worse, never made."""
        core, = self.broken_cores([[("kernel.c", "k->armed = (uint8_t)((scoped || k->tail)", "k->armed = (uint8_t)(k->board_us < 0 && (scoped || k->tail)")]], S.BENCH)
        verdict, doc = self.play("contact", fs.v1_arm(), fitted=True, core=core, cases=["tip:1"], **self.press())
        self.assertEqual(verdict, "fail")
        self.assertIn("does not say that its collision stop is armed", doc["summary"]["failures"][0])

    def test_not_before_the_model_is_fitted(self):
        verdict, doc = self.play("contact", fs.v1_arm(), **self.press())
        self.assertEqual((verdict, doc), (b6.FIT_FIRST, None))
        self.assertEqual(self.asked, [], "nothing is asked, nothing moves")


class Touch(B6Case):
    """The arm itself comes down onto the gauge, with the physics of ``OnSomething``: the stop looks away while it is led."""
    HEAD_M = 0.14
    THETA = ("COLLISION_THETA = (300.0, 300.0, 300.0, 300.0, 300.0)", "COLLISION_THETA = (100.0, 100.0, 100.0, 100.0, 100.0)")

    def came_down(self, sag=1.0, says="y", head=HEAD_M, **more):
        core, its_spec = checkout(self, FIT, RIGHT_WEIGHTS, hangs(sag), self.THETA)
        bus = OnSomething.arm({"sag": sag}, stiff=20_000.0 if sag >= 1.0 else 2000.0)

        def answer(prompt, arm):
            if "Bring it in from the side" in prompt:
                arm.top, arm.peak = head, 0.0
            return f"{arm.peak:.2f}" if "in newtons" in prompt else says if "(y/n)" in prompt else ""
        with its_spec():
            return self.play("touch", bus, core=core, answer=answer, **more)

    def test_the_arm_comes_down_on_the_gauge(self):
        verdict, doc = self.came_down()
        found = doc["summary"]["cases"]
        self.assertEqual((verdict, doc["summary"]["failures"], list(found)), ("pass", [], ["0.1", "0.3", "1.0"]))
        self.assertTrue(all(n["tripped"] and n["touched"] for n in found.values()))
        self.assertLess(found["0.1"]["force_n"], 6.0)
        self.assertGreater(found["0.3"]["force_n"], 2 * found["0.1"]["force_n"], "it looked away while the goal ran on")
        self.assertLess(found["1.0"]["force_n"], b6.BAR_FORCE_N)
        self.assertAlmostEqual(found["0.1"]["looked_away_ms"], 150.0, delta=40.0, msg="slow enough: judged at once, the debounce and no more")
        self.assertGreater(found["0.3"]["looked_away_ms"], 600.0)
        self.assertLess(max(abs(n["sank_cm"]) for n in found.values()), 1.0)
        self.assertEqual(sum("Type down" in q for q in self.asked), 3, "each with a word of its own, after his hands were there")
        self.assertEqual(sum("Type home" in q for q in self.asked), 3)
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


def visiting(t):
    """A hand that moves the arm for a second and a half and lets it rest for one."""
    whole, part = divmod(t, 2.5)
    return busy(3.0 + 1.5 * whole + min(part, 1.5))


class HalfHour(PairCase):
    """The soak, on the arm link; half a minute here."""

    def soak(self, hand=visiting, defines=(FITTED,), press_at=None, fitted=True, gate="B6", **more):
        sim = SimPair(hand, sb_kw={"defines": defines})
        parsed = b6.parse_args(["soak", "--bench", "--arm-serial", "V1-TEST", "--records-dir", self.tmp(), "--gate", gate])
        vars(parsed).update(dict({"minutes": 0.5}, **more))
        if press_at is not None:
            step, bus = sim.rig.step, sim.rig.bus

            def pressed():
                since = 0.0 if sim.began is None else sim.rig.now_s() - sim.began
                bus.set_external_load(2, 400.0 if press_at < since < press_at + 0.6 else 0.0)
                step()
            sim.rig.step = sim.rig.engine._pump = pressed                       # noqa: SLF001
        program = types.SimpleNamespace(run=b6.run_soak, GATE=gate)
        with mock.patch.object(spec, "COLLISION_FIT_RECORD", FIT_RECORD if fitted else None):
            return self.on_pair(program, sim=sim, args=parsed)

    def test_nothing_touched(self):
        verdict, doc, said = self.soak()
        self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"]["false_trips"]), ("pass", [], 0), said[-1])
        self.assertGreater(doc["summary"]["armed_share"], 0.99)
        self.assertGreater(doc["summary"]["came_to_rest"], 5)
        self.assertEqual((doc["parameters"]["run"], doc["parameters"]["collision_stop"]), ("soak", "TELEOP, by its fit"))
        self.assertAlmostEqual(len(b6_fit.rows_of(doc, "soak_states")), doc["summary"]["samples"] / 2, delta=1)
        free, _pressed, _missing = b6_fit.collected([doc], "V1-TEST")
        self.assertAlmostEqual(len(free[doc["record_id"]]), doc["summary"]["samples"], delta=2)

    def test_every_trip_is_counted_and_it_goes_on(self):
        verdict, doc, said = self.soak(press_at=6.7)                    # seven seconds after every start, while the arm rests
        self.assertEqual((verdict, doc["summary"]["false_trips"], doc["summary"]["failures"]), ("fail", 4, ["4 false trip(s): nothing touched the arm"]))
        self.assertEqual(doc["summary"]["trips"][0]["joint_mask"], 0x02)
        self.assertAlmostEqual(doc["summary"]["trips"][0]["residuals"][1], 400, delta=3)
        self.assertEqual(sum("Type follow" in s for s in said), 5, "the arm moves to the leader again only after a word of its own")
        self.assertAlmostEqual(doc["summary"]["soaked_s"], 30.0, delta=1.5)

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
        return verdict, records.load(folder)[-1], "\n".join(said)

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
        self.assertRegex(said, r"Were it to judge joints that move, too \(it does not\), θ would have to be, up to 0\.3 rad/s, 1 rad/s, 5 rad/s: joint 1 ")

    def test_without_maps_there_is_nothing_to_reckon(self):
        folder = self.tmp()
        args = b6_fit.parse_args(["--arm-serial", "V1-TEST", "--records-dir", folder])
        said = []
        self.assertEqual(b6_fit.run(args, "2026-12-25T01:00:00Z", say=said.append), "stopped")
        self.assertIn("First the load maps", said[-1])


class ATripNobodyAskedFor(unittest.TestCase):
    def ran(self, trips_in, stops=False):
        """``run_cases`` over two cases; the stop trips in ``trips_in`` („one:1“, or „between:1“ on the way back from it)."""
        arm = types.SimpleNamespace(trips=[], say=lambda _text: None, link=object(), rest_failures=lambda: [], ended=None)
        event = {"joint_mask": 0x04, "data": [0, 150, 0, 0]}                    # r3 in the lower half of the second word

        def here(place):
            if place == trips_in:
                arm.trips.append(event)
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
