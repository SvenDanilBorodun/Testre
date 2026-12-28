# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench's one way of asking (``lib/keyboard.py``; spec B, B17): alone, on a terminal's other side, and in every program that puts
an arm under power, started as a process of its own behind a real terminal (``native_bench_child.py``)."""

from __future__ import annotations

import _thread
import concurrent.futures
import contextlib
import io
import os
import queue
import re
import select
import signal
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import native_bench_arms  # noqa: E402,F401 - first: it puts the packages on the path
from native_bench_watch import READS_S  # noqa: E402

import sitting  # noqa: E402
from lib import announce, keyboard, record  # noqa: E402

try:
    import pty
except ImportError:                      # Windows has no such terminals
    pty = None
WAIT_S = 90.0                            # an import and a simulated board on a busy computer


class Typist:
    """stdin with a clock: [(the time a line is typed, the line)]; reading waits for the next one."""

    def __init__(self, lines, tty=True):
        self.lines, self.now, self.tty = list(lines), 0.0, tty

    def isatty(self):
        return self.tty

    def clock(self):
        return self.now

    def readline(self):
        if not self.lines:
            return ""
        at, line = self.lines.pop(0)
        self.now = max(self.now, at)
        return line + "\n"

    def forget(self):
        """The terminal's flush: what was typed by now."""
        self.lines = [(at, line) for at, line in self.lines if at > self.now]


class Console:
    """A Windows console, its ``msvcrt`` too. Reading waits; Ctrl+C gives the reader nothing, and it reads on. ``gone``: the window was closed.
    ``open``: a read waits. ``flushed``: whether one did each time the keyboard looked for what to throw away."""

    def __init__(self):
        self.typed, self.gone, self.open = queue.Queue(), False, False
        self.out, self.readers, self.flushed, self.timed = io.StringIO(), set(), [], 0

    def isatty(self):
        return True

    def kbhit(self):
        self.flushed.append(self.open)
        return not self.typed.empty()

    def getwch(self):
        with contextlib.suppress(queue.Empty):               # the reader has just come and taken it
            self.typed.get_nowait()

    def clock(self):
        """The time, and how much stood on the screen when somebody looked at it."""
        now = time.monotonic()
        self.timed = len(self.out.getvalue())
        return now

    def readline(self):
        self.open = True
        self.readers.add(threading.current_thread())
        try:
            return "" if self.gone else self.typed.get(timeout=WAIT_S)
        except queue.Empty:                                  # nobody types any more: the question ends (EOFError) and does not wait for ever
            self.gone = True
            return ""
        finally:
            self.open = False

    @staticmethod
    def until(condition):
        end = time.monotonic() + WAIT_S
        while not condition():
            if time.monotonic() > end:
                raise AssertionError(f"waited {WAIT_S} s")
            time.sleep(0.005)

    def once_asked(self, after_s, act, *args):
        """``act(*args)`` so long after the next question stands there, has its time, and a read waits: a thread may be late with each."""
        asked = len(self.out.getvalue())

        def acts():
            self.until(lambda: self.timed > asked and self.open)
            time.sleep(after_s)
            act(*args)
        threading.Thread(target=acts, daemon=True).start()


