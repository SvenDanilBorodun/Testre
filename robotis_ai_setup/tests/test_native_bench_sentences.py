# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the bench says of the arm's state (spec B, B17): no program calls the arm limp, held or still unless the servos said so in that moment.
Every sentence in the programs that speaks of torque, of an arm that stands, holds, lies or fell is in
``fixtures/native_bench_state_sentences.json`` with what it rests on; a new or a changed one fails here until somebody has written that down.
Whether the words are true is ``test_native_bench_ctrl_c.py``'s: it holds them against the servos."""

from __future__ import annotations

import contextlib
import glob
import inspect
import io
import os
import re
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import native_bench_arms  # noqa: E402 - first: it puts the packages on the path
import native_bench_child  # noqa: E402
from native_bench_said import DRIVER, GERMAN, STATE, TEXTS, listed, of_the_driver, of_the_leader, sentences, unlisted  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from native_bench_hat import SimClock  # noqa: E402
from native_bench_play import Table  # noqa: E402

import sitting  # noqa: E402
from edubotics_armlink import client  # noqa: E402
from lib import bench_arm, bench_bus, driver_ast, hat_arm, hat_link, moves, pair  # noqa: E402

KINDS = {
    "read": "said right after the servos were asked; the basis names the function that asks",
    "plan": "what the program is about to do, or does in a step, not what is",
    "if": "a question, a condition or an instruction to him",
    "did": "what this program itself did or did not do",
    "record": "a judgement on this run's own readings, for the record and the list",
}
READERS = {
    "Power.look": bench_bus.Power.look, "open_servos": bench_bus.open_servos, "BenchArm.seen": bench_arm.BenchArm.seen, "BenchArm.torque_off": bench_arm.BenchArm.torque_off,
    "HatArm.seen": hat_arm.HatArm.seen, "HatArm.state": hat_arm.HatArm.state, "HatArm.limp": hat_arm.HatArm.limp, "HatArm.torque_off": hat_arm.HatArm.torque_off,
    "Pair.seen": pair.Pair.seen, "limp_first": hat_link.limp_first, "comes_to_rest": moves.comes_to_rest,
}


def of_the_bench():
    found = set()
    for path in glob.glob(os.path.join(sitting.BENCH, "**", "*.py"), recursive=True):
        name = os.path.relpath(path, sitting.BENCH).replace(os.sep, "/")
        with open(path, encoding="utf-8") as fh:
            found |= {(name, text) for text in sentences(fh.read())}
    return found


