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
import builtins
import collections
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
import signal
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
for _p in (_BENCH, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from native_bench_hat import Typed, patient  # noqa: E402
from native_bench_watch import READS_S  # noqa: E402

import b2_power  # noqa: E402
import b7_goal_write_autotorque as b7  # noqa: E402
import b9_register_dump as b9  # noqa: E402
import reference_paths  # noqa: E402
import rg_h1_hold_home as rg  # noqa: E402
import vr_checks  # noqa: E402
from edubotics_devboard import arm_cases  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import bench_arm, bench_bus, driver_ast, gravity, keyboard, record, records  # noqa: E402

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
        word = keyboard.WORD.search(prompt)
        if word:
            return word.group(1)
        return (self.answers.pop(0) if self.answers else "") or ("n" if "(y/n)" in prompt else "")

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
        lines = Typed([[(0.5, "1.6")], [], [(2.0, "1.7")]])
        with self.quiet():
            verdict = rg.run(arm, _args(self.tmp, part="both", hold_s=4.0), STARTED,
                             ask=patient(lambda q: answers.append(q) or ("n" if "(y/n)" in q else "")), lines=lines)
        doc, folder = self.record("RG-H1")
        self.assertEqual(doc["verdict_by_script"], verdict)
        self.assertEqual(doc["gate"], "RG-H1")
        summary = doc["summary"]
        self.assertFalse(summary["interrupted"])
        self.assertGreaterEqual(summary["held_s"], 4.0)
        self.assertEqual(sorted(summary["whole"]), [str(sid) for sid in SIX])
        due = int(round(4.0 / rg.SAMPLE_PERIOD_S))
        self.assertEqual((summary["whole"]["3"]["due"], summary["whole"]["3"]["fresh"]), (due, due),
                         "one fresh sample every SAMPLE_PERIOD_S")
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

    def test_a_fall_past_the_end_of_the_map_is_counted_on(self):
        """Joint 2 falls back from tick 4080 through 4095: it reads 5, 40, 90. It fell 106 ticks, it did not turn a turn back."""
        driver = self.arm(self.sim_arm()).driver
        rad = driver["RAD_PER_TICK"]

        def pose(ticks):
            return [q * sign for q, sign in zip([0.0, ticks * rad, *[2048 * rad] * 4], driver["JOINT_SIGNS"])]
        fall = rg.Falling(types.SimpleNamespace(driver=driver), pose(4080))
        seen = [round(fall.on(pose(t))[1] / rad) for t in (4090, 5, 40, 90, 60)]
        self.assertEqual(seen, [4090, 4101, 4136, 4186, 4156])

    def test_ctrl_c_during_the_hold_writes_the_record_then_ends_as_at_home(self):
        """Ctrl+C at HOME (owner Q3, 2026-12-20): the record is written, then the question before the torque goes
        off is asked while the arm still holds, and only the way out after it switches the torque off."""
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

        asker = Asker(arm, [])
        with self.quiet(), self.assertRaises(KeyboardInterrupt):
            rg.run(arm, _args(self.tmp, part="both", hold_s=60.0), STARTED, ask=asker, lines=Interrupting())
        doc, _folder = self.record("RG-H1")
        self.assertTrue(doc["summary"]["interrupted"])
        self.assertEqual(doc["verdict_by_script"], "fail")
        self.assertTrue(any("held" in f for f in doc["summary"]["failures"]))
        self.assertNotIn("fall", doc["summary"])
        self.assertEqual(asker.limp_prompts(), [True], "asked while the arm still held")
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)
        with contextlib.redirect_stderr(io.StringIO()):
            arm.close()
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)

    def _refused_start(self, present, tower_kit, claw_dead_zone=None):
        """A HOME glide refused ``GLIDE_ATTEMPTS`` times: after each refusal the torque goes off BEFORE the operator
        is asked to move the arm by hand (mutants T3, T7), and the session ends limp with its record (verifier finding
        P15-2: a session that touched the arm writes one). Returns the prompts after the first question."""
        sim = self.sim_arm(present=present)
        if claw_dead_zone is not None:
            sim.servo(6).db = claw_dead_zone
        arm = self.arm(sim, tower_kit=tower_kit)
        asker = Asker(arm, [])
        with self.quiet():
            verdict = rg.run(arm, _args(self.tmp, part="hold", hold_s=2.0), STARTED, ask=asker,
                             lines=Typed())
        self.assertEqual(verdict, "fail")
        doc, _folder = self.record("RG-H1")
        self.assertEqual(doc["summary"]["refused"], f"home: no HOME glide after {rg.GLIDE_ATTEMPTS} attempts")
        self.assertEqual(asker.asked[0], (rg.announcement(_args(self.tmp, part="hold", hold_s=2.0)).question(), False))
        self.assertEqual([torqued for _prompt, torqued in asker.asked], [False] * len(asker.asked),
                         "every prompt to move the arm by hand comes after its torque-off")
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6)
        prompts = [prompt for prompt, _torqued in asker.asked[1:]]
        self.assertEqual([bool(keyboard.WORD.search(p)) for p in prompts], [k % 2 == 1 for k in range(len(prompts))],
                         "after his hands were at the arm the next torque-on has a question of its own")
        return prompts[::2]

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
        quiet = [[0.0, sid, 1, 120, 40, 0, 900.0, 200, 1] for sid in SIX]
        self.assertEqual(rg.judge(rg._stats(quiet, float("inf"), 1), 7200.0, 7200.0, []), [])
        hot = [[0.0, 3, 1, 120, 61, 0x20, 1600.0, 300, 0]] + [row for row in quiet if row[1] != 3]
        failures = rg.judge(rg._stats(hot, float("inf"), 1), 7200.0, 7200.0, [])
        self.assertEqual(len(failures), 4, failures)     # temperature, flags, torque off, current
        later = [[t] + row[1:] for t in (0.5, 1.0) for row in quiet if row[1] != 5]
        stale = rg._stats(quiet + later + [[0.5, 5, 0, None, None, None, None, None, None]], float("inf"), 4)
        self.assertEqual(rg.judge(stale, 7200.0, 7200.0, []),
                         [f"servo {sid}: {n} of 4 samples fresh (at least 95 % needed)"
                          for sid, n in ((1, 3), (2, 3), (3, 3), (4, 3), (5, 1), (6, 3))])
        self.assertEqual(rg.judge(rg._stats(quiet, float("inf"), 1), 7200.0, 7200.0, [[3.5, 3, "sag", -0.3]]),
                         ["stop rules crossed: servo 3 sag (first at 3.5 s)"])
        whole = rg._stats(quiet + later, float("inf"), 4)
        first_second = rg._stats(quiet + later, 0.5, 4)
        self.assertEqual((whole["1"]["due"], first_second["1"]["due"], first_second["1"]["fresh"]), (4, 2, 2),
                         "a window judges the samples due within it")


# Poses the hold must refuse before anything is sent to the arm (an explicit --pose), each for its own reason.
BELOW_JOINT2_LIMIT = (0.0, -0.1, 1.0, -1.1, 0.0)
IN_GOAL_EDGE_MARGIN = (0.0, 1.5708, 3.0, -1.4292, 0.0)       # joint 3 would be commanded 2.944 rad, not 3.0
NEAR_THE_TABLE = (0.0, 1.22, 0.9, -0.7, 0.0)                # a link box 9.7 mm above the table on the way
INTO_THE_TABLE = (0.0, 1.6, 0.9, -0.7, 0.0)                 # 80 mm into it
TOWARD_THE_TOWER = (0.9, 0.0, 1.4155, 0.5674, 0.0)          # the driver's tower check: 80 mm into the column
CLAW_TOWARD_THE_TOWER = (0.21, 0.26, 1.69, -0.43, -0.56)     # refused with the claw open, clear with it closed
SAFE_EXPLICIT = (0.2, 1.3, 2.3, -1.0, 0.3)                  # every check passes it, the tower kit's too
ABOVE_JOINT4_LIMIT = (0.0, 0.64, 0.64, 2.05, 0.0)           # the driver would clamp it to 1.9198 (mutant P3)
JOINT1_AT_ITS_LIMIT = (1.5708, 0.64, 0.64, 0.0, 0.0)        # 4e-6 rad outside the EEPROM window: unjudgeable (P9)
INTO_ITSELF = (0.686, 0.111, 0.767, -1.908, -1.454)         # the claw 43.6 mm into the upper arm, by the boxes (P15-8)
WAY_NEAR_THE_TABLE = (-0.274, 0.546, 0.677, -1.703, -1.481)  # its end 43.7 mm above the table, the way 17.9 mm (P11)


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
                self.assertEqual(gravity.holding_torques(fg, pose, 0.0, fg.V1_LINK_MASSES), fg.limp_gravity_torques(pose))
        # The weight calculation's own figures at D49's HOME (its report, computed apart from this code).
        self.assertEqual(tuple(round(t, 3) for t in gravity.holding_torques(fg, bench_arm.HOME_ARM_RAD)),
                         (0.236, -0.81, -0.158))
        # The payload hangs from the closed fingertip: 100 g there adds m·g·(its lever) to each joint.
        frames = fg.link_frames(rg.STRETCHED_ARM_RAD)
        rot, pos = frames[5]
        tip = [pos[i] + sum(rot[i][k] * gravity.FINGERTIP_IN_FRAME5_M[k] for k in range(3)) for i in range(3)]
        bare, loaded = (gravity.holding_torques(fg, rg.STRETCHED_ARM_RAD, g) for g in (0.0, 100.0))
        for j, extra in zip((2, 3, 4), (b - a for a, b in zip(bare, loaded))):
            lever = abs(tip[0] - frames[j][1][0])         # every joint axis lies across the arm (world y)
            self.assertAlmostEqual(abs(extra), 0.1 * gravity.GRAVITY_M_S2 * lever, places=6)
        self.assertEqual(gravity.FINGERTIP_IN_FRAME5_M, (0.0, 0.0, 0.1086))
        # The servos and their rated torque: the bus simulator's V1 has the same models on the same ids.
        self.assertEqual([(j, m) for j, m, _kgf_cm in gravity.HOLD_SERVOS], [(2, "STS3250"), (3, "STS3250"), (4, "STS3215")])
        names = {fs.spec.STS3250_MODEL_NUMBER: "STS3250", fs.spec.STS3215_MODEL_NUMBER: "STS3215"}
        for joint, model, _kgf_cm in gravity.HOLD_SERVOS:
            self.assertEqual(names[fs.V1_MODELS[joint - 1]], model)
        self.assertEqual({m: kgf_cm for _j, m, kgf_cm in gravity.HOLD_SERVOS}, {"STS3250": 16.0, "STS3215": 10.0})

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
                torques = gravity.holding_torques(fg, sagged, 100.0, gravity.CAD_MASSES_HIGH)
                sagged = pose[:1] + [q + c * t for q, c, t in zip(pose[1:4], compliance, torques)] + pose[4:]
            return max(pct for *_head, pct in gravity.torque_budget(fg, sagged, 100.0, gravity.CAD_MASSES_HIGH))

        self.assertLess(worst(q3), 60.0)
        self.assertGreaterEqual(worst(round(q3 - 0.01, 2)), 60.0)
        # the central masses, unsagged, at 100 g: the shoulder below half its rated torque
        self.assertLess(gravity.torque_budget(fg, rg.STRETCHED_ARM_RAD, 100.0)[0][4], 50.0)

    def test_the_stretched_budget(self):
        """Every number of ``STRETCHED_BUDGET`` recomputed; C1b's bound (60 % of each servo's rated torque, joints
        2–4) holds at every payload with the central masses and with every link at its outer-high mass."""
        fg = driver_ast.load_geometry()
        self.assertEqual([row[0] for row in rg.STRETCHED_BUDGET], [0, 20, 50, 100])
        for payload_g, *documented in rg.STRETCHED_BUDGET:
            got = gravity.torque_budget(fg, rg.STRETCHED_ARM_RAD, payload_g)
            with self.subTest(payload_g=payload_g):
                self.assertEqual([tuple(row) for row in documented],
                                 [(round(tau, 3), round(pct, 1)) for _j, _m, _rated, tau, pct in got])
        for masses in (gravity.CAD_MASSES, gravity.CAD_MASSES_HIGH):
            for payload_g in (0, 20, 50, 100):
                for joint, _m, _rated, _tau, pct in gravity.torque_budget(fg, rg.STRETCHED_ARM_RAD, payload_g, masses):
                    self.assertLess(pct, 60.0, (joint, payload_g))
        self.assertEqual(gravity.CAD_MASSES, tuple((f, kg, com) for f, kg, _hi, com in gravity.CAD_LINKS))
        self.assertEqual(gravity.CAD_MASSES_HIGH, tuple((f, hi, com) for f, _kg, hi, com in gravity.CAD_LINKS))
        self.assertAlmostEqual(sum(kg for _f, kg, _hi, _c in gravity.CAD_LINKS), 0.7053, places=4, msg="moving arm")
        self.assertAlmostEqual(sum(hi for _f, _kg, hi, _c in gravity.CAD_LINKS), 0.8584, places=4)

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
        tip = [pos[i] + sum(rot[i][k] * gravity.FINGERTIP_IN_FRAME5_M[k] for k in range(3)) for i in range(3)]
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
        self.assertGreaterEqual(fg.lowest_z(WAY_NEAR_THE_TABLE), 2 * rg.POSE_FLOOR_MARGIN_M,
                                "its end is clear: the way is not")
        cases = (("joint 2 below its limit", BELOW_JOINT2_LIMIT, False, "joint 2 at -0.1 rad lies outside"),
                 ("joint 4 above its limit", ABOVE_JOINT4_LIMIT, False, "joint 4 at 2.05 rad lies outside"),
                 ("joint 1 at its limit, on the tower", JOINT1_AT_ITS_LIMIT, True, "tower check answers unjudgeable"),
                 ("joint 3 in the goal edge margin", IN_GOAL_EDGE_MARGIN, False, "joint 3 at 3.0 rad lies within"),
                 ("a link near the table", NEAR_THE_TABLE, False, "9.7 mm above the table"),
                 ("the way near the table, the end clear", WAY_NEAR_THE_TABLE, False, "17.9 mm above the table"),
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
                           STARTED, ask=patient(), lines=Typed())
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
        self.assertIsNone(rg.pose_refusal(self.arm(self.sim_arm()), JOINT1_AT_ITS_LIMIT), "only the tower check")

    def test_a_typed_pose_whose_way_brings_the_arm_into_itself_is_refused(self):
        """A typed pose is judged by the server's self-collision model too (verifier finding P15-8): the claw 43.6 mm
        into the upper arm by the boxes, a pose every other check passes, is refused before anything is sent; the
        presets are clear of it; without numpy a typed pose is refused, naming the install."""
        parent = reference_paths.abspath(reference_paths.SERVER_PACKAGE_PARENT)
        if parent not in sys.path:
            sys.path.insert(0, parent)
        try:
            from physical_ai_server.workflow import arm_geometry  # noqa: F401, PLC0415
        except ImportError as exc:      # numpy: CI's native-tests installs it
            if os.environ.get("GITHUB_ACTIONS"):
                self.fail(f"the server package does not import: {exc}")
            self.skipTest(str(exc))
        self.assertIsNone(rg.pose_refusal(self.arm(self.sim_arm()), INTO_ITSELF))
        session = HoldSession(self, ("explicit", INTO_ITSELF), 0.0)
        session.arm.tower_kit = False
        with self.assertRaises(SystemExit) as ctx:
            session.run()
        self.assertIn("43.6 mm into each other", str(ctx.exception.code))
        self.assertEqual(session.sim.packets, [], "nothing on the bus")
        self.assertEqual(os.listdir(session.records), [], "no record")
        for name, pose in sorted(rg.HOLD_POSES.items()):
            with self.subTest(preset=name):
                self.assertIsNone(rg.self_collision_refusal(pose))
        real_import = builtins.__import__

        def without_numpy(name, *args, **kwargs):
            if name.startswith("physical_ai_server"):
                raise ImportError("No module named 'numpy'")
            return real_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", without_numpy):
            self.assertIn("python -m pip install numpy==1.26.4", rg.self_collision_refusal(SAFE_EXPLICIT))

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
                for joint, model, _rated, tau, pct in gravity.torque_budget(fg, arm_rad, payload_g):
                    self.assertIn(f"joint {joint}: {abs(tau):.2f} N·m, {pct:.0f} % of the {model}'s rated", session.out)
                self.assertLess(session.out.index("THE HOLD:"), session.out.index(f"Holding {where}."))

    def test_a_typed_pose_is_confirmed_after_its_estimate_before_anything_is_sent(self):
        """Every pose — a typed one (``explicit``) and each preset (owner Q4, 2026-12-20; verifier finding P15-11):
        its estimate first, then one question, answered before one byte reaches the bus; a typed pose's question asks
        to check it. Above 60 % of a servo's rated torque the estimate says WARNING and names the joints; nothing is
        refused on torque (HOME holds its elbow at 77 % with 100 g)."""
        steep = (0.0, 1.7, 2.3, -0.6, 0.0)      # 100 g: joints 2 and 3 above 60 %; unloaded, every joint below
        cases = ((("explicit", steep), 100.0, "the pose you typed (check it and its estimate above)", [2, 3]),
                 (("explicit", steep), 0.0, "the pose you typed (check it and its estimate above)", []),
                 (("stretched", rg.STRETCHED_ARM_RAD), 100.0, "the pose „stretched“ in 2.5 s, holds with 100 g at its fingertip", []),
                 (("home", bench_arm.HOME_ARM_RAD), 100.0, "It stands at HOME for 0 minutes with 100 g", [3]))
        fall = rg.announcement(_args(self.tmp, part="fall", hold_s=2.0))
        self.assertEqual((fall.word, "let fall 3 times" in fall.what), ("fall", True))
        fg = driver_ast.load_geometry()
        for pose, payload_g, words, warned in cases:
            with self.subTest(pose=pose[0], payload_g=payload_g):
                session = HoldSession(self, pose, payload_g, answers=[""] * 4)
                session.run()
                question = rg.announcement(session.args).question()
                self.assertIn(words, question)
                asks = session.of("ask")
                first = asks[0]
                self.assertEqual(first[0], question)
                self.assertEqual([entry[0] for entry in asks].count(question), 1, "asked once")
                self.assertEqual(first[2], 0, "asked before anything was sent to the arm")
                self.assertLess(session.out.index("THE HOLD:"), session.printed_before_ask(0))
                budget = {joint: pct for joint, _m, _r, _t, pct in gravity.torque_budget(fg, pose[1], payload_g)}
                if warned:
                    named = ", ".join(f"joint {j} ({budget[j]:.0f} %)" for j in warned)
                    self.assertIn(f"WARNING: above 60 % of the rated torque: {named}.", session.out)
                else:
                    self.assertNotIn("WARNING: above 60 %", session.out)
                self.assertGreaterEqual(session.record()["summary"]["held_s"], 2.0, "warned, never refused")

    def test_ctrl_c_at_the_question_of_a_typed_pose_sends_nothing(self):
        for pose in (("explicit", SAFE_EXPLICIT), ("stretched", rg.STRETCHED_ARM_RAD),
                     ("home", bench_arm.HOME_ARM_RAD)):
            with self.subTest(pose=pose[0]):
                session = HoldSession(self, pose, 20.0, answers=[KeyboardInterrupt])
                with self.assertRaises(KeyboardInterrupt):
                    session.run()
                session.leave()
                self.assertEqual(_writes_after(session.sim, 0), [], "nothing is written, the way out included: it only looks")
                self.assertEqual(os.listdir(session.records), [], "no record")


