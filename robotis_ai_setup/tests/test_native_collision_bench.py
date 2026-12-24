# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6's tools (spec B, B16; appendix proofs B6, X11): ``b6_fit.py`` recovers known model terms from seeded
data — a and d from the cycles at rest —, proposes θ by the spec's rule and fails a θ that a collision-free run of 15
cycles at rest would reach, on the fitted and on the held-out cycles; it leaves out the cycles with a status bit,
refuses a contact record as fit data and replays its proposal on the board's detector. ``b6_collision.py``'s maps and
contact runs work end to end against the firmware core with the kernel (the soft board on the simulated V1, through a
pyserial-shaped port on its own clock) and its soak against the arm link and the leader (the teleop rig): the map
poses keep every glide above the table, clear of the arm itself and within the servos' load, a protection bit stops
the maps run, a board of another arm spec is refused, a run ended early writes a partial record, and the fit of a
maps record finds the simulator's own load model. What the bench itself must show — the real servos' terms, the
trip force, 30 minutes without a false trip — is the owner's record.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import io
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
for _p in (_BENCH, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
import hostbuild  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import bench_bus, hat_link, record  # noqa: E402

try:
    import numpy
except ImportError:
    numpy = None

TRUE = model.Model(a=(340.0, 230.0, -190.0, 310.0, 340.0), b=(9.0, -14.0, 22.0, 6.0, -11.0),
                   c=(3.0, -5.0, 8.0, 1.5, -2.5), d=(-4.0, 18.0, -12.0, 6.5, 2.0), theta=(300.0,) * 5,
                   omega0_steps=(19,) * 5)                          # ω0 = 0.03 rad/s (⌊0.03 / RAD_PER_TICK⌋ = 19)
GATE = model.GATE_STEPS
# Poses 167 and 168 (joints 1–5, rad) of the default 200 map poses as they come without the self-collision rule (the
# verifier's re-check): within the load ceiling and 43.7 mm above the table, but at pose 168 the product's box model
# has the arm meet itself (−3.1 mm).
SELF_COLLIDING_GLIDE = ((-0.010451, 1.662447, 2.421908, -1.675898, -1.007847),
                        (-0.620821, 0.257867, 0.917351, -1.696601, 1.323489))


def need_numpy(test):
    """The map poses judge self-collision with the product's box model (numpy): CI's native-tests installs numpy;
    without it a workstation skips and GitHub Actions fails (the rule of hostbuild.need_compiler, review CI-20)."""
    if numpy is not None:
        return
    if os.environ.get("GITHUB_ACTIONS"):
        test.fail("numpy is missing: the map poses are not checked")
    test.skipTest("numpy is not installed here")


@functools.lru_cache(maxsize=None)
def map_poses(count):
    return tuple(b6.map_poses(count))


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
        rows.append({"t_us": k * 10_000, "missed": 0, "torque_mask": 0x3F, "pose": 0, "speed": 0, "phase": 0,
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
                    "COLLISION_OMEGA0_RAD_S"):
            self.assertEqual(len(names[key]), 5)
            self.assertTrue(all(isinstance(v, float) and math.isfinite(v) for v in names[key]))


class BoardResiduals(unittest.TestCase):
    def test_the_residual_table_is_what_the_board_judges(self):
        # Joint 4's reply missed: the board still judges joints 1, 2, 3 and 5 (joint 4's position one cycle old) and
        # pauses joint 4, so the table carries their residuals and None for joint 4 alone.
        f = {"pos": [2048, 2465, 2465, 2048, 2048, 2635], "vel": [0] * 6, "load": [0, 190, -451, -140, 0, 0],
             "status": [0] * 6, "torque_mask": 0x3F, "missed_mask": 0}
        rows = b6.residuals([((0, 0, 0), f), ((0, 0, 0), f), ((0, 0, 0), dict(f, missed_mask=0x08))])
        self.assertEqual([r is None for r in rows[2][2]], [False, False, False, True, False])
        self.assertAlmostEqual(rows[2][2][1], rows[1][2][1], delta=1e-9)


class MapPoses(unittest.TestCase):
    """The default map poses (seeded: ``map_poses(16)``'s first 15 are those of ``--poses 200``, its last one also
    glides back to HOME; the slow maps run below drives the same list) and their glides, the last one back to HOME
    included: above the table, clear of the arm itself, within the servos' load."""

    def setUp(self):
        need_numpy(self)

    def test_every_glide_is_clear_and_within_the_load(self):
        fg = b6.driver_ast.load_geometry()
        arm = b6.self_collision_model()
        poses = map_poses(16)
        self.assertEqual(poses[0], b6.HOME)
        self.assertNotIn(b6.OBSERVATION, poses, "above 95 % of the ceiling until the V1 mass update")
        for q in poses:
            self.assertLessEqual(b6.load_fraction(q), b6.MAPS_POSE_FRACTION, "a held pose keeps 5 % below the ceiling")
        self.assertEqual(tuple(b6.map_poses(8))[:7], poses[:7], "seeded: every count starts with the same poses")
        for a, b in zip(poses, poses[1:] + poses[:1]):
            with self.subTest(glide=(poses.index(a), poses.index(b))):
                self.assertGreaterEqual(fg.swept_lowest_z(list(a[:5]), list(b[:5]), fg.V1), b6.FLOOR_CLEARANCE_M)
                self.assertGreater(arm.swept_self_clearance(list(a[:5]), list(b[:5])), 0.0, "no self-collision")
                # an independent sampling, five times finer: no joint asked for more than 60 % of Max_Torque_Limit
                n = max(1, math.ceil(max(abs(y - x) for x, y in zip(a[:5], b[:5])) / 0.002))
                for k in range(n + 1):
                    q = [x + (y - x) * k / n for x, y in zip(a[:5], b[:5])]
                    tau = model.gravity_tau(q)
                    for j in range(5):
                        load = abs(model.predicted_load(model.COMPILED, j, tau[j], 0))
                        self.assertLessEqual(load, b6.MAPS_LOAD_FRACTION * spec.MAX_TORQUE_EXPECTED[j])

    def test_a_glide_through_the_arm_itself_is_refused(self):
        # Only the self-collision rule refuses this glide (it passes the load ceiling and the table): removing the rule
        # fails here, the default pose list's own glides above never meet it.
        a, b = SELF_COLLIDING_GLIDE
        fg = b6.driver_ast.load_geometry()
        arm = b6.self_collision_model()
        self.assertLessEqual(b6.glide_load_fraction(a, b), b6.MAPS_LOAD_FRACTION)
        self.assertGreaterEqual(fg.swept_lowest_z(list(a), list(b), fg.V1), b6.FLOOR_CLEARANCE_M)
        self.assertLess(arm.swept_self_clearance(list(a), list(b)), -0.003, "the arm meets itself, 3.1 mm deep")
        self.assertFalse(b6.glide_ok(a, b, fg, arm))

    def test_the_ceiling_is_below_the_servos_overload(self):
        # The servo's protection acts above Overload_Torque % of Max_Torque_Limit (80 of 800 here); the ceiling keeps
        # 4/3 of headroom below it.
        for j in range(5):
            overload = spec.OVERLOAD_TORQUE / 100 * spec.MAX_TORQUE_EXPECTED[j]
            self.assertAlmostEqual(overload / (b6.MAPS_LOAD_FRACTION * spec.MAX_TORQUE_EXPECTED[j]), 4 / 3)
        self.assertAlmostEqual(b6.MAPS_POSE_FRACTION, 0.95 * b6.MAPS_LOAD_FRACTION)
        self.assertLessEqual(b6.load_fraction(b6.HOME), b6.MAPS_POSE_FRACTION, "HOME: 451 of 456")
        self.assertGreater(b6.load_fraction(b6.OBSERVATION), b6.MAPS_POSE_FRACTION, "the observation pose: 479")


# ── the capture runs on the soft board ──────────────────────────────────────
def _args(tmp, **extra):
    base = dict(arm_serial="V1-TEST", supply="test", pc_model="test", os_build="test", cpu="test", ram_gb=0,
                power="unknown", image_sha256="", notes="", records_dir=tmp, gate="B6", camera_mounted="none")
    base.update(extra)
    return argparse.Namespace(**base)


class OnTheSoftBoard(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.tmp = tempfile.mkdtemp(prefix="b6-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.sb = S.SoftBoard(fs.v1_arm(present=HOME), variant=2)
        self.addCleanup(self.sb.close)
        self.sb.run_cycles(2)
        clock = lambda: self.sb.now_us / 1e6  # noqa: E731
        self.link = hat_link.HatLink(S.SoftBoardSerial(self.sb, timeout=0.02), clock=clock)
        self.board = b6.Board(self.link, clock=clock)
        self.ack = self.board.hello()

    def maps_record(self, poses, speeds=(0.8, 1.6), hold_s=0.6):
        summary = b6.run_maps(self.board, poses, speeds=speeds, hold_s=hold_s, say=lambda _t: None)
        folder = b6.write(_args(self.tmp), "2026-12-14T00:00:00Z", self.ack, "maps", summary, {"collision_events": 0},
                          {"states": (b6.STATE_COLUMNS, b6.state_rows(self.board.states)),
                           "health": (b6.HEALTH_COLUMNS, b6.health_rows(self.board.healths))}, {"poses": len(poses)})
        return summary, folder

    def test_maps_and_their_fit(self):
        need_numpy(self)
        summary, folder = self.maps_record(map_poses(5))
        self.assertEqual(summary["failures"], [])
        self.assertEqual(summary["collision_events"], 0, "maps never arm the stop")
        self.assertGreater(summary["healths"], 10, "Present_Current beside the load")
        rest = summary["residual_of_the_board_model"]
        for j in ("2", "3", "4"):
            self.assertLess(rest[j]["rest"]["max_abs"], 2.0, "the simulator's load is the design model")
        self.assertEqual(record.verify_record_folder(folder), [])
        record_id, rows = b6_fit.fit_rows(folder)
        self.assertTrue(record_id.startswith("B6-20261214-"))
        with mock.patch.object(b6_fit, "MIN_CYCLES", 50):
            got = b6_fit.fit([rows])
        for j, gain in ((2, 204.0), (3, 204.0), (4, 340.0)):
            with self.subTest(joint=j):
                self.assertAlmostEqual(got["joints"][str(j)]["a"], gain, delta=gain * 0.02,
                                       msg="the simulator's load per N·m")
                self.assertLess(abs(got["joints"][str(j)]["d"]), 2.0)

    def test_the_default_slow_maps_run_sets_no_protection_bit(self):
        # The default poses at the slowest speed with the default hold (the longest time at a pose's load): no servo
        # reports a protection bit, the run passes.
        need_numpy(self)
        summary = b6.run_maps(self.board, map_poses(16), speeds=b6.SPEEDS_RAD_S[:1], say=lambda _t: None)
        self.assertEqual(b6.protection(self.board.states), None)
        self.assertEqual((summary["failures"], summary["protection"], summary["partial"]), ([], None, None))

    def test_a_protection_bit_stops_the_maps_run(self):
        # Servo 3 reports its overload bit as the second glide begins (in the read before its TRAJ, still at pose 1):
        # the run stops there, no TRAJ goes out, the arm is torqued off and the run fails, naming the joint.
        need_numpy(self)

        def say(text):
            if text.startswith("speed 0.8 rad/s: pose 2/"):
                self.sb.bus.force_status_bits(3, 0x20)
            said.append(text)

        said = []
        summary = b6.run_maps(self.board, map_poses(5), speeds=(0.8,), hold_s=0.6, say=say)
        self.assertFalse(any(t.startswith("speed 0.8 rad/s: pose 3/") for t in said), "no further glide")
        self.assertFalse(any(tags == (1, 0, b6.PHASES["glide"]) for tags, _f in self.board.states), "no TRAJ to pose 2")
        self.assertEqual([self.sb.bus.torque(sid) for sid in spec.SERVO_IDS], [0] * 6, "torqued off")
        self.assertTrue(any(t.startswith("PROTECTION: servo 3") for t in said))
        self.assertEqual(summary["protection"]["joint"], 3)
        self.assertTrue(summary["failures"][0].startswith("joint 3: status 0x20 (the servo's protection) at pose 1"),
                        summary["failures"])

    def test_a_maps_run_ended_early_writes_a_partial_record(self):
        need_numpy(self)

        def say(text):
            if text.startswith("speed 0.8 rad/s: pose 3/"):
                raise KeyboardInterrupt

        with contextlib.redirect_stderr(io.StringIO()):
            summary = b6.run_maps(self.board, map_poses(5), speeds=(0.8,), hold_s=0.3, say=say)
        self.assertEqual(summary["partial"], "KeyboardInterrupt: ")
        self.assertTrue(summary["failures"][0].startswith("partial: the run ended early"))
        self.assertGreater(summary["states"], 100, "what was recorded until then")
        folder = b6.write(_args(self.tmp), "2026-12-14T00:00:00Z", self.ack, "maps", summary, {"collision_events": 0},
                          {"states": (b6.STATE_COLUMNS, b6.state_rows(self.board.states))}, {"poses": 5})
        doc = record.read_record(folder)
        self.assertEqual((doc["verdict_by_script"], doc["summary"]["partial"]), ("fail", "KeyboardInterrupt: "))

    def test_a_start_pose_the_first_glide_would_overload_is_refused(self):
        # Joints 2 and 3 near +π (gravity asks joint 2 for 826 of 1000): the glide from there to HOME breaks the map's
        # load ceiling, so the run refuses before anything moves, with the operator's sentence.
        need_numpy(self)
        pose = list(HOME)
        pose[1] = pose[2] = 3967
        sb = S.SoftBoard(fs.v1_arm(present=pose), variant=2)
        self.addCleanup(sb.close)
        sb.run_cycles(2)
        clock = lambda: sb.now_us / 1e6  # noqa: E731
        board = b6.Board(hat_link.HatLink(S.SoftBoardSerial(sb, timeout=0.02), clock=clock), clock=clock)
        board.hello()
        with self.assertRaises(b6.StartRefused) as ctx:
            b6.run_maps(board, map_poses(5), speeds=(0.8,), hold_s=0.3, say=lambda _t: None)
        self.assertIn("bring the arm near HOME by hand", str(ctx.exception))
        self.assertEqual([sb.bus.torque(sid) for sid in spec.SERVO_IDS], [0] * 6, "never energised")
        self.assertFalse(any(f["kernel_state"] == S.STATE["moving"] for _t, f in board.states), "no TRAJ")

    def test_a_board_of_another_arm_spec_is_refused(self):
        board = b6.Board(self.link, clock=lambda: self.sb.now_us / 1e6)
        with mock.patch.object(spec, "ARM_SPEC_HASH", bytes(8)):
            with self.assertRaises(RuntimeError) as ctx:
                board.hello()
        self.assertIn("another arm spec", str(ctx.exception))

    def contact_record(self, points=b6.CONTACT_POINTS[:2]):
        def say(text):
            if text.startswith("Press"):
                self.sb.bus.set_external_load(3 if "forearm" in text else 2, 400.0)

        def ask(_prompt):
            for sid in (2, 3):
                self.sb.bus.set_external_load(sid, 0.0)
            return "12,5"

        result, trials = b6.run_contact(self.board, points=points, repeats=1, ask=ask, say=say)
        folder = b6.write(_args(self.tmp), "2026-12-14T00:00:00Z", self.ack, "contact", result,
                          {"claw_force_n_at_most": b6.BAR_FORCE_N},
                          {"states": (b6.STATE_COLUMNS, b6.state_rows(self.board.states))}, {"poses": 0})
        return result, trials, folder

    def test_contact_trips_and_records_the_force_and_latency(self):
        result, trials, _folder = self.contact_record()
        self.assertEqual([t["tripped"] for t in trials], [True, True])
        self.assertEqual([t["joint_mask"] for t in trials], [0x02, 0x04])
        for t in trials:
            self.assertEqual(t["force_n"], 12.5)
            self.assertAlmostEqual(t["latency_ms"], (spec.COLLISION_DEBOUNCE_CYCLES - 1) * 10, delta=10,
                                   msg="the 15th candidate trips: 14 cycles after the first")
        self.assertAlmostEqual(trials[0]["residuals"][1], 400, delta=3)
        self.assertEqual(result["failures"], [])
        self.assertTrue(b6.judge_contact([{**trials[0], "force_n": 15.5}])["failures"][0].endswith("15.5 N > 15.0 N"))

    def test_the_force_is_asked_again_and_never_after_the_board_let_go(self):
        """The arm holds the gauge while the question waits: it says that the arm falls limp by itself (the board's 300 s
        without a word), an answer that is no number is asked for again, and one that came later ends the run."""
        asked = []

        def answers(*said, after_s=0):
            left = list(said)

            def ask(prompt):
                asked.append(prompt)
                self.sb.bus.set_external_load(2, 0.0)
                self.sb.clock.advance(int(after_s * 1e6))
                return left.pop(0)
            return ask

        def press(text):
            if text.startswith("Press"):
                self.sb.bus.set_external_load(2, 400.0)

        _result, trials = b6.run_contact(self.board, points=b6.CONTACT_POINTS[:1], repeats=1,
                                         ask=answers("", "12 N", "12,5"), say=press)
        self.assertEqual(([t["force_n"] for t in trials], len(asked)), ([12.5], 3))
        self.assertTrue(all("falls limp by itself in 5 minutes" in q for q in asked))
        with self.assertRaisesRegex(RuntimeError, "it is limp"):
            b6.run_contact(self.board, points=b6.CONTACT_POINTS[:1], repeats=1, ask=answers("12", after_s=301), say=press)

    def test_a_contact_record_is_no_fit_data(self):
        _result, _trials, folder = self.contact_record(points=b6.CONTACT_POINTS[:1])
        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stdout(io.StringIO()):
            b6_fit.main([folder, "--records-dir", self.tmp])
        self.assertIn("no fit data", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx:
            b6_fit.fit_rows(folder)
        self.assertIn("a contact record goes to --contact", str(ctx.exception))


class TheProposalReplayed(unittest.TestCase):
    """The fit's proposal on the board's own detector: over a soft-board maps record it never trips, over a contact
    record it trips in each pressed trial; a θ above the press misses them and fails."""

    def test_the_proposal_on_the_records(self):
        hostbuild.need_compiler(self)
        need_numpy(self)
        tmp = tempfile.mkdtemp(prefix="b6-replay-")
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        folders = {}
        for run in ("maps", "contact"):
            case = OnTheSoftBoard(methodName="test_maps_and_their_fit")
            case.setUp()
            self.addCleanup(case.doCleanups)
            case.tmp = tmp
            folders[run] = (case.maps_record(map_poses(5))[1] if run == "maps" else case.contact_record()[2])
        for floor, passes in ((b6_fit.FLOOR, True), (1000.0, False)):
            with self.subTest(floor=floor), mock.patch.object(b6_fit, "MIN_CYCLES", 50), \
                    contextlib.redirect_stdout(io.StringIO()) as out:
                code = b6_fit.main([folders["maps"], "--contact", folders["contact"], "--floor", str(floor),
                                    "--records-dir", tmp])
            folder = out.getvalue().strip().splitlines()[-1].split("record: ")[1]
            replay = record.read_record(folder)["summary"]["replay"]
            self.assertEqual(list(replay["collision_free"].values()), [0], "nothing touched: no trip")
            self.assertEqual(set(replay["contact"].values()), {passes}, replay)
            self.assertEqual(code, 0 if passes else 1)


class TheEnd(unittest.TestCase):
    def test_a_failed_torque_off_is_tried_again_and_said_in_capitals(self):
        class Dead:
            calls = 0

            def heartbeat(self):
                pass

            def command(self, name, fields):
                Dead.calls += 1
                raise RuntimeError(f"{name}: no ACK")

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.assertFalse(b6.torque_off(Dead()))
        self.assertEqual(Dead.calls, 2)
        self.assertIn("TORQUE-OFF FAILED", err.getvalue())

    def test_the_board_ends_limp(self):
        hostbuild.need_compiler(self)
        sb = S.SoftBoard(fs.v1_arm(present=HOME), variant=2)
        self.addCleanup(sb.close)
        sb.run_cycles(2)
        clock = lambda: sb.now_us / 1e6  # noqa: E731
        board = b6.Board(hat_link.HatLink(S.SoftBoardSerial(sb, timeout=0.02), clock=clock), clock=clock)
        board.hello()
        self.assertEqual(board.command("ENERGISE"), "ok")
        self.assertTrue(b6.torque_off(board))
        self.assertEqual([sb.bus.torque(sid) for sid in spec.SERVO_IDS], [0] * 6)


class Soak(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def test_free_teleop_counts_every_trip_and_recovers(self):
        rig = TR.TeleopRig()
        self.addCleanup(rig.close)
        said = []
        pressed = {"at": 1.5, "done": False}
        clock = {"t": 0.0}

        def wait(seconds):
            rig.run_for(seconds)
            clock["t"] += seconds
            if not pressed["done"] and clock["t"] >= pressed["at"]:
                rig.bus.set_external_load(2, 400.0)
                rig.run_for(1.0)
                rig.bus.set_external_load(2, 0.0)
                pressed["done"] = True

        summary, samples = b6.run_soak(rig.engine, wait, minutes=0.1, say=said.append)
        self.assertEqual(summary["false_trips"], 1)
        self.assertEqual(summary["trips"][0]["joint_mask"], 0x02)
        self.assertAlmostEqual(summary["trips"][0]["residuals"][1], 400, delta=3)
        self.assertEqual(summary["failures"], ["1 false trip(s)"])
        self.assertTrue(any(s.startswith("FALSE TRIP") and "Gelenk 2" in s for s in said))
        self.assertEqual(rig.teleop_state(), ("on", "ok"), "teleop activated again")
        rows = b6.sample_rows(samples)
        self.assertEqual(len(rows[0]), len(b6.STATE_COLUMNS))
        self.assertTrue(all(lo - 1 <= r[8 + j] <= hi + 1 for r in rows for j, (lo, hi) in enumerate(spec.WINDOWS)))

    def test_a_quiet_soak_passes(self):
        rig = TR.TeleopRig()
        self.addCleanup(rig.close)
        summary, samples = b6.run_soak(rig.engine, rig.run_for, minutes=0.05, say=lambda _t: None, program=True)
        self.assertEqual((summary["false_trips"], summary["failures"], summary["partial"]), (0, [], None))
        self.assertGreater(len(samples), 200)

    def test_a_soak_ended_early_is_partial(self):
        # Ctrl+C after 2 s of a 6-s soak: the soak ends, its summary and samples are kept, marked partial (a failure).
        rig = TR.TeleopRig()
        self.addCleanup(rig.close)
        soaked = {"waits": 0}

        def wait(seconds):
            if seconds == 1.0:                              # the soak's own seconds (the activation waits 1.3 s)
                soaked["waits"] += 1
                if soaked["waits"] == 3:
                    raise KeyboardInterrupt
            rig.run_for(seconds)

        with contextlib.redirect_stderr(io.StringIO()):
            summary, samples = b6.run_soak(rig.engine, wait, minutes=0.1, say=lambda _t: None)
        self.assertEqual((summary["partial"], summary["soaked_s"]), ("KeyboardInterrupt: ", 2.0))
        self.assertTrue(summary["failures"][0].startswith("partial: the soak ended after 2 of 6 s"))
        self.assertGreater(len(samples), 100, "the samples until then")


class Scripts(unittest.TestCase):
    def test_each_script_starts_and_explains_itself(self):
        for name in ("b6_collision.py", "b6_fit.py"):
            with self.subTest(script=name):
                out = subprocess.run([sys.executable, os.path.join(_BENCH, name), "--help"], capture_output=True,
                                     text=True, timeout=60)
                self.assertEqual(out.returncode, 0, out.stderr)

    def test_the_capture_refuses_without_the_bench_flag_before_opening_anything(self):
        with mock.patch.object(hat_link, "open_port", side_effect=AssertionError("opened")), \
                mock.patch.object(b6, "armlink_in_process", side_effect=AssertionError("opened")):
            for run in ("maps", "contact", "soak"):
                with self.subTest(run=run):
                    with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
                        b6.main([run, "--port", "COM99", "--leader-port", "COM98"])
                    self.assertEqual(str(ctx.exception), bench_bus.BENCH_FLAG_REFUSAL)


if __name__ == "__main__":
    unittest.main()