class Sentences(unittest.TestCase):
    def test_each_has_what_it_rests_on(self):
        known = {(one["file"], one["says"]) for one in listed()}
        found = of_the_bench() | {(DRIVER, text) for text in of_the_driver()} | {(TEXTS, text) for text in of_the_leader().values() if STATE.search(text) or GERMAN.search(text)}
        self.assertEqual(sorted(found - known), [], "say in the fixture what each of these rests on (KINDS above)")
        self.assertEqual(sorted(known - found), [], "nobody says these any more")
        self.assertEqual(len(known), len(listed()))
        for one in listed():
            with self.subTest(says=one["says"][:80]):
                self.assertIn(one["kind"], KINDS)
                self.assertGreater(len(one["basis"]), 10)
                if one["kind"] == "read":
                    self.assertTrue([name for name in READERS if name in one["basis"]] or re.search(r"\b\w+\.py::\w+", one["basis"]), one["basis"])

    def test_what_it_finds(self):
        for text in ("The arm is limp.", "It holds where it stands", "servo 3 may still be on", "Every servo says that its torque is off."):
            self.assertEqual(len(sentences(f"print({text!r})")), 1, text)
            self.assertEqual(len(sentences(f"print(f'{text} {{1 + 1}}')")), 1, text)
        self.assertEqual(sentences('def f():\n    """The arm is limp."""\n    return "a word"\n'), set())

    def test_what_stood_on_the_screen(self):
        """A sentence that was put together at run time, or that another part of the product said, is in no program's source."""
        sound = f"x5\n{bench_bus.STANDS.format('1, 2')}\n{bench_bus.LIMP}\nlimp-claw … ok"
        self.assertEqual(unlisted(sound), [])
        driver = driver_ast.load_driver(driver_ast.load_bus())
        for name in ("BOOT_HOME_FLOOR_REFUSAL_DE", "TOWER_GLIDE_REFUSAL_DE"):
            self.assertEqual(unlisted(f"x5 STOPPED: {driver[name]}\n"), [], name)
        self.assertEqual(unlisted(driver["edge_refusal_message"]([(2, 4090)], False)), [])
        for text in ("The arm is limp", "Its joints are free now.", "the arm lies there without power, nothing holds it", "the torque has gone",
                     "the arm link: armlink_gone (Die Verbindung zur Armsteuerung ist unterbrochen. Der Arm hält seine Stellung.)"):
            with self.subTest(says=text):
                self.assertTrue(unlisted(sound + "\n" + text + "\n"))

    def test_nobody_else_speaks_for_the_bench(self):
        """The arm link's German sentences say what is so in the product, not what the servos said here: the bench prints their code. Of the leader alone it
        prints the sentence too, in one place (``pair.said_of_the_leader``). Today's driver does speak German here, in the very moment in which its code did
        what it says: these are in the list (``of_the_driver``)."""
        for path in glob.glob(os.path.join(sitting.BENCH, "**", "*.py"), recursive=True):
            with open(path, encoding="utf-8") as fh:
                source = fh.read()
            if os.path.basename(path) == "pair.py":
                self.assertEqual(len(re.findall(r"^.*(?:sentence_de|texts_de).*$", source, re.M)), 1)
                source = source.replace(inspect.getsource(pair.said_of_the_leader), "")
            self.assertNotRegex(source, r"sentence_de|texts_de", path)

    def test_what_the_arm_link_says_of_the_leader(self):
        """One silent servo, a silent leader and a wrong torque limit had one word on the screen, „leader_fingerprint". And its sentences send him to a
        12 V supply: the leader has its own, with 6 V, and 12 V destroys its servos."""
        seen = of_the_leader()
        self.assertGreaterEqual(set(seen), {"leader_absent", "leader_lost", "leader_torqued", "leader_out_of_range", "leader_fingerprint", "leader_silent", "torque_limit_ram"})
        for key, said in seen.items():
            with self.subTest(key=key):
                self.assertNotRegex(said, "12[- ]V")
                self.assertEqual(unlisted(f"the leader: leader_fingerprint ({said})\n".replace("{}", "3")), [], "it speaks of an arm: it belongs into the list")
        silent = client.Result(False, "leader_silent", 0, client.sentence("leader_silent", {"sid": 14}))
        self.assertIn("Servo 14", pair.said_of_the_leader(silent))
        for code in ("teleop_lost", "stop_key", "bus_fault", "latched", "busy"):
            self.assertEqual(pair.said_of_the_leader(client.Result(False, code, 0, "Der Arm hält seine Stellung.")), "", code)
        self.assertEqual(pair.said_of_the_leader(client.Result(True, "ok")), "")

    def test_a_named_place_is_there(self):
        """``program.py::function`` in a basis: the function exists."""
        places = {place for one in listed() for place in re.findall(r"(\w+)\.py::(\w+)", one["basis"])}
        for module, function in sorted(places):
            path = next(p for p in (os.path.join(sitting.BENCH, f"{module}.py"), os.path.join(sitting.BENCH, "lib", f"{module}.py")) if os.path.exists(p))
            with open(path, encoding="utf-8") as fh:
                self.assertRegex(fh.read(), rf"def {function}\(", (module, function))


