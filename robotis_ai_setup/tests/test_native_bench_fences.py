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
import re
import sys
import tempfile
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
if _BENCH not in sys.path:
    sys.path.insert(0, _BENCH)

from lib import announce, bench_bus, hat_link, keyboard  # noqa: E402
from lib.hat_arm import spec  # noqa: E402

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
    "shoulder_load": ["--port", "COM99"],
    "pf1_pinch_force": ["--port", "COM99", "--point", "claw"],
    "leader_limp_check": ["--port", "COM99"],
    "trial_registers": ["set", "p16", "--port", "COM99"],
    "spare_number": ["--port", "COM99"],
}


# The programs that move the arm behind the HAT (B09), or write its firmware (B10): they open its port through
# ``hat_link.open_port``.
HAT_ARM_SCRIPTS = {name: ["--port", "COM99"] for name in (
    "b4_link_loss", "b5_stall_smoothness", "b10_seam", "hil_checklist", "vr11_joint4", "x1_planner", "x2_inner_loop", "x4_jumps", "x5_stops",
    "x6_stall_at_speed", "x8_noise_heat", "x9_cycle_time", "x10_dead_zone")}
HAT_ARM_SCRIPTS["b6_collision"] = ["maps", "--port", "COM99"]
HAT_ARM_SCRIPTS["p7_ota_power_cut"] = ["--port", "COM99"]        # and one that writes its firmware (B10)
# The programs that move it behind the leader, through the arm link (B17).
PAIR_SCRIPTS = {"b12_teleop_lag_v1": [], "b13_windows_soak": [], "x3_replay_parity": [], "x12_leader_noise": ["--relay-tick", "timer"], "b6_collision": ["soak"]}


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
        # flash_image asks the board for its name before and after, and moves nothing
        self.assertEqual(self.scripts_that("HatArm") | self.scripts_that("add_arguments"), set(HAT_ARM_SCRIPTS) | {"flash_image"})

    def test_every_program_behind_the_leader_refuses_before_starting_the_arm_link(self):
        from lib import pair  # noqa: PLC0415 - it puts native/engine on the path
        for module, argv in PAIR_SCRIPTS.items():
            with self.subTest(script=module), mock.patch.object(pair, "ArmLinkProcess", side_effect=AssertionError("started")), \
                    self.assertRaises(SystemExit) as ctx, contextlib.redirect_stderr(io.StringIO()):
                __import__(module).main(argv)
            self.assertEqual(str(ctx.exception), bench_bus.BENCH_FLAG_REFUSAL)
        self.assertEqual(self.scripts_that("session", "pair"), set(PAIR_SCRIPTS))

    def test_no_program_sends_a_motion_by_itself(self):
        """Once a port was gone nothing moves before a typed word: ``HatArm.do`` and ``Pair._may_move`` see to it, for what goes through them."""
        by_itself, unnamed = [], set()
        for path in glob.glob(os.path.join(_BENCH, "**", "*.py"), recursive=True):
            name = os.path.relpath(path, _BENCH).replace(os.sep, "/")
            with open(path, encoding="utf-8") as fh:
                calls = [n for n in ast.walk(ast.parse(fh.read())) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)]
            for call in calls:
                owner = getattr(call.func.value, "attr", getattr(call.func.value, "id", ""))
                if owner == "client" and call.func.attr in ("energise", "traj", "mode", "teleop_on", "setpoint") and name != "lib/pair.py":
                    by_itself.append((name, call.lineno))
                if owner == "link" and call.func.attr == "send" and call.args:
                    if not isinstance(call.args[0], ast.Constant):
                        unnamed.add(name)
                    elif call.args[0].value in ("ENERGISE", "TRAJ", "MODE", "SETPOINT"):
                        by_itself.append((name, call.lineno))
        self.assertEqual(by_itself, [])
        self.assertEqual(unnamed, {"p7_ota_power_cut.py"}, "the orders of an update; the arm lies limp there")

    @staticmethod
    def scripts_that(attribute, module="hat_arm"):
        """The bench scripts that use ``<module>.<attribute>``."""
        out = set()
        for path in glob.glob(os.path.join(_BENCH, "*.py")):
            with open(path, encoding="utf-8") as fh:
                for n in ast.walk(ast.parse(fh.read())):
                    if isinstance(n, ast.Attribute) and n.attr == attribute and getattr(n.value, "id", "") == module:
                        out.add(os.path.splitext(os.path.basename(path))[0])
        return out

    def test_the_list_is_every_script_that_opens_a_bus(self):
        openers = set()
        for path in glob.glob(os.path.join(_BENCH, "*.py")):
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            if any(isinstance(n, ast.Attribute) and n.attr in ("open_bus", "open_servos") for n in ast.walk(tree)):
                openers.add(os.path.splitext(os.path.basename(path))[0])
        # the checklist opens the servo bus too, long after its own refusal (HAT_ARM_SCRIPTS)
        self.assertIn("hil_checklist", HAT_ARM_SCRIPTS)
        self.assertEqual(openers, set(HARDWARE_SCRIPTS) | {"hil_checklist"})


