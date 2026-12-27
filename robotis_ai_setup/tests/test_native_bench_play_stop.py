# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The seventh sitting played through (``native_bench_play.py``): the load maps on an arm of its real weight; the evaluation, once the model has the right
weights; the build session's part, its block written into ``arm_spec.py`` and rendered; and the presses on the board that came out of it. The poses are
fewer than the owner's. (The half hour behind the leader is ``test_native_collision_bench.py``'s: nobody plays a leader at this table.)"""

from __future__ import annotations

import math
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase  # noqa: E402 - first: the packages on the path
from native_bench_play import Table, seed  # noqa: E402
import native_bench_play as play  # noqa: E402
from native_collision_arms import RIGHT_WEIGHTS, checkout  # noqa: E402

import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
import proposed_values as values  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec, convert  # noqa: E402
from lib import announce, gravity, hat_arm, record, records  # noqa: E402

LEVER_M = 0.3                                    # HOME: how far the claw is from the middle of the base
ELBOW_M = 0.4                                    # and from joint 3's axis
FULL_NM = 50.0 * gravity.KGF_CM_NM               # the shoulder at 1000 ‰


def there_and_back(block):
    """Three of a block's poses, by glides its generator has looked at."""
    return [*block[:3], *reversed(block[:2])]


class Presses(Table):
    """He presses at the claw, harder and harder, from the moment the screen says so until it asks him for the number."""
    permille = 0.0
    farthest_m, stood = 0.0, None                # how far the claw gave way

    def hears(self, text):
        if "\aPRESS NOW" in text:
            for k in range(1, 400):
                self.plan.append((self.clock.now_us + k * 50_000, lambda k=k: self.presses(2.0 * k)))
        return super().hears(text)

    def presses(self, permille):
        self.permille = permille
        self.bus.set_external_load(2, permille)
        tip = announce.fingertip([convert.tick_to_rad(self.bus.servo(sid).reading(), spec.JOINT_SIGNS[sid - 1]) for sid in range(1, 7)])
        self.stood = self.stood if permille > 2.0 else tip
        self.farthest_m = max(self.farthest_m, math.dist(tip, self.stood))

    def under_the_claw(self, _prompt):
        """The gauge in its vise: joint 3 runs into it on the way down."""
        self.in_the_way(3, -110)
        return ""

    def the_gauge(self, _prompt):
        if self.gauge is not None:
            press, self.gauge.most = self.gauge.most, 0.0
            return f"{press / 1000.0 * FULL_NM / ELBOW_M:.1f}"
        newtons = self.permille / 1000.0 * FULL_NM / LEVER_M
        self.plan.clear()
        self.presses(0.0)
        return f"{newtons:.1f}".replace(".", ",")