class HoldSession:
    """One RG-H1 session with the tower kit on a simulated V1 that starts at the old upright HOME, every step logged
    in order: ``("glide_home", ok)``, ``("glide_to", target)``, ``("held", six readings as the hold begins)``,
    ``("ask", prompt, torqued, packets on the bus so far)``, ``("torque_off",)``. ``events`` maps a call of the
    operator lines' ``drain`` (50 a second during the hold) to ``f(sim)``, whose list, if it returns one, is what
    that drain hands out (lines typed meanwhile); ``end_refused`` refuses the glide back
    to HOME after a hold away from it. An answer (in order, or ``by_prompt``: the first prompt starting with a key
    takes its value instead) that is an exception class is raised, a function is called with the simulator and
    returns the line. ``sim_kw`` goes to the simulated V1 (``goal_write_auto_torque``, ``torque``), ``present`` is
    where it lies (ticks; the upright HOME by default). A question asked while the loop runs (``ask_while``) is
    answered after ``wait_polls`` loop periods (the operator reading the meter), ``poll_events`` mapping a period's
    number to ``f(sim)``. The session is not left: ``leave()`` is ``main``'s ``with`` block ending. Each has its own
    clock and records folder."""

    def __init__(self, case, pose, payload_g, *, hold_s=2.0, part="hold", events=None, end_refused=False,
                 answers=(), out=None, by_prompt=None, sim_kw=None, wait_polls=0, poll_events=None,
                 present=(2048, 2465, 3011, 2635, 2048, 2635)):                    # the upright HOME
        self.case = case
        case.clock = fs.SimClock()
        self.sim = case.sim_arm(present=present, **(sim_kw or {}))
        self.arm = case.arm(self.sim, tower_kit=True)
        self.records = tempfile.mkdtemp(prefix="bench_hold_")
        case.addCleanup(shutil.rmtree, self.records, True)
        self.args = _args(self.records, part=part, hold_s=hold_s, pose=pose, payload_g=payload_g)
        self.events, self.end_refused, self.answers, self.live_out = dict(events or {}), end_refused, list(answers), out
        self.by_prompt = dict(by_prompt or {})
        self.wait_polls, self.poll_events = wait_polls, dict(poll_events or {})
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

        def glide_to(target, duration_s, on_tick=None, **kw):
            self.log.append(("glide_to", tuple(target)))
            return real_to(target, duration_s, on_tick, **kw)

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
        typed = None if action is None else action(self.sim)
        return typed if isinstance(typed, list) else []

    def ask(self, prompt):
        self.log.append(("ask", prompt, bool(self.arm.node._torque_on), len(self.sim.packets)))
        self.log.append(("printed", len(self._stdout.getvalue())))
        keys = [key for key in self.by_prompt if prompt.startswith(key)]
        if keys:
            answer = self.by_prompt.pop(keys[0])
        else:
            answer = self.answers.pop(0) if self.answers else ""
        word = keyboard.WORD.search(prompt)
        if isinstance(answer, str) and word and not keys:
            if answer:
                self.answers.insert(0, answer)      # meant for a question that takes it
            return word.group(1)
        if answer == "" and "(y/n)" in prompt:
            return "n"
        if isinstance(answer, type) and issubclass(answer, BaseException):
            raise answer
        return answer(self.sim) if callable(answer) else answer

    def ask_while(self, prompt, poll):
        for n in range(1, self.wait_polls + 1):
            action = self.poll_events.get(n)
            if action is not None:
                action(self.sim)
            poll()
        return self.ask(prompt)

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
        doc["_raw"] = {name: _raw_table(folders[0], name) for name in ("hold", "stop_rules", "hold_joints", "meter")}
        return doc

    def warnings(self):
        """The stop-rule warnings printed, in order."""
        return [line for line in self.out.splitlines() if "STOP RULE CROSSED" in line]


def _raw_table(folder, name):
    path = os.path.join(folder, "raw", f"{name}.csv.gz")
    if not os.path.exists(path):
        return None
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        return list(csv.reader(fh))


def _health(sid, current_raw=100, temperature_c=40, status=0, ok=True, load_raw=100, voltage_dv=120,
            torque_enable=1):
    if not ok:
        return bench_bus.Health(sid, False)
    return bench_bus.Health(sid, True, voltage_dv=voltage_dv, temperature_c=temperature_c, status=status, moving=0,
                            current_raw=current_raw, torque_enable=torque_enable, error_byte=0, position_raw=2048,
                            load_raw=load_raw)


_SERVO_ON_THE_LINE = r"\d+\.\d\d A \d+ °C \d+ % (\S+)"
_SAG_ON_THE_LINE = r"sag j2 [+-]\d\.\d{3} j3 [+-]\d\.\d{3} j4 [+-]\d\.\d{3} rad"
LIVE_LINE = re.compile(r"^ *(\d+) s \| " + r" \| ".join(f"s{sid} {_SERVO_ON_THE_LINE}" for sid in SIX)
                       + rf" \| {_SAG_ON_THE_LINE}$")


