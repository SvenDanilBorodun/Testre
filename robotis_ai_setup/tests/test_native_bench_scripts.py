# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Phase-1 bench scripts of B02 on the bus simulator (spec B, B02; appendix proofs §2): RG-H1, B2b–d, B7,
B9 and the VR checks run their whole procedure against B06's simulated V1 (or loose servo) on the simulator's
clock, with the operator's answers scripted, and write records that validate. The bars are judged at the bench;
here the procedure, its safety and its arithmetic are.
"""

from __future__ import annotations

import argparse
import ast
import contextlib
import csv
import gzip
import io
import itertools
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
for _p in (_BENCH, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import b2_power  # noqa: E402
import b7_goal_write_autotorque as b7  # noqa: E402
import b9_register_dump as b9  # noqa: E402
import reference_paths  # noqa: E402
import rg_h1_hold_home as rg  # noqa: E402
import vr_checks  # noqa: E402
from edubotics_devboard import arm_cases  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import bench_arm, bench_bus, driver_ast, record  # noqa: E402

SIX = (1, 2, 3, 4, 5, 6)
STARTED = "2026-12-11T09:00:00Z"


def _args(tmp, **extra):
    base = dict(port="sim", arm_serial="V1-SIM", supply="sim", pc_model="sim", os_build="sim", cpu="sim",
                ram_gb=0, power="unknown", notes="", records_dir=tmp, pose=("home", bench_arm.HOME_ARM_RAD),
                payload_g=0.0)
    base.update(extra)
    return argparse.Namespace(**base)


class _Session(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bench_scripts_")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.clock = fs.SimClock()

    def sim_arm(self, present=arm_cases.HOME_TICKS, **kw):
        return fs.v1_arm(state="provisioned", present=present, clock=self.clock, **kw)

    def bus(self, sim, **kw):
        fb = driver_ast.load_bus(self.clock.time_module())
        return bench_bus.open_bus("sim", fb=fb, serial_factory=sim.serial_factory(), **kw)

    def arm(self, sim, **kw):
        return bench_arm.BenchArm(self.bus(sim), time_module=self.clock.time_module(), say=lambda _t: None, **kw)

    def record(self, gate):
        folders = [os.path.join(self.tmp, f) for f in sorted(os.listdir(self.tmp)) if f.startswith(gate + "-")]
        self.assertEqual(len(folders), 1, os.listdir(self.tmp))
        self.assertEqual(record.verify_record_folder(folders[0]), [])
        with open(os.path.join(folders[0], "record.json"), encoding="utf-8") as fh:
            return json.load(fh), folders[0]

    @staticmethod
    def quiet():
        return contextlib.redirect_stdout(io.StringIO())


class Asker:
    """A scripted operator: answers in order, and remembers each prompt with whether the arm was energised."""

    def __init__(self, arm, answers):
        self.arm, self.answers, self.asked = arm, list(answers), []

    def __call__(self, prompt):
        self.asked.append((prompt, bool(self.arm.node._torque_on)))
        return self.answers.pop(0) if self.answers else ""

    def limp_prompts(self):
        return [torqued for prompt, torqued in self.asked if prompt == bench_arm.LIMP_AT_END]


def _torque_writes(sim):
    return [(w.sid, w.data[40 - w.addr]) for w in sim.write_log if w.addr <= 40 < w.addr + len(w.data)]


class PosesAreTheirSources(unittest.TestCase):
    """The bench's poses are the contract's observation pose and the research's hover targets, and HOME and the
    open claw are the driver's."""

    def test_the_poses(self):
        parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
        if parent not in sys.path:
            sys.path.insert(0, parent)
        try:
            from physical_ai_server.workflow import scene_fixture as SF, v1_ik  # noqa: PLC0415
        except ImportError as exc:      # numpy: CI's native-tests installs it
            if os.environ.get("GITHUB_ACTIONS"):
                self.fail(f"the server package does not import: {exc}")
            self.skipTest(str(exc))
        driver = driver_ast.load_driver(driver_ast.load_bus())
        self.assertEqual(bench_arm.HOME_ARM_RAD, tuple(driver["HOME_JOINTS_RAD"]))
        self.assertEqual(bench_arm.CLAW_OPEN_RAD, driver["GRIPPER_OPEN_RAD"])
        self.assertEqual(bench_arm.OBSERVATION_ARM_RAD, tuple(SF.ARM_V1["observe_joints_rad"]))
        solver = v1_ik.V1IKSolver()
        for pose, r, az in ((bench_arm.FAR_REACH_ARM_RAD, 0.34, -30), (bench_arm.HOVER_LEFT_ARM_RAD, 0.156, 75),
                            (bench_arm.HOVER_RIGHT_ARM_RAD, 0.156, -75)):
            with self.subTest(r=r, az=az):
                q = solver.solve((r * math.cos(math.radians(az)), r * math.sin(math.radians(az)),
                                  SF.MAT_THICKNESS_M + 0.075 - SF.LIFT_M), roll=0.0)
                self.assertEqual(pose, tuple(round(v, 4) for v in q))
        self.assertEqual(SF.ARM_V1["zone_outer_m"], 0.34, "the far reach stands on the zone's outer edge")


class RgH1(_Session):
    def test_hold_and_falls_on_the_simulated_v1(self):
        sim = self.sim_arm(present=(2048, 2465, 3011, 2635, 2048, 2635))   # the old upright HOME: a healthy start
        arm = self.arm(sim, tower_kit=True)
        answers = []
        lines = bench_arm.ScriptedLines([[(0.5, "1.6")], [], [(2.0, "1.7")]])
        with self.quiet():
            verdict = rg.run(arm, _args(self.tmp, part="both", hold_s=4.0), STARTED,
                             ask=lambda q: answers.append(q) or "n", lines=lines)
        doc, folder = self.record("RG-H1")
        self.assertEqual(doc["verdict_by_script"], verdict)
        self.assertEqual(doc["gate"], "RG-H1")
        summary = doc["summary"]
        self.assertFalse(summary["interrupted"])
        self.assertGreaterEqual(summary["held_s"], 4.0)
        self.assertEqual(sorted(summary["whole"]), ["2", "3", "4"])
        self.assertEqual(summary["whole"]["3"]["samples"], 4, "one health sample a second")
        self.assertEqual(sorted(summary["fall"]), ["far_reach", "home", "observation"])
        for name, fall in summary["fall"].items():
            with self.subTest(fall=name):
                self.assertNotIn("refused", fall, fall)
                self.assertTrue(fall["torque_off_ok"])
                self.assertIs(fall["touched_tower_kit"], False)
                self.assertIn(fall["expected_fall"], ("forward", "back", "unknown"))
        self.assertEqual(summary["fall"]["home"]["expected_fall"], "forward", "a limp V1 at D49's HOME tips forward")
        self.assertEqual(summary["fall"]["observation"]["expected_fall"], "back")
        raw = {f["path"] for f in doc["raw_files"]}
        self.assertTrue({"raw/hold.csv.gz", "raw/hold_joints.csv.gz", "raw/meter.csv.gz", "raw/fall_home.csv.gz",
                         "raw/fall_observation.csv.gz", "raw/fall_far_reach.csv.gz"} <= raw)
        self.assertEqual(sim.torque(3), 0, "limp at the end")

    def test_ctrl_c_during_the_hold_still_writes_the_record_after_the_torque_off(self):
        sim = self.sim_arm()
        arm = self.arm(sim)

        class Interrupting:
            def __init__(self):
                self.calls = 0

            def drain(self):
                self.calls += 1
                if self.calls == 120:
                    raise KeyboardInterrupt
                return []

        with self.quiet(), self.assertRaises(KeyboardInterrupt):
            rg.run(arm, _args(self.tmp, part="both", hold_s=60.0), STARTED, ask=lambda q: "", lines=Interrupting())
        doc, _folder = self.record("RG-H1")
        self.assertTrue(doc["summary"]["interrupted"])
        self.assertEqual(doc["verdict_by_script"], "fail")
        self.assertTrue(any("held" in f for f in doc["summary"]["failures"]))
        self.assertNotIn("fall", doc["summary"])
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def _refused_start(self, present, tower_kit, claw_dead_zone=None):
        sim = self.sim_arm(present=present)
        if claw_dead_zone is not None:
            sim.servo(6).db = claw_dead_zone
        arm = self.arm(sim, tower_kit=tower_kit)
        asker = Asker(arm, [])
        with self.assertRaises(SystemExit), self.quiet():
            rg.run(arm, _args(self.tmp, part="hold", hold_s=2.0), STARTED, ask=asker,
                   lines=bench_arm.ScriptedLines())
        return [prompt for prompt, _torqued in asker.asked]

    def test_a_joint_left_outside_its_window_is_named(self):
        """A limp claw squeezed 300 ticks below its window, on a servo whose dead zone is 10 ticks: the torque-on
        pulls it in only to 10 ticks outside, beyond the driver's start tolerance (``TOWER_WINDOW_TOLERANCE_TICKS``,
        4), so the tower check cannot judge the glide, and the operator is told which joint and what to do —
        never to lift the arm, which cannot move the claw into its window. (With the factory dead zone of one tick
        the start lies inside the tolerance and the glide is judged; ``PullIn`` measures both.)"""
        prompts = self._refused_start(arm_cases.HOME_TICKS[:5] + (1748,), tower_kit=True, claw_dead_zone=10.0)
        self.assertEqual(len(prompts), rg.GLIDE_ATTEMPTS)
        self.assertIn("the claw reads 10 ticks below its window", prompts[0])
        for prompt in prompts:
            self.assertRegex(prompt, r"the claw reads \d+ ticks below its window")
            self.assertIn("open the claw a little", prompt)
            self.assertNotIn("lift it", prompt)

    def test_a_floor_refusal_still_asks_to_lift_the_arm(self):
        floor = (0.039, 3.023, 0.019, -1.356, 0.554, 0.90)
        prompts = self._refused_start(tuple(2048 + int(round(v / fs.TICK_RAD)) for v in floor), tower_kit=False)
        self.assertTrue(prompts)
        self.assertIn("lift it a little", prompts[0])

    def test_the_judgement(self):
        whole = rg._stats([[0.0, sid, 1, 120, 40, 0, 900.0, 1] for sid in (2, 3, 4)], float("inf"))
        self.assertEqual(rg.judge(whole, 7200.0, 7200.0), [])
        hot = rg._stats([[0.0, 3, 1, 120, 61, 0x20, 1600.0, 0]] + [[0.0, s, 1, 120, 40, 0, 1.0, 1] for s in (2, 4)],
                        float("inf"))
        failures = rg.judge(hot, 7200.0, 7200.0)
        self.assertEqual(len(failures), 4, failures)     # temperature, flags, torque off, current


