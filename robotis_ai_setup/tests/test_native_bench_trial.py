# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A trial value in the servos (``trial_registers.py``, ``lib/trial.py``): the old values are on the disk before the first write, one
command puts them back whatever happened, and no other program starts on an arm that still carries one. And the images on the
board (``flash_image.py``)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase, ImagePort, image, lying, v1  # noqa: E402

import b9_register_dump as b9  # noqa: E402
import flash_image  # noqa: E402
import trial_registers as tr  # noqa: E402
import x1_planner as x1  # noqa: E402
import x2_inner_loop as x2  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import bench_bus, driver_ast, record, records, trial  # noqa: E402


class Pulled(OSError):
    pass


class TrialCase(ArmCase):
    def setUp(self):
        self.clock = fs.SimClock()
        self.arm_bus = fs.v1_arm(state="provisioned", present=lying(), clock=self.clock)
        for servo in self.arm_bus.servos:
            for register, value in ((85, 150), (84, 80), (86, 1)):
                servo.reg[register] = value
        self.records_dir = self.tmp()
        self.args_of_it = types.SimpleNamespace(records_dir=self.records_dir, arm_serial="V1-TEST", trial=None, supply="t", pc_model="t", os_build="t",
                                                cpu="t", ram_gb=8, power="mains", image_sha256="")
        self.dumped()

    def dumped(self, **other):
        """The arm's register dump, as sitting 1 makes it."""
        servos = {str(sid): dict(b9.named(self.arm_bus.servo(sid).reg[:87]), **other) for sid in tr.IDS}
        return record.write_record("B9", b9.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(self.args_of_it), firmware=None,
                                   parameters={"servos": "arm"}, summary={"servos": servos}, proposed_bar={}, verdict="no_bar",
                                   records_dir=self.records_dir)

    def run_it(self, *words, power=True, ask=None, arm="V1-TEST"):
        """The program from its command line on the simulated arm: (its exit code, all it said)."""
        bus = bench_bus.open_bus("sim", fb=driver_ast.load_bus(self.clock.time_module()), serial_factory=self.arm_bus.serial_factory(), timeout_s=tr.TIMEOUT_S,
                                 eeprom_ids=tr.IDS)

        def answer(_prompt):
            if power:
                for servo in self.arm_bus.servos:
                    servo.power_on()
            return ""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = tr.main([*words, "--bench", "--port", "sim", "--arm-serial", arm, "--records-dir", self.records_dir],
                           open_bus=lambda: bus, ask=ask or answer)
        return code, out.getvalue()

    def reads(self, register):
        return [s.reg[register] for s in self.arm_bus.servos]

    def all_registers(self):
        return [{a: v for a, v in enumerate(s.reg[:87]) if a not in tr.LIVE} for s in self.arm_bus.servos]