class Asking(unittest.TestCase):
    def keyboard(self, lines, now=0.0, flushes=True):
        self.typist, self.out = Typist(lines), io.StringIO()
        self.typist.now = now
        board = keyboard.Keyboard(stream=self.typist, out=self.out, clock=self.typist.clock)
        board._forget = self.typist.forget if flushes else lambda: None         # noqa: SLF001
        return board

    def at_a_console(self):
        console = Console()
        patched = mock.patch.dict(sys.modules, {"msvcrt": console})
        patched.start()
        self.addCleanup(patched.stop)
        return console, keyboard.Keyboard(stream=console, out=console.out, clock=console.clock)

    def test_what_was_typed_before_the_question_answers_nothing(self):
        for early in ([(1.0, "")], [(1.0, ""), (2.0, "y")], [(9.9, "x9")]):
            board = self.keyboard([*early, (12.0, "31,5")], now=10.0)
            self.assertEqual(board.ask("The level: "), "31,5")
            self.assertEqual(self.out.getvalue().count("The level: "), 1)

    def test_nor_does_what_came_before_it_could_be_read(self):
        """The second Enter of a double press comes a tenth of a second after the question; and a terminal that keeps what it cannot
        flush is caught by the clock all the same."""
        board = self.keyboard([(10.15, ""), (12.0, "y")], now=10.0)
        self.assertEqual(board.ask("Soft? (y/n) "), "y")
        self.assertIn(keyboard.TOO_SOON, self.out.getvalue())
        self.assertEqual(self.out.getvalue().count("Soft?"), 2, "asked again, so that he sees what is asked")
        board = self.keyboard([(1.0, ""), (2.0, ""), (12.0, "y")], now=10.0, flushes=False)
        self.assertEqual(board.ask("Soft? (y/n) "), "y")

    def test_only_its_own_word_sets_an_arm_in_motion(self):
        asked = []
        answers = iter(["", "y", "go", "x4", " X5 "])

        def ask(question):
            asked.append(question)
            return next(answers)
        keyboard.go(ask, announce.Announcement("Joint 1 runs.", announce.Claw(48, 14, 64, 2.4), announce.BOARD, "x5").question())
        self.assertEqual(len(asked), 5)
        self.assertTrue(all("only x5 goes on here" in q for q in asked[1:]))

    def test_a_yes_or_a_no_and_nothing_between(self):
        for typed, answer in ((["", "?", "Y"], True), (["", "nein", "no"], False)):
            said = iter(typed)
            self.assertIs(keyboard.yes(lambda _q, said=said: next(said), "Soft? (y/n) "), answer)
        said = iter(["", "n", "no", "S"])
        self.assertEqual(keyboard.choose(lambda _q: next(said), "go starts it, s leaves it out: ", ("go", "s")), "s")

    def test_a_closed_input_ends_the_question(self):
        with self.assertRaises(EOFError):
            self.keyboard([]).ask("There? ")

    def test_a_terminal_that_answers_nothing_once_is_not_gone(self):
        """Windows ends the read with nothing when Ctrl+C is pressed: the next question was never heard after that, and the arm stayed under
        power without the one that lets it go."""
        console, board = self.at_a_console()
        board.listen()
        console.typed.put("")                                                    # Ctrl+C
        for _k in range(3):
            console.once_asked(keyboard.READ_S + 0.1, console.typed.put, "limp\n")
            self.assertEqual(board.ask("Type limp and Enter "), "limp")
            console.typed.put("")
        console.gone = True
        console.once_asked(0.0, console.typed.put, "")                           # the read that waits ends with the window
        with self.assertRaises(EOFError):
            board.ask("Still there? ")

    def test_it_listens_when_it_says_so(self):
        """The thread began a moment later than ``listen`` returned: a question asked at once emptied the console beside its read, which on Windows takes
        the first key of the answer. (And the test above was red two times in thirty.)"""
        console, begins = Console(), _thread.start_new_thread
        board = keyboard.Keyboard(stream=console, out=console.out, clock=console.clock)

        def late(does, given):
            return begins(lambda *a: (time.sleep(0.2), does(*a)), given)
        with mock.patch.object(keyboard._thread, "start_new_thread", late), mock.patch.object(board, "_forget", lambda: None):          # noqa: SLF001
            board.listen()
        console.once_asked(keyboard.READ_S + 0.1, console.typed.put, "limp\n")
        self.assertEqual(board.ask("Type limp and Enter "), "limp", "the console is the thread's: nobody empties it (it has no fileno)")

    def test_it_listens_to_an_input_that_has_ended(self):
        """There is no thread any more that could take it: nobody waits for one."""
        board = keyboard.Keyboard(stream=io.StringIO(""), out=io.StringIO())
        with self.assertRaises(EOFError):
            board.ask("There? ")
        ended = threading.Thread(target=board.listen, daemon=True)
        ended.start()
        ended.join(WAIT_S)
        self.assertFalse(ended.is_alive())

    def test_the_read_a_ctrl_c_leaves_open_serves_the_next_question(self):
        """The question ends, the thread's read cannot: a line typed before the next question answers nothing, the first one after it does.
        While that read is open nobody else touches the console; and no read is open once a question is answered."""
        self.addCleanup(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, signal.default_int_handler))
        console, board = self.at_a_console()
        for between in ([], ["early\n"]):
            for _twice in range(2):
                console.once_asked(0.1, signal.raise_signal, signal.SIGINT)
                with self.assertRaises(KeyboardInterrupt):
                    board.ask("Turn it now ")
            console.until(lambda: console.open)
            for line in between:
                before = board._arrived                                          # noqa: SLF001
                console.typed.put(line)
                console.until(lambda: board._arrived > before)                   # noqa: SLF001
            console.once_asked(keyboard.READ_S + 0.1, console.typed.put, "limp\n")
            self.assertEqual(board.ask("Type limp and Enter "), "limp")
            time.sleep(0.2)
            self.assertFalse(console.open, "a program that is started now has the console alone")
        self.assertEqual(console.flushed, [False] * 3, "before the first question, after the answered one, after the early line")
        self.assertNotIn(threading.main_thread(), console.readers, "whose read of a Windows console a Ctrl+C need not end")

    def test_ctrl_c_at_every_line_of_a_question(self):
        """Whatever line of the keyboard, or of ``threading``, it comes at: it is a Ctrl+C and nothing else (one inside ``Condition.wait`` is a
        ``RuntimeError``: „cannot release un-acquired lock“), and the next question still gets its answer."""
        places = {keyboard.__file__, threading.__file__}

        def pressed_at(n):
            """(what came out, where it was pressed, the answer to the next question)."""
            read_fd, write_fd = os.pipe()
            stream, writer = os.fdopen(read_fd, "r", encoding="utf-8"), os.fdopen(write_fd, "w", encoding="utf-8")
            ticks, passed, where, got = iter(range(10 ** 6)), [0], [None], []
            board = keyboard.Keyboard(stream=stream, out=io.StringIO(), clock=lambda: float(next(ticks)))

            def traced(frame, event, _arg):
                if frame.f_code.co_filename not in places:
                    return None
                passed[0] += event == "line"
                if passed[0] == n and event == "line":
                    where[0] = f"{os.path.basename(frame.f_code.co_filename)}:{frame.f_lineno}"
                    raise KeyboardInterrupt
                return traced
            before, out = sys.gettrace(), None
            sys.settrace(traced)
            try:
                board.ask("Type limp and Enter ")
            except BaseException as exc:                   # noqa: BLE001 - which one is the question
                out = type(exc).__name__
            finally:
                sys.settrace(before)
            asking = threading.Thread(target=lambda: got.append(board.ask("Once more ")), daemon=True)
            asking.start()
            writer.write("limp\n" * 3)                    # the first may have been typed before the question was printed
            writer.close()
            asking.join(5.0)
            return out, where[0], got
        wrong = [found for found in map(pressed_at, range(1, 100)) if found[0] != "KeyboardInterrupt" or found[2] != ["limp"]]
        self.assertEqual(wrong, [])

    def test_a_last_line_that_comes_with_the_end_is_the_answer(self):
        """The thread puts the line down and then the end. Both come here right after the question has looked at the lines, and before it looks at
        anything else: the end alone would have been „nobody is there"."""
        board = keyboard.Keyboard(stream=Typist([]), out=io.StringIO())
        board._reads = board._wanted = True                                      # noqa: SLF001 - no thread: this list is it

        class Lines(list):
            looked = 0

            def __iter__(self):
                yield from list.__iter__(self)
                self.looked += 1
                if self.looked == 1:
                    self.append((0, 1.0, "limp"))
                    board._eof = True                                            # noqa: SLF001
        board._lines = Lines()                                                   # noqa: SLF001
        self.assertEqual(board._typed(0, None), (1.0, "limp"))                   # noqa: SLF001
        with self.assertRaises(EOFError):
            board._typed(0, None)                                                # noqa: SLF001

    def test_ctrl_c_ends_every_question_also_while_a_record_is_written(self):
        """``signals_held`` keeps Ctrl+C away from the record; a question in it is his way out all the same."""
        late, seen = [], []
        self.addCleanup(signal.signal, signal.SIGINT, signal.signal(signal.SIGINT, signal.default_int_handler))       # a shell's background job ignores it

        class Pressed:
            def isatty(self):
                return False

            def readline(self):
                seen.append(signal.getsignal(signal.SIGINT))
                signal.raise_signal(signal.SIGINT)
                return "never\n"
        with record.signals_held(late):
            signal.raise_signal(signal.SIGINT)
            self.assertEqual(len(late), 1, "held back")
            with self.assertRaises(KeyboardInterrupt):
                keyboard.Keyboard(stream=Pressed(), out=io.StringIO()).ask("Room? ")
            signal.raise_signal(signal.SIGINT)
            self.assertEqual(len(late), 2, "and held back again after it")
        self.assertEqual(record.HELD, [])

    def test_windows_console_is_emptied_key_by_key(self):
        keys = list("\ry\rx")
        fake = types.SimpleNamespace(kbhit=lambda: bool(keys), getwch=lambda: keys.pop(0))
        board = keyboard.Keyboard(stream=Typist([(5.0, "x9")]), out=io.StringIO(), clock=time.monotonic)
        with mock.patch.dict(sys.modules, {"msvcrt": fake}):
            board._forget()                                                      # noqa: SLF001
        self.assertEqual(keys, [], "a half-typed line too")


