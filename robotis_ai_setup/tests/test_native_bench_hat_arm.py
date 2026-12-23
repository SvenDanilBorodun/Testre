# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench programs that move the arm behind the HAT, against the soft board (spec B, B09: B4, B5, B10, HIL).

Each runs whole, on simulated time, on the firmware's own core and the simulated V1: once on the board as it is,
where it must pass, and then on boards, arms and links in which the very thing it looks for is broken
(``hostbuild.core_with`` plants the fault in a copy of ``core/``), where it must fail and name it. A program that
passes a broken board is worse than none.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import contextlib
import gzip
import io
import json
import math
import os
import random
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock
from xml.etree import ElementTree

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "bench"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import b4_link_loss as b4  # noqa: E402
import b5_stall_smoothness as b5  # noqa: E402
import b10_seam as b10  # noqa: E402
import hil_checklist as hil  # noqa: E402
import hostbuild  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import frame, pack, unpack  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.armlink_child import PacedClock, WallPort  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import bench_bus, driver_ast, hat_arm, hat_bars, record  # noqa: E402


# ── the little of 3-D arithmetic the directions need ─────────────────────────
URDF = os.path.join(_REPO, "physical_ai_tools", "physical_ai_manager", "public", "v1-urdf", "v1.urdf")


def add(a, b):
    return [x + y for x, y in zip(a, b)]


def apply(m, v):
    return [sum(m[i][k] * v[k] for k in range(3)) for i in range(3)]


def times(a, b):
    return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]


def about(axis, angle):
    x, y, z = axis
    c, s = math.cos(angle), math.sin(angle)
    d = 1 - c
    return [[c + x * x * d, x * y * d - z * s, x * z * d + y * s], [y * x * d + z * s, c + y * y * d, y * z * d - x * s],
            [z * x * d - y * s, z * y * d + x * s, c + z * z * d]]


def from_rpy(rpy):
    return times(times(about((0, 0, 1), rpy[2]), about((0, 1, 0), rpy[1])), about((1, 0, 0), rpy[0]))


class SimClock:
    """The host's clock on the board's time line."""

    def __init__(self, sb):
        self._clock = sb.host_clock()

    def now(self):
        return self._clock.monotonic_ns() / 1e9

    def sleep(self, seconds):
        self._clock.sleep(seconds)


class SlowPort(S.SoftBoardSerial):
    """A link with a way of ``down``/``up`` µs (each a function of nothing, so it may jitter); order is kept."""

    def __init__(self, sb, down, up):
        super().__init__(sb)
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


class CablePort(S.SoftBoardSerial):
    """A port whose cable is pulled when the test says so: every call fails from then on, as pyserial's do."""

    def __init__(self, sb, cable):
        super().__init__(sb)
        self.cable = cable
        if cable["out"]:
            raise OSError("no such port")

    def _check(self):
        if not self.cable["out"] and self.sb.now_us >= self.cable["pull_at"]:
            self.cable["out"] = True
        if self.cable["out"]:
            raise OSError("the device was removed")

    def write(self, data):
        self._check()
        return super().write(data)

    def read(self, size=1):
        self._check()
        return super().read(size)


# A pyserial for ``socket://`` alone, for the processes of ``Killed``: the bench's own open runs unchanged.
FAKE_PYSERIAL = '''
import select, socket

class _Port:
    def __init__(self, url):
        host, port = url[len("socket://"):].split(":")
        self.address, self.timeout, self.sock = (host, int(port)), None, None
    def open(self):
        self.sock = socket.create_connection(self.address)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.data = b""
    def _take(self, wait):
        if select.select([self.sock], [], [], wait)[0]:
            got = self.sock.recv(65536)
            if not got:
                raise OSError("the device was removed")
            self.data += got
    @property
    def in_waiting(self):
        self._take(0)
        return len(self.data)
    def read(self, size=1):
        if len(self.data) < size:
            self._take(self.timeout)
        out, self.data = self.data[:size], self.data[size:]
        return out
    def write(self, data):
        self.sock.sendall(data)
        return len(data)
    def close(self):
        self.sock.close()

def serial_for_url(url, do_not_open=True):
    return _Port(url)
'''


class Served:
    """A soft board that lives on the wall clock and serves whoever holds its port, host after host."""

    def __init__(self, sb_of_bus):
        self.clock = PacedClock()
        self.sb = sb_of_bus(fs.v1_arm(present=HOME, clock=self.clock))
        self.port = WallPort(self.sb, timeout=0.001)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.url = "socket://127.0.0.1:%d" % self.server.getsockname()[1]
        self.server.settimeout(0)
        self.stopping = False
        self.thread = threading.Thread(target=self._serve, name="served-board")
        self.thread.start()

    def _serve(self):
        host = None
        while not self.stopping:
            data = self.port.read(65536)
            try:
                if host is None:
                    host, _ = self.server.accept()
                    host.settimeout(0)
                if data:
                    host.sendall(data)
                got = host.recv(65536)
                if not got:
                    raise ConnectionResetError
                self.port.write(got)
            except BlockingIOError:
                pass
            except OSError:
                host = host.close()
        if host is not None:
            host.close()

    def close(self):
        self.stopping = True
        self.thread.join(10)
        self.server.close()


# The write of one servo's goal block (kernel.c::write_goals), whose every byte a broken board may get wrong.
PUT = ("        bp_fbus_put_le16(&b[1], (uint16_t)tick);\n        bp_fbus_put_le16(&b[3], 0);\n"
       "        bp_fbus_put_le16(&b[5], (uint16_t)BP_GOAL_SPEED_CAP_STEPS);\n")
NEVER_WRITTEN = [("kernel.c", "        if (!(mask & (1u << j))) continue;\n        tick = exempt",
                  "        if (!(mask & (1u << j)) || (j == 4u && !exempt)) {\n            k->goal[j] = goal[j];\n"
                  "            continue;\n        }\n        tick = exempt")]
ROW = "    return bp_div_rha((int64_t)q * MILLION + (int64_t)v_ff * age, MILLION);"


def swapped(a, b):
    """Two joints (0 to 5) mixed up in the goals the board writes."""
    return [("kernel.c", PUT, PUT.replace("(uint16_t)tick)",
                                          f"(uint16_t)(j == {a}u ? goal[{b}] : j == {b}u ? goal[{a}] : tick))"))]


def in_the_reading_too(a, b):
    """The same two mixed up in the positions it reads: then the board's word agrees with itself."""
    return [*swapped(a, b), ("kernel.c", "        const bp_bus_reply_t *got = &r[j];\n",
                             f"        const bp_bus_reply_t *got = &r[j == {a}u ? {b}u : j == {b}u ? {a}u : j];\n")]


