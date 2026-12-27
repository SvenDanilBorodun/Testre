# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The four gates that wait for the leader arm, V1-LAG, B13, X3 and X12 (spec B, B17), against the simulated pair
(``native_bench_pair.py``: the product's own arm link and client, the soft board, the simulated leader): each passes on a sound
pair, finds a planted number, and fails on what it is there to find. The last test starts the arm link as the station does, a
process of its own."""

from __future__ import annotations

import argparse
import math
import os
import random
import shutil
import sys
import types
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import moves_unasked  # noqa: E402
from native_bench_pair import PairCase, SimPair, busy, resting  # noqa: E402

import b12_teleop_lag_v1 as b12  # noqa: E402
import b13_windows_soak as b13  # noqa: E402
import decisions  # noqa: E402
import x12_leader_noise as x12  # noqa: E402
import x3_replay_parity as x3  # noqa: E402
import proposed_values as values  # noqa: E402
from edubotics_armlink import leader_bus  # noqa: E402
from edubotics_armlink.client import FollowerSample, LeaderSample, PREPARE_TIMEOUT_S  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import teleop_rig as T  # noqa: E402
from lib import hat_arm, pair, record, records  # noqa: E402
from lib.hat_arm import convert, spec  # noqa: E402


def synthetic(lag_s, seconds=60.0, seed=1, board_offset_us=-7_654_321, drift_ppm=20.0):
    """Arm-link samples of a teleoperation whose follower trails by ``lag_s`` on every joint: the leader's requests and arrivals with
    their jitter, the board's own clock (another zero, another rate), its messages arriving 0.4 to 3 ms late."""
    rng = random.Random(seed)
    waves = [[(rng.uniform(0.15, 0.4), rng.uniform(0.1, 0.9), rng.uniform(0, 6.28)) for _ in range(3)] for _ in range(6)]

    def q(t):
        return tuple(sum(a * math.sin(2 * math.pi * f * t + p) for a, f, p in w) for w in waves)
    leaders, followers = [], []
    for k in range(int(seconds * 100)):
        t = k * 0.01 + rng.uniform(0, 0.002)
        took = rng.uniform(0.0008, 0.0016)
        read = q(t + took / 2)
        ticks = tuple(convert.command_ticks(read))
        whole = 0x3F if rng.random() > 0.01 else 0x37
        leaders.append(LeaderSample(int(t * 1e9), int((t + took) * 1e9), k, whole, ticks, read if whole == 0x3F else (9.9,) * 6, (0,) * 6))
        s = k * 0.01 + 0.004
        there = q(s - lag_s)
        position = tuple(round(x / spec.RAD_PER_TICK) * spec.RAD_PER_TICK for x in there)
        followers.append(FollowerSample(int(s * 1e6 * (1 + drift_ppm / 1e6)) + board_offset_us, int((s + rng.uniform(0.0004, 0.003)) * 1e9), 1, k, 0, 0, 0x3F,
                                        0, 0, position, (0.0,) * 6, (0.0,) * 6, ticks, there, (0,) * 6, 0, 0, 0, 1))
    return leaders, followers


class ArmLinkSamples(unittest.TestCase):
    def test_a_known_37ms_lag_from_arm_link_samples(self):
        found = b12.analysed([synthetic(0.037, seed=k) for k in range(3)])
        for name in spec.JOINT_NAMES:
            self.assertTrue(found["joints"][name]["judged"])
            self.assertAlmostEqual(found["joints"][name]["lag_ms"], 37.0, delta=1.0, msg=name)
        self.assertAlmostEqual(found["median_over_joints_ms"], 37.0, delta=1.0)

    def test_the_bar_is_the_omx_and_fifteen(self):
        found = b12.analysed([synthetic(0.061)])
        omx = {"summary": {"median_over_joints_ms": 47.5}, "record_id": "OMX-LAG-1"}
        self.assertEqual(b12.judge(found, omx)[0], "pass")
        verdict, failures, bar = b12.judge(found, dict(omx, summary={"median_over_joints_ms": 45.0}))
        self.assertEqual((verdict, bar), ("fail", 60.0))
        self.assertIn("60.0 is the most", failures[0])
        self.assertEqual(b12.judge(found, None)[0], "no_bar", "without the OMX's record nothing is judged")

    def test_a_joint_that_did_not_move_is_no_measurement(self):
        leaders, followers = synthetic(0.037, seconds=20)
        still = [s._replace(action_rad=(0.0, *s.action_rad[1:])) for s in leaders]
        verdict, failures, _bar = b12.judge(b12.analysed([(still, [f._replace(q_rad=(0.0, *f.q_rad[1:])) for f in followers])]), None)
        self.assertEqual(verdict, "fail")
        self.assertIn("joint1 moved too little", failures[0])


class Lag(PairCase):
    def omx(self, folder, median):
        args = argparse.Namespace(arm_serial="OMX-1", supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains", notes="")
        record.write_record("OMX-LAG", b12.teleop_lag.__file__, started_at="2026-12-01T00:00:00Z", rig=record.rig(args), firmware=None, parameters={},
                            summary={"median_over_joints_ms": median}, proposed_bar={}, verdict="no_bar", records_dir=folder)

    def test_the_whole_run_on_the_pair(self):
        folder = self.tmp()
        self.omx(folder, 95.0)
        with mock.patch.object(b12, "RUN_S", 15.0):
            verdict, doc, said = self.on_pair(b12, hand=busy, records_dir=folder)
            self.assertEqual((verdict, doc["summary"]["failures"], doc["summary"]["runs"]), ("pass", [], 3), said[-4:])
            self.omx(folder, 60.0)
            verdict, doc, _said = self.on_pair(b12, hand=busy, records_dir=folder)
        self.assertEqual(verdict, "fail")
        draft = decisions.o8(records.load(folder), "V1-TEST")
        self.assertEqual(draft["proposed"]["teleop"], decisions.BOARD)
        self.assertEqual(decisions.problems(draft), [])

    def test_a_leader_that_moves_away_while_the_follower_comes(self):
        """He is told to hold it still, and asked no more than three times; the arm is left holding, and it is said."""
        with mock.patch.object(b12, "RUN_S", 5.0):
            verdict, doc, said = self.on_pair(b12, hand=busy, starts_moving="Hold the leader STILL")
        self.assertIn("teleoperation does not begin", verdict)
        self.assertEqual(sum("moved meanwhile" in s for s in said), pair.TELEOP_TRIES)
        self.assertIn(pair.hat_arm.HOLDS_ALONE, said)
        self.assertIsNone(doc)


class Noise(PairCase):
    SHORT = dict(rest_s=5.0, hand_s=4.0, move_s=20.0)

    def setUp(self):
        super().setUp()
        self.docs = []

    def run_x12(self, tick="timer", sim=None, **kw):
        with mock.patch.object(x12, "SURE_CYCLES", 1000):
            verdict, doc, said = self.on_pair(x12, sim=sim or SimPair(busy, relay_tick=tick), relay_tick=tick, **dict(self.SHORT, **kw))
        self.assertIsNotNone(doc, verdict)
        self.docs.append(doc)
        return verdict, doc["summary"], said

    def test_both_clocks_and_what_follows(self):
        numbers = {}
        for tick in ("timer", "state"):
            with self.subTest(tick=tick):
                verdict, summary, _said = self.run_x12(tick)
                self.assertEqual((verdict, summary["failures"], summary["cannot_say"]), ("pass", [], None))
                self.assertTrue(summary["quiet_enough_for_the_tracker"])
                quick = summary["answers"]
                self.assertEqual((quick["with_a_servo_missing"], quick["later_than_20_ms"], quick["late_within_2_s_ms"]), (0, 0, 0.0))
                self.assertLess(quick["longest_ms"], 10.0)
                self.assertGreater(quick["readings"], 0.95 * 100 * sum(self.SHORT.values()))
                self.assertGreater(quick["prepare_longest_s"], 0.2, "its twenty readings alone take as long")
                numbers[tick] = summary["relay"]
        for constant, today in (("ANSWER_LATE_S", leader_bus.ANSWER_LATE_S), ("CHECK_PATIENCE_S", leader_bus.CHECK_PATIENCE_S),
                                ("LEADER_STILL_RAD_S", 0.05), ("LEADER_STILL_WAIT_S", 5.0)):
            said = values.Said(self.docs, "V1-TEST")
            if not constant.startswith("LEADER_STILL"):
                self.assertEqual(values.answer(said, constant, today).word, values.NOT_RUN, "half a minute is no whole run")
            with mock.patch.object(values, "READINGS", 100 * sum(self.SHORT.values())):
                self.assertEqual(values.answer(said, constant, today).word, values.KEEP, "the rule reads what the program writes")
        self.assertEqual((values.IN_TIME_MS, values.APP_WAITS_S), (1000 * leader_bus.REPLY_TIMEOUT_S, PREPARE_TIMEOUT_S), "the product's own")
        self.assertEqual(x12.which_clock((numbers["timer"], True), (numbers["state"], True))[0], "timer")
        self.assertEqual(x12.which_clock((numbers["timer"], False), (numbers["state"], True))[0], "state")
        worse = dict(numbers["timer"], uneven_share=0.02)
        self.assertEqual(x12.which_clock((worse, False), (numbers["state"], False))[0], "state")
        self.assertIn("NEITHER", x12.which_clock((worse, False), (numbers["state"], False))[1])

    def test_a_flickering_leader_is_measured(self):
        """One reading in five off by a tick: a sigma of 0.63."""
        sim = SimPair(busy, flicker=random.Random(3))
        _verdict, summary, _said = self.run_x12(sim=sim)
        for sigma in summary["rest"]["sigma_ticks"]:
            self.assertAlmostEqual(sigma, math.sqrt(0.4), delta=0.08)
        self.assertGreater(summary["leader_still_rad_s_proposed"], 0.02)
        self.assertGreater(summary["rest"]["slope_jitter_ticks_s"]["0.5"], summary["rest"]["slope_jitter_ticks_s"]["0.75"])

    def answers(self, *late):
        """X12 behind an adapter that is slow now and then. ``late``: ``(part, seconds after its begin, lateness)`` of one answer each, None: it is
        lost; the parts are the ones X12 measures (0 rest, 1 hand, 2 the slow motion). The record's numbers and the verdict."""
        sim, todo, given, began = SimPair(busy), sorted(late, key=lambda row: row[:2]), {}, []
        forget = pair.Pair.forget

        def lateness(n):
            if n not in given:
                due = todo and len(began) > todo[0][0] and sim.now() - began[todo[0][0]] >= todo[0][1]
                given[n] = todo.pop(0)[2] if due else 0.0
            return given[n]
        sim.rig.link.leader.bus._transport.port = fs.LateSerial(sim.rig.leader_bus, lateness)
        with mock.patch.object(pair.Pair, "forget", lambda link: (began.append(sim.now()), forget(link))[1]):
            verdict, summary, _said = self.run_x12(sim=sim)
        self.assertEqual(todo, [], "every one of them took place")
        return summary, verdict

    def test_how_late_the_leaders_answers_come(self):
        """The arm link waits ``ANSWER_LATE_S`` for one answer and ``CHECK_PATIENCE_S`` in a whole check; both rest on this."""
        slow = self.answers((0, 1.0, 0.030), (2, 3.0, 0.070), *((2, 8.0, 0.045),) * 4)[0]["answers"]
        self.assertEqual((slow["with_a_servo_missing"], slow["later_than_20_ms"]), (0, 6))
        self.assertAlmostEqual(slow["longest_ms"], 71.5, delta=2.0)
        self.assertAlmostEqual(slow["late_within_2_s_ms"], 4 * 27, delta=12.0, msg="the four of the spell, and not the 51 ms of 5 s before")

    def test_a_reading_without_a_servo_is_counted_and_spoils_nothing_else(self):
        """A lost answer: the record says so. It stood as a jump of 2 700 ticks in the noise of a leader that lay on the table."""
        summary, verdict = self.answers((0, 1.0, None), (1, 1.0, None))
        self.assertEqual((summary["answers"]["with_a_servo_missing"], summary["answers"]["later_than_20_ms"]), (2, 0))
        self.assertEqual((verdict, summary["failures"], summary["quiet_enough_for_the_tracker"]), ("pass", [], True))
        for part in ("rest", "hand"):
            self.assertLess(max(summary[part]["largest_step_ticks"]), 5, part)

    def test_a_run_that_ends_early_says_it_all_the_same(self):
        """A computer too slow for the leader is refused by the arm link in the middle of the run."""
        sim = SimPair(busy)
        ask = sim.rig.engine.teleop_prepare
        given = iter(range(100))
        refused = ask()._replace(result=T.C.Result(False, "leader_silent", 0, "Servo 14 antwortet nicht"))
        sim.rig.engine.teleop_prepare = lambda: refused if next(given) == x12.PREPARES else ask()
        verdict, summary, _said = self.run_x12(sim=sim)
        self.assertEqual((verdict, summary["ended_by"]), ("BenchStop: the leader: leader_silent (Servo 14 antwortet nicht)", "its own stop: the leader: leader_silent (Servo 14 antwortet nicht)"))
        self.assertGreater(summary["answers"]["readings"], 0.95 * 100 * self.SHORT["rest_s"])
        self.assertEqual(summary["answers"]["with_a_servo_missing"], 0)
        self.assertEqual(values.answer(values.Said(self.docs, "V1-TEST"), "ANSWER_LATE_S", 0.1).word, values.NOT_RUN)

    def test_a_computer_that_relays_unevenly(self):
        """Every hundredth row 12 ms late: the period's bar and the count of cycles both see it."""
        leaders, followers = [], []
        late = 0
        for k in range(12000):
            at = 5_000 + k * 10_000 + (12_000 if k % 100 == 50 else 0)
            q = tuple(0.3 * math.sin(k / 150 + j) + 0.9 for j in range(6))
            sample = LeaderSample(at * 1000 - 900_000, at * 1000, k, 0x3F, tuple(convert.command_ticks(q)), q, (0,) * 6)
            leaders.append(sample)
        for c in range(12000):
            now = c * 10_000
            k = max((i for i in range(max(0, c - 3), min(c + 2, 12000)) if leaders[i].arrival_mono_ns <= now * 1000), default=0)
            late += c > 5 and k != c - 1
            followers.append(FollowerSample(now, now * 1000 + 400_000, 1, c, 0, 0, 0x3F, 0, 0, (0.0,) * 6, (0.0,) * 6, (0.0,) * 6, pair.goal_of(leaders[k]),
                                            (0.0,) * 6, (0,) * 6, 0, 0, 0, 1))
        numbers, failures, why = x12.judge(leaders, followers)
        self.assertIsNone(why)
        self.assertEqual(numbers["period_error_p99_us"], 12_000)
        self.assertAlmostEqual(numbers["cycles_without_a_new_row"], late, delta=0.1 * late)
        self.assertEqual(len(failures), 2, failures)

    def test_a_leader_that_stands_still_says_nothing(self):
        verdict, summary, _said = self.run_x12(sim=SimPair(resting))
        self.assertEqual(verdict, "no_bar")
        self.assertIn("move it all the time", summary["cannot_say"])


class TheWordAfterACable(unittest.TestCase):
    def test_it_counts_when_the_board_is_there(self):
        """The board's cable that is still out when he types his word is plugged in after it. A leader that was never there has a sentence of its own."""
        ok, board, leader = ("ok", "ok", "ok"), ("lost", "ok", "no_board"), ("ok", "lost", "leader_lost")
        for before, after, moves in (([ok], [], True), ([ok, board, ok], [], True), ([ok, leader, ok], [], True), ([ok], [board, ok], False), ([ok], [leader, ok], False),
                                     ([ok, board], [ok], False), ([("ok", "absent", "ok")], [], True)):
            with self.subTest(before=before, after=after):
                link = pair.Pair(lambda **_callbacks: None)
                link.link_states += [(0.0, *state) for state in before]
                link.typed(lambda _question: "go", "Type go and Enter ")
                link.link_states += [(1.0, *state) for state in after]
                sent = []
                link.client = types.SimpleNamespace(setpoint=lambda *row: sent.append(row))
                try:
                    link.setpoint([0.0] * 6, None, 0)
                except pair.BenchStop as stop:
                    self.assertEqual(str(stop), hat_arm.UNTYPED)
                self.assertEqual(bool(sent), moves)


class Soak(PairCase):
    HOURS = dict(hours=0.02, part_s=18.0)

    def test_two_kinds_of_parts_and_a_quiet_run(self):
        verdict, doc, _said = self.on_pair(b13, hand=busy, **self.HOURS)
        self.assertEqual((verdict, doc["summary"]["failures"]), ("pass", []))
        self.assertEqual([p["part"] for p in doc["summary"]["parts"]], ["teleoperation", "holding"] * 2)

    def test_a_board_that_falls_silent_now_and_then_is_counted(self):
        sim = SimPair(resting)
        for at, seconds in ((9.0, 0.16), (14.0, 0.4), (30.0, 0.4), (41.0, 0.12)):
            sim.rig.after(at, lambda: setattr(sim.rig, "board_paused", True))
            sim.rig.after(at + seconds, lambda: setattr(sim.rig, "board_paused", False))
        verdict, doc, _said = self.on_pair(b13, sim=sim, **self.HOURS)
        summary = doc["summary"]
        self.assertEqual((verdict, summary["gaps_over_100_ms"], summary["gaps_over_250_ms"]), ("fail", 4, 2), summary)
        self.assertAlmostEqual(summary["longest_gap_ms"], 400, delta=30)

    def test_the_cable_goes(self):
        sim = SimPair(resting)
        sim.rig.after(20.0, lambda: setattr(sim.rig.port, "failed", True))
        verdict, doc, _said = self.on_pair(b13, sim=sim, **self.HOURS)
        self.assertEqual(doc["verdict_by_script"], "fail", verdict)
        self.assertGreaterEqual(doc["summary"]["ports_that_went_away"], 1)

    def test_a_cable_that_comes_back_moves_nothing(self):
        """Nobody is asked in the two hours: the next teleoperation would begin by itself, with his hand still at the cable."""
        for at, seconds in ((3.0, 0.2), (12.0, 3.0), (30.0, 3.0)):       # in the glide to the leader, in a teleoperation, in a rest
            with self.subTest(out_at=at):
                sim = SimPair(resting)
                sim.rig.after(at, lambda sim=sim, seconds=seconds: sim.unplug(seconds))
                verdict, doc, _said = self.on_pair(b13, sim=sim, **self.HOURS)
                self.assertTrue(sim.in_again, "the arm link has taken it back")
                self.assertEqual(moves_unasked(sim.rig.sb, sim.out_us, []), [])
                self.assertEqual(doc["verdict_by_script"], "fail", verdict)
                self.assertEqual(hat_arm.UNTYPED in doc["summary"]["failures"], at != 12.0, doc["summary"]["failures"])


class Parity(PairCase):
    def test_the_same_arm_twice(self):
        verdict, doc, _said = self.on_pair(x3, hand=busy, episodes=2, episode_s=8.0)
        summary = doc["summary"]
        self.assertEqual((verdict, summary["failures"]), ("pass", []))
        self.assertLess(max(summary["apart_mrad"]), 3.0)
        self.assertEqual([s["holds"] for s in summary["schedule"]], [0, 0], "the plan never ran dry")
        self.assertGreater(summary["envelope"]["speed_ticks_s"][0], 300)

    def test_a_cable_that_comes_back_moves_nothing(self):
        """In the replay, which is the one motion without a hand at the leader."""
        for at, seconds in ((15.5, 0.2), (20.0, 0.5)):       # in the glide to its first row, and in its stream, which runs from 18 to 26 s
            with self.subTest(out_at=at):
                sim = SimPair(busy)
                sim.rig.after(at, lambda sim=sim, seconds=seconds: sim.unplug(seconds))
                verdict, doc, _said = self.on_pair(x3, sim=sim, episodes=1, episode_s=8.0)
                self.assertEqual(moves_unasked(sim.rig.sb, sim.out_us, []), [], verdict)
                self.assertEqual((doc["verdict_by_script"], doc["summary"]["failures"]), ("fail", [hat_arm.UNTYPED]), verdict)

    def test_another_loop_in_the_replay_is_found(self):
        """The replay at another gain than the teleoperation: lags and ways differ."""
        sim = SimPair(busy)

        def softer(prompt):
            if "Let go of the leader" in prompt:
                for servo in sim.rig.bus.servos:
                    servo.wn, servo.zeta = servo.wn * 0.5, servo.zeta
            return ""
        verdict, doc, _said = self.on_pair(x3, sim=sim, answer=softer, episodes=2, episode_s=8.0)
        self.assertEqual(verdict, "fail")
        self.assertIn("the replay's lag is", " ".join(doc["summary"]["failures"]))

    def test_the_envelope_of_a_known_motion(self):
        """Speed to 3 %, acceleration to a tenth; the jerk is an upper estimate: the encoder's one tick is in it."""
        import numpy as np  # noqa: PLC0415
        t = np.arange(0, 20, 0.01)
        q = 0.45 * np.sin(2 * math.pi * 0.4 * t) + 0.1 * np.sin(2 * math.pi * 1.3 * t)
        read = np.round(q / spec.RAD_PER_TICK) * spec.RAD_PER_TICK
        found = x3.envelope([[read] * 6])
        true = [float(np.percentile(np.abs(np.diff(q / spec.RAD_PER_TICK, k)), 99.9)) for k in (1, 2, 3)]
        self.assertAlmostEqual(found["speed_ticks_s"][0], true[0] * 100, delta=3 * true[0])
        self.assertAlmostEqual(found["acceleration_q8"][0], true[1] * 256, delta=25.6 * true[1])
        self.assertTrue(true[2] * 256 <= found["jerk_q8"][0] <= 3 * true[2] * 256, found)

    def test_the_schedule_is_the_products(self):
        cloud = x3.schedule_module()
        self.assertTrue(cloud.__file__.replace(os.sep, "/").endswith("physical_ai_server/inference/cloud_schedule.py"))
        rows = [[0.01 * i + j for j in range(6)] for i in range(120)]
        tick, plan = x3.cloud_rows(rows, 100.0, cloud)
        out, now = [], 100.0
        while plan.e < 100:
            got = tick(now)
            if got is not None:
                out.append(float(got[0][0]))
            now += 1 / x3.FPS
        for i, value in enumerate(out):
            self.assertAlmostEqual(value, rows[i][0], places=5, msg="the blend of equal plans is the plan")


class RealProcess(unittest.TestCase):
    def test_the_arm_link_starts_as_the_station_starts_it(self):
        """A process of its own on an inherited pipe: it says HELLO, finds no board on this computer (its pyserial is one that
        knows no port), and ends with the pipe."""
        from edubotics_armlink.client import ArmLinkClient  # noqa: PLC0415
        logs = tempfile.mkdtemp(prefix="bench_armlink_")
        self.addCleanup(shutil.rmtree, logs, True)
        stub = os.path.join(logs, "stub", "serial")
        os.makedirs(os.path.join(stub, "tools"))
        for name, text in (("__init__.py", ""), (os.path.join("tools", "__init__.py"), ""), (os.path.join("tools", "list_ports.py"), "comports = list\n")):
            with open(os.path.join(stub, name), "w", encoding="utf-8") as fh:
                fh.write(text)
        with mock.patch.object(pair, "PATHS", [os.path.dirname(stub), *pair.PATHS]):
            process = pair.ArmLinkProcess(log_dir=logs)
        seat = pair.Pair(lambda **callbacks: ArmLinkClient.from_connection(process.connection, **callbacks), say=lambda _t: None)
        with self.assertRaisesRegex(pair.BenchStop, "no follower.*The arm link says", msg=b"".join(process.words)[-800:]):
            seat.connect()
        seat.close()
        process.close()
        self.assertIsNotNone(process.child.returncode)


if __name__ == "__main__":
    unittest.main()