class Listening(unittest.TestCase):
    """A program that takes lines while the arm moves: a thread reads them, over a real pipe."""

    def setUp(self):
        read_fd, write_fd = os.pipe()
        self.stream, self.writer = os.fdopen(read_fd, "r", encoding="utf-8"), os.fdopen(write_fd, "w", encoding="utf-8")
        self.addCleanup(lambda: self.writer.closed or self.writer.close())
        self.printed, self.at = io.StringIO(), 0.0
        self.board = keyboard.Keyboard(stream=self.stream, out=self.printed, clock=lambda: self.at)
        self.board.listen()

    def types(self, text, at):
        """A line, and the thread has it with the time ``at``."""
        self.at, before = at, self.board._arrived                                # noqa: SLF001
        self.writer.write(text + "\n")
        self.writer.flush()
        self.wait_until(lambda: self.board._arrived > before, "the reader to take the line")   # noqa: SLF001

    def wait_until(self, condition, what):
        end = time.monotonic() + WAIT_S
        while not condition():
            if time.monotonic() > end:
                self.fail(f"waited {WAIT_S} s for {what}")
            time.sleep(0.005)

    def test_early_lines_are_the_runs_and_never_an_answer(self):
        early = [(1.0, "plug"), (1.1, "out"), (1.2, "in")]
        for at, text in early:
            self.types(text, at)
        typed = iter([("", 1.4), ("4,1", 3.0)])              # a double press, and what the question is about once it stands there again
        self.assertEqual(self.board.ask_while("Hold done: ", lambda: self.types(*next(typed))), "4,1")
        self.assertEqual(self.printed.getvalue(), f"Hold done: {keyboard.TOO_SOON}Hold done: ")
        self.assertEqual(self.board.drain(), early)
        self.writer.close()
        with self.assertRaises(EOFError):
            self.board.ask("Still there? ")

    def test_the_caller_works_on_while_it_waits(self):
        polls = []

        def poll():
            polls.append(self.printed.getvalue())
            if len(polls) == 3:
                self.types("1.4", 5.0)
        self.assertEqual(self.board.ask_while("Hold done? ", poll), "1.4")
        self.assertEqual((len(polls), polls[0]), (3, "Hold done? "), "polled only once the question was out")


