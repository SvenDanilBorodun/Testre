# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench LEADER-LIMP (spec B, B11; appendix proofs §2) on the bus simulator, the operator's hand simulated:
a limp servo follows it and reads no load, a servo whose RAM Torque_Limit is not zero holds against it."""

from __future__ import annotations

import contextlib
import gzip
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "bench"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "protocol")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import leader_limp_check as limp  # noqa: E402
import vr_checks  # noqa: E402
import test_native_provision_leader as provisioning  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from lib import bench_bus, keyboard, record  # noqa: E402

LEADER = (11, 12, 13, 14, 15, 16)


class NotLimp(fs.SimServo):
    """A firmware that does not take a zero torque limit as „no output“: the case this bench exists for."""

    def output(self):
        return self.reg[40] == 1 and self.reg[33] == 0

    def torque_limit(self):
        return fs._u16(self.reg, 48) or 1000


class Operator:
    """The person at the bench: moves the joint the script names, back and forth through ``travel`` of its
    window while the script sleeps, pushing with ``push`` per mille (a limp servo reads none of it)."""

    def __init__(self, sim, *, felt="n", travel=1.0, push=150, middle=True):
        self.sim, self.felt, self.travel, self.push, self.middle = sim, felt, travel, push, middle
        self.sid, self.direction, self.prompts = None, 1, []

    def ask(self, prompt):
        self.prompts.append(prompt)
        named = re.search(r"Servo (\d+)", prompt)
        if named:
            self.sid = int(named.group(1))
        if "resist" in prompt:
            return self.felt
        if "middle" in prompt and self.middle:
            lo, hi = self.sim.servo(self.sid).window()
            self.sim.force_present(self.sid, (lo + hi) // 2)
        word = keyboard.WORD.search(prompt)          # before a torque-on the program waits for the word its question names
        return word.group(1) if word else ""

    def sleep(self, seconds):
        self.sim.clock.advance(int(round(seconds * 1e6)))
        if self.sid is None:
            return
        lo, hi = self.sim.servo(self.sid).window()
        lo, hi = lo + 45, lo + 45 + int((hi - lo - 90) * self.travel)
        step = max(1, (hi - lo) // 12)
        present = self.sim.present(self.sid)
        if present + self.direction * step > hi:
            self.direction = -1
        elif present + self.direction * step < lo:
            self.direction = 1
        self.sim.move_by(self.sid, self.direction * step)
        self.sim.set_external_load(self.sid, self.push)


def args(folder, ids=LEADER, seconds=1.0):
    return types.SimpleNamespace(port="sim", ids=ids, seconds=seconds, arm_serial="V1L-SIM", supply="6 V 2 A",
                                 pc_model="sim", os_build="sim", cpu="sim", ram_gb=0, power="mains", notes="",
                                 records_dir=folder)


class _Bench(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.clock = fs.SimClock()

    def leader(self):
        return fs.leader_arm(state="provisioned", clock=self.clock)

    def bus(self, sim):
        return bench_bus.open_bus("sim", fb=dh.load_bus(self.clock.time_module()),
                                  serial_factory=sim.serial_factory())

    def run_bench(self, sim, operator, ids=LEADER):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            summary = limp.run(self.bus(sim), args(self.folder, ids), "2026-12-22T10:00:00Z", ask=operator.ask,
                               sleep=operator.sleep, clock=self.clock.monotonic)
        self.printed = out.getvalue()
        return summary

    def record(self):
        (name,) = os.listdir(self.folder)
        folder = os.path.join(self.folder, name)
        self.assertEqual(record.verify_record_folder(folder), [])
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            return json.load(fh)


class LeaderLimp(_Bench):
    def test_a_power_cycled_leader_passes_and_ends_limp(self):
        sim = self.leader()
        summary = self.run_bench(sim, Operator(sim))
        self.assertEqual(summary["verdict"], "pass", summary)
        self.assertEqual([sim.torque(s) for s in LEADER], [0] * 6)
        self.assertTrue(all(w.addr >= 40 and not w.addr <= 48 < w.addr + len(w.data)
                            and w.addr != 55 for w in sim.write_log), "RAM goal and torque only")
        torque = [(w.sid, w.data[40 - w.addr]) for w in sim.write_log if w.addr <= 40 < w.addr + len(w.data)]
        self.assertEqual(torque, [(s, v) for s in LEADER for v in (1, 0)])
        for row in summary["servos"].values():
            self.assertGreaterEqual(row["travel_of_window"], 0.8)
            self.assertEqual((row["load_floor"], row["load_on"], row["torque_limit_ram"]), (0, 0, 0))
        doc = self.record()
        self.assertEqual((doc["gate"], doc["rig"]["arm_role"], doc["verdict_by_script"]),
                         ("LEADER-LIMP", "leader", "pass"))

    def test_a_ram_torque_limit_that_holds_fails(self):
        sim = self.leader()
        sim.servo(13).poke(48, 1000, 2)         # provisioned, the supply not switched off since
        summary = self.run_bench(sim, Operator(sim))
        self.assertEqual(summary["verdict"], "fail")
        bad = {sid for sid, row in summary["servos"].items() if row["failures"]}
        self.assertEqual(bad, {"13"})
        text = " ".join(summary["servos"]["13"]["failures"])
        self.assertIn("register 48", text)
        self.assertIn("load", text)
        self.assertEqual(sim.torque(13), 0)

    def not_limp(self):
        sim = self.leader()
        for servo in sim.servos:
            servo.__class__ = NotLimp
        return sim

    def test_a_torque_that_is_not_on_proves_nothing(self):
        def mid_move(sim):
            operator = Operator(sim)
            move, readings = operator.sleep, []

            def sleep(seconds):
                if sim.torque(11) == 1:
                    readings.append(1)
                    if len(readings) == 20:
                        sim.brown_out()
                move(seconds)

            operator.sleep = sleep
            return operator

        cases = (("acknowledged but not taken", lambda sim: sim.ignore_writes(11, 40, count=1), Operator),
                 ("the supply dips as it comes on", lambda sim: sim.on_write(40, 1, lambda s: s.brown_out()),
                  Operator),
                 ("the supply dips during the move", lambda sim: None, mid_move))
        for name, fault, operator in cases:
            with self.subTest(case=name):
                self.folder = tempfile.mkdtemp(dir=self.folder)
                sim = self.not_limp()
                fault(sim)
                summary = self.run_bench(sim, operator(sim), ids=(11,))
                self.assertEqual(summary["verdict"], "fail", summary)
                self.assertIn("Torque_Enable", " ".join(summary["servos"]["11"]["failures"]))

    def test_one_reading_without_the_torque_in_the_middle_of_a_move_is_enough(self):
        sim = self.leader()

        class Blink(fs.Rule):
            reads = 0

            def on_packet(self, sim_, pkt):
                servo = sim_.servo(11)
                if pkt.instr == fs.READ and pkt.params[0] == 40 and (servo.reg[40] == 1 or self.reads == 10):
                    self.reads += 1
                    servo.reg[40] = 0 if self.reads == 10 else 1
                return False

        sim.add_rule(Blink())
        summary = self.run_bench(sim, Operator(sim), ids=(11,))
        self.assertEqual(summary["servos"]["11"]["torque_off_readings"], 1)
        self.assertEqual(summary["verdict"], "fail")

    def test_one_lost_reply_costs_only_its_own_servo(self):
        sim = self.leader()

        class Lost(fs.Rule):
            def on_reply(self, sim_, servo, pkt):
                lost = servo.id == 16 and pkt.instr == fs.WRITE and tuple(pkt.params[:2]) == (40, 1)
                return "drop" if lost else None

        sim.add_rule(Lost())
        summary = self.run_bench(sim, Operator(sim))
        self.assertEqual(summary["verdict"], "fail")
        self.assertEqual({sid for sid, row in summary["servos"].items() if row["failures"]}, {"16"})
        self.assertEqual(sim.torque(16), 0)
        self.assertEqual(sorted(self.record()["summary"]["servos"]), [str(s) for s in LEADER])

    def test_ctrl_c_keeps_what_was_measured(self):
        sim = self.leader()
        operator = Operator(sim)
        move = operator.sleep

        def sleep(seconds):
            if sim.torque(13) == 1:
                raise KeyboardInterrupt
            move(seconds)

        operator.sleep = sleep
        with self.assertRaises(KeyboardInterrupt):
            self.run_bench(sim, operator)
        doc = self.record()
        self.assertEqual(sorted(doc["summary"]["servos"]), ["11", "12"])
        # his own end is no failure of the leader, and no proof that it is limp: the sitting asks for the check again
        self.assertEqual((doc["summary"]["complete"], doc["summary"]["ended_by"], doc["verdict_by_script"]), (False, "Ctrl+C", "no_bar"))

    def test_ctrl_c_on_the_first_servo_keeps_its_readings(self):
        # A loose sample is the only servo of its run.
        sim = self.leader()
        operator = Operator(sim)
        move = operator.sleep

        def sleep(seconds):
            if sim.torque(11) == 1:
                raise KeyboardInterrupt
            move(seconds)

        operator.sleep = sleep
        with self.assertRaises(KeyboardInterrupt):
            self.run_bench(sim, operator, ids=(11,))
        doc = self.record()
        self.assertEqual((doc["summary"]["servos"], doc["summary"]["complete"], doc["verdict_by_script"]),
                         ({}, False, "no_bar"))
        (samples,) = Path(self.folder).rglob("samples.csv.gz")
        with gzip.open(samples, "rt", encoding="utf-8") as fh:
            phases = {line.split(",")[1] for line in fh.readlines()[1:]}
        self.assertEqual(phases, {"off", "on"})      # the first reading with the torque on is in it too

    def test_a_torque_that_is_on_in_the_move_without_it_hides_the_load(self):
        sim = self.leader()
        operator = Operator(sim)
        ask = operator.ask

        def switching(prompt):
            if "its torque is off" in prompt:
                sim.servo(11).poke(40, 1)
            elif "TORQUE COMES ON" in prompt:
                sim.servo(11).poke(40, 0)
            return ask(prompt)

        operator.ask = switching
        summary = self.run_bench(sim, operator, ids=(11,))
        self.assertEqual(summary["verdict"], "fail")
        self.assertIn("floor is not one", " ".join(summary["servos"]["11"]["failures"]))

    def test_the_bars(self):
        row = {"torque_limit_ram": 0, "torque_on_readings": 0, "torque_off_readings": 0, "travel_of_window": 0.8,
               "load_floor": 5, "load_on": 25, "resisted": False}
        self.assertEqual(limp.judge(row, True), [])
        self.assertIn("window", " ".join(limp.judge(dict(row, travel_of_window=0.799), True)))
        self.assertIn("load", " ".join(limp.judge(dict(row, load_on=26), True)))

    def test_a_ram_limit_that_is_not_0_is_announced_before_the_torque_goes_on(self):
        sim = self.leader()
        sim.servo(11).poke(48, 1000, 2)
        operator = Operator(sim)
        seen = []
        ask = operator.ask

        def watching(prompt):
            if "torque is ON" in prompt:
                seen.append(prompt)
            return ask(prompt)

        operator.ask = watching
        self.run_bench(sim, operator, ids=(11,))
        self.assertIn("do not force", seen[0])

    def test_a_servo_that_could_push_is_never_switched_on(self):
        for change in (lambda s: s.servo(14).poke(16, 1000, 2), lambda s: s.servo(14).poke(16, 1, 2),
                       lambda s: s.servo(14).poke(40, 1)):
            sim = self.leader()
            change(sim)
            with self.assertRaises(SystemExit) as ctx:
                self.run_bench(sim, Operator(sim))
            self.assertIn("14", str(ctx.exception))
            self.assertEqual(sim.write_log, [])

    def test_a_12_volt_supply_or_a_missing_servo_stops_before_any_write(self):
        sim = self.leader()
        sim.servo(15).voltage_dv = 120
        silent = self.leader()
        silent.set_silent(16)
        for bus, words in ((sim, "12.0 V"), (silent, "[16]")):
            with self.assertRaises(SystemExit) as ctx:
                self.run_bench(bus, Operator(bus))
            self.assertIn(words, str(ctx.exception))
            self.assertEqual(bus.write_log, [])

    def test_a_short_move_or_a_felt_resistance_fails(self):
        for operator, words in ((dict(travel=0.6), "window"), (dict(felt="y"), "resist")):
            with self.subTest(**operator):
                sim = self.leader()
                self.folder = tempfile.mkdtemp(dir=self.folder)
                summary = self.run_bench(sim, Operator(sim, **operator), ids=(11,))
                self.assertEqual(summary["verdict"], "fail")
                self.assertIn(words, " ".join(summary["servos"]["11"]["failures"]))

    def test_an_answer_that_is_neither_y_nor_n_is_asked_again(self):
        sim = self.leader()
        operator = Operator(sim)
        answers, asked = iter(["", "vielleicht", "n"]), []
        operator_ask = operator.ask

        def ask(prompt):
            if "resist" not in prompt:
                return operator_ask(prompt)
            asked.append(prompt)
            return next(answers)

        operator.ask = ask
        self.assertEqual(self.run_bench(sim, operator, ids=(11,))["verdict"], "pass")
        self.assertEqual(len(asked), 3)

    def test_a_start_at_the_end_stop_is_refused_by_the_seed_rule(self):
        sim = self.leader()
        operator = Operator(sim, middle=False)
        sim.place(12, 4080)
        operator.sleep = lambda seconds: self.clock.advance(int(seconds * 1e6))
        summary = self.run_bench(sim, operator, ids=(12,))
        self.assertEqual(summary["verdict"], "fail")
        self.assertIn("edge", " ".join(summary["servos"]["12"]["failures"]))
        self.assertEqual(sim.write_log, [])

    def test_ctrl_c_during_the_move_switches_the_torque_off(self):
        sim = self.leader()
        operator = Operator(sim)
        move = operator.sleep

        def interrupt(seconds):
            if sim.torque(11) == 1:
                raise KeyboardInterrupt
            move(seconds)

        operator.sleep = interrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_bench(sim, operator)
        self.assertEqual([sim.torque(s) for s in LEADER], [0] * 6)

    def test_a_torque_off_that_does_not_take_names_the_supply(self):
        sim = self.leader()
        sim.on_write(40, 1, lambda s: s.ignore_writes(11, 40, count=None))
        summary = self.run_bench(sim, Operator(sim), ids=(11,))
        self.assertEqual(summary["verdict"], "fail")
        self.assertIn("SWITCH OFF THE LEADER'S SUPPLY", self.printed)

    def test_a_loose_sample_after_limp_loose(self):
        sim = fs.SimBus(self.clock)
        servo = fs.factory_servo(1, 777, raw=2048)
        servo.voltage_dv = 60
        sim.add_servo(servo)
        tool = provisioning.load_tool("_limp_bench_tool")
        with provisioning.on_sim(tool, sim) as bus, contextlib.redirect_stdout(io.StringIO()):
            tool.limp_loose(bus, 1)
        sim.brown_out()
        del sim.write_log[:]
        summary = self.run_bench(sim, Operator(sim), ids=(1,))
        self.assertEqual(summary["verdict"], "pass", summary)
        self.assertGreaterEqual(summary["servos"]["1"]["travel_of_window"], 0.8)
        self.assertEqual([(w.sid, w.data[40 - w.addr]) for w in sim.write_log if w.addr <= 40 < w.addr + len(w.data)],
                         [(1, 1), (1, 0)])

    def test_the_travel_is_measured_across_the_seam(self):
        self.assertEqual(limp.travel_ticks([4000, 4090, 20, 110]), 206)
        self.assertEqual(limp.travel_ticks([100, 4050, 100]), 146)
        self.assertEqual(limp.travel_ticks([]), 0)


class TheSamplesGetARecord(_Bench):
    """LEADER-SAMPLES: the turning force, the point of the comparison, entered into a bench record."""

    def test_the_manual_gate_writes_a_valid_record(self):
        answers = iter(["pass", "C001 0.9 N, C044 0.6 N, C046 0.5 N at 100 mm"])
        prompts = []

        def ask(prompt):
            prompts.append(prompt)
            return next(answers)
        ns = types.SimpleNamespace(**dict(vars(args(self.folder)), manual="LEADER-SAMPLES", gate=[]))
        with contextlib.redirect_stdout(io.StringIO()):
            verdicts = vr_checks.run(None, ns, "2026-12-22T10:00:00Z", ask=ask)
        self.assertEqual(verdicts, {"LEADER-SAMPLES": "no_bar"})
        self.assertNotIn("today's product", " ".join(prompts))
        self.assertIn("100 mm", prompts[1])
        doc = self.record()
        self.assertEqual(doc["rig"]["arm_role"], "leader")
        self.assertEqual(doc["gate"], "LEADER-SAMPLES")
        self.assertIn("0.9 N", doc["summary"]["values"])
        with mock.patch.object(bench_bus, "open_bus", side_effect=AssertionError("opened")), \
                mock.patch.object(vr_checks, "run") as run:
            self.assertEqual(vr_checks.main(["--manual", "LEADER-SAMPLES"]), 0)
        self.assertEqual(run.call_args[0][1].manual, "LEADER-SAMPLES")


class CommandLine(unittest.TestCase):
    def test_the_bench_flag_and_the_ids(self):
        with mock.patch.object(bench_bus, "open_bus", side_effect=AssertionError("opened")):
            with self.assertRaises(SystemExit) as ctx:
                limp.main(["--port", "COM99"])
            self.assertEqual(str(ctx.exception), bench_bus.BENCH_FLAG_REFUSAL)
            for ids in ("", "0", "11,11", "254", "a"):
                with self.subTest(ids=ids), contextlib.redirect_stderr(io.StringIO()), \
                        self.assertRaises(SystemExit) as bad:
                    limp.main(["--port", "COM99", "--bench", "--ids", ids])
                self.assertEqual(bad.exception.code, 2)
        self.assertEqual(limp.parse_ids("11,12"), (11, 12))


if __name__ == "__main__":
    unittest.main()
