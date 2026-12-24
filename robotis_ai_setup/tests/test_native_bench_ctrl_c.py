# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Ctrl+C, the key, at the first question and in the middle of EVERY program of the bench (spec B, B17): each as a process of its own behind a
real terminal (``native_bench_child.py``). It ends in words and not in a traceback, the words say whether something is still under power, and
that is held against the servos, not against the program. A program that is not in the table fails the module."""

from __future__ import annotations

import concurrent.futures
import contextlib
import glob
import gzip
import hashlib
import io
import json
import os
import re
import select
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from typing import NamedTuple
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import native_bench_arms  # noqa: E402 - first: it puts the packages on the path
from native_bench_pair import SimPair, pair, resting  # noqa: E402
from native_bench_play import Table, its_arm  # noqa: E402
from test_native_bench_keyboard import ENERGISE, WAIT_S, pty  # noqa: E402

import b9_register_dump as b9  # noqa: E402
import flash_image  # noqa: E402
import sitting  # noqa: E402
from lib import bench_arm, bench_bus, hat_arm, keyboard, record, trial  # noqa: E402

BENCH = sitting.BENCH
RIG = ["--arm-serial", "V1-TEST"]
USB = ["--bench", "--port", "sim", *RIG]
TERMINAL = "import fcntl, os, sys, termios; fcntl.ioctl(0, termios.TIOCSCTTY, 0); os.execv(sys.executable, sys.argv[1:])"
WORD = re.compile(r"Type (\S+) and Enter")


class Row(NamedTuple):
    """How a program is started, and where its middle is."""
    image: str                       # as ``native_bench_child.py`` takes it
    own: list                        # its arguments
    middle: str                      # ``MIDDLE``
    answers: tuple = ()              # what he types at its questions on the way to the middle, in their order
    asks: bool = True                # whether it asks anything before that
    power: bool = False              # whether a servo has torque there
    trial: bool = False              # whether a register trial is open before it starts


def energises(program):
    """The table of ``test_native_bench_keyboard.py``, with its words: the ones of its questions, then the one that starts it."""
    image, own, before = (*ENERGISE[program], [])[:3]
    middle = "power" if image == "pair" else "moves"
    return Row(image, [*([] if image == "pair" else ["--port", "sim"]), "--bench", *RIG, *own], middle, tuple(said for _words, said in before), power=True)


# Every program of the bench; one that has two ways to end has two rows. The word of a question („Type x and Enter") he reads there.
ROWS = {
    **{program: [energises(program)] for program in ENERGISE},
    "x2_inner_loop.py": [energises("x2_inner_loop.py"), Row("bench-254", ["--trial", "p16", *USB], "moves", power=True, trial=True)],
    "b7_goal_write_autotorque.py": [Row("usb", USB, "answered:40")],
    "leader_limp_check.py": [Row("leader", ["--bench", "--port", "sim", "--arm-serial", "V1L-TEST", "--seconds", "0.5"], "power", ("", ""), power=True)],
    "vr_checks.py": [Row("usb", [*USB, "--gate", "VR16"], "answered:3"), Row("usb", [*USB, "--gate", "VR1", "--gate", "VR3"], "reads:200", asks=False),
                     Row("none", ["--manual", "C0", *RIG], "opens:1", ("940", ""))],
    "b9_register_dump.py": [Row("usb", [*USB, "--servos", "arm"], "reads:20", asks=False)],
    "spare_number.py": [Row("usb", USB, "reads:60", asks=False)],
    "trial_registers.py": [Row("usb", ["set", "p16", *USB], "reads:60", asks=False), Row("usb", ["restore", *USB], "reads:2", asks=False, trial=True),
                           Row("usb", ["restore", *USB], "reads:60", asks=False, trial=True), Row("usb", ["restore", *USB], "answered:4", ("",), trial=True)],
    "s13c_echo_latency.py": [Row("diag", ["--port", "sim", *RIG, "--count", "300"], "reads:60", asks=False)],
    "b1_bus_timing.py": [Row("diag", ["--port", "sim", *RIG, "--cycles", "20"], "answered:6", ("",))],
    "b3_port_open_reset.py": [Row("diag", ["--port", "sim", *RIG, "--cycles", "4"], "reads:6", asks=False)],
    "flash_image.py": [Row("diag", ["prod", "--port", "sim"], "", asks=False)],
    "sitting.py": [Row("none", ["1"], "opens:2", ("s",))],
    "decisions.py": [Row("none", RIG, "opens:1", asks=False)],
    "proposed_values.py": [Row("none", RIG, "opens:1", asks=False)],
    "teleop_lag.py": [Row("none", ["run1", *RIG], "opens:1", asks=False)],
    "x7/x7_analyze.py": [Row("none", ["run1", "--calibration", "arm_check", *RIG], "opens:1", asks=False)],
}
# Not started here, and why.
ELSEWHERE = {
    "x7/x7_record.py": "runs in the product's container, and Ctrl+C is how it ends (lib/ros_capture.py)",
    "omx/record_teleop_pair.py": "runs in the product's container, and Ctrl+C is how it ends (lib/ros_capture.py)",
    "unmeasured.py": "prints one short file; the release asks it, without the bench's library",
    "x7/make_x7_fixture.py": "makes a test's fixture from the research's simulation, nothing of the bench",
}


# esptool as far as Ctrl+C goes: it writes until somebody presses it.
ESPTOOL = """import sys, time
if "write-flash" in sys.argv:
    print("<<MIDDLE>>", file=sys.stderr, flush=True)
    try:
        time.sleep(60)
    except KeyboardInterrupt:
        print("<<CTRL-C THERE>>", file=sys.stderr, flush=True)
        sys.exit(2)