# Poses the hold must refuse before anything is sent to the arm (an explicit --pose), each for its own reason.
BELOW_JOINT2_LIMIT = (0.0, -0.1, 1.0, -1.1, 0.0)
IN_GOAL_EDGE_MARGIN = (0.0, 1.5708, 3.0, -1.4292, 0.0)       # joint 3 would be commanded 2.944 rad, not 3.0
NEAR_THE_TABLE = (0.0, 1.22, 0.9, -0.7, 0.0)                # a link box 9.7 mm above the table on the way
INTO_THE_TABLE = (0.0, 1.6, 0.9, -0.7, 0.0)                 # 80 mm into it
TOWARD_THE_TOWER = (0.9, 0.0, 1.4155, 0.5674, 0.0)          # the driver's tower check: 80 mm into the column
CLAW_TOWARD_THE_TOWER = (0.21, 0.26, 1.69, -0.43, -0.56)     # refused with the claw open, clear with it closed
SAFE_EXPLICIT = (0.2, 1.3, 2.3, -1.0, 0.3)                  # every check passes it, the tower kit's too


class HoldPose(_Session):
    """C1b (owner 2026-12-14): ``--pose`` holds HOME (the default), the stretched preset or five joint values;
    ``--payload-g`` names the grams taped at the fingertip. The preset is recomputed from its rule and the CAD
    weight calculation, every pose is judged before anything is sent to the arm, and the record carries both."""

    BASE = ["--bench", "--port", "COM7"]

    def test_the_arguments(self):
        args = rg.parse_args(self.BASE)
        self.assertEqual((args.pose, args.payload_g), (("home", bench_arm.HOME_ARM_RAD), 0.0))
        args = rg.parse_args(self.BASE + ["--part", "hold", "--pose", "stretched", "--payload-g", "50"])
        self.assertEqual((args.pose, args.payload_g), (("stretched", rg.STRETCHED_ARM_RAD), 50.0))
        self.assertEqual(rg.parse_args(self.BASE + ["--part", "fall"]).pose[0], "home")
        for words in (["0", "1.2", "2.0", "-0.8", "0"], ["0,1.2,2.0,-0.8,0"]):
            with self.subTest(words=words):
                self.assertEqual(rg.parse_args(self.BASE + ["--pose", *words]).pose,
                                 ("explicit", (0.0, 1.2, 2.0, -0.8, 0.0)))
        for bad in (["--pose", "upright"], ["--pose", "0", "1", "2", "3"], ["--pose", "0", "1", "2", "3", "4", "5"],
                    ["--pose", "0", "1", "nan", "3", "4"], ["--pose", "home", "stretched"], ["--payload-g", "-5"],
                    ["--payload-g", "inf"], ["--part", "fall", "--pose", "stretched"],
                    ["--part", "fall", "--payload-g", "20"]):
            with self.subTest(bad=bad), self.assertRaises(SystemExit) as ctx, \
                    contextlib.redirect_stderr(io.StringIO()):
                rg.parse_args(self.BASE + bad)
            self.assertEqual(ctx.exception.code, 2)

    def test_the_torque_model_is_the_drivers_on_the_cad_masses(self):
        fg = driver_ast.load_geometry()
        for pose in (bench_arm.HOME_ARM_RAD, rg.STRETCHED_ARM_RAD, bench_arm.OBSERVATION_ARM_RAD,
                     bench_arm.FAR_REACH_ARM_RAD, SAFE_EXPLICIT):
            with self.subTest(pose=pose):
                self.assertEqual(rg.holding_torques(fg, pose, 0.0, fg.V1_LINK_MASSES), fg.limp_gravity_torques(pose))
        # The weight calculation's own figures at D49's HOME (its report, computed apart from this code).
        self.assertEqual(tuple(round(t, 3) for t in rg.holding_torques(fg, bench_arm.HOME_ARM_RAD)),
                         (0.236, -0.81, -0.158))
        # The payload hangs from the closed fingertip: 100 g there adds m·g·(its lever) to each joint.
        frames = fg.link_frames(rg.STRETCHED_ARM_RAD)
        rot, pos = frames[5]
        tip = [pos[i] + sum(rot[i][k] * rg.FINGERTIP_IN_FRAME5_M[k] for k in range(3)) for i in range(3)]
        bare, loaded = (rg.holding_torques(fg, rg.STRETCHED_ARM_RAD, g) for g in (0.0, 100.0))
        for j, extra in zip((2, 3, 4), (b - a for a, b in zip(bare, loaded))):
            lever = abs(tip[0] - frames[j][1][0])         # every joint axis lies across the arm (world y)
            self.assertAlmostEqual(abs(extra), 0.1 * rg.GRAVITY_M_S2 * lever, places=6)
        self.assertEqual(rg.FINGERTIP_IN_FRAME5_M, (0.0, 0.0, 0.1086))
        # The servos and their rated torque: the bus simulator's V1 has the same models on the same ids.
        self.assertEqual([(j, m) for j, m, _kgf_cm in rg.HOLD_SERVOS], [(2, "STS3250"), (3, "STS3250"), (4, "STS3215")])
        names = {fs.spec.STS3250_MODEL_NUMBER: "STS3250", fs.spec.STS3215_MODEL_NUMBER: "STS3215"}
        for joint, model, _kgf_cm in rg.HOLD_SERVOS:
            self.assertEqual(names[fs.V1_MODELS[joint - 1]], model)
        self.assertEqual({m: kgf_cm for _j, m, kgf_cm in rg.HOLD_SERVOS}, {"STS3250": 16.0, "STS3215": 10.0})

    def test_the_stretched_preset_is_its_rule(self):
        """The upper arm upright, the claw level as at HOME, and the elbow bent as far as 100 g allows (0.01 rad
        steps) while every joint stays below 60 % of its rated torque in the worst case the repository can state:
        every link at its outer-high CAD mass and the arm sagged by the V1's design droop (``feetech_geometry``'s
        ``TOWER_DROOP_DESIGN_ENV_V1_RAD`` at ``TOWER_DROOP_TAU_AC_V1_NM``, taken as each joint's compliance) to the
        pose where the sag and the load it carries agree (conductor decision 2026-12-14)."""
        fg = driver_ast.load_geometry()
        q1, q2, q3, q4, q5 = rg.STRETCHED_ARM_RAD
        self.assertEqual((q1, q2, q5), (0.0, 1.5708, 0.0))
        self.assertEqual(q3, round(q3, 2))
        self.assertAlmostEqual(q4, q2 - q3, places=12)
        for pose in (rg.STRETCHED_ARM_RAD, bench_arm.HOME_ARM_RAD):
            rot, _pos = fg.link_frames(pose)[5]
            self.assertAlmostEqual(rot[2][2], 0.0, places=4, msg="the claw's axis lies level")
        compliance = [env / tau for env, tau in zip(fg.TOWER_DROOP_DESIGN_ENV_V1_RAD, fg.TOWER_DROOP_TAU_AC_V1_NM)]

        def worst(elbow):
            pose = [0.0, 1.5708, elbow, 1.5708 - elbow, 0.0]
            sagged = list(pose)
            for _ in range(50):          # converges to 1e-9 rad within ten steps
                torques = rg.holding_torques(fg, sagged, 100.0, rg.CAD_MASSES_HIGH)
                sagged = pose[:1] + [q + c * t for q, c, t in zip(pose[1:4], compliance, torques)] + pose[4:]
            return max(pct for *_head, pct in rg.torque_budget(fg, sagged, 100.0, rg.CAD_MASSES_HIGH))

        self.assertLess(worst(q3), 60.0)
        self.assertGreaterEqual(worst(round(q3 - 0.01, 2)), 60.0)
        # the central masses, unsagged, at 100 g: the shoulder below half its rated torque
        self.assertLess(rg.torque_budget(fg, rg.STRETCHED_ARM_RAD, 100.0)[0][4], 50.0)

    def test_the_stretched_budget(self):
        """Every number of ``STRETCHED_BUDGET`` recomputed; C1b's bound (60 % of each servo's rated torque, joints
        2–4) holds at every payload with the central masses and with every link at its outer-high mass."""
        fg = driver_ast.load_geometry()
        self.assertEqual([row[0] for row in rg.STRETCHED_BUDGET], [0, 20, 50, 100])
        for payload_g, *documented in rg.STRETCHED_BUDGET:
            got = rg.torque_budget(fg, rg.STRETCHED_ARM_RAD, payload_g)
            with self.subTest(payload_g=payload_g):
                self.assertEqual([tuple(row) for row in documented],
                                 [(round(tau, 3), round(pct, 1)) for _j, _m, _rated, tau, pct in got])
        for masses in (rg.CAD_MASSES, rg.CAD_MASSES_HIGH):
            for payload_g in (0, 20, 50, 100):
                for joint, _m, _rated, _tau, pct in rg.torque_budget(fg, rg.STRETCHED_ARM_RAD, payload_g, masses):
                    self.assertLess(pct, 60.0, (joint, payload_g))
        self.assertEqual(rg.CAD_MASSES, tuple((f, kg, com) for f, kg, _hi, com in rg.CAD_LINKS))
        self.assertEqual(rg.CAD_MASSES_HIGH, tuple((f, hi, com) for f, _kg, hi, com in rg.CAD_LINKS))
        self.assertAlmostEqual(sum(kg for _f, kg, _hi, _c in rg.CAD_LINKS), 0.7053, places=4, msg="moving arm")
        self.assertAlmostEqual(sum(hi for _f, _kg, hi, _c in rg.CAD_LINKS), 0.8584, places=4)

    def test_the_way_to_the_stretched_pose(self):
        """The repository's own models judge the move HOME → stretched: the driver's box model (every link box
        above the table with margin, the fingertips' box 5 included) and its tower check, both ways."""
        fg = driver_ast.load_geometry()
        home, stretched, claw = list(bench_arm.HOME_ARM_RAD), list(rg.STRETCHED_ARM_RAD), bench_arm.CLAW_OPEN_RAD
        self.assertAlmostEqual(fg.swept_lowest_z(home, stretched), fg.lowest_z(home), places=9,
                               msg="link 1's fixed box stays the lowest, as at HOME")
        self.assertGreaterEqual(fg.swept_lowest_z(home, stretched), rg.POSE_FLOOR_MARGIN_M)

        def claw_box_lowest(q):
            rot, pos = fg.link_frames(q)[5]
            lo, hi = fg.V1_LINK_BOXES[5]
            return min(sum(rot[2][k] * (hi[k] if bit else lo[k]) for k, bit in enumerate(bits)) + pos[2]
                       for bits in fg._CORNER_BITS)

        steps = 200
        lowest = min(claw_box_lowest([a + (b - a) * i / steps for a, b in zip(home, stretched)])
                     for i in range(steps + 1))
        self.assertGreater(lowest, 0.15, "the claw and its fingertips stay well above the table")
        self.assertGreater(claw_box_lowest(stretched), 0.40)
        driver = driver_ast.load_driver(driver_ast.load_bus())
        for a, b in ((home, stretched), (stretched, home)):
            verdict, margin, _part = fg.tower_glide_decision(a + [claw], b + [claw], driver["ARM_PROFILE"],
                                                             driver["TOWER_WINDOW_RAD"], exact=True)
            self.assertEqual(verdict, fg.TOWER_CLEAR)
            self.assertGreater(margin, 0.05)
        for tower_kit in (False, True):
            arm = self.arm(self.sim_arm(), tower_kit=tower_kit)
            for name, pose in sorted(rg.HOLD_POSES.items()):
                with self.subTest(tower_kit=tower_kit, pose=name):
                    self.assertIsNone(rg.pose_refusal(arm, pose))

    def test_the_stretched_pose_in_the_servers_model(self):
        """The server's independent model: the fingertip the payload hangs from is the solver's TCP, and no two
        links come closer than at HOME on the way."""
        parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
        if parent not in sys.path:
            sys.path.insert(0, parent)
        try:
            from physical_ai_server.workflow import arm_geometry, v1_ik  # noqa: PLC0415
        except ImportError as exc:      # numpy: CI's native-tests installs it
            if os.environ.get("GITHUB_ACTIONS"):
                self.fail(f"the server package does not import: {exc}")
            self.skipTest(str(exc))
        fg = driver_ast.load_geometry()
        solver = v1_ik.V1IKSolver()
        rot, pos = fg.link_frames(rg.STRETCHED_ARM_RAD)[5]
        tip = [pos[i] + sum(rot[i][k] * rg.FINGERTIP_IN_FRAME5_M[k] for k in range(3)) for i in range(3)]
        _orientation, tcp = solver.fk(list(rg.STRETCHED_ARM_RAD))
        for got, want in zip(tip, tcp):
            self.assertAlmostEqual(got, float(want), places=9)
        geometry = arm_geometry.ArmGeometry(solver)
        home = list(bench_arm.HOME_ARM_RAD)
        self.assertAlmostEqual(geometry.swept_self_clearance(home, list(rg.STRETCHED_ARM_RAD)),
                               geometry.self_clearance(home), places=9)
        self.assertGreater(geometry.self_clearance(list(rg.STRETCHED_ARM_RAD)), geometry.self_clearance(home))

    def test_an_unsafe_pose_is_refused_before_anything_is_sent(self):
        fg = driver_ast.load_geometry()
        home = list(bench_arm.HOME_ARM_RAD)
        tol = driver_ast.load_driver(driver_ast.load_bus())["BOOT_HOME_FLOOR_TOL_M"]
        near = fg.swept_lowest_z(home, NEAR_THE_TABLE)
        self.assertTrue(-tol <= 0.0 <= near < rg.POSE_FLOOR_MARGIN_M, "the driver's own glide would drive it")
        self.assertLess(fg.swept_lowest_z(home, INTO_THE_TABLE), -tol)
        cases = (("joint 2 below its limit", BELOW_JOINT2_LIMIT, False, "joint 2 at -0.1 rad lies outside"),
                 ("joint 3 in the goal edge margin", IN_GOAL_EDGE_MARGIN, False, "joint 3 at 3.0 rad lies within"),
                 ("a link near the table", NEAR_THE_TABLE, False, "9.7 mm above the table"),
                 ("a link into the table", INTO_THE_TABLE, False, "80.2 mm into the table"),
                 ("toward the tower", TOWARD_THE_TOWER, True, "tower check answers refused"),
                 ("the open claw toward the tower", CLAW_TOWARD_THE_TOWER, True, "tower check answers refused"))
        for (name, pose, tower_kit, why), part in itertools.product(cases, ("hold", "both")):
            with self.subTest(name, part=part):
                records = tempfile.mkdtemp(prefix="bench_pose_refused_")
                self.addCleanup(shutil.rmtree, records, True)
                sim = self.sim_arm()
                arm = self.arm(sim, tower_kit=tower_kit)
                with self.assertRaises(SystemExit) as ctx, self.quiet():
                    rg.run(arm, _args(records, part=part, hold_s=2.0, pose=("explicit", pose), payload_g=20.0),
                           STARTED, ask=lambda q: "", lines=bench_arm.ScriptedLines())
                self.assertIn(why, str(ctx.exception.code))
                self.assertEqual(sim.packets, [], "nothing on the bus")
                self.assertEqual(os.listdir(records), [], "no record")
        # the tower's refusals are the tower check's: without the kit the same poses are held; and the claw is judged
        # at the opening the hold drives (with it closed, the driver's check clears the second move by 10 mm)
        for pose in (TOWARD_THE_TOWER, CLAW_TOWARD_THE_TOWER):
            self.assertIsNone(rg.pose_refusal(self.arm(self.sim_arm()), pose))
        driver = driver_ast.load_driver(driver_ast.load_bus())
        closed = fg.tower_glide_decision(home + [0.0], list(CLAW_TOWARD_THE_TOWER) + [0.0], driver["ARM_PROFILE"],
                                         driver["TOWER_WINDOW_RAD"])
        self.assertEqual(closed[0], fg.TOWER_CLEAR)

    def test_the_hold_at_each_pose_and_its_record(self):
        """Each pose is held where it was asked for, the record says which pose and which load, the estimate is
        printed first, and a pose other than HOME ends with the glide back to HOME before today's end."""
        claw = bench_arm.CLAW_OPEN_RAD
        fg = driver_ast.load_geometry()
        for pose, payload_g in ((("stretched", rg.STRETCHED_ARM_RAD), 50.0), (("explicit", SAFE_EXPLICIT), 20.0),
                                (("home", bench_arm.HOME_ARM_RAD), 0.0)):
            with self.subTest(pose=pose[0]):
                session = HoldSession(self, pose, payload_g, answers=[""] * 3)
                session.run()
                doc = session.record()
                name, arm_rad = pose
                self.assertEqual(doc["parameters"]["pose"], {"name": name, "arm_rad": list(arm_rad), "claw_rad": claw})
                self.assertEqual(doc["parameters"]["payload_g"], payload_g)
                self.assertEqual(session.of("glide_to"), [] if name == "home" else [(tuple(arm_rad) + (claw,),)],
                                 "HOME is today's glide alone; any other pose one program leg from HOME")
                self.assertGreaterEqual(doc["summary"]["held_s"], 2.0)
                (held,) = session.of("held")
                for reading, q in zip(held[0], tuple(arm_rad) + (claw,)):
                    self.assertAlmostEqual(reading, q, delta=0.03)
                where = "HOME" if name == "home" else f"the {name} pose"
                self.assertIn(f"Holding {where}.", session.out)
                self.assertIn(f"{payload_g:g} g at the fingertip", session.out)
                for joint, model, _rated, tau, pct in rg.torque_budget(fg, arm_rad, payload_g):
                    self.assertIn(f"joint {joint}: {abs(tau):.2f} N·m, {pct:.0f} % of the {model}'s rated", session.out)
                self.assertLess(session.out.index("THE HOLD:"), session.out.index(f"Holding {where}."))

    def test_a_typed_pose_is_confirmed_after_its_estimate_before_anything_is_sent(self):
        """A typed pose (``explicit``): its estimate first, then a question, answered before one byte reaches the
        bus. Above 60 % of a servo's rated torque the estimate says WARNING and names the joints; nothing is refused
        on torque (HOME holds its elbow at 77 % with 100 g). A preset is not asked."""
        steep = (0.0, 1.7, 2.3, -0.6, 0.0)      # 100 g: joints 2 and 3 above 60 %; unloaded, every joint below
        cases = ((("explicit", steep), 100.0, True, [2, 3]), (("explicit", steep), 0.0, True, []),
                 (("stretched", rg.STRETCHED_ARM_RAD), 100.0, False, []),
                 (("home", bench_arm.HOME_ARM_RAD), 100.0, False, [3]))
        fg = driver_ast.load_geometry()
        for pose, payload_g, confirmed, warned in cases:
            with self.subTest(pose=pose[0], payload_g=payload_g):
                session = HoldSession(self, pose, payload_g, answers=[""] * 4)
                session.run()
                asks = session.of("ask")
                first = asks[0]
                self.assertEqual(first[0] == rg.CONFIRM_TYPED_POSE, confirmed)
                if confirmed:
                    self.assertEqual(first[2], 0, "asked before anything was sent to the arm")
                    self.assertLess(session.out.index("THE HOLD:"), session.printed_before_ask(0))
                budget = {joint: pct for joint, _m, _r, _t, pct in rg.torque_budget(fg, pose[1], payload_g)}
                if warned:
                    named = ", ".join(f"joint {j} ({budget[j]:.0f} %)" for j in warned)
                    self.assertIn(f"WARNING: above 60 % of the rated torque: {named}.", session.out)
                else:
                    self.assertNotIn("WARNING: above 60 %", session.out)
                self.assertGreaterEqual(session.record()["summary"]["held_s"], 2.0, "warned, never refused")

    def test_ctrl_c_at_the_question_of_a_typed_pose_sends_nothing(self):
        session = HoldSession(self, ("explicit", SAFE_EXPLICIT), 20.0, answers=[KeyboardInterrupt])
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertEqual(session.sim.packets, [], "nothing on the bus")
        self.assertEqual(os.listdir(session.records), [], "no record")


