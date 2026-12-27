# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the tests of the bench programs that move the arm behind the HAT share (spec B, B09: B4, B5, B10, HIL).

Each program runs whole, on simulated time, on the firmware's own core and the simulated V1: once on the board as it is,
where it must pass, and then on boards, arms and links in which the very thing it looks for is broken
(``hostbuild.core_with`` plants the fault in a copy of ``core/``), where it must fail and name it. A program that
passes a broken board is worse than none. One test module per program (``test_native_bench_b4.py``, ``_b5``, ``_b10``,
``_hil``), so that each runs in a process of its own.
"""

from __future__ import annotations

import argparse
import bisect
import concurrent.futures
import json
import os
import random
import shutil
import sys
import tempfile
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(REPO, "native", "bench"), os.path.join(REPO, "native", "devboard"),
           os.path.join(REPO, "native", "protocol"), os.path.join(REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import frame, pack, unpack  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from lib import hat_arm, keyboard, record  # noqa: E402


def free_to_leave(question):
    """Fails when a program asks while it holds Ctrl+C back: his way out of the question would be dead."""
    from lib import record  # noqa: PLC0415
    if record.HELD and "THE DISK REFUSES" not in question:
        raise AssertionError(f"asked while signals are held back: {question}")


def loads_of(pose, grams=0.0, times=1.0):
    """What RG-H1 records of a hold's loads (``whole``) on an arm ``times`` as heavy as drawn, with ``grams`` really at the claw."""
    from lib import driver_ast, gravity  # noqa: PLC0415
    fg = driver_ast.load_geometry()
    bare, loaded = (gravity.holding_torques(fg, pose[:5], g) for g in (0.0, grams))
    whole = {str(sid): {"max_load_permille": 90, "mean_load_permille": 30.0, "max_current_ma": 150.0, "max_temperature_c": 38} for sid in range(1, 7)}
    for (joint, model, _rated), a, b in zip(gravity.HOLD_SERVOS, bare, loaded):
        load = 1000.0 * abs(times * a + b - a) / (gravity.STALL_KGF_CM[model] * gravity.KGF_CM_NM)
        whole[str(joint)].update(max_load_permille=round(load) + 8, mean_load_permille=round(load, 1))
    return whole


SHOULDER = {"times_the_drawing": 1.0, "friction_permille": 10.0, "stop_line_permille": 576.0}


def the_record(records_dir):
    """The folder of the one record in ``records_dir``. What begins with ``_`` or ``.`` is none (a run still open, a refused one, a trial's
    note), and a listing has no order: „the first" of it is another one on another computer."""
    (folder,) = [os.path.join(records_dir, name) for name in os.listdir(records_dir) if name[0] not in "_."]
    return folder


def messages(data):
    """[(its name, its bytes)] of what a program wrote in one go. One write may carry several messages, and any method may have written it: a trap for one of
    them looks here, at the port, at each. One that hung on the method, or read the write as one message, met nothing (``raises FrameError`` for bytes that are none)."""
    return [(unpack(frame.decode_frame(raw))[0], raw + b"\x00") for raw in bytes(data).split(b"\x00") if raw]


def patient(answer=lambda prompt: ""):
    """The person who reads a question to its end: where ``answer`` says nothing („") he types the word the question asks for, or
    Enter where Enter will do. Nobody answers a yes-or-no question by saying nothing, and nobody is asked the same twenty times over."""
    again = [None, 0]

    def ask(prompt):
        said = answer(prompt)
        again[:] = [prompt, again[1] + 1 if prompt == again[0] else 0]
        if again[1] > 20:
            raise AssertionError(f"asked twenty times: {prompt}")
        word = keyboard.WORD.search(prompt)
        if said or not (word or "(y/n)" in prompt):
            return said
        if word:
            return word.group(1)
        raise AssertionError(f"nobody answers: {prompt}")
    return ask


class Typed:
    """What the operator types while the arm moves: ``drain()`` hands out one prepared batch a call."""

    def __init__(self, batches=()):
        self._batches = list(batches)

    def drain(self):
        return self._batches.pop(0) if self._batches else []


class SimClock:
    """The host's clock on the board's time line."""

    def __init__(self, sb):
        self.sb = sb
        self._clock = sb.host_clock()

    def now(self):
        return self._clock.monotonic_ns() / 1e9

    def sleep(self, seconds):
        """A wire goes on while a program sleeps: what it wrote before still arrives."""
        wire = getattr(self.sb, "wire", None)
        end = self.now() + seconds
        while wire is not None and (left := end - self.now()) > 1e-9:
            self._clock.sleep(min(0.00025, max(left, 1e-6)))          # the board's time goes in whole microseconds: less would be none, for ever
            wire._due()
        if wire is None:
            self._clock.sleep(seconds)