class WhatTheServosSay(native_bench_arms.ArmCase):
    """The readers the sentences rest on."""

    def test_a_reading_from_before_the_question_is_none(self):
        def servo(on, age):
            return {"torque_enable": on, "age_cycles": age}
        servos = [servo(0, 0), servo(1, 3), servo(0, 5), servo(1, 6), servo(0, 65535), servo(0, 1)]
        self.assertEqual(hat_link.torque_said(1_000_000, servos, 950_000), bench_bus.Seen((2,), (4, 5)))
        self.assertTrue(hat_link.torque_said(1_000_000, [servo(0, 0)] * 6, 950_000).limp)
        self.assertFalse(bench_bus.Seen((), (6,)).limp, "a servo that says nothing is no servo that is off")

    def test_his_hands_wait_until_every_servo_says_off(self):
        looks, asked, warns = [bench_bus.Seen((2, 3), ()), bench_bus.Seen((), (6,)), None, bench_bus.Seen((), ())], [], []
        bench_bus.POWER.start()

        def ask(question):
            asked.append(question)
            warns.append(bench_bus.POWER.on)
            return "again"
        hat_link.limp_first(lambda: looks.pop(0), ask)
        self.assertEqual((warns[0], bench_bus.POWER.on), (True, False), "broken off at the question it warns; not once the arm is limp")
        self.assertEqual([q.split(".")[0] for q in asked], ["Servo(s) 2, 3 HAVE TORQUE: the arm holds, a program before this one left it so",
                                                             "Servo(s) 6 do not say whether they have torque", "Servo(s) 1, 2, 3, 4, 5, 6 do not say whether they have torque"])

    def left_standing(self):
        """(table, HatArm): today's driver left the arm standing, SW1 came back to the board, which has found it and holds it."""
        table = Table(self)
        table.flash("prod")
        table.sb.advance(2_000_000)
        table.sw1(True)
        table.sb.advance(1_000_000)
        native_bench_child.stand(table.bus.servos, table.bus)
        table.sw1(False)
        table.sb.advance(300_000)
        arm = hat_arm.HatArm(table.port, clock=SimClock(table.sb), say=table.said.append)
        arm.connect()
        self.addCleanup(arm.disconnect)
        return table, arm

    def test_an_arm_the_board_never_switched_on(self):
        table, arm = self.left_standing()
        self.assertEqual(arm.state()["torque_mask"], 0x3F, "the board says what it read")
        self.assertEqual(arm.seen(), bench_bus.Seen((1, 2, 3, 4, 5, 6), ()))
        asked = []

        def ask(question):
            self.assertEqual([servo.reg[40] for servo in table.bus.servos], [1] * 6, "nobody lets it go before his word")
            asked.append(question)
            return "limp"
        arm.limp(ask)
        self.assertEqual(asked, [hat_arm.LIMP_AT_END])
        self.assertTrue(arm.seen().limp)

    def test_a_servo_that_says_nothing_after_the_torque_off(self):
        _table, arm = self.left_standing()
        bench_bus.POWER.start()
        bench_bus.POWER.asked()
        with mock.patch.object(arm, "seen", lambda: bench_bus.Seen((), (6,))):
            self.assertTrue(arm.torque_off())
        self.assertIn("MAY STILL BE UNDER POWER", bench_bus.POWER.words())
        self.assertTrue(arm.torque_off())
        self.assertEqual(bench_bus.POWER.words(), bench_bus.WAS_OFF)

    def test_however_it_ends(self):
        """Torque was asked for, and nobody looked since: it warns, and it has not ended well."""
        def ends_with(how):
            @bench_bus.says_why
            def main():
                bench_bus.POWER.asked()
                if how is not None:
                    raise how
                return 0
            return main
        for how in (None, RuntimeError("a defect"), OSError("the device was removed"), KeyboardInterrupt(), SystemExit(0)):
            with self.subTest(how=repr(how)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    try:
                        self.assertNotEqual(ends_with(how)(), 0)
                    except (RuntimeError, SystemExit):
                        pass
                self.assertEqual(out.getvalue().count("SOMETHING MAY STILL BE UNDER POWER"), 1)

    def test_the_leader_has_no_12_v(self):
        sim, cut = fs.leader_arm(state="provisioned"), []
        opened = bench_bus.open_bus

        @bench_bus.says_why
        def main():
            bus = bench_bus.open_servos("sim", tuple(s.id for s in sim.servos), loose=True)
            bench_bus.POWER.asked()
            cut.append(True)
            with mock.patch.object(bus, "torques", side_effect=OSError("the device was removed")):
                bus.close()
            return 0
        err = io.StringIO()
        with mock.patch.object(bench_bus, "open_bus", lambda _port, **kw: opened("sim", serial_factory=sim.serial_factory(), **kw)), \
                contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
            self.assertNotEqual(main(), 0)
        self.assertTrue(cut)
        self.assertIn("MAY STILL BE UNDER POWER", err.getvalue())
        self.assertIn(bench_bus.OF_A_SERVO, err.getvalue())
        self.assertNotIn("12 V", err.getvalue())

    def test_a_key_in_the_last_look(self):
        """What a program once read warns until a look says otherwise, also when that look is broken off."""
        table = Table(self)
        table.at = sitting.USB
        table.sw1(True)
        native_bench_child.stand(table.bus.servos, table.bus)
        real, looks = bench_bus.look_at_the_end, []

        def broken_off(*args):
            looks.append(args)
            raise KeyboardInterrupt

        @bench_bus.says_why
        def main():
            bench_bus.open_servos("sim", bench_bus.ARM_IDS).close()
            return 0
        for look, word in ((broken_off, "MAY STILL BE UNDER POWER"), (real, "STILL ENERGISED")):
            err = io.StringIO()
            with table.patched(), mock.patch.object(bench_bus, "look_at_the_end", look), contextlib.redirect_stderr(err):
                code = main()
            self.assertNotEqual(code, 0)
            self.assertIn(word, err.getvalue() + "".join(table.said))
            self.assertIn("THE ARM IS UNDER POWER ALREADY", "".join(table.said))
            table.said.clear()
        self.assertEqual(len(looks), 1)

    def test_he_goes_near_when_nothing_moves_any_more(self):
        class Arm:
            def __init__(self, places):
                self.places, self.clock, self.t = places, types.SimpleNamespace(now=lambda: self.t), 0.0

            def mark(self):
                return self.t

            def run(self, seconds):
                self.t += seconds

            def named(self, _name, begin):
                return [{"pos": (self.places(begin + k * 0.01), 5)} for k in range(int((self.t - begin) * 100))]
        still = Arm(lambda t: 1000 - 400 * max(0.0, 1.0 - t))
        moves.comes_to_rest(still)
        self.assertGreater(still.t, 1.0)
        with self.assertRaises(hat_arm.NotDone):
            moves.comes_to_rest(Arm(lambda t: 1000 + 60 * t))


if __name__ == "__main__":
    unittest.main()
