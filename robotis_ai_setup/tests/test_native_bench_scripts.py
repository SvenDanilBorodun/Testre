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
import contextlib
import io
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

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

    def test_the_judgement(self):
        whole = rg._stats([[0.0, sid, 1, 120, 40, 0, 900.0, 1] for sid in (2, 3, 4)], float("inf"))
        self.assertEqual(rg.judge(whole, 7200.0, 7200.0), [])
        hot = rg._stats([[0.0, 3, 1, 120, 61, 0x20, 1600.0, 0]] + [[0.0, s, 1, 120, 40, 0, 1.0, 1] for s in (2, 4)],
                        float("inf"))
        failures = rg.judge(hot, 7200.0, 7200.0)
        self.assertEqual(len(failures), 4, failures)     # temperature, flags, torque off, current


class B2Power(_Session):
    def test_stress(self):
        sim = self.sim_arm()
        arm = self.arm(sim)
        answers = iter(["9.6", "12", ""])
        with self.quiet():
            verdict = b2_power.run(arm, _args(self.tmp, profile="stress", duration_s=12.0, joint=3, direction=1),
                                   STARTED, ask=lambda q: next(answers))
        doc, _folder = self.record("B2b")
        summary = doc["summary"]
        self.assertGreater(summary["legs"], 4)
        self.assertIsNone(summary["refused"])
        self.assertEqual(summary["supply_rating_proposal_a"], 12.0)
        self.assertEqual(doc["verdict_by_script"], verdict)
        for sid in SIX:
            self.assertGreater(summary["servos"][str(sid)]["samples"], 50)

    def test_blocked_records_the_blocked_servo_and_ends_limp(self):
        sim = self.sim_arm()
        sim.set_external_load(3, -900)          # the padded fixture holds joint 3 back
        arm = self.arm(sim)
        with self.quiet():
            b2_power.run(arm, _args(self.tmp, profile="blocked", duration_s=600.0, joint=3, direction=1,
                                    b2b_p999_a=9.6), STARTED, ask=lambda q: "")
        doc, _folder = self.record("B2c")
        summary = doc["summary"]
        self.assertEqual(summary["joint"], 3)
        self.assertGreater(summary["blocked_servo"]["samples"], 400, "every tick of the move and 5 s more")
        self.assertIn(0x20, summary["blocked_servo"]["status_bits"], "the simulated overload trip is recorded")
        self.assertEqual(summary["failures"], [])
        self.assertEqual(summary["fuse_proposal_a"], 15)   # the next standard fuse ≥ 1.5 × 9.6 A
        self.assertEqual([sim.torque(sid) for sid in SIX], [0] * 6, "the torque goes off after the observation")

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