class SlowPort(S.SoftBoardSerial):
    """A link with a way of ``down``/``up`` µs (each a function of nothing, so it may jitter); order is kept."""

    def __init__(self, sb, down, up):
        super().__init__(sb)
        sb.wire = self
        self.down, self.up = down, up
        self.to_board, self.to_host = [], []
        self.out = bytearray()

    def _due(self):
        now = self.sb.clock.now_us
        while self.to_board and self.to_board[0][0] <= now:
            self.sb.link_rx(self.to_board.pop(0)[1])
        if self.sb._unread:
            data = bytes(self.sb._unread)
            self.sb._unread.clear()
            self.to_host.append((max([now + self.up()] + [t for t, _d in self.to_host[-1:]]), data))
        while self.to_host and self.to_host[0][0] <= now:
            self.out += self.to_host.pop(0)[1]

    @property
    def in_waiting(self):
        self._due()
        return len(self.out)

    def write(self, data):
        now = self.sb.clock.now_us
        self.to_board.append((max([now + self.down()] + [t for t, _d in self.to_board[-1:]]), bytes(data)))
        return len(data)

    def read(self, size=1):
        end = self.sb.clock.now_us + int(self.timeout * 1e6)
        self._due()
        while len(self.out) < size and self.sb.clock.now_us < end:
            self.sb.advance(200)
            self._due()
        data = bytes(self.out[:size])
        del self.out[:size]
        return data


def busy(sb, seed, hangs_a_second=2.0, slower_us=0, port=SlowPort):
    """An opener for a computer that hangs so many times a second for 10 to 60 ms, both ways at once."""
    draw, windows, at = random.Random(seed), [], float(sb.clock.now_us)
    while hangs_a_second and at < sb.clock.now_us + 600e6:
        at += draw.expovariate(hangs_a_second) * 1e6
        windows.append((at, at + draw.uniform(10_000, 60_000)))
        at = windows[-1][1]
    begins = [begin for begin, _end in windows]

    def way():
        now = sb.clock.now_us
        k = bisect.bisect_right(begins, now) - 1
        return int(slower_us + draw.uniform(800, 1_600) + (max(0, windows[k][1] - now) if k >= 0 else 0))
    return lambda: port(sb, way, way)


class CablePort(S.SoftBoardSerial):
    """A port whose cable is pulled when the test says so: every call fails from then on, as pyserial's do."""

    def __init__(self, sb, cable):
        super().__init__(sb)
        self.cable = cable
        if cable["out"]:
            raise OSError("no such port")

    def _check(self):
        if not self.cable["out"] and self.sb.now_us >= self.cable["pull_at"]:
            self.cable.update(out=True, out_at=self.sb.now_us)
        if self.cable["out"]:
            raise OSError("the device was removed")

    def write(self, data):
        self._check()
        return super().write(data)

    def read(self, size=1):
        self._check()
        return super().read(size)


def moves_unasked(sb, since_us, asked):
    """What the board was told that moves the arm after ``since_us`` (its clock), before a question about it was answered (``asked``: [(µs, question)])."""
    told = min((at for at, question in asked if at > since_us and "THE ARM MOVES" in question), default=1 << 62)
    return [name for at, name, fields, _sim in sb.host_frames
            if since_us < at < told and (name in ("ENERGISE", "TRAJ", "SETPOINT") or name == "MODE" and fields["mode"] != G.MODE_HOLD)]


# The write of one servo's goal block (kernel.c::write_goals), whose every byte a broken board may get wrong.
PUT = ("        bp_fbus_put_le16(&b[1], (uint16_t)tick);\n        bp_fbus_put_le16(&b[3], 0);\n"
       "        bp_fbus_put_le16(&b[5], (uint16_t)BP_GOAL_SPEED_CAP_STEPS);\n")
NEVER_WRITTEN = [("kernel.c", "        if (!(mask & (1u << j))) continue;\n        tick = exempt",
                  "        if (!(mask & (1u << j)) || (j == 4u && !exempt)) {\n            k->goal[j] = goal[j];\n"
                  "            continue;\n        }\n        tick = exempt")]
ROW = "    return bp_div_rha((int64_t)q * MILLION + (int64_t)v_ff * age, MILLION);"