class HoldStopRules(_Session):
    """C1b's stop rules, live (conductor decision 2026-12-14; verifier findings P15-3 to P15-6 and P15-12): one line
    a second for all six servos and the hold's sag, and a WARNING with the terminal bell the moment a reading
    crosses a rule on ANY servo — its current above 90 % of ITS provisioned over-current trip, its load above 90 % of
    its own overload threshold, above 60 °C, an overload, over-current or voltage flag, its voltage below 10.8 V, its
    torque off — and then once a second while it lasts. The script never switches off or moves on a crossing (the
    operator's 12 V switch is the stop); it keeps recording, and the judgement fails."""

    def test_the_stop_currents_are_the_provisioned_trips(self):
        tool = driver_ast.load_tool()
        self.assertEqual(tool.PROTECTION_CURRENT, 310)
        self.assertEqual(rg.stop_currents_ma(), {sid: 0.9 * 310 * 6.5 for sid in SIX})
        self.assertAlmostEqual(rg.stop_currents_ma()[3], 1813.5, msg="the bench sheet's 1.8 A for servos 2 and 3")
        with mock.patch.object(tool, "PROTECTION_CURRENT", 200):
            self.assertEqual(rg.stop_currents_ma(), {sid: 0.9 * 200 * 6.5 for sid in SIX},
                             "read from the provisioning table, never a copy of its number")
        self.assertEqual(rg.STOP_VOLTAGE_DV, b2_power.BAR_MIN_VOLTAGE_DV, "B2's supply bar")

    def test_each_rule_on_its_own(self):
        stop, overload = 1813.5, 640.0
        rules = lambda h: [rule for rule, _value, _text in rg.stop_rule_crossings(h, stop, overload)]   # noqa: E731
        self.assertEqual(rules(_health(2, current_raw=279)), [], "1813.5 mA is the line, not above it")
        self.assertEqual(rules(_health(2, current_raw=280)), ["current_ma"])
        self.assertEqual(rules(_health(2, current_raw=-280)), ["current_ma"], "a current read with its sign")
        self.assertEqual(rules(_health(4, load_raw=576)), [], "90 % of 640 is the line, not above it")
        self.assertEqual(rules(_health(4, load_raw=577)), ["load"])
        self.assertEqual(rules(_health(4, load_raw=-577)), ["load"], "a load read with its sign")
        self.assertEqual(rules(_health(4, temperature_c=60)), [])
        self.assertEqual(rules(_health(4, temperature_c=61)), ["temperature_c"])
        self.assertEqual(rules(_health(3, status=0x20)), ["flags"])
        self.assertEqual(rules(_health(3, status=0x08)), ["flags"])
        self.assertEqual(rules(_health(3, status=0x01)), ["flags"])
        self.assertEqual(rules(_health(3, status=0x04)), [], "overheat is not one of C1b's flags")
        self.assertEqual(rules(_health(5, voltage_dv=108)), [])
        self.assertEqual(rules(_health(5, voltage_dv=107)), ["voltage_dv"])
        self.assertEqual(rules(_health(6, torque_enable=0)), ["torque_off"])
        self.assertEqual(rules(_health(2, ok=False)), [], "no reply is no crossing here (``Watch`` times it)")
        self.assertEqual(rules(_health(2, current_raw=300, temperature_c=70, status=0x28, load_raw=700,
                                       voltage_dv=100, torque_enable=0)),
                         ["current_ma", "load", "temperature_c", "flags", "voltage_dv", "torque_off"])
        self.assertEqual([r for r, _v, _t in rg.stop_rule_crossings(_health(4, load_raw=900), stop, None)], [],
                         "no load line where the servo's overload registers were not read")

    def test_a_quiet_hold_prints_one_line_a_second_and_no_warning(self):
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=4.0)
        session.run()
        lines = [m for m in (LIVE_LINE.match(line) for line in session.out.splitlines()) if m]
        self.assertEqual([int(m.group(1)) for m in lines], [0, 1, 2, 3])
        self.assertTrue(all(m.group(i) == "-" for m in lines for i in range(2, 8)))
        self.assertNotIn("STOP RULE", session.out)
        self.assertNotIn("\a", session.out)
        doc = session.record()
        self.assertEqual(doc["summary"]["stop_rules"], {"crossings": 0, "first": None})
        self.assertEqual(doc["parameters"]["stop_rules"]["current_ma"], {str(sid): 1813.5 for sid in SIX})
        self.assertEqual(doc["summary"]["overload_permille"], {str(sid): (120.0 if sid == 6 else 640.0) for sid in SIX},
                         "each servo's own Overload_Torque × Max_Torque_Limit (the claw's 150)")
        for sid in SIX:
            protection_s = doc["summary"]["protection"][str(sid)]["protection_time"] / 100
            self.assertLessEqual(rg.SAMPLE_PERIOD_S, protection_s / 4, "a warning well inside the servo's own timer")
        self.assertEqual(doc["verdict_by_script"], "pass")

    def _crossing(self, sid, act, rule, words):
        """A crossing on servo ``sid`` from the 1.48 s mark of a 4 s hold at the stretched pose: warned at the
        sample right after it, then with each second's line while it lasts."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, hold_s=4.0, events={75: act})
        session.run()
        warnings = session.warnings()
        self.assertGreaterEqual(len(warnings), 3, "at 1.5 s, then with the lines of 2 s and 3 s")
        for line in warnings:
            self.assertTrue(line.startswith("\a"), "the terminal bell")
            self.assertIn("SWITCH THE 12 V OFF NOW", line)
        self.assertIn(f"servo {sid} {words}", warnings[0])
        doc = session.record()
        self.assertEqual(doc["summary"]["held_s"], 4.0, "the hold went on to its end")
        due = int(round(4.0 / rg.SAMPLE_PERIOD_S))
        self.assertEqual((doc["summary"]["whole"]["2"]["due"], doc["summary"]["whole"]["2"]["fresh"]), (due, due),
                         "and kept recording")
        self.assertEqual(session.of("torque_off"), [], "the script switched nothing off")
        self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
        crossings = doc["_raw"]["stop_rules"][1:]
        self.assertTrue(crossings and all(row[1] == str(sid) for row in crossings), crossings)
        self.assertEqual(crossings[0][1:3], [str(sid), rule])
        self.assertAlmostEqual(float(crossings[0][0]), 1.5, delta=0.01, msg="the sample right after it")
        self.assertEqual(doc["summary"]["stop_rules"]["first"][1:3], [sid, rule])
        self.assertEqual(doc["verdict_by_script"], "fail")
        self.assertTrue(any(f.startswith(f"servo {sid}:") for f in doc["summary"]["failures"]), doc["summary"])
        return session

    def test_a_shoulder_current_above_its_stop_line(self):
        # servo 2's own load at the pose (about 255 per mille in the simulator) and 465 more: about 1.87 A, above
        # the 1.81 A stop line and under the 2.0 A trip that would cut it (its load crosses its line too)
        self._crossing(2, lambda sim: sim.set_external_load(2, 465), "current_ma", "current")

    def test_a_wrist_too_hot(self):
        self._crossing(4, lambda sim: sim.set_temperature(4, 61), "temperature_c", "61 °C")

    def test_an_overload_flag_on_the_shoulder(self):
        self._crossing(2, lambda sim: sim.force_status_bits(2, 0x20), "flags", "flag overload")

    def test_the_judgement_checks_every_loaded_servo(self):
        quiet = [[0.0, sid, 1, 120, 40, 0, 900.0, 200, 1] for sid in SIX]
        self.assertEqual(rg.judge(rg._stats(quiet, float("inf"), 1), 7200.0, 7200.0, []), [])
        for sid, current in ((2, 1600.0), (4, -1600.0), (3, -1600.0), (6, 1600.0)):
            with self.subTest(sid=sid, current=current):
                rows = [row if row[1] != sid else row[:6] + [current] + row[7:] for row in quiet]
                failures = rg.judge(rg._stats(rows, float("inf"), 1), 7200.0, 7200.0, [])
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
        due = int(round(5.0 / rg.SAMPLE_PERIOD_S))
        self.assertEqual(len(hold), len(SIX) * due, "all six servos read every SAMPLE_PERIOD_S for 5 s")
        self.assertEqual(len(times), due)
        for a, b in zip(times, times[1:]):
            self.assertAlmostEqual(b - a, rg.SAMPLE_PERIOD_S, delta=0.05)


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
            ("ask", rg.announcement(session.args).question()), "glide_home", "glide_to", "held",
            ("ask", rg.HOLD_DONE), ("ask", rg.BACK_HOME), "glide_home", ("ask", bench_arm.LIMP_AT_END), "torque_off"])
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
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, answers=[""] * 3)
        session.run()
        session.leave()
        self.assertEqual(session.kinds(), [("ask", rg.announcement(session.args).question()), "glide_home", "held",
                                           ("ask", rg.HOLD_DONE), ("ask", bench_arm.LIMP_AT_END), "torque_off"])
        self.assertNotIn("end_glide", session.record()["summary"])

    def test_a_refused_glide_home_leaves_the_arm_energised(self):
        """… and the last question tells the truth (verifier finding P15-9): the arm is energised, so the 12 V goes
        off first, with a hand under the forearm; it never says the arm is limp."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, end_refused=True, answers=[""] * 3)
        session.run()
        session.leave()
        self.assertEqual(session.kinds()[1:7], ["glide_home", "glide_to", "held", ("ask", rg.HOLD_DONE), ("ask", rg.BACK_HOME),
                                                "glide_home"])
        self.assertEqual(session.of("glide_home")[-1], (False,))
        self.assertEqual(session.of("torque_off"), [], "the script never switches the torque off")
        self.assertNotIn(bench_arm.LIMP_AT_END, [entry[0] for entry in session.of("ask")])
        self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6, "energised, where it stands")
        self.assertIn(rg.LEFT_AWAY_FROM_HOME, session.out)
        self.assertIn(session.arm.driver["TOWER_GLIDE_REFUSAL_DE"], session.out)
        self.assertEqual(session.of("ask")[-1][0], rg.LEFT_PROMPT, "then how to lay it down")
        self.assertTrue(session.of("ask")[-1][1], "asked about an arm that is energised indeed")
        self.assertNotIn("limp", rg.LEFT_PROMPT)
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


class _Glitching:
    """The simulated port with pyserial's write timeout (a ``SerialTimeoutException`` is an ``OSError``) on the next
    ``armed`` instructions written to it."""

    def __init__(self, port):
        self.port, self.armed, self.raised = port, 0, 0

    def __getattr__(self, name):
        return getattr(self.port, name)

    def write(self, data):
        if self.armed:
            self.armed -= 1
            self.raised += 1
            raise OSError("Write timeout")
        return self.port.write(data)


def _writes_after(sim, mark):
    """Every write (WRITE, SYNC_WRITE: a goal block, a Torque_Enable) among the packets from ``mark`` on."""
    return [p for p in sim.packets[mark:] if p.instr in (fs.WRITE, fs.SYNC_WRITE)]


def _left_energised(case, session, reason, said=rg.LEFT_AWAY_FROM_HOME, verdict="fail"):
    """``main``'s way out after a session that left the arm to the operator's 12 V switch: no torque-off was sent,
    the operator was told in capitals (``said``) and never asked the question before a torque-off, and the record
    names ``reason``. Returns the record."""
    session.leave()
    case.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
    case.assertEqual(session.of("torque_off"), [])
    case.assertIn(said, session.out)
    case.assertNotIn(bench_arm.LIMP_AT_END, [entry[0] for entry in session.of("ask")])
    doc = session.record()
    case.assertTrue((doc["summary"]["left_energised"] or "").startswith(reason), doc["summary"]["left_energised"])
    case.assertEqual(doc["verdict_by_script"], verdict)
    return doc