class PlayStop(ArmCase):
    def docs(self):
        return records.load(self.folder)

    def new_images(self, table, core, commit):
        """They are on the computer, and the checklist has been done again on them."""
        table.core, table.commit = core, commit
        table.flash("diag")
        for cases in (play.sitting.LIMP_ITEMS, play.sitting.FIRST_ITEMS + play.sitting.OTHER_ITEMS):
            record.write_record("HIL", play.sitting.__file__, started_at=record.utc_now(), rig=record.rig(self.args(records_dir=self.folder)), firmware=None,
                                parameters={"image": play.VERSIONS["prod"], "git_sha": commit}, proposed_bar={}, verdict="pass", records_dir=self.folder,
                                summary={"cases": {c: {"failures": []} for c in cases}, "not_run": {}})

    def test_the_seventh(self):
        self.folder = self.tmp()
        seed(self, self.folder, third=True)
        table = Presses(self, hasty=True, answers={"in newtons": Presses.the_gauge, "Bring it in from the side": Presses.under_the_claw,
                                                   "go starts it": lambda t, _p: "s" if "NEXT: half-hour" in t.said[-1] else "go"})
        few = mock.patch.object(b6, "BLOCKS", [there_and_back(block) for block in b6.BLOCKS])
        few.start()
        self.addCleanup(few.stop)
        # the first day: the maps, and then it is the build session's turn
        self.assertEqual(table.sit(7, self.folder), 1)
        self.assertEqual([p[0][1] for p in table.programs if p[0][0] == "b6_collision.py"], ["maps"] * 3)
        self.assertIn("first the build session corrects the masses by the scale", next(line for line in reversed(table.said) if " evaluate " in line))
        self.assertEqual([table.bus.torque(sid) for sid in range(1, 7)], [0] * 6)
        self.assertTrue(any("NOTHING STOPS THE ARM WHEN IT MEETS SOMETHING" in p for p in table.prompts), "he was told")
        core, weighed = checkout(self, RIGHT_WEIGHTS)
        with weighed():
            self.assertEqual(table.sit(7, self.folder), 1)
        fit = b6_fit.of_run(self.docs(), "V1-TEST", "fit")[-1]
        self.assertEqual((fit["verdict_by_script"], fit["summary"]["failures"]), ("pass", []))
        # its block goes into the arm spec, and both halves are rendered from it
        with open(os.path.join(os.path.dirname(play.sitting.__file__), "..", "protocol", "arm_spec.py"), encoding="utf-8") as fh:
            source = fh.read()
        block = re.findall(r"^(COLLISION_\w+) = (.*)$", fit["summary"]["arm_spec"], re.M)
        self.assertEqual([name for name, _value in block][-1], "COLLISION_OMEGA0_RAD_S")
        block.append(("HANG_TICKS_PER_LOAD", re.search(r"^HANG_TICKS_PER_LOAD = (.*)$", fit["summary"]["arm_spec"], re.M).group(1)))
        core, knows = checkout(self, RIGHT_WEIGHTS, *((re.search(rf"^{name} = .*$", source, re.M).group(0), f"{name} = {value}") for name, value in block))
        self.new_images(table, core, "22" * 20)
        with knows():
            table.said.clear(), table.prompts.clear()
            self.assertEqual(table.sit(7, self.folder), 1, "the half hour is left")
        press = b6_fit.of_run(self.docs(), "V1-TEST", "contact")[-1]
        self.assertEqual((press["verdict_by_script"], press["summary"]["failures"]), ("pass", []))
        for case, n in press["summary"]["cases"].items():
            with self.subTest(case=case):
                self.assertEqual((n["touched"], n["joint_mask"]), (True, 0x02))
                self.assertLess(n["force_n"], b6.BAR_FORCE_N)
        self.assertLess(table.farthest_m, b6.SINKS_CM / 100, "as far as he was told, with the numbers of this arm's own maps")
        self.assertLess(max(abs(n["sank_cm"]) for n in press["summary"]["cases"].values()), 1.0)
        touch = b6_fit.of_run(self.docs(), "V1-TEST", "touch")[-1]
        self.assertEqual((touch["verdict_by_script"], touch["summary"]["failures"], list(touch["summary"]["cases"])), ("pass", [], list(b6.TOUCH_CASES)))
        self.assertEqual([p[0][1] for p in table.programs if p[0][0] == "b6_collision.py"], ["maps"] * 3 + ["contact", "touch", "lift"], "slow to brisk, in one go")
        lift = b6_fit.of_run(self.docs(), "V1-TEST", "lift")[-1]
        self.assertEqual((lift["verdict_by_script"], lift["summary"]["failures"], lift["parameters"]["grams"]), ("pass", [], spec.COLLISION_PAYLOAD_G))
        self.assertTrue(any(f"The bag of {spec.COLLISION_PAYLOAD_G} g taped to the tip of the claw" in p for p in table.prompts))
        self.assertGreater(min(n["room_left"] for n in lift["summary"]["cases"].values()), 20, "with the numbers of this arm's own maps")
        self.assertFalse(any("NOTHING STOPS THE ARM" in p for p in table.prompts))
        self.assertTrue(any("The board's collision stop is armed: it is what you test, on an arm that stands still" in p for p in table.prompts))
        self.assertTrue(any("while the arm is led it looks away" in p for p in table.prompts), "before the claw comes down by itself he reads what the stop does not do")
        self.assertEqual(table.watch.wrong, [])
        self.assertEqual(records.damaged(self.folder), [])
        self.assertEqual([table.bus.torque(sid) for sid in range(1, 7)], [0] * 6)
        found = {e["constant"]: p for e, _r, p in values.propose(self.docs(), "V1-TEST")}
        self.assertEqual({found[f"COLLISION_{name}"].word for name in ("VELOCITY_GATE_RAD_S", "STALE_CYCLES")}, {values.KEEP})
        self.assertEqual(found["COLLISION_THETA"].word, values.MISSING, "never without the half hour")

    def test_a_servo_that_protects_itself(self):
        """In the middle of a map: the arm stays where it is, he takes it by the word of the program, and nothing goes on beside it."""
        self.folder = self.tmp()
        seed(self, self.folder, third=True)
        table = Presses(self, answers={"next goes on with": "next"})
        few = mock.patch.object(b6, "BLOCKS", [there_and_back(block) for block in b6.BLOCKS])
        few.start()
        self.addCleanup(few.stop)
        real, done = table.hears, []

        def hears(text):
            if text.startswith("0.3:2 …") and not done:
                done.append(True)
                table.bus.force_status_bits(3, 0x20)
            return real(text)
        with mock.patch.object(table, "hears", hears):
            table.sit(7, self.folder)
        said = "\n".join(table.said)
        self.assertIn("joint 3: its servo protects itself (overload) and gives less than the arm needs. It is not moved any more: a hand under the forearm, then "
                      "the 12 V off", said)
        self.assertIn(hat_arm.HOLDS_ALONE, said)
        self.assertEqual(table.watch.wrong, [])
        first = b6_fit.of_run(self.docs(), "V1-TEST", "maps")[0]
        self.assertEqual(first["verdict_by_script"], "fail")
        self.assertEqual(first["summary"]["cases"]["0.3:1"]["failures"], [])


if __name__ == "__main__":
    unittest.main()
