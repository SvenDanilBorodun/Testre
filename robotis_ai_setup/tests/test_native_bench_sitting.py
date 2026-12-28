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

from native_bench_hat import SHOULDER, loads_of, patient  # noqa: E402 - first: it puts the packages on the path

import p7_ota_power_cut as p7  # noqa: E402
import rg_h1_hold_home as rg  # noqa: E402
import shoulder_load  # noqa: E402
import sitting  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
from lib import announce, before, gravity, hat_arm, keyboard, record, records, trial, trips  # noqa: E402

PAGES = os.path.join(os.path.dirname(sitting.__file__), "sittings")
NOW = "2026-12-24T08:00:00Z"


class Parsed(Exception):
    pass


class SittingCase(unittest.TestCase):
    false_trips = touched = 0        # what the half hours of its table find
    cured = False                    # the build session has done something about the trip: the evaluation's bar holds over its cycles again

    def setUp(self):
        self.records_dir = tempfile.mkdtemp(prefix="bench_sitting_")
        self.addCleanup(shutil.rmtree, self.records_dir, True)
        images = {s.image for one in sitting.SITTINGS.values() for s in one.steps} - {None}
        self.rig = {"arm_serial": "V1-TEST", "board_port": "COM5", "servo_port": "COM6", "supply": "12 V 10 A", "pc_model": "a b", "os_build": "t",
                    "cpu": "t", "ram_gb": 8.0, "power": "mains", "gauge": "g", "leader_port": "COM7", "authority_key": "E:/provision.pem", "records_dir": self.records_dir,
                    "versions": {name: f"v-{name}" for name in images}, "hashes": {name: "ab" * 32 for name in images},
                    "commits": {name: "11" * 20 for name in images}, "grounds": {name: "cd" * 32 for name in images}}
        self.said, self.asked, self.started = [], [], []

    def write(self, gate, summary, parameters=None, verdict="pass", arm="V1-TEST", image=None, sha="ab" * 32, commit=None, started_at=NOW):
        args = argparse.Namespace(arm_serial=arm, supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains", notes="",
                                  records_dir=self.records_dir)
        firmware = None if image is None else {"variant": "bench", "build_number": 1, "sha256": sha}
        return record.write_record(gate, sitting.__file__, started_at=started_at, rig=record.rig(args), firmware=firmware,
                                   parameters=dict(parameters or {}, **({} if image is None else {"image": image, "git_sha": commit or min(self.rig["commits"].values()), "trial": (parameters or {}).get("trial")})),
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
                self.write(gate, {"arm_g": 940.0} if gate == "C0" else {"stopped_by": None})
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
            pose, grams = value("--pose", "home"), float(value("--payload-g", 0))
            self.write("RG-H1", {"whole": loads_of(rg.HOLD_POSES[pose], self.really.get((pose, grams), grams))},
                       {"part": value("--part", "both"), "hold_s": float(value("--hold-s", 7200)), "payload_g": grams,
                        "pose": {"name": pose, "arm_rad": list(rg.HOLD_POSES[pose])}})
        elif name == "shoulder_load.py":
            self.write("SHOULDER", SHOULDER)
        elif name == "b2_power.py":
            self.write("B2b" if value("--profile") == "stress" else "B2c", {}, {"joint": int(value("--joint", 3))})
        elif name == "pf1_pinch_force.py":
            self.write("PF-1", {"point": "claw", "fit": {"at_max_torque_limit_n": 80}}, verdict="no_bar")
        elif name == "leader_limp_check.py":
            self.write("LEADER-LIMP", {"servos": {str(k): {} for k in range(11, 17)}}, arm="V1L-TEST")
        elif name == "x2_inner_loop.py":
            self.write("X2", {"loops": {j: {"loop": {}, "validation_rms_ticks": 1.0} for j in "123456"}}, {"trial": value("--trial")}, image=self.rig["versions"][image])
        elif name == "b6_collision.py" and argv[1] == "soak":
            about = sitting.b6.parameters(sitting.b6.parse_args([*argv[1:], "--arm-serial", "V1-TEST"]))
            self.write(gates[0], {"false_trips": self.false_trips, "touched_trips": self.touched, "failures": ["a false trip"] * self.false_trips, "kept_every": 2}, about,
                       "fail" if self.false_trips else "no_bar" if self.touched else "pass", image=self.rig["versions"][image])
            for what in ["nothing"] * self.false_trips + ["something, as he said"] * self.touched:
                self.write("TRIP", {"joints": [2], "residuals": [0, 330, 0, 0, 0], "theta": [300.0] * 5, "touched": what},
                           {"in": gates[0], "run": "soak", "case": None, "grams": 0.0, "stop_numbers": about["stop_numbers"], "true_of": about["true_of"]})
        elif name == "b6_collision.py":
            about = sitting.b6.parameters(sitting.b6.parse_args([*argv[1:], "--arm-serial", "V1-TEST"]))
            self.write(gates[0] if gates else "B6", self.of_cases(left), about, "no_bar" if self.held_up else "pass", image=self.rig["versions"][image])
        elif name == "b6_fit.py":
            with mock.patch.object(sitting.b6_fit, "rows_of", lambda _doc, _prefix: []):               # what it takes in is its own to say
                free, pressed, _missing = sitting.b6_fit.collected(self.docs(), "V1-TEST")
            others = [d["record_id"] for serial in sitting.b6_fit.other_arms(self.docs(), "V1-TEST") for d in sitting.b6_fit.of_run(self.docs(), serial, "maps")]
            took = [d for d in self.docs() if d["record_id"] in free and d["summary"].get("false_trips")]
            fails = [f"{d['record_id']}: it would trip with nothing touched" for d in took if not self.cured]              # as the real one does
            self.write("B6", {"joints": {}, "not_taken_over": None, "failures": fails}, {"run": "fit", "other_maps": others, "records": [*free, *others], "contact_records": list(pressed)},
                       "fail" if fails else "pass")
        elif name in ("pull_in_check.py", "s13c_echo_latency.py", "b3_port_open_reset.py", "b1_bus_timing.py"):
            self.write({"p": "PULL-IN", "s": "S13c", "b3": "B3", "b1": "B1"}[name[:2] if name[0] == "b" else name[0]], {},
                       image=None if name[0] == "p" else self.rig["versions"]["diag"])
        else:
            gate = {"hil_checklist.py": "HIL", "b4_link_loss.py": "B4", "b5_stall_smoothness.py": "B5", "b10_seam.py": "B10"}.get(name) or \
                importlib.import_module(name[:-3]).GATE
            called = p7.IMAGE if name.startswith("p7_") else self.rig["versions"][image]
            names = list(importlib.import_module(name[:-3]).CASES) if left in (["all"], ["both"]) else left
            self.write(
                gate, self.of_cases(names),
                {"trial": value("--trial"), "acceleration": 50, "tracker": False, "relay_tick": value("--relay-tick"), "update_ground": self.rig["grounds"].get(image)},
                "no_bar" if self.held_up else "pass", image=called)
        return 0

    def of_cases(self, names):
        held_up = names[-1:] if self.held_up else []
        return {"cases": {c: {"failures": []} for c in names}, "not_run": {c: "NOT MEASURED (3 of 3 tries): it stood still" for c in held_up}, "not_measured": held_up}

    maximum = 254
    held_up = False                      # the last case of every program that has some is not measured
    really = {}                          # {(pose, grams asked for): what hung there}

    def ack(self):
        """What the board on the table says of itself."""
        version = self.rig["versions"].get(self.board)
        return None if version is None else {"fw_version": version, "git_sha": bytes.fromhex(self.rig["commits"][self.board])}

    def play(self, number, answers=None, start=None, board=None):
        """The runner over ``works`` with a person who types what he is asked for: its exit code."""
        answers = dict(answers or {})
        self.board = board or "diag"

        def types(prompt):
            for words, said in (("go starts it", "go"), ("next goes on", "next"), ("new from the shop", "n"), ("Has the 12 V stayed on", "n")):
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

    def test_nobody_reaches_into_a_moving_arm(self):
        """The plug at once, and the arm falls; a hand under it only when it stands still. The other way round a frightened man read it as „first a
        hand under the forearm"."""
        for number in (2, 3, 4, 5):
            text = sitting.page(number)
            (pull,) = [line for line in text.splitlines() if line.startswith("- Pull the 12 V plug")]
            places = [pull.index(words) for words in ("at once and let the arm fall", "There is a cushion", "Only when the arm stands still", "a hand under the forearm", "then the plug")]
            self.assertEqual(places, sorted(places), pull)
            self.assertNotIn("First a hand", text)

    def test_no_sitting_is_longer_than_three_hours_and_a_bit(self):
        for number, one in sitting.SITTINGS.items():
            steps = [s for s in one.steps if s.needed is not sitting.capped]
            k = next((k for k, s in enumerate(steps) if s.name == "evaluate"), len(steps) - 1) + 1       # the seventh is two evenings: the build session comes between
            for part in (steps[:k], steps[k:]):
                self.assertLessEqual(sitting.with_reserve(part), 215, number)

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
        """Those of the updates in steps of their own, with the options they want."""
        from hil_checklist import ITEMS  # noqa: PLC0415
        parts = sitting.LIMP_ITEMS + sitting.FIRST_ITEMS + sitting.OTHER_ITEMS + sitting.UPDATE_ITEMS
        self.assertEqual((sorted(parts), len(parts)), (sorted(ITEMS), len(set(parts))))
        commands = [" ".join(s.command(sitting.BY_HAND, s.left([], sitting.BY_HAND))) for s in sitting.BESIDE_THE_LIMP_ARM]
        self.assertEqual([i for i in sitting.UPDATE_ITEMS if not any(i in c for c in commands)], [], "an item nobody comes to is an item nobody does")
        self.assertEqual(sitting.SITTINGS[1].steps[len(sitting.SITTINGS[1].steps) - len(commands):], sitting.BESIDE_THE_LIMP_ARM)

    def test_each_image_named_is_built_and_every_gate_of_a_value_is_in_a_sitting(self):
        import proposed_values  # noqa: PLC0415
        import unmeasured  # noqa: PLC0415
        text = "".join(sitting.page(n) for n in sitting.SITTINGS)
        programs = {"VR": "vr_checks", "PULL-IN": "pull_in_check", "RG-H1": "rg_h1", "B2": "b2_power", "PF-1": "pf1", "S13c": "s13c", "HIL": "hil_checklist",
                    "C0": "vr_checks", "P7": "p7_", "B9": "b9_", "B10": "b10_", "B1": "b1_", "B4": "b4_", "B6": "b6_fit", "X11": "b6_collision", "X": "x"}
        for entry in unmeasured.entries():
            for gate in proposed_values.RULES[entry["constant"]].gates:
                if gate == "S-CAM-9":
                    continue                  # the cameras' own bench (native/bench/CAMERAS.md)
                key = next(k for k in programs if gate == k or gate.startswith(k) and k in ("VR", "B2", "X"))
                word = f"x{gate[1:]}_" if key == "X" else programs[key]          # X11's legs are the app's own: the page says so
                self.assertIn(f"native/bench/{word}", text, (entry["constant"], gate))


with open(os.path.join(os.path.dirname(sitting.__file__), "README.md"), encoding="utf-8") as _fh:
    README = _fh.read()


class TwoEvenings(unittest.TestCase):
    def test_the_page_says_how_long_each_part_is(self):
        """What is done once and what comes again with another stop: he plans his evenings by these minutes."""
        steps = {step.name: step for step in sitting.SITTINGS[7].steps}
        maps, first, ships = (sum(step.minutes for name, step in steps.items() if of(name)) for of in (
            lambda n: n.startswith("load-maps"), lambda n: n in ("press", "touch", "lift", "half-hour"), lambda n: n == "lift" or n.endswith("-shipping")))
        for says in (sitting.SITTINGS[7].about, README):
            words = " ".join(says.split())
            self.assertIn(f"{maps} minutes", words)
            self.assertTrue(f"are {first} minutes and test one way" in words or f"steps 5 and 8, {first} and {ships} minutes" in words)
            self.assertIn(f"{ships} minutes", words)
        self.assertEqual({name: steps[name].image for name in ("load-maps-0.3", "press", "touch", "lift", "half-hour", "press-shipping", "half-hour-shipping")},
                         {**dict.fromkeys(("load-maps-0.3", "press", "touch", "lift", "half-hour"), "bench-50"), "press-shipping": "prod", "half-hour-shipping": "prod"},
                         "the bench image has the currents, the product's is what ships")


class NotMeasured(SittingCase):
    def test_it_never_counts_as_done(self):
        """Not in the record it stands in, and not when another case of the same step is green in a later try; only its own."""
        tried = []
        for name, step in sitting.every_step().items():
            program, *own = step.command(self.rig, step.left([], self.rig) or ["all"])
            with open(os.path.join(sitting.BENCH, program), encoding="utf-8") as fh:
                if "hat_arm.cases_run(" not in fh.read() or program == "x2_inner_loop.py" or name.startswith("trial-") or "soak" in own:      # X2 goes by its fits:
                    continue                                    # ``test_native_bench_loop.py``; a trial's cases are X1's; and the half hour has none
            tried.append(name)
            self.records_dir = self.rig["records_dir"] = tempfile.mkdtemp(prefix="bench_sitting_")
            self.addCleanup(shutil.rmtree, self.records_dir, True)
            self.runner_step, self.started, self.held_up = name, [], True
            every = step.left([], self.rig)
            with self.subTest(step=name):
                self.works(step.command(self.rig, every))
                left = step.left(self.docs(), self.rig)
                self.assertTrue(left, "one case was not measured")
                doc = self.docs()[-1]
                (case,), gate = doc["summary"]["not_measured"], doc["gate"]
                others = [c for c in doc["summary"]["cases"] if c != case]
                again = dict(parameters={k: v for k, v in doc["parameters"].items() if k not in ("image", "git_sha", "image_sha256")}, image=self.rig["versions"][step.image])
                if others:
                    self.write(gate, {"cases": {others[0]: {"failures": []}}, "not_run": {}}, **again)
                    self.assertTrue(step.left(self.docs(), self.rig), "another case was green later")
                for _ in range(2 if name == "warm-restart" else 1):                 # that one is done twice
                    self.write(gate, {"cases": {case: {"failures": []}}, "not_run": {}}, **again)
                self.assertEqual(step.left(self.docs(), self.rig), [], "now it was measured, too")
        self.assertGreater(len(tried), 15)


class Done(SittingCase):
    def test_a_leader_whose_check_he_ended_is_not_proven_limp(self):
        """Ctrl+C is no failure of the leader and no proof either: the step stays, and every step with the leader arm waits for it."""
        step = sitting.every_step()["limp"]
        behind = [name for name, other in sitting.every_step().items() if "limp" in other.holds_back]
        self.assertEqual(behind, ["evenness-timer", "evenness-state", "lag", "parity", "soak"])
        for servos in range(7):
            with self.subTest(servos_measured=servos):
                self.records_dir = self.rig["records_dir"] = tempfile.mkdtemp(prefix="bench_sitting_")
                self.addCleanup(shutil.rmtree, self.records_dir, True)
                self.write("LEADER-LIMP", {"servos": {str(sid): {"failures": []} for sid in range(11, 11 + servos)}, "complete": False, "ended_by": "Ctrl+C"},
                           verdict="no_bar", arm="V1L-TEST")
                self.assertEqual(step.left(self.docs(), self.rig), ["LEADER-LIMP"])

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
            parameters = {"B2b": {}, "B2c": {"joint": 3}, "RG-H1": {"part": "both", "hold_s": 7200.0, "payload_g": 0.0, "pose": {"name": "home", "arm_rad": list(rg.HOLD_POSES["home"])}}}.get(gate, {})
            version = None if image is None else self.rig["versions"][image]
            with self.subTest(step=name):
                self.assertTrue(self.left(name))
                for says in ({"ended_by": "Ctrl+C"}, {"not_run": {"with pyserial's defaults": "the program was ended"}}, {"interrupted": True}):
                    self.write(gate, says, parameters, "no_bar", image=version)
                    self.assertTrue(self.left(name), says)
                self.write(gate, {"whole": loads_of(rg.HOLD_POSES["home"])}, parameters, image=version)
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

    def heavier(self, times, k=0):
        self.write("SHOULDER", dict(SHOULDER, times_the_drawing=times), started_at=f"2026-12-24T09:00:{k:02d}Z")
        return self.docs()

    def test_an_arm_that_is_too_heavy_for_its_shoulder(self):
        """What its own shoulder says decides, step by step: first the far reach goes, then the motions. Nothing of it is asked of the scale."""
        self.write("C0", {"arm_g": 2900.0})
        docs, out = self.heavier(1.0), {}
        self.assertEqual([s.name for s in sitting.every_step().values() if s.needed(docs, self.rig) and not s.name.startswith("trial-85")], [])
        for k, times in enumerate((1.15, 1.3, 1.8, 2.5), 1):
            docs = self.heavier(times, k)
            out[times] = {s.name for s in sitting.every_step().values() if "the drawing's torque" in str(s.needed(docs, self.rig))}
            self.assertEqual(sitting.command_of(self.step("two-hours"), self.rig, self.left("two-hours"))[1:3] == ["--part", "hold"], times > 1.2, times)
        self.assertEqual(shoulder_load.newest(docs, "V1-TEST").line, shoulder_load.current_line(), "1.8 A comes before the load's line")
        self.assertEqual(out[1.15], {"far-50g"})
        self.assertEqual(out[1.3], {"far-0g", "far-20g", "far-50g", "lift"})
        self.assertTrue(out[1.3] < out[1.8] < out[2.5])
        self.assertTrue({"planner-50", "loops", "stops-254", "trial-85-run", "trial-p16-set"} <= out[1.8], out[1.8])
        docs = self.heavier(1.6, 5)
        self.assertEqual({s.name for s in sitting.every_step().values() if "the stop rule is at 43 %" in str(s.needed(docs, self.rig))}, {"stops-254", "stops-254t"})
        self.assertFalse(out[2.5] & {"home-0g", "checklist", "cycle-254t", "noise-50"}, "HOME and what swings about it stay")

    def test_without_the_shoulders_word_nothing_that_stretches_out_runs(self):
        """„s" at the step „shoulder" opened every one of them once: a guard that nobody asked is shut."""
        self.play(1)
        self.assertEqual(self.play(2, {"go starts it": lambda: "s" if self.runner_step == "shoulder" else "go"}), 1)
        self.started.clear()
        for number in (3, 4):
            self.play(number)
        ran = {a[0] for a in self.started}
        self.assertFalse(ran & {"x1_planner.py", "x2_inner_loop.py", "x4_jumps.py", "x5_stops.py", "x6_stall_at_speed.py", "x10_dead_zone.py", "vr11_joint4.py",
                                "b10_seam.py", "rg_h1_hold_home.py"}, ran)
        self.assertIn("hil_checklist.py", ran, "what swings about HOME does not wait")
        for step in sitting.SITTINGS[4].steps:
            if step.name.split("-")[0] in rg.HOLD_POSES:
                self.assertIn("shoulder", step.holds_back, step.name)

    def test_every_motion_that_asks_much_of_the_shoulder_asks_it_first(self):
        """By the torque of joint 2 along each step's own paths, and not by its name."""
        from lib import driver_ast  # noqa: PLC0415
        geometry, asks = driver_ast.load_geometry(), 0
        docs = self.heavier(4.0)
        for step in sitting.every_step().values():
            program = importlib.import_module(step.command(sitting.BY_HAND, step.left([], sitting.BY_HAND))[0][:-3])
            if not hasattr(program, "moves_of") or program is sitting.b6 and "maps" not in step.command(sitting.BY_HAND, []):
                continue                      # it stands at HOME, or follows the leader
            paths = [path for case in getattr(program, "CASES", None) or program.ITEMS for path in program.moves_of(case)[1]]
            most = max((abs(gravity.holding_torques(geometry, list(q)[:5])[0]) for path in paths for q, _t in path), default=0.0)
            if most > 0.5:
                asks += 1
                self.assertIsNotNone(step.needed(docs, self.rig), step.name)
                before_it, seen = list(step.holds_back), set()
                while before_it:
                    seen.add(before_it[-1].removesuffix("-2"))          # „shoulder-2" is the second arm's
                    before_it.extend(set(sitting.every_step()[before_it.pop()].holds_back) - seen)
                self.assertIn("shoulder", seen, step.name)
        self.assertGreaterEqual(asks, 14)

    def test_a_trial_step_only_for_a_capped_arm(self):
        for maximum, needed in ((254, False), (150, True)):
            with self.subTest(maximum=maximum):
                self.write("B9", {"servos": {str(k): {"maximum_acceleration": maximum} for k in range(1, 7)}}, {"servos": "arm"}, "no_bar",
                           started_at=f"2026-12-24T08:00:0{int(needed)}Z")
                self.assertEqual(self.step("trial-85-set").needed(self.docs(), self.rig) is None, needed)


class Runner(SittingCase):
    RIGHT_WEIGHTS = staticmethod(lambda: mock.patch.object(sitting.b6_fit, "not_taken_over", lambda _docs, _arm: None))
    KNOWS_THE_ARM = staticmethod(lambda named="B6-20270115-1": mock.patch.object(sitting.b6.spec, "COLLISION_FIT_RECORD", named))

    def fitted_from(self):
        """What the newest evaluation's block writes into ``COLLISION_FIT_RECORD``."""
        return ",".join(sitting.b6_fit.of_run(self.docs(), "V1-TEST", "fit")[-1]["parameters"]["records"])

    def new_images(self, commit):
        """The build session's: other firmware, on which the first sittings have been played again."""
        self.rig["commits"] = {name: commit * 20 for name in self.rig["commits"]}
        self.write("B4", {"cases": {}, "not_run": {}}, {}, image=self.rig["versions"]["prod"])

    def ran_of_the_stop(self):
        return [" ".join(a[1:4] if a[1] == "maps" else (a[1], a[3])) if a[0] == "b6_collision.py" else a[0] for a in self.started if a[0].startswith("b6")]

    def test_the_collision_stop_waits_three_times_for_the_build_session(self):
        """First the maps, which need nothing; the evaluation once the weights are the scale's; the stop itself once the images know the arm; and X11 once they
        have what ships. Neither the maps nor B6's presses are asked for again when images are built from them."""
        for number in range(1, 6):
            self.assertEqual(self.play(number), 0)
        self.started.clear()
        self.assertEqual(self.play(7), 1)
        self.assertEqual([a[1] for a in self.started if a[0] != "flash"], ["maps"] * 3)
        waiting = next(line for line in reversed(self.said) if " evaluate " in line)
        self.assertIn("waits", waiting)
        self.assertIn("first the build session corrects the masses by the scale", waiting)
        with self.RIGHT_WEIGHTS():
            self.started.clear()
            self.assertEqual(self.play(7), 1)
            self.assertEqual([a[0] for a in self.started], ["b6_fit.py"])
            self.assertIn("for the build session: it puts the numbers of the newest evaluation into the board's images", next(line for line in reversed(self.said) if " press " in line))
            self.new_images("22")
            with self.KNOWS_THE_ARM(self.fitted_from()):
                self.assertEqual(self.play(7), 1)
                self.assertIn("for checklist", next(line for line in reversed(self.said) if " press " in line), "nobody stands at an arm whose stops were tested on another image")
                self.assertEqual(self.left("evaluate-again"), ["the evaluation"], "the first one, which had no presses yet, is not the second")
                for number in range(1, 6):
                    self.play(number)
                self.started.clear()
                self.assertEqual(self.play(7), 1)
                self.assertEqual(self.ran_of_the_stop(), ["contact B6", "touch B6", "lift B6", "soak B6", "b6_fit.py"], "no maps again; and the evaluation once more, with both")
                self.assertIn("for the build session: it sets what ships", next(line for line in reversed(self.said) if " press-shipping " in line))
            self.new_images("33")
            with self.KNOWS_THE_ARM(self.fitted_from()), mock.patch.object(sitting.b6, "STOP_NUMBERS", "0thers"):         # the half hour in them makes them others
                for number in range(1, 6):
                    self.play(number)
                self.started.clear()
                self.assertEqual(self.play(7), 0, self.said[-3:])
                self.assertEqual(self.ran_of_the_stop(), ["lift B6", "contact X11", "soak X11"], "the half hour these come from is not run twice, nor the evaluation")
                self.assertIn("--program-scope", self.started[-1])
            with self.KNOWS_THE_ARM("B6-20270202-1"), mock.patch.object(sitting.b6, "STOP_NUMBERS", "an0ther"):
                self.assertEqual(self.left("half-hour-shipping"), ["X11"], "with other numbers it is another stop")

    @contextlib.contextmanager
    def built(self, commit, numbers):
        """The build session's images from the newest evaluation, the first sittings played again on them."""
        self.new_images(commit)
        with self.KNOWS_THE_ARM(self.fitted_from()), mock.patch.object(sitting.b6, "STOP_NUMBERS", numbers):
            for number in range(1, 6):
                self.play(number)
            yield

    def evening(self, ends=1, false_trips=0, touched=0):
        """Sitting 7 on another evening: what of the stop he ran."""
        self.false_trips, self.touched = false_trips, touched
        self.started.clear(), self.said.clear()
        self.assertEqual(self.play(7), ends, self.said[-3:])
        return self.ran_of_the_stop()

    def waits(self, name):
        return next(line for line in reversed(self.said) if f" {name} " in line)

    FIRST = ["contact B6", "touch B6", "lift B6", "soak B6"]

    def test_a_false_trip_is_not_run_away_from(self):
        """Another half hour, another image: with the same numbers it stays a false trip, and no evening is spent on it. The evaluation does not pass with its cycles
        in it until the build session has done something about them; then other numbers begin anew, also when they are reckoned from that very half hour."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                self.assertEqual(self.evening(false_trips=1), [*self.FIRST, "b6_fit.py"], "the evaluation once more, with its cycles")
                tripped = sitting.b6_fit.of_run(self.docs(), "V1-TEST", "soak")[-1]["record_id"]
                for commit in ("23", "24"):
                    self.assertEqual(self.evening(), ["b6_fit.py"], "not 36 minutes that could prove nothing")
                    self.assertIn("for the build session: a false trip with these numbers (TRIP-20261224-1), and no further half hour makes them right", self.waits("half-hour"))
                    self.new_images(commit)
                    for number in range(1, 6):
                        self.play(number)
                about = sitting.b6.parameters(sitting.b6.parse_args(["soak", "--arm-serial", "V1-TEST"]))
                self.write("B6", {"false_trips": 0, "touched_trips": 0, "kept_every": 2}, about, image=self.rig["versions"]["bench-50"])              # by hand, and quiet
                self.assertIn("a false trip with these numbers (TRIP-20261224-1)", self.left("half-hour")[0])
                self.cured = True
                self.assertEqual(self.evening(), ["b6_fit.py"])
            with self.built("33", "N2"):
                self.assertIn(tripped, sitting.b6.spec.COLLISION_FIT_RECORD)
                self.assertEqual(self.left("half-hour"), [], "the quiet one is among those these numbers come from")

    def test_a_quiet_half_hour_these_numbers_do_not_come_from(self):
        """Run by hand after the evaluation: it speaks for the numbers it ran with, and for the next ones only once they are reckoned from it."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                self.works(["b6_fit.py"])
                about = sitting.b6.parameters(sitting.b6.parse_args(["soak", "--arm-serial", "V1-TEST"]))
                self.write("B6", {"false_trips": 0, "touched_trips": 0, "kept_every": 2}, about, image=self.rig["versions"]["bench-50"])
                self.assertEqual(self.left("half-hour"), [])
            with self.built("33", "N2"):
                self.assertEqual(self.left("half-hour"), ["B6"])
            self.works(["b6_fit.py"])
            with self.built("44", "N3"):
                self.assertEqual(self.left("half-hour"), [])

    def test_he_closes_the_window_at_the_question(self):
        """The half hour leaves no record, and its trip is on the list all the same, that very evening: without his word it counts as nothing touching the arm."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                works = self.works

                def closed(argv):
                    if argv[1] != "soak":
                        return works(argv)
                    self.started.append(argv)
                    about = {"image": self.rig["versions"]["bench-50"], "git_sha": min(self.rig["commits"].values())}
                    args = argparse.Namespace(records_dir=self.records_dir)
                    facts = trips.facts(args, "B6", rig=next(d["rig"] for d in self.docs() if d["rig"]["arm_serial"] == "V1-TEST"), image=about, say=self.said.append, run="soak")
                    with mock.patch.object(trips, "numbers_of", lambda _spec: "N1"):
                        trips.Trip({"data": [0, 0, 0, 0], "joint_mask": 2}, facts).keeper.alive.close()          # and the process is gone
                    return 1
                with mock.patch.object(self, "works", closed):
                    self.assertEqual(self.evening(), self.FIRST)
                self.assertEqual([trips.false(t) for t in trips.of(self.docs())], [True])
                self.assertIn("a false trip with these numbers (TRIP-", self.waits("half-hour"))
                self.assertEqual(self.evening(), [])

    def test_the_numbers_named_after_a_false_trip_are_not_proven_by_it(self):
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                self.cured = True
                self.assertEqual(self.evening(false_trips=1), [*self.FIRST, "b6_fit.py"])
            with self.built("33", "N2"):
                self.assertEqual(self.evening(), ["lift B6", "soak B6", "b6_fit.py"], "X11 waits for the images of the newest evaluation")
            with self.built("44", "N3"):
                self.assertEqual(self.evening(ends=0), ["lift B6", "contact X11", "soak X11"])

    def test_a_false_trip_of_what_ships(self):
        """X11's. The evaluation takes it in, new numbers come out, and they are proven like the others."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                self.assertEqual(self.evening(), [*self.FIRST, "b6_fit.py"])
            with self.built("33", "N2"):
                self.assertEqual(self.evening(false_trips=1), ["lift B6", "contact X11", "soak X11", "b6_fit.py"])
                self.assertEqual(self.evening(), ["b6_fit.py"], "once, not by both of its steps")
                self.cured = True
                self.assertEqual(self.evening(), ["b6_fit.py"])
                self.assertEqual(self.evening(), [], "the build session's again")
            with self.built("44", "N3"):
                self.assertEqual(self.evening(ends=0), ["lift B6", "contact X11", "soak X11"])

    def test_something_touched_the_arm(self):
        """That half hour says nothing, so no evaluation takes it in, and none is asked for because of it."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                self.assertEqual(self.evening(touched=1), self.FIRST)
                self.assertEqual(self.evening(), ["soak B6", "b6_fit.py"])
                self.assertEqual(self.evening(), [])
                self.assertIn("it sets what ships", self.waits("press-shipping"))
            with self.built("33", "N2"):
                self.assertEqual(self.evening(touched=1), ["lift B6", "contact X11", "soak X11"])
                self.assertEqual(self.evening(ends=0), ["soak X11"])

    def test_the_second_arm_comes_in_between(self):
        """Its maps change the numbers. Nothing is pressed or lifted on images that will not ship: 56 minutes that would have to be done again."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                self.evening()
            with self.built("33", "N2"):
                self.write("B6", {"cases": {c: {"failures": []} for c in sitting.b6.CASES}, "not_run": {}}, {"run": "maps"}, arm="V1-0002")
                self.assertEqual(self.evening(), ["b6_fit.py"])
                self.assertEqual(self.evening(), [])
                self.assertIn("the numbers of the newest evaluation", self.waits("lift"))
                self.assertIn("it sets what ships", self.waits("press-shipping"))
            with self.built("44", "N3"):
                self.assertEqual(self.evening(ends=0), ["lift B6", "contact X11", "soak X11"])

    def test_new_numbers_after_everything(self):
        """Another weight, or the second arm: the evaluation once more, now with X11's half hour in it. That one ran with the numbers from before."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.evening()
            with self.built("22", "N1"):
                self.evening()
            with self.built("33", "N2"):
                self.evening(ends=0)
            self.works(["b6_fit.py"])
            with self.built("44", "N3"):
                self.assertIn("X11-", sitting.b6.spec.COLLISION_FIT_RECORD)
                self.assertEqual(self.evening(ends=0), ["lift B6", "contact X11", "soak X11"])

    def test_the_second_arm(self):
        """It is asked for what its maps rest on and nothing else; and then the first arm's evaluation is asked for once more."""
        for number in range(1, 6):
            self.play(number)
        with self.RIGHT_WEIGHTS():
            self.play(7)
            self.assertEqual(self.left("evaluate"), [])
            self.play(7)
            self.assertEqual([self.step(name).left(self.docs(), self.rig) for name in ("weigh-2", "load-maps-1.6-2")], [[], []], "the first arm's own: nothing of it is asked twice")
            first, self.started = dict(self.rig), []
            self.rig["arm_serial"] = "V1-0002"
            self.assertEqual({s.name for s in sitting.SITTINGS[8].steps if not s.left(self.docs(), self.rig)}, set())
            self.assertEqual(sitting.state_of(self.step("load-maps-0.3-2"), self.docs(), self.rig)[0], "waits")
            self.write("B6", {"cases": {c: {"failures": []} for c in sitting.b6.CASES}, "not_run": {}}, {"run": "maps"}, arm="V1-0002")
            self.rig = first
            self.assertEqual(self.left("evaluate"), ["the evaluation"], "it has not seen the second arm")
            self.play(7)
            self.assertEqual(self.left("evaluate"), [])
        steps = sitting.every_step()
        for step in sitting.SITTINGS[8].steps:
            left_out = {b for b in steps[step.name[:-2]].holds_back if f"{b}-2" not in step.holds_back}
            self.assertLessEqual(left_out, {"loose-3215-number"}, "a loose servo is not the arm's; every other step before it stays")

    def test_the_page_lets_him_choose_the_weight(self):
        page = sitting.page(7)
        for words in ("the heaviest object the arm lifts, 200 g now", "- 100 g: a push of 2.2 N", "- 200 g: a push of 3.2 N stops the arm at HOME, of 10.6 N at the most",
                      "- 300 g: a push of 4.2 N stops the arm at HOME, of 13.1 N at the most over the reach (15 is the bar); the servos hold it for good up to 44 cm",
                      "joint 2 protects itself after a while and gives way", "a bag of 200 g, by the kitchen scale"):
            self.assertIn(words, page)

    def test_nobody_believes_in_a_stop_that_is_not_there(self):
        """Every program that has the board move the arm says so in its announcement, and every page of such a sitting."""
        for number, one in sitting.SITTINGS.items():
            page = sitting.page(number)
            told = [s.name for s in one.steps if sitting.of_the_page(s.name).claw is not None and sitting.of_the_page(s.name).by == announce.BOARD]
            self.assertEqual(announce.COLLISION in page, bool(told), number)
            for name in told:
                with self.subTest(step=name):
                    about = sitting.of_the_page(name)
                    said = about.question()
                    if about.stop is None:
                        self.assertIn("NOTHING STOPS THE ARM WHEN IT MEETS SOMETHING, only you: the board's collision stop is not armed", said)
                    else:
                        self.assertIn(name.split("-shipping")[0], ("press", "touch", "lift", "half-hour"), "only these test the stop itself, on an image that knows the arm")
                        self.assertIn("The board's collision stop is armed: ", said)
                        self.assertEqual("looks away" in said, name.split("-shipping")[0] != "press", "and what it does not do")
                        self.assertIsNotNone(self.step(name).waits([], self.rig))

    def test_all_in_order_and_nothing_twice(self):
        for number in range(1, 7):
            self.complete(number)
        with self.RIGHT_WEIGHTS():
            self.assertEqual(self.play(7), 1, "no image knows the arm yet")
            with self.KNOWS_THE_ARM(self.fitted_from()):
                self.assertEqual(self.play(7), 1, "what ships is still to be set")
            with self.KNOWS_THE_ARM(self.fitted_from()):
                self.complete(7)
                ran = [a[0] for a in self.started]
                self.assertEqual(ran.count("rg_h1_hold_home.py"), 11, "the two hours are the hold at HOME without a payload too")
                self.assertEqual(ran.count("shoulder_load.py"), 1)
                self.started.clear()
                for number in sitting.SITTINGS:
                    self.assertEqual(self.play(number), 0)
                self.assertEqual(self.started, [], "everything is recorded")

    def complete(self, number):
        self.assertEqual(self.play(number), 0, self.said[-3:])
        self.assertIn("complete", self.said[-1])

    def test_a_capped_arm_gets_its_trial_and_loses_it_again(self):
        self.maximum = 150
        for number in (1, 2, 3):
            self.assertEqual(self.play(number), 0, self.said[-3:])
        kinds = [" ".join(a[1:3]) for a in self.started if a[0] == "trial_registers.py"]
        self.assertEqual([k.split(" --")[0] for k in kinds], ["set acc85", "restore", "set p16", "restore"])
        self.assertIsNone(trial.note(self.records_dir))

    def test_the_switch_moves_only_when_it_must_and_the_image_only_when_it_is_another(self):
        self.play(1)
        self.assertEqual(sum("slide switch SW1" in a for a in self.asked), 2, "to the set-up position, then to the board")
        self.assertEqual([a[1] for a in self.started if a[0] == "flash"], ["diag", "prod", "prod", "prod"],
                         "diag was on the board: its chip is read back once all the same, and after each step in which the board was sent an image")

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
        words = [keyboard.WORD.search(a).group(1) for a in self.asked if a.endswith("when that is so ")]
        self.assertEqual(words, ["off", "free", "scale", "usb", "arm", "set-up", "table", "12v", "jig", "table", "off", "3215", "12v", "off", "3250", "12v",
                                 "off", "arm", "esp32", "12v"])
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

    def test_a_trial_of_another_day_finds_nothing_plugged_in(self):
        """He ended the sitting with the trial open and pulled every plug, as he is told to. On the next day the old value cannot be put back
        before the cables and the 12 V are in again. When they stayed in, nobody touches them: the run made with the value counts only then."""
        self.play(1), self.play(2)
        for stayed, words in (("n", ["off", "usb", "arm", "set-up", "cushion", "empty", "clear", "12v"]), ("y", ["set-up", "cushion", "empty", "clear"])):
            with self.subTest(stayed=stayed):
                trial.write({"schema": trial.SCHEMA, "trial": "p16", "register": 21, "opened_at": NOW}, records_dir=self.records_dir)
                self.asked.clear(), self.started.clear()
                before_it = []

                def start(argv):
                    before_it.append(len(self.asked))
                    return self.works(argv)
                self.play(3, {"Has the 12 V stayed on": stayed, "go starts it": "q"}, start=start)
                self.assertEqual(self.started[0][:2], ["trial_registers.py", "restore"])
                asked = [keyboard.WORD.search(a).group(1) for a in self.asked[:before_it[0]] if a.endswith("when that is so ")]
                self.assertEqual(asked, words)
                self.assertEqual(sum("Has the 12 V stayed on" in a for a in self.asked), 1)
                if stayed == "y":
                    self.assertIn("within 5 minutes it falls limp by itself", next(a for a in self.asked if a.endswith("when that is so ")))

    def test_the_last_words_of_a_sitting_he_breaks_off(self):
        """Whether the arm may still stand, and what the servos carry; the note of an open trial stays."""
        self.play(1), self.play(2)
        for code, words, open_after in ((0, [], False), (130, ["it falls now: first a hand under its forearm"], False),
                                        (130, ["within 5 minutes it falls limp", "may still carry the trial value „p16“"], True)):
            with self.subTest(code=code, trial=open_after):
                runner = sitting.Runner(3, self.rig, ask=patient(), say=self.said.append)
                runner.have = dict(sitting.FREE_USB)
                if code:
                    runner.have.pop("power")
                if open_after:
                    trial.write({"schema": trial.SCHEMA, "trial": "p16", "register": 21, "opened_at": NOW}, records_dir=self.records_dir)
                out = io.StringIO()
                with contextlib.redirect_stdout(out), mock.patch.object(sitting, "Runner", lambda *_a: runner), mock.patch.object(sitting, "load_rig", lambda _p: self.rig), \
                        mock.patch.object(sitting, "with_images", dict), mock.patch.object(runner, "run", mock.Mock(side_effect=KeyboardInterrupt)):
                    self.assertEqual(sitting.main(["3"]), 1)
                for word in ["The sitting stops here", *words]:
                    self.assertIn(word, out.getvalue())
                self.assertEqual("forearm" in out.getvalue(), bool(words))
                self.assertEqual(trial.note(self.records_dir) is not None, open_after)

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


class Hands(SittingCase):
    """What his hands do before a step: one table (``lib/before.py``), printed and asked."""

    def words(self):
        return [keyboard.WORD.search(a).group(1) for a in self.asked if a.endswith("when that is so ")]

    def test_the_page_prints_what_the_runner_asks(self):
        """Word for word, step for step: the page's third column is what a person is asked who does the sitting in one go."""
        for number in (1, 2, 3, 4):
            self.asked.clear()
            self.play(number)
            page = sitting.page(number)
            printed = [re.findall(r"`([^`]+)`", row.split(" | ")[2]) for row in page.splitlines() if row.startswith("| ") and row.count(" | ") == 5 and "| Min |" not in row]
            self.assertEqual(len(printed), len(sitting.SITTINGS[number].steps))
            words, skipped = self.words(), 0
            if number == 3:              # the trials of a capped arm are not run here: the switch goes over and back for them
                printed = printed[:[s.name for s in sitting.SITTINGS[3].steps].index("trial-85-set")]
            if number == 4:              # „home-0g" is the two hours of sitting 2
                printed, skipped = printed[2:], words.index("50g")
            flat = [w for one in printed for w in one]
            self.assertEqual(words[skipped:skipped + len(flat)], flat, number)
            for word, does in sitting.hands_of(sitting.SITTINGS[number].steps):
                self.assertIn(f"- `{word}`: {does}", page)
                self.assertTrue(number == 3 or any(does in a and f"Type {word} and Enter" in a for a in self.asked), (number, word))

    def test_every_bag_goes_on_and_comes_off_by_its_word(self):
        self.play(1), self.play(2), self.play(3)
        self.asked.clear()
        self.assertEqual(self.play(4), 0, self.said[-2:])
        bags = [w for w in self.words() if w in ("empty", "20g", "50g", "100g")]
        self.assertEqual(bags, ["20g", "50g", "100g", "empty", "20g", "50g", "100g", "empty", "20g", "50g", "empty"], "„home-0g“ was the two hours")
        taped = [a for a in self.asked if "taped" in a or "every bag off" in a]
        self.assertTrue(all(a.startswith("Lies the arm limp? Then: ") for a in taped[1:]), "his hands go to the claw only beside a limp arm")

    def test_a_plug_is_moved_only_while_the_12_v_is_off(self):
        steps = list(sitting.every_step().values())
        for a in steps:
            for b in steps:
                have = {thing: state for thing, state in a.before.items()}
                power = have.get("power")
                for change in before.changes(have, b.before):
                    if change.thing in before.PLUGS:
                        self.assertEqual(power, "off", (a.name, b.name, change))
                    power = change.state if change.thing == "power" else power
                if b.before.get("power"):
                    self.assertEqual(power, b.before["power"], (a.name, b.name))

    def test_a_bag_that_was_not_taped_on_is_no_hold_with_a_bag(self):
        """The loads say it: 50 g asked for and none there, another bag than the one asked for, and the heaviest left on at the far reach."""
        self.play(1), self.play(2), self.play(3)
        for really, step, says in (({("home", 50.0): 0.0}, "home-50g", "they rose by 0: was that bag on the claw?"),
                                   ({("stretched", 50.0): 100.0}, "stretched-50g", "50 g make the loads"),
                                   ({("far", 0.0): 100.0}, "far-0g", "was a bag still on the claw?")):
            with self.subTest(step=step):
                self.really = really
                self.said.clear()
                pose = step.split("-")[0]
                self.play(4, {"go starts it": lambda pose=pose: "go" if self.runner_step.startswith(pose) else "s"})
                self.assertIn(says, " ".join(self.said))
                self.assertTrue(self.left(step), "it is asked for again")
                self.really = {}
                self.play(4, {"go starts it": lambda pose=pose: "go" if self.runner_step.startswith(pose) else "s"})
                self.assertEqual(self.left(step), [])

    def test_after_a_program_that_ended_badly_the_plugs_are_not_taken_for_granted(self):
        self.play(1)
        for code, again in ((1, ["off", "12v"]), (2, ["off", "usb", "arm", "set-up", "12v"]), (130, ["off", "usb", "arm", "set-up", "12v"])):
            with self.subTest(code=code):
                self.asked.clear()
                runner_words = []

                def start(argv, code=code):
                    runner_words.append(len(self.words()))
                    return code
                self.play(2, {"not hold back": ["r", "next"]}, start=start)
                self.assertEqual(self.words()[runner_words[0]:runner_words[1]], again)
                mine = [a for a in self.asked if a.endswith("when that is so ")][runner_words[0]:runner_words[1]]
                self.assertIn("it falls now: first a hand under its forearm. Then 12 V off", mine[0])
                self.assertNotIn("Lies the arm limp?", "".join(mine), "nobody asks that of an arm that may stand")

    def test_while_a_trial_is_open_nobody_asks_for_the_12_v_or_a_plug(self):
        """The value is gone with the 12 V. Whatever the trial's program ends with, its next try finds the servos as they were."""
        self.play(1), self.play(2)
        for code in (0, 1, 2, 130):
            with self.subTest(code=code):
                shutil.rmtree(os.path.join(self.records_dir, "_trial"), ignore_errors=True)
                self.asked.clear()
                marks = []

                def start(argv, code=code):
                    if argv[0] == "trial_registers.py" or "--trial" in argv:
                        marks.append((argv[0], len(self.asked)))
                    if "--trial" in argv and sum(name == "x2_inner_loop.py" for name, _n in marks) < 3:
                        return code
                    return self.works(argv)
                self.assertEqual(self.play(3, {"not hold back": ["r", "r"]}, start=start), 0, self.said[-3:])
                self.assertEqual([name for name, _n in marks], ["trial_registers.py", *["x2_inner_loop.py"] * 3, "trial_registers.py"])
                meanwhile = [a for a in self.asked[marks[0][1]:marks[-1][1]] if a.endswith("when that is so ")]
                words = [keyboard.WORD.search(a).group(1) for a in meanwhile]
                self.assertEqual(words, ["esp32", *["esp32"] * (2 if code > 1 else 0), "set-up"])
                waits = ["If the arm still stands: a hand under its forearm, and wait" in a for a in meanwhile]
                self.assertEqual(waits, [False, *[True] * (len(words) - 2), code != 0], "the board lets it go by itself")
                for name in os.listdir(self.records_dir):
                    if name.startswith(("X2", "X4", "X5", "X6", "X9")):
                        shutil.rmtree(os.path.join(self.records_dir, name))

    def test_what_stood_near_the_arm_is_taken_away_before_it_moves_freely(self):
        """The padded block of ``blocked-3`` stood in the way of the checklist: nobody had said „away"."""
        steps = sitting.every_step()
        moves = [s for s in steps.values() if s.before.get("bed") == "cushion"]
        self.assertGreater(len(moves), 40)
        self.assertEqual({s.name for s in moves if s.before["near"] != "nothing"}, {"blocked-2", "blocked-3", "pinch", "noise-50", "noise-254", "touch"})
        for a, b, words in (("blocked-3", "checklist", ["clear", "esp32"]), ("pinch", "noise-50", ["esp32", "clear", "ear"]), ("noise-254", "warm-restart", ["clear"]),
                            ("stretched-100g", "checklist-rest", ["empty", "esp32"])):
            self.assertEqual({c.word for c in before.changes(dict(steps[a].before), steps[b].before)}, set(words), (a, b))

    def test_an_arm_that_hangs_low_is_said_as_that(self):
        """Not „a stop does not stop: 12 V off", though the step is not complete and holds the rest back."""
        self.play(1), self.play(2)

        def start(argv):
            if argv[0] == "hil_checklist.py":
                self.write("HIL", {"cases": {c: {"failures": ["joint 3 hangs"]} for c in sitting.FIRST_ITEMS}, "not_run": {}, "hangs": {"3": 61}}, {}, "fail", image="v-prod")
                return 1
            return self.works(argv)
        self.play(3, start=start)
        said = " ".join(self.said).split("checklist is not complete")[1]
        self.assertIn("Only one thing failed, and it is not the board: the arm hangs low, joint 3 up to 61 ticks (5.4 degrees) below its goal. The tower protection counts on less; tell the "
                      "build session; no program beside the tower.", said)
        self.assertNotIn("a stop does not stop", said.split("NEXT")[0])

    ALARMS = ("let it fall", "plug at once", "a stop does not stop", "STOP RULE CROSSED", "a joint resists", "a reset: ", "12 V off")

    def last_words(self, name, start):
        """What stands above the question „next or r" after a step whose program did as ``start`` does."""
        step, runner = self.step(name), sitting.Runner(3, self.rig, ask=lambda _q: "", say=lambda _t: None)
        known = {d["record_id"] for d in self.docs()}
        start()
        return runner.what_now(step, self.docs(), known)

    def test_the_last_line_never_blames_an_arm_that_did_nothing_wrong(self):
        """He does what the last line says, and link-loss said „the 12 V plug at once, let it fall" whatever had happened: behind a busy computer, after a wrong
        port, after his own Ctrl+C. What a step's „If not" says is for while it runs."""
        from lib import hat_arm  # noqa: PLC0415
        gates = {"order": ("VR1", ("order",)), "windows": ("VR3", ("windows",)), "bus": ("B1", ("bus",)), "link-loss": ("B4", sitting.b4.CASES), "checklist": ("HIL", sitting.FIRST_ITEMS), "stress": ("B2b", ("stress",)), "two-hours": ("RG-H1", ("hold",)),
                 "home-0g": ("RG-H1", ("hold",)), "stretched-50g": ("RG-H1", ("hold",)), "limp": ("LEADER-LIMP", ("limp",)), "jumps-254": ("X4", ("far:3",)),
                 "stalls": ("B5", ("stream:0",))}
        for name, (gate, every) in gates.items():
            def record(verdict, summary, gate=gate):
                return lambda: self.write(gate, summary, verdict=verdict, image="v-prod")
            left = every[-1]
            # an older failure of the same step, and one of another: they are not this run's
            self.write(gate, {"cases": {left: {"failures": ["an old one"]}}, "not_run": {}, "failures": ["an old one"], "hangs": {"3": 61}}, verdict="fail", image="v-prod")
            quiet = {
                "it never began: the wrong port": (lambda: None, "It measured nothing: its last line, above, says why. Put right what that line names"),
                "this computer was too uneven": (record("no_bar", {"cases": {}, "not_run": {left: "NOT MEASURED (3 of 3 tries): it stood still"}, "not_measured": [left]}),
                                                 f"{left}: NOT MEASURED (3 of 3 tries): it stood still. So nothing is known, neither good nor bad. {hat_arm.QUIETER}"),
                "the cable was not pulled in time": (record("no_bar", {"cases": {}, "not_run": {left: "the cable was not pulled"}}), "Nothing failed. Why something is left"),
                "he pressed Ctrl+C": (record("no_bar", {"cases": {}, "not_run": {left: "the program was ended before it"}, "ended_by": "Ctrl+C"}), "You ended it."),
            }
            for why, (start, says) in quiet.items():
                with self.subTest(step=name, why=why):
                    said = self.last_words(name, start)
                    self.assertTrue(said.startswith(says), said)
                    self.assertEqual([a for a in self.ALARMS if a in said], [])

    def test_the_last_line_after_a_real_failure(self):
        """The program has ended and the arm runs no more: nobody lets it fall."""
        for name, gate in (("link-loss", "B4"), ("checklist", "HIL"), ("stress", "B2b"), ("two-hours", "RG-H1")):
            with self.subTest(step=name):
                said = self.last_words(name, lambda gate=gate: self.write(gate, {"cases": {}, "not_run": {"x": "the cable was not pulled"}, "failures": ["it broke"], "not_measured": ["y"]},
                                                                          verdict="fail", image="v-prod"))
                self.assertEqual(said, "What failed stands above. If the arm still stands: a hand under its forearm, then the 12 V off. Call the build session.")
        self.assertIn("No heavier weight today", self.last_words("far-20g", lambda: self.write("RG-H1", {"cases": {}, "not_run": {}}, verdict="fail")))

    def test_every_alarm_has_other_words_for_afterwards(self):
        for name, step in sitting.every_step().items():
            if any(a in step.otherwise for a in ("let it fall", "a stop does not stop", "STOP RULE CROSSED", "a joint resists", "a reset: ")):
                with self.subTest(step=name):
                    self.assertTrue(step.failed)
                    self.assertFalse(any(a in step.failed for a in ("let it fall", "at once")))

    def test_he_reads_when_the_arm_has_to_go_on(self):
        """After a pause of less than a second a right arm goes on. „It runs on: let it fall" would have him pull the plug on it."""
        self.assertIn("after a pause of less than a second it goes on", self.step("link-loss").see)
        stops = [case for case in sitting.b4.CASES if not case.endswith(("suspend-0.2", "suspend-0.5"))]
        self.assertEqual(len(stops), 21)
        self.assertEqual((round(100 * 0.8 ** len(stops)), round(1 / 0.9 ** len(stops))), (1, 9))
        for words in ("21 times", "one time in five gets through once in 100", "one time in ten about once in nine"):
            self.assertIn(words, sitting.page(3))
        for case in sitting.b4.CASES:
            told = sitting.b4.tells(case)
            self.assertEqual("it must go on" in told, case.endswith(("suspend-0.2", "suspend-0.5")), told)
            self.assertEqual("it must stop by itself" in told, not case.endswith(("suspend-0.2", "suspend-0.5", "setpoint")), told)


class TheBoardsUpdates(SittingCase):
    """The two steps at the end of sitting 1 (``BESIDE_THE_LIMP_ARM``) and sitting 6, each from its question to „recorded"."""

    def test_a_person_does_all_three_and_a_run_that_broke_off_goes_on(self):
        done = p7.CASES[:7]

        def start(argv):
            if argv[0] == "p7_ota_power_cut.py" and not any(a[0] == argv[0] for a in self.started):
                self.started.append(argv)
                self.write("P7", {"cases": {c: {"failures": []} for c in done}, "not_run": {}}, {"update_ground": "cd" * 32}, "no_bar", image=p7.IMAGE)
                return 2
            return self.works(argv)
        self.assertEqual(self.play(6), 1, "it waits for sitting 1")
        self.assertEqual(self.started, [])
        self.assertEqual(self.play(1, {"not hold back": "r"}, start=start), 0, self.said[-2:])
        self.assertEqual(self.play(6, {"not hold back": "r"}, start=start, board="prod"), 0, self.said[-2:])
        ran = [a for a in self.started if a[0] in ("p7_ota_power_cut.py", "hil_checklist.py")][1:]
        self.assertEqual([a[a.index("--items") + 1] for a in ran[:2]], ["dfu-signature,prov-nonces", "passthrough-idle"])
        self.assertTrue(ran[0][ran[0].index("--image") + 1].endswith(os.path.join("images", "prod", "edubotics_hat_a.bin")))
        self.assertEqual(ran[1][ran[1].index("--authority-key") + 1], "E:/provision.pem")
        self.assertEqual([a[a.index("--cases") + 1] if "--cases" in a else "all" for a in ran[2:]], ["all", ",".join(p7.CASES[7:])],
                         "broken off once, it goes on where it was")
        words = [keyboard.WORD.search(a).group(1) for a in self.asked if a.endswith("when that is so ")]
        self.assertEqual(words[-3:], ["off", "usb", "esp32"], "its program ended early: the plugs are asked for again, and never the 12 V")
        self.assertEqual([a[1] for a in self.started if a[0] == "flash"][-2:], ["p7", "p7"], "what a run left on the board is read back")

    def test_without_the_key_its_step_is_left_out_and_says_so(self):
        self.rig["authority_key"] = ""
        self.assertEqual(self.play(1), 0, self.said[-2:])
        self.assertFalse([a for a in self.started if "passthrough-idle" in " ".join(a)])
        self.assertIn("the provisioning key is not here", " ".join(self.said))
        self.assertEqual(self.play(6), 0, "and nothing waits for it")

    def test_its_records_make_no_other_image_older(self):
        """Nothing X1 measured on „bench-50" is to be done again after P7, whose image is called by one name whatever its version says."""
        x1 = sitting.x1
        self.cases("X1", x1.CASES, "bench-50")
        self.write("P7", {"cases": {c: {"failures": []} for c in p7.CASES}, "not_run": {}}, {"update_ground": "cd" * 32}, image=p7.IMAGE, sha="cd" * 32)
        self.assertEqual((self.left("planner-50"), self.left("power-cut")), ([], []))

    def test_its_page_asks_for_one_supply_and_says_what_is_so(self):
        """The board lives on whatever else feeds it, so the page may not leave a second cable in, and with the 12 V off no servo has any."""
        page = sitting.page(6)
        self.assertIn("and none in its servo socket", page)
        self.assertIn("The 12 V stays off today", page)
        for wrong in ("they have 12 V", "Both USB cables", "`12v`", "both plugs"):
            self.assertNotIn(wrong, page)
        self.assertIn("they have 12 V", sitting.page(1))

    def test_the_pages_name_what_is_printed_on_the_board(self):
        """Two sockets side by side, each with its word, and the word of the outer one stands between them: so its place is said as well."""
        for number in (1, 3, 6):
            with self.subTest(sitting=number):
                self.assertIn("(printed ESP32-USB: the outer one, farther from the yellow plug)", sitting.page(number))
        self.assertIn("If not: stop, and tell the build session what you read", sitting.page(1))
        self.assertIn("ESP32-USB", hat_arm.AT_THE_HAT)

    def test_the_power_cuts_are_due_again_when_the_update_changed_and_not_with_every_build(self):
        self.write("P7", {"cases": {c: {"failures": []} for c in p7.CASES}, "not_run": {}}, {"update_ground": "cd" * 32}, image=p7.IMAGE, sha="cd" * 32)
        self.rig["hashes"]["p7"], self.rig["commits"]["p7"] = "ef" * 32, "22" * 20
        self.assertEqual(self.left("power-cut"), [], "another build of it, the same update")
        self.rig["grounds"]["p7"] = "ef" * 32
        self.assertEqual(self.left("power-cut"), list(p7.CASES))
        for unknown in (None, ""):
            self.rig["grounds"]["p7"] = unknown
            self.write("P7", {"cases": {c: {"failures": []} for c in p7.CASES}, "not_run": {}}, {"update_ground": unknown}, image=p7.IMAGE)
            self.assertEqual(self.left("power-cut"), list(p7.CASES), "an image that does not say which update it has")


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
        rig, path = self.ask(["", "V1-0007", "COM5", "COM6", "12 V", "laptop", "26100", "i3", "x", "8,5", "yes", "mains", "", "", ""])
        self.assertEqual((rig["arm_serial"], rig["ram_gb"], rig["power"], rig["gauge"]), ("V1-0007", 8.5, "mains", ""))
        self.assertEqual(sitting.load_rig(path), rig)
        again, _path = self.ask([""] * 12)
        self.assertEqual(again, rig, "Enter keeps what is there")
        with self.assertRaisesRegex(SystemExit, "the same"):
            self.ask(["", "COM6"] + [""] * 10)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{")
        self.assertIsNone(sitting.load_rig(path))
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaisesRegex(SystemExit, "sitting.py rig"):
            sitting.main(["1", "--rig", path])

    def test_ctrl_c_changes_nothing_and_says_so(self):
        """„Ctrl+C: nothing was changed", says the question of ``changed``: a sentence, no traceback."""
        path = os.path.join(self.records_dir, "rig.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({k: self.rig[k] for k, _q in sitting.RIG_QUESTIONS}, fh)
        for what in ("rig", "changed", "1"):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), mock.patch.object(keyboard.KEYBOARD, "ask", mock.Mock(side_effect=KeyboardInterrupt)):
                self.assertEqual(sitting.main([what, "--rig", path, "--records-dir", self.records_dir]), 1)
            self.assertIn("The sitting stops here" if what == "1" else "nothing was changed", out.getvalue())
        self.assertEqual(sitting.load_rig(path)["arm_serial"], "V1-TEST")
        self.assertEqual(self.docs(), [])

    def test_the_list(self):
        path = os.path.join(self.records_dir, "rig.json")
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({k: self.rig[k] for k, _q in sitting.RIG_QUESTIONS}, fh)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sitting.main(["2", "--list", "--rig", path, "--records-dir", self.records_dir]), 0)
        self.assertRegex(out.getvalue(), r"waits +two-hours +165 min .*\(for shoulder\)")
        self.assertEqual(len(re.findall("min  ", out.getvalue())), 3)
        self.assertIn("About 3 h 13 min are left", out.getvalue())


if __name__ == "__main__":
    unittest.main()