class SilenceIsAQuestion(unittest.TestCase):
    """The 12 V is off, SW1 stands on the other side, a cable is out: no servo answers. No program says anything of the arm then."""

    class Nobody:
        closed = False

        def ping(self, _sid):
            return False

        def close(self):
            self.closed = True

    def test_every_program_of_todays_driver_asks_and_records_nothing(self):
        rig = ["--arm-serial", "V1-0001", "--supply", "t", "--pc-model", "t", "--os-build", "t", "--cpu", "t", "--ram-gb", "8", "--power", "mains"]
        for module, argv in HARDWARE_SCRIPTS.items():
            with self.subTest(script=module), tempfile.TemporaryDirectory() as folder:
                bus, asked = self.Nobody(), []

                def ask(question, asked=asked):
                    asked.append(question)
                    if len(asked) == 3:
                        raise KeyboardInterrupt
                    return "again"
                with mock.patch.object(bench_bus, "open_bus", lambda *_a, bus=bus, **_kw: bus), mock.patch.object(keyboard.KEYBOARD, "ask", ask), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    try:
                        code = __import__(module).main([*argv, "--bench", *rig, "--records-dir", folder])
                    except (KeyboardInterrupt, SystemExit) as stop:
                        code = stop
                self.assertEqual(len(asked), 3, (code, asked))
                self.assertTrue(all("No servo answers on COM99. That is a question to you, and no result" in q for q in asked), asked)
                self.assertIn("NEVER 12 V" if module == "leader_limp_check" else "SW1", asked[0].replace("(never 12 V)", "(NEVER 12 V)"))
                self.assertTrue(bus.closed)
                self.assertEqual(glob.glob(os.path.join(folder, "**", "record.json"), recursive=True), [])

    def test_every_program_of_the_board_that_needs_the_servos_asks_too(self):
        """``HatArm.powered`` before anything is said of them: in ``stand``, or by itself; B1 has the board's link alone. P7 needs no servo,
        not even an arm."""
        asks = NoHardwareWithoutTheBenchFlag.scripts_that("stand", "arm") | NoHardwareWithoutTheBenchFlag.scripts_that("powered", "arm")
        self.assertEqual(asks, set(HAT_ARM_SCRIPTS) - {"p7_ota_power_cut"})
        self.assertEqual(NoHardwareWithoutTheBenchFlag.scripts_that("powered", "hat_link"), {"b1_bus_timing"})
        said, slept = iter([{"probe_code": hat_link.codes.PROBE_ALL_SILENT}, {"probe_code": 0}]), []
        ack = hat_link.powered({"probe_code": hat_link.codes.PROBE_ALL_SILENT}, lambda: next(said), lambda q: "again" if "no result" in q else "", slept.append)
        self.assertEqual((ack["probe_code"], len(slept)), (0, 2))


class WhatTheBenchNames(unittest.TestCase):
    def test_every_test_it_names_exists(self):
        """„… is held by test_native_bench_moves.py", said a program of a file nobody had ever written."""
        here, named = os.path.dirname(os.path.abspath(__file__)), set()
        for path in glob.glob(os.path.join(_BENCH, "**", "*.*"), recursive=True):
            if path.endswith((".py", ".md", ".json", ".sh")) and "records" not in os.path.relpath(path, _BENCH).split(os.sep)[:1]:
                with open(path, encoding="utf-8") as fh:
                    named |= set(re.findall(r"\btest_[a-z0-9_]+\.py", fh.read()))
        self.assertGreater(len(named), 10)
        self.assertEqual([name for name in sorted(named) if not os.path.exists(os.path.join(here, name))], [])


def ways_to_the_keyboard(text):
    """What in ``text`` reads the keyboard by itself."""
    out = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Name) and node.id == "input" or isinstance(node, ast.Attribute) and node.attr in ("stdin", "__stdin__"):
            out.append(node.id if isinstance(node, ast.Name) else f"….{node.attr}")
        names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
        out += [f"import {n}" for n in names if n.split(".")[0] in ("msvcrt", "termios", "tty", "getpass", "curses", "readline", "select", "fileinput")]
        if isinstance(node, ast.Constant) and node.value in ("/dev/tty", "CON", "CONIN$"):
            out.append(node.value)
    return out


