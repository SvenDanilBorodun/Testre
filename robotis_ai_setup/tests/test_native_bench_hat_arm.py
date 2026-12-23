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
import os
import random
import shutil
import socket
import sys
import tempfile
import threading
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "bench"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import b4_link_loss as b4  # noqa: E402
import b5_stall_smoothness as b5  # noqa: E402
import b10_seam as b10  # noqa: E402
import hostbuild  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.armlink_child import PacedClock, WallPort  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import hat_arm, hat_link, record  # noqa: E402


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

    def bench(self, program, sb, args, *, port=None, answer=lambda prompt: ""):
        """The program's own run on ``sb``: (verdict, the record or None, what it said)."""
        said, asked = [], []

        def ask(prompt):
            asked.append(prompt)
            return answer(prompt)

        arm = hat_arm.HatArm(port or (lambda: S.SoftBoardSerial(sb)), clock=SimClock(sb), say=said.append)
        with arm:
            try:
                verdict = program.run(arm, args, "2026-12-23T00:00:00Z", ask=ask)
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
        items = [{"board_us": 10_000 * k, "latch_mask": 8 if k >= 30 else 0} for k in range(60) if k != 40]
        items = [dict(f, latch_mask=hat_arm.LATCH["link_lost"] if f["latch_mask"] else 0) for f in items]
        self.assertIn("hole", b4.judge_stop(items, [0], 0)[1][0])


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
            elif "about 10°" in prompt:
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

    def test_an_arm_that_runs_past_the_margin_fails(self):
        path = [(0, [2048] * 6), (1_000_000, [2048, 2048, 3967, 2048, 2048, 2048])]
        items = []
        for k in range(300):
            goal = b4.path_goal(path, k * 10_000)
            pos = list(goal)
            pos[2] += 127 + (k == 105)
            items.append({"board_us": k * 10_000, "kernel_state": S.STATE["moving"] if k < 101 else S.STATE["hold"],
                          "goal": goal, "pos": pos})
        self.assertIn("128 ticks past its goal", " ".join(b10.judge_path(items, path, 3967)[1]))
        items[105]["pos"][2] -= 1
        self.assertEqual(b10.judge_path(items, path, 3967)[1], [])


class Killed(BenchCase):
    """B4's killed host for real: a process of its own drives the soft board over a socket, on the wall clock, and
    is killed."""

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
                mock.patch.object(sys, "stdin", io.StringIO("\n" * 20)), contextlib.redirect_stdout(io.StringIO()) as out:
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
