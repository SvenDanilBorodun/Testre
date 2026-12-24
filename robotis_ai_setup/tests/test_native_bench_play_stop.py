# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The sixth sitting played through (``native_bench_play.py``): the load maps on an arm of its real weight; the evaluation, once the model has the right
weights; the build session's part, its block written into ``arm_spec.py`` and rendered; and the presses on the board that came out of it. The poses are
fewer than the owner's. (The half hour behind the leader is ``test_native_collision_bench.py``'s: nobody plays a leader at this table.)"""

from __future__ import annotations

import contextlib
import importlib.util
import os
import re
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase  # noqa: E402 - first: the packages on the path
from native_bench_play import Table, seed  # noqa: E402
import native_bench_play as play  # noqa: E402
from test_native_collision import _scratch_tree  # noqa: E402
from test_native_collision_arms import RIGHT_WEIGHTS  # noqa: E402

import b6_collision as b6  # noqa: E402
import b6_fit  # noqa: E402
import proposed_values as values  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import collision as model  # noqa: E402
from lib import gravity, hat_arm, record, records  # noqa: E402

LEVER_M = 0.3                                    # HOME: how far the claw is from the middle of the base
FULL_NM = 50.0 * gravity.KGF_CM_NM               # the shoulder at 1000 ‰


def there_and_back(block):
    """Three of a block's poses, by glides its generator has looked at."""
    return [*block[:3], *reversed(block[:2])]


class Presses(Table):
    """He presses at the claw, harder and harder, from the moment the screen says so until it asks him for the number."""
    permille = 0.0

    def hears(self, text):
        if "\aPRESS NOW" in text:
            for k in range(1, 400):
                self.plan.append((self.clock.now_us + k * 50_000, lambda k=k: self.presses(2.0 * k)))
        return super().hears(text)

    def presses(self, permille):
        self.permille = permille
        self.bus.set_external_load(2, permille)

    def the_gauge(self, _prompt):
        newtons = self.permille / 1000.0 * FULL_NM / LEVER_M
        self.plan.clear()
        self.presses(0.0)
        return f"{newtons:.1f}".replace(".", ",")


class PlayStop(ArmCase):
    def docs(self):
        return records.load(self.folder)

    def built(self, *changes):
        """The checkout as the build session leaves it: (its firmware's core, a context in which the programs read its arm spec)."""
        root = os.path.join(_scratch_tree(self, *changes), "native")
        about = importlib.util.spec_from_file_location("b16_new_spec", os.path.join(root, "protocol", "edubotics_boardproto", "arm_spec_gen.py"))
        new = importlib.util.module_from_spec(about)
        about.loader.exec_module(new)
        numbers = model.Model(new.COLLISION_A, new.COLLISION_B, new.COLLISION_C, new.COLLISION_D, new.COLLISION_THETA,
                              [int(w / spec.RAD_PER_TICK) for w in new.COLLISION_OMEGA0_RAD_S])

        @contextlib.contextmanager
        def checkout():
            names = {name: getattr(new, name) for name in dir(new) if name.isupper()}
            with mock.patch.multiple(spec, **names), mock.patch.object(b6.residuals, "__defaults__", (numbers,)):
                yield
        return os.path.join(root, "firmware", "core"), checkout

    def new_images(self, table, core, commit):
        """They are on the computer, and the checklist has been done again on them."""
        table.core, table.commit = core, commit
        table.flash("diag")
        for cases in (play.sitting.LIMP_ITEMS, play.sitting.FIRST_ITEMS + play.sitting.OTHER_ITEMS):
            record.write_record("HIL", play.sitting.__file__, started_at=record.utc_now(), rig=record.rig(self.args(records_dir=self.folder)), firmware=None,
                                parameters={"image": play.VERSIONS["prod"], "git_sha": commit}, proposed_bar={}, verdict="pass", records_dir=self.folder,
                                summary={"cases": {c: {"failures": []} for c in cases}, "not_run": {}})

    def test_the_sixth(self):
        self.folder = self.tmp()
        seed(self, self.folder, third=True)
        table = Presses(self, hasty=True, answers={"in newtons": Presses.the_gauge,
                                                   "go starts it": lambda t, _p: "s" if "NEXT: half-hour" in t.said[-1] else "go"})
        few = mock.patch.object(b6, "BLOCKS", [there_and_back(block) for block in b6.BLOCKS])
        few.start()
        self.addCleanup(few.stop)
        # the first day: the maps, and then it is the build session's turn
        self.assertEqual(table.sit(6, self.folder), 1)
        self.assertEqual([p[0][1] for p in table.programs if p[0][0] == "b6_collision.py"], ["maps"] * 3)
        self.assertIn("first the build session corrects the masses by the scale", next(line for line in reversed(table.said) if " evaluate " in line))
        self.assertEqual([table.bus.torque(sid) for sid in range(1, 7)], [0] * 6)
        self.assertTrue(any("NOTHING STOPS THE ARM WHEN IT MEETS SOMETHING" in p for p in table.prompts), "he was told")
        core, weighed = self.built(RIGHT_WEIGHTS)
        with weighed():
            self.assertEqual(table.sit(6, self.folder), 1)
        fit = b6_fit.of_run(self.docs(), "V1-TEST", "fit")[-1]
        self.assertEqual((fit["verdict_by_script"], fit["summary"]["failures"]), ("pass", []))
        # its block goes into the arm spec, and both halves are rendered from it
        with open(os.path.join(os.path.dirname(play.sitting.__file__), "..", "protocol", "arm_spec.py"), encoding="utf-8") as fh:
            source = fh.read()
        block = re.findall(r"^(COLLISION_\w+) = (.*)$", fit["summary"]["arm_spec"], re.M)
        self.assertEqual(len(block), 7)
        core, knows = self.built(RIGHT_WEIGHTS, *((re.search(rf"^{name} = .*$", source, re.M).group(0), f"{name} = {value}") for name, value in block))
        self.new_images(table, core, "22" * 20)
        with knows():
            table.said.clear(), table.prompts.clear()
            self.assertEqual(table.sit(6, self.folder), 1, "the half hour is left")
        press = b6_fit.of_run(self.docs(), "V1-TEST", "contact")[-1]
        self.assertEqual((press["verdict_by_script"], press["summary"]["failures"]), ("pass", []))
        for case, n in press["summary"]["cases"].items():
            with self.subTest(case=case):
                self.assertEqual((n["touched"], n["joint_mask"]), (True, 0x02))
                self.assertLess(n["force_n"], b6.BAR_FORCE_N)
        self.assertFalse(any("NOTHING STOPS THE ARM" in p for p in table.prompts))
        self.assertTrue(any("The board's collision stop is armed while it holds" in p for p in table.prompts))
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
            table.sit(6, self.folder)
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
