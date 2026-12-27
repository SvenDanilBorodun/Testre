# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A servo that does not answer, and a leader that does not send, in the middle of a motion (spec B, B11; appendix protocol
§5.5; ``D-20261225-a-silent-servo-ends-the-motion``), on the soft board against the simulated V1.

A silent servo jumps to whatever goal stands when it answers again. While the arm moves no goal goes further than
``SILENT_GOAL_TICKS`` from the last one it has heard; the next one would, and the motion is over as for a bus fault. The
judge is the servo's own register 42 and what is written on its bus, never what the board says of itself.

A gap in the LEADER's setpoints has no such rule (owner, PLAN §2.4 „executed as is“): the last class holds what happens then."""

from __future__ import annotations

import os
import random
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import NAME_OF_CODE  # noqa: E402
from test_native_kernel_scenarios import KernelCase  # noqa: E402

FAR = spec.SILENT_GOAL_TICKS
RAD = spec.RAD_PER_TICK
START = [1100, 2465, 2465, 2048, 2048, 2600]
END = 3000                                       # joint 1's way: 1900 ticks inside its window
ALL_SIX = (1, 2, 3, 4, 5, 6)
TELEOP, SETPOINT = 1, 2


def told(r):
    """What the board said of the motion, in order."""
    codes = [NAME_OF_CODE[e["code"]] for e in r.events()]
    return [code for code in codes if code not in ("boot", "setpoint_refused")]     # … which the host's next row gets


class Deaf(fs.Rule):
    """A servo's answers get lost; what is written reaches it."""

    def __init__(self, sids):
        super().__init__()
        self.sids, self.on = sids, True

    def on_reply(self, _sim, servo, _pkt):
        return "drop" if self.on and servo.id in self.sids else None


class MotionCase(KernelCase):
    def under_power(self, pose=START, **kw):
        return self.energised(fs.v1_arm(present=list(pose), gravity=False), trace=False, **kw)

    def way(self, r, how, speed, to=END, joint=0):
        """Joint ``joint`` on its way to ``to`` at ``speed`` rad/s, as the app moves it ``how``; what the host does each cycle."""
        begin, here = r.now, list(r.view()["goal"])
        ticks_s = (1 if to > here[joint] else -1) * speed / RAD
        seconds = abs(to - here[joint]) / abs(ticks_s)

        def at(t):
            return [round(here[j] + min(t, seconds) * ticks_s) if j == joint else here[j] for j in range(6)]
        if how == "path":
            points = [{"t_us": round(k * 1e6 / 30), "tick": at(k / 30)} for k in range(int(seconds * 30) + 2)]
            for i in range(0, len(points), 60):
                self.assertEqual(r.do("TRAJ", flags=2 if i else 0, purpose=0, start_at_us=0, points=points[i:i + 60]), "ok")
            return lambda: None
        self.assertEqual(r.do("MODE", mode=TELEOP if how == "teleop" else SETPOINT, reserved=0), "ok")
        period, sent = 10_000 if how == "teleop" else 33_333, [-1]

        def host():
            k = (r.now - begin) // period
            if k == sent[0] or self.stream_stands:
                return
            sent[0], t = k, k * period / 1e6
            slope = [0] * 6
            if how == "cloud" and t + 0.08 < seconds:
                slope[joint] = max(-1027, min(1027, round(ticks_s)))
            r.setpoint(at(t), slope, 33_333 if how == "cloud" and any(slope) else 0)
        return host

    stream_stands = False