class HoldEndsWhereTheArmIs(_Session):
    """Where the arm is decides how a session ends, never what ended it (verifier finding P15-1; owner Q3,
    2026-12-20). Energised away from HOME (any pose but HOME, a glide under way included), every way out — Ctrl+C,
    an error, the end of the keyboard's input — leaves the arm energised, says so in capitals, writes the record,
    then raises again: a torque-off there drops a brake-less arm with its payload (IEC 60204-1's category 0). At
    HOME the record comes first, then the question before the torque goes off, which only an answer passes; limp,
    the record alone."""

    def _away(self, **kw):
        return HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=4.0, **kw)

    def test_end_of_input_at_hold_done(self):
        session = self._away(by_prompt={"Hold done": EOFError})
        with self.assertRaises(EOFError):
            session.run()
        doc = _left_energised(self, session, "error")
        self.assertIn("EOFError", doc["summary"]["error"])
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)

    def test_an_error_mid_hold(self):
        def defect(_sim):
            raise RuntimeError("a defect in the script")

        session = self._away(events={100: defect})
        with self.assertRaises(RuntimeError):
            session.run()
        doc = _left_energised(self, session, "error")
        self.assertIn("a defect in the script", doc["summary"]["error"])
        self.assertAlmostEqual(doc["summary"]["held_s"], 2.0, delta=0.05, msg="the time held is kept")
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)

    def test_a_port_error_mid_hold_is_a_failed_reading(self):
        """pyserial's write timeout on the three instructions written at the 2 s sample: the readings it hit fail,
        the hold goes on to its end, and the session ends as always."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=20.0)
        port = _Glitching(session.arm.bus._ser)
        session.arm.bus._ser = port
        session.events[101] = lambda _sim: setattr(port, "armed", 3)
        self.assertEqual(session.run(), "pass")
        self.assertEqual(port.raised, 3)
        session.leave()
        self.assertEqual(session.kinds()[-3:], ["glide_home", ("ask", bench_arm.LIMP_AT_END), "torque_off"])
        hold = session.record()["_raw"]["hold"][1:]
        failed = [row for row in hold if row[2] == "0"]
        self.assertEqual(len(failed), 3, "the three readings the timeouts hit")
        self.assertTrue(all(abs(float(row[0]) - 2.0) < 0.01 for row in failed), failed)

    def test_ctrl_c_at_home_asks_before_the_torque_goes_off(self):
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 100.0, hold_s=10.0, events={120: _interrupt})
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertEqual(session.of("torque_off"), [], "nothing switched off before the way out")
        limp = [entry for entry in session.of("ask") if entry[0] == bench_arm.LIMP_AT_END]
        self.assertEqual([entry[1] for entry in limp], [True], "asked once, while the arm still held")
        session.leave()
        self.assertEqual(session.kinds()[-2:], [("ask", bench_arm.LIMP_AT_END), "torque_off"])
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [0] * 6)
        summary = session.record()["summary"]
        self.assertTrue(summary["interrupted"])
        self.assertIsNone(summary["left_energised"])

    def test_no_answer_at_home_leaves_the_arm_energised(self):
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 100.0,
                              by_prompt={bench_arm.LIMP_AT_END: EOFError})
        with self.assertRaises(EOFError):
            session.run()
        session.leave()
        self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)
        self.assertIn(bench_arm.LEFT_ENERGISED, session.err)

    def test_ctrl_c_before_the_torque_on_neither_writes_nor_claims_an_energised_arm(self):
        session = self._away()
        session.arm.energise = lambda: _interrupt(session.sim)
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        session.leave()
        self.assertEqual(_torque_writes(session.sim), [], "the limp arm got no torque write at all")
        self.assertNotIn(rg.LEFT_AWAY_FROM_HOME, session.out)
        self.assertEqual(session.err, "")
        summary = session.record()["summary"]
        self.assertTrue(summary["interrupted"])
        self.assertIsNone(summary["left_energised"])

    def test_ctrl_c_during_the_glide_to_the_pose(self):
        """A glide under way is away from HOME (owner Q3): Ctrl+C there leaves the arm energised where the glide
        stopped, and the rail is emptied, so nothing ever resumes the leg. Also in its first periods, while the arm
        still reads within the driver's arrival tolerance of HOME: a glide that started is no HOME (mutant V8)."""
        for at in (2, 40):
            with self.subTest(period=at):
                session = self._away()
                real = session.arm.glide_to

                def glide_to(target, duration_s, on_tick=None, at=at, **kw):
                    def tick(a, k, t_s):
                        if on_tick is not None:
                            on_tick(a, k, t_s)
                        if k == at:
                            raise KeyboardInterrupt
                    return real(target, duration_s, tick, **kw)

                session.arm.glide_to = glide_to
                with self.assertRaises(KeyboardInterrupt):
                    session.run()
                self.assertEqual(session.arm.node._traj_points, [], "the leg is off the rail")
                _left_energised(self, session, "Ctrl+C away from HOME")
                self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)

    def test_a_torque_off_that_fails_after_a_refused_start_never_says_limp(self):
        """The HOME glide refused and the torque-off after it failing: the operator is never told the arm is limp; the
        session ends with the arm read back from the servos (energised: left to the 12 V switch)."""
        floor = (0.039, 3.023, 0.019, -1.356, 0.554, 0.90)       # the driver's floor refusal witness
        sim = self.sim_arm(present=tuple(2048 + int(round(v / fs.TICK_RAD)) for v in floor))
        arm = self.arm(sim)
        arm.torque_off = lambda: False
        asker = Asker(arm, [])
        with self.quiet() as out:
            self.assertEqual(rg.run(arm, _args(self.tmp, part="hold", hold_s=2.0), STARTED, ask=asker,
                                   lines=Typed()), "fail")
        self.assertNotIn(rg.LIFT_PROMPT, [prompt for prompt, _torqued in asker.asked])
        self.assertEqual(asker.asked[-1][0], rg.LEFT_PROMPT)
        self.assertIn(rg.LEFT_AWAY_FROM_HOME, out.getvalue())
        doc, _folder = self.record("RG-H1")
        self.assertEqual(doc["summary"]["refused"], "home: the torque-off after a refused HOME glide failed")
        self.assertEqual([sim.torque(sid) for sid in SIX], [1] * 6)

    def test_the_capitals_come_before_a_record_that_is_refused(self):
        """Away from HOME the operator is told to take the arm before the record is written: a record refused at the
        end (its data kept) cannot swallow the warning."""
        session = self._away(end_refused=True)
        real = record.record_problems
        with mock.patch.object(record, "record_problems",
                               lambda doc: real(doc) + (["forced at the end"] if doc["raw_files"] else [])):
            with self.assertRaises(record.RecordRefused):
                session.run()
        self.assertIn(rg.LEFT_AWAY_FROM_HOME, session.out)
        session.leave()
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)

    def test_the_state_read_back_from_the_servos(self):
        """``ArmState.measure``: limp only when all six servos read Torque_Enable 0; one that holds, or one that does
        not answer, is never taken for limp."""
        for case, holds, silent in (("limp", (), ()), ("one holds", (3,), ()), ("one silent", (), (5,))):
            with self.subTest(case=case):
                sim = self.sim_arm()
                for sid in holds:
                    fs._hold(sim.servo(sid))
                for sid in silent:
                    sim.set_silent(sid)
                state = rg.ArmState(self.arm(sim))
                state.measure()
                self.assertEqual(state.where, "limp" if case == "limp" else "away")

    def test_ctrl_c_right_after_the_torque_on_is_read_back_as_energised(self):
        """An energise that ends by Ctrl+C after its torque-on (the step did not finish): the end reads the servos
        (energised: away) instead of taking the arm for limp, and says so in capitals."""
        session = self._away()
        real = session.arm.energise

        def energise_then_interrupt():
            real()
            raise KeyboardInterrupt

        session.arm.energise = energise_then_interrupt
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        _left_energised(self, session, "Ctrl+C away from HOME")
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)

    def test_every_question_comes_after_the_lines_before_it(self):
        """The session's lines are written by their own thread; each question waits for those put before it
        (``LivePrinter.flush``), so a prompt never lands in the middle of the lines it follows."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, answers=[""] * 3)
        real = rg.LivePrinter.flush

        def logged(printer):
            session.log.append(("flush",))
            return real(printer)

        with mock.patch.object(rg.LivePrinter, "flush", logged):
            session.run()
        kinds = [entry[0] for entry in session.log if entry[0] != "printed"]
        asks = [i for i, kind in enumerate(kinds) if kind == "ask"]
        self.assertEqual(len(asks), 4)
        self.assertTrue(all(kinds[i - 1] == "flush" for i in asks[1:]), kinds)
        self.assertNotEqual(kinds[asks[0] - 1] if asks[0] else None, "flush", "the first: no lines yet")

    def test_an_arm_an_earlier_run_left_energised_and_refused_its_home_glide(self):
        """The 12 V stayed on after an earlier run left the arm energised where the driver's floor check refuses the
        HOME glide: this run's torque-on and its refusal end without a torque-off (the arm did not lie limp, so a
        torque-off would drop it), left to the 12 V switch (mutant R4)."""
        floor = tuple(2048 + int(round(v / fs.TICK_RAD)) for v in (0.039, 3.023, 0.019, -1.356, 0.554, 0.90))
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, sim_kw={"torque": True}, present=floor)
        self.assertEqual(session.run(), "fail")
        doc = _left_energised(self, session, "refused away from HOME")
        self.assertTrue(doc["summary"]["energised_at_start"])
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)

    def test_an_arm_an_earlier_run_left_energised_is_never_dropped(self):
        """The 12 V stayed on after an earlier run left the arm energised: a pose refused before anything is sent,
        and Ctrl+C at the first question, end this run without a torque-off."""
        for case in ("refused", "ctrl+c"):
            with self.subTest(case=case):
                pose = ("explicit", INTO_THE_TABLE) if case == "refused" else ("stretched", rg.STRETCHED_ARM_RAD)
                session = HoldSession(self, pose, 0.0, answers=[KeyboardInterrupt], sim_kw={"torque": True})
                with self.assertRaises(SystemExit if case == "refused" else KeyboardInterrupt):
                    session.run()
                session.leave()
                self.assertEqual(session.sim.write_log, [])
                self.assertEqual([session.sim.torque(sid) for sid in SIX], [1] * 6)


class StartOfTheHold(_Session):
    """The glide to a hold's pose reads its start again while a reply is missing; a glide that is refused all the
    same ends at HOME like a hold there — the record, then the question before the torque goes off (verifier finding
    P15-2, mutant T5)."""

    def _session(self, drops):
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 100.0)
        real = session.arm.glide_to

        def glide_to(target, duration_s, on_tick=None, **kw):
            session.sim.drop_replies(3, count=drops, addr=56)
            return real(target, duration_s, on_tick, **kw)

        session.arm.glide_to = glide_to
        return session

    def test_one_dropped_reply_at_the_glide_to_the_pose_is_read_again(self):
        session = self._session(1)
        self.assertEqual(session.run(), "pass")
        (held,) = session.of("held")
        for reading, q in zip(held[0], rg.STRETCHED_ARM_RAD + (bench_arm.CLAW_OPEN_RAD,)):
            self.assertAlmostEqual(reading, q, delta=0.03)

    def test_a_refused_glide_to_the_pose_ends_at_home_like_a_hold_there(self):
        session = self._session(bench_arm.GLIDE_READ_ATTEMPTS)
        self.assertEqual(session.run(), "fail")
        self.assertEqual(session.of("held"), [], "no hold at HOME under the pose's name")
        self.assertEqual(session.kinds()[-1], ("ask", bench_arm.LIMP_AT_END))
        self.assertTrue(session.of("ask")[-1][1], "asked while the arm still held")
        self.assertEqual(session.of("torque_off"), [])
        session.leave()
        self.assertEqual(session.kinds()[-1], "torque_off")
        doc = session.record()
        self.assertTrue(doc["summary"]["refused"].startswith("stretched: no reading"), doc["summary"])
        self.assertTrue(any("refused" in f for f in doc["summary"]["failures"]), doc["summary"]["failures"])


class ServoResetSeenLive(_Session):
    """A servo that resets (a brown-out: it powers on with ``Torque_Enable`` 0, so the arm falls) is a stop rule,
    warned at the sample after it; from then on nothing glides — a goal write may energise a limp servo by itself
    (F3; bench B7 has not measured it, so each of the simulator's three answers is run) — the glide back to HOME is
    recorded as refused with the reset named, the arm is left to the operator's 12 V switch, and torque comes back
    only through a new run's torque-on, the driver's (verifier finding P15-3)."""

    def test_a_brown_out_mid_hold(self):
        for auto in fs.AUTO_TORQUE_MODES:
            with self.subTest(goal_write_auto_torque=auto):
                mark = {}

                def brown_out(sim, mark=mark):
                    mark["packets"] = len(sim.packets)
                    sim.brown_out()

                session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=4.0,
                                      events={100: brown_out}, sim_kw={"goal_write_auto_torque": auto})
                self.assertEqual(session.run(), "fail")
                warnings = session.warnings()
                self.assertTrue(warnings and "Torque_Enable 0" in warnings[0], warnings)
                self.assertEqual(_writes_after(session.sim, mark["packets"]), [], "nothing glides or energises")
                self.assertEqual(session.of("glide_home")[1:], [], "no glide back is tried")
                hold_done = [entry[0] for entry in session.of("ask") if entry[0].startswith("Hold done")]
                self.assertEqual(hold_done, [rg.HOLD_DONE_RESET])
                doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
                self.assertFalse(doc["summary"]["end_glide"]["ok"])
                self.assertIn("Torque_Enable 0", doc["summary"]["end_glide"]["message"])
                self.assertEqual([session.sim.torque(sid) for sid in SIX], [0] * 6, "no write energised it")

    def test_a_reset_in_the_hold_is_kept_however_the_hold_ends(self):
        """Servo 3 resets during a hold at HOME, then Ctrl+C or a defect ends the hold: the reset is still the end's
        (the arm no longer stands at HOME), so the question before a torque-off is never asked and nothing is
        switched off — five servos still hold what the sixth dropped."""
        def defect(_sim):
            raise RuntimeError("a defect in the script")

        for end, raised in ((_interrupt, KeyboardInterrupt), (defect, RuntimeError)):
            with self.subTest(end=raised.__name__):
                session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 50.0, hold_s=10.0,
                                      events={100: lambda sim: sim.brown_out([3]), 150: end})
                with self.assertRaises(raised):
                    session.run()
                doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
                self.assertIn("servo 3 reads Torque_Enable 0", doc["summary"]["reset"])
                self.assertEqual([session.sim.torque(sid) for sid in SIX], [1, 1, 0, 1, 1, 1])

    def test_a_reset_while_hold_done_waits_refuses_the_glide_back(self):
        """The glide back reads the reset at its start and latches it like one during a glide (verifier finding
        RVQ-1): nothing written after it, the end names the reset."""
        mark = {}

        def reset_then_enter(sim):
            mark["packets"] = len(sim.packets)
            sim.brown_out([2])
            return ""

        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0,
                              by_prompt={"Hold done": reset_then_enter})
        self.assertEqual(session.run(), "fail")
        self.assertEqual(_writes_after(session.sim, mark["packets"]), [])
        doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
        self.assertIn("servo 2 reads Torque_Enable 0", doc["summary"]["end_glide"]["message"])
        self.assertIn("servo 2 reads Torque_Enable 0", doc["summary"]["reset"])

    def test_nothing_glides_after_a_reset_even_once_the_servo_reads_powered(self):
        """A reset latched in the hold stays the end of motion: when the servo reads Torque_Enable 1 again before
        ``Hold done`` is answered (energised by something else), nothing glides back all the same; a new run
        energises it through the driver's torque-on."""
        mark = {}

        def powered_again(sim):
            sim.servo(3).reg[40] = 1
            mark["packets"] = len(sim.packets)
            return ""

        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=4.0,
                              events={100: lambda sim: sim.brown_out([3])}, by_prompt={"Hold done": powered_again})
        self.assertEqual(session.run(), "fail")
        self.assertEqual(_writes_after(session.sim, mark["packets"]), [])
        _left_energised(self, session, "servo reset", said="A SERVO RESET (")

    def test_a_reset_during_the_glide_to_the_pose_stops_it(self):
        mark = {}
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, sim_kw={"goal_write_auto_torque": "off"})
        real = session.arm.glide_to

        def glide_to(target, duration_s, on_tick=None, **kw):
            def tick(a, k, t_s):
                if k == 30:
                    mark["packets"] = len(session.sim.packets)
                    session.sim.brown_out([3])
                if on_tick is not None:
                    on_tick(a, k, t_s)
            return real(target, duration_s, tick, **kw)

        session.arm.glide_to = glide_to
        self.assertEqual(session.run(), "fail")
        self.assertEqual(_writes_after(session.sim, mark["packets"]), [], "stopped in the tick that saw it")
        self.assertEqual(session.arm.node._traj_points, [], "the leg is off the rail: nothing resumes it")
        self.assertEqual(session.of("held"), [])
        doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
        self.assertIn("servo 3", doc["summary"]["reset"])

    def test_a_reset_during_the_first_glide_home_ends_without_a_torque_off(self):
        """A reset while the arm glides up from where it lay: the glide stops, nothing switches the torque off (the
        refused-glide path's torque-off would drop what still holds) and nothing is tried again."""
        mark, calls = {}, []
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, sim_kw={"goal_write_auto_torque": "off"})
        real = session.arm.glide_home

        def glide_home(on_tick=None):
            calls.append(on_tick)

            def tick(a, k, t_s):
                if k == 30 and "packets" not in mark:
                    mark["packets"] = len(session.sim.packets)
                    session.sim.brown_out([2])
                if on_tick is not None:
                    on_tick(a, k, t_s)
            return real(tick)

        session.arm.glide_home = glide_home
        self.assertEqual(session.run(), "fail")
        self.assertEqual(_writes_after(session.sim, mark["packets"]), [])
        self.assertEqual(len(calls), 1, "one glide, not tried again")
        self.assertEqual(session.of("glide_to"), [])
        _left_energised(self, session, "servo reset", said="A SERVO RESET (")


