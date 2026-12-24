# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The sittings' runner (``sitting.py``) and their pages: what is done for this arm and this image, what a failed step holds back, what
an interrupted one leaves, and that every command it prints is one its program takes. The programs are replaced by a function
that writes their records; ``test_native_bench_play.py`` plays the sittings with the real ones."""

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import json
import os
import re
import sys
import tempfile
import shutil
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import patient  # noqa: E402 - first: it puts the packages on the path

import sitting  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
from lib import gravity, keyboard, record, records, trial  # noqa: E402

PAGES = os.path.join(os.path.dirname(sitting.__file__), "sittings")
NOW = "2026-12-24T08:00:00Z"


class Parsed(Exception):
    pass


class SittingCase(unittest.TestCase):
    def setUp(self):
        self.records_dir = tempfile.mkdtemp(prefix="bench_sitting_")
        self.addCleanup(shutil.rmtree, self.records_dir, True)
        images = {s.image for one in sitting.SITTINGS.values() for s in one.steps} - {None}
        self.rig = {"arm_serial": "V1-TEST", "board_port": "COM5", "servo_port": "COM6", "supply": "12 V 10 A", "pc_model": "a b", "os_build": "t",
                    "cpu": "t", "ram_gb": 8.0, "power": "mains", "gauge": "g", "leader_port": "COM7", "records_dir": self.records_dir,
                    "versions": {name: f"v-{name}" for name in images}, "hashes": {name: "ab" * 32 for name in images},
                    "commits": {name: "11" * 20 for name in images}}
        self.said, self.asked, self.started = [], [], []

    def write(self, gate, summary, parameters=None, verdict="pass", arm="V1-TEST", image=None, sha="ab" * 32, commit="11" * 20, started_at=NOW):
        args = argparse.Namespace(arm_serial=arm, supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains", notes="",
                                  records_dir=self.records_dir)
        firmware = None if image is None else {"variant": "bench", "build_number": 1, "sha256": sha}
        return record.write_record(gate, sitting.__file__, started_at=started_at, rig=record.rig(args), firmware=firmware,
                                   parameters=dict(parameters or {}, **({} if image is None else {"image": image, "git_sha": commit, "trial": (parameters or {}).get("trial")})),
                                   summary=summary, proposed_bar={}, verdict=verdict, records_dir=self.records_dir)

    def docs(self):
        return records.load(self.records_dir)

    def step(self, name):
        return sitting.every_step()[name]

    def left(self, name):
        return self.step(name).left(self.docs(), self.rig)

    def cases(self, gate, names, image, failures=(), not_run=(), verdict="pass", **more):
        found = {c: {"failures": ["broken"] if c in failures else []} for c in names if c not in not_run}
        return self.write(gate, {"cases": found, "not_run": {c: "no answer" for c in not_run}}, verdict="fail" if failures else verdict,
                          image=self.rig["versions"][image], **more)

    # a table where every program works
    def works(self, argv):
        """Writes what the program would have written."""
        self.started.append(argv)
        name, step = argv[0], next(s for s in sitting.every_step().values() if s.name == self.runner_step)
        left = step.left(self.docs(), self.rig)
        value = lambda flag, default=None: argv[argv.index(flag) + 1] if flag in argv else default  # noqa: E731
        gates = [argv[i + 1] for i, a in enumerate(argv) if a == "--gate"]
        image = step.image
        if name == "vr_checks.py":
            for gate in gates or [value("--manual")]:
                self.write(gate, {"arm_g": 940.0, "falls_and_payloads": True} if gate == "C0" else {"stopped_by": None})
        elif name == "b9_register_dump.py":
            self.write("B9", {"servos": {str(k): {"maximum_acceleration": self.maximum} for k in range(1, 7)}}, {"servos": value("--servos")},
                       "no_bar", arm=value("--arm-serial"))
        elif name == "b7_goal_write_autotorque.py":
            self.write("B7", {}, arm=value("--arm-serial"))
        elif name == "spare_number.py":
            self.write("SPARE-NUMBER", {"had": 1, "has": 6}, arm=value("--arm-serial"))
        elif name == "trial_registers.py":
            if argv[1] == "set":
                trial.write({"schema": trial.SCHEMA, "trial": argv[2], "register": trial.TRIALS[argv[2]][0], "opened_at": NOW},
                            records_dir=self.records_dir)
            else:
                note = trial.note(self.records_dir)
                trial.close(dict(note, closed_at="2026-12-24T23:00:00Z", found_at_restore={"1": trial.TRIALS[note["trial"]][1]}), f"{note['trial']}.json",
                            self.records_dir)
        elif name == "rg_h1_hold_home.py":
            pose = value("--pose", "home")
            typed = [float(x) for x in argv[argv.index("--pose") + 1:argv.index("--pose") + 6]] if pose not in ("home", "stretched") else None
            self.write("RG-H1", {}, {"part": value("--part", "both"), "hold_s": float(value("--hold-s", 7200)), "payload_g": float(value("--payload-g", 0)),
                                     "pose": {"name": "explicit" if typed else pose, "arm_rad": typed or [0.0]}})
        elif name == "b2_power.py":
            self.write("B2b" if value("--profile") == "stress" else "B2c", {}, {"joint": int(value("--joint", 3))})
        elif name == "pf1_pinch_force.py":
            self.write("PF-1", {"point": "claw", "fit": {"at_max_torque_limit_n": 80}}, verdict="no_bar")
        elif name == "leader_limp_check.py":
            self.write("LEADER-LIMP", {"servos": {str(k): {} for k in range(11, 17)}}, arm="V1L-TEST")
        elif name == "x2_inner_loop.py":
            self.write("X2", {"loops": {j: {"loop": {}, "validation_rms_ticks": 1.0} for j in "123456"}}, {"trial": value("--trial")}, image=self.rig["versions"][image])
        elif name in ("pull_in_check.py", "s13c_echo_latency.py", "b3_port_open_reset.py", "b1_bus_timing.py"):
            self.write({"p": "PULL-IN", "s": "S13c", "b3": "B3", "b1": "B1"}[name[:2] if name[0] == "b" else name[0]], {},
                       image=None if name[0] == "p" else self.rig["versions"]["diag"])
        else:
            gate = {"hil_checklist.py": "HIL", "b4_link_loss.py": "B4", "b5_stall_smoothness.py": "B5", "b10_seam.py": "B10"}.get(name) or \
                importlib.import_module(name[:-3]).GATE
            names = list(importlib.import_module(name[:-3]).CASES) if left in (["all"], ["both"]) else left
            self.write(
                gate, {"cases": {c: {"failures": []} for c in names}, "not_run": {}}, {"trial": value("--trial"), "acceleration": 50, "tracker": False,
                                                                                                  "relay_tick": value("--relay-tick")},
                image=self.rig["versions"][image])
        return 0

    maximum = 254

    def ack(self):
        """What the board on the table says of itself."""
        version = self.rig["versions"].get(self.board)
        return None if version is None else {"fw_version": version, "git_sha": bytes.fromhex(self.rig["commits"][self.board])}

    def play(self, number, answers=None, start=None, board=None):
        """The runner over ``works`` with a person who types what he is asked for: its exit code."""
        answers = dict(answers or {})
        self.board = board or "diag"

        def types(prompt):
            for words, said in (("go starts it", "go"), ("next goes on", "next"), ("new from the shop", "n")):
                if words in prompt:
                    return said
            word = keyboard.WORD.search(prompt)
            return word.group(1) if word else ""

        def ask(prompt):
            self.asked.append(prompt)
            self.assertLess(self.asked[-20:].count(prompt), 20, prompt)
            for words, said in list(answers.items()):
                if words in prompt:
                    if isinstance(said, list):
                        if not said:
                            continue
                        said = said.pop(0)
                    if isinstance(said, type):
                        raise said()
                    return said() if callable(said) else said
            return types(prompt)

        runner = sitting.Runner(number, self.rig, ask=ask, say=self.said.append, board=self.ack)

        def go(argv):
            if argv[0] == "flash_image.py":
                self.started.append(["flash", *argv[1:2], *(["--erase"] if "--erase" in argv else [])])
                self.board = argv[1]
                return 0
            return (start or self.works)(argv)
        real = sitting.command_of

        def remembered(step, rig, left):
            self.runner_step = step.name
            return real(step, rig, left)
        runner.start = go
        self.runner = runner
        with mock.patch.object(sitting, "command_of", remembered):
            return runner.run()


class Pages(SittingCase):
    def test_the_pages_are_the_programs_own_steps(self):
        self.assertEqual(sorted(os.listdir(PAGES)), [f"{n}.md" for n in sitting.SITTINGS])
        for number in sitting.SITTINGS:
            with open(os.path.join(PAGES, f"{number}.md"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), sitting.page(number), f"python native/bench/sitting.py {number} --page > native/bench/sittings/{number}.md")

    def test_no_sitting_is_longer_than_three_hours_and_a_bit(self):
        for number, one in sitting.SITTINGS.items():
            minutes = sitting.with_reserve(s for s in one.steps if s.needed is not sitting.capped)
            self.assertLessEqual(minutes, 215, number)

    def test_names_are_unique_and_every_hold_names_a_step(self):
        names = [s.name for one in sitting.SITTINGS.values() for s in one.steps]
        self.assertEqual(len(names), len(set(names)))
        order = {name: k for k, name in enumerate(names)}
        for step in sitting.every_step().values():
            for before in step.holds_back:
                self.assertLess(order[before], order[step.name], f"{step.name} waits for a later step")

    def test_every_command_is_one_its_program_takes(self):
        """Each step's whole command, with all of its cases and with one left, through the program's own parser."""
        real = argparse.ArgumentParser.parse_args
        self.rig["versions"], checked = {}, 0

        def parsed(parser, args=None, namespace=None):
            real(parser, args, namespace)
            raise Parsed
        for step in sitting.every_step().values():
            left = step.left([], self.rig) or ["x"]
            for cases in (left, left[:1]):
                if step.command is None or cases == ["x"] and "trial" not in step.name:
                    continue
                argv = sitting.command_of(step, self.rig, cases)
                program = importlib.import_module(argv[0][:-3])
                with self.subTest(step=step.name, command=sitting.printable(argv)), mock.patch.object(argparse.ArgumentParser, "parse_args", parsed), \
                        contextlib.redirect_stderr(io.StringIO()) as err:
                    try:
                        with self.assertRaises(Parsed):
                            program.main(list(argv[1:]))
                    except SystemExit:
                        self.fail(err.getvalue()[-300:])
                    checked += 1
                self.assertEqual(argv.count("--arm-serial"), 1)
        self.assertGreater(checked, 80)

    def test_every_item_of_the_checklist_has_its_place(self):
        from hil_checklist import ITEMS  # noqa: PLC0415
        parts = sitting.LIMP_ITEMS + sitting.FIRST_ITEMS + sitting.OTHER_ITEMS
        self.assertEqual((sorted(parts), len(parts)), (sorted(ITEMS), len(set(parts))))

    def test_each_image_named_is_built_and_every_gate_of_a_value_is_in_a_sitting(self):
        import proposed_values  # noqa: PLC0415
        import unmeasured  # noqa: PLC0415
        text = "".join(sitting.page(n) for n in sitting.SITTINGS)
        programs = {"VR": "vr_checks", "PULL-IN": "pull_in_check", "RG-H1": "rg_h1", "B2": "b2_power", "PF-1": "pf1", "S13c": "s13c", "HIL": "hil_checklist",
                    "C0": "vr_checks", "B9": "b9_", "B10": "b10_", "B1": "b1_", "B4": "b4_", "X": "x"}
        for entry in unmeasured.entries():
            for gate in proposed_values.RULES[entry["constant"]].gates:
                if gate == "P7":
                    continue                  # the update package's own bench
                key = next(k for k in programs if gate == k or gate.startswith(k) and k in ("VR", "B2", "X"))
                word = f"x{gate[1:]}_" if key == "X" else programs[key]
                self.assertIn(f"native/bench/{word}", text, (entry["constant"], gate))


class Done(SittingCase):
    def test_a_record_counts_for_its_arm_and_its_image_only(self):
        cases = list(sitting.x5.CASES)
        self.cases("X5", cases, "bench-254", arm="V1-OTHER")
        self.assertEqual(self.left("stops-254"), cases)
        self.cases("X5", cases[:5], "bench-254")
        self.assertEqual(self.left("stops-254"), cases[5:])
        self.assertEqual(self.left("stops-254t"), cases, "the same gate on another image")
        self.cases("X5", cases[5:], "bench-254", sha="cd" * 32)
        self.assertEqual(self.left("stops-254"), cases, "another build with the same version ran last: nothing of this one is known to hold beside it")
        self.cases("X5", cases[5:], "bench-254", failures=cases[5:6], not_run=cases[6:7])
        self.assertEqual(self.left("stops-254"), cases[5:7])
        self.cases("X5", cases[5:7], "bench-254")
        self.assertEqual(self.left("stops-254"), [])
        self.cases("X5", cases[:1], "bench-254", failures=cases[:1])
        self.assertEqual(self.left("stops-254"), cases[:1], "the newest record of a case counts")

    # Each step whose program writes one record for all it does, and what such a program leaves when it was broken off
    ONE_RECORD = {"bus": ("B1", "diag"), "ports": ("B3", "diag"), "echo": ("S13c", "diag"), "pull-in": ("PULL-IN", None), "stress": ("B2b", None),
                  "blocked-3": ("B2c", None), "two-hours": ("RG-H1", None)}

    def test_a_step_that_was_broken_off_is_not_done(self):
        """Ctrl+C after 5 of 1000 openings of the port, at the second half of the bus test, in the stress: the page says he may stop in the
        middle of one, so it comes again."""
        for name, (gate, image) in self.ONE_RECORD.items():
            parameters = {"B2b": {}, "B2c": {"joint": 3}, "RG-H1": {"part": "both", "hold_s": 7200.0, "payload_g": 0.0, "pose": {"name": "home", "arm_rad": [0.0]}}}.get(gate, {})
            version = None if image is None else self.rig["versions"][image]
            with self.subTest(step=name):
                self.assertTrue(self.left(name))
                for says in ({"ended_by": "Ctrl+C"}, {"not_run": {"with pyserial's defaults": "the program was ended"}}, {"interrupted": True}):
                    self.write(gate, says, parameters, "no_bar", image=version)
                    self.assertTrue(self.left(name), says)
                self.write(gate, {}, parameters, image=version)
                self.assertEqual(self.left(name), [])

    def test_an_arm_that_was_changed_is_measured_again(self):
        """A servo replaced after sitting 3: nothing measured before says anything of this arm; the loose servos' records stay."""
        for number in (1, 2, 3):
            self.play(number)
        self.assertEqual([s for s in ("order", "registers", "loops", "loose-3215-registers") if self.left(s)], [])
        said = iter(["", "servo 3 replaced"])
        with contextlib.redirect_stdout(io.StringIO()):
            folder = sitting.note_change(lambda _q: next(said), self.rig)
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            self.assertEqual((json.load(fh)["gate"]), records.CHANGED)
        again = [s.name for n in (1, 2, 3) for s in sitting.SITTINGS[n].steps if s.left(self.docs(), self.rig)]
        self.assertIn("order", again)
        self.assertIn("loops", again)
        self.assertEqual([s for s in again if s.startswith("loose-")], [])
        self.assertGreater(len(again), 25)

    def test_a_new_build_is_tested_again(self):
        """„b1-prod" once more, from another commit, or the same commit and other bytes: what the build before did counts no more."""
        cases = list(sitting.FIRST_ITEMS)
        self.cases("HIL", cases, "prod")
        self.assertEqual(self.left("checklist"), [])
        self.rig["commits"]["prod"] = "22" * 20
        self.assertEqual(self.left("checklist"), cases)
        self.rig["commits"]["prod"], self.rig["hashes"]["prod"] = "11" * 20, "cd" * 32
        self.assertEqual(self.left("checklist"), cases)

    def test_an_interrupted_fit_is_asked_for_whole_joints(self):
        """A joint its model does not explain is measured all the same: it is not asked for again and again."""
        fit = {"loop": {}, "validation_rms_ticks": 1.0}
        self.write("X2", {"loops": {"1": fit, "2": dict(fit, validation_rms_ticks=8.6)}}, image=self.rig["versions"]["bench-254"])
        self.assertEqual(self.left("loops"), [c for c in x2.CASES if c[-1] in "3456"])
        self.assertEqual(len(self.left("loops")) % 3, 0)

    def test_an_arm_that_is_too_heavy(self):
        """Above 1.1 kg: no falls, no payload; the hold itself stays."""
        self.write("C0", {"arm_g": 1240.0, "falls_and_payloads": False})
        docs = self.docs()
        argv = sitting.command_of(self.step("two-hours"), self.rig, self.left("two-hours"))
        self.assertEqual(argv[1:3], ["--part", "hold"])
        self.assertLess(self.step("two-hours").minutes, 200)
        for name in ("home-20g", "stretched-100g", "far-0g", "planner-50", "planner-254", "loops", "jumps-254", "stops-254t", "trial-85-run"):
            self.assertIn("1240 g", self.step(name).needed(docs, self.rig))
        for name in ("checklist", "wrist", "dead-zone", "cycle-254t"):
            self.assertIsNone(self.step(name).needed(docs, self.rig))

    def test_what_loads_the_shoulder_as_the_far_reach_does_is_for_a_light_arm(self):
        """By the holding torque of joint 2 along each step's own paths, and not by its name."""
                from lib import driver_ast  # noqa: PLC0415
        geometry = driver_ast.load_geometry()

        def shoulder(poses):
            return max(abs(gravity.holding_torques(geometry, list(q)[:5])[0]) for q in poses)
        most = 0.9 * shoulder([[float(w) for w in sitting.FAR.split()]])
        heavy = [{"gate": "C0", "rig": {"arm_serial": "V1-TEST"}, "parameters": {}, "summary": {"arm_g": 1240.0, "falls_and_payloads": False}}]
        held = 0
        for step in sitting.every_step().values():
            program = step.command and importlib.import_module(step.command(sitting.BY_HAND, step.left([], sitting.BY_HAND))[0][:-3])
            if not hasattr(program, "moves_of"):
                continue
            paths = [path for case in getattr(program, "CASES", None) or program.ITEMS for path in program.moves_of(case)[1]]
            if paths and shoulder(q for path in paths for q, _t in path) > most:
                held += 1
                self.assertIsNotNone(step.needed(heavy, self.rig), step.name)
        self.assertGreaterEqual(held, 9)

    def test_a_trial_step_only_for_a_capped_arm(self):
        for maximum, needed in ((254, False), (150, True)):
            with self.subTest(maximum=maximum):
                self.write("B9", {"servos": {str(k): {"maximum_acceleration": maximum} for k in range(1, 7)}}, {"servos": "arm"}, "no_bar",
                           started_at=f"2026-12-24T08:00:0{int(needed)}Z")
                self.assertEqual(self.step("trial-85-set").needed(self.docs(), self.rig) is None, needed)


