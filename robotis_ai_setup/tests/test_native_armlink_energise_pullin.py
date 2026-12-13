# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""After ``energise()`` answers ``ok`` the samples keep flowing (spec B, B14 acceptance 9; revision 7, seam SB4;
main spec §8.4).

ENERGISE runs inside one bus cycle and STATE goes out in every cycle of a session, so the follower samples never
pause across it. A joint the seed left outside its window is pulled in by the servo's own goal clamp at the seed's
``Goal_Speed``, and the following samples show it: exactly what a settle wait on the engine's side (today's
``FeetechArmNode._reading_after_pull_in``, called by spec C's C4-09 with one arm-link read per poll) needs.
"""

from __future__ import annotations

import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402

CLAW = 5
BELOW = 30                                  # ticks below the claw's window
DEAD_ZONE = 1                               # an STS servo stops within its dead zone (factory 1 tick): the pulled-in
                                            # claw reads 2047 against its edge 2048, as on today's arm


class EnergisePullIn(unittest.TestCase):
    def test_samples_flow_and_show_the_claw_pulled_in(self):
        hostbuild.need_compiler(self)
        low = spec.WINDOWS[CLAW][0]
        pose = list(TR.POSE)
        pose[CLAW] = convert.tick_to_rad(low - BELOW, convert.JOINT_SIGNS[CLAW])
        rig = TR.TeleopRig(follower_pose=pose, leader_pose=None, energise=False)
        self.addCleanup(rig.close)
        before = len(rig.followers)
        result = rig.engine.energise()
        self.assertTrue(result.ok, result)
        answered_ns = rig.now_ns()
        rig.run_for(1.2)
        samples = rig.followers[before:]
        cycles = [s.cycle for s in samples]
        self.assertEqual(cycles, list(range(cycles[0], cycles[0] + len(cycles))),
                         "contiguous cycles: no pause across the ENERGISE")
        claw = [(s.arrival_mono_ns, round(s.q_rad[CLAW] / spec.RAD_PER_TICK) + spec.CENTER_TICK) for s in samples]
        self.assertLess(claw[0][1], low, "the claw starts outside its window")
        settled = None
        for (t_a, a), (_t_b, b) in zip(claw, claw[1:]):
            if a >= low - DEAD_ZONE and a == b:
                settled = t_a
                break
        self.assertIsNotNone(settled, "the claw reached its window and settled (two equal readings)")
        self.assertLessEqual((settled - answered_ns) / 1e9, 1.0)
        self.assertEqual(rig.followers[-1].torque_mask, 0x3F)


if __name__ == "__main__":
    unittest.main()