class HoldStopRulesMore(_Session):
    """The stop rules C1b's sheet lists and the old tool did not watch live: the arm sagging off its pose (bound:
    the V1's design droop envelope until the bench measures the sag, owner Q2), a bus that no longer answers, the
    load the servo's own overload protection trips on — every servo of the six (verifier findings P15-4, P15-5,
    P15-6, P15-12)."""

    def test_a_sag_is_a_stop_rule(self):
        def slip(sim):
            sim.place(3, sim.present(3) - int(round(0.3 / fs.TICK_RAD)))

        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=4.0, events={100: slip})
        self.assertEqual(session.run(), "fail")
        warnings = session.warnings()
        self.assertTrue(warnings and all("joint 3 0.30 rad off where it settled" in w for w in warnings), warnings)
        self.assertTrue(warnings[0].startswith("\a"))
        doc = session.record()
        self.assertAlmostEqual(doc["summary"]["sag_rad"]["growth"]["3"], -0.30, delta=2 * fs.TICK_RAD)
        self.assertTrue(any("sag" in f for f in doc["summary"]["failures"]), doc["summary"]["failures"])
        self.assertEqual(session.of("torque_off"), [], "a warning, never a stop by the script")

    def test_the_sag_growth_bound_at_its_edge(self):
        """Owner Q-RV1 (2026-12-20, replacing Q2's absolute envelope): the stop is the sag's growth since the hold's
        first reading, ``SAG_GROWTH_BOUND_RAD`` on each of joints 2–4. Joint 3 slipping 10 ticks (0.015 rad) stays
        inside it; 20 ticks (0.031 rad) cross it."""
        self.assertEqual(rg.SAG_GROWTH_BOUND_RAD, 0.02)
        for ticks, crossed in ((10, False), (20, True)):
            with self.subTest(ticks=ticks):
                session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, hold_s=2.0,
                                      events={25: lambda sim, ticks=ticks: sim.place(3, sim.present(3) - ticks)})
                self.assertEqual(session.run(), "fail" if crossed else "pass")
                self.assertEqual(any("joint 3" in w and "off where it settled" in w for w in session.warnings()),
                                 crossed)

    def test_the_settled_sag_is_measured_and_stops_nothing(self):
        """C1b's measurement: the arm settles 0.05 rad off its commanded pose on joint 3 (a load on a P-only loop) and
        stays there. The settled sag is recorded per joint, nothing is warned and the hold passes (verifier question
        Q-RV1: the old absolute envelope, 0.025 rad there, stopped a hold for its static compliance)."""
        offset = int(round(0.05 / fs.TICK_RAD))
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=4.0,
                              events={1: lambda sim: sim.place(3, sim.present(3) - offset)})
        self.assertEqual(session.run(), "pass")
        self.assertEqual(session.warnings(), [])
        sag = session.record()["summary"]["sag_rad"]
        self.assertAlmostEqual(sag["settled"]["3"], -0.05, delta=2 * fs.TICK_RAD)
        self.assertAlmostEqual(sag["growth"]["3"], 0.0, delta=2 * fs.TICK_RAD)
        self.assertEqual(sorted(sag["settled"]), ["2", "3", "4"])

    def test_a_silent_servo_is_no_fresh_reading(self):
        """Servo 5's cable comes loose 2 s into a 30 s hold at HOME: the samples stay on the wall clock although
        every loop period now waits for its reply, none of servo 5's readings after it is recorded as one, the bus
        failure is a stop rule, and the hold cannot pass on too few fresh samples."""
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=30.0,
                              events={100: lambda sim: sim.set_silent(5)})
        self.assertEqual(session.run(), "fail")
        doc = session.record()
        due = int(round(30.0 / rg.SAMPLE_PERIOD_S))
        silent_at = 99 * 0.02
        fresh_before = int(silent_at // rg.SAMPLE_PERIOD_S) + 1
        whole = doc["summary"]["whole"]
        self.assertEqual(sorted(whole), [str(sid) for sid in SIX])
        self.assertEqual((whole["5"]["due"], whole["5"]["fresh"]), (due, fresh_before))
        for sid in (1, 2, 3, 4, 6):
            self.assertEqual((whole[str(sid)]["due"], whole[str(sid)]["fresh"]), (due, due), sid)
        self.assertIn(f"servo 5: {fresh_before} of {due} samples fresh (at least 95 % needed)",
                      doc["summary"]["failures"])
        joints = doc["_raw"]["hold_joints"][1:]
        self.assertTrue(all(float(row[0]) < silent_at for row in joints if row[1] == "5"), "no stale joint row")
        self.assertEqual(len([row for row in joints if row[1] == "5"]), fresh_before)
        warnings = [w for w in session.warnings() if "servo 5" in w and "no reading" in w]
        self.assertTrue(warnings and warnings[0].startswith("\a"), session.warnings())
        rules = {(row[1], row[2]) for row in doc["_raw"]["stop_rules"][1:]}
        self.assertIn(("5", "no_reading"), rules)
        self.assertIn(("0", "bus_fault"), rules, "the driver's own latch: its 50 Hz reads stopped too")

    def test_the_load_the_overload_protection_trips_on(self):
        """The wrist's output raised to 660 per mille at the 1 s mark of a stretched hold: above 90 % of its own
        overload threshold (Overload_Torque 80 % of Max_Torque_Limit 800, read from the servo) and still under the
        current line. The warning comes before the servo's 2 s protection timer runs out."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, hold_s=6.0,
                              events={50: lambda sim: sim.set_external_load(4, 660 - sim.load(4))})
        self.assertEqual(session.run(), "fail")
        warnings = session.warnings()
        self.assertTrue(warnings, session.out[-2000:])
        self.assertIn("servo 4 load 66 % above 58 % (90 % of its 64 % overload threshold)", warnings[0])
        first = session.record()["_raw"]["stop_rules"][1]
        self.assertEqual(first[1:3], ["4", "load"])
        self.assertLess(float(first[0]) - 49 * 0.02, 2.0, "before the servo's own protection time")

    def test_the_drivers_lines_during_a_glide_never_wait_for_the_terminal(self):
        """A status bit mid-glide makes the driver say a line; a console that takes no output (selection mode)
        must not stop the glide's goal writes: the session's lines, the driver's included, go through the hold's
        printer thread (verifier finding P15-7)."""
        live = io.StringIO()
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, out=live)
        stalled = []

        def stalling_print(text):
            stalled.append(text)
            self.clock.advance(1_000_000)

        session.arm.node.say = stalling_print
        real = session.arm.glide_to

        def glide_to(target, duration_s, on_tick=None, **kw):
            def tick(a, k, t_s):
                session.sim.force_status_bits(2, 0x01 if 40 <= k < 60 else 0)
                if on_tick is not None:
                    on_tick(a, k, t_s)
            return real(target, duration_s, tick, **kw)

        session.arm.glide_to = glide_to
        session.run()
        self.assertEqual(stalled, [])
        self.assertIn("[WARNUNG] Servo 2 meldet", live.getvalue())
        self.assertIs(session.arm.node.say, stalling_print, "restored after the session")


class HoldMutantsKilled(_Session):
    """Behaviours the verifier's mutants showed no test held (VERIFY-P15 §3: R5, R10, R12, S9, H3)."""

    def test_no_fall_after_the_arm_was_left_energised(self):
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, part="both", end_refused=True)
        session.run()
        self.assertEqual(session.kinds()[-2:], ["glide_home", ("ask", rg.LEFT_PROMPT)])
        self.assertEqual(session.of("torque_off"), [])
        self.assertNotIn("fall", session.record()["summary"])

    def test_a_torque_off_that_fails_in_the_falls_ends_them(self):
        """A fall's torque-off that fails leaves the arm, maybe energised, at the fall's pose: no further fall is
        glided to, and the end reads the servos (energised: left to the 12 V switch)."""
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, part="fall")
        session.arm.torque_off = lambda: False
        session.run()
        summary = session.record()["summary"]
        self.assertEqual(list(summary["fall"]), ["home"])
        self.assertFalse(summary["fall"]["home"]["torque_off_ok"])
        self.assertEqual(session.of("glide_to"), [], "no glide to the next fall's start")
        _left_energised(self, session, "energised away from HOME at the end", verdict="no_bar")

    def test_the_meter_reading_at_hold_done_is_kept(self):
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, by_prompt={"Hold done": "1.3"})
        session.run()
        meter = session.record()["_raw"]["meter"][1:]
        self.assertEqual([row[1] for row in meter], ["1.3"])
        self.assertGreaterEqual(float(meter[0][0]), 2.0)

    def test_ctrl_c_in_the_falls_after_a_good_glide_home(self):
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, part="both",
                              by_prompt={"THE ARM FALLS from „home“": KeyboardInterrupt})
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertNotIn(rg.LEFT_AWAY_FROM_HOME, session.out)
        self.assertEqual([entry[1] for entry in session.of("ask") if entry[0] == bench_arm.LIMP_AT_END], [True])
        session.leave()
        self.assertEqual(session.kinds()[-1], "torque_off")
        self.assertEqual([session.sim.torque(sid) for sid in SIX], [0] * 6)

    def test_ctrl_c_mid_hold_keeps_the_time_held(self):
        """... and a meter reading typed just before it (drained once more after the hold, mutant S9)."""
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=10.0,
                              events={120: _interrupt, 121: lambda _sim: [(2.38, "1.4")]})
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        doc = session.record()
        summary = doc["summary"]
        self.assertAlmostEqual(summary["held_s"], 119 * 0.02, delta=0.05)
        self.assertIn("held 2 s of 10 s", summary["failures"])
        self.assertEqual(doc["_raw"]["meter"][1:], [["2.38", "1.4"]])

    def test_the_meter_prompt_after_the_first_part(self):
        with mock.patch.object(rg, "FIRST_PART_S", 2.0):
            session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=4.0)
            session.run()
        prompts = [line for line in session.out.splitlines() if "15 minutes held" in line]
        self.assertEqual(len(prompts), 1)
        lines = session.out.splitlines()
        before = [m for m in (LIVE_LINE.match(line) for line in lines[:lines.index(prompts[0])]) if m]
        self.assertEqual(int(before[-1].group(1)), 2, "printed with the first sample at or after the mark")


class _SleepEvent:
    """The arm's clock; its ``sleep`` fires ``action()`` once, at the simulated instant ``at`` (or at the start of
    the first sleep after it): a reset between two loop periods, where nothing reads or writes."""

    def __init__(self, time_module):
        self._time, self.at, self.action, self.fired_us = time_module, None, None, None

    def monotonic(self):
        return self._time.monotonic()

    def sleep(self, seconds):
        now = self._time.monotonic()
        if self.at is not None and self.fired_us is None and self.at <= now + seconds:
            self._time.sleep(max(0.0, self.at - now))
            self.fired_us = int(round(self._time.monotonic() * 1e6))
            self.action()
            self._time.sleep(max(0.0, now + seconds - self._time.monotonic()))
        else:
            self._time.sleep(seconds)