BENCH = ["--bench", "--port", "sim", "--arm-serial", "V1-TEST"]
X = ("bench-254", [])
# Every program that puts an arm (or a loose servo) under power: (what the board runs, or „usb"; its own arguments; the questions before the
# one that does: words of each and what he answers).
ENERGISE = {
    "shoulder_load.py": ("usb", [], []),
    "pull_in_check.py": ("usb", [], [("Press Enter when it rests", "")]), "rg_h1_hold_home.py": ("usb", ["--part", "hold", "--hold-s", "5"], []),
    "b2_power.py": ("usb", ["--profile", "stress"], []), "pf1_pinch_force.py": ("usb", ["--point", "claw"], []), "b7_goal_write_autotorque.py": ("usb", [], []),
    "hil_checklist.py": ("prod", ["--items", "cycle-time"], [("Type hil", "hil"), ("Lay the limp arm forward", "")]), "b4_link_loss.py": ("prod", ["--cases", "setpoint"], []),
    "b5_stall_smoothness.py": ("prod", [], []), "b10_seam.py": ("prod", ["--cases", "clamp"], [("Type b10", "b10"), ("Turn the joint back", "")]),
    "vr11_joint4.py": ("prod", [], []), "x1_planner.py": X, "x2_inner_loop.py": X, "x4_jumps.py": X, "x5_stops.py": X, "x6_stall_at_speed.py": X, "x8_noise_heat.py": X,
    "x9_cycle_time.py": X, "x10_dead_zone.py": X, "x12_leader_noise.py": ("pair", ["--relay-tick", "timer"], []), "x3_replay_parity.py": ("pair", [], []),
    "b12_teleop_lag_v1.py": ("pair", [], []), "b13_windows_soak.py": ("pair", [], []), "b6_collision.py": ("bench-50", ["maps", "--cases", "1.6:1"], []),
}
# The leader's one energises servos of the LEADER, one at a time and without torque: ``test_native_bench_scripts.py`` and its own module hold it.
LEADERS_OWN = {"leader_limp_check.py"}