class OneKeyboard(unittest.TestCase):
    """Every program asks through ``lib/keyboard.py`` and in no other way."""

    # record.py locks the folder of an open run with msvcrt; it reads no key with it
    OTHER_USES = {os.path.join("lib", "record.py"): ["import msvcrt"]}

    def test_nothing_else_reads_the_keyboard(self):
        seen = 0
        for path in glob.glob(os.path.join(_BENCH, "**", "*.py"), recursive=True):
            name = os.path.relpath(path, _BENCH)
            if name == os.path.join("lib", "keyboard.py"):
                continue
            seen += 1
            with open(path, encoding="utf-8") as fh:
                self.assertEqual(ways_to_the_keyboard(fh.read()), self.OTHER_USES.get(name, []), name)
        self.assertGreater(seen, 45)

    def test_the_fence_sees_each_way_in(self):
        for text in ("input('Enter ')\n", "def run(ask=input): pass\n", "import sys\nsys.stdin.readline()\n", "import msvcrt\n", "from termios import tcflush\n",
                     "import getpass\n", "open('CONIN$')\n"):
            with self.subTest(text=text):
                self.assertTrue(ways_to_the_keyboard(text))

    def test_every_ask_is_the_keyboards_unless_it_is_told_otherwise(self):
        """A default of its own would be another way of asking; and only a program that takes lines while the arm moves may listen: the
        sitting's own keyboard never does, or it would take the lines of the program it started."""
        found, listens = 0, set()
        for path in glob.glob(os.path.join(_BENCH, "*.py")):
            name = os.path.splitext(os.path.basename(path))[0]
            with open(path, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.FunctionDef):
                    named = node.args.args + node.args.kwonlyargs
                    defaults = [None] * (len(node.args.args) - len(node.args.defaults)) + node.args.defaults + node.args.kw_defaults
                    for arg, default in zip(named, defaults):
                        if arg.arg == "ask" and default is not None:
                            self.assertEqual(ast.unparse(default), "keyboard.ask", f"{name}.{node.name}")
                            found += 1
                if isinstance(node, ast.Attribute) and node.attr == "listen":
                    listens.add(name)
        self.assertGreater(found, 20)
        self.assertEqual(listens, {"rg_h1_hold_home", "b2_power", "x8_noise_heat"})


class EveryProgramSaysWhatMoves(unittest.TestCase):
    """The announcement of every program the sittings start: where he stands is far enough, and nothing hits the cushion."""

    def test_he_stands_outside_what_the_claw_can_reach(self):
        import sitting  # noqa: PLC0415
        moving = 0
        for step in sitting.every_step().values():
            said = sitting.of_the_page(step.name)
            text = "\n".join(said.lines())
            with self.subTest(step=step.name):
                self.assertRegex(text, r"Ctrl\+C: ")
                if said.claw is None:
                    self.assertNotIn("THE ARM MOVES", text)
                    continue
                moving += 1
                self.assertTrue(said.word)
                self.assertLessEqual(said.claw.out_cm + 10, announce.FREE_CM)
                self.assertGreater(said.claw.m_s, -1)
                for words in ("THE ARM MOVES", announce.STAND, said.under):
                    self.assertIn(words, text)
                if step.name == "touch":                                             # the one step with something under the claw, and it says what
                    self.assertRegex(said.under, r"under the claw stands the gauge.*When you pull the 12 V the arm falls onto it.*The camera tower is taken off\.$")
                else:
                    self.assertEqual(said.under, announce.UNDER)
                if said.claw != announce.ANYWHERE and not step.name.startswith("pull-in"):       # those begin or end on the table
                    self.assertGreater(said.claw.low_cm, announce.CUSHION_CM)
        self.assertGreater(moving, 35)

    def test_the_reach_is_the_arms(self):
        """``ANYWHERE`` and the free space hold for every pose the arm has, not only for those of today's programs."""
        limits = spec.JOINT_LIMITS_RAD
        farthest = 0.0
        for a in range(17):
            for b in range(17):
                for c in range(17):
                    q = [0.0] + [lo + (hi - lo) * k / 16 for k, (lo, hi) in zip((a, b, c), limits[1:4])] + [0.0]
                    tip = announce.fingertip(q)
                    farthest = max(farthest, (tip[0] ** 2 + tip[1] ** 2) ** 0.5)
        self.assertLessEqual(100 * farthest, announce.ANYWHERE.out_cm)
        self.assertGreater(100 * farthest, announce.ANYWHERE.out_cm - 3)

    def test_speed_and_reach_of_a_path_known_by_hand(self):
        """The base turns by a radian in a second: the claw runs on an arc of its own reach."""
        home = [0.0, 0.64, 0.64, 0.0, 0.0, 0.9]
        turned = [1.0, *home[1:]]
        tip = announce.fingertip(home)
        reach = (tip[0] ** 2 + tip[1] ** 2) ** 0.5
        found = announce.claw([(home, 0.0), (turned, 1.0)])
        self.assertAlmostEqual(found.m_s, reach, delta=0.11)
        self.assertAlmostEqual(found.out_cm, 100 * reach, delta=1.0)
        self.assertAlmostEqual(announce.claw(announce.jump(home, turned)).m_s, reach * announce.FASTEST_JOINT_RAD_S, delta=0.15)
        self.assertEqual(announce.claw([(home, 0.0)]).m_s, 0.0)


if __name__ == "__main__":
    unittest.main()