class HoldSession:
    """One RG-H1 session with the tower kit on a simulated V1 that starts at the old upright HOME, every step logged
    in order: ``("glide_home", ok)``, ``("glide_to", target)``, ``("held", six readings as the hold begins)``,
    ``("ask", prompt, torqued, packets on the bus so far)``, ``("torque_off",)``. ``events`` maps a call of the
    operator lines' ``drain`` (50 a second during the hold) to ``f(sim)``; ``end_refused`` refuses the glide back
    to HOME after a hold away from it; an answer that is an exception class is raised. The session is not left:
    ``leave()`` is ``main``'s ``with`` block ending. Each has its own clock and records folder."""

    def __init__(self, case, pose, payload_g, *, hold_s=2.0, part="hold", events=None, end_refused=False,
                 answers=(), out=None):
        self.case = case
        case.clock = fs.SimClock()
        self.sim = case.sim_arm(present=(2048, 2465, 3011, 2635, 2048, 2635))   # the old upright HOME
        self.arm = case.arm(self.sim, tower_kit=True)
        self.records = tempfile.mkdtemp(prefix="bench_hold_")
        case.addCleanup(shutil.rmtree, self.records, True)
        self.args = _args(self.records, part=part, hold_s=hold_s, pose=pose, payload_g=payload_g)
        self.events, self.end_refused, self.answers, self.live_out = dict(events or {}), end_refused, list(answers), out
        self.log, self.out, self.err, self.verdict, self._drains, self._stdout = [], "", "", None, 0, io.StringIO()
        arm = self.arm
        real_home, real_to, real_hold, real_off = arm.glide_home, arm.glide_to, arm.hold, arm.torque_off

        def glide_home(on_tick=None):
            if self.end_refused and self.of("held"):
                current = arm.read_positions()
                glide = bench_arm.Glide(False, arm.driver["TOWER_GLIDE_REFUSAL_DE"], tuple(current), None,
                                        ("refused", -0.01, "column"))
            else:
                glide = real_home(on_tick)
            self.log.append(("glide_home", glide.ok))
            return glide

        def glide_to(target, duration_s, on_tick=None):
            self.log.append(("glide_to", tuple(target)))
            return real_to(target, duration_s, on_tick)

        def hold(seconds, on_tick=None):
            self.log.append(("held", tuple(arm.read_positions())))
            return real_hold(seconds, on_tick)

        def torque_off():
            self.log.append(("torque_off",))
            return real_off()

        arm.glide_home, arm.glide_to, arm.hold, arm.torque_off = glide_home, glide_to, hold, torque_off

    def drain(self):
        self._drains += 1
        action = self.events.get(self._drains)
        if action is not None:
            action(self.sim)
        return []

    def ask(self, prompt):
        self.log.append(("ask", prompt, bool(self.arm.node._torque_on), len(self.sim.packets)))
        self.log.append(("printed", len(self._stdout.getvalue())))
        answer = self.answers.pop(0) if self.answers else ""
        if isinstance(answer, type) and issubclass(answer, BaseException):
            raise answer
        return answer

    def run(self):
        try:
            with contextlib.redirect_stdout(self._stdout):
                self.verdict = rg.run(self.arm, self.args, STARTED, ask=self.ask, lines=self, out=self.live_out)
        finally:
            self.out = self._stdout.getvalue()
        return self.verdict

    def leave(self):
        """``main``'s ``with arm:`` ending; what it said on stderr."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            self.arm.close()
        self.err += err.getvalue()

    def of(self, kind):
        return [entry[1:] for entry in self.log if entry[0] == kind]

    def kinds(self):
        return [entry[0] if entry[0] != "ask" else ("ask", entry[1]) for entry in self.log if entry[0] != "printed"]

    def printed_before_ask(self, n):
        return [entry[1] for entry in self.log if entry[0] == "printed"][n]

    def record(self):
        folders = [os.path.join(self.records, f) for f in sorted(os.listdir(self.records)) if f.startswith("RG-H1-")]
        self.case.assertEqual(len(folders), 1, os.listdir(self.records))
        self.case.assertEqual(record.verify_record_folder(folders[0]), [])
        with open(os.path.join(folders[0], "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["_raw"] = {name: _raw_table(folders[0], name) for name in ("hold", "stop_rules")}
        return doc


def _raw_table(folder, name):
    path = os.path.join(folder, "raw", f"{name}.csv.gz")
    if not os.path.exists(path):
        return None
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


def _health(sid, current_raw=100, temperature_c=40, status=0, ok=True):
    if not ok:
        return bench_bus.Health(sid, False)
    return bench_bus.Health(sid, True, voltage_dv=120, temperature_c=temperature_c, status=status, moving=0,
                            current_raw=current_raw, torque_enable=1, error_byte=0)


_SERVO_ON_THE_LINE = r"\d+\.\d\d A \d+ °C (\S+)"
LIVE_LINE = re.compile(rf"^ *(\d+) s \| s2 {_SERVO_ON_THE_LINE} \| s3 {_SERVO_ON_THE_LINE} \| s4 {_SERVO_ON_THE_LINE}$")


class HoldStopRules(_Session):
    """C1b's stop rules, live (conductor decision 2026-12-14): one line a second for servos 2–4, and a WARNING with
    the terminal bell the moment a reading crosses a rule on ANY loaded servo — its current above 90 % of ITS
    provisioned over-current trip, above 60 °C, an overload or over-current flag. The script never switches off or
    moves on a crossing (the operator's 12 V switch is the stop); it keeps recording, and the judgement fails."""

    def test_the_stop_currents_are_the_provisioned_trips(self):
        tool = driver_ast.load_tool()
        self.assertEqual(tool.PROTECTION_CURRENT, 310)
        self.assertEqual(rg.stop_currents_ma(), {2: 0.9 * 310 * 6.5, 3: 0.9 * 310 * 6.5, 4: 0.9 * 310 * 6.5})
        self.assertAlmostEqual(rg.stop_currents_ma()[3], 1813.5, msg="the bench sheet's 1.8 A for servos 2 and 3")
        with mock.patch.object(tool, "PROTECTION_CURRENT", 200):
            self.assertEqual(rg.stop_currents_ma(), {sid: 0.9 * 200 * 6.5 for sid in (2, 3, 4)},
                             "read from the provisioning table, never a copy of its number")

    def test_each_rule_on_its_own(self):
        stop = 1813.5
        rules = lambda h: [rule for rule, _value, _text in rg.stop_rule_crossings(h, stop)]   # noqa: E731
        self.assertEqual(rules(_health(2, current_raw=279)), [], "1813.5 mA is the line, not above it")
        self.assertEqual(rules(_health(2, current_raw=280)), ["current_ma"])
        self.assertEqual(rules(_health(2, current_raw=-280)), ["current_ma"], "a current read with its sign")
        self.assertEqual(rules(_health(4, temperature_c=60)), [])
        self.assertEqual(rules(_health(4, temperature_c=61)), ["temperature_c"])
        self.assertEqual(rules(_health(3, status=0x20)), ["flags"])
        self.assertEqual(rules(_health(3, status=0x08)), ["flags"])
        self.assertEqual(rules(_health(3, status=0x04)), [], "overheat is not one of C1b's flags")
        self.assertEqual(rules(_health(2, ok=False)), [], "no reply is no crossing (the line says it)")
        self.assertEqual(rules(_health(2, current_raw=300, temperature_c=70, status=0x28)),
                         ["current_ma", "temperature_c", "flags"])

    def test_a_quiet_hold_prints_one_line_a_second_and_no_warning(self):
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=4.0)
        session.run()
        lines = [m for m in (LIVE_LINE.match(line) for line in session.out.splitlines()) if m]
        self.assertEqual([int(m.group(1)) for m in lines], [0, 1, 2, 3])
        self.assertTrue(all(m.group(i) == "-" for m in lines for i in (2, 3, 4)))
        self.assertNotIn("STOP RULE", session.out)
        self.assertNotIn("\a", session.out)
        doc = session.record()
        self.assertEqual(doc["summary"]["stop_rules"], {"crossings": 0, "first": None})
        self.assertEqual(doc["parameters"]["stop_rules"]["current_ma"], {"2": 1813.5, "3": 1813.5, "4": 1813.5})
        self.assertEqual(doc["verdict_by_script"], "pass")

    def _crossing(self, sid, act, rule, words):
        """A crossing on servo ``sid`` from the 1.5 s mark of a 4 s hold at the stretched pose."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, hold_s=4.0, events={75: act})
        session.run()
        warnings = [line for line in session.out.splitlines() if "STOP RULE" in line]
        self.assertEqual(len(warnings), 2, "the samples at 2 s and 3 s cross it")
        for line in warnings:
            self.assertTrue(line.startswith("\a"), "the terminal bell")
            self.assertIn("SWITCH THE 12 V OFF NOW", line)
            self.assertIn(f"servo {sid} {words}", line)
        doc = session.record()
        self.assertEqual(doc["summary"]["held_s"], 4.0, "the hold went on to its end")
        self.assertEqual(doc["summary"]["whole"]["2"]["samples"], 4, "and kept recording")
        self.assertEqual(session.of("torque_off"), [], "the script switched nothing off")
        self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
        crossings = doc["_raw"]["stop_rules"][1:]
        self.assertTrue(crossings and all(row[1] == str(sid) and row[2] == rule for row in crossings), crossings)
        self.assertEqual(doc["summary"]["stop_rules"]["first"][1:3], [sid, rule])
        self.assertEqual(doc["verdict_by_script"], "fail")
        self.assertTrue(any(f.startswith(f"servo {sid}:") for f in doc["summary"]["failures"]), doc["summary"])
        return session

    def test_a_shoulder_current_above_its_stop_line(self):
        # servo 2's own load at the pose (about 255 per mille in the simulator) and 465 more: about 1.87 A, above
        # the 1.81 A stop line and under the 2.0 A trip that would cut it
        self._crossing(2, lambda sim: sim.set_external_load(2, 465), "current_ma", "current")

    def test_a_wrist_too_hot(self):
        self._crossing(4, lambda sim: sim.set_temperature(4, 61), "temperature_c", "61 °C")

    def test_an_overload_flag_on_the_shoulder(self):
        self._crossing(2, lambda sim: sim.force_status_bits(2, 0x20), "flags", "flag overload")

    def test_the_judgement_checks_every_loaded_servo(self):
        quiet = [[0.0, sid, 1, 120, 40, 0, 900.0, 1] for sid in (2, 3, 4)]
        self.assertEqual(rg.judge(rg._stats(quiet, float("inf")), 7200.0, 7200.0), [])
        for sid, current in ((2, 1600.0), (4, -1600.0), (3, -1600.0)):
            with self.subTest(sid=sid, current=current):
                rows = [row if row[1] != sid else row[:6] + [current, 1] for row in quiet]
                failures = rg.judge(rg._stats(rows, float("inf")), 7200.0, 7200.0)
                self.assertEqual(failures, [f"servo {sid}: {abs(current):.0f} mA > 1500 mA"])

    def test_a_terminal_that_takes_no_output_never_holds_up_the_hold(self):
        """A Windows console in selection mode blocks every write: the live lines wait on their own thread, and
        the hold samples once a second on time all the same."""
        gate = threading.Event()

        class Blocked(io.StringIO):
            def write(self, text):
                gate.wait()
                return super().write(text)

        blocked = Blocked()
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=5.0, out=blocked)
        worker = threading.Thread(target=session.run, daemon=True)
        worker.start()
        worker.join(WAIT_S)
        finished = not worker.is_alive()
        gate.set()
        worker.join(WAIT_S)
        self.assertTrue(finished, "the hold waited for the terminal")
        hold = session.record()["_raw"]["hold"][1:]
        times = sorted({float(row[0]) for row in hold})
        self.assertEqual(len(hold), 15, "servos 2-4 read once a second for 5 s")
        self.assertEqual(len(times), 5)
        for a, b in zip(times, times[1:]):
            self.assertAlmostEqual(b - a, 1.0, delta=0.05)


class HoldEnd(_Session):
    """The end of a hold away from HOME (conductor decision 2026-12-14): the existing glide back to HOME first, then
    today's end at HOME; a refused glide, or Ctrl+C away from HOME, leaves the arm energised for the operator, who
    supports the forearm and switches the 12 V off — the script never drops it there."""

    def test_away_from_home_the_hold_ends_with_the_glide_home_then_todays_end(self):
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, answers=[""] * 3)
        session.run()
        before_release = [(session.sim.present(sid) - 2048) * fs.TICK_RAD for sid in SIX]
        session.leave()
        self.assertEqual(session.kinds(), [
            "glide_home", "glide_to", "held", ("ask", rg.HOLD_DONE_AWAY), "glide_home",
            ("ask", bench_arm.LIMP_AT_END), "torque_off"])
        self.assertEqual(session.of("glide_home"), [(True,), (True,)])
        self.assertTrue([entry for entry in session.of("ask") if entry[0] == bench_arm.LIMP_AT_END][0][1],
                        "asked while the arm still held")
        for q, home in zip(before_release, bench_arm.HOME_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)):
            self.assertAlmostEqual(q, home, delta=0.03)
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [0] * 6)
        doc = session.record()
        self.assertEqual(doc["summary"]["end_glide"], {"ok": True, "message": ""})
        self.assertIsNone(doc["summary"]["left_energised"])

    def test_at_home_the_end_is_todays(self):
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, answers=[""] * 2)
        session.run()
        session.leave()
        self.assertEqual(session.kinds(), ["glide_home", "held", ("ask", rg.HOLD_DONE), ("ask", bench_arm.LIMP_AT_END),
                                           "torque_off"])
        self.assertNotIn("end_glide", session.record()["summary"])

    def test_a_refused_glide_home_leaves_the_arm_energised(self):
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, end_refused=True, answers=[""] * 3)
        session.run()
        session.leave()
        self.assertEqual(session.kinds()[:5], ["glide_home", "glide_to", "held", ("ask", rg.HOLD_DONE_AWAY),
                                               "glide_home"])
        self.assertEqual(session.of("glide_home")[-1], (False,))
        self.assertEqual(session.of("torque_off"), [], "the script never switches the torque off")
        self.assertNotIn(bench_arm.LIMP_AT_END, [entry[0] for entry in session.of("ask")])
        self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6, "energised, where it stands")
        self.assertIn(rg.LEFT_AWAY_FROM_HOME, session.out)
        self.assertIn(session.arm.driver["TOWER_GLIDE_REFUSAL_DE"], session.out)
        self.assertEqual(session.of("ask")[-1][0], rg.LIFT_PROMPT, "then how to lay it down")
        self.assertIn(bench_arm.LEFT_ENERGISED, session.err)
        doc = session.record()
        self.assertEqual(doc["summary"]["end_glide"]["ok"], False)
        self.assertEqual(doc["summary"]["left_energised"], "the glide back to HOME was refused")

    def test_ctrl_c_away_from_home_leaves_the_arm_energised(self):
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, hold_s=10.0,
                              events={120: _interrupt})
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        session.leave()
        self.assertEqual(session.of("torque_off"), [])
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)
        self.assertIn(rg.LEFT_AWAY_FROM_HOME, session.out)
        doc = session.record()
        self.assertTrue(doc["summary"]["interrupted"])
        self.assertEqual(doc["summary"]["left_energised"], "Ctrl+C away from HOME")


def _interrupt(_sim):
    raise KeyboardInterrupt


class B2Power(_Session):
    def _stress(self, answers, duration_s=12.0, event=None, between_legs=False):
        """B2b on the simulated V1; ``event(sim)`` runs once, early in the third leg (its tenth tick: most of
        the leg still to come) or, ``between_legs``, right after the third leg ended (no health row of the leg
        can see it), a reset or a silent servo. ``(verdict, record, asker, legs started after the event, goal
        blocks written after it)``."""
        sim = self.sim_arm()
        arm = self.arm(sim)
        asker = Asker(arm, answers)
        state = {"fired": False, "legs_after": 0, "mark": None}
        real_glide = arm.glide_to

        def glide_to(pose, duration_s, on_tick=None):
            self.stress_started = getattr(self, "stress_started", None) or self.clock.now_us / 1e6
            state["legs"] = state.get("legs", 0) + 1
            if state["fired"]:
                state["legs_after"] += 1

            def fire():
                event(sim)
                state["fired"], state["mark"] = True, len(sim.packets)
                state["fired_at"] = self.clock.now_us / 1e6

            def tick(a, k, t):
                if event is not None and not between_legs and not state["fired"] and state["legs"] == 3 and k == 10:
                    fire()
                if on_tick is not None:
                    on_tick(a, k, t)
            glide = real_glide(pose, duration_s, on_tick=tick)
            if event is not None and between_legs and not state["fired"] and state["legs"] == 3:
                fire()
            return glide

        arm.glide_to = glide_to
        with self.quiet():
            verdict = b2_power.run(arm, _args(self.tmp, profile="stress", duration_s=duration_s, joint=3,
                                              direction=1), STARTED, ask=asker)
        doc, _folder = self.record("B2b")
        after = [] if state["mark"] is None else [
            p for p in sim.packets[state["mark"]:] if p.instr == fs.SYNC_WRITE and p.params[:2] == bytes([41, 7])]
        self.fired_at = state.get("fired_at")
        return verdict, doc, asker, state["legs_after"], after

    def test_stress(self):
        verdict, doc, asker, _legs, _after = self._stress(["9.6", "12", "12", ""])
        summary = doc["summary"]
        self.assertGreater(summary["legs"], 4)
        self.assertIsNone(summary["refused"])
        self.assertIsNone(summary["stopped"])
        self.assertEqual(summary["supply_rating_a"], 12.0)
        self.assertEqual(summary["supply_rating_needed_a"], 12.0)
        self.assertEqual((verdict, summary["failures"]), ("pass", []))
        self.assertEqual(doc["verdict_by_script"], verdict)
        for sid in SIX:
            self.assertGreater(summary["servos"][str(sid)]["samples"], 50)
        self.assertEqual(asker.limp_prompts(), [True], "asked once, while the arm still held, before the end")

    def test_the_supply_rating_is_judged(self):
        for rating, ok in (("11.9", False), ("", False), ("15", True)):
            with self.subTest(rating=rating):
                self._fresh()
                verdict, doc, _asker, _legs, _after = self._stress(["9.6", rating, "12", ""])
                self.assertEqual(verdict == "pass", ok, doc["summary"]["failures"])
                if not ok:
                    self.assertTrue(any("supply" in f for f in doc["summary"]["failures"]))

    def _fresh(self):
        for name in os.listdir(self.tmp):
            shutil.rmtree(os.path.join(self.tmp, name))
        self.clock = fs.SimClock()
        self.__dict__.pop("stress_started", None)

    def test_a_servo_reset_stops_the_stress(self):
        """A brown-out of servo 3 at 6 s: the cycle ends at the first health row that shows it (Torque_Enable
        0), no further leg starts, the arm is held where it stopped (no goal is written any more, no glide
        home), the operator is asked before the torque goes off, and the record says where it stopped."""
        verdict, doc, asker, legs_after, after = self._stress(["9.6", "12", "12", ""], duration_s=12.0,
                                                              event=lambda sim: sim.brown_out([3]))
        stopped = doc["summary"]["stopped"]
        self.assertEqual((stopped["sid"], stopped["reason"]), (3, "torque_enable 0"))
        fired = self.fired_at - self.stress_started    # the stress measures from just before its first leg
        self.assertGreaterEqual(stopped["t_s"], fired - 0.02)
        self.assertLess(stopped["t_s"], fired + 7 / 50, "found within one round of the six servos")
        self.assertEqual(len(stopped["positions_rad"]), 6)
        self.assertEqual(legs_after, 0, "no leg starts after the reset")
        self.assertLessEqual(len(after), len(SIX), "goal writes end with the round that found it")
        self.assertEqual(verdict, "fail")
        self.assertTrue(any("stopped" in f for f in doc["summary"]["failures"]))
        self.assertEqual(asker.limp_prompts(), [True])

    def test_a_reset_between_two_legs_starts_no_leg(self):
        """A reset after a leg's last health row: the Torque_Enable read before the next leg stops the stress."""
        verdict, doc, asker, legs_after, after = self._stress(["9.6", "12", "12", ""], event=lambda sim:
                                                              sim.brown_out([4]), between_legs=True)
        stopped = doc["summary"]["stopped"]
        self.assertEqual((stopped["sid"], stopped["reason"], stopped["leg"]), (4, "torque_enable 0", 4))
        self.assertEqual(legs_after, 0, "the fourth leg never starts")
        self.assertEqual(after, [], "no goal is written after the reset")
        self.assertEqual(verdict, "fail")
        self.assertEqual(asker.limp_prompts(), [True])

    def test_a_failed_read_stops_the_stress(self):
        verdict, doc, _asker, legs_after, _after = self._stress(
            ["9.6", "12", "12", ""], duration_s=12.0, event=lambda sim: sim.set_silent(5))
        stopped = doc["summary"]["stopped"]
        self.assertEqual((stopped["sid"], stopped["reason"]), (5, "health read failed"))
        self.assertEqual(legs_after, 0)
        self.assertEqual(verdict, "fail")

    def _blocked(self, load):
        sim = self.sim_arm()
        arm = self.arm(sim)
        self.at_limp_question = None
        if load is not None:
            # The padded fixture: joint 3 stops 0.2 rad into its move (a hard stop the simulator has not got,
            # applied before every read of the driver's tick) and presses on it (the servo's load).
            stop = arm_cases.HOME_TICKS[2] + int(round(0.2 / fs.TICK_RAD))
            sim.set_external_load(3, load)
            real_tick = arm.node._read_tick

            def tick_against_the_fixture():
                if sim.present(3) > stop:
                    sim.force_present(3, stop)
                return real_tick()

            arm.node._read_tick = tick_against_the_fixture
        asker = Asker(arm, [])
        real_ask = asker.__call__

        def ask(prompt):
            if prompt == bench_arm.LIMP_AT_END and self.at_limp_question is None:
                # what servo 3 is told to do while the operator reads the question
                self.at_limp_question = (sim.read_register(3, 42, 2), sim.present(3))
            return real_ask(prompt)

        with self.quiet():
            verdict = b2_power.run(arm, _args(self.tmp, profile="blocked", duration_s=600.0, joint=3, direction=1,
                                              b2b_p999_a=9.6), STARTED, ask=ask)
        doc, _folder = self.record("B2c")
        return verdict, doc["summary"], asker, sim

    def test_blocked_records_the_blocked_servo_and_ends_limp(self):
        verdict, summary, asker, sim = self._blocked(-900)
        self.assertEqual(summary["joint"], 3)
        self.assertGreater(summary["blocked_servo"]["samples"], 400, "every tick of the move and 5 s more")
        self.assertIn(0x20, summary["blocked_servo"]["status_bits"], "the simulated overload trip is recorded")
        self.assertGreaterEqual(summary["final_error_rad"], b2_power.BLOCK_MIN_ERROR_RAD)
        self.assertEqual((verdict, summary["failures"]), ("pass", []))
        self.assertEqual(summary["fuse_proposal_a"], 15)   # the next standard fuse ≥ 1.5 × 9.6 A
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6, "the torque goes off after the observation")
        torqued_prompts = [p for p, torqued in asker.asked if torqued]
        self.assertIn(bench_arm.LIMP_AT_END, torqued_prompts, "asked before the torque goes off")
        goal, present = self.at_limp_question
        # Pressing on, the goal would stay at the target, ~130 ticks past the pad; held where it stopped, it
        # is the measured pose, the servo a few ticks off it under the pad's load.
        self.assertLessEqual(abs(goal - present), 15, "while the question waits, the joint holds where it "
                                                      "stopped instead of pressing on toward its target")

    def test_no_fixture_is_no_pass(self):
        verdict, summary, _asker, _sim = self._blocked(None)
        self.assertLess(summary["final_error_rad"], b2_power.BLOCK_MIN_ERROR_RAD)
        self.assertEqual(verdict, "fail")
        self.assertTrue(any("not blocked" in f for f in summary["failures"]), summary["failures"])

    def test_leader_hotplug_finds_a_dip(self):
        sim = self.sim_arm()
        arm = self.arm(sim)

        class Events:
            def __init__(self):
                self.k = 0

            def drain(self):
                self.k += 1
                if self.k == 200:
                    sim.servo(2).voltage_dv = 112        # a dip of 0.8 V on servo 2
                if self.k == 205:
                    sim.servo(2).voltage_dv = 120
                return [(self.k / 50, "plug" if self.k % 2 else "unplug")] if self.k % 40 == 0 else []

        with self.quiet():
            verdict = b2_power.run(arm, _args(self.tmp, profile="leader-hotplug", duration_s=30.0, joint=3,
                                              direction=1), STARTED, ask=lambda q: "", lines=Events())
        doc, _folder = self.record("B2d")
        self.assertEqual(verdict, "fail")
        self.assertEqual(len(doc["summary"]["events"]), b2_power.HOTPLUG_EVENTS)
        self.assertEqual(doc["summary"]["servos"]["2"]["dip_dv"], 8)
        self.assertEqual(doc["summary"]["servos"]["1"]["dip_dv"], 0)

    def test_fuse_proposal(self):
        self.assertEqual(b2_power.fuse_proposal(4.0), 7.5)
        self.assertEqual(b2_power.fuse_proposal(6.6), 10)
        self.assertEqual(b2_power.fuse_proposal(6.67), 15)     # 10.005 A: the next value up
        self.assertIsNone(b2_power.fuse_proposal(40.0))


