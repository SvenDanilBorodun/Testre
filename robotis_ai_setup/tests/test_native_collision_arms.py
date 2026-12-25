# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The collision stop beside sound arms (spec B, B16; coordinator's decision 2026-12-24): what it must not do with nothing touched. The arms have the
weights of the V1 weight calculation, half of what the model of today expects."""

from __future__ import annotations

import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import native_collision_arms as arms  # noqa: E402
from native_bench_arms import SHAPES, hostbuild  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec, convert  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import Rig  # noqa: E402
from lib import bench_arm  # noqa: E402
from test_native_collision import FIT, _scratch_tree  # noqa: E402


SAMPLE = 20                      # of the 4,000 poses, every 200th: the whole of them was run once (docs/KNOWN-ISSUES.md)


class SoundArms(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.poses = arms.poses()[::arms.POSES // SAMPLE]

    def test_a_model_nobody_has_fitted_stops_no_arm(self):
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.assertEqual(arms.led_through(shape, self.poses), {"armed": False, "trips": []})

    def test_and_armed_it_would(self):
        """The finding: the same arm, the same poses, the stop armed with today's numbers. When this goes green by itself, the masses are right."""
        found = arms.led_through("plans its goals", self.poses, defines=arms.FITTED)
        self.assertTrue(found["armed"])
        self.assertTrue(found["trips"])
        self.assertEqual({joints for _pose, joints in found["trips"]}, {0b10}, "joint 2, whose weight is not there")

    def test_what_the_fit_has_to_reach(self):
        """With the right weights in the model and the stop armed as it ships: none of the seven is taken for a collision, at rest or in motion."""
        core = os.path.join(_scratch_tree(self, FIT, arms.RIGHT_WEIGHTS), "native", "firmware", "core")
        for shape in SHAPES:
            with self.subTest(shape=shape):
                self.assertEqual(arms.led_through(shape, self.poses, core=core), {"armed": True, "trips": []})


class AfterATrip(unittest.TestCase):
    """What the hold after a trip does to the arm and to a hand under its claw (coordinator 2026-12-25), with the physics of ``OnSomething``. The bare
    reading, three times, let the claw sink 4 to 9 cm; the goal it had would press on."""

    @classmethod
    def setUpClass(cls):
        cls.cores, cls.kept = {}, unittest.TestCase()             # a checkout for each kind of arm, for all of these
        cls.addClassCleanup(cls.kept.doCleanups)

    def rig(self, sag, *, core=None, goes_down=0.0, model_sag=None, **bus):
        """An arm that hangs ``sag`` times the design, two seconds at HOME in TELEOP; then the leader lowers joint 3 by ``goes_down`` rad at 0.3 rad/s."""
        hostbuild.need_compiler(self)
        key = model_sag or sag
        if core is None and key not in self.cores:
            self.cores[key] = os.path.join(_scratch_tree(self.kept, FIT, arms.RIGHT_WEIGHTS, arms.hangs(key),
                                                         ("COLLISION_THETA = (300.0, 300.0, 300.0, 300.0, 300.0)", "COLLISION_THETA = (100.0, 100.0, 100.0, 100.0, 100.0)")),
                                           "native", "firmware", "core")
        bus = arms.OnSomething.arm({"sag": sag}, **bus)
        r = Rig(bus, trace=False, variant=S.BENCH, tracker=False, core=core or self.cores[key])
        self.addCleanup(r.close)
        r.cycles(2)
        r.session()
        self.assertEqual((r.do("ENERGISE"), r.do("MODE", mode=1, reserved=0)), ("ok", "ok"))
        q = [*bench_arm.HOME_ARM_RAD, spec.GRIPPER_OPEN_RAD]
        for k in range(200):
            r.setpoint(convert.command_ticks(q))
            r.run_us(10_000)
        stood = bus.z
        if goes_down:
            bus.top = stood - 0.04
            for k in range(1500):
                q[2] = bench_arm.HOME_ARM_RAD[2] - min(goes_down, 0.003 * k)
                r.setpoint(convert.command_ticks(q))
                r.run_us(10_000)
                if r.events("collision"):
                    break
        return r, bus, stood

    def push(self, r, bus):
        """A push somewhere else on the arm, gone with the trip."""
        bus.set_external_load(2, 450.0)
        for _ in range(100):
            r.setpoint(convert.command_ticks([*bench_arm.HOME_ARM_RAD, spec.GRIPPER_OPEN_RAD]))
            r.run_us(10_000)
            if r.events("collision"):
                break
        bus.set_external_load(2, 0.0)
        self.assertEqual(len(r.events("collision")), 1)

    def test_the_claw_stays_where_it_is(self):
        for sag in (1.0, 2.4):
            with self.subTest(sag=sag):
                r, bus, stood = self.rig(sag)
                self.push(r, bus)
                r.run_us(1_500_000)
                self.assertLess(abs(stood - bus.z), 0.005, "today's sank by 4 cm, the soft one by 9")

    def test_a_hand_under_it_carries_almost_nothing(self):
        for sag in (1.0, 2.4):
            with self.subTest(sag=sag):
                r, bus, _stood = self.rig(sag, goes_down=0.35)
                self.assertEqual(len(r.events("collision")), 1)
                r.run_us(1_500_000)
                self.assertLess(bus.force, 0.5, "the bare weight of the arm there is 1.4 N")
                held, bus.top = bus.z, None
                r.run_us(1_500_000)
                self.assertLess(held - bus.z, 0.005, "and when the hand is gone the claw stays")

    def test_a_stop_that_holds_measured_does_not_let_it_sink_either(self):
        r, bus, stood = self.rig(2.4)
        for _ in range(3):
            self.assertEqual(r.do("STOP", kind=2, reserved=0), "ok")
            r.run_us(500_000)
        self.assertLess(abs(stood - bus.z), 0.008, "three times")

    def test_what_the_model_does_not_know_still_sinks(self):
        """100 g in the claw, and a servo that gives way half as much again as the maps say: 1 to 2 cm, and never up by more than one."""
        for what, sag, model_sag, grams, least, most in (("100 g", 1.0, 1.0, 100.0, 0.010, 0.025), ("softer than measured", 1.5, 1.0, 0.0, 0.007, 0.020),
                                                         ("stiffer than measured", 0.67, 1.0, 0.0, -0.010, -0.002)):
            with self.subTest(what):
                r, bus, stood = self.rig(sag, model_sag=model_sag, payload_g=grams)
                self.push(r, bus)
                r.run_us(1_500_000)
                self.assertTrue(least < stood - bus.z < most, f"{100 * (stood - bus.z):.1f} cm")


if __name__ == "__main__":
    unittest.main()