class ASilentServo(MotionCase):
    # as the app sends them: a slow playback, one of 1.2 rad/s, the way home's peak, the fastest program (0.6 of 4.72),
    # the leader's joints by hand, a policy's rows
    WAYS = (("path", 0.3), ("path", 1.2), ("path", 1.54), ("path", 2.83), ("teleop", 1.0), ("teleop", 4.0), ("cloud", 1.0), ("cloud", 1.5))

    def silence(self, how, speed, silent_ms, who):
        """``(how far the goal the servo gets first is from the last one it heard, whether the board ended the motion)``."""
        r = self.under_power()
        host = self.way(r, how, speed)
        r.run_us(200_000, host)
        for sid in who:
            r.bus.set_silent(sid, True)
        heard = r.bus.servo(1).goal()
        self.assertNotEqual(heard, START[0], "it was on its way")
        r.run_us(silent_ms * 1000, host)
        self.assertEqual(r.bus.servo(1).goal(), heard, "it heard nothing meanwhile")
        for sid in who:
            r.bus.set_silent(sid, False)
        mark = r.mark()
        r.run_us(300_000, host)
        first = next((goal for _t, sid, goal in r.goal_writes(mark) if sid == 1), None)
        ended = [e for e in r.events() if NAME_OF_CODE[e["code"]] == "bus_fault_latched"]
        if ended:
            self.assertEqual(r.state, "hold")
            self.assertIsNone(first, "and no goal comes behind it")
            self.assertEqual(told(r), ["bus_fault_latched", "bus_ok"], "no traj_done")
            self.assertEqual(ended[0]["joint_mask"], sum(1 << sid - 1 for sid in who))
        return 0 if first is None else abs(first - heard), bool(ended)

    def test_what_it_gets_when_it_answers_again(self):
        ended = went_on = 0
        for how, speed in self.WAYS:
            cycle = speed / RAD / 100
            for silent_ms in (20, 50, 100, 300, 600, 900):
                for who in ((1,), ALL_SIX):
                    step, over = self.silence(how, speed, silent_ms, who)
                    with self.subTest(how=how, speed=speed, silent_ms=silent_ms, who=who, step=step, over=over):
                        # the last goal that was still allowed, and what the path goes on in the cycle in which it answers
                        self.assertLessEqual(step, FAR + (cycle + 1) * (4 if how == "cloud" else 1))
                        travelled = speed / RAD * silent_ms / 1000
                        if travelled < FAR - 5 * cycle:
                            self.assertFalse(over, "a short silence of a slow joint costs nobody the motion")
                        if travelled > FAR + 5 * cycle:
                            self.assertTrue(over)
                    ended, went_on = ended + over, went_on + (not over)
        self.assertGreater(ended, 30)
        self.assertGreater(went_on, 20)

    def test_the_other_joints_silence_is_no_reason(self):
        """Joint 4 does not answer and has nothing to do: joint 1 goes its way, until the second is over."""
        r = self.under_power()
        self.way(r, "path", 1.2)
        r.run_us(200_000)
        r.bus.set_silent(4, True)
        r.run_us(700_000)
        self.assertEqual((r.state, r.latch), ("moving", 0))
        r.run_us(400_000)
        self.assertEqual((r.state, r.latch), ("hold", S.LATCH["bus_fault"]), "READ_FAIL_STOP_S")

    def test_the_length_of_the_silence_is_told(self):
        """The bench counts by it what a real cable costs."""
        for speed, least, most in ((2.83, 40, 60), (1.2, 100, 130), (0.3, 480, 530)):
            r = self.under_power()
            self.way(r, "path", speed)
            r.run_us(200_000)
            r.bus.set_silent(1, True)
            r.run_us(1_100_000)
            lengths = [e["data"][0] for e in r.events() if NAME_OF_CODE[e["code"]] == "bus_fault_latched"]
            with self.subTest(speed=speed, lengths=lengths):
                self.assertEqual(len(lengths), 1)
                self.assertTrue(least <= lengths[0] <= most)

    def test_it_holds_what_was_written_last(self):
        """The goal that would have gone too far is told to nobody: the next motion begins at what the servos have."""
        for how in ("path", "teleop"):
            r = self.under_power()
            host = self.way(r, how, 2.83)
            r.run_us(200_000, host)
            r.bus.set_silent(1, True)
            r.run_us(300_000, host)
            written = [goal for _t, sid, goal in r.goal_writes() if sid == 1][-1]
            with self.subTest(how=how):
                self.assertEqual(r.latch & S.LATCH["bus_fault"], S.LATCH["bus_fault"])
                self.assertEqual(r.view()["goal"][0], written)

    def test_a_stop_that_brakes(self):
        """PATH_DECEL goes on along the path: a servo that falls silent in it is left behind no further."""
        r = self.under_power()
        self.way(r, "path", 2.83)
        r.run_us(300_000)
        self.assertEqual(r.do("STOP", kind=0, reserved=0), "ok")
        r.bus.set_silent(1, True)
        heard = r.bus.servo(1).goal()
        r.run_us(200_000)
        self.assertEqual((r.state, r.latch), ("hold", S.LATCH["bus_fault"]))
        self.assertLessEqual(abs(r.view()["goal"][0] - heard), FAR)
        self.assertEqual(told(r), ["bus_fault_latched"], "no stop_done")

    def test_a_path_whose_last_point_nobody_heard_is_not_done(self):
        r = self.under_power()
        self.way(r, "path", 2.83, to=START[0] + 250)
        while r.view()["goal"][0] < START[0] + 100:
            r.cycles(1)
        r.bus.set_silent(1, True)
        r.run_us(500_000)
        self.assertEqual(told(r), ["bus_fault_latched"])

    def test_the_way_on_is_an_activations(self):
        """Behind it nothing of the motion runs, whoever still sends it; a clear, a torque-on and a new path do."""
        r = self.under_power()
        self.way(r, "path", 2.0)
        r.run_us(200_000)
        knew = r.last_state()["stops"]
        r.bus.set_silent(1, True)
        r.run_us(200_000)
        r.bus.set_silent(1, False)
        r.run_us(50_000)
        self.assertEqual((r.state, r.latch), ("hold", 0), "it clears itself when all six answer")
        mark = r.mark()
        path = {"flags": 0, "purpose": 0, "start_at_us": 0, "points": [{"t_us": 500_000, "tick": [2600, *START[1:]]}]}
        self.assertEqual(r.do("TRAJ", stops=knew, **path), "stopped_since", "the program's next piece")
        self.assertEqual(r.writes(mark), [])
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.do("TRAJ", **path), "ok")

    def test_random_silences_of_random_motions(self):
        """Any servos, for any time, again and again, in motions of all six joints: no servo is ever given a goal further from
        the last one it had heard than the rule says and one cycle of the way."""
        most = ends = 0
        for seed in range(8):
            rng = random.Random(seed)
            r = self.under_power((2048, 2465, 2465, 2048, 2048, 2600))
            heard, silent = [s.goal() for s in r.bus.servos], {}
            for _ in range(2500):
                if r.latch and not silent:
                    r.run_us(100_000)
                if r.state == "hold" and not r.latch and not silent:
                    goal, seconds = r.view()["goal"], rng.uniform(0.3, 2.0)
                    to = [max(lo + 5, min(hi - 5, g + rng.randrange(-int(1800 * seconds), int(1800 * seconds)) // (1 + (j == 5))))
                          for j, (g, (lo, hi)) in enumerate(zip(goal, spec.SETPOINT_WINDOWS))]
                    fastest = max(abs(a - b) for a, b in zip(goal, to)) / seconds / 100
                    self.assertEqual(r.do("TRAJ", flags=0, purpose=0, start_at_us=0,
                                          points=[{"t_us": 0, "tick": goal}, {"t_us": round(seconds * 1e6), "tick": to}]), "ok")
                    heard = [s.goal() for s in r.bus.servos]
                if rng.random() < 0.02:
                    for sid in rng.sample(ALL_SIX, rng.choice((1, 1, 2, 6))):
                        r.bus.set_silent(sid, True)
                        silent[sid] = r.now + rng.randrange(10_000, 900_000)
                for sid in [sid for sid, until in silent.items() if r.now >= until]:
                    r.bus.set_silent(sid, False)
                    del silent[sid]
                r.cycles(1)
                now = [s.goal() for s in r.bus.servos]
                for j, (a, b) in enumerate(zip(heard, now)):
                    most = max(most, abs(a - b))
                    self.assertLessEqual(abs(a - b), FAR + fastest + 2, (seed, r.now, j + 1))
                heard = now
            ends += sum(NAME_OF_CODE[e["code"]] == "bus_fault_latched" for e in r.events())
        self.assertGreater(most, FAR * 0.8, "some came close")
        self.assertGreater(ends, 30)


class ASoundArm(MotionCase):
    """What the rule costs: nothing for answers that get lost one by one, a motion for a gap in a fast one."""

    def test_lost_answers_alone_end_no_motion(self):
        for lost in (0.01, 0.05):
            rng = random.Random(int(lost * 1000))
            r = self.under_power()

            class Lossy(fs.Rule):
                def on_reply(self, _sim, _servo, _pkt):
                    return "drop" if rng.random() < lost else None
            r.bus.add_rule(Lossy())
            for k in range(12):
                self.way(r, "path", 2.83, to=END if k % 2 == 0 else START[0])
                r.run_us(1_150_000)
                with self.subTest(lost=lost, k=k):
                    self.assertEqual((r.state, r.latch), ("hold", 0))
            self.assertEqual(told(r), ["traj_done"] * 12)

    def test_how_long_a_gap_may_be(self):
        """The servos hear everything and only their answers are missing: the price of the rule, by speed."""
        for how, speed, goes_on_ms, ends_ms in (("path", 0.3, 480, 540), ("path", 1.2, 100, 140), ("path", 2.83, 30, 70), ("teleop", 4.0, 10, 50)):
            for gap_ms, over in ((goes_on_ms, False), (ends_ms, True)):
                r = self.under_power()
                host = self.way(r, how, speed)
                r.run_us(150_000, host)
                deaf = Deaf(ALL_SIX)
                r.bus.add_rule(deaf)
                r.run_us(gap_ms * 1000, host)
                deaf.on = False
                r.run_us(30_000, host)
                with self.subTest(how=how, speed=speed, gap_ms=gap_ms):
                    self.assertEqual("bus_fault_latched" in told(r), over)


class AnOrdinaryLesson(MotionCase):
    """What every lesson does, again and again, on an arm that hangs in its own weight and whose cable loses one answer in a
    hundred: not one motion ends by itself, not one order is refused."""

    def motion(self, r, rng, how, speed, joint):
        here = r.view()["goal"][joint]
        lo, hi = spec.WINDOWS[joint]
        to = max(lo + 50, min(hi - 50, START[joint] + (400 if here <= START[joint] else -400) + rng.randrange(-60, 60)))
        host = self.way(r, how, speed, to=to, joint=joint)
        return host, int(abs(to - here) * RAD / speed * 1e6) + 300_000

    def lesson(self, seed):
        rng = random.Random(seed)
        r = self.energised(fs.v1_arm(present=START), trace=False)

        class OneInAHundred(fs.Rule):
            """… while the arm is under power. (A torque-on whose own reads get lost says so, as ever.)"""

            def on_reply(self, sim, _servo, _pkt):
                return "drop" if all(sim.torque(sid) for sid in ALL_SIX) and r.state != "hold" and rng.random() < 0.01 else None
        r.bus.add_rule(OneInAHundred())
        expected = []
        for _ in range(3):
            for how, speed in (("path", 0.6), ("path", 1.2), ("path", 2.0), ("path", 2.83), ("teleop", 1.5), ("teleop", 4.0), ("cloud", 1.5)):
                host, lasts = self.motion(r, rng, how, speed, rng.randrange(6))                  # a program, a playback, a leader, a policy
                r.run_us(lasts, host)
                if how == "path":
                    expected.append("traj_done")
                else:
                    self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
            for _ in range(10):                                                                     # a joint by hand control
                goal = list(r.view()["goal"])
                goal[5] += rng.choice((-1, 1)) * 40
                self.assertEqual(r.traj([(100_000, goal)], flags=1), "ok")
                r.run_us(60_000)
            r.run_us(200_000)
            expected.append("traj_done")
            host, _lasts = self.motion(r, rng, "path", 0.6, 0)                                      # „Stopp“, and START again
            r.run_us(100_000, host)
            self.assertEqual(r.do("STOP", kind=0, reserved=0), "ok")
            r.run_us(500_000)
            expected.append("stop_done")
            host, lasts = self.motion(r, rng, "path", 1.2, 1)
            r.run_us(lasts, host)
            expected.append("traj_done")
            r.sb.io0_low = True                                                                     # the board's STOP key, and „aktivieren“
            r.run_us(80_000)
            r.sb.io0_low = False
            r.run_us(80_000)
            expected.append("stop_key")
            self.assertEqual(r.do("CLEAR_LATCH", mask=0x7FF), "ok")
            self.assertEqual(r.do("ENERGISE"), "ok")
            self.assertEqual(r.do("TORQUE_OFF", mask=0x3F, reserved=0), "ok")                       # „weich“, a hand, and power again
            r.run_us(400_000)
            self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual((told(r), r.state, r.latch), (expected, "hold", 0))

    def test_nothing_ends_by_itself(self):
        for seed in range(4):
            with self.subTest(seed=seed):
                self.lesson(seed)


class ALeaderThatDoesNotSend(MotionCase):
    """The setpoints of a teleoperation pause, every servo answers: nobody judges the first one behind the gap (owner, PLAN
    §2.4; SPEC-DECISIONS MD6), until the stream has been silent for a second. Known, not wanted: the leader's hand has gone on
    meanwhile, and the arm follows it there at once, in the servo's own ramp."""

    def gap(self, silent_ms, speed=2.0):
        r = self.under_power()
        host = self.way(r, "teleop", speed)
        r.run_us(200_000, host)
        self.stream_stands = True
        r.run_us(silent_ms * 1000, host)
        stood, mark = r.bus.servo(1).goal(), r.mark()
        self.stream_stands = False
        r.run_us(30_000, host)
        first = next((goal for _t, sid, goal in r.goal_writes(mark) if sid == 1 and goal != stood), stood)
        return round((first - stood) * RAD * 57.2958), r

    def test_the_next_setpoint_is_done_as_it_is(self):
        for silent_ms, degrees in ((100, 12), (300, 35), (600, 69)):
            step, r = self.gap(silent_ms)
            with self.subTest(silent_ms=silent_ms):
                self.assertAlmostEqual(step, degrees, delta=3)
                self.assertEqual((r.state, r.latch), ("teleop", 0))
                self.assertEqual(told(r), [], "nobody is told")

    def test_from_a_second_on_it_is_over(self):
        step, r = self.gap(1050)
        self.assertEqual(step, 0)
        self.assertEqual((r.state, r.latch), ("hold", S.LATCH["teleop_lost"]))


if __name__ == "__main__":
    unittest.main()