CHILD = r"""
import os, sys
bench, devboard, protocol, records = sys.argv[1:5]
sys.path[:0] = [bench, devboard, protocol]
from edubotics_devboard import feetech_sim as fs
from lib import bench_arm, bench_bus, driver_ast
import rg_h1_hold_home as rg
clock = fs.SimClock()
sim = fs.v1_arm(state="provisioned", present=(2048, 2465, 3011, 2635, 2048, 2635), clock=clock)
real_open, RealArm = bench_bus.open_bus, bench_arm.BenchArm
bench_bus.open_bus = lambda port: real_open("sim", fb=driver_ast.load_bus(clock.time_module()),
                                            serial_factory=sim.serial_factory())
bench_arm.BenchArm = lambda bus, **kw: RealArm(bus, time_module=clock.time_module(), **kw)
rg.FALL_RECORD_S = 0.5
sys.exit(rg.main(["--bench", "--port", "sim", "--part", "both", "--hold-s", "2", "--records-dir", records,
                  "--arm-serial", "V1-SIM"]))
"""
# What the operator types, each only once the prompt it answers is on the screen.
CHILD_ANSWERS = (("Hold done", "1.2"),
                 ("switch the torque off", ""), ("touch the tower kit", "y"), ("Lay the arm forward", ""),
                 ("switch the torque off", ""), ("touch the tower kit", "n"), ("Lay the arm forward", ""),
                 ("switch the torque off", ""), ("touch the tower kit", "n"), ("Lay the arm forward", ""))
