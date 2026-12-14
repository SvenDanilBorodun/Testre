# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B6's tools (spec B, B16; appendix proofs B6, X11): ``b6_fit.py`` recovers known model terms from seeded
data and proposes θ by the spec's rule, refusing a θ below the largest collision-free residual at rest;
``b6_collision.py``'s maps and contact runs work end to end against the firmware core with the kernel (the soft board
on the simulated V1, through a pyserial-shaped port on its own clock) and its soak against the arm link and the
leader (the teleop rig); the fit of a maps record finds the simulator's own load model. What the bench itself must
show — the real servos' terms, the trip force, 30 minutes without a false trip — is the owner's record.
"""

from __future__ import annotations

import argparse
import contextlib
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

TRUE = model.Model(a=(340.0, 230.0, -190.0, 310.0, 340.0), b=(9.0, -14.0, 22.0, 6.0, -11.0),
                   c=(3.0, -5.0, 8.0, 1.5, -2.5), d=(-4.0, 18.0, -12.0, 6.5, 2.0), theta=(300.0,) * 5,
                   omega0_steps=(19,) * 5)                          # ω0 = 0.03 rad/s (⌊0.03 / RAD_PER_TICK⌋ = 19)


def synthetic_rows(n, noise=3.0, seed=7, outliers=0):
    """STATE rows of a seeded random walk over the windows, speeds about the gate, loads from TRUE plus noise;
    ``outliers`` cycles at rest carry a systematic +300 on joint 3 (a model error θ must clear)."""
    r = random.Random(seed)
    pos = [2048, 2700, 2600, 2048, 2048, 2635]
    rows = []
    for k in range(n):
        for j in range(5):
            lo, hi = spec.WINDOWS[j]
            pos[j] = max(lo + 50, min(hi - 50, pos[j] + r.randint(-8, 8)))
        vel = [r.choice((0, 0, r.randint(-30, 30), r.randint(-400, 400))) for _ in range(6)]
        tau = model.gravity_tau(model.joint_angles(pos))
        load = [round(model.predicted_load(TRUE, j, tau[j], vel[j]) + r.gauss(0.0, noise)) for j in range(5)] + [0]
        if outliers and k < outliers:
            vel[2] = 0
            load[2] = round(model.predicted_load(TRUE, 2, tau[2], 0)) + 300
        rows.append({"t_us": k * 10_000, "missed": 0, "torque_mask": 0x3F,
                     **{f"pos{j + 1}": pos[j] for j in range(6)}, **{f"vel{j + 1}": vel[j] for j in range(6)},
                     **{f"load{j + 1}": load[j] for j in range(6)}})
    return rows


class Fit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = synthetic_rows(6000)

    def test_recovers_known_terms(self):
        got = b6_fit.fit(self.rows, omega0_rad_s=0.03)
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

    def test_the_omega0_scan_finds_the_friction_edge(self):
        got = b6_fit.fit(self.rows, scan=True)
        self.assertEqual({row["omega0_rad_s"] for row in got["joints"].values()}, {0.03})

    def test_theta_is_k_sigma_or_the_floor(self):
        got = b6_fit.fit(self.rows, omega0_rad_s=0.03)
        self.assertEqual({row["theta"] for row in got["joints"].values()}, {b6_fit.FLOOR}, "6 × 3 < the floor 100")
        got = b6_fit.fit(self.rows, omega0_rad_s=0.03, floor=5.0)
        for row in got["joints"].values():
            self.assertAlmostEqual(row["theta"], round(6.0 * row["rest"]["sigma"], 1), delta=0.11)
        self.assertEqual(got["failures"], [], "6 σ clears the noise's largest value at rest")

    def test_a_theta_below_the_largest_rest_residual_fails(self):
        got = b6_fit.fit(synthetic_rows(6000, outliers=40), omega0_rad_s=0.03)
        self.assertTrue(any(f.startswith("joint 3:") for f in got["failures"]), got["failures"])

    def test_too_few_cycles_are_refused(self):
        with self.assertRaises(ValueError):
            b6_fit.fit(self.rows[:1500])

    def test_the_arm_spec_block(self):
        got = b6_fit.fit(self.rows, omega0_rad_s=0.03)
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

    def test_maps_and_their_fit(self):
        poses = b6.map_poses(5)
        summary = b6.run_maps(self.board, poses, speeds=(0.8, 1.6), hold_s=0.6, say=lambda _t: None)
        self.assertEqual(summary["failures"], [])
        self.assertEqual(summary["collision_events"], 0, "maps never arm the stop")
        self.assertGreater(summary["healths"], 10, "Present_Current beside the load")
        rest = summary["residual_of_the_board_model"]
        for j in ("2", "3", "4"):
            self.assertLess(rest[j]["rest"]["max_abs"], 2.0, "the simulator's load is the design model")
        folder = b6.write(_args(self.tmp), "2026-12-14T00:00:00Z", self.ack, "maps", summary, {"collision_events": 0},
                          {"states": (b6.STATE_COLUMNS, b6.state_rows(self.board.states)),
                           "health": (b6.HEALTH_COLUMNS, b6.health_rows(self.board.healths))}, {"poses": 5})
        self.assertEqual(record.verify_record_folder(folder), [])
        record_id, rows = b6_fit.read_states(folder)
        self.assertTrue(record_id.startswith("B6-20261214-"))
        with mock.patch.object(b6_fit, "MIN_CYCLES", 50):
            got = b6_fit.fit(rows)
        for j, gain in ((2, 204.0), (3, 204.0), (4, 340.0)):
            with self.subTest(joint=j):
                self.assertAlmostEqual(got["joints"][str(j)]["a"], gain, delta=gain * 0.02,
                                       msg="the simulator's load per N·m")
                self.assertLess(abs(got["joints"][str(j)]["d"]), 2.0)

    def test_every_map_glide_stays_clear_of_the_table(self):
        fg = b6.driver_ast.load_geometry()
        poses = b6.map_poses(40)
        self.assertEqual(poses[:2], [b6.HOME, b6.OBSERVATION])
        for a, b in zip(poses, poses[1:]):
            self.assertGreaterEqual(fg.swept_lowest_z(list(a[:5]), list(b[:5]), fg.V1), b6.FLOOR_CLEARANCE_M)
        self.assertEqual(b6.map_poses(40), poses, "seeded")

    def test_contact_trips_and_records_the_force_and_latency(self):
        pressed = []

        def say(text):
            if text.startswith("Press"):
                self.sb.bus.set_external_load(3 if "forearm" in text else 2, 400.0)
                pressed.append(text)

        def ask(_prompt):
            for sid in (2, 3):
                self.sb.bus.set_external_load(sid, 0.0)
            return "12,5"

        result, trials = b6.run_contact(self.board, points=b6.CONTACT_POINTS[:2], repeats=1, ask=ask, say=say)
        self.assertEqual(len(pressed), 2)
        self.assertEqual([t["tripped"] for t in trials], [True, True])
        self.assertEqual([t["joint_mask"] for t in trials], [0x02, 0x04])
        for t in trials:
            self.assertEqual(t["force_n"], 12.5)
            self.assertAlmostEqual(t["latency_ms"], (spec.COLLISION_DEBOUNCE_CYCLES - 1) * 10, delta=10,
                                   msg="the 15th candidate trips: 14 cycles after the first")
        self.assertAlmostEqual(trials[0]["residuals"][1], 400, delta=3)
        self.assertEqual(result["failures"], [])
        self.assertTrue(b6.judge_contact([{**trials[0], "force_n": 15.5}])["failures"][0].endswith("15.5 N > 15.0 N"))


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
        self.assertEqual((summary["false_trips"], summary["failures"]), (0, []))
        self.assertGreater(len(samples), 200)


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