class RoundTwo(_Session):
    """The re-verification's findings (VERIFY-RV-P15, 2026-12-20), each on the bus simulator."""

    def _goals_after(self, sim, sid, t_us):
        return [w for w in sim.write_log if w.sid == sid and w.addr == 41 and len(w.data) == 7 and w.t_us > t_us]

    def test_a_reset_while_hold_done_waits_with_the_falls_to_come(self):
        """RVQ-1: ``--part both``, the claw resets while ``Hold done`` waits at HOME. The falls' first glide finds it:
        latched as the reset it is, no torque-off at HOME without the question, nothing energised again, the record
        fails and names it."""
        mark = {}

        def reset_then_enter(sim):
            mark["packets"] = len(sim.packets)
            sim.brown_out([6])
            return ""

        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 100.0, part="both",
                              by_prompt={"Hold done": reset_then_enter})
        self.assertEqual(session.run(), "fail")
        self.assertEqual(_writes_after(session.sim, mark["packets"]), [], "no Torque_Enable write, no goal")
        doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
        self.assertIn("servo 6 reads Torque_Enable 0", doc["summary"]["reset"])

    def test_a_silent_servo_while_hold_done_waits_with_the_falls_to_come(self):
        """RVQ-1's other variant: servo 5 goes silent. The falls' glides are refused (no Torque_Enable reading), the
        arm energised at HOME is never switched off without the question, the operator is never told to turn a joint
        for a servo that does not answer, and the end, unable to read the arm, leaves it to the 12 V switch."""
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 100.0, part="both",
                              by_prompt={"Hold done": lambda sim: (sim.set_silent(5), "")[1]})
        self.assertEqual(session.run(), "fail")
        session.leave()
        self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
        asked = [entry[0] for entry in session.of("ask")]
        self.assertFalse([a for a in asked if a.startswith("Turn the named joint")], asked)
        self.assertNotIn(bench_arm.LIMP_AT_END, asked)
        self.assertIn(rg.LEFT_UNREAD, session.out)
        self.assertNotIn(rg.LEFT_AWAY_FROM_HOME, session.out)

    def _end_glide_silent(self, which):
        """Servo 5 goes silent 40 periods into the ``which``-th HOME glide of a stretched hold with 100 g."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 100.0)
        real, calls = session.arm.glide_home, []

        def glide_home(on_tick=None):
            calls.append(on_tick)

            def tick(a, k, t_s):
                if len(calls) == which and k == 40:
                    session.sim.set_silent(5)
                if on_tick is not None:
                    on_tick(a, k, t_s)
            return real(tick)

        session.arm.glide_home = glide_home
        return session

    def test_a_driver_stop_in_the_glide_back_is_no_arrival(self):
        """RVQ-4: the driver halts the glide back (a servo silent for a second): the arm stands between the pose and
        HOME, so no question before a torque-off, no torque-off, and the record says the glide back did not end."""
        session = self._end_glide_silent(2)
        self.assertEqual(session.run(), "fail")
        doc = _left_energised(self, session, "the glide back to HOME was refused")
        self.assertFalse(doc["summary"]["end_glide"]["ok"])
        self.assertIn("stopped", doc["summary"]["end_glide"]["message"])

    def test_a_driver_stop_in_the_first_glide_is_no_arrival(self):
        session = self._end_glide_silent(1)
        self.assertEqual(session.run(), "fail")
        self.assertEqual(session.of("held"), [])
        doc = _left_energised(self, session, "refused away from HOME")
        self.assertIn("stopped", doc["summary"]["refused"])

    def test_a_driver_stop_in_the_glide_to_the_pose_is_no_arrival(self):
        """RVQ-4 from HOME: the glide to the pose stops part-way. The arm is away (it left HOME), whatever a reading
        can or cannot say at the end (mutant S5)."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 100.0)
        real = session.arm.glide_to

        def glide_to(target, duration_s, on_tick=None, **kw):
            def tick(a, k, t_s):
                if k == 40:
                    session.sim.set_silent(5)
                if on_tick is not None:
                    on_tick(a, k, t_s)
            return real(target, duration_s, tick, **kw)

        session.arm.glide_to = glide_to
        self.assertEqual(session.run(), "fail")
        doc = _left_energised(self, session, "refused away from HOME")
        self.assertIn("stopped", doc["summary"]["refused"])

    def test_a_glide_whose_arm_does_not_read_at_its_goal_is_no_arrival(self):
        """RVQ-4: the glide to the pose wrote its leg to the end, but the arm does not read there (a joint that did
        not follow: here joint 2 stands 0.5 rad short). That glide did not arrive: no hold, the arm left to the 12 V
        switch (mutant S6)."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 100.0)
        real = session.arm.glide_to

        def glide_to(target, duration_s, on_tick=None, **kw):
            glide = real(target, duration_s, on_tick, **kw)
            session.sim.place(2, session.sim.present(2) - int(round(0.5 / fs.TICK_RAD)))
            return glide

        session.arm.glide_to = glide_to
        self.assertEqual(session.run(), "fail")
        self.assertEqual(session.of("held"), [])
        doc = _left_energised(self, session, "refused away from HOME")
        self.assertIn("does not read at its goal", doc["summary"]["refused"])

    def test_a_stop_in_the_falls_ends_them(self):
        """A fall's glide to its start stops part-way (the driver's bus fault): the arm is energised away from HOME,
        so the falls end there; no later fall glides or asks (mutant R5)."""
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, part="fall")
        real, mark = session.arm.glide_to, {}

        def glide_to(target, duration_s, on_tick=None, **kw):
            def tick(a, k, t_s):
                if k == 40:
                    session.sim.set_silent(5)
                if on_tick is not None:
                    on_tick(a, k, t_s)
            glide = real(target, duration_s, tick, **kw)
            mark["packets"] = len(session.sim.packets)
            return glide

        session.arm.glide_to = glide_to
        self.assertEqual(session.run(), "no_bar")
        session.leave()
        self.assertEqual(_writes_after(session.sim, mark["packets"]), [], "nothing written once the glide stopped")
        self.assertIn(rg.LEFT_AWAY_FROM_HOME, session.out)
        self.assertEqual(len([e for e in session.of("ask") if e[0].startswith("far_reach")]), 0)
        doc = session.record()
        self.assertEqual(doc["summary"]["left_energised"], "energised away from HOME at the end")
        self.assertEqual(sorted(doc["summary"]["fall"]), ["home", "observation"])
        self.assertIn("stopped", doc["summary"]["fall"]["observation"]["refused"])

    def test_a_hold_that_sags_away_from_home_never_ends_as_at_home(self):
        """RVQ-4: at the end, "at HOME" is a fresh reading within the driver's own arrival tolerance, never the
        belief that a glide once got there: joint 3 slips 0.5 rad after the hold's last sample (before it, the slip is
        a stop rule: FVQ-2), so the end leaves the arm to the 12 V switch instead of asking the question of an arm at
        HOME."""
        def slip_then_answer(sim):
            sim.place(3, sim.present(3) - int(round(0.5 / fs.TICK_RAD)))
            return ""

        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, by_prompt={"Hold done": slip_then_answer})
        session.run()
        self.assertEqual(session.warnings(), [], "no sample saw the slip")
        _left_energised(self, session, "energised away from HOME at the end")

    def test_a_reset_between_two_periods_of_a_glide(self):
        """RVQ-5, F3's ``always``: servo 3 resets inside the loop's sleep mid-glide. The next period's check comes
        before its goal write, so no goal reaches servo 3 after the reset (a goal written to it would energise it
        again and hide the reset), the glide stops, and the record names the reset."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0,
                              sim_kw={"goal_write_auto_torque": "always"})
        timer = _SleepEvent(session.arm.time)
        session.arm.time = timer
        timer.action = lambda: session.sim.brown_out([3])
        real = session.arm.glide_to

        def glide_to(target, duration_s, on_tick=None, **kw):
            timer.at = timer.monotonic() + 1.0 + 0.007        # inside a sleep, between two periods
            return real(target, duration_s, on_tick, **kw)

        session.arm.glide_to = glide_to
        self.assertEqual(session.run(), "fail")
        self.assertIsNotNone(timer.fired_us)
        self.assertEqual(self._goals_after(session.sim, 3, timer.fired_us), [])
        doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
        self.assertIn("servo 3 reads Torque_Enable 0", doc["summary"]["reset"])

    def test_the_last_prompt_and_the_way_out_say_what_the_servos_answer(self):
        """RVQ-3: after a brown-out of all six the arm is limp, and the last prompt says so; after the operator
        switched the 12 V off at the last prompt the way out says no servo answers, never STILL ENERGISED."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=4.0,
                              events={100: lambda sim: sim.brown_out()})
        session.run()
        self.assertTrue(session.of("ask")[-1][0].startswith(rg.ALL_LIMP), session.of("ask")[-1][0])

        def twelve_v_off(sim):
            for sid in SIX:
                sim.set_silent(sid)
            return ""

        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, end_refused=True,
                              by_prompt={rg.LEFT_PROMPT: twelve_v_off})
        session.run()
        session.leave()
        self.assertNotIn("STILL ENERGISED", session.err)
        self.assertIn("No answer from servo(s) [1, 2, 3, 4, 5, 6]", session.err)

    def test_the_12_v_off_then_ctrl_c_is_no_false_alarm(self):
        """RVQ-3 at the end itself (README §7, instruction 4): a stop rule fires at the stretched pose, the operator
        switches the 12 V off, then presses Ctrl+C. The end reads the servos: none answers, so it says that, never
        THE ARM STAYS ENERGISED; with one still answering Torque_Enable 1 it says the capitals. The silent servos
        are a stop rule themselves (no reading for a second), so the record names that (owner OQ-FV-1)."""
        for silent, said in ((SIX, "No answer from servo(s) [1, 2, 3, 4, 5, 6]"), ((5, 6), rg.STOPPED_LEFT)):
            with self.subTest(silent=silent):
                def cut(sim, silent=silent):
                    for sid in silent:
                        sim.set_silent(sid)

                session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, hold_s=10.0,
                                      events={100: cut, 120: _interrupt})
                with self.assertRaises(KeyboardInterrupt):
                    session.run()
                self.assertIn(said, session.out, "the end's own line")
                session.leave()
                self.assertIn(said if silent == SIX else bench_arm.LEFT_ENERGISED, session.err, "the way out's")
                if silent == SIX:
                    self.assertNotIn("ENERGISED", session.out + session.err)
                self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
                summary = session.record()["summary"]
                self.assertTrue(summary["left_energised"].startswith("a stop rule crossed"), summary["left_energised"])
                self.assertTrue(summary["interrupted"])

    def test_a_defect_in_the_summary_keeps_the_record(self):
        """RVQ-6: a defect while the summary is built (here ``_stats``) loses nothing: the record is written with its
        raw tables and names the defect, the arm ends as always (at HOME: the question), then the defect is raised."""
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0)
        with mock.patch.object(rg, "_stats", side_effect=RuntimeError("a defect in the summary")):
            with self.assertRaises(RuntimeError):
                session.run()
        self.assertIn(bench_arm.LIMP_AT_END, [entry[0] for entry in session.of("ask")])
        doc = session.record()
        self.assertIn("a defect in the summary", doc["summary"]["summary_error"])
        self.assertEqual(doc["verdict_by_script"], "fail")
        self.assertGreater(len(doc["_raw"]["hold"]), 1, "the hold's raw table kept")

    def test_hold_done_is_asked_while_the_hold_is_watched(self):
        """RVQ-9: the reads, the stop rules and the reset latch go on while ``Hold done`` waits (the operator reads
        the meter): a reset there is warned and latched before the answer, so nothing glides back. The routine line
        a second stays off meanwhile, so the question stays on the screen; a stop rule's warning does not."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 100.0, wait_polls=100,
                              poll_events={50: lambda sim: sim.brown_out([3])})
        self.assertEqual(session.run(), "fail")
        seconds = [int(m.group(1)) for m in map(LIVE_LINE.match, session.out.splitlines()) if m]
        self.assertEqual(max(seconds), 1, "the hold's own lines, none from the wait")
        self.assertIn("servo 3", session.warnings()[-1])
        doc = session.record()
        late = [row for row in doc["_raw"]["stop_rules"][1:] if row[2] == "torque_off" and float(row[0]) >= 2.0]
        self.assertTrue(late, doc["_raw"]["stop_rules"])
        self.assertEqual(session.of("glide_home")[1:], [], "nothing glides back after the reset")
        self.assertIn("servo 3 reads Torque_Enable 0", doc["summary"]["reset"])

    def test_the_holds_numbers_are_the_holds_alone(self):
        """The samples read while ``Hold done`` waits are recorded and their crossings fail the record, but the hold's
        fresh share and bars count the hold's own slots: a long wait never thins a silent spell of the hold."""
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=4.0, wait_polls=100)
        self.assertEqual(session.run(), "pass")
        doc = session.record()
        self.assertEqual({s["due"] for s in doc["summary"]["whole"].values()}, {8})
        self.assertEqual({s["fresh"] for s in doc["summary"]["whole"].values()}, {8})
        self.assertGreater(len(doc["_raw"]["hold"]) - 1, 8 * 6, "the wait's samples kept in the raw table")

    def test_main_builds_the_arm_keeping_its_torque(self):
        """RVQ-10: ``main`` builds RG-H1's arm keeping every torque-off to the session, before ``with arm:``, so a way
        out before ``run``'s first line never sends a torque-off to an arm an earlier run left energised."""
        sim = self.sim_arm(present=(2048, 2465, 3011, 2635, 2048, 2635), torque=True)
        real_open, real_arm = bench_bus.open_bus, bench_arm.BenchArm
        with mock.patch.object(bench_bus, "open_bus",
                               lambda port: real_open("sim", fb=driver_ast.load_bus(self.clock.time_module()),
                                                      serial_factory=sim.serial_factory())), \
                mock.patch.object(bench_arm, "BenchArm",
                                  lambda bus, **kw: real_arm(bus, time_module=self.clock.time_module(), **kw)), \
                mock.patch.object(bench_arm, "protect", lambda arm: arm), \
                mock.patch.object(keyboard, "KEYBOARD", types.SimpleNamespace(listen=lambda: None, drain=list)), \
                mock.patch.object(rg, "run", side_effect=KeyboardInterrupt), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(rg.main(["--bench", "--port", "sim", "--part", "hold", "--records-dir", self.tmp,
                                      "--arm-serial", "V1-SIM"]), 130)
        self.assertEqual(sim.write_log, [])

    def test_a_port_error_on_a_glides_reset_read(self):
        """RVQ-11 (mutant V3): a port error on the per-period Torque_Enable read is a missing reading, never an
        error that ends the glide."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0)
        real, calls = session.arm.bus.torques, []

        def torques(ids):
            calls.append(1)
            if len(calls) == 120:
                raise OSError("Write timeout")
            return real(ids)

        session.arm.bus.torques = torques
        self.assertEqual(session.run(), "pass")
        self.assertGreater(len(calls), 120)

    def test_a_full_backlog_keeps_the_newest_lines(self):
        """RVQ-11 (mutant V13): after ten minutes of a terminal that takes no output, the newest lines — the stop
        warnings of now — are the ones written; the oldest are dropped and counted."""
        gate, takes, written = threading.Event(), threading.Event(), []

        class Blocked:
            def write(self, text):
                takes.set()
                gate.wait(WAIT_S)
                written.append(text)

            def flush(self):
                pass

        printer = rg.LivePrinter(Blocked())
        printer.put("first")
        self.assertTrue(takes.wait(WAIT_S), "the thread writes the first line and waits on the terminal")
        for n in range(rg.LIVE_BACKLOG + 5):
            printer.put(f"line {n}")
        gate.set()
        printer.close()
        self.assertEqual(written[-1], f"line {rg.LIVE_BACKLOG + 4}\n")
        self.assertIn("(5 live lines dropped while the terminal took no output)\n", written)

    def test_ctrl_c_at_every_instruction_of_the_printer_loses_no_later_line(self):
        """He read „Stopped by Ctrl+C" and never „THE ARM STAYS ENERGISED AWAY FROM HOME": the key had come while ``put`` took the printer's lock,
        and its thread waited for that lock for ever."""
        warning = "THE ARM STAYS ENERGISED AWAY FROM HOME"

        def pressed(what, n):
            """(whether the key came, what stood on the screen in the end): a Ctrl+C at the ``n``-th instruction of ``what``, the standard library's too."""
            out, passed, printer = io.StringIO(), [0], None

            def traced(frame, event, _arg):
                frame.f_trace_opcodes = True
                passed[0] += event == "opcode"
                if passed[0] == n and event == "opcode":
                    raise KeyboardInterrupt
                return traced
            printer = rg.LivePrinter(out)
            acts = {"put": lambda: printer.put("a line"), "flush": printer.flush, "close": printer.close}[what]
            printer.put("before")
            before, sys._getframe().f_trace_opcodes = sys.gettrace(), True     # Python 3.12 traces no instruction otherwise
            sys.settrace(traced)
            try:
                acts()
            except (KeyboardInterrupt, RuntimeError):
                pass
            finally:
                sys.settrace(before)
            if what != "close":                      # nobody speaks to it after that: ``run`` has put the driver's own ``say`` back
                printer.put(warning)
            printer.close()
            return passed[0] >= n, out.getvalue()
        with mock.patch.object(rg, "LIVE_CLOSE_S", 0.3):
            for what in ("put", "flush", "close"):
                n = 1
                while True:
                    came, screen = pressed(what, n)
                    if not came:
                        break
                    with self.subTest(what=what, instruction=n):
                        self.assertTrue(screen.startswith("before\n"), screen)
                        self.assertTrue(what == "close" or screen.endswith(f"{warning}\n"), screen)
                    n += 1
                self.assertGreater(n, 4, what)

    def test_a_last_line_that_comes_with_the_end_is_printed(self):
        """Both come right after the thread has found nothing to write: it looks at the end first, and at the lines after it."""
        out = io.StringIO()
        printer = rg.LivePrinter(out)

        class Lines(collections.deque):
            looked = False

            def __bool__(self):
                there = len(self) > 0
                if not there and not self.looked:
                    self.looked = True
                    self.append("THE ARM STAYS ENERGISED")
                    printer._closed = True                                       # noqa: SLF001
                return there
        printer._lines = Lines()                                                 # noqa: SLF001
        end = time.monotonic() + WAIT_S
        while not out.getvalue().endswith("\n") and time.monotonic() < end:
            time.sleep(0.01)
        self.assertEqual(out.getvalue(), "THE ARM STAYS ENERGISED\n")

    def test_ctrl_c_while_the_printer_closes_gives_the_driver_its_own_voice_back(self):
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, hold_s=1.0)
        own = session.arm.node.say
        with mock.patch.object(rg.LivePrinter, "close", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertEqual(session.arm.node.say, own)

    def test_the_payload_stays_with_the_hold(self):
        """RVQ-7: a payload is a hold's; with ``--part both`` (the default) the falls would run with the bag taped on
        and glide it to the far reach. Refused unless the operator says so (``--falls-with-payload``), and then the
        estimate names the falls' poses too."""
        base = ["--bench", "--port", "COM7"]
        for argv in (["--payload-g", "50"], ["--pose", "stretched", "--payload-g", "100"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit) as ctx, \
                    contextlib.redirect_stderr(io.StringIO()):
                rg.parse_args(base + argv)
            self.assertEqual(ctx.exception.code, 2)
        self.assertEqual(rg.parse_args(base + ["--part", "hold", "--payload-g", "50"]).payload_g, 50.0)
        self.assertEqual(rg.parse_args(base + ["--payload-g", "50", "--falls-with-payload"]).part, "both")
        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 100.0, part="both", hold_s=1.0)
        session.run()
        fg = driver_ast.load_geometry()
        far = {joint: pct for joint, _m, _r, _t, pct in
               gravity.torque_budget(fg, bench_arm.FAR_REACH_ARM_RAD, 100.0)}
        self.assertIn(f"the fall from far_reach: joint 2 {far[2]:.0f} %", session.out)


class RoundThree(_Session):
    """The final verification's findings (VERIFY-FINAL-REL-P15, 2026-12-21), each on the bus simulator."""

    def _twelve_v_off_then_ctrl_c_twice(self, pose, part, second):
        """Instruction 4 as people do it (FVQ-1): the 12 V off and Ctrl+C mid-hold, then Ctrl+C again while the end
        reads the silent servos, in ``second`` (the arm's read it lands in)."""
        armed = {}

        def off_and_ctrl_c(sim):
            for sid in SIX:
                sim.set_silent(sid)
            armed["on"] = True
            raise KeyboardInterrupt

        session = HoldSession(self, pose, 0.0, part=part, hold_s=10.0, events={120: off_and_ctrl_c})
        real = getattr(session.arm, second)

        def again(*a, **kw):
            if armed.pop("on", False):
                raise KeyboardInterrupt
            return real(*a, **kw)

        setattr(session.arm, second, again)
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertEqual(armed, {}, "the second Ctrl+C came")
        session.leave()
        return session

    def test_a_second_ctrl_c_while_the_end_reads_keeps_the_record(self):
        """FVQ-1: the second Ctrl+C lands while the end reads six silent servos (0.16–0.60 s on the simulator, with
        nothing on the screen). The record is written all the same, then the interrupt is raised; nothing is switched
        off and nothing asks the question before a torque-off. At HOME, stretched and in C1 (``--part both``)."""
        home, stretched = ("home", bench_arm.HOME_ARM_RAD), ("stretched", rg.STRETCHED_ARM_RAD)
        for pose, part, second in ((home, "hold", "read_positions"), (home, "hold", "torque_readings"),
                                   (stretched, "hold", "torque_readings"), (home, "both", "read_positions"),
                                   (home, "both", "torque_readings")):
            with self.subTest(pose=pose[0], part=part, second=second):
                session = self._twelve_v_off_then_ctrl_c_twice(pose, part, second)
                self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
                self.assertNotIn(bench_arm.LIMP_AT_END, [entry[0] for entry in session.of("ask")])
                self.assertIn("record: ", session.out)
                doc = session.record()
                self.assertTrue(doc["summary"]["interrupted"])
                self.assertEqual(doc["verdict_by_script"], "fail")

    def test_a_ctrl_c_while_the_record_is_written_is_held_until_it_is(self):
        """FVQ-1, the write itself (compressing a 2-hour hold's tables took 2.2 s on a loaded PC): a Ctrl+C there (a
        real SIGINT) is held and raised once the record is written. At HOME the question still comes first, then the
        interrupt (owner Q3: Ctrl+C at HOME asks)."""
        self.addCleanup(signal.signal, signal.SIGINT, signal.getsignal(signal.SIGINT))
        signal.signal(signal.SIGINT, signal.default_int_handler)
        real = record.write_record

        def interrupted_write(*a, **kw):
            signal.raise_signal(signal.SIGINT)
            return real(*a, **kw)

        for pose, kw in ((("stretched", rg.STRETCHED_ARM_RAD), {"end_refused": True}),
                         (("home", bench_arm.HOME_ARM_RAD), {})):
            with self.subTest(pose=pose[0]):
                session = HoldSession(self, pose, 0.0, **kw)
                with mock.patch.object(record, "write_record", interrupted_write), \
                        self.assertRaises(KeyboardInterrupt):
                    session.run()
                session.leave()
                session.record()
                asked = [entry[0] for entry in session.of("ask")]
                self.assertEqual(bench_arm.LIMP_AT_END in asked, pose[0] == "home")

    def test_a_ctrl_c_while_the_end_reads_at_home_is_held_until_the_record(self):
        """FVQ-1, one Ctrl+C (a real SIGINT) during the end's arrival read at HOME: held, so the read finishes and the
        arm is known to stand at HOME; the record says the run was interrupted, the question comes before any
        torque-off (owner Q3), then the interrupt is raised."""
        self.addCleanup(signal.signal, signal.SIGINT, signal.getsignal(signal.SIGINT))
        signal.signal(signal.SIGINT, signal.default_int_handler)
        armed, sent = [], []

        def arm_it(_sim):
            armed.append(True)
            return ""

        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0, by_prompt={"Hold done": arm_it})
        real = session.arm.read_positions

        def read_positions():
            if armed and not sent:
                sent.append(True)
                signal.raise_signal(signal.SIGINT)
            return real()

        session.arm.read_positions = read_positions
        with self.assertRaises(KeyboardInterrupt):
            session.run()
        self.assertEqual(sent, [True])
        self.assertIn(bench_arm.LIMP_AT_END, [entry[0] for entry in session.of("ask")])
        self.assertTrue(session.record()["summary"]["interrupted"])

    def test_a_defect_in_the_ends_sentence_keeps_the_record(self):
        """FVQ-1, the end's own steps: a defect while the end reads the servos for its sentence (the glide back
        refused, the arm left at the stretched pose) still leaves the record, the capitals said and nothing switched
        off; the defect is raised after the record."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 0.0, end_refused=True)
        with mock.patch.object(rg, "left_line", side_effect=RuntimeError("a defect in the end")), \
                self.assertRaises(RuntimeError):
            session.run()
        doc = _left_energised(self, session, "the glide back to HOME was refused", rg.UNREAD_AT_ALL)
        self.assertEqual(doc["summary"]["error"], "RuntimeError: a defect in the end")

    def test_a_defect_in_the_ends_own_words_keeps_the_record(self):
        """FVQ-1, a step of the end outside the servo reads (here the reset's sentence): the record is written all the
        same, failed, with nothing switched off, and its `record:` line printed (instruction 4 waits for it); the
        defect is raised after it (mutant L8)."""
        class Broken(str):
            def format(self, *_args, **_kwargs):
                raise RuntimeError("a defect in the end")

        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, hold_s=4.0,
                              events={60: lambda sim: sim.brown_out([3])})
        with mock.patch.object(rg, "RESET_LEFT", Broken("unused")), self.assertRaises(RuntimeError):
            session.run()
        session.leave()
        self.assertEqual([w for w in _torque_writes(session.sim) if w[1] == 0], [])
        self.assertEqual(session.record()["verdict_by_script"], "fail")
        self.assertIn("record: ", session.out)

    def _slip(self, sim):
        sim.place(3, sim.present(3) - int(round(0.1 / fs.TICK_RAD)))

    def test_after_a_stop_rule_the_answer_to_hold_done_moves_nothing(self):
        """FVQ-2, owner OQ-FV-1 (2026-12-21): joint 3 slips 0.1 rad while ``Hold done`` waits at the stretched pose,
        so the warning prints while the operator types the meter reading. His Enter glides nothing back and switches
        nothing off: the arm stays energised for the 12 V switch, as after a reset (instruction 4)."""
        mark = {}

        def answer(sim):
            mark["packets"] = len(sim.packets)
            return "1.2"

        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 50.0, wait_polls=100,
                              poll_events={10: self._slip}, by_prompt={"Hold done": answer})
        self.assertEqual(session.run(), "fail")
        self.assertTrue(session.warnings())
        self.assertEqual(_writes_after(session.sim, mark["packets"]), [], "no goal, no Torque_Enable after the answer")
        _left_energised(self, session, "a stop rule crossed", said=rg.STOPPED_LEFT)
        self.assertTrue(session.of("ask")[-1][0].startswith("The arm is still energised"), session.of("ask")[-1])

    def test_a_stop_rule_in_the_hold_ends_it_where_the_arm_is(self):
        """FVQ-2: a crossing in the hold itself. ``Hold done`` says nothing will move; at the stretched pose nothing
        glides back, at HOME nothing asks the question before a torque-off, and C1's falls do not run."""
        for pose, part in ((("stretched", rg.STRETCHED_ARM_RAD), "hold"), (("home", bench_arm.HOME_ARM_RAD), "both")):
            with self.subTest(pose=pose[0], part=part):
                mark = {}

                def answer(sim):
                    mark["packets"] = len(sim.packets)
                    return ""

                session = HoldSession(self, pose, 0.0, part=part, hold_s=4.0, events={40: self._slip},
                                      by_prompt={"Hold done": answer})
                self.assertEqual(session.run(), "fail")
                self.assertIn(rg.HOLD_DONE_STOPPED, [entry[0] for entry in session.of("ask")])
                self.assertEqual(_writes_after(session.sim, mark["packets"]), [])
                doc = _left_energised(self, session, "a stop rule crossed", said=rg.STOPPED_LEFT)
                self.assertNotIn("fall", doc["summary"])

    def test_a_reset_after_the_last_sample_at_home_is_latched(self):
        """FVQ-3: the claw resets between the wait's last sample and the answer at HOME. The end reads Torque_Enable
        once more before deciding: the reset is latched and recorded, and nothing asks the question before a
        torque-off of an arm that no longer holds as one."""
        def reset_then_answer(sim):
            sim.brown_out([6])
            return ""

        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 100.0, by_prompt={"Hold done": reset_then_answer})
        self.assertEqual(session.run(), "fail")
        doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
        self.assertIn("servo 6 reads Torque_Enable 0 at the end", doc["summary"]["reset"])

    def test_a_servo_neither_on_nor_off_at_the_end_is_a_reset(self):
        """FVQ-4 at the end's own read (the verifier's mutant X11): the claw answers Torque_Enable 2 after the hold's
        last sample at HOME. Anything but 1 holds no goal as a powered servo does: latched as a reset, nothing asks
        the question before a torque-off."""
        def damping_then_answer(sim):
            sim.servo(6).reg[40] = 2
            return ""

        session = HoldSession(self, ("home", bench_arm.HOME_ARM_RAD), 0.0,
                              by_prompt={"Hold done": damping_then_answer})
        self.assertEqual(session.run(), "fail")
        doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
        self.assertIn("servo 6 reads Torque_Enable 2 at the end", doc["summary"]["reset"])

    def test_a_servo_neither_on_nor_off_is_no_limp_arm(self):
        """FVQ-4: Torque_Enable 2 (a damping mode) or 128 on one servo, the rest 0: no proof the arm is limp, so the
        end's sentence and the last question are the energised ones, never „the arm is limp"."""
        for value in (2, 128):
            with self.subTest(value=value):
                sim = self.sim_arm()
                arm = self.arm(sim)
                for sid in SIX:
                    sim.servo(sid).reg[40] = value if sid == 6 else 0
                self.assertEqual(rg.left_line(arm, "CAPITALS"), "CAPITALS")
                self.assertEqual(rg.closing_prompt(arm, None), rg.LEFT_PROMPT)

    def test_a_partial_reset_ends_with_the_energised_prompt(self):
        """FVQ-7 (mutant FV2): servo 3 resets mid-hold at the stretched pose, the other five hold. The last question is
        the energised one (a hand under the forearm, the 12 V off), never „every servo reads its torque off"."""
        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 100.0, hold_s=4.0,
                              events={60: lambda sim: sim.brown_out([3])})
        self.assertEqual(session.run(), "fail")
        last = session.of("ask")[-1][0]
        self.assertTrue(last.startswith("The arm is still energised"), last)
        self.assertNotIn(rg.ALL_LIMP, session.out + last)

    def test_a_reset_found_at_the_start_of_the_glide_to_the_pose_is_latched(self):
        """FVQ-7 (mutant FV7): servo 3 resets between the glide to HOME and the glide on to the stretched pose. The
        second glide's own start read latches it as a reset (not a plain refusal): named in the record, nothing glides,
        nothing asks the question before a torque-off."""
        real = None

        def glide_home(on_tick=None):
            glide = real(on_tick)
            session.sim.brown_out([3])
            return glide

        session = HoldSession(self, ("stretched", rg.STRETCHED_ARM_RAD), 100.0)
        real, session.arm.glide_home = session.arm.glide_home, glide_home
        self.assertEqual(session.run(), "fail")
        doc = _left_energised(self, session, "servo reset", said="A SERVO RESET (")
        self.assertIn("servo 3 reads Torque_Enable 0 during a glide", doc["summary"]["reset"])
        self.assertEqual(session.of("held"), [])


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

        def glide_to(pose, duration_s, on_tick=None, **kw):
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
            glide = real_glide(pose, duration_s, on_tick=tick, **kw)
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

    def test_a_coarse_clock_keeps_the_stress_as_fast(self):
        """RVQ-2: on Python 3.12's Windows clock (15.6 ms steps) the stress legs keep the product's pace: as many
        legs in the stress's time and the same largest goal step as on a fine clock — B2b's supply current and B2c's
        fuse are measured on the motion the product drives."""
        from test_native_bench_arm import _Quantised  # noqa: PLC0415 - the one model of that clock

        def stress(coarse):
            clock = fs.SimClock()
            sim = fs.v1_arm(state="provisioned", present=arm_cases.HOME_TICKS, clock=clock)
            bus = bench_bus.open_bus("sim", fb=driver_ast.load_bus(clock.time_module()),
                                     serial_factory=sim.serial_factory())
            arm = bench_arm.BenchArm(bus, time_module=_Quantised(clock) if coarse else clock.time_module(),
                                     say=lambda _t: None)
            self.assertTrue(arm.energise().ok and arm.glide_home().ok)
            summary, _failures, _bar, _tables = b2_power.stress(arm, _args(self.tmp, duration_s=12.0), lambda q: "",
                                                                lambda _t: None)
            goals = [w.data[1] | w.data[2] << 8 for w in sim.write_log if w.sid == 3 and w.addr == 41
                     and len(w.data) == 7 and bytes(w.data[5:7]) == (2840).to_bytes(2, "little")]
            return summary["legs"], max(abs(b - a) for a, b in zip(goals, goals[1:]))

        fine_legs, fine_step = stress(False)
        coarse_legs, coarse_step = stress(True)
        self.assertEqual(coarse_legs, fine_legs)
        self.assertGreaterEqual(coarse_step, fine_step - 2)

    def test_the_supply_rating_is_judged(self):
        for rating, says in (("11.9", "fail"), ("", "no_bar"), ("15", "pass")):
            with self.subTest(rating=rating):
                self._fresh()
                verdict, doc, _asker, _legs, _after = self._stress(["9.6", rating, "12", ""])
                self.assertEqual(verdict, says, doc["summary"]["failures"])
                if says != "pass":
                    where = {"fail": "failures", "no_bar": "not_read"}[says]
                    self.assertTrue(any("supply" in f for f in doc["summary"][where]))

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
        asker.arm.close()
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6, "the torque goes off after the record and his word")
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
                                              direction=1), STARTED, ask=patient(), lines=Events())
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
CHILD_ANSWERS = (("or press Ctrl+C to stop", "hold"), ("Hold done", "1.2"),
                 ("to switch the torque off", "fall"), ("touch the tower kit", "y"), ("Lay the arm forward", ""), ("Type home and Enter", "home"),
                 ("to switch the torque off", "fall"), ("touch the tower kit", "n"), ("Lay the arm forward", ""), ("Type home and Enter", "home"),
                 ("to switch the torque off", "fall"), ("touch the tower kit", "n"), ("Lay the arm forward", ""))
