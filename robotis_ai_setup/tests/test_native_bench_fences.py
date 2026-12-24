# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench's fences (spec B, B02 acceptance 3 and its fail-safe start): the product never imports the bench,
and a bench script that touches hardware refuses to start without ``--bench`` — before it opens anything.
"""

from __future__ import annotations

import ast
import contextlib
import glob
import io
import os
import sys
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
if _BENCH not in sys.path:
    sys.path.insert(0, _BENCH)

from lib import bench_bus, hat_link  # noqa: E402

PRODUCT = ("armlink", "protocol", "firmware")
BENCH_MODULES = {os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(_BENCH, "**", "*.py"),
                                                                            recursive=True)}
# The scripts that drive the arm, a loose servo or the bus, with the arguments that would make them run.
HARDWARE_SCRIPTS = {
    "rg_h1_hold_home": ["--port", "COM99"],
    "b2_power": ["--port", "COM99", "--profile", "stress"],
    "b7_goal_write_autotorque": ["--port", "COM99"],
    "b9_register_dump": ["--port", "COM99", "--servos", "arm"],
    "vr_checks": ["--port", "COM99", "--gate", "VR1"],
    "pull_in_check": ["--port", "COM99"],
    "pf1_pinch_force": ["--port", "COM99", "--point", "claw"],
    "leader_limp_check": ["--port", "COM99"],
}


# The programs that move the arm behind the HAT (B09), or write its firmware (B10): they open its port through
# ``hat_link.open_port``.
HAT_ARM_SCRIPTS = {name: ["--port", "COM99"] for name in ("b4_link_loss", "b5_stall_smoothness", "b10_seam", "hil_checklist")}
HAT_ARM_SCRIPTS["p7_ota_power_cut"] = ["--port", "COM99", "--images", "nowhere"]


def _imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            yield ("." * node.level) + (node.module or "")


def offending_imports(text):
    """The imports of ``text`` that reach the bench: ``native.bench``/``bench``, its ``lib`` package, or a module
    named like one of the bench's."""
    out = []
    for name in _imports(ast.parse(text)):
        top = name.lstrip(".").split(".")[0]
        if name.startswith(("native.bench", "bench")) or top == "lib" or top in BENCH_MODULES:
            out.append(name)
    return out


class ProductNeverImportsBench(unittest.TestCase):
    def test_no_product_module_imports_the_bench(self):
        found = []
        n = 0
        for part in PRODUCT:
            for path in glob.glob(os.path.join(_REPO, "native", part, "**", "*.py"), recursive=True):
                n += 1
                with open(path, encoding="utf-8") as fh:
                    for name in offending_imports(fh.read()):
                        found.append(f"{os.path.relpath(path, _REPO)}: {name}")
        self.assertGreater(n, 20)
        self.assertEqual(found, [])

    def test_the_fence_sees_each_way_in(self):
        for text in ("import native.bench.lib.bench_arm\n", "from native.bench import rg_h1_hold_home\n",
                     "from lib import bench_bus\n", "import bench_arm\n", "from lib.record import write_record\n"):
            with self.subTest(text=text):
                self.assertTrue(offending_imports(text))
        self.assertEqual(offending_imports("from edubotics_boardproto import frame\nimport os\n"), [])


class NoHardwareWithoutTheBenchFlag(unittest.TestCase):
    def test_every_hardware_script_refuses_before_opening_anything(self):
        for module, argv in HARDWARE_SCRIPTS.items():
            with self.subTest(script=module):
                script = __import__(module)
                with mock.patch.object(bench_bus, "open_bus", side_effect=AssertionError("opened")), \
                        mock.patch.object(bench_bus, "exclusive_serial", side_effect=AssertionError("opened")):
                    with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
                        script.main(argv)
                self.assertEqual(str(ctx.exception), bench_bus.BENCH_FLAG_REFUSAL)

    def test_every_program_that_moves_the_hats_arm_refuses_before_opening_anything(self):
        for module, argv in dict(HAT_ARM_SCRIPTS, b4_link_loss=["--port", "COM99", "--child", "glide"]).items():
            for args in {tuple(argv), tuple(HAT_ARM_SCRIPTS[module])}:
                with self.subTest(script=module, args=args):
                    script = __import__(module)
                    with mock.patch.object(hat_link, "open_port", side_effect=AssertionError("opened")):
                        with self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
                            script.main(list(args))
                    self.assertEqual(str(ctx.exception), bench_bus.BENCH_FLAG_REFUSAL)

    def test_the_list_is_every_program_that_moves_the_hats_arm(self):
        self.assertEqual({name for name in self.scripts_that("HatArm") | self.scripts_that("add_arguments")},
                         set(HAT_ARM_SCRIPTS))

    @staticmethod
    def scripts_that(attribute):
        """The bench scripts that use ``hat_arm.<attribute>``."""
        out = set()
        for path in glob.glob(os.path.join(_BENCH, "*.py")):
            with open(path, encoding="utf-8") as fh:
                for n in ast.walk(ast.parse(fh.read())):
                    if isinstance(n, ast.Attribute) and n.attr == attribute and getattr(n.value, "id", "") == "hat_arm":
                        out.add(os.path.splitext(os.path.basename(path))[0])
        return out

    def test_the_list_is_every_script_that_opens_a_bus(self):
        openers = set()
        for path in glob.glob(os.path.join(_BENCH, "*.py")):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            if any(isinstance(n, ast.Attribute) and n.attr == "open_bus" for n in ast.walk(tree)):
                openers.add(os.path.splitext(os.path.basename(path))[0])
        # the checklist opens the servo bus too, long after its own refusal (HAT_ARM_SCRIPTS)
        self.assertIn("hil_checklist", HAT_ARM_SCRIPTS)
        self.assertEqual(openers, set(HARDWARE_SCRIPTS) | {"hil_checklist"})


if __name__ == "__main__":
    unittest.main()