@unittest.skipIf(pty is None, "no pseudo-terminal on this system")
class BehindARealTerminal(unittest.TestCase):
    """The owner's fingers on the owner's keyboard: Enters before anything was asked, a double Enter, an Enter alone. No arm comes under
    power; the word does it."""

    def setUp(self):
        self.records = tempfile.mkdtemp(prefix="bench_keyboard_")
        self.addCleanup(shutil.rmtree, self.records, True)

    def begin(self, program):
        """The records its steps wait for."""
        folder = os.path.join(self.records, program)
        case = native_bench_arms.ArmCase("dump")
        args = case.args(records_dir=folder)
        case.dump(args)
        case.loops(args, "plans its goals")
        return folder

    def behind_a_terminal(self, program):
        """[(s, what happened)]: the child's words, what the servos did, and what was typed; every question answered with an Enter first."""
        image, own, before = (*ENERGISE[program], [])[:3]
        argv = [sys.executable, "-u", os.path.join(HERE, "native_bench_child.py"), self.begin(program), image, program,
                *([] if image == "pair" else BENCH), *(["--bench", "--arm-serial", "V1-TEST"] if image == "pair" else []), *own]
        master, slave = pty.openpty()
        child = subprocess.Popen(argv, stdin=slave, stdout=slave, stderr=subprocess.PIPE, cwd=HERE, env=dict(os.environ, OPENBLAS_NUM_THREADS="1"))
        os.close(slave)
        said, power = bytearray(), bytearray()

        def look(seconds, until=lambda: False):
            end = time.monotonic() + seconds
            while time.monotonic() < end and not until():
                for fd in select.select([master, child.stderr], [], [], 0.05)[0]:
                    try:
                        data = os.read(fd if isinstance(fd, int) else fd.fileno(), 65536)
                    except OSError:
                        data = b""
                    (said if fd == master else power).extend(data)
                    if not data:
                        return until()
            return until()

        def types(line):
            os.write(master, line.encode() + b"\n")
        try:
            types(""), types("y"), types("")                 # an impatient Enter before the program has said a word
            for words, answer in before:
                self.assertTrue(look(WAIT_S, lambda: words.encode() in said), (program, words, bytes(said[-600:]), bytes(power[-900:])))
                self.assertEqual(self.power(power), [], "his hands may be at the arm")
                look(READS_S)
                types(answer), types(answer)                 # and a double press
            question = re.compile(rb"Type (\S+) and Enter")
            asked = len(before) and max(bytes(said).rfind(w.encode()) for w, _a in before)
            self.assertTrue(look(WAIT_S, lambda: question.search(bytes(said), max(0, asked + 40))), (program, bytes(said[-600:]), bytes(power[-900:])))
            look(READS_S)
            types("")                                        # an Enter alone
            self.assertTrue(look(WAIT_S, lambda: b"Nothing was done" in said), (program, bytes(said[-600:])))
            self.assertEqual(self.power(power), [], f"{program}: nothing comes under power without its word")
            word = question.search(bytes(said), max(0, asked + 40)).group(1).decode()
            look(READS_S)
            types(word)
            look(WAIT_S, lambda: b"<<POWER ON>>" in power or b"goal_write_auto_torque" in said)
            return word, self.power(power), bytes(said).decode(errors="replace"), bytes(power).decode(errors="replace")
        finally:
            child.kill()
            child.wait()
            child.stderr.close()
            os.close(master)

    @staticmethod
    def power(err):
        return re.findall(r"<<(POWER ON|MOVES|POWER OFF)>>", bytes(err).decode(errors="replace"))

    def test_every_program_that_energises(self):
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            found = dict(zip(ENERGISE, pool.map(self.behind_a_terminal, ENERGISE)))
        words = {}
        for program, (word, power, said, err) in found.items():
            with self.subTest(program=program):
                if program != "b7_goal_write_autotorque.py":        # whether that servo switches itself on is the question
                    self.assertIn("POWER ON", power, (word, said[-500:], err[-900:]))
                words[program] = word
        self.assertGreaterEqual(len(set(words.values())), 15, f"each has a word of its own: {words}")

    def test_the_list_is_every_program_of_the_sittings_that_energises(self):
        found = set()
        for step in sitting.every_step().values():
            said = sitting.of_the_page(step.name)
            if said.claw is not None or said.word:
                found.add(step.command(sitting.BY_HAND, step.left([], sitting.BY_HAND))[0])
        self.assertEqual(found | LEADERS_OWN, set(ENERGISE) | LEADERS_OWN)

    def test_a_double_press_at_the_sitting_does_not_reach_its_child(self):
        """``sitting.Runner`` and a program it starts, on one terminal: „go" twice, three Enters and half a line answer nothing in the child; every line
        typed while it runs is the child's; Ctrl+C at its question ends the child alone, and one at the runner's own question the sitting: no program is started while the read that
        such a Ctrl+C leaves open would take its lines."""
        folder = tempfile.mkdtemp(prefix="bench_keyboard_")
        self.addCleanup(shutil.rmtree, folder, True)
        with open(os.path.join(folder, "asks.py"), "w", encoding="utf-8") as fh:
            fh.write(f"import sys, time\nsys.path.insert(0, {sitting.BENCH!r})\nfrom lib import keyboard\nprint('CHILD', flush=True)\n"
                     "for k in range(3):\n    print('ANSWERED', repr(keyboard.ask(f'Rests it {k}? ')), flush=True)\n"
                     "try:\n    keyboard.ask('Its last question ')\nexcept KeyboardInterrupt:\n    sys.exit(7)\n")
        with open(os.path.join(folder, "parent.py"), "w", encoding="utf-8") as fh:
            fh.write(f"import signal, sys\nsys.path.insert(0, {HERE!r})\nimport native_bench_arms, sitting\nsitting.BENCH = {folder!r}\n"
                     "signal.signal(signal.SIGINT, signal.default_int_handler)\n"         # a shell's background job ignores it
                     "from lib import keyboard\n"
                     "def run(self):\n    keyboard.choose(self.ask, 'go starts it: ', ('go', 's'))\n    print('CODE', self._start(['asks.py']), flush=True)\n"
                     "    print('GOES ON', keyboard.choose(self.ask, 'next goes on: ', ('next',)), flush=True)\n    self.ask('The runner once more ')\n"
                     f"sitting.Runner.run, sitting.with_images, sitting.load_rig = run, dict, lambda _path: dict(records_dir={folder!r})\nprint('ENDS', sitting.main(['1']), flush=True)\n")
        master, slave = pty.openpty()
        child = subprocess.Popen([sys.executable, "-c", "import fcntl, os, sys, termios; fcntl.ioctl(0, termios.TIOCSCTTY, 0); os.execv(sys.executable, sys.argv[1:])",
                                  sys.executable, "-u", os.path.join(folder, "parent.py")], stdin=slave, stdout=slave, stderr=slave, start_new_session=True)
        os.close(slave)
        said = bytearray()

        def look(until, seconds=WAIT_S):
            end = time.monotonic() + seconds
            while time.monotonic() < end and until not in said:
                if select.select([master], [], [], 0.05)[0]:
                    try:
                        said.extend(os.read(master, 65536))
                    except OSError:
                        break
            return until in said
        try:
            self.assertTrue(look(b"go starts it: "), bytes(said))
            time.sleep(READS_S)
            os.write(master, b"go\ngo\n\n\n\nhalf a li")
            self.assertTrue(look(b"Rests it 0? "), bytes(said))
            self.assertFalse(look(b"ANSWERED", 1.5), bytes(said))
            for question, keys, then in ((b"Rests it 0? ", b"yes 0\n", b"ANSWERED 'yes 0'"), (b"Rests it 1? ", b"yes 1\n", b"ANSWERED 'yes 1'"),
                                         (b"Rests it 2? ", b"yes 2\n", b"ANSWERED 'yes 2'"), (b"Its last question ", b"\x03", b"CODE 7"),
                                         (b"next goes on: ", b"next\n", b"GOES ON next"), (b"The runner once more ", b"\x03", b"ENDS 1")):
                self.assertTrue(look(question), (question, bytes(said)))
                time.sleep(READS_S)
                os.write(master, keys)
                self.assertTrue(look(then, 20.0), (then, bytes(said)))
        finally:
            child.kill()
            child.wait()
            os.close(master)


if __name__ == "__main__":
    unittest.main()