class ImagePort(S.SoftBoardSerial):
    """The board's port, its HELLO_ACK naming the image ``version`` (None: as the soft board does); the cable may be ``cut``."""

    def __init__(self, sb, version):
        super().__init__(sb)
        self.version, self.cut = version, False
        self.decoder, self.out = frame.StreamDecoder(), bytearray()

    def _pending(self):
        raw = bytes(self.sb._unread)
        self.sb._unread.clear()
        for packet in self.decoder.feed(raw):
            if packet.type == G.TYPE_HELLO_ACK and self.version is not None:
                name, fields = unpack(packet)
                fields["fw_version"] = self.version
                packet = pack(name, fields, packet.seq)
            self.out += frame.encode_frame(packet)
        return self.out

    def write(self, data):
        if self.cut:
            raise OSError("the device was removed")
        return super().write(data)

    def read(self, size=1):
        if self.cut:
            raise OSError("the device was removed")
        return super().read(size)


def swapped(a, b):
    """Two joints (0 to 5) mixed up in the goals the board writes."""
    return [("kernel.c", PUT, PUT.replace("(uint16_t)tick)",
                                          f"(uint16_t)(j == {a}u ? goal[{b}] : j == {b}u ? goal[{a}] : tick))"))]


def in_the_reading_too(a, b):
    """The same two mixed up in the positions it reads: then the board's word agrees with itself."""
    return [*swapped(a, b), ("kernel.c", "        const bp_bus_reply_t *got = &r[j];\n",
                             f"        const bp_bus_reply_t *got = &r[j == {a}u ? {b}u : j == {b}u ? {a}u : j];\n")]


class BenchCase(unittest.TestCase):
    swallowed = None

    def hear_the_callbacks(self):
        """The board's C calls back into the simulated bus, and what goes wrong there Python prints and forgets: the test stayed green with a servo
        that never answered. Here it fails. (A Ctrl+C planted in the clock is meant to end there.)"""
        if self.swallowed is None:
            self.swallowed, real = [], sys.unraisablehook

            def quiet():
                sys.unraisablehook = real
                self.assertEqual(self.swallowed[:3], [], "an exception in the simulated bus")
            sys.unraisablehook = lambda gone: None if isinstance(gone.exc_value, KeyboardInterrupt) else self.swallowed.append(
                f"{gone.exc_type.__name__}: {gone.exc_value}")
            self.addCleanup(quiet)

    def board(self, bus=None, *, core=None, variant=S.PROD, **kw):
        hostbuild.need_compiler(self)
        self.hear_the_callbacks()
        sb = S.SoftBoard(fs.v1_arm(present=(2100, 2500, 2400, 2000, 2048, 2300)) if bus is None else bus, variant=variant,
                         core=core or hostbuild.CORE, **kw)
        self.addCleanup(sb.close)
        sb.advance(200_000)
        return sb

    def broken_cores(self, faults, variant=S.PROD):
        """A copy of ``core/`` for each planted fault, built four at a time."""
        hostbuild.need_compiler(self)
        cores = [hostbuild.core_with(fault) for fault in faults]
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda core: hostbuild.build_kernel_lib(variant, core=core), cores))
        return cores

    def tmp(self):
        folder = tempfile.mkdtemp(prefix="bench_records_")
        self.addCleanup(shutil.rmtree, folder, True)
        return folder

    def args(self, **extra):
        parser = argparse.ArgumentParser()
        hat_arm.add_arguments(parser)
        args = parser.parse_args(["--port", "soft", "--bench", "--arm-serial", "V1-TEST", "--records-dir", self.tmp()])
        vars(args).update(extra)
        return args

    def bench(self, program, sb, args, *, port=None, answer=lambda prompt: "", hears=lambda text: None, **kw):
        """The program's own run on ``sb``: (verdict, the record or None, what it said); ``hears``: the person reads each line too."""
        said, asked, answers = [], [], patient(answer)

        def say(text):
            said.append(text)
            hears(text)

        def ask(prompt):
            free_to_leave(prompt)
            asked.append(prompt)
            return answers(prompt)

        arm = hat_arm.HatArm(port or (lambda: S.SoftBoardSerial(sb)), clock=SimClock(sb), say=say)
        with arm:
            try:
                verdict = program.run(arm, args, "2026-12-23T00:00:00Z", ask=ask, **kw)
            except hat_arm.BenchStop as stop:
                return "stopped", str(stop), said
        self.asked = asked
        folder = the_record(args.records_dir)
        self.assertEqual(record.verify_record_folder(folder), [])
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["folder"] = folder
        return verdict, doc, said