class Trials(TrialCase):
    def test_there_and_back(self):
        """Both registers: one that the 12 V switch forgets, and one that it does not."""
        for name, register, value in (("p16", 21, 16), ("acc85", 85, 254)):
            with self.subTest(trial=name):
                before = self.all_registers()
                code, said = self.run_it("set", name)
                self.assertEqual((code, self.reads(register)), (0, [value] * 6), said)
                self.assertEqual(trial.note(self.records_dir)["old"]["1"][register], before[0][register])
                with self.assertRaisesRegex(SystemExit, "Put them back first"):
                    trial.check(None, self.records_dir)
                trial.check(name, self.records_dir)
                code, said = self.run_it("restore")
                self.assertEqual((code, trial.note(self.records_dir)), (0, None), said)
                self.assertEqual(self.all_registers(), before, "every register, not only this one")
                self.assertEqual([bytes(s.eeprom) for s in self.arm_bus.servos], [bytes(s.reg[:fs.EEPROM_END]) for s in self.arm_bus.servos])
                trial.check(None, self.records_dir)
                with self.assertRaisesRegex(SystemExit, "do not carry it"):
                    trial.check(name, self.records_dir)

    def test_the_old_values_are_on_the_disk_before_the_first_write(self):
        class Watch:
            seen = []

            def on_write(inner, _sim, servo, addr, _data):
                if addr != fs.REG_LOCK:
                    inner.seen.append((servo.id, trial.note(self.records_dir)["old"][str(servo.id)][21]))
                return False
        rule = Watch()
        with mock.patch.object(self.arm_bus, "rules", [*self.arm_bus.rules, _Rule(rule)]):
            self.run_it("set", "p16")
        self.assertEqual(rule.seen, [(sid, 32) for sid in tr.IDS])

    def test_a_cable_pulled_at_every_write(self):
        """However far it came, the trial is open and one command puts everything back."""
        before = self.all_registers()
        real = tr.write_one
        for after in range(6):
            with self.subTest(servos_written=after):
                done = []

                def cut(bus, sid, *more, **kw):
                    if len(done) == after:
                        raise Pulled("the device was removed")
                    done.append(sid)
                    return real(bus, sid, *more, **kw)
                with mock.patch.object(tr, "write_one", cut):
                    code, said = self.run_it("set", "p16")
                self.assertEqual(code, 2)
                self.assertIn("The trial is still open", said)
                self.assertEqual(self.reads(21), [16] * after + [32] * (6 - after))
                done.clear()
                with mock.patch.object(tr, "write_one", cut):                # and the way back is cut too
                    self.assertEqual(self.run_it("restore")[0], 2)
                self.assertIsNotNone(trial.note(self.records_dir))
                code, said = self.run_it("restore")
                self.assertEqual((code, self.all_registers()), (0, before), said)

    def test_ctrl_c_at_the_power_question(self):
        self.run_it("set", "p16")

        def stop(_prompt):
            raise KeyboardInterrupt
        code, said = self.run_it("restore", ask=stop)
        self.assertEqual(code, 130)
        self.assertIn("The trial „p16“ is still open", said)
        self.assertEqual(self.run_it("restore")[0], 0)

    def test_nobody_switched_the_power(self):
        self.run_it("set", "p16")
        code, said = self.run_it("restore", power=False)
        self.assertEqual(code, 2)
        self.assertEqual(said.count("did not lose their power"), 3)
        self.assertIsNotNone(trial.note(self.records_dir), "open until a power cycle has shown the old values")

    def test_a_value_that_does_not_last_keeps_it_open(self):
        self.run_it("set", "p16")

        def forgets(_prompt):
            for servo in self.arm_bus.servos:
                servo.power_on()
            self.arm_bus.servos[3].reg[21] = 16
            return ""
        code, said = self.run_it("restore", ask=forgets)
        self.assertEqual(code, 2)
        self.assertIn("servo 4 register 21: 16 instead of 32", said)
        self.assertIsNotNone(trial.note(self.records_dir))

    def test_another_arm_is_never_written(self):
        self.run_it("set", "p16")
        code, said = self.run_it("restore", arm="V1-OTHER")
        self.assertEqual((code, self.reads(21)), (2, [16] * 6), said)
        self.arm_bus.servos[2].reg[31] ^= 5                    # the same name, another arm's zero
        code, said = self.run_it("restore")
        self.assertEqual((code, self.reads(21)), (2, [16] * 6))
        self.assertIn("Is this another arm?", said)

    def test_an_arm_under_power_or_a_silent_servo(self):
        self.arm_bus.servos[1].reg[fs.REG_TORQUE_ENABLE] = 1
        code, said = self.run_it("set", "p16")
        self.assertEqual((code, trial.note(self.records_dir)), (2, None))
        self.assertIn("under power", said)
        self.arm_bus.servos[1].reg[fs.REG_TORQUE_ENABLE] = 0
        self.arm_bus.servos.pop()
        code, said = self.run_it("set", "p16")
        self.assertEqual((code, self.reads(21)), (2, [32] * 5))
        self.assertIn("servo 6 does not answer", said)

    def test_one_trial_at_a_time_and_none_to_put_back(self):
        self.run_it("set", "p16")
        with self.assertRaisesRegex(SystemExit, "Put them back first"):
            self.run_it("set", "acc85")
        self.assertEqual(self.run_it("restore")[0], 0)
        self.assertEqual(self.run_it("restore"), (0, "No trial is open: nothing to put back.\n"))

    def test_a_note_nobody_can_read_is_an_open_trial(self):
        path = trial.write({"schema": trial.SCHEMA, "trial": "p16", "register": 21, "value": 16, "opened_at": "x"}, records_dir=self.records_dir)
        for text in ("{", "[]", '{"schema": "another"}'):
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(text)
            with self.assertRaisesRegex(SystemExit, "may carry a trial value"):
                trial.check(None, self.records_dir)
            self.assertEqual(self.run_it("restore")[0], 2)

    def test_no_program_starts_on_an_arm_that_carries_one(self):
        """Every program of the bench asks ``bench_bus.require_bench`` first (``test_native_bench_fences.py``); here one of each kind."""
        self.run_it("set", "p16")
        words = ["--bench", "--port", "sim", "--arm-serial", "V1-TEST", "--records-dir", self.records_dir]
        for program, more in ((x1, []), (x2, []), (__import__("b2_power"), ["--profile", "stress"]), (__import__("rg_h1_hold_home"), []),
                              (__import__("hil_checklist"), []), (x1, ["--trial", "acc85"])):
            with self.subTest(program=program.__name__), self.assertRaises(SystemExit) as stopped, contextlib.redirect_stdout(io.StringIO()):
                program.main([*words, *more])
            self.assertIn("trial", str(stopped.exception).lower())

    def test_a_trials_value_never_becomes_the_old_one(self):
        """``set`` from another records folder while the trial of the first is open: 16 would be „the old value", and written for good."""
        self.run_it("set", "p16")
        first, self.records_dir = self.records_dir, self.tmp()
        for dumped in (False, True):
            if dumped:
                self.args_of_it.records_dir = self.records_dir
                self.dumped()                                               # even a dump taken with the trial value in the servos
            code, said = self.run_it("set", "p16")
            self.assertEqual((code, trial.note(self.records_dir)), (2, None))
            self.assertIn("read register 21 = 16 already", said)
        self.records_dir = first
        self.assertEqual(self.run_it("restore")[0], 0)
        self.assertEqual(self.reads(21), [32] * 6)

    def test_an_arm_that_is_not_what_its_dump_says(self):
        """Another arm under this one's name, a servo changed since, and an arm nobody has dumped: nothing is written."""
        self.arm_bus.servo(4).reg[21] = 30
        code, said = self.run_it("set", "p16")
        self.assertEqual((code, trial.note(self.records_dir), self.reads(21)), (2, None, [32, 32, 32, 30, 32, 32]))
        self.assertIn("servo 4 p_coefficient: 30, the dump has 32", said)
        self.arm_bus.servo(4).reg[21] = 32
        code, said = self.run_it("set", "p16", arm="V1-OTHER")
        self.assertEqual((code, trial.note(self.records_dir)), (2, None))
        self.assertIn("no register dump of V1-OTHER", said)
        self.assertEqual(self.reads(21), [32] * 6)

    def test_the_12_v_lost_during_the_restore_throws_no_run_away(self):
        """What was in the servos is on the disk before the first write; the second ``restore`` finds the old values and says nothing against
        the run. From the first ``restore`` on no run of the trial starts, and none that was begun later counts."""
        self.run_it("set", "p16")
        doc = {"parameters": {"trial": "p16"}, "started_at": trial.note(self.records_dir)["opened_at"]}
        real, done = tr.write_one, []

        def cut(bus, sid, *more, **kw):
            if len(done) == 3:
                for servo in self.arm_bus.servos:
                    servo.power_on()
                raise Pulled("the 12 V went")
            done.append(sid)
            return real(bus, sid, *more, **kw)
        with mock.patch.object(tr, "write_one", cut):
            self.assertEqual(self.run_it("restore")[0], 2)
        self.assertTrue(trial.counts(doc, self.records_dir), "while it is still open")
        with self.assertRaisesRegex(SystemExit, "being put back"):
            trial.check("p16", self.records_dir)
        with self.assertRaisesRegex(SystemExit, "being put back"):
            trial.check(None, self.records_dir)
        self.assertFalse(trial.counts(dict(doc, started_at="2099-01-01T00:00:00Z"), self.records_dir))
        code, said = self.run_it("restore")
        self.assertEqual((code, self.reads(21)), (0, [32] * 6), said)
        self.assertNotIn("counts for nothing", said)
        self.assertTrue(trial.counts(doc, self.records_dir))
        self.assertFalse(trial.counts(dict(doc, started_at="2099-01-01T00:00:00Z"), self.records_dir))

    def test_a_run_counts_only_when_the_value_was_there_all_the_time(self):
        """The 12 V off between ``set`` and the run takes P 16 away; nothing on the board can see it."""
        args = types.SimpleNamespace(records_dir=self.records_dir, arm_serial="V1-TEST", trial="p16", supply="t", pc_model="t", os_build="t", cpu="t",
                                     ram_gb=8, power="mains", image_sha256="")
        for cut in (False, True):
            with self.subTest(power_cut=cut):
                self.run_it("set", "p16")
                now = trial.note(self.records_dir)["opened_at"]
                folder = record.write_record("X2", x2.__file__, started_at=now, rig=record.rig(args), firmware=None, parameters={"trial": "p16"},
                                             summary={"run": cut}, proposed_bar={}, verdict="no_bar", records_dir=self.records_dir)
                self.assertIn(os.path.basename(folder), [d["record_id"] for d in records.load(self.records_dir)], "while the trial is open")
                if cut:
                    for servo in self.arm_bus.servos:
                        servo.power_on()
                code, said = self.run_it("restore")
                self.assertEqual(code, 0, said)
                self.assertEqual("counts for nothing" in said, cut)
                # the clock's second is the note's resolution: both trials may have begun in the same one
                newest = [n for n in trial.closed(self.records_dir) if set(n["found_at_restore"].values()) == ({32} if cut else {16})]
                self.assertTrue(newest)
                for name in os.listdir(trial.folder(self.records_dir)):
                    os.remove(os.path.join(trial.folder(self.records_dir), name))
                trial.write(newest[-1], "p16-only.json", self.records_dir)
                self.assertEqual(os.path.basename(folder) in [d["record_id"] for d in records.load(self.records_dir)], not cut)


