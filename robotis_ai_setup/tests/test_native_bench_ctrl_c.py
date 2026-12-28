# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Ctrl+C, the key, at the first question and in the middle of EVERY program of the bench (spec B, B17): each as a process of its own behind a
real terminal (``native_bench_child.py``), with a limp arm and with one that still stands from the program before. It ends in words and not in a
traceback, and what the words say of the arm is held against the servos, not against the program. A program that is not in the table fails
the module. The other ends (the console closed, the cable out, a defect) are tried for every way there is of talking to servos."""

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
import types
import unittest
from typing import NamedTuple
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import native_bench_arms  # noqa: E402 - first: it puts the packages on the path
from native_bench_hat import messages  # noqa: E402
from native_bench_pair import SimPair, pair, resting  # noqa: E402
from native_bench_play import Table, its_arm, seed  # noqa: E402
from native_bench_said import unlisted  # noqa: E402
from native_bench_watch import READS_S  # noqa: E402
from test_native_bench_keyboard import ENERGISE, LEADERS_OWN, WAIT_S, pty  # noqa: E402

import b9_register_dump as b9  # noqa: E402
import flash_image  # noqa: E402
import sitting  # noqa: E402
from lib import bench_arm, bench_bus, hat_arm, record, trial  # noqa: E402

BENCH = sitting.BENCH
RIG = ["--arm-serial", "V1-TEST"]
USB = ["--bench", "--port", "sim", *RIG]
TERMINAL = "import fcntl, os, sys, termios; fcntl.ioctl(0, termios.TIOCSCTTY, 0); os.execv(sys.executable, sys.argv[1:])"
MAIN = re.compile(r"""^if\s+(__name__\s*==\s*['"]__main__['"]|['"]__main__['"]\s*==\s*__name__)""", re.MULTILINE)
WORD = re.compile(r"Type (\S+) and Enter")
ECHO = re.compile(r"(Type (\S+) and Enter )\2\b")            # the word he typed, on the screen behind its question


class Refused(Exception):
    """The program ended by itself before anybody pressed a key."""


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
    "x8_noise_heat.py": [energises("x8_noise_heat.py")._replace(answers=("42",))],       # the sound level
    "x2_inner_loop.py": [energises("x2_inner_loop.py"), Row("bench-254", ["--trial", "p16", *USB], "moves", power=True, trial=True)],
    "b6_collision.py": [energises("b6_collision.py"), Row("bench-50", ["contact", *USB], "moves", power=True), Row("pair", ["soak", "--bench", *RIG], "power", power=True)],
    "b6_fit.py": [Row("none", RIG, "opens:1", asks=False)],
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
    "b3_port_open_reset.py": [Row("diag", ["--port", "sim", *RIG, "--cycles", "12"], "reads:60", asks=False)],
    "p7_ota_power_cut.py": [Row("p7", ["--port", "sim", "--bench", *RIG, "--cases", "cut-01"], "answered:40")],
    "flash_image.py": [Row("diag", ["prod", "--port", "sim"], "", asks=False)],
    "sitting.py": [Row("none", ["1"], "opens:2", ("s",))],
    "decisions.py": [Row("none", RIG, "opens:1", asks=False)],
    "proposed_values.py": [Row("none", RIG, "opens:1", asks=False)],
    "teleop_lag.py": [Row("none", ["run1", *RIG], "opens:1", asks=False)],
    "x7/x7_analyze.py": [Row("none", ["run1", "--calibration", "arm_check", *RIG], "opens:1", asks=False)],
}
# Not started here, and why.
ELSEWHERE = {
    "b6_poses.py": "writes the maps' poses at the desk; nothing of it runs at the bench",
    "x7/x7_record.py": "runs in the product's container, and Ctrl+C is how it ends (lib/ros_capture.py)",
    "omx/record_teleop_pair.py": "runs in the product's container, and Ctrl+C is how it ends (lib/ros_capture.py)",
    "unmeasured.py": "prints one short file; the release asks it, without the bench's library",
    "x7/make_x7_fixture.py": "makes a test's fixture from the research's simulation, nothing of the bench",
}


def unasked(servos):
    """What the servos did after the cable was in again, up to the next question."""
    return re.findall(rb"MOVES|POWER ON", servos.partition(b"<<THE CABLE IS IN AGAIN>>")[2].split(b"<<ASKED>>")[0])


def settled(servos):
    """The cable is in again, and something moved, or he was asked: what comes after his word is his."""
    return unasked(servos) or b"<<ASKED>>" in servos.partition(b"<<THE CABLE IS IN AGAIN>>")[2]


# esptool as far as Ctrl+C goes: it writes until somebody presses it, and ends there without a word, wherever it stands. That the key came is said by
# the program that waits for it (``native_bench_child.py``): ``subprocess.run`` gives esptool a quarter of a second for its own last words.
ESPTOOL = """import signal, sys, time
signal.signal(signal.SIGINT, signal.SIG_DFL)
if "write-flash" in sys.argv:
    print("<<MIDDLE>>", file=sys.stderr, flush=True)
    time.sleep(60)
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
                if MAIN.search(fh.read()):
                    found.add(os.path.relpath(path, BENCH).replace(os.sep, "/"))
        self.assertEqual(found, set(ROWS) | set(ELSEWHERE))
        for text in ('if __name__ == "__main__":', "if __name__ == '__main__':", "if __name__=='__main__': main()", 'if "__main__" == __name__:'):
            self.assertRegex("import sys\n" + text, MAIN)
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

    def press(self, program, row, middle, stands="", ends="ctrl-c"):
        """(what stood on the screen, what the servos did, the exit code, is a trial open): Ctrl+C at the first question, or in the middle.
        ``stands``, ``ends``: as ``native_bench_child.py`` takes them; ``closed``: the console is closed at the question."""
        folder, records = self.folder(program, row)
        own = [os.path.join(folder, a) if a == "run1" else a for a in row.own]
        own += {"flash_image.py": ["--images", os.path.join(folder, "images")], "sitting.py": ["--rig", os.path.join(folder, "rig.json")]}.get(program, [])
        env = dict(os.environ, OPENBLAS_NUM_THREADS="1", MIDDLE=row.middle if middle else "", STANDS=stands, ENDS=ends, PYTHONPATH=os.path.join(folder, "images", "esptool"))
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
            if stands and not seen() and child.poll() is not None:
                raise Refused                    # it will not work beside an arm under power, and has said so
            self.assertTrue(seen(), (program, own, marks, bytes(screen[-900:]).decode(errors="replace"), bytes(servos[-1500:]).decode(errors="replace")))
        try:
            stopped = {"cable": b"<<THE CABLE IS OUT>>", "plugged": b"<<THE CABLE IS OUT>>", "defect": b"<<A DEFECT>>"}.get(ends, b"<<MIDDLE>>")
            if stands and not row.asks:          # it may ask about the arm first
                there((b"<<ASKED>>", 1), (stopped, 1))
                middle = b"<<ASKED>>" not in servos
            answers = list(row.answers)

            def types():
                """His answer: the word that the question names, or the row's next one."""
                word = WORD.search(bytes(screen).decode(errors="replace").rsplit("\n", 1)[-1])
                os.write(master, (word.group(1) if word else answers.pop(0) if answers else "").encode() + b"\n")
            if middle:
                asked = 1
                while row.asks:              # his answers up to the middle: the row's, and the word that a question names
                    there((b"<<ASKED>>", asked), (stopped, 1))
                    if stopped in servos:
                        break
                    look(lambda: False, READS_S)
                    types()
                    asked += 1
                there((stopped, 1))
                mark = b"<<CTRL-C THERE>>" if ends == "ctrl-c" else stopped
            else:
                there((b"<<ASKED>>", 1))
                mark = b"<<CLOSED AT A QUESTION>>" if ends == "closed" else b"<<CTRL-C AT A QUESTION>>"
                look(lambda: False, 0.2)         # read to the end: the terminal throws away what is unread when the key comes
            if ends == "ctrl-c":
                os.write(master, b"\x03")
            for _ in range(200 if ends == "closed" else 0):        # a closed console gives nothing, again and again
                if mark in servos:
                    break
                os.write(master, b"\x04")
                look(lambda: mark in servos, 0.03)
            there((mark, 1))
            asked = servos.count(b"<<ASKED>>")
            while ends in ("cable", "plugged", "defect") and look(lambda: servos.count(b"<<ASKED>>") > asked or child.poll() is not None or settled(servos)) \
                    and child.poll() is None:
                if settled(servos):
                    return bytes(screen).decode(errors="replace"), bytes(servos).decode(errors="replace"), None, records
                asked += 1                       # what he is still asked he answers
                look(lambda: False, READS_S)
                types()
            return self.over(child, look, screen, servos, records)
        except Refused:
            return self.over(child, look, screen, servos, records)
        finally:
            child.kill()
            child.wait()
            child.stderr.close()
            os.close(master)

    @staticmethod
    def over(child, look, screen, servos, records):
        """What there is once the program has ended, to its last word."""
        look(lambda: child.poll() is not None)
        look(lambda: False, 0.3)
        if child.poll() is not None:
            servos.extend(child.stderr.read())
        return bytes(screen).decode(errors="replace"), bytes(servos).decode(errors="replace"), child.poll(), records

    def every(self, tries):
        """``tries``: [(program, which row, in the middle, how the arm begins, how it ends)]."""
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            found = {pool.submit(self.press, program, ROWS[program][k], middle, stands, ends): (program, k, middle, stands, ends)
                     for program, k, middle, stands, ends in tries}
            concurrent.futures.wait(found)
        for one, (program, k, middle, stands, ends) in found.items():
            with self.subTest(program=program, row=k, stands=stands or "no", ends=ends):
                screen, servos, code, records = one.result()
                self.judge(program, ROWS[program][k], middle, stands, ends, screen, servos, code, records)
        return len(found)

    def judge(self, program, row, middle, stands, ends, screen, servos, code, records):
        said = screen + servos
        self.assertEqual(unasked(servos.encode()), [], f"his hand is at the cable, and nobody asked: {said[-900:]}")
        self.assertEqual([] if ends == "defect" else unlisted(ECHO.sub(r"\1", said)), [], "in no program's list of sentences")
        if settled(servos.encode()):
            return
        if ends == "defect":                 # his screen shows it, and it is no state of the arm
            self.assertIn("planted: an error nobody foresaw", said)
        else:
            self.assertNotIn("Traceback", said)
            self.assertNotIn("Exception ignored", said)
        by_itself = stands and "CTRL-C" not in servos and "CLOSED" not in servos
        if by_itself:
            self.assertRegex(said, "under power|HAVE TORQUE|verdict by script: fail")
        elif ends in ("ctrl-c", "closed"):
            self.assertEqual(code, 1 if program == "sitting.py" else 130, said[-900:])
            self.assertIn("The sitting stops here" if program == "sitting.py" else "Stopped by Ctrl+C" if ends == "ctrl-c" else "Stopped by a closed console", screen)
        self.assertNotEqual(code, 0)
        if row.image != "none":
            on = json.loads(re.findall(r"<<AT THE END: (.*)>>", servos)[-1])
            key = {"ctrl-c": "^C", "closed": "^D"}.get(ends, "")
            last = screen.rsplit(key, 1)[-1] + servos.rsplit("AT A QUESTION>>" if not middle else "THERE>>", 1)[-1] if key in screen and key else said
            self.true_words(on, said, last, cable=ends in ("cable", "plugged"))
            if key and not middle and not by_itself:
                self.assertNotIn("could not ask any more", last, "its port is open: it asks, and says what holds")
            if middle and not stands and ends == "ctrl-c" and program not in ("leader_limp_check.py", "rg_h1_hold_home.py"):   # these two take the torque away themselves
                self.assertEqual(bool(on), row.power, "it was in the middle")
            if stands and not middle and program != "leader_limp_check.py":
                self.assertTrue(on, "it still stood")
            if stands and program in self.TOLD_FIRST:
                self.assertRegex(said.split("<<CTRL-C")[0], self.TOLD_FIRST[program], "before his first word")
        if program == "flash_image.py" and "CTRL-C THERE" in servos:
            self.assertIn("THE BOARD MAY HOLD HALF AN IMAGE: run this once more", screen, "esptool was writing")
        if row.trial or middle and "set" in row.own and not stands:
            self.assertEqual(trial.note(records)["trial"], "p16")
            self.assertRegex(screen, "The trial („p16“ )?is still open")

    # An arm that stands already: what he reads of it before he starts a motion, or before his hands go to it.
    TOLD_FIRST = {**dict.fromkeys(("shoulder_load.py", "b2_power.py", "rg_h1_hold_home.py", "pf1_pinch_force.py", "x9_cycle_time.py", "x4_jumps.py", "b5_stall_smoothness.py",
                                   "b12_teleop_lag_v1.py", "x3_replay_parity.py"), "THE ARM IS UNDER POWER ALREADY"),
                  **dict.fromkeys(("vr_checks.py", "pull_in_check.py"), "HAVE TORQUE: the arm holds"),
                  # these send the board no heartbeat, and after five minutes without one it lets the arm fall: not one line of theirs before the question
                  **dict.fromkeys(("b1_bus_timing.py", "b3_port_open_reset.py", "s13c_echo_latency.py"),
                                  r"(?s)\A(?:(?!cycles …|round trips).)*HAVE TORQUE: the arm holds")}
    WARNS = "ENERGISED|HAVE TORQUE|MAY STILL BE|UNDER POWER when it last|No answer from servo|SWITCH OFF THE LEADER|the arm is under power:"
    LIMP = r"limp lies limp|torque (is|was) off\b(?!\. Press)|nothing under power|arm is limp"

    def true_words(self, on, said, last, cable=False):
        """What stands on the screen, against the servos: with torque on one of them he is warned in the ``last`` words, those after the key, and nothing
        says „off"."""
        if on:
            self.assertRegex(last, self.WARNS)
            self.assertNotRegex(said.split("<<")[0][-700:] if cable else said, self.LIMP)
        elif not cable:
            self.assertNotRegex(said, "ENERGISED|HAVE TORQUE|MAY STILL BE")

    def test_at_its_first_question(self):
        self.assertGreater(self.every([(program, k, False, "", "ctrl-c") for program, its in ROWS.items() for k, row in enumerate(its) if row.asks]), 28)

    def test_in_its_middle(self):
        self.assertGreater(self.every([(program, k, True, "", "ctrl-c") for program, its in ROWS.items() for k in range(len(its))]), 38)

    def test_an_arm_that_stands_from_the_program_before(self):
        """Every program that has the servos, or the board that has them: at its first question, or in its middle when it asks nothing."""
        tries = []
        for program, its in ROWS.items():
            for k, row in enumerate(its):
                if row.image != "none":
                    tries += [(program, k, not row.asks, stands, "ctrl-c") for stands in (("driver",) if row.image in ("usb", "leader", "pair") else ("driver", "board"))]
        self.assertGreater(self.every(tries), 45)

    # One program for every way of talking to servos: today's driver, the bare bus, a loose servo, the leader, the board, the diag image, the arm link.
    ENDS = ("shoulder_load.py", "rg_h1_hold_home.py", "vr_checks.py", "b9_register_dump.py", "b7_goal_write_autotorque.py", "leader_limp_check.py", "x9_cycle_time.py",
            "hil_checklist.py", "b1_bus_timing.py", "s13c_echo_latency.py", "b12_teleop_lag_v1.py")

    def test_the_other_ends(self):
        tries = [(program, 0, False, stands, "closed") for program in self.ENDS if ROWS[program][0].asks for stands in ("", "driver")]
        for program in self.ENDS:
            tries += [(program, 0, True, "", "defect"), *([(program, 0, True, "", "cable")] if ROWS[program][0].image != "pair" else [])]
        self.assertGreater(self.every(tries), 35)

    def test_a_cable_that_comes_back_moves_nothing(self):
        """In every program that puts servos under power the cable comes out in the middle, and is in again 2.5 s later."""
        self.every([(program, 0, True, "", "plugged") for program in (*ENERGISE, *sorted(LEADERS_OWN))])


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
                looks = [mock.patch.object(bench_arm.BenchArm, "seen", mock.Mock(side_effect=KeyboardInterrupt))] if again else []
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

        def comes_on(_s):
            table.loose.reg[40] = 1
            self.presses("the goal has switched it on")
        waits = mock.patch.object(time, "sleep", comes_on)
        code, said = self.broken_off(table, ["b7_goal_write_autotorque.py"], deaf, waits, serial="loose-STS3215")
        self.assertEqual((code, len(self.pressed)), (130, 1))
        self.assertIn("SERVO(S) 1 STILL HAVE TORQUE", said)
        self.assertNotIn("forearm", said.split("Ctrl+C: the servo")[1], "a loose servo has none")
        self.assertNotIn(bench_bus.NOTHING, said)


class TheTorqueOffThatGetsLost(native_bench_arms.ArmCase):
    """„Type limp" is answered, and the packet that takes the torque away is garbled on its way. Today's driver sends one to all six, and nobody answers it."""

    TODAYS = {"shoulder_load.py": [], "pull_in_check.py": [], "b2_power.py": ["--profile", "blocked", "--joint", "2"], "rg_h1_hold_home.py": ["--part", "both", "--hold-s", "5"],
              "pf1_pinch_force.py": ["--point", "claw"]}

    def setUp(self):
        self.records_dir = self.tmp()
        seed(self, self.records_dir, third=True)

    def ends(self, table, argv):
        """(exit code, how many servos have torque, what he read)."""
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            try:
                code = table.start([*argv, "--bench", "--port", "COM5", *RIG, "--records-dir", self.records_dir])
            except SystemExit as stop:
                table.said.append(str(stop))
                code = 1
        return code, sum(table.bus.torque(sid) for sid in range(1, 7)), "".join(table.said) + err.getvalue()

    def judge(self, name, times, lost, code, on, said):
        self.assertGreaterEqual(lost, min(times, 2), f"{name}: the packets were garbled")
        if times == 1:
            self.assertEqual((code, on), (0, 0), said[-600:])
            self.assertNotRegex(said, "FAILED: the arm|STILL ENERGISED")
        else:
            self.assertEqual(on, 6)
            self.assertNotEqual(code, 0, f"{name} ends well beside an arm that stands")
            self.assertRegex(said, "TORQUE-OFF FAILED|STILL ENERGISED")

    def test_todays_driver(self):
        for name, own in self.TODAYS.items():
            for times in (1, 10 ** 6):
                with self.subTest(program=name, garbled=times):
                    table, lost, may_go = Table(self), [0], [False]
                    table.at = sitting.USB
                    table.sw1(True)
                    servos = table.servo_socket
                    table.answers["Type limp"] = table.answers["Type fall"] = lambda _t, _p, may_go=may_go: may_go.__setitem__(0, True)

                    def socket(*args, servos=servos, lost=lost, may_go=may_go, times=times, **kw):
                        bus = servos(*args, **kw)
                        write = bus._ser.write                                     # noqa: SLF001

                        def writes(data):
                            data = bytes(data)
                            if may_go[0] and lost[0] < times and data[2:3] == b"\xfe" and data[4:6] == b"\x83\x28":    # a SYNC_WRITE to register 40
                                lost[0] += 1
                                data = data[:-1] + bytes([data[-1] ^ 4])
                            return write(data)
                        bus._ser.write = writes                                    # noqa: SLF001
                        return bus
                    table.servo_socket = socket
                    ended = self.ends(table, [name, *own])
                    self.judge(name, times, lost[0], *ended)

    def test_the_board(self):
        for times in (1, 10 ** 6):
            with self.subTest(lost=times):
                table, lost = Table(self), [0]
                table.at = sitting.ESP32
                table.flash("bench-254")
                opens = table.board_socket

                def socket(*args, opens=opens, lost=lost, times=times, **kw):
                    port = opens(*args, **kw)
                    write = port.write

                    def writes(data):
                        kept = b""
                        for name, raw in messages(data):
                            if name == "TORQUE_OFF" and lost[0] < times:
                                lost[0] += 1
                            else:
                                kept += raw
                        return write(kept) if kept else len(data)
                    port.write = writes
                    return port
                table.board_socket = socket
                ended = self.ends(table, ["x9_cycle_time.py", "--cases", "path"])
                self.judge("x9", times, lost[0], *ended)

    def test_the_arm_link(self):
        for times in (1, 10 ** 6):
            with self.subTest(refused=times):
                sim, said, lost = SimPair(resting), [], [0]
                self.addCleanup(sim.rig.close)

                def wait(seconds, until=None, sim=sim):
                    end = sim.now() + seconds
                    while sim.now() < end and not (until is not None and until()):
                        sim.rig.run_for(sim.rig.quantum_s)
                    return until is not None and until()

                @bench_bus.says_why
                def main(sim=sim, said=said, lost=lost, times=times, wait=wait):
                    with pair.Pair(sim.make, wait=wait, clock=sim, say=said.append) as link:
                        link.connect()
                        link.energise()
                        off = link.client.torque_off

                        def refuses(*args):
                            if lost[0] < times:
                                lost[0] += 1
                                return types.SimpleNamespace(ok=False)
                            return off(*args)
                        link.client.torque_off = refuses
                        link.end(lambda _q: "limp")
                code = main()
                self.judge("the arm link", times, lost[0], code, sum(s.reg[40] for s in sim.rig.sb.bus.servos), "".join(said))


if __name__ == "__main__":
    unittest.main()