PROMPT_TIMEOUT_S = 30.0
WAIT_S = 60.0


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
                time.sleep(READS_S)                      # he reads it first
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


class ValidatedBeforeTheArmMoves(_Session):
    def test_a_bad_rig_is_refused_before_anything_is_sent(self):
        sim = self.sim_arm()
        arm = self.arm(sim)
        with self.assertRaises(record.RecordRefused), self.quiet():
            rg.run(arm, _args(self.tmp, ram_gb=-1.0, part="hold", hold_s=30.0), STARTED, ask=patient())
        self.assertEqual(sim.packets, [], "nothing on the bus")
        self.assertEqual(os.listdir(self.tmp), [])

    def test_b2_refuses_a_bad_rig_before_anything_is_sent(self):
        for profile in sorted(b2_power.GATES):
            with self.subTest(profile=profile):
                sim = self.sim_arm()
                arm = self.arm(sim)
                with self.assertRaises(record.RecordRefused), self.quiet():
                    b2_power.run(arm, _args(self.tmp, ram_gb=-1.0, profile=profile, duration_s=12.0, joint=3,
                                            direction=1, b2b_p999_a=None), STARTED, ask=patient())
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
                       lines=Typed())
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
            if "Lay joint 2 back" in prompt:
                if skip_joint2:
                    return "s"
                sim.force_present(2, 1950)        # laid back on its stop, 98 ticks below its window
            return ""

        with self.quiet():
            pull_in_check.run(arm, _args(self.tmp), STARTED, ask=patient(ask))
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
        shut, moves = asked[0], asked[1]
        self.assertIn("Press Enter when it rests", shut[0])
        self.assertIn("THE ARM MOVES", moves[0], "a question of its own between his hand at the claw and the first motion")
        self.assertFalse(moves[1], "and nothing is under power before it")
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
            facts = b7.run(self.bus(sim), _args(self.tmp), STARTED, ask=patient(),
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
    def turned(self, sim, gates, turns=lambda joint, _again: {joint: 230}, ask=None):
        """The gates with a person who does what he hears: ``turns(joint, how often it was asked for)`` = {servo: ticks} that move then."""
        test, heard = self, []

        class Hears(io.StringIO):
            def write(self, text):
                now = re.search(r"NOW turn joint (\d) by hand (.*)", text)
                if now:
                    joint = int(now.group(1))
                    heard.append((joint, now.group(2)))
                    for sid, ticks in turns(joint, sum(j == joint for j, _words in heard)).items():
                        sim.move_by(sid, ticks)
                if len(heard) > 40:
                    raise AssertionError("asked without an end")
                return super().write(text)
        said = Hears()
        with contextlib.redirect_stdout(said):
            verdicts = vr_checks.run(self.bus(sim), _args(self.tmp, gate=list(gates), manual=None), STARTED, ask=ask or test.nobody)
        return verdicts, heard, said.getvalue()

    def nobody(self, question):
        self.fail(f"no key is pressed here: {question}")

    def test_the_question_says_which_way(self):
        """In words, joint by joint: what the checklist calls that way, which its own test takes from the arm's URDF."""
        import hil_checklist  # noqa: PLC0415
        _verdicts, heard, _said = self.turned(self.sim_arm(), ["VR3"])
        self.assertEqual([joint for joint, _words in heard], [1, 2, 3, 4, 5, 6], "and nobody is asked twice who did it right")
        for (_joint, words), (sign, way, other) in zip(heard, hil_checklist.WAYS):
            right = (way if sign > 0 else other).replace("went", "goes").replace("opened", "opens")
            self.assertIn(f"so that {'it turns ' if 'clockwise' in right else ''}{right}. ", words)
        self.assertIn("The forearm tilts along: the elbow keeps its angle. Hold it there.", heard[1][1])

    def test_the_weight(self):
        """Grams, asked until it is one. It corrects the drawing's masses and decides nothing here (the shoulder does: ``shoulder_load.py``)."""
        for typed in (["", "0,94", "940"], ["1240 "]):
            said = iter([*typed, "base 410 g"])
            with self.quiet():
                vr_checks.run(None, _args(self.tmp, gate=[], manual="C0", port=None), STARTED, ask=lambda _q, said=said: next(said))
        found = sorted(os.listdir(self.tmp))
        weights = []
        for name in found:
            with open(os.path.join(self.tmp, name, "record.json"), encoding="utf-8") as fh:
                weights.append(json.load(fh)["summary"])
        self.assertEqual(weights, [{"arm_g": 940.0, "others": "base 410 g"}, {"arm_g": 1240.0, "others": "base 410 g"}])

    def test_the_darkness(self):
        """The two brightnesses of the cameras' runbook, asked until they are some; the second one may never have come."""
        for typed, wants in ((["dark", "300", "33", "36,5"], (33.0, 36.5)), (["0", ""], (0.0, None))):
            said = iter(typed)
            with self.quiet():
                self.assertEqual(tuple(vr_checks.darkness(lambda _q, said=said: next(said)).values()), wants)

    def test_a_turn_through_the_end_of_the_map_is_still_a_rise(self):
        """Joint 2 at tick 3990 turned 20 degrees further reads 124: it rose by 230, it did not fall by 3866."""
        sim = self.sim_arm(present=(2048, 3990, 2465, 2048, 2048, 2048))
        self.assertEqual(self.turned(sim, ["VR1", "VR3"])[0], {"VR1": "pass", "VR3": "pass"})

    def test_a_hand_that_slips_or_turns_too_little_is_no_fault_of_the_arm(self):
        """Joint 3 the wrong way first, joint 4 with joint 2 slipping as far; joint 5 only 5 degrees at first, and then on: every one of
        them is asked for again, and none is a failure."""
        def turns(joint, again):
            if again == 1 and joint == 3:
                return {3: -230}
            if again == 1 and joint == 4:
                return {4: 230, 2: 200}
            return {joint: 230}
        verdicts, heard, said = self.turned(self.sim_arm(), ["VR1", "VR3"], turns)
        self.assertEqual(verdicts, {"VR1": "pass", "VR3": "pass"}, said)
        self.assertEqual([joint for joint, _w in heard], [1, 2, 3, 3, 4, 4, 5, 6])
        self.assertIn("servos 2 and 4 both turned (200, 230 ticks). Once more, and only joint 4", said)

    def test_it_waits_for_the_movement_and_says_so(self):
        """Nothing turns for forty seconds, then five degrees, then twenty."""
        sim, at = self.sim_arm(), []
        real = vr_checks._ticks                     # noqa: SLF001

        def ticks(bus):
            now = self.clock.now_us / 1e6
            if at and len(at) == 1 and now - at[0] > 40:
                at.append(now)
                sim.move_by(1, 57)
            if len(at) == 2 and now - at[1] > 10:
                at.append(now)
                sim.move_by(1, 173)
            return real(bus)

        def turns(joint, _again):
            if joint == 1:
                at.append(self.clock.now_us / 1e6)
                return {}
            return {joint: 230}
        with mock.patch.object(vr_checks, "_ticks", ticks):
            verdicts, _heard, said = self.turned(sim, ["VR1", "VR3"], turns)
        self.assertEqual(verdicts, {"VR1": "pass", "VR3": "pass"}, said)
        self.assertGreaterEqual(said.count("I am waiting: turn the joint about 20 degrees"), 2)
        self.assertIn("joint 1: servo 1 turned by 230 ticks: right", said)

    def test_a_servo_that_does_not_answer_is_asked_about_first(self):
        """A cable between two servos that slipped off is put right; one that is right and silent all the same is a finding."""
        sim, asked = self.sim_arm(), []
        sim.set_silent(4, True)

        def ask(question):
            asked.append(question)
            if len(asked) == 2:
                sim.set_silent(4, False)
            return "again"
        self.assertEqual(self.turned(sim, ["VR1", "VR3"], ask=ask)[0], {"VR1": "pass", "VR3": "pass"})
        self.assertEqual(len(asked), 2)
        self.assertIn("Only servo 1, 2, 3, 5, 6 of the six answers", asked[0])
        sim.set_silent(4, True)
        verdicts, heard, _said = self.turned(sim, ["VR1", "VR3"], ask=lambda _q: "so")
        self.assertEqual((verdicts, heard), ({"VR1": "fail", "VR3": "fail"}, []))

    def test_two_joints_that_turn_together_do_not_come_round_for_ever(self):
        """A forearm held level turns the elbow as far as the shoulder. Three times, then it is noted: with the elbow turned alone the two
        servos are told apart, and a swapped cable is still seen; with both always together they are not, and the step stays open."""
        def level(both):
            return lambda joint, _again: {2: 230, 3: 240} if joint in both else {joint: 230}
        verdicts, heard, said = self.turned(self.sim_arm(), ["VR1", "VR3"], level((2,)))
        self.assertEqual(([j for j, _w in heard], verdicts), ([1, 2, 2, 2, 3, 4, 5, 6], {"VR1": "pass", "VR3": "pass"}), said)
        self.assertIn("joint 2: servo 2 turned by 230 ticks: right, and servo 3 with it", said)
        self.assertTrue(all(records.whole(d) for d in records.load(self.tmp)))

        def swapped(joint, _again):
            return {2: 240, 3: 230} if joint == 2 else {{3: 2, 2: 3}.get(joint, joint): 230}
        verdicts, _heard, said = self.turned(self.sim_arm(), ["VR1", "VR3"], swapped)
        self.assertEqual(verdicts["VR1"], "fail", said)
        verdicts, heard, _said = self.turned(self.sim_arm(), ["VR1", "VR3"], level((2, 3)))
        self.assertEqual([j for j, _w in heard], [1, 2, 2, 2, 3, 3, 3, 4, 5, 6])
        newest = [d for d in records.load(self.tmp) if d["gate"] == "VR1"][-1]
        self.assertEqual(list(newest["summary"]["not_run"]), ["joints 2 and 3"])
        self.assertFalse(records.whole(newest), "the sitting asks for it again")

    def test_order_and_signs_pass(self):
        sim = self.sim_arm()
        self.assertEqual(self.turned(sim, ["VR1", "VR3"])[0], {"VR1": "pass", "VR3": "pass"})
        self.record("VR1")
        self.record("VR3")
        self.assertEqual(sim.write_log, [])

    def test_a_swapped_cable_and_a_flipped_sign_fail(self):
        sim = self.sim_arm()
        verdicts, heard, said = self.turned(sim, ["VR1", "VR3"], lambda joint, _again: {{2: 3, 3: 2}.get(joint, joint): -230})
        self.assertEqual(verdicts, {"VR1": "fail", "VR3": "fail"})
        self.assertEqual(len(heard), 12, "each of them was seen twice before it counted")
        self.assertIn("NOT AS THE DESIGN HAS IT", said)

    def test_vr4_dry_run_writes_nothing(self):
        sim = self.sim_arm()
        with self.quiet():
            verdicts = vr_checks.run(self.bus(sim), _args(self.tmp, gate=["VR4"], manual=None), STARTED,
                                     ask=patient())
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