class BenchCase(unittest.TestCase):
    def board(self, bus=None, *, core=None, variant=S.PROD, **kw):
        hostbuild.need_compiler(self)
        sb = S.SoftBoard(bus or fs.v1_arm(present=(2100, 2500, 2400, 2000, 2048, 2300)), variant=variant,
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

    def bench(self, program, sb, args, *, port=None, answer=lambda prompt: "", **kw):
        """The program's own run on ``sb``: (verdict, the record or None, what it said)."""
        said, asked = [], []

        def ask(prompt):
            asked.append(prompt)
            return answer(prompt)

        arm = hat_arm.HatArm(port or (lambda: S.SoftBoardSerial(sb)), clock=SimClock(sb), say=said.append)
        with arm:
            try:
                verdict = program.run(arm, args, "2026-12-23T00:00:00Z", ask=ask, **kw)
            except hat_arm.BenchStop as stop:
                return "stopped", str(stop), said
        self.asked = asked
        folders = [os.path.join(args.records_dir, n) for n in os.listdir(args.records_dir) if not n.startswith("_")]
        self.assertEqual(len(folders), 1)
        self.assertEqual(record.verify_record_folder(folders[0]), [])
        with open(os.path.join(folders[0], "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        doc["folder"] = folders[0]
        return verdict, doc, said


class B4(BenchCase):
    SOME = ("glide:suspend-0.2", "glide:suspend-2.0", "replay:suspend-0.5", "replay:suspend-2.0", "setpoint")

    def run_b4(self, sb, cases=SOME, **kw):
        verdict, doc, said = self.bench(b4, sb, self.args(cases=list(cases)), **kw)
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"], said, doc

    def test_the_board_as_it_is(self):
        verdict, summary, said, doc = self.run_b4(self.board())
        self.assertEqual(summary["failures"], [])
        self.assertEqual(verdict, "no_bar", "not every case ran, so this is no pass")
        self.assertEqual(sorted(summary["not_run"]), sorted(set(b4.CASES) - set(self.SOME)))
        for case in ("glide:suspend-2.0", "replay:suspend-2.0"):
            stop = summary["cases"][case]
            self.assertGreater(stop["speed_ticks_s"], 300, "the stop fell into a motion")
            self.assertTrue(1_000_000 <= stop["delay_us"] <= 1_010_000, stop)
        self.assertEqual(len(self.asked), 2, "before the arm moves, and before it falls limp")
        self.assertEqual(doc["firmware"]["variant"], "prod")
        with gzip.open(os.path.join(doc["folder"], "raw", "ring.csv.gz"), "rt", encoding="utf-8") as fh:
            header = fh.readline().strip().split(",")
            first = dict(zip(header, fh.readline().strip().split(",")))
        self.assertEqual(header, hat_arm.STATE_HEADER)
        self.assertAlmostEqual(float(first["pos_rad_id2"]), (int(first["pos_tick_id2"]) - 2048) * 0.0015339808, places=4)

    def test_the_arm_is_left_limp_only_after_the_answer(self):
        sb = self.board()
        seen = []
        self.run_b4(sb, ["glide:suspend-0.2"], answer=lambda prompt: seen.append(sb.view()["torque_mask"]) or "")
        self.assertEqual(seen, [0, 0x3F])
        self.assertEqual(sb.view()["torque_mask"], 0)

    def test_a_real_links_delays_are_no_failure(self):
        draw = random.Random(4)
        jitter = lambda: draw.randrange(900, 1_600)           # noqa: E731 - each way
        sb = self.board()
        verdict, summary, _said, _doc = self.run_b4(sb, port=lambda: SlowPort(sb, jitter, jitter))
        self.assertEqual(summary["failures"], [])
        self.assertGreater(summary["jitter_us"], 100)

    def test_a_link_too_unsteady_to_judge_ten_milliseconds_is_refused(self):
        draw = random.Random(4)
        jitter = lambda: draw.randrange(1_000, 9_000)         # noqa: E731
        sb = self.board()
        verdict, why, _said = self.bench(b4, sb, self.args(cases=list(self.SOME)), port=lambda: SlowPort(sb, jitter, jitter))
        self.assertEqual(verdict, "stopped")
        self.assertIn("jitters", why)

    # case, the fault planted in core/, the failure that must be named
    BROKEN = {
        "it never stops": ("glide:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                                   "#define BP_T_LINK_US 9000000")], "no link_lost"),
        "it stops 20 ms late": ("glide:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                                       "#define BP_T_LINK_US 1020000")], "s after the last heartbeat"),
        "it stops 12 ms late": ("glide:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                                       "#define BP_T_LINK_US 1012100")], "s after the last heartbeat"),
        "it brakes a tenth too softly": ("replay:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_A_STOP_TICKS_S2 5000",
                                                               "#define BP_A_STOP_TICKS_S2 4500")], "the hold came"),
        "it does not brake": ("glide:suspend-2.0", [("kernel.c",
            "        path_decel(k);\n        event(k, BP_CODE_LINK_LOST",
            "        hold(k, HOLD_COMMANDED);\n        event(k, BP_CODE_LINK_LOST")], "no braking"),
        "joint 5 never gets a goal": ("replay:suspend-0.5", NEVER_WRITTEN, "joint 5 lags its goal"),
        "joint 5 never gets a goal, before a stop": ("replay:suspend-2.0", NEVER_WRITTEN, "joint 5 "),
        "joints 1 and 5 are mixed up": ("glide:suspend-0.5", swapped(0, 4), "joint 1 lags its goal"),
        "a row is not interpolated": ("setpoint", [("generator.c", ROW, "    (void)v_ff;\n    (void)age;\n    return q;")],
                                      "goals lay beside their row"),
        "it stops 25 ms early": ("replay:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                                         "#define BP_T_LINK_US 975000")], "s after the last heartbeat"),
        "it stops for a short silence": ("glide:suspend-0.5", [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                                                "#define BP_T_LINK_US 400000")], "less than a second latched"),
        "it brakes at half the rate": ("glide:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_A_STOP_TICKS_S2 5000",
                                                              "#define BP_A_STOP_TICKS_S2 2500")], "the hold came"),
        "it only latches and drives on": ("glide:suspend-2.0", [("kernel.c",
            "        path_decel(k);\n        event(k, BP_CODE_LINK_LOST", "        event(k, BP_CODE_LINK_LOST")], "the hold came"),
        "it creeps after the hold": ("glide:suspend-2.0", [("kernel.c",
            "    bp_exec_note(&k->exec, k->goal, k->board_us);\n",
            "    if (k->latch) {\n        k->held[0]++;\n        k->one_shot = 1;\n    }\n"
            "    bp_exec_note(&k->exec, k->goal, k->board_us);\n")], "changed after the hold"),
        "it lets a joint go": ("glide:suspend-2.0", [("kernel.c",
            "        path_decel(k);\n        event(k, BP_CODE_LINK_LOST",
            "        path_decel(k);\n        k->torque_mask = 0x3E;\n        event(k, BP_CODE_LINK_LOST")], "a servo let go"),
        "it takes a motion under the latch": ("glide:suspend-2.0", [("kernel.c",
            "    if (k->latch & L_DEFINED) return BP_CODE_LATCHED;\n", "")], "before the latch was cleared"),
        "a silent host slows the path": ("glide:suspend-0.5", [("kernel.c",
            "        uint8_t f = bp_exec_cycle(&k->exec, k->board_us, g);\n",
            "        uint8_t f = bp_exec_cycle(&k->exec, k->board_us -\n"
            "            (k->board_us - k->watch.last_hb_us > 200000 ? 20000 : 0), g);\n")], "beside the path"),
        "SETPOINT gives up without rows": ("setpoint", [("kernel.c", "    } else if (stream && k->state == S_TELEOP) {",
            "    } else if (stream && mode_state(k->state)) {")], "left SETPOINT"),
        "the goal drifts in SETPOINT": ("setpoint", [("generator.c",
            "            goal[j] = clamp_w(j, bp_gen_row_goal(in->frame.tick[j], in->frame.v_ff[j], in->frame.span_us, age));\n",
            "            goal[j] = clamp_w(j, bp_gen_row_goal(in->frame.tick[j], in->frame.v_ff[j], in->frame.span_us, age));\n"
            "        else if (g->mode == BP_MODE_SETPOINT)\n"
            "            goal[j] = in->frame.tick[j] + (int32_t)(age / 1000000);\n")], "changed in the gap"),
    }

    def test_every_broken_board_fails_and_is_named(self):
        cores = self.broken_cores([fault for _case, fault, _says in self.BROKEN.values()])
        for (name, (case, _fault, says)), core in zip(self.BROKEN.items(), cores):
            with self.subTest(board=name):
                verdict, summary, _said, _doc = self.run_b4(self.board(core=core), [case])
                self.assertEqual(verdict, "fail")
                self.assertIn(says, " ".join(summary["failures"]))

    def test_an_arm_that_moves_after_its_hold_fails(self):
        """The board does right and the arm does not: something turns the held joint."""
        sb = self.board()
        calm = sb.host_clock().sleep

        def pushed(seconds):
            calm(seconds)
            if seconds >= 2.0:
                sb.bus.move_by(1, 40)
        clock = SimClock(sb)
        clock.sleep = pushed
        arm = hat_arm.HatArm(lambda: S.SoftBoardSerial(sb), clock=clock, say=lambda _t: None)
        with arm:
            args = self.args(cases=["glide:suspend-2.0"])
            verdict = b4.run(arm, args, "2026-12-23T00:00:00Z", ask=lambda _p: "")
        with open(os.path.join(args.records_dir, os.listdir(args.records_dir)[0], "record.json"), encoding="utf-8") as fh:
            self.assertIn("ticks after it held", " ".join(json.load(fh)["summary"]["failures"]))
        self.assertEqual(verdict, "fail")

    def test_the_cable_is_pulled(self):
        sb = self.board()
        cable = {"out": False, "pull_at": 1 << 62}

        def answer(prompt):
            if "pull the HAT" in prompt:
                cable["pull_at"] = sb.now_us + cable["after_us"]
            elif "Plug the cable" in prompt:
                sb.advance(2_500_000)
                cable.update(out=False, pull_at=1 << 62)
            return ""

        for after_us, verdict, why in ((700_000, "no_bar", None), (2_900_000, "no_bar", "pulled too late"),
                                       (60_000_000, "no_bar", "not pulled")):
            with self.subTest(pulled_after_us=after_us):
                cable["after_us"] = after_us
                got, summary, _said, _doc = self.run_b4(sb, ["glide:unplug"], port=lambda: CablePort(sb, cable), answer=answer)
                self.assertEqual((got, summary["failures"]), (verdict, []))
                self.assertIn(why or "", summary["not_run"].get("glide:unplug", ""))
                self.assertEqual(summary["cases"]["glide:unplug"].get("stopped", False), why is None)

    def test_the_other_images_are_refused(self):
        verdict, why, _said = self.bench(b4, self.board(variant=S.BENCH), self.args(cases=["setpoint"]))
        self.assertEqual((verdict, "prod" in why), ("stopped", True))

    def test_a_hole_in_the_boards_memory_is_not_judged(self):
        items = [{"board_us": 10_000 * k, "latch_mask": 8 if k >= 100 else 0} for k in range(160) if k != 140]
        items = [dict(f, latch_mask=hat_arm.LATCH["link_lost"] if f["latch_mask"] else 0) for f in items]
        self.assertEqual(b4.judge_stop(items, [0], 0, [0.0] * 6)[1],
                         ["the board's memory has a hole: the run cannot be judged"])


class B5(BenchCase):
    def run_b5(self, sb, **kw):
        verdict, doc, _said = self.bench(b5, sb, self.args(), **kw)
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"]

    def test_the_board_as_it_is_under_either_servo_planner(self):
        for planner, variant, tracker in (("vc", S.PROD, False), ("none", S.BENCH, True)):
            with self.subTest(planner=planner, tracker=tracker):
                verdict, summary = self.run_b5(self.board(fs.v1_arm(present=HOME, planner=planner), variant=variant,
                                                          tracker=tracker))
                self.assertEqual((verdict, summary["failures"]), ("pass", []))
                self.assertEqual(max(summary["cases"]["replay:500"]["p99_ratio"]), 1.0)
                self.assertGreater(max(summary["cases"]["stream:500"]["p99_ratio"]), 1.5,
                                   "why the whole run's ratio is recorded and not judged")

    BROKEN = {
        "a silent host slows the replay": ([("kernel.c", "        uint8_t f = bp_exec_cycle(&k->exec, k->board_us, g);\n",
            "        static int64_t late;\n"
            "        uint8_t f = bp_exec_cycle(&k->exec, k->board_us - (late += k->board_us - k->watch.last_hb_us > 150000 ?"
            " 9000 : 0), g);\n")], ["replay:500: a goal lay"]),
        "a late row runs on": ([("generator.c", "    if (age > (int64_t)span_us) age = (int64_t)span_us;\n",
                                 "    if (age > (int64_t)span_us * 9) age = (int64_t)span_us;\n")], ["the goal moved on"]),
        "a late row snaps back": ([("generator.c", "    if (age > (int64_t)span_us) age = (int64_t)span_us;\n",
                                    "    if (age > (int64_t)span_us) age = 0;\n")], ["swung back"]),
        "half a second is a lost link": ([("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                           "#define BP_T_LINK_US 450000")], ["replay:500: a latch", "stream:500: a latch"]),
        "joint 5 never gets a goal": (NEVER_WRITTEN, ["replay:0: joint 5 lags its goal", "stream:0: joint 5 lags its goal"]),
        "a row is not interpolated": ([("generator.c", ROW, "    (void)v_ff;\n    (void)age;\n    return q;")],
                                      ["stream:0: ", "goals lay beside their row"]),
        "a row runs at twice its slope": ([("generator.c", ROW, ROW.replace("v_ff * age", "v_ff * 2 * age"))],
                                          ["stream:0: ", "goals lay beside their row"]),
        "a late row leaves the servos slow": ([("kernel.c",
            "        accel = k->state == S_TELEOP ? BP_ACCELERATION_TELEOP : BP_ACCELERATION_SETPOINT;\n",
            "        static uint8_t slow;\n        if (k->inbox.has_frame && k->board_us - k->inbox.arrival_us > 90000)"
            " slow = 1;\n        accel = slow ? 4 : BP_ACCELERATION_SETPOINT;\n")], ["times the one without a stall"]),
    }

    def test_every_broken_board_fails_and_is_named(self):
        cores = self.broken_cores([fault for fault, _says in self.BROKEN.values()])
        for (name, (_fault, says)), core in zip(self.BROKEN.items(), cores):
            with self.subTest(board=name):
                with mock.patch.object(b5, "CASES", ("replay:0", "replay:500", "stream:0", "stream:500")):
                    verdict, summary = self.run_b5(self.board(core=core))
                self.assertEqual(verdict, "fail")
                for sentence in says:
                    self.assertIn(sentence, " ".join(summary["failures"]))


class B10(BenchCase):
    """The operator's hand is the ``answer``: it turns the limp joint to the tick the test says, and back."""

    def hand(self, sb, parks_at=4080):
        def answer(prompt):
            if "+180° stop" in prompt:
                sid = int(prompt.split("joint ")[1][0])
                for other, tick in zip((2, 3), HOME[1:3]):
                    sb.bus.move_by(other, (parks_at if other == sid else tick) - sb.bus.servo(other).present())
            elif "Turn the joint back" in prompt:
                for sid, tick in zip((2, 3), HOME[1:3]):
                    sb.bus.move_by(sid, tick - sb.bus.servo(sid).present())
            return ""
        return answer

    def run_b10(self, sb, cases=b10.CASES, parks_at=4080):
        verdict, doc, _said = self.bench(b10, sb, self.args(cases=list(cases)), answer=self.hand(sb, parks_at))
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"]

    def test_the_board_as_it_is_under_either_servo_planner(self):
        for planner in ("vc", "none"):
            with self.subTest(planner=planner):
                sb = self.board(fs.v1_arm(present=HOME, planner=planner))
                verdict, summary = self.run_b10(sb)
                self.assertEqual((verdict, summary["failures"]), ("pass", []))
                cases = summary["cases"]
                self.assertEqual((cases["edge-2"]["detail"], cases["edge-3"]["detail"]), (0b10, 0b100))
                self.assertEqual(cases["clamp"]["farthest_goal_tick"], 3967)
                self.assertGreater(cases[b10.CASES[-1]]["peak_speed_ticks_s"], 2000, "the last run came near the cap")
                self.assertEqual(sb.view()["torque_mask"], 0)

    def test_the_first_tick_the_driver_refuses_and_the_last_it_takes(self):
        verdict, summary = self.run_b10(self.board(fs.v1_arm(present=HOME)), ["edge-2"], parks_at=4056)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertEqual(summary["cases"]["edge-2"]["tick"], 4056)
        verdict, summary = self.run_b10(self.board(fs.v1_arm(present=HOME)), ["edge-3"], parks_at=4055)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []), "a stop before the edge: nothing to judge")
        self.assertIn("4055 only", summary["not_run"]["edge-3"])

    BROKEN = {
        "it energises at the edge": ("edge-3", [("generated/bp_arm_spec.h", "#define BP_EDGE_REFUSE_MARGIN_TICKS 40",
                                                  "#define BP_EDGE_REFUSE_MARGIN_TICKS 12")], "the board answered ok"),
        "it names another joint": ("edge-2", [("kernel.c",
            "        *detail = bp_edge_refusal(present, k->torque_mask, bus_fault_at_start);\n",
            "        *detail = (uint16_t)(bp_edge_refusal(present, k->torque_mask, bus_fault_at_start) << 1);\n")],
            "the driver names"),
        "it writes goals up to the edge": ("clamp", [("generated/bp_arm_spec.h", "#define BP_GOAL_EDGE_MARGIN_TICKS 128",
                                                       "#define BP_GOAL_EDGE_MARGIN_TICKS 0")], "beyond the driver's clamp"),
        "it writes more than it says": ("clamp", [("kernel.c", PUT, PUT.replace("(uint16_t)tick)",
            "(uint16_t)(tick == BP_TICKS_PER_REV - 1 - BP_GOAL_EDGE_MARGIN_TICKS ? tick + 90 : tick))"))], "joint 3 rests 8"),
        "it clamps too early": ("clamp", [("generated/bp_arm_spec.h", "#define BP_GOAL_EDGE_MARGIN_TICKS 128",
                                            "#define BP_GOAL_EDGE_MARGIN_TICKS 130")], "beside the path the driver"),
    }

    def test_every_broken_board_fails_and_is_named(self):
        cores = self.broken_cores([fault for _case, fault, _says in self.BROKEN.values()])
        for (name, (case, _fault, says)), core in zip(self.BROKEN.items(), cores):
            with self.subTest(board=name):
                sb = self.board(fs.v1_arm(present=HOME), core=core)
                verdict, summary = self.run_b10(sb, [case])
                self.assertEqual(verdict, "fail")
                self.assertIn(says, " ".join(summary["failures"]))
                self.assertEqual(sb.view()["torque_mask"], 0, "an arm energised at the edge is switched off at once")

    def test_a_joint_past_the_end_of_its_map_is_told_so_and_in_degrees(self):
        """4095 is followed by 0, 1, 2 …. Up to 39 ticks past the end the board refuses, as the driver does; further on both
        would take the torque-on and the joint would turn half a turn, so the program fails and never asks for it."""
        for past, answer in ((1, "edge"), (39, "edge"), (41, "not asked"), (200, "not asked")):
            with self.subTest(ticks_past=past):
                sb = self.board(fs.v1_arm(present=HOME))
                before = len(sb.bus.write_log)
                verdict, summary = self.run_b10(sb, ["edge-2"], parks_at=4095 + past)
                case = summary["cases"]["edge-2"]
                self.assertEqual((case["answer"], case["tick"]), (answer, past - 1))
                self.assertAlmostEqual(case["degrees_past_the_end"], past * 360 / 4096, delta=0.06)
                self.assertNotIn("before the edge", " ".join(summary["not_run"].values()))
                if answer == "edge":
                    self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                else:
                    self.assertEqual(verdict, "fail")
                    self.assertIn(f"{past * 360 / 4096:.1f} degrees past the end of its map: the torque-on guard does not cover",
                                  " ".join(summary["failures"]))
                torqued = [w for w in sb.bus.write_log[before:] if w.addr == 40 and w.data[:1] == b"\x01"]
                self.assertTrue(all(abs(w.t_us - torqued[0].t_us) < 10_000 for w in torqued), "one torque-on, after it lay right")

    def test_no_program_energises_a_joint_that_is_past_the_end(self):
        sb = self.board(fs.v1_arm(present=HOME))
        sb.bus.move_by(3, 4096 + 120 - sb.bus.servo(3).present())
        before = len(sb.bus.write_log)
        verdict, why, _said = self.bench(b4, sb, self.args(cases=["glide:suspend-0.2"]))
        self.assertEqual(verdict, "stopped")
        self.assertIn("joint 3 stands 10.6 degrees past the end of its position map", why)
        self.assertEqual(sb.bus.write_log[before:], [])

    def test_an_arm_that_runs_through_the_end_of_the_map_fails(self):
        """The simulator's heaviest joint under a servo without a planner: at the speed cap it overshoots tick 4095, and
        a servo then turns the long way round."""
        sb = self.board(fs.v1_arm(present=HOME, planner="none", heavy=True))
        verdict, summary = self.run_b10(sb, [b10.CASES[-1]])
        self.assertEqual(verdict, "fail")
        self.assertIn("past the END OF ITS MAP", " ".join(summary["failures"]))
        # and one that is thrown past it and stays there, as the servo reads it: 4075, 27, 54, … 170
        path = [(0, [2048] * 6), (1_000_000, [2048, 2048, 3967, 2048, 2048, 2048])]
        items = []
        for k in range(300):
            goal = b4.path_goal(path, k * 10_000)
            pos = list(goal)
            if k > 101:
                pos[2] = min(3967 + 27 * (k - 101), 4096 + 170) % 4096
            items.append({"board_us": k * 10_000, "kernel_state": S.STATE["moving"] if k < 101 else S.STATE["hold"],
                          "goal": goal, "pos": pos})
        numbers, failures = b10.judge_path(items, path, 3967)
        self.assertEqual((numbers["farthest_tick"], numbers["rests_at_tick"]), (4266, 4266))
        self.assertIn("15.0 degrees past the END OF ITS MAP", " ".join(failures))

    def test_an_arm_that_runs_past_the_margin_fails(self):
        path = [(0, [2048] * 6), (1_000_000, [2048, 2048, 3967, 2048, 2048, 2048])]
        items = []
        for k in range(300):
            goal = b4.path_goal(path, k * 10_000)
            pos = list(goal)
            pos[2] += 127 * (k < 130) + (k == 105)
            items.append({"board_us": k * 10_000, "kernel_state": S.STATE["moving"] if k < 101 else S.STATE["hold"],
                          "goal": goal, "pos": pos})
        self.assertIn("128 ticks past its goal", " ".join(b10.judge_path(items, path, 3967)[1]))
        items[105]["pos"][2] -= 1
        self.assertEqual(b10.judge_path(items, path, 3967)[1], [])


class NoBus:
    """What the board has while SW1 stands in its other position: a line nobody answers on."""

    def __init__(self, bus):
        self.clock = bus.clock

    def send(self, _data, drop_stale=True):
        return 0

    def recv(self, _n, deadline_us):
        self.clock.advance_to(deadline_us)
        return b"", None


class Rig:
    """The board, its keys, its plugs, its switch and the operator's hands and eyes: a prompt sets hands to work
    ``after_us`` from then, and what the eyes say is what the simulated servos did, never what the board reports."""

    def __init__(self, case, core=None):
        self.case, self.core = case, core
        self.bus = fs.v1_arm(present=HOME)
        self.sb = case.board(self.bus, core=core)
        self.plan = []                 # [(clock µs, what the hand does)]
        self.rom = False               # the ROM's download mode: nobody answers
        self.keep_down = True
        self.sleepy = False            # an operator who does nothing
        self.fragile, self.reset_at = False, 0
        self.refuses_unsigned = False
        self.wrong = fs.factory_servo(6, raw=2635)
        self.lazy_eyes = None          # what an operator says who does not look
        self.reboots = False           # a firmware that has REBOOT
        self.turns_the_base_by = 340
        for sid, celsius in zip(range(1, 7), (31, 38, 41, 33, 30, 29)):
            self.bus.set_temperature(sid, celsius)

    @property
    def clock(self):
        return self.bus.clock

    def port(self):
        rig = self

        class Port(S.SoftBoardSerial):
            dtr = property(lambda self: rig.sb.io0_low, lambda self, low: setattr(rig.sb, "io0_low", bool(low)))
            rts = property(lambda self: False, lambda self, on: rig.reset() if on else None)

            def __init__(self):
                object.__setattr__(self, "timeout", 0.2)
                self.sb, self.is_open, self.port, self.baudrate = rig.sb, True, "rig", 2_000_000

            def read(self, size=1):
                self.sb = rig.sb
                rig.work()
                if rig.rom:
                    rig.clock.advance(int(self.timeout * 1e6))
                    return b""
                return super().read(size)

            def write(self, data):
                self.sb = rig.sb
                if rig.fragile and rig.clock.now_us - rig.reset_at < 200_000:
                    rig.rom = True     # the image crashes when it is spoken to while it starts
                if rig.reboots and rig.reboot_ordered(bytes(data)):
                    return len(data)
                return len(data) if rig.rom else super().write(data)

        return Port()

    def work(self):
        while self.plan and self.plan[0][0] <= self.clock.now_us:
            self.plan.pop(0)[1]()

    def reset(self):
        self.rom, self.reset_at = False, self.clock.now_us
        self.sb.io0_low = False
        self.sb.reset(1)

    def reboot_ordered(self, data):
        """The update package's REBOOT, which this firmware does not have yet: its answer, then a software reset."""
        try:
            packet = frame.decode_frame(data.strip(b"\x00"))
        except frame.FrameError:
            return False
        if packet.type != G.TYPE_REBOOT:
            return False
        _name, fields = unpack(packet)
        self.sb._unread += frame.encode_frame(pack("ACK", {"cmd_id": fields["cmd_id"], "result": 0, "detail": 0}, 1))
        self.plan.append((self.clock.now_us + 50_000, lambda: self.sb.reset(3)))
        return True

    def flash(self, variant):
        self.rom = self.refuses_unsigned and variant != S.PROD
        self.sb = self.case.board(self.bus, core=self.core, variant=variant)

    def power(self, on, ids=(1, 2, 3, 4, 5, 6)):
        for sid in ids:
            if on:
                self.bus.servo(sid).power_on()
            self.bus.set_silent(sid, not on)

    def sw1(self, to_the_socket):
        self.sb.bus = NoBus(self.bus) if to_the_socket else self.bus

    def servo_bus(self):
        """The HAT's servo socket: it reaches the servos only while SW1 stands there."""
        bus = self.bus if isinstance(self.sb.bus, NoBus) else fs.SimBus(self.clock)
        return bench_bus.open_bus("sim", fb=driver_ast.load_bus(self.clock.time_module()),
                                  serial_factory=bus.serial_factory())

    def looks(self, prompt):
        """What the operator sees and feels, and the letter or number he types."""
        at = [self.bus.servo(sid).p for sid in range(1, 7)]
        if "Which joint moved" in prompt:
            moved = [k for k in range(6) if abs(at[k] - self.seen[k]) > 30]
            self.moved = moved[0] if len(moved) == 1 else None
            return "0" if self.moved is None else str(self.moved + 1)
        if "Which way" in prompt:
            if self.moved is None:
                return ""
            sign, way, other = hil.WAYS[self.moved]
            saw = way if (at[self.moved] - self.seen[self.moved]) * sign > 0 else other
            return "a" if f"a) {saw}" in prompt else "b" if f"b) {saw}" in prompt else ""
        soft = [self.bus.torque(sid) == 0 for sid in range(1, 7)]
        if "the claw by hand" in prompt:
            return "y" if soft == [False] * 5 + [True] else "n"
        return "y" if all(soft) else "n"

    def swap(self, servo):
        """Another servo at the end of the chain (id 6 when the arm's own or a prepared one)."""
        self.power(False)
        self.bus.servos[-1], old = servo, self.bus.servos[-1]
        self.power(True)
        self.reset()
        return old

    def hand(self, prompt):
        def later(us, act):
            self.plan.append((self.clock.now_us + us, act))
        if "The board noticed nothing" in prompt:
            return "n" if self.sleepy else "y"
        if "Which" in prompt or "(y/n)" in prompt:
            return self.looks(prompt) if self.lazy_eyes is None else self.lazy_eyes
        if self.sleepy:
            return ""
        if "ONE joint moves" in prompt:
            self.seen = [self.bus.servo(sid).p for sid in range(1, 7)]
        elif "set-up position" in prompt:
            self.sw1(True)
        elif "SW1 back" in prompt:
            self.sw1(False)
        elif "on its base" in prompt:
            self.bus.move_by(1, self.turns_the_base_by)
        elif "Tap the RESET key" in prompt:
            later(1_500_000, self.reset)
        elif "tap RESET, then let BOOT go" in prompt:
            self.rom = True
        elif "press the RESET key once" in prompt:
            self.power(False)
            self.clock.advance(100_000)
            self.power(True)
            self.reset()
        elif "Press the BOOT key" in prompt:
            later(1_500_000, lambda: setattr(self.sb, "io0_low", True))
            if not self.keep_down:
                later(1_700_000, lambda: setattr(self.sb, "io0_low", False))
        elif "Let the BOOT key go" in prompt:
            self.sb.io0_low = False
        elif "build/diag" in prompt:
            self.flash(hat_arm.G.VARIANT_DIAG)
        elif "build/prod" in prompt:
            self.flash(S.PROD)
        elif "in the claw's place" in prompt:
            self.own = self.swap(self.wrong)
        elif "own servo back" in prompt:
            self.swap(self.own)
        elif "pull the claw's cable" in prompt:
            later(800_000, lambda: self.power(False, (6,)))
        elif "Plug the cable back in" in prompt:
            self.power(True, (6,))
        elif "it falls" in prompt:
            self.power(False)
            self.sb.advance(3_000_000)
            self.power(True)
        return ""


class Hil(BenchCase):
    LIMP = ("boot-is-limp", "no-probe-ack", "probe-while-booting", "diag-unsigned", "spare-servo")
    STANDING = tuple(hil.ITEMS)[tuple(hil.ITEMS).index("one-joint-at-a-time"):-2]

    def run_hil(self, rig, items):
        verdict, doc, said = self.bench(hil, rig.sb, self.args(items=list(items), servo_port="sim"), port=rig.port,
                                        answer=rig.hand, servo_bus=rig.servo_bus)
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"], said

    def check(self, rig, items):
        verdict, summary, _said = self.run_hil(rig, items)
        self.assertEqual(summary["failures"], [])
        self.assertEqual(verdict, "no_bar", "three items wait for another package: no pass yet")
        for item in items:
            self.assertNotIn(item, summary["not_run"], summary["not_run"].get(item))
        return summary["cases"]

    def test_the_board_as_it_is_with_the_arm_limp(self):
        self.check(Rig(self), self.LIMP)
        rig = Rig(self)
        rig.wrong = fs.provisioned_servo(6, 5, present=2635)
        rig.wrong.reg[16] = rig.wrong.reg[17] = rig.wrong.eeprom[16] = rig.wrong.eeprom[17] = 0
        self.assertEqual(self.check(rig, ["servo-without-torque"])["servo-without-torque"]["probe"], "max_torque")

    def test_the_board_as_it_is_with_the_arm_standing(self):
        cases = self.check(Rig(self), self.STANDING)
        self.assertGreater(cases["boot-key-glide"]["speed_ticks_s"], 100)
        self.assertLess(cases["cycle-time"]["max_cycle_us"], 5_000)
        self.assertEqual(cases["servo-cable"]["torque_mask"], 0x1F)

    EVERY_CYCLE = "    bp_exec_note(&k->exec, k->goal, k->board_us);\n"
    # item, one planted fault (file, its text, the replacement), the failure that must be named
    BROKEN = {
        "it comes back without its latch": ("reset-in-motion", "kernel.c", "    if (k->torque_mask) k->latch = (uint16_t)(k->latch | L_RESTART_HOLD); /* FX-C3b */\n",
                                            "", "not restart_hold alone"),
        "it comes back to another goal": ("reset-in-motion", "kernel.c", EVERY_CYCLE,
                                          EVERY_CYCLE + "    if (k->cycle == 20u) k->held[0] += 60;\n", "ticks from the last one, or changed"),
        "it is deaf to the BOOT key": ("boot-key-glide", "kernel.c", "    if (low) {\n        k->key_high = 0;",
                                       "    if (low == 7) {\n        k->key_high = 0;", "did not notice: press the BOOT key"),
        "it is deaf to DTR": ("dtr-alone", "kernel.c", "    if (low) {\n        k->key_high = 0;",
                              "    if (low == 7) {\n        k->key_high = 0;", "did not notice DTR alone"),
        "the key latches and the path goes on": ("boot-key-replay", "kernel.c",
            "    if (moving_state(k->state)) path_decel(k);\n    else if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /*",
            "    if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /*", "did not reach its hold"),
        "the key does not end teleop": ("boot-key-teleop", "kernel.c",
            "    else if (mode_state(k->state)) hold(k, HOLD_COMMANDED); /* no TELEOP_LOST / SETPOINT_LOST on top */\n",
            "\n", "did not reach its hold"),
        "the latch clears under the finger": ("boot-key-setpoint", "kernel.c",
            "    if ((mask & L_STOP_KEY) && (k->latch & L_STOP_KEY) && k->key_down) return BP_CODE_STOP_KEY_HELD;\n", "",
            "CLEAR_LATCH was answered ok"),
        "it is slow to see a silent servo": ("servo-cable", "generated/bp_arm_spec.h", "#define BP_READ_FAIL_STOP_US 1000000",
                                             "#define BP_READ_FAIL_STOP_US 1300000", "latched after 1.3"),
        "it believes in the servo that lost its power": ("servo-cable", "kernel.c", "    if (torque == 0) {\n",
                                                         "    if (torque == 77) {\n", "the servo lost its power, but"),
        "it takes the torque up again by itself": ("brown-out", "kernel.c", "        event(k, BP_CODE_BUS_OK, 0, 0, 0, 0, 0, 0);\n",
            "        event(k, BP_CODE_BUS_OK, 0, 0, 0, 0, 0, 0);\n        k->one_shot = 0;\n        k->torque_mask = 0x3F;\n"
            "        k->clear_bus_fault = 2;\n", "after the 12 V came back"),
        "it energises itself after a start": ("boot-is-limp", "kernel.c", EVERY_CYCLE,
                                              EVERY_CYCLE + "    if (k->cycle > 100u) k->torque_mask = 1;\n", "without a command"),
        "it needs longer than a cycle now and then": ("cycle-time", "kernel.c", EVERY_CYCLE,
            EVERY_CYCLE + "    if (k->cycle % 50u == 0u) {\n        bp_bus_reply_t r[N];\n        int n;\n"
            "        for (n = 0; n < 12; n++) bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, 6, k_ids, N, r);\n    }\n",
            "ran over their 10 ms"),
        "it answers STOP and goes on": ("stops-in-glide", "kernel.c",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n"
            "    if (moving_state(k->state) || mode_state(k->state)) return BP_RESULT_OK;\n", "hold-commanded: the arm went on"),
        "it answers STOP in a stream and goes on": ("stops-in-setpoint", "kernel.c",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n",
            "static uint16_t cmd_stop(bp_kernel_t *k, const bp_stop_t *c)\n{\n"
            "    if (moving_state(k->state) || mode_state(k->state)) return BP_RESULT_OK;\n", "path-decel: the arm went on"),
        "it answers MODE HOLD and goes on": ("stops-in-teleop", "kernel.c",
            "            hold(k, HOLD_COMMANDED); /* entry and exit change no goal */\n            return BP_RESULT_OK;\n",
            "            return BP_RESULT_OK;\n", "mode-hold: the arm began to stop 2004 ms after"),
        "a stop command jumps to the hold": ("stops-in-replay", "kernel.c",
            "        if (c->kind == BP_STOP_KIND_PATH_DECEL) path_decel(k);\n",
            "        if (c->kind == BP_STOP_KIND_PATH_DECEL) hold(k, HOLD_COMMANDED);\n", "path-decel: the hold came after 0 ms"),
        "nobody watches TELEOP's rows": ("teleop-without-rows", "generated/bp_arm_spec.h", "#define BP_T_STREAM_US 1000000",
                                          "#define BP_T_STREAM_US 60000000", "no teleop_lost"),
        "rows count as heartbeats": ("rows-without-heartbeats", "kernel.c",
            "        if (d->frame_us > k->watch.stream_ref_us) k->watch.stream_ref_us = d->frame_us;\n",
            "        if (d->frame_us > k->watch.stream_ref_us) k->watch.stream_ref_us = d->frame_us;\n"
            "        if (d->frame_us > k->watch.last_hb_us) k->watch.last_hb_us = d->frame_us;\n", "no setpoint_lost"),
        "the torque comes on without the seed": ("torque-on-in-place", "kernel.c",
            "    bp_bus_sync_write(k->hal, BP_REG_ACCELERATION, 7, k_ids, blocks, N);\n    /* (6)",
            "    (void)blocks;\n    /* (6)", "joint 1 moved"),
        "the key needs a quarter of a second": ("dtr-alone", "generated/bp_arm_spec.h",
            "#define BP_STOP_KEY_DEBOUNCE_CYCLES 3", "#define BP_STOP_KEY_DEBOUNCE_CYCLES 28", "ms to see the line"),
        "joints 2 and 3 are mixed up in the write": ("one-joint-at-a-time", *swapped(1, 2)[0], "joint 3's reading moved"),
        "joint 1 runs the other way, and reads so": ("one-joint-at-a-time", "kernel.c", PUT,
            PUT.replace("(uint16_t)tick)", "(uint16_t)(j == 0u ? 4096 - tick : tick))"), "should have moved so: clockwise"),
        "joint 2 is written 2 degrees off": ("servos-asked-directly", "kernel.c", PUT,
            PUT.replace("(uint16_t)tick)", "(uint16_t)(tick + (j == 1u ? 23 : 0)))"), "servo 2 holds goal 2449, 2426 was"),
        "servo 4 gets a tenth of the speed": ("servos-asked-directly", "kernel.c", PUT,
            PUT.replace("(uint16_t)BP_GOAL_SPEED_CAP_STEPS)", "(uint16_t)(j == 3u ? 300 : BP_GOAL_SPEED_CAP_STEPS))"),
            "servo 4 holds goal_speed 300"),
        "no speed cap is written": ("servos-asked-directly", "kernel.c", PUT,
            PUT.replace("(uint16_t)BP_GOAL_SPEED_CAP_STEPS", "(uint16_t)0"), "servo 1 holds goal_speed 0"),
        "joint 3 is reported 30 ticks beside": ("servos-asked-directly", "kernel.c",
            "        k->pos[j] = decode_tick(&got->data[0]);\n",
            "        k->pos[j] = decode_tick(&got->data[0]) + (j == 2u ? 30 : 0);\n", "servo 3 stands at"),
        "its temperatures stand still": ("servos-asked-directly", "health.c",
            "        s->temp_c = r.data[1]; ", "        s->temp_c = 25; ", "servo 2 is at 38 °C, the board reads 25"),
        "a limp claw is given goals": ("limp-claw", "kernel.c", "    case S_MIXED:\n    case S_LIMP: return BP_CODE_TORQUE_OFF;\n"
                                       "    case S_HOLD:\n    case S_MOVING:\n",
                                       "    case S_LIMP: return BP_CODE_TORQUE_OFF;\n    case S_MIXED: return BP_RESULT_OK;\n"
                                       "    case S_HOLD:\n    case S_MOVING:\n", "TRAJ was answered ok"),
        "it takes any servo": ("spare-servo", "probe.c", "    } else if (!r->arm.ok) {\n", "    } else if (0) {\n",
                               "the probe says ok"),
    }

    def test_every_broken_board_fails_and_is_named(self):
        cores = self.broken_cores([[fault] for _item, *fault, _says in self.BROKEN.values()])
        for (name, (item, *_fault, says)), core in zip(self.BROKEN.items(), cores):
            with self.subTest(board=name):
                verdict, summary, _said = self.run_hil(Rig(self, core=core), [item])
                self.assertEqual(verdict, "fail")
                self.assertIn(says, " ".join(summary["failures"]))

    def test_two_joints_mixed_up_in_the_writing_and_the_reading_are_seen_by_the_operator_alone(self):
        core = self.broken_cores([in_the_reading_too(0, 4)])[0]
        with mock.patch.object(b5, "CASES", ("replay:0", "stream:0")):
            verdict, doc, _said = self.bench(b5, self.board(fs.v1_arm(present=HOME), core=core), self.args())
        self.assertEqual((verdict, doc["summary"]["failures"]), ("pass", []), "by the board's word all is well")
        verdict, summary, _said = self.run_hil(Rig(self, core=core), ["one-joint-at-a-time", "servos-asked-directly"])
        self.assertEqual(verdict, "fail")
        self.assertIn("the board moved joint 1, the operator saw 5 move", " ".join(summary["failures"]))
        self.assertIn("servo 1 holds goal", " ".join(summary["failures"]))

    def test_the_idle_torque_off(self):
        """300 s, played in 5: the constant shortened in the board and in the program alike."""
        def idle_of(board_s):
            return self.broken_cores([[("generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000",
                                        f"#define BP_T_IDLE_TORQUE_OFF_US {int(board_s * 1e6)}")]])[0]

        with mock.patch.object(hil, "IDLE_US", 5_000_000):
            for board_s, says in ((5, None), (6.5, "went off after 6.5"), (60, "did not go off")):
                with self.subTest(board_s=board_s):
                    verdict, summary, _said = self.run_hil(Rig(self, core=idle_of(board_s)), ["idle-torque-off"])
                    if says is None:
                        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                    else:
                        self.assertEqual(verdict, "fail")
                        self.assertIn(says, " ".join(summary["failures"]))

    def test_the_idle_time_goes_on_across_a_restart(self):
        """The 300 s played in 9, on a board that has the REBOOT of the update package."""
        shorter = ("generated/bp_arm_spec.h", "#define BP_T_IDLE_TORQUE_OFF_US 300000000", "#define BP_T_IDLE_TORQUE_OFF_US 9000000")
        cases = {
            "as it is": ([], None),
            "the count begins again": ([("watchdog.c", "    if (keep == NULL || !outlived(reset_reason)) return 0;\n",
                                         "    (void)outlived;\n    (void)reset_reason;\n    if (keep != NULL) return 0;\n")], "the count began again"),
            "it falls at the restart": ([("watchdog.c", "    us = (int64_t)ms * 1000;\n", "    us = (int64_t)ms * 1000 * 100;\n")],
                                        "after the restart the arm no longer held"),
            "it falls a second early": ([("watchdog.c", "    us = (int64_t)ms * 1000;\n", "    us = (int64_t)ms * 1000 + 1000000;\n")],
                                        "fell EARLY, after 8."),
        }
        with mock.patch.object(hil, "IDLE_US", 9_000_000), mock.patch.object(hil, "BAR_RESTART_S", 0.5):
            for name, (edits, says) in cases.items():
                with self.subTest(board=name):
                    rig = Rig(self, core=self.broken_cores([[shorter, *edits]])[0])
                    rig.reboots = True
                    verdict, summary, _said = self.run_hil(rig, ["idle-across-restart"])
                    if says is None:
                        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                    else:
                        self.assertEqual(verdict, "fail")
                        self.assertIn(says, " ".join(summary["failures"]))
            rig = Rig(self, core=self.broken_cores([[shorter]])[0])
            verdict, summary, _said = self.run_hil(rig, ["idle-across-restart"])
            self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
            self.assertIn("no REBOOT yet", summary["not_run"]["idle-across-restart"])

    def test_a_cycle_longer_than_3_ms_fails(self):
        for turnaround_us, says in ((100, None), (400, "a cycle took 5.0 ms, 3 is the most")):
            with self.subTest(turnaround_us=turnaround_us):
                rig = Rig(self)
                rig.bus.base_turnaround_us = turnaround_us
                verdict, summary, _said = self.run_hil(rig, ["cycle-time"])
                if says is None:
                    self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                    self.assertGreater(summary["cases"]["cycle-time"]["max_cycle_us"], 2_000)
                else:
                    self.assertIn(says, " ".join(summary["failures"]))

    def test_a_board_that_dies_when_spoken_to_while_it_starts_fails(self):
        rig = Rig(self)
        rig.fragile = True
        verdict, summary, _said = self.run_hil(rig, ["probe-while-booting"])
        self.assertEqual(verdict, "fail")
        self.assertIn("start 1: no answer", " ".join(summary["failures"]))

    def test_a_board_that_refuses_an_unsigned_image_fails(self):
        rig = Rig(self)
        rig.refuses_unsigned = True
        verdict, summary, _said = self.run_hil(rig, ["diag-unsigned"])
        self.assertEqual(verdict, "fail")
        self.assertIn("does not run", " ".join(summary["failures"]))

    def test_the_directions_the_operator_is_asked_for_are_the_arms(self):
        """The words of WAYS, from the URDF: at HOME the claw points along −x, up is +z."""
        root = ElementTree.parse(URDF).getroot()
        joints = {j.get("name"): ([float(v) for v in j.find("origin").get("xyz").split()],
                                  [float(v) for v in j.find("origin").get("rpy").split()],
                                  [float(v) for v in j.find("axis").get("xyz").split()])
                  for j in root.findall("joint") if j.find("axis") is not None}

        def claw_and_axes(q):
            place, turn, axes = [0.0, 0.0, 0.0], about((0, 0, 1), 0.0), []
            for name, angle in zip(("joint1", "joint2", "joint3", "joint4", "joint5"), q):
                xyz, rpy, axis = joints[name]
                place = add(place, apply(turn, xyz))
                turn = times(turn, from_rpy(rpy))
                axes.append(apply(turn, axis))
                turn = times(turn, about(axis, angle))
            return place, axes

        home = list(hat_arm.HOME[:5])
        at, axes = claw_and_axes(home)
        self.assertLess(at[0], -0.1, "the claw points along −x")
        for j in (1, 2, 3):
            turned = list(home)
            turned[j] += hil.WAYS[j][0] * hil.STEP_RAD
            rises = claw_and_axes(turned)[0][2] - at[2]
            self.assertGreater(abs(rises), 0.01)
            self.assertEqual(hil.WAYS[j][1], "the claw went up" if rises > 0 else "the claw went down")
        # a turn about an axis that points at the one who looks is counter-clockwise to him
        self.assertAlmostEqual(axes[0][2], -1.0, places=3)      # joint 1 points down, he looks from above
        self.assertEqual((hil.WAYS[0][0], hil.WAYS[0][1][:9]), (1, "clockwise"))
        self.assertAlmostEqual(axes[4][0], 1.0, places=3)       # joint 5 points back at the base, where he stands
        self.assertEqual((hil.WAYS[4][0], hil.WAYS[4][1][:7]), (1, "counter"))
        self.assertEqual((hil.WAYS[5][0], hil.WAYS[5][1]), (-1, "the claw closed a little"))   # 0 is closed

    def test_an_operator_who_does_not_look_is_noticed(self):
        rig = Rig(self)
        rig.lazy_eyes = "y"
        verdict, summary, _said = self.run_hil(rig, ["one-joint-at-a-time"])
        self.assertEqual(verdict, "fail")

    def test_without_the_servo_socket_the_list_does_not_pass(self):
        rig = Rig(self)
        rig.sw1 = lambda _to: None                       # the operator forgot the switch
        _verdict, summary, _said = self.run_hil(rig, ["servos-asked-directly"])
        self.assertIn("no servo answered at the servo socket", summary["not_run"]["servos-asked-directly"])
        rig = Rig(self)
        verdict, doc, _said = self.bench(hil, rig.sb, self.args(items=["servos-asked-directly"], servo_port=None),
                                         port=rig.port, answer=rig.hand)
        self.assertIn("--servo-port", doc["summary"]["not_run"]["servos-asked-directly"])

    def test_an_operator_who_did_nothing_is_no_failure_of_the_board(self):
        rig = Rig(self)
        rig.turns_the_base_by = 100
        verdict, summary, _said = self.run_hil(rig, ["torque-on-in-place"])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("100 ticks only", summary["not_run"]["torque-on-in-place"].replace("101", "100"))
        for item in ("reset-in-motion", "boot-key-replay", "servo-cable"):
            rig = Rig(self)
            rig.sleepy = True
            verdict, summary, _said = self.run_hil(rig, [item])
            with self.subTest(item=item):
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                self.assertIn("the operator did not", summary["not_run"][item])
        rig = Rig(self)
        rig.keep_down = False
        _verdict, summary, _said = self.run_hil(rig, ["boot-key-glide"])
        self.assertIn("let go too early", summary["not_run"]["boot-key-glide"])

    def test_the_three_items_of_the_update_package_are_named(self):
        _verdict, summary, _said = self.run_hil(Rig(self), ["boot-is-limp"])
        self.assertEqual({k for k, why in summary["not_run"].items() if "update package" in why}, set(hil.LATER))


class Killed(BenchCase):
    """B4's killed host for real: a process of its own drives the soft board over a socket, on the wall clock, and
    is killed. On a loaded computer the link jitters by tens of ms, which the program would rightly refuse to judge:
    here that refusal is off and the times are judged loosely."""

    def kill(self, fault=None):
        core = self.broken_cores([fault])[0] if fault else None
        served = Served(lambda bus: self.board(bus, core=core))
        self.addCleanup(served.close)
        fake = self.tmp()
        with open(os.path.join(fake, "serial.py"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_PYSERIAL)
        records = self.tmp()
        path = os.pathsep.join([fake] + [p for p in [os.environ.get("PYTHONPATH")] if p])
        with mock.patch.dict(os.environ, {"PYTHONPATH": path}), mock.patch.object(sys, "path", [fake, *sys.path]), \
                mock.patch.object(sys, "stdin", io.StringIO("\n" * 20)), \
                mock.patch.object(b4, "MAX_JITTER_US", 10 ** 9), contextlib.redirect_stdout(io.StringIO()) as out:
            sys.modules.pop("serial", None)
            try:
                code = b4.main(["--bench", "--port", served.url, "--cases", "glide:kill", "--records-dir", records])
            finally:
                sys.modules.pop("serial", None)
        folder = os.path.join(records, os.listdir(records)[0]) if os.listdir(records) else self.fail(out.getvalue())
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            return code, json.load(fh)["summary"]

    def test_a_killed_host_stops_the_arm_and_a_late_board_fails(self):
        code, summary = self.kill()
        self.assertEqual(code, 1)  # not every case ran: no pass
        stop = summary["cases"]["glide:kill"]
        self.assertTrue(stop["stopped"], summary)
        # on a loaded computer the wall clock may cost more than the bar's 10 ms; anything else is a failure
        self.assertLess(abs(stop["delay_us"] - 1_000_000), 150_000)
        self.assertEqual([f for f in summary["failures"] if "after the last heartbeat" not in f], [])
        code, summary = self.kill([("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                    "#define BP_T_LINK_US 1500000")])
        self.assertIn("after the last heartbeat", " ".join(summary["failures"]))


if __name__ == "__main__":
    unittest.main()