"""


def make_images(folder):
    """One whole image, „prod", and an esptool beside it."""
    files = {"bootloader.bin": b"b", "partition_table.bin": b"p", "app.bin": b"a"}
    os.makedirs(os.path.join(folder, "prod"))
    os.makedirs(os.path.join(folder, "esptool"))
    for name, data in files.items():
        with open(os.path.join(folder, "prod", name), "wb") as fh:
            fh.write(data)
    with open(os.path.join(folder, "prod", "flash_args"), "w", encoding="utf-8") as fh:
        fh.write("--flash_mode dio\n0x1000 bootloader.bin\n0x8000 partition_table.bin\n0x20000 app.bin\n")
    sums = [hashlib.sha256(files[name]).hexdigest() for name in ("app.bin", "bootloader.bin", "partition_table.bin")]
    with open(os.path.join(folder, "prod", "BUILD-MANIFEST.json"), "w", encoding="utf-8") as fh:
        json.dump(dict(zip(flash_image.HASHES, sums), fw_version="b1-prod", commit="ab" * 20), fh)
    with open(os.path.join(folder, "esptool", "esptool.py"), "w", encoding="utf-8") as fh:
        fh.write(ESPTOOL)


@unittest.skipIf(pty is None, "no pseudo-terminal on this system")
class EveryProgram(unittest.TestCase):
    def test_the_table_is_every_program(self):
        found = set()
        for path in glob.glob(os.path.join(BENCH, "**", "*.py"), recursive=True):
            with open(path, encoding="utf-8") as fh:
                if '__name__ == "__main__"' in fh.read():
                    found.add(os.path.relpath(path, BENCH).replace(os.sep, "/"))
        self.assertEqual(found, set(ROWS) | set(ELSEWHERE))
        self.assertEqual({name for name, rows in ROWS.items() if any(row.power for row in rows)} | {"b7_goal_write_autotorque.py"},
                         set(ENERGISE) | {"leader_limp_check.py"})

    def folder(self, program, row):
        """The records its steps wait for, its files, and an open trial."""
        folder = tempfile.mkdtemp(prefix="bench_ctrl_c_")
        self.addCleanup(shutil.rmtree, folder, True)
        records = os.path.join(folder, "records")
        case = native_bench_arms.ArmCase("dump")
        args = case.args(records_dir=records)
        if program == "trial_registers.py":          # it compares the servos with the dump
            record.write_record("B9", b9.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None, parameters={"servos": "arm"},
                                summary={"servos": {str(s.id): b9.named(s.reg[:87]) for s in its_arm().servos}}, proposed_bar={}, verdict="no_bar", records_dir=records)
        else:
            case.dump(args)
        case.loops(args, "plans its goals")
        run = os.path.join(folder, "run1")
        os.makedirs(run)
        for name in ("leader.csv.gz", "follower.csv.gz", "rail.csv.gz", "joint_states.csv.gz"):
            with gzip.open(os.path.join(run, name), "wb"):
                pass
        make_images(os.path.join(folder, "images"))
        with open(os.path.join(folder, "rig.json"), "w", encoding="utf-8") as fh:
            json.dump(dict(arm_serial="V1-TEST", board_port="COM5", servo_port="COM6", supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8.0, power="mains"), fh)
        if row.trial:
            servos = {str(s.id): list(s.reg[:87]) for s in its_arm().servos}
            trial.write({"schema": trial.SCHEMA, "trial": "p16", "register": 21, "value": 16, "why": "t", "opened_at": "2026-12-24T08:00:00Z", "arm_serial": "V1-TEST",
                         "old": servos, "written": [1, 2, 3, 4, 5, 6]}, records_dir=records)
        return folder, records

    def press(self, program, row, middle):
        """(what stood on the screen, what the servos did, the exit code, is a trial open): Ctrl+C at the first question, or in the middle."""
        folder, records = self.folder(program, row)
        own = [os.path.join(folder, a) if a == "run1" else a for a in row.own]
        own += {"flash_image.py": ["--images", os.path.join(folder, "images")], "sitting.py": ["--rig", os.path.join(folder, "rig.json")]}.get(program, [])
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", MIDDLE=row.middle if middle else "", PYTHONPATH=os.path.join(folder, "images", "esptool"))
        master, slave = pty.openpty()
        child = subprocess.Popen([sys.executable, "-c", TERMINAL, sys.executable, "-u", os.path.join(HERE, "native_bench_child.py"), records, row.image, program, *own],
                                 stdin=slave, stdout=slave, stderr=subprocess.PIPE, cwd=HERE, env=env, start_new_session=True)
        os.close(slave)
        screen, servos = bytearray(), bytearray()

        def look(until, seconds=WAIT_S):
            end = time.monotonic() + seconds
            while time.monotonic() < end and not until():
                for fd in select.select([master, child.stderr], [], [], 0.05)[0]:
                    try:
                        data = os.read(fd if isinstance(fd, int) else fd.fileno(), 65536)
                    except OSError:
                        data = b""
                    (screen if fd == master else servos).extend(data)
                    if not data and child.poll() is not None:
                        return until()
            return until()

        def there(*marks):
            """One of ``marks`` (a word, and how often it was said by then)."""
            def seen():
                return any(servos.count(mark) >= times for mark, times in marks)
            look(lambda: seen() or child.poll() is not None)
            self.assertTrue(seen(), (program, own, marks, bytes(screen[-900:]).decode(errors="replace"), bytes(servos[-1500:]).decode(errors="replace")))
        try:
            if middle:
                answers, asked = list(row.answers), 1
                while row.asks:              # his answers up to the middle: the row's, and the word that a question names
                    there((b"<<ASKED>>", asked), (b"<<MIDDLE>>", 1))
                    if b"<<MIDDLE>>" in servos:
                        break
                    look(lambda: False, keyboard.READ_S + 0.15)
                    word = WORD.search(bytes(screen).decode(errors="replace").rsplit("\n", 1)[-1])
                    os.write(master, (word.group(1) if word else answers.pop(0) if answers else "").encode() + b"\n")
                    asked += 1
                there((b"<<MIDDLE>>", 1))
                mark = b"<<CTRL-C THERE>>"
            else:
                there((b"<<ASKED>>", 1))
                mark = b"<<CTRL-C AT A QUESTION>>"
                time.sleep(0.2)
            os.write(master, b"\x03")
            there((mark, 1))
            look(lambda: child.poll() is not None)
            look(lambda: False, 0.3)
            return bytes(screen).decode(errors="replace"), bytes(servos).decode(errors="replace"), child.poll(), records
        finally:
            child.kill()
            child.wait()
            child.stderr.close()
            os.close(master)

    def every(self, middle):
        rows = [(program, k, row) for program, its in ROWS.items() for k, row in enumerate(its) if middle or row.asks]
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            tries = {pool.submit(self.press, program, row, middle): (program, k, row) for program, k, row in rows}
            concurrent.futures.wait(tries)
        for found, (program, k, row) in tries.items():
            with self.subTest(program=program, row=k):
                screen, servos, code, records = found.result()
                self.judge(program, row, middle, screen, servos, code, records)
        return len(rows)

    def judge(self, program, row, middle, screen, servos, code, records):
        said = screen + servos
        self.assertNotIn("Traceback", said)
        self.assertNotIn("Exception ignored", said)
        self.assertEqual(code, 1 if program == "sitting.py" else 130, said[-900:])
        self.assertIn("The sitting stops here" if program == "sitting.py" else "Stopped by Ctrl+C", screen)
        if row.image != "none":
            on = json.loads(re.findall(r"<<AT THE END: (.*)>>", servos)[-1])
            self.assertEqual(bool(on), bool(re.search("THE ARM (IS STILL|STAYS) ENERGISED", said)), (on, said[-900:]))
            self.assertEqual(bench_bus.NOTHING in screen, not on, said[-900:])
            if middle and program not in ("leader_limp_check.py", "rg_h1_hold_home.py"):             # these two take the torque away themselves
                self.assertEqual(bool(on), row.power, "it was in the middle")
        if row.trial or middle and "set" in row.own:
            self.assertEqual(trial.note(records)["trial"], "p16")
            self.assertIn("The trial „p16“ is still open", screen)

    def test_at_its_first_question(self):
        self.assertGreater(self.every(middle=False), 28)

    def test_in_its_middle(self):
        self.assertGreater(self.every(middle=True), 38)