PROMPT_TIMEOUT_S = 30.0


class OneReaderOfTheKeyboard(_Session):
    """RG-H1's ``main()`` with a real pipe as stdin and the operator answering each prompt only once it is
    printed: every answer reaches the question it answers (one reader of stdin, the operator lines' own)."""

    def test_rg_h1_main_over_a_pipe(self):
        child = subprocess.Popen(
            [sys.executable, "-u", "-c", CHILD, _BENCH, os.path.join(_REPO, "native", "devboard"),
             os.path.join(_REPO, "native", "protocol"), self.tmp],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        out = bytearray()
        lock = threading.Lock()

        def pump():
            for chunk in iter(lambda: child.stdout.read1(4096), b""):
                with lock:
                    out.extend(chunk)

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        pos = 0
        try:
            for prompt, answer in CHILD_ANSWERS:
                deadline = time.monotonic() + PROMPT_TIMEOUT_S
                while True:
                    with lock:
                        at = out.find(prompt.encode(), pos)
                    if at >= 0:
                        pos = at + len(prompt)
                        break
                    if child.poll() is not None or time.monotonic() > deadline:
                        child.kill()                     # stderr can be read only once it has ended
                        child.wait()
                        self.fail(f"no prompt {prompt!r}; output: {bytes(out[-800:])!r}; "
                                  f"stderr: {child.stderr.read()[-800:]!r}")
                    time.sleep(0.01)
                child.stdin.write(answer.encode() + b"\n")
                child.stdin.flush()
            code = child.wait(PROMPT_TIMEOUT_S)
            self.assertEqual(code, 0, child.stderr.read()[-800:])
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        doc, _folder = self.record("RG-H1")
        falls = doc["summary"]["fall"]
        self.assertEqual({name: f["touched_tower_kit"] for name, f in falls.items()},
                         {"home": True, "observation": False, "far_reach": False})
        meter = next(f for f in doc["raw_files"] if f["path"] == "raw/meter.csv.gz")
        self.assertGreater(meter["bytes"], 0)

    def test_every_script_with_operator_lines_asks_through_them(self):
        """A script that reads the keyboard on a thread (``OperatorLines``) hands that object's ``ask`` to
        ``run``: a second reader of stdin (``input``) would race it for every line."""
        found = 0
        for name in ("rg_h1_hold_home.py", "b2_power.py"):
            with open(os.path.join(_BENCH, name), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
            calls = [n for n in ast.walk(main) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "run"]
            self.assertEqual(len(calls), 1, name)
            keywords = {k.arg: ast.dump(k.value) for k in calls[0].keywords}
            self.assertIn("lines", keywords, name)
            self.assertEqual(keywords.get("ask"), ast.dump(ast.Attribute(ast.Name("lines", ast.Load()), "ask",
                                                                       ast.Load())), name)
            found += 1
        self.assertEqual(found, 2)


WAIT_S = 60.0


class TheOperatorLines(unittest.TestCase):
    """``OperatorLines`` over a real pipe: lines typed during a run are drained with their time; ``ask`` takes
    only a line typed after its question (type-ahead stays with ``drain``); end of input is ``EOFError``."""

    def wait_until(self, condition, what):
        """Each step waits for its own condition, never for a fixed time (a loaded CI host may take seconds)."""
        deadline = time.monotonic() + WAIT_S
        while not condition():
            if time.monotonic() > deadline:
                self.fail(f"waited {WAIT_S} s for {what}")
            time.sleep(0.01)

    def test_ask_and_drain(self):
        self.type_ahead_then_ask()

    def test_a_line_read_in_the_millisecond_of_the_question_is_no_answer(self):
        # The race native-tests met on #146: the type-ahead line was read 0.5 ms before the question, and both
        # rounded to one millisecond. The ORDER of arrival decides, never the clock: here every reading the
        # clock gives falls into the same millisecond.
        times = iter([0.0, 1.0000, 1.0004, 1.0008])
        self.type_ahead_then_ask(clock=lambda: next(times, 1.0012))

    def type_ahead_then_ask(self, **options):
        read_fd, write_fd = os.pipe()
        stream = os.fdopen(read_fd, "r", encoding="utf-8")
        writer = os.fdopen(write_fd, "w", encoding="utf-8")
        printed = io.StringIO()
        lines = bench_arm.OperatorLines(stream=stream, out=printed, **options)
        try:
            writer.write("plug\n")
            writer.flush()
            self.wait_until(lambda: lines._lines, "the reader thread to queue the first line")
            answers = []
            asking = threading.Thread(target=lambda: answers.append(lines.ask("Ready? ")))
            asking.start()
            # The prompt is printed after the question has taken its place in the order of arrival, so a line
            # written once the prompt is visible arrives after it — whatever the load.
            self.wait_until(lambda: printed.getvalue(), "the question to be printed")
            writer.write("yes\n")
            writer.flush()
            asking.join(WAIT_S)
            self.assertFalse(asking.is_alive(), "ask() returned")
            self.assertEqual(answers, ["yes"], "the line typed before the question is no answer to it")
            self.assertEqual(printed.getvalue(), "Ready? ")
            self.assertEqual([text for _t, text in lines.drain()], ["plug"])
            writer.close()
            with self.assertRaises(EOFError):
                lines.ask("Still there? ")
        finally:
            if not writer.closed:
                writer.close()


class ValidatedBeforeTheArmMoves(_Session):
    def test_a_bad_rig_is_refused_before_anything_is_sent(self):
        sim = self.sim_arm()
        arm = self.arm(sim)
        with self.assertRaises(record.RecordRefused), self.quiet():
            rg.run(arm, _args(self.tmp, ram_gb=-1.0, part="hold", hold_s=30.0), STARTED, ask=lambda q: "")
        self.assertEqual(sim.packets, [], "nothing on the bus")
        self.assertEqual(os.listdir(self.tmp), [])

    def test_b2_refuses_a_bad_rig_before_anything_is_sent(self):
        for profile in sorted(b2_power.GATES):
            with self.subTest(profile=profile):
                sim = self.sim_arm()
                arm = self.arm(sim)
                with self.assertRaises(record.RecordRefused), self.quiet():
                    b2_power.run(arm, _args(self.tmp, ram_gb=-1.0, profile=profile, duration_s=12.0, joint=3,
                                            direction=1, b2b_p999_a=None), STARTED, ask=lambda q: "")
                self.assertEqual(sim.packets, [], "nothing on the bus")
        self.assertEqual(os.listdir(self.tmp), [])

    def test_a_record_refused_at_the_end_keeps_its_data_and_asks_before_the_torque_goes_off(self):
        sim = self.sim_arm(present=(2048, 2465, 3011, 2635, 2048, 2635))
        arm = self.arm(sim)
        asker = Asker(arm, ["1.2"])
        real = record.record_problems
        with mock.patch.object(record, "record_problems",
                               lambda doc: real(doc) + (["forced at the end"] if doc["raw_files"] else [])):
            with self.assertRaises(record.RecordRefused) as ctx, self.quiet():
                rg.run(arm, _args(self.tmp, part="hold", hold_s=2.0), STARTED, ask=asker,
                       lines=bench_arm.ScriptedLines())
        self.assertEqual(asker.limp_prompts(), [True], "asked while the arm still held")
        self.assertTrue(arm.node._torque_on, "the session's exit switches it off, after the question")
        (fallback,) = os.listdir(os.path.join(self.tmp, record.REFUSED_DIR))
        folder = os.path.join(self.tmp, record.REFUSED_DIR, fallback)
        self.assertIn(folder, str(ctx.exception))
        names = sorted(os.listdir(os.path.join(folder, "raw")))
        self.assertIn("hold.csv.gz", names)
        with open(os.path.join(folder, record.REFUSED_RECORD), encoding="utf-8") as fh:
            self.assertEqual(json.load(fh)["gate"], "RG-H1")
        with open(os.path.join(folder, "problems.txt"), encoding="utf-8") as fh:
            self.assertIn("forced at the end", fh.read())
        self.assertEqual([f for f in os.listdir(self.tmp) if f.startswith("RG-H1")], [])
        arm.close()


class PullIn(_Session):
    """The dead-zone step (``pull_in_check.py``): a limp joint resting outside its EEPROM window, the torque-on,
    the driver's pull-in wait and tower check, measured per joint, with the servos' dead zones."""

    def _run(self, dead_zone=None, skip_joint2=False):
        import pull_in_check  # noqa: PLC0415
        sim = self.sim_arm(present=arm_cases.HOME_TICKS[:5] + (1748,))   # the claw squeezed shut, 300 ticks out
        if dead_zone is not None:
            for sid in SIX:
                sim.servo(sid).db = dead_zone
        arm = self.arm(sim, tower_kit=True)
        asked = []

        def ask(prompt):
            asked.append((prompt, bool(arm.node._torque_on)))
            if "joint 2" in prompt:
                if skip_joint2:
                    return "s"
                sim.force_present(2, 1950)        # laid back on its stop, 98 ticks below its window
            return ""

        with self.quiet():
            pull_in_check.run(arm, _args(self.tmp), STARTED, ask=ask)
        doc, _folder = self.record("PULL-IN")
        return doc, asked, sim

    def test_one_tick_short_with_the_default_dead_zone(self):
        """The factory dead zone leaves the claw one tick outside its window; the driver's start tolerance (4
        ticks) judges the glide from there, so it is clear and runs. The tick outside is still recorded."""
        doc, asked, sim = self._run(skip_joint2=True)
        summary = doc["summary"]
        self.assertEqual(doc["verdict_by_script"], "no_bar")
        self.assertEqual(summary["dead_zones"], {str(sid): {"cw": 1, "ccw": 1} for sid in SIX})
        claw = summary["cases"]["claw_closed"]
        self.assertEqual(claw["before"]["6"]["excess_ticks"], 300)
        self.assertEqual(claw["after_pull_in"]["6"]["excess_ticks"], 1)
        self.assertEqual(claw["after_pull_in"]["6"]["side"], "below")
        self.assertEqual((claw["verdict"], claw["glide_ok"]), ("clear", True))
        self.assertEqual(summary["cases"]["joint2_back_stop"], {"skipped": True})
        self.assertEqual(summary["outside_after_pull_in"], [{"case": "claw_closed", "sid": 6, "excess_ticks": 1}])
        self.assertIn((bench_arm.LIMP_AT_END, True), asked, "asked before the torque goes off")
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)
        self.assertFalse([w for w in sim.write_log if w.addr < 40], "no EEPROM write")

    def test_beyond_the_start_tolerance_the_glide_is_unjudgeable(self):
        """A servo dead zone wider than the driver's start tolerance leaves the claw outside by more than 4
        ticks after the pull-in: the tower check cannot judge the glide, and the record names the joint."""
        doc, _asked, _sim = self._run(dead_zone=6.0, skip_joint2=True)
        claw = doc["summary"]["cases"]["claw_closed"]
        self.assertGreater(claw["after_pull_in"]["6"]["excess_ticks"], 4)
        self.assertEqual((claw["verdict"], claw["glide_ok"]), ("unjudgeable", False))
        self.assertEqual([e["sid"] for e in doc["summary"]["outside_after_pull_in"]], [6])

    def test_without_a_dead_zone_the_glide_is_judged_and_runs(self):
        doc, _asked, _sim = self._run(dead_zone=0.0)
        cases = doc["summary"]["cases"]
        for name in ("claw_closed", "joint2_back_stop"):
            with self.subTest(case=name):
                case = cases[name]
                self.assertEqual((case["verdict"], case["glide_ok"]), ("clear", True))
                self.assertTrue(all(j["excess_ticks"] == 0 for j in case["after_pull_in"].values()))
        self.assertEqual(cases["joint2_back_stop"]["before"]["2"]["excess_ticks"], 98)
        self.assertEqual(doc["summary"]["outside_after_pull_in"], [])


class B7(_Session):
    def _loose(self, mode="out_of_window", sid=1, model=None):
        sim = fs.SimBus(self.clock, goal_write_auto_torque=mode)
        sim.add_servo(fs.factory_servo(sid, model, raw=1500.0))
        return sim

    def test_the_three_answers_of_f3(self):
        for mode in ("off", "out_of_window", "always"):
            with self.subTest(mode=mode):
                self.clock = fs.SimClock()
                sim = self._loose(mode)
                bus = self.bus(sim)
                facts = b7.probe_goal_write(bus, driver_ast.load_driver(bus.fb, self.clock.time_module()),
                                            self.clock.time_module().sleep)
                self.assertEqual(b7.auto_torque_mode(facts), mode)
                self.assertTrue(facts["torque_off_at_end"])
                self.assertTrue(facts["restored"])
                self.assertEqual(sim.torque(1), 0)
                self.assertEqual((sim.read_register(1, 9, 2), sim.read_register(1, 11, 2)), (0, 4095))
                self.assertEqual(bus.eeprom_ids, frozenset())

    def test_the_record(self):
        sim = self._loose(model=fs.spec.STS3250_MODEL_NUMBER, sid=4)
        with self.quiet():
            facts = b7.run(self.bus(sim), _args(self.tmp), STARTED, ask=lambda q: "",
                           sleep=self.clock.time_module().sleep)
        doc, _folder = self.record("B7")
        self.assertEqual((doc["summary"]["sid"], doc["summary"]["model"]), (4, fs.spec.STS3250_MODEL_NUMBER))
        self.assertEqual(doc["verdict_by_script"], "no_bar")
        self.assertEqual(facts["goal_write_auto_torque"], "out_of_window")

    def test_refuses_the_assembled_arm_and_writes_nothing(self):
        sim = self.sim_arm()
        with self.assertRaises(SystemExit):
            b7.find_loose_servo(self.bus(sim))
        self.assertEqual(sim.write_log, [])


class B9(_Session):
    def test_the_arm_dump(self):
        sim = self.sim_arm()
        ports = [{"device": "COM5", "vid": "1A86", "pid": "55D3", "serial_number": "X", "description": "USB",
                  "manufacturer": "wch.cn", "location": "1-1", "hwid": "USB VID:PID=1A86:55D3"}]

        def runner(cmd, **kw):
            return subprocess.CompletedProcess(cmd, 0, stdout=f"{cmd[-1]} ok\n", stderr="")

        with self.quiet():
            summary = b9.run(self.bus(sim), _args(self.tmp, servos="arm", hat_port="COM5"), STARTED,
                             ports=lambda: ports, runner=runner)
        doc, _folder = self.record("B9")
        self.assertEqual(sorted(summary["servos"]), [str(s) for s in SIX])
        self.assertEqual(summary["servos"]["2"]["model"], fs.spec.STS3250_MODEL_NUMBER)
        self.assertEqual(summary["servos"]["4"]["min_position_limit"], 796)
        self.assertEqual(summary["servos"]["1"]["unread_registers"], [])
        self.assertEqual(sorted(summary["esptool"]), ["chip-id", "flash-id"])
        self.assertEqual(sim.write_log, [], "read only")
        self.assertEqual(doc["parameters"]["ids"], list(SIX))

    def test_loose_mode_needs_one_servo(self):
        sim = fs.SimBus(self.clock)
        sim.add_servo(fs.factory_servo(1))
        sim.add_servo(fs.factory_servo(2))
        with self.assertRaises(SystemExit):
            b9.servo_ids(self.bus(sim), "loose")


class VrChecks(_Session):
    def _moving_ask(self, sim, mapping=None, sign=1):
        calls = []

        def ask(question):
            joint = len(calls) + 1
            calls.append(question)
            sim.move_by((mapping or {}).get(joint, joint), sign * 230)
            return ""
        return ask

    def test_order_and_signs_pass(self):
        sim = self.sim_arm()
        with self.quiet():
            verdicts = vr_checks.run(self.bus(sim), _args(self.tmp, gate=["VR1", "VR3"], manual=None), STARTED,
                                     ask=self._moving_ask(sim))
        self.assertEqual(verdicts, {"VR1": "pass", "VR3": "pass"})
        self.record("VR1")
        self.record("VR3")
        self.assertEqual(sim.write_log, [])

    def test_a_swapped_cable_and_a_flipped_sign_fail(self):
        sim = self.sim_arm()
        with self.quiet():
            verdicts = vr_checks.run(self.bus(sim), _args(self.tmp, gate=["VR1", "VR3"], manual=None), STARTED,
                                     ask=self._moving_ask(sim, mapping={2: 3, 3: 2}, sign=-1))
        self.assertEqual(verdicts, {"VR1": "fail", "VR3": "fail"})

    def test_vr4_dry_run_writes_nothing(self):
        sim = self.sim_arm()
        with self.quiet():
            verdicts = vr_checks.run(self.bus(sim), _args(self.tmp, gate=["VR4"], manual=None), STARTED,
                                     ask=lambda q: "")
        doc, _folder = self.record("VR4")
        self.assertEqual(verdicts, {"VR4": "no_bar"})
        self.assertIsNone(doc["summary"]["stopped_by"])
        self.assertEqual(doc["summary"]["dry_run"]["profile_id"], "v1_studio")
        self.assertEqual(doc["summary"]["windows"]["4"], {"eeprom": [796, 3300], "designed": [796, 3300]})
        self.assertEqual(sim.write_log, [], "the dry run wrote nothing")

    def test_the_entered_gates(self):
        sim = self.sim_arm(present=(2048, 2465, 2465, 2048, 2048, 2560))
        answers = iter(["50.6", "n", "n", "4.0", "", "40", "38"])
        with self.quiet():
            verdicts = vr_checks.run(self.bus(sim), _args(self.tmp, gate=["VR9", "VR11", "VR16"], manual=None),
                                     STARTED, ask=lambda q: next(answers))
        self.assertEqual(verdicts, {"VR9": "pass", "VR11": "pass", "VR16": "pass"})
        doc, _folder = self.record("VR16")
        self.assertAlmostEqual(doc["summary"]["ratio"], 38 / 40)
        self.assertEqual(doc["summary"]["claw_tick"], 2560)

    def test_a_manual_gate(self):
        answers = iter(["Pass", "glide 3 s, HOME reached"])
        with self.quiet():
            verdicts = vr_checks.run(None, _args(self.tmp, gate=[], manual="VR6"), STARTED,
                                     ask=lambda q: next(answers))
        doc, _folder = self.record("VR6")
        self.assertEqual(verdicts, {"VR6": "no_bar"})
        self.assertEqual(doc["summary"], {"outcome": "pass", "values": "glide 3 s, HOME reached"})


if __name__ == "__main__":
    unittest.main()
