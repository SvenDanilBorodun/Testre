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
import io
import json
import math
import os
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
                ram_gb=0, power="unknown", notes="", records_dir=tmp)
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


class TheFallNearTheThresholdIsRecorded(_Session):
    """Owner decision 2026-12-14, „Record, don't judge": a fall start whose joint-2 gravity torque lies within
    RECORD_BAND_NM of the limp-fall threshold, or below it (|τ_2| < 0.20 N·m), carries no expected direction;
    only a clear start keeps the driver's. Every expectation here is derived from the driver's own τ_2 and the
    owner's band, never pinned per pose, so a corrected mass reading (C0) re-derives them by itself; the torques
    the documents quote are pinned in test_feetech_tower_check.py."""

    POSES = {   # the documented fall starts (arm joints)
        "D49's HOME": (0.0, 0.64, 0.64, 0.0, 0.0),
        "the observation pose": (0.0, 0.10, 2.20, -1.61, 0.0),
        "the bench's far reach": bench_arm.FAR_REACH_ARM_RAD,
        "lying forward": (0.0, 2.6, 0.3, 0.0, 0.0),
        "the former upright HOME": (0.0, 0.64, 1.48, 0.90, 0.0),
        "standing": (0.0, 1.5708, 0.0, 0.0, 0.0),
        "the folded zero": (0.0, 0.0, 0.0, 0.0, 0.0),
    }
    # joint 2 at HOME's 0.64, joint 3 from HOME's 0.64 to 1.80 rad: τ_2 falls continuously through the band, so
    # a recorded start exists whatever the masses; the far reach and the observation pose stay clearly judged
    SWEEP = tuple((0.0, 0.64, i / 100, 0.0, 0.0) for i in range(64, 181))
    BAND_EDGE_NM = 0.20   # the owner's: the 0.15 N·m threshold plus 0.05

    @staticmethod
    def _driver_says(joints):
        geometry = driver_ast.load_geometry()
        return geometry.limp_gravity_torques(list(joints))[0], geometry.limp_fall_direction(list(joints))

    def test_the_band_is_the_owners(self):
        self.assertEqual(rg.RECORD_BAND_NM, 0.05)
        self.assertEqual(driver_ast.load_geometry().LIMP_FALL_THRESHOLD_NM, 0.15)

    def test_every_documented_pose_and_the_sweep(self):
        arm = self.arm(self.sim_arm())
        seen = set()
        starts = list(self.POSES.items()) + [(f"sweep joint 3 = {q[2]}", q) for q in self.SWEEP]
        for name, joints in starts:
            with self.subTest(pose=name):
                tau2, fall = self._driver_says(joints)
                judged = abs(tau2) >= self.BAND_EDGE_NM
                got = rg.fall_expectation(arm, list(joints) + [bench_arm.CLAW_OPEN_RAD])
                self.assertAlmostEqual(got["tau2_nm"], tau2, delta=1e-4)
                self.assertEqual(got["published_fall"], fall)
                self.assertIs(got["judged"], judged)
                self.assertEqual(got["expected_fall"], fall if judged else None)
                seen.add((got["judged"], got["expected_fall"]))
        self.assertLessEqual({(True, "forward"), (True, "back"), (False, None)}, seen)
        self.assertEqual(rg.fall_expectation(arm, None),
                         {"tau2_nm": None, "published_fall": "unknown", "judged": False, "expected_fall": None})

    def test_a_start_inside_the_band_is_recorded_and_asked_without_a_direction(self):
        arm = self.arm(self.sim_arm())
        prompts = []
        inside = min(self.SWEEP, key=lambda q: abs(self._driver_says(q)[0]))
        self.assertLess(abs(self._driver_says(inside)[0]), self.BAND_EDGE_NM)
        with mock.patch.object(rg, "FALL_STARTS", (("inside", inside + (bench_arm.CLAW_OPEN_RAD,)),)), self.quiet():
            out = rg.falls(arm, lambda q: prompts.append(q) or "n", lambda _t: None, {})
        fall = out["inside"]
        self.assertNotIn("refused", fall, fall)
        self.assertIs(fall["judged"], False)
        self.assertIsNone(fall["expected_fall"])
        self.assertEqual(fall["published_fall"], self._driver_says(fall["start_rad"][:5])[1],
                         "the driver still publishes its direction")
        asked = [q for q in prompts if q.startswith("inside:")]
        self.assertEqual(len(asked), 1, prompts)
        self.assertIn("no expected direction", asked[0])
        self.assertNotIn("expects", asked[0])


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
                self.assertIn(fall["published_fall"], ("forward", "back", "unknown"))
                self.assertIs(fall["judged"], abs(fall["tau2_nm"]) >= 0.20)
                self.assertEqual(fall["expected_fall"], fall["published_fall"] if fall["judged"] else None)
        self.assertEqual(summary["fall"]["home"]["expected_fall"], "forward",
                         "a limp V1 at D49's HOME tips forward, a judged start: if a corrected mass reading took "
                         "HOME's τ_2 below 0.20 N·m, the owner decides HOME and RG-FALL")
        self.assertEqual(summary["fall"]["observation"]["expected_fall"], "back")
        self.assertEqual(doc["parameters"]["fall_record_band_nm"], 0.05)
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