class InTheTorqueOn(native_bench_arms.ArmCase):
    """Ctrl+C between the servos' torque and the program's knowing of it: it finds out, or warns; it never says that nothing is under power."""

    def broken_off(self, table, argv, *patches, serial="V1-TEST"):
        """(the exit code, everything he read)."""
        err = io.StringIO()
        with contextlib.ExitStack() as stack:
            for one in (*patches, contextlib.redirect_stderr(err)):
                stack.enter_context(one)
            code = table.start([*argv, "--bench", "--port", "COM5", "--arm-serial", serial, "--records-dir", self.records_dir])
        self.assertTrue(self.pressed, "the Ctrl+C came where it had to")
        return code, "".join(table.said) + err.getvalue()

    def setUp(self):
        self.records_dir, self.pressed = self.tmp(), []
        self.dump(self.args(records_dir=self.records_dir))

    def presses(self, state):
        self.pressed.append(state)
        raise KeyboardInterrupt

    def test_todays_driver_before_it_has_looked_at_them(self):
        for again in (False, True):
            with self.subTest(a_second_one_while_it_looks=again):
                self.pressed.clear()
                table = Table(self)
                table.at = sitting.USB
                table.sw1(True)
                servos = table.servo_socket

                def socket(*args, table=table, servos=servos, **kw):
                    bus = servos(*args, **kw)
                    read = bus._ser.read                                           # noqa: SLF001

                    def reads(size=1):
                        on = [s.reg[40] for s in table.bus.servos]
                        if any(on) and not self.pressed:
                            self.presses(on)
                        return read(size)
                    bus._ser.read = reads                                          # noqa: SLF001
                    return bus
                table.servo_socket = socket
                looks = [mock.patch.object(bench_arm.BenchArm, "torque_of_all", mock.Mock(side_effect=KeyboardInterrupt))] if again else []
                code, said = self.broken_off(table, ["shoulder_load.py"], *looks)
                self.assertEqual(self.pressed, [[1] * 6])
                self.assertEqual(code, 130)
                self.assertIn(bench_bus.MAYBE if again else bench_arm.LEFT_ENERGISED, said)
                self.assertNotIn(bench_bus.NOTHING, said)

    def test_the_board_with_the_command_on_its_way(self):
        run = hat_arm.HatArm.run
        for cable, words in ((True, hat_arm.HOLDS_ALONE), (False, bench_bus.MAYBE)):
            with self.subTest(the_cable_is_in=cable):
                self.pressed.clear()
                table = Table(self)
                table.at = sitting.ESP32
                table.flash("bench-254")

                def runs(arm, seconds, until=None, table=table, cable=cable):
                    if arm.asked and not arm.torque_mask and not self.pressed:
                        table.cut = not cable
                        self.presses("ENERGISE was sent")
                    return run(arm, seconds, until)
                code, said = self.broken_off(table, ["x9_cycle_time.py"], mock.patch.object(hat_arm.HatArm, "run", runs))
                self.assertEqual(code, 130)
                self.assertIn(words, said)
                self.assertNotIn(bench_bus.NOTHING, said)
                if cable:
                    self.assertEqual([table.bus.torque(sid) for sid in range(1, 7)], [1] * 6)

    def test_the_arm_link(self):
        sim, said = SimPair(resting), []
        self.addCleanup(sim.rig.close)

        def wait(seconds, until=None):
            end = sim.now() + seconds
            while sim.now() < end and not (until is not None and until()):
                sim.rig.run_for(sim.rig.quantum_s)
            return until is not None and until()

        @bench_bus.says_why
        def main():
            with pair.Pair(sim.make, wait=wait, clock=sim, say=said.append) as link:
                link.connect()
                energise = link.client.energise

                def on_its_way():
                    heard = list(link.followers)
                    energise()
                    link.followers[:] = heard              # the board has it, and its word is not here yet
                    self.presses([f.torque_mask for f in heard[-1:]])
                link.client.energise = on_its_way
                link.energise()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(), 130)
        self.assertEqual((self.pressed, said), ([[0]], [hat_arm.HOLDS_ALONE]))
        self.assertNotIn(bench_bus.NOTHING, out.getvalue())

    def test_a_loose_servo_that_does_not_say_it_is_off(self):
        table = Table(self)
        table.at = sitting.USB
        table.sw1(True)
        kind = bench_bus.bench_bus_type
        deaf = mock.patch.object(bench_bus, "bench_bus_type", lambda fb: type("Deaf", (kind(fb),), {"torque_off_one": lambda _bus, _sid: False}))
        waits = mock.patch.object(time, "sleep", lambda _s: self.presses("it waits for what the goal does"))
        code, said = self.broken_off(table, ["b7_goal_write_autotorque.py"], deaf, waits, serial="loose-STS3215")
        self.assertEqual((code, len(self.pressed)), (130, 1))
        self.assertIn("MAY STILL BE ON", said)
        self.assertNotIn(bench_bus.NOTHING, said)


if __name__ == "__main__":
    unittest.main()
