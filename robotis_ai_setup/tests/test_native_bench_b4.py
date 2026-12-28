# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench B4, the computer is gone, against the soft board (``native_bench_hat.py``)."""

from __future__ import annotations

import contextlib
import csv
import gzip
import io
import json
import math
import os
import socket
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase, CablePort, NEVER_WRITTEN, ROW, SimClock, busy, moves_unasked, patient, swapped, the_record  # noqa: E402

import b4_link_loss as b4  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.armlink_child import PacedClock, WallPort  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import hat_arm, hat_bars, keyboard  # noqa: E402


# A pyserial for ``socket://`` alone, for the processes of ``Killed``: the bench's own open runs unchanged.
FAKE_PYSERIAL = '''
import os, select, socket, sys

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

# in the process that is killed: how long it waits for the board to show that it took a heartbeat
if os.path.basename(getattr(sys.modules["__main__"], "__file__", "")) == "b4_link_loss.py":
    sys.modules["lib.hat_arm"].SEEN_S = %g
'''


class Served:
    """A soft board that lives on the wall clock and serves whoever holds its port, host after host. One at a time: the core keeps the bus's buffers for
    itself (``busio.c``), and two boards on two threads read each other's servos: „the arm moved 509 ticks after it held"."""
    ONE = threading.Lock()

    def __init__(self, sb_of_bus):
        if not self.ONE.acquire(blocking=False):
            raise AssertionError("another served board is still alive")
        self.clock = PacedClock()
        self.sb = sb_of_bus(fs.v1_arm(present=HOME, clock=self.clock))
        self.port = WallPort(self.sb, timeout=0.001)
        self.server = socket.create_server(("127.0.0.1", 0))
        self.url = "socket://127.0.0.1:%d" % self.server.getsockname()[1]
        self.server.settimeout(0)
        self.stopping = False
        self.stood_still_s = 0.0                 # the longest its thread had no turn: a real board stops for no computer
        self.thread = threading.Thread(target=self._serve, name="served-board")
        self.thread.start()

    def _serve(self):
        host, turn = None, time.monotonic()
        while not self.stopping:
            turn, before = time.monotonic(), turn
            self.stood_still_s = max(self.stood_still_s, turn - before)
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
        if self.stopping:
            return
        self.stopping = True
        self.thread.join(10)
        self.server.close()
        self.ONE.release()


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
            self.assertEqual((stop["delay_us"], stop["cycles_after"]), (1_000_000, 100))
        self.assertEqual(len(self.asked), 2, "before the arm moves, and before it falls limp")
        self.assertEqual(doc["firmware"]["variant"], "prod")
        with gzip.open(os.path.join(doc["folder"], "raw", "ring.csv.gz"), "rt", encoding="utf-8") as fh:
            header = fh.readline().strip().split(",")
            first = dict(zip(header, fh.readline().strip().split(",")))
        self.assertEqual(header, hat_arm.STATE_HEADER)
        self.assertAlmostEqual(float(first["pos_rad_id2"]), (int(first["pos_tick_id2"]) - 2048) * 0.0015339808, places=4)

    def test_a_slower_arm_is_a_sound_one_too(self):
        verdict, summary, _said, _doc = self.run_b4(self.board(fs.v1_arm(present=HOME, inner="so100", heavy=True)))
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))

    def test_the_arm_is_left_limp_only_after_the_answer(self):
        sb = self.board()
        seen = []
        self.run_b4(sb, ["glide:suspend-0.2"], answer=lambda prompt: seen.append(sb.view()["torque_mask"]) or "")
        self.assertEqual(seen, [0, 0x3F])
        self.assertEqual(sb.view()["torque_mask"], 0)

    def test_a_real_links_delays_are_no_failure(self):
        sb = self.board()
        _verdict, summary, _said, _doc = self.run_b4(sb, port=busy(sb, 4, 0))
        self.assertEqual((summary["failures"], set(summary["not_run"]) & set(self.SOME)), ([], set()))
        self.assertGreater(summary["jitter_us"], 100)

    STOPS = "glide:suspend-1.0,glide:suspend-2.0,replay:suspend-1.0,replay:suspend-2.0,setpoint"
    # case, the fault planted in core/, the failure that must be named
    BROKEN = {
        "it never stops": ("glide:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                                   "#define BP_T_LINK_US 9000000")], "no link_lost"),
        "it stops 12 ms late": (STOPS, [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000", "#define BP_T_LINK_US 1012100")],
                                "every one of 5 stops began in cycle 101"),
        "it stops 20 ms late": ("glide:suspend-2.0", [("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000",
                                                       "#define BP_T_LINK_US 1020000")], "s after the last word the board heard"),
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
                                                         "#define BP_T_LINK_US 975000")], "s after the last word the board heard"),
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
            "        path_decel(k);\n        { uint8_t unknown; k->torque_mask = 0x3E; (void)torque_off(k, 1u, &unknown); }\n        event(k, BP_CODE_LINK_LOST")], "a servo let go"),
        "it takes a motion under the latch": ("glide:suspend-2.0", [("kernel.c",
            "    if (k->latch & L_DEFINED) return BP_CODE_LATCHED;\n", "")], "before the latch was cleared"),
        "a silent host slows the path": ("glide:suspend-0.5", [("kernel.c",
            "    if (moving_state(k->state)) f = bp_exec_cycle(&k->exec, k->board_us, g);\n",
            "    if (moving_state(k->state)) f = bp_exec_cycle(&k->exec, k->board_us -\n"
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
                verdict, summary, _said, _doc = self.run_b4(self.board(core=core), case.split(","))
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
            verdict = b4.run(arm, args, "2026-12-23T00:00:00Z", ask=patient())
        with open(os.path.join(the_record(args.records_dir), "record.json"), encoding="utf-8") as fh:
            self.assertIn("ticks after it held", " ".join(json.load(fh)["summary"]["failures"]))
        self.assertEqual(verdict, "fail")

    def test_the_gap_too_is_judged_once_the_arm_stands_still(self):
        setpoint = hat_arm.G.KERNEL_STATE_SETPOINT

        def gap(off_goal):
            states = [{"board_us": 10_000 * i, "kernel_state": setpoint, "latch_mask": 0, "torque_mask": 0x3F, "goal": [2000] * 6,
                       "pos": [2000 + round(off_goal(i / 100))] + [2000] * 5} for i in range(int(b4.GAP_S * 100))]
            return b4.judge_gap(states, hat_bars.BEFORE_X2)[1]
        self.assertEqual(gap(lambda s: 0), [])
        self.assertEqual(gap(lambda s: 200 * math.exp(-s / 0.2)), [], "a slow arm that arrives a second after the last row")
        self.assertIn("ticks in the gap", " ".join(gap(lambda s: 8 if s > 9 else 0)))
        self.assertIn("came to rest only", " ".join(gap(lambda s: 200 * math.exp(-s / 0.7))))

    def test_the_arm_is_judged_once_it_stands_still(self):
        """How long a sound servo settles is its own: a slow one is not called creeping, and one that never rests, or moves
        again once it rested, is not called sound."""
        hold = hat_arm.G.KERNEL_STATE_HOLD
        moving = hat_arm.G.KERNEL_STATE_MOVING

        def failures(off_goal, seconds=2.5):
            """A stop whose goal stays at 2000, joint 1 ``off_goal(s)`` ticks beside it."""
            items = [{"board_us": 10_000 * i, "kernel_state": moving if i < 2 else hold, "latch_mask": 0, "torque_mask": 0x3F,
                      "goal": [2000] * 6, "pos": [2000 + round(off_goal(max(0, i - 2) / 100))] + [2000] * 5}
                     for i in range(2 + int(seconds * 100))]
            return b4.judge_halt(items, 2, "hold", [3000.0] * 6, hat_bars.BEFORE_X2)[1]

        self.assertEqual(failures(lambda s: 0), [])
        self.assertEqual(failures(lambda s: 300 * math.exp(-s / 0.2)), [], "settles for a second")
        self.assertEqual(failures(lambda s: 0, 1.5), ["the board's memory ends too soon after the hold"])
        self.assertIn("did not come to rest", " ".join(failures(lambda s: 6 * math.sin(20 * s))))
        self.assertIn("did not come to rest", " ".join(failures(lambda s: 60 * math.exp(-s))))
        self.assertIn("moved 8 ticks after it held", " ".join(failures(lambda s: 0 if s < 1.4 else 8)))
        self.assertIn("ticks after it held", " ".join(failures(lambda s: 3 * s)), "a creep of a quarter of a degree a second")

    def test_the_cable_is_pulled(self):
        sb = self.board()
        cable = {"out": False, "pull_at": 1 << 62}

        def answer(prompt):
            if "pull its USB cable" in prompt:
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

    def test_the_cable_goes_back_into_another_socket(self):
        """Another USB socket of the computer is another port: ours is not there. Asked once more, and nothing is held against the board."""
        for wrong, judged in ((1, True), (99, False)):
            with self.subTest(times_in_another_socket=wrong):
                sb, plugged = self.board(), []
                cable = {"out": False, "pull_at": 1 << 62}

                def answer(prompt, sb=sb, cable=cable, plugged=plugged, wrong=wrong):
                    if "pull its USB cable" in prompt:
                        cable["pull_at"] = sb.now_us + 1_000_000
                    elif "Plug the cable" in prompt or "The cable once more" in prompt:
                        plugged.append(prompt)
                        cable.update(out=len(plugged) <= wrong, pull_at=1 << 62)
                    return ""
                got, summary, said, _doc = self.run_b4(sb, ["glide:unplug", "glide:suspend-0.2"], port=lambda: CablePort(sb, cable), answer=answer)
                self.assertEqual((got, summary["failures"], len(plugged)), ("no_bar", [], 2), summary["not_run"])
                self.assertIn(hat_arm.AT_THE_COMPUTER, said)
                self.assertNotIn("HAT's", hat_arm.AT_THE_COMPUTER, "the HAT is at the foot of an arm that stands")
                self.assertEqual("glide:suspend-0.2" not in summary["not_run"], judged, "the session goes on when the port is there")
                self.assertEqual((hat_arm.UNHEARD in said, hat_arm.STILL_NOT_THERE in " ".join(said)), (not judged,) * 2,
                                 "the arm was under power when it was last heard")

    def test_a_cable_that_comes_back_moves_nothing_before_a_word(self):
        """He plugs it in some seconds after a sentence, wherever the program is by then: his hand may be at the arm."""
        for words, in_time in (("Plug the cable back in", 8), ("The cable once more", 4), (hat_arm.STILL_NOT_THERE, 0)):    # it waits 5 s after an Enter
            for seconds in (1, 2, 4, 8, 14, 20):
                with self.subTest(after=words[:25], seconds=seconds):
                    sb, asked = self.board(), []
                    cable = {"out": False, "pull_at": 1 << 62}
                    in_at = [1 << 62]

                    def reads(text, sb=sb, in_at=in_at, words=words, seconds=seconds):
                        if words in text:
                            in_at[0] = min(in_at[0], sb.now_us + seconds * 1_000_000)

                    def answer(prompt, sb=sb, asked=asked, cable=cable, reads=reads):
                        if "pull its USB cable" in prompt:
                            cable["pull_at"] = sb.now_us + 1_000_000
                        reads(prompt)
                        asked.append((sb.now_us, prompt))
                        return ""

                    def port(sb=sb, cable=cable, in_at=in_at):
                        if sb.now_us >= in_at[0]:
                            cable.update(out=False, pull_at=1 << 62)
                        return CablePort(sb, cable)
                    _got, summary, _said, _doc = self.run_b4(sb, ["glide:unplug", "glide:suspend-0.2"], port=port, answer=answer, hears=reads)
                    self.assertEqual(moves_unasked(sb, cable["out_at"], asked), [])
                    self.assertEqual(summary["failures"], [], "nothing is held against the board")
                    self.assertEqual("glide:suspend-0.2" in summary["cases"], seconds <= in_time, "with the cable in, and his word, the session goes on")

    def test_six_minutes_over_the_question_about_the_cable(self):
        """The board has let the arm go by then: it is laid down and brought back like after any other late answer, and nothing is held against the board."""
        sb, plugged, late = self.board(), [], []
        cable = {"out": False, "pull_at": 1 << 62}

        def answer(prompt):
            if "pull its USB cable" in prompt:
                cable["pull_at"] = sb.now_us + 1_000_000
            elif "Plug the cable" in prompt or "The cable once more" in prompt:
                plugged.append(prompt)
                sb.advance(4_000_000)                    # so long that the board's memory no longer holds the motion: then it is the runner that asks
                cable.update(out=len(plugged) < 2, pull_at=1 << 62)
            elif "The cable was out" in prompt and not late:
                late.append(prompt)
                sb.advance(360_000_000)
            return ""
        _got, summary, _said, _doc = self.run_b4(sb, ["glide:unplug", "glide:suspend-0.2"], port=lambda: CablePort(sb, cable), answer=answer)
        self.assertIn("no longer holds", summary["not_run"]["glide:unplug"])
        self.assertEqual((len(late), summary["failures"], "glide:suspend-0.2" in summary["not_run"]), (1, [], False), summary)
        self.assertTrue(any(hat_arm.LIMP_MEANWHILE in q for q in self.asked))

    def test_the_cable_is_pulled_at_every_moment_of_a_heartbeat(self):
        """The heartbeat that arrived just before the pull was never shown, one written just after never arrived: a sound board passes all the same, and one
        that is 100 ms early or late does not. (50 ms early is one heartbeat: when nobody saw the last one arrive it cannot be told.)"""
        cores = dict(zip((-100, 100), self.broken_cores([[("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000", f"#define BP_T_LINK_US {1_000_000 + 1000 * ms}")]
                                                        for ms in (-100, 100)])))
        for ms in (0, -100, 100):
            for after_us in range(700_000, 750_000, 7_000):
                with self.subTest(board_ms=ms, pulled_after_us=after_us):
                    sb = self.board(core=cores.get(ms))
                    cable = {"out": False, "pull_at": 1 << 62}

                    def answer(prompt, sb=sb, cable=cable, after_us=after_us):
                        if "pull its USB cable" in prompt:
                            cable["pull_at"] = sb.now_us + after_us
                        elif "Plug the cable" in prompt:
                            cable.update(out=False, pull_at=1 << 62)
                        return ""
                    _got, summary, _said, _doc = self.run_b4(sb, ["glide:unplug"], port=lambda sb=sb, cable=cable: CablePort(sb, cable), answer=answer)
                    self.assertEqual(bool(summary["failures"]), ms != 0, summary["failures"])

    def test_the_other_images_are_refused(self):
        verdict, why, _said = self.bench(b4, self.board(variant=S.BENCH), self.args(cases=["setpoint"]))
        self.assertEqual((verdict, "prod" in why), ("stopped", True))

    def test_a_hole_in_the_boards_memory_is_not_judged(self):
        items = [{"board_us": 10_000 * k, "latch_mask": 8 if k >= 100 else 0} for k in range(160) if k != 140]
        items = [dict(f, latch_mask=hat_arm.LATCH["link_lost"] if f["latch_mask"] else 0) for f in items]
        self.assertEqual(b4.judge_stop(items, 0, [0.0] * 6, hat_bars.BEFORE_X2)[1],
                         ["the board's memory has a hole: the run cannot be judged"])


class TheBoardsMemory(BenchCase):
    def test_it_is_read_whole_across_the_wrap_of_its_index(self):
        """The index on the wire is the cycle modulo 65 536, and it wraps every 655.36 s. Eleven minutes after a start is where a sitting is
        in the middle of this gate."""
        sb = self.board()
        sb.advance(645_000_000)
        arm = hat_arm.HatArm(lambda: S.SoftBoardSerial(sb), clock=SimClock(sb), say=lambda _text: None)
        with arm:
            arm.connect()
            for at_s in (646, 650, 655, 655.4, 656, 660, 665, 667):
                arm.run(max(0.01, at_s - sb.now_us / 1e6))
                items = arm.ring()
                with self.subTest(uptime_s=at_s):
                    self.assertGreaterEqual(len(items), 995)
                    self.assertLess(max(b["board_us"] - a["board_us"] for a, b in zip(items, items[1:])), 15_000, "no hole")
                    self.assertLess(sb.now_us - items[-1]["board_us"], 900_000, "and up to when it was asked: the answer takes half a second on the line")


class Killed(BenchCase):
    """B4's killed host for real: a process of its own drives the soft board over a socket, on the wall clock, and is killed. What is judged is the
    board's own clock, so it holds on a busy computer as it does on a quiet one: the program's rule, and no allowance of the test's."""

    SILENT_S = hat_arm.HatArm.state.__defaults__[0] / 2      # half of what the program waits for a word of the board

    def kill(self, *args, verdict=True, **kw):
        """``once`` until this computer did not hang through it: that costs the program's case its verdict, as it must (``verdict=False``: a case that has
        none on a quiet computer either). And until the board spoke all the while: it is a thread of this process, and one without a turn is a board that
        sends nothing, which the program rightly calls a failure."""
        for _ in range(6):
            ended, summary = self.once(*args, **kw)
            if self.board_stood_still_s < self.SILENT_S and not (verdict and summary["not_measured"]):
                break
        return ended, summary

    def once(self, late_ms=0, seen_s=5.0, dawdle_s=0.0):
        """``seen_s``: how long the killed process waits for the board's word; ``dawdle_s``: how long after its last word it is killed."""
        core = self.broken_cores([[("generated/bp_arm_spec.h", "#define BP_T_LINK_US 1000000", f"#define BP_T_LINK_US {1_000_000 + 1000 * late_ms}")]])[0] \
            if late_ms else None
        served = Served(lambda bus: self.board(bus, core=core))
        self.addCleanup(served.close)
        fake = self.tmp()
        with open(os.path.join(fake, "serial.py"), "w", encoding="utf-8") as fh:
            fh.write(FAKE_PYSERIAL % seen_s)
        records = self.tmp()
        path = os.pathsep.join([fake] + [p for p in [os.environ.get("PYTHONPATH")] if p])
        kill = subprocess.Popen.kill

        def late(proc):
            time.sleep(dawdle_s)
            kill(proc)
        with mock.patch.dict(os.environ, {"PYTHONPATH": path}), mock.patch.object(sys, "path", [fake, *sys.path]), \
                mock.patch.object(keyboard, "KEYBOARD", types.SimpleNamespace(ask=patient())), \
                mock.patch.object(subprocess.Popen, "kill", late), \
                mock.patch.object(hat_arm.HatArm, "need_clock", lambda *_a: None), contextlib.redirect_stdout(io.StringIO()) as out:
            sys.modules.pop("serial", None)
            try:
                code = b4.main(["--bench", "--port", served.url, "--cases", "glide:kill", "--records-dir", records])
            finally:
                sys.modules.pop("serial", None)
        self.assertTrue(os.listdir(records), out.getvalue())
        with open(os.path.join(the_record(records), "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        with gzip.open(os.path.join(the_record(records), "raw", "ring.csv.gz"), "rt", encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        served.close()
        self.board_stood_still_s = served.stood_still_s
        self.memory = [(int(r["board_us"]) // 1000, r["kernel_state"], r["goal_tick_id1"], r["pos_tick_id1"]) for r in rows[::10]]
        return (code, doc["verdict_by_script"]), doc["summary"]

    def test_a_sound_board_stops_a_second_after_it_whenever_the_kill_comes(self):
        for dawdle_s in (0.0, 0.25):
            with self.subTest(killed_after_s=dawdle_s):
                ended, summary = self.kill(dawdle_s=dawdle_s)
                self.assertEqual((ended, summary["failures"]), ((0, "no_bar"), []), self.memory)
                self.assertIn(summary["cases"]["glide:kill"]["cycles_after"], b4.STOP_CYCLES)

    def test_a_late_board_fails(self):
        for late_ms in (30, 60, 220):
            with self.subTest(late_ms=late_ms):
                ended, summary = self.kill(late_ms)
                self.assertEqual(ended, (1, "fail"))
                self.assertIn("after the last word the board heard", " ".join(summary["failures"]))

    def test_a_host_that_never_sees_its_heartbeat_taken_is_no_verdict(self):
        ended, summary = self.kill(150, seen_s=0.0, verdict=False)
        self.assertEqual((ended, summary["failures"], summary["not_measured"]), ((0, "no_bar"), [], ["glide:kill"]))
        self.assertIn("the board did not show", summary["not_run"]["glide:kill"])


if __name__ == "__main__":
    unittest.main()