class Runner(SittingCase):
    def test_all_five_in_order_and_nothing_twice(self):
        for number in sitting.SITTINGS:
            code = self.play(number)
            self.assertEqual(code, 0, self.said[-3:])
            self.assertIn("complete", self.said[-1])
        ran = [a[0] for a in self.started]
        self.assertEqual(ran.count("rg_h1_hold_home.py"), 11, "the two hours are the hold at HOME without a payload too")
        self.started.clear()
        for number in sitting.SITTINGS:
            self.assertEqual(self.play(number), 0)
        self.assertEqual(self.started, [], "everything is recorded")

    def test_a_capped_arm_gets_its_trial_and_loses_it_again(self):
        self.maximum = 150
        for number in (1, 2, 3):
            self.assertEqual(self.play(number), 0, self.said[-3:])
        kinds = [" ".join(a[1:3]) for a in self.started if a[0] == "trial_registers.py"]
        self.assertEqual([k.split(" --")[0] for k in kinds], ["set acc85", "restore", "set p16", "restore"])
        self.assertIsNone(trial.note(self.records_dir))

    def test_the_switch_moves_only_when_it_must_and_the_image_only_when_it_is_another(self):
        self.play(1)
        moves = [a for a in self.asked if "Then SW1" in a]
        self.assertEqual(len(moves), 2, "to the set-up position, then to the board")
        self.assertTrue(all("Lies the arm limp" in a and "Type " in a for a in moves))
        self.assertEqual([a[1] for a in self.started if a[0] == "flash"], ["diag", "prod"], "diag was on the board: its chip is read back once all the same")

    def test_a_failed_first_step_holds_back_everything_that_moves(self):
        def start(argv):
            if "VR3" in argv:
                self.write("VR1", {}), self.write("VR3", {}, verdict="fail")
                return 1
            return self.works(argv)
        self.assertEqual(self.play(1, start=start), 1)
        self.assertIn("order", self.said[-1])
        self.started.clear()
        for number in (2, 3, 4):
            self.assertEqual(self.play(number, start=start), 1)
        self.assertEqual([a for a in self.started if a[0] != "flash"], [], "no program that energises the arm was offered")

    def test_a_stop_that_does_not_stop_holds_back_the_rest_of_the_day(self):
        self.play(1), self.play(2)
        self.started.clear()

        def start(argv):
            if argv[0] == "hil_checklist.py":
                self.started.append(argv)
                self.cases("HIL", sitting.FIRST_ITEMS, "prod", failures=["stops-in-teleop"])
                return 1
            return self.works(argv)
        self.assertEqual(self.play(3, start=start), 1)
        self.assertEqual({a[0] for a in self.started}, {"b2_power.py", "hil_checklist.py", "flash"})

    def test_interrupted_and_gone_on_another_day(self):
        self.play(1), self.play(2)
        self.started.clear()

        def broken_off(argv):
            if argv[0] == "x5_stops.py":
                self.cases("X5", sitting.x5.CASES[:4], "bench-254", not_run=sitting.x5.CASES[4:], verdict="no_bar")
                return 2
            return self.works(argv)
        self.play(3, {"not hold back": ["r", "next"], "go starts it": ["go"] * 17 + ["q"]}, start=broken_off)
        self.started.clear()
        self.assertEqual(self.play(3), 0, self.said[-2:])
        stops = next(a for a in self.started if a[0] == "x5_stops.py")
        self.assertEqual(stops[stops.index("--cases") + 1].split(","), list(sitting.x5.CASES[4:]))

    def test_only_go_starts_a_step(self):
        """„n" and an Enter alone started it once."""
        self.assertEqual(self.play(1, {"go starts it": [""], "Please type go": ["n", "no", "y", "", "q"]}), 1)
        self.assertEqual(self.started, [])

    def test_a_board_of_an_older_build_is_flashed(self):
        """It says the right version: a repaired image is „b1" again. What it was built from, and at the last its chip, say which it is."""
        self.play(1)
        prod = dict(fw_version="v-prod", git_sha=bytes.fromhex("33" * 20))
        step = self.step("checklist")
        for name, ack, flashes in (("the same build, read back already", self.ack, 0), ("an older one", lambda: prod, 1)):
            with self.subTest(board=name):
                self.board, flashed = "prod", []
                runner = sitting.Runner(3, self.rig, ask=patient(), say=self.said.append, board=ack,
                                        start=lambda argv, flashed=flashed: flashed.append(argv) or 0)
                runner.on_chip = ("prod", "ab" * 32)
                self.assertIs(runner.ready(step), not flashes, "one that still names the old commit after the flashing is not used")
                self.assertEqual(len(flashed), flashes)

    def test_a_hat_from_the_shop_is_erased_once(self):
        for new in ("y", "n"):
            with self.subTest(new=new):
                self.board, flashed = None, []

                def start(argv, flashed=flashed):
                    flashed.append(argv)
                    self.board = "diag"
                    return 0
                runner = sitting.Runner(1, self.rig, ask=patient(lambda p, new=new: new if "new from the shop" in p else ""), say=self.said.append,
                                        board=self.ack, start=start)
                self.assertTrue(runner.ready(self.step("echo")))
                self.assertEqual(["--erase" in argv for argv in flashed], [new == "y"])

    def test_the_plugs_of_the_loose_servos_are_said_and_taken_back(self):
        self.play(1)
        plugs = [a for a in self.asked if "12 V off." in a and "Press Enter when that is done" in a]
        self.assertEqual([next(w for w in ("STS3215", "STS3250", "BACK INTO THE HAT") if w in a) for a in plugs], ["STS3215", "STS3250", "BACK INTO THE HAT"])
        ran = [a[0] for a in self.started]
        self.assertLess(ran.index("spare_number.py"), ran.index("hil_checklist.py"), "the spare servo has its number before the item that wants it")

    def test_without_reboot_nothing_waits_for_it(self):
        """The board of today knows no REBOOT: the item is named and left out, sitting 3 is complete, and sitting 4's warm half is not needed;
        with the firmware that has it (another build) both come."""
        self.play(1), self.play(2)

        def start(argv):
            if argv[0] == "hil_checklist.py" and sitting.RESTART in ",".join(argv):
                self.started.append(argv)
                self.write("HIL", {"cases": {c: {"failures": []} for c in sitting.OTHER_ITEMS}, "not_run": {sitting.RESTART: "no REBOOT"}, "not_in_firmware": [sitting.RESTART]},
                           {}, "no_bar", image="v-prod")
                return 1
            return self.works(argv)
        self.assertEqual(self.play(3, start=start), 0, self.said[-2:])
        self.assertIn("no REBOOT yet", self.step("warm-restart").needed(self.docs(), self.rig))
        self.assertEqual(self.play(4, start=start), 0, self.said[-2:])
        self.assertIn("left out today", sitting.page(3))
        self.rig["commits"]["prod"] = "22" * 20
        self.assertIn(sitting.RESTART, self.left("checklist-rest"))
        self.assertIsNone(self.step("warm-restart").needed(self.docs(), self.rig))

    def test_q_and_s(self):
        self.assertEqual(self.play(1, {"go starts it": ["s", "q"]}), 1)
        self.assertEqual(self.started, [])
        self.assertIn("Start it again any day", self.said[-1])

    def test_a_trial_left_open_is_put_back_before_anything_else(self):
        self.play(1), self.play(2)
        trial.write({"schema": trial.SCHEMA, "trial": "p16", "register": 21, "opened_at": NOW}, records_dir=self.records_dir)
        self.started.clear()
        self.play(4)
        self.assertEqual(self.started[0][:2], ["trial_registers.py", "restore"])
        self.assertIsNone(trial.note(self.records_dir))

    def test_a_trials_note_nobody_can_read_stops_the_sitting(self):
        path = trial.write({"schema": trial.SCHEMA, "trial": "p16"}, records_dir=self.records_dir)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{")
        with self.assertRaisesRegex(SystemExit, "may carry a trial value"):
            self.play(1)
        self.assertEqual(self.started, [])

    def test_a_trial_that_was_not_put_back_is_put_back_before_the_next_step(self):
        self.play(1), self.play(2)
        self.started.clear()
        self.assertEqual(self.play(3, {"go starts it": lambda: "s" if self.runner_step == "trial-p16-back" else "go"}), 0, self.said[-2:])
        ran = [a[0] if a[0] != "trial_registers.py" else a[1] for a in self.started if a[0] != "flash"]
        self.assertEqual(ran[ran.index("set"):][:4], ["set", "x2_inner_loop.py", "restore", "x5_stops.py"], ran)

    def test_a_trials_run_left_out_ends_the_trial_once(self):
        """The value is put back, and its „set" does not come round again."""
        self.play(1), self.play(2)
        self.started.clear()
        self.assertEqual(self.play(3, {"go starts it": lambda: "s" if self.runner_step == "trial-p16-run" else "go"}), 1)
        self.assertIn("trial-p16-run", self.said[-1])
        self.assertEqual([a[1] for a in self.started if a[0] == "trial_registers.py"], ["set", "restore"])
        self.assertIsNone(trial.note(self.records_dir))

    def test_a_missing_image_or_a_flash_that_failed_leaves_the_step(self):
        del self.rig["versions"]["diag"]
        self.assertEqual(self.play(1, board="prod"), 1)
        self.assertIn("build it first", " ".join(self.said))
        self.rig["versions"]["diag"] = "v-diag"
        self.board = "prod"
        runner = sitting.Runner(1, self.rig, ask=patient(), say=self.said.append, start=lambda _argv: 2, board=self.ack)
        self.assertFalse(runner.ready(self.step("echo")))
        self.assertIn("does not run diag", self.said[-1])

    def test_the_childs_ctrl_c_is_the_childs(self):
        """The parent waits on; what the child does with it is its own."""
        waits = [KeyboardInterrupt, KeyboardInterrupt, 130]

        def wait():
            found = waits.pop(0)
            if isinstance(found, type):
                raise found
            return found
        with mock.patch.object(sitting.subprocess, "Popen", lambda argv: types.SimpleNamespace(wait=wait, argv=argv)):
            runner = sitting.Runner(1, self.rig, ask=patient(), say=self.said.append)
            self.assertEqual(runner.start(["b1_bus_timing.py"]), 130)


class RigWords(SittingCase):
    def test_images_of_two_builds_are_not_used(self):
        def folder(commits):
            images = tempfile.mkdtemp(prefix="bench_images_")
            self.addCleanup(shutil.rmtree, images, True)
            for name, commit in commits.items():
                os.makedirs(os.path.join(images, name))
                with open(os.path.join(images, name, "BUILD-MANIFEST.json"), "w", encoding="utf-8") as fh:
                    json.dump({"fw_version": f"b1-{name}", "app_sha256": "ab" * 32, "commit": commit}, fh)
            return images
        self.assertEqual(sitting.with_images({}, folder({"prod": "ab" * 20, "bench-50": "ab" * 20 + "-dirty"}))["commits"], {"prod": "ab" * 20, "bench-50": "ab" * 20})
        with self.assertRaisesRegex(SystemExit, "prod of cdcdcdcd.*images.sh, without a name"):
            sitting.with_images({}, folder({"prod": "cd" * 20, "bench-50": "ab" * 20}))

    def ask(self, words):
        path = os.path.join(self.records_dir, "rig.json")
        said = iter(words)
        return sitting.ask_rig(lambda _q: next(said), path), path

    def test_asked_once_and_kept(self):
        rig, path = self.ask(["", "V1-0007", "COM5", "COM6", "12 V", "laptop", "26100", "i3", "x", "8,5", "yes", "mains", "", ""])
        self.assertEqual((rig["arm_serial"], rig["ram_gb"], rig["power"], rig["gauge"]), ("V1-0007", 8.5, "mains", ""))
        self.assertEqual(sitting.load_rig(path), rig)
        again, _path = self.ask([""] * 11)
        self.assertEqual(again, rig, "Enter keeps what is there")
        with self.assertRaisesRegex(SystemExit, "the same"):
            self.ask(["", "COM6"] + [""] * 9)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{")
        self.assertIsNone(sitting.load_rig(path))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(SystemExit, "sitting.py rig"):
            sitting.main(["1", "--rig", path])

    def test_the_list(self):
        path = os.path.join(self.records_dir, "rig.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({k: self.rig[k] for k, _q in sitting.RIG_QUESTIONS}, fh)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sitting.main(["2", "--list", "--rig", path, "--records-dir", self.records_dir]), 0)
        self.assertRegex(out.getvalue(), r"waits +two-hours +165 min .*\(for pull-in, weigh\)")
        self.assertEqual(len(re.findall("min  ", out.getvalue())), 2)
        self.assertIn("About 3 h 08 min are left", out.getvalue())


if __name__ == "__main__":
    unittest.main()