class _Rule:
    """A bus rule that only watches writes."""

    def __init__(self, watch):
        self.watch = watch

    def __getattr__(self, name):
        if name == "on_write":
            return self.watch.on_write
        return lambda *_a, **_k: None


class Images(ArmCase):
    """``flash_image.py`` with esptool replaced by a function: it flashes only what is whole, only onto a limp arm, and believes
    only what the board says afterwards."""

    def setUp(self):
        self.images = self.tmp()
        for name, version in (("bench-254", image(254)), ("prod", "b1-prod")):
            folder = os.path.join(self.images, name)
            os.makedirs(os.path.join(folder, "bootloader"))
            files = {"bootloader/bootloader.bin": b"b" + name.encode(), "partition_table.bin": b"p", "app.bin": b"a" + name.encode()}
            for path, data in files.items():
                with open(os.path.join(folder, *path.split("/")), "wb") as fh:
                    fh.write(data)
            with open(os.path.join(folder, "flash_args"), "w", encoding="utf-8") as fh:
                fh.write("--flash_mode dio\n0x1000 bootloader/bootloader.bin\n0x8000 partition_table.bin\n0x20000 app.bin\n")
            sums = [hashlib.sha256(files[k]).hexdigest() for k in ("app.bin", "bootloader/bootloader.bin", "partition_table.bin")]
            with open(os.path.join(folder, "BUILD-MANIFEST.json"), "w", encoding="utf-8") as fh:
                json.dump(dict(zip(flash_image.HASHES, sums), fw_version=version, commit="ab" * 20), fh)
        self.sb = self.bench_board(v1(present=lying()), 254)
        self.runs, self.commit, self.on_chip, self.ran = "b1-prod", "ab" * 20, None, []

    def flash(self, name, becomes=None, code=0, **kw):
        """esptool: ``verify-flash`` finds the files that were written last, or not; the chip then names ``becomes``."""
        def runner(command, cwd, timeout):
            self.ran.append((command, cwd))
            if "verify-flash" in command:
                return types.SimpleNamespace(returncode=0 if self.on_chip == cwd else 2)
            self.on_chip, self.commit = cwd, "ab" * 20
            self.runs = becomes if becomes is not None else self.runs
            return types.SimpleNamespace(returncode=code)
        self.said = []
        return flash_image.flash(name, "COM5", images=self.images, opener=lambda: ImagePort(self.sb, self.runs), runner=runner,
                                 say=self.said.append, **kw)

    def test_it_flashes_and_asks_the_board(self):
        with mock.patch.object(flash_image, "asked", side_effect=self.asked):
            self.assertEqual(self.flash("bench-254", image(254)), image(254))
            (command, cwd), = self.ran
            self.assertEqual((command[-2:], cwd), (["write-flash", "@flash_args"], os.path.join(self.images, "bench-254")))
            self.flash("bench-254", image(254))
            self.assertEqual([c[-2] for c, _cwd in self.ran], ["write-flash", "verify-flash"], "it is there already: read back, not written")
            self.assertIn("every byte of it", self.said[-1])
            with self.assertRaisesRegex(flash_image.Stop, "runs b1-bench-254, not b1-prod"):
                self.flash("prod", image(254))
            with self.assertRaisesRegex(flash_image.Stop, "esptool failed"):
                self.flash("prod", code=1)

    def test_a_rebuilt_image_is_written_though_its_version_is_the_same(self):
        """The version of a repaired image is b1 again. The board names the commit it was built from; and where that is the same too (built
        twice from changed files), only its chip says what is on it."""
        with mock.patch.object(flash_image, "asked", side_effect=self.asked):
            self.runs, self.commit = image(254), "cd" * 20
            self.flash("bench-254", image(254))
            self.assertEqual([c[-2] for c, _cwd in self.ran], ["write-flash"], "another commit")
            self.ran.clear()
            self.on_chip = "what a build of an hour ago wrote"
            self.flash("bench-254", image(254))
            self.assertEqual([c[-2] for c, _cwd in self.ran], ["verify-flash", "write-flash"], "the same commit, other bytes")
            self.ran.clear()

            def keeps_the_old(command, cwd, timeout):
                return types.SimpleNamespace(returncode=0)
            self.commit = "cd" * 20
            with self.assertRaisesRegex(flash_image.Stop, "a build of cdcdcdcdcdcd, not of abababababab"):
                flash_image.flash("bench-254", "COM5", images=self.images, opener=None, runner=keeps_the_old, say=self.said.append)

    torque, silent = 0, False

    def asked(self, _opener, _within=0):
        return None if self.silent else {"fw_version": self.runs, "torque_mask": self.torque, "git_sha": bytes.fromhex(self.commit)}

    def test_never_beside_an_arm_under_power_nor_a_damaged_image(self):
        with mock.patch.object(flash_image, "asked", side_effect=self.asked):
            self.torque = 0x3F
            with self.assertRaisesRegex(flash_image.Stop, "under power"):
                self.flash("bench-254", image(254))
            self.torque, self.silent = 0, True
            with self.assertRaisesRegex(flash_image.Stop, "does not answer afterwards"):
                self.flash("bench-254", image(254))
            self.ran.clear()
            with open(os.path.join(self.images, "bench-254", "app.bin"), "ab") as fh:
                fh.write(b"x")
            with self.assertRaisesRegex(flash_image.Stop, "damaged .app_sha256"):
                self.flash("bench-254")
            with self.assertRaisesRegex(flash_image.Stop, "There: bench-254, prod"):
                self.flash("bench-0")
            self.assertEqual(self.ran, [])

    def test_the_real_question_to_a_board(self):
        """``asked`` over a port of the soft board, which stays limp and is let go again."""
        from native_bench_hat import SimClock  # noqa: PLC0415
        from lib import hat_arm  # noqa: PLC0415
        real = hat_arm.HatArm
        with mock.patch.object(hat_arm, "HatArm", lambda opener, **kw: real(opener, clock=SimClock(self.sb), **kw)):
            ack = flash_image.asked(lambda: ImagePort(self.sb, "b1-prod"))
            self.assertEqual((ack["fw_version"], ack["torque_mask"]), ("b1-prod", 0))

            def nothing():
                raise OSError("no such port")
            self.assertIsNone(flash_image.asked(nothing, 0.1))

    def test_images_sh_names_what_the_sittings_need(self):
        import sitting  # noqa: PLC0415
        with open(os.path.join(os.path.dirname(flash_image.__file__), "images.sh"), encoding="utf-8") as fh:
            text = fh.read()
        built = set(text.split("names=(")[2].split(")")[0].split())
        needed = {s.image for one in sitting.SITTINGS.values() for s in one.steps} - {None}
        self.assertEqual(built, needed)
        bad = subprocess.run(["bash", os.path.join(os.path.dirname(flash_image.__file__), "images.sh"), "bench"], capture_output=True, text=True,
                             timeout=30, check=False)
        self.assertEqual(bad.returncode, 64, bad.stderr)


if __name__ == "__main__":
    unittest.main()
