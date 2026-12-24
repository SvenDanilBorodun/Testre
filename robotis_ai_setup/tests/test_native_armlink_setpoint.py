# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Setpoints end to end: the engine's rows and the relay's frames (spec B, B14 acceptance 7; revision 6/7, MD1/MD2/MD6;
main spec §8.3 ``setpoint``; appendix protocol §3.8 ``I_SETPOINT``, §5.4).

``setpoint(q)`` is a rest frame; ``setpoint(q, v_ff, span_s)`` one row with its slope, which the board extrapolates.
A slope the board's R1–R4 would refuse, or a span outside 5–100 ms, reaches the board as a rest frame at the clamped
``q`` (never dropped, counted ``sp_slope_dropped``); a ``q`` beyond a joint's limit arrives clamped like the driver's
samples. The relay's setpoints carry ``v_ff`` 0 with the board's tracker off (HELLO_ACK ``features`` bit 0 clear) and
the EMA-0.5 slope with it on, ``span_us`` 0 in both; a new board session that changes the bit changes the relay's
frames from then on.
"""

from __future__ import annotations

import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import client as C  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402
from edubotics_armlink import teleop  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import convert  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402

POSE = TR.POSE
SPAN = 1 / 30


def moved(pose, joint, delta):
    out = list(pose)
    out[joint] += delta
    return out


class RigCase(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def rig(self, **kw):
        rig = TR.TeleopRig(**kw)
        self.addCleanup(rig.close)
        return rig

    def setpoint_rig(self):
        rig = self.rig(leader_pose=None)
        self.assertTrue(rig.engine.mode("setpoint").ok)
        rig.run_for(0.1)
        return rig

    def last_frame(self, rig, since):
        frames = rig.board_frames("SETPOINT", since_s=since)
        self.assertEqual(len(frames), 1, frames)
        return frames[0][1]


class EngineSetpoints(RigCase):
    def test_one_argument_is_a_rest_frame(self):
        rig = self.setpoint_rig()
        q = moved(POSE, 0, 0.05)
        t = rig.now_s()
        self.assertTrue(rig.engine.setpoint(q))
        rig.run_for(0.2)
        frame = self.last_frame(rig, t)
        self.assertEqual((frame["v_ff"], frame["span_us"]), ([0] * 6, 0))
        self.assertEqual(frame["tick"], convert.command_ticks(q))
        self.assertEqual(rig.goal_ticks(), convert.command_ticks(q))

    def test_a_row_with_its_slope_follows_the_generator(self):
        rig = self.setpoint_rig()
        q = moved(POSE, 0, 0.05)
        v = [0.6, 0, 0, 0, 0, 0]
        t = rig.now_s()
        writes = len(rig.goal_writes())
        self.assertTrue(rig.engine.setpoint(q, v, SPAN))
        rig.run_for(0.2)
        frame = self.last_frame(rig, t)
        expected = convert.setpoint_frame(q, v, SPAN)
        self.assertEqual((frame["tick"], frame["v_ff"], frame["span_us"]),
                         (expected.tick, expected.v_ff, expected.span_us))
        self.assertGreater(frame["v_ff"][0], 0)
        joint1 = [tick for _t, sid, tick in rig.goal_writes()[writes:] if sid == 1]
        end = expected.tick[0] + round(expected.v_ff[0] * expected.span_us / 1e6)
        self.assertEqual(joint1, sorted(joint1), "the goal moves along the slope")
        self.assertLessEqual(abs(joint1[-1] - end), 1, "and stops at q + v_ff·span")
        self.assertGreater(len(set(joint1)), 2, "interpolated over the span, not a jump")

    def test_refused_slopes_go_as_rest_frames(self):
        rig = self.setpoint_rig()
        q = moved(POSE, 0, 0.05)
        too_fast = [spec.SETPOINT_V_TICKS_S[0] * spec.RAD_PER_TICK * 1.5] + [0.0] * 5
        lo_edge = list(POSE)
        lo_edge[0] = convert.tick_to_rad(spec.SETPOINT_WINDOWS[0][0] + 2, 1)
        cases = [("a slope beyond V_j", q, too_fast, SPAN),
                 ("a span of 200 ms (a 5 fps model)", q, [0.3] + [0] * 5, 0.2),
                 ("a span of 2 ms", q, [0.3] + [0] * 5, 0.002),
                 ("a row R4 would refuse", lo_edge, [-0.9] + [0] * 5, 0.1)]
        for label, row, slope, span in cases:
            with self.subTest(label):
                dropped = rig.link.stats["sp_slope_dropped"]
                t = rig.now_s()
                self.assertTrue(rig.engine.setpoint(row, slope, span))
                rig.run_for(0.1)
                frame = self.last_frame(rig, t)
                self.assertEqual((frame["v_ff"], frame["span_us"]), ([0] * 6, 0), "never dropped: a rest frame")
                self.assertEqual(frame["tick"], convert.command_ticks(row))
                self.assertEqual(rig.link.stats["sp_slope_dropped"], dropped + 1)

    def test_beyond_a_limit_is_clamped_never_refused(self):
        rig = self.setpoint_rig()
        q = list(POSE)
        q[0] = spec.JOINT_LIMITS_RAD[0][1] + 0.01
        t = rig.now_s()
        self.assertTrue(rig.engine.setpoint(q))
        rig.run_for(0.2)
        frame = self.last_frame(rig, t)
        self.assertEqual(frame["tick"], convert.command_ticks(q))
        self.assertEqual(frame["tick"][0], convert.rad_to_command_tick(spec.JOINT_LIMITS_RAD[0][1], 1))
        self.assertEqual(rig.goal_ticks()[1:], convert.command_ticks(q)[1:], "the other five follow")

    def test_i_setpoint_carries_the_slope(self):
        armlink_end, engine_end = ipc.in_process_pair(blocking=False)
        client = C.ArmLinkClient(engine_end, threads=False)
        q, v = moved(POSE, 0, 0.05), [0.1, -0.2, 0.0, 0.3, 0.0, 0.05]
        self.assertTrue(client.setpoint(q, v, SPAN))
        client.pump_io(read=False)
        name, fields = ipc.decode(armlink_end.recv_bytes())
        self.assertEqual(name, "I_SETPOINT")
        self.assertEqual((fields["q"], fields["v_ff"], fields["span_us"]), (q, v, 33333))
        self.assertTrue(client.setpoint(q))
        client.pump_io(read=False)
        _name, rest = ipc.decode(armlink_end.recv_bytes())
        self.assertEqual((rest["v_ff"], rest["span_us"]), ([0.0] * 6, 0))


class RelaySetpoints(RigCase):
    def _moving(self, rig, speed=0.3, seconds=0.5):
        """The leader's joint 1 moving at ``speed`` rad/s for ``seconds``; the relay's frames meanwhile."""
        t = rig.now_s()
        start = rig.now_s()
        while rig.now_s() < t + seconds:
            rig.set_leader_pose(moved(POSE, 0, speed * (rig.now_s() - start)))
            rig.run_for(0.005)
        return [f for _t, f in rig.board_frames("SETPOINT", since_s=t)]

    def test_tracker_off_sends_no_slope(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        frames = self._moving(rig)
        self.assertGreater(len(frames), 40)
        self.assertTrue(all(f["v_ff"] == [0] * 6 and f["span_us"] == 0 for f in frames))

    def test_tracker_on_sends_the_ema_slope(self):
        rig = self.rig(tracker=True)
        order, sent, relay = [], [], rig.link._relay       # I_TELEOP_STATE and I_LEADER share one queue: in order
        rig.engine.on_leader = lambda s: order.append(("leader", s))
        rig.engine.on_teleop_state = lambda state, code: (order.append(("teleop", state)),
                                                          rig.teleop_states.append((state, code)))
        rig.link._relay = lambda client, action, asked_ns: (sent.append(asked_ns), relay(client, action, asked_ns))[1]
        self.assertTrue(rig.activate_teleop().ok)
        frames = self._moving(rig, speed=0.3)
        rig.run_for(0.05)
        self.assertTrue(all(f["span_us"] == 0 for f in frames))
        self.assertEqual(teleop.VFF_EMA, 0.5, "a compiled constant (X12 re-tunes it)")
        since = [s.request_mono_ns for kind, s in order[order.index(("teleop", "on")):] if kind == "leader"]
        self.assertEqual(sent[2:], since, "the start's two setpoints, then every reading of the leader, once")
        # Recompute the EMA from the readings that were sent: commanded ticks at the moment of the question.
        reading = {s.request_mono_ns: s for kind, s in order if kind == "leader"}
        expected, v, prev = [], [0.0] * 6, None              # v ← 0.5·v + 0.5·Δtick/Δt, from scratch
        for asked_ns in sent:
            action = reading[asked_ns].action_rad
            ticks = convert.command_ticks(action)
            if prev is not None and asked_ns > prev[1]:
                dt = (asked_ns - prev[1]) / 1e9
                v = [0.5 * a + 0.5 * (b - c) / dt for a, b, c in zip(v, ticks, prev[0])]
            prev = (ticks, asked_ns)
            rad = [x * spec.RAD_PER_TICK * sign for x, sign in zip(v, convert.JOINT_SIGNS)]
            expected.append(convert.setpoint_frame(action, rad, 0, mode="teleop").v_ff)
        got = [f["v_ff"] for _t, f in rig.board_frames("SETPOINT")]
        self.assertGreater(len(got), 40)
        self.assertEqual(got, expected, "the EMA-0.5 slope of the commanded ticks, frame by frame")
        moving = [v[0] for v in got[len(got) // 4:len(frames)]]   # the readings quantise to whole ticks: a mean
        self.assertAlmostEqual(sum(moving) / len(moving), 0.3 / spec.RAD_PER_TICK, delta=15,
                               msg="≈ the leader's speed in ticks/s")

    def test_a_slope_the_board_would_refuse_is_zero(self):
        rig = self.rig(tracker=True)
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.05)                                   # the EMA has its first readings (still: slope 0)
        t = rig.now_s()
        dropped = rig.link.stats["sp_slope_dropped"]
        rig.set_leader_pose(moved(POSE, 0, 0.25))          # a jump: Δ/Δt far beyond V_j
        rig.run_for(0.03)
        frames = [f for _t, f in rig.board_frames("SETPOINT", since_s=t)]
        self.assertEqual(frames[0]["v_ff"], [0] * 6)
        self.assertGreater(rig.link.stats["sp_slope_dropped"], dropped)

    def test_the_slope_starts_fresh_at_every_teleop_on(self):
        # A second TELEOP never inherits the first one's slope (the EMA is reset at every teleop_on): its first
        # frame carries v_ff 0 though the leader moved fast before the first ended.
        rig = self.rig(tracker=True)
        self.assertTrue(rig.activate_teleop().ok)
        self._moving(rig, speed=0.4, seconds=0.4)
        self.assertTrue(rig.engine.teleop_off().ok)
        self.assertTrue(rig.engine.mode("hold").ok)
        rig.set_leader_pose(moved(POSE, 0, 0.3))
        rig.run_for(0.2)
        t = rig.now_s()
        self.assertTrue(rig.activate_teleop().ok)       # PREPARE, glide, PREPARE: no SETPOINT before ON
        rig.run_for(0.05)
        frames = [f for _t, f in rig.board_frames("SETPOINT", since_s=t)]
        self.assertTrue(frames)
        self.assertEqual(frames[0]["v_ff"], [0] * 6, "the first frame of a TELEOP has no inherited slope")

    def test_a_new_session_that_changes_the_bit_changes_the_relay(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        self.assertTrue(all(f["v_ff"] == [0] * 6 for f in self._moving(rig, seconds=0.3)))
        rig.port.features_override = 1                     # the firmware after an update: the tracker on
        self.assertEqual(rig.board.connect().code, "ok")
        rig.run_for(0.1)
        self.assertEqual(rig.teleop_state()[0], "lost", "a new board session ends teleop")
        self.assertTrue(rig.engine.mode("hold").ok)
        self.assertTrue(rig.activate_teleop().ok)
        frames = self._moving(rig, seconds=0.3)
        self.assertTrue(any(f["v_ff"][0] != 0 for f in frames), "the relay sends the slope from then on")


if __name__ == "__main__":
    unittest.main()


class EngineSetpointsAroundTeleop(RigCase):
    """The relay owns the board's setpoints from PREPARE on: an engine setpoint (a faulty engine's) never reaches the
    board while teleop is PREPARED or ON, while a MODE TELEOP is on its way, nor while the board still says TELEOP
    after teleop ended (verification of B14, MINOR-3)."""

    FAR = moved(POSE, 0, 0.6)

    def _engine_streams(self, rig):
        rig.setpoint_q = self.FAR
        rig.setpoint_hz = 30

    def _far_frames(self, rig, since_s=0.0):
        far = convert.command_ticks(self.FAR)[0]
        return [f for _t, f in rig.board_frames("SETPOINT", since_s=since_s) if f["tick"][0] == far]

    def test_never_from_prepare_through_the_handover(self):
        rig = self.rig()
        prep = rig.engine.teleop_prepare()
        self.assertTrue(prep.result.ok)
        self._engine_streams(rig)
        t = rig.now_s()
        self.assertTrue(rig.sync_glide(prep.leader_action_q).ok)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        rig.sb.answer_late("MODE", 40_000)                  # the MODE TELEOP on its way for 40 ms
        self.assertTrue(rig.engine.teleop_on().ok)
        rig.run_for(0.3)
        self.assertEqual(self._far_frames(rig, t), [], "no engine setpoint reached the board")
        far = convert.command_ticks(self.FAR)[0]
        self.assertTrue(all(tick < far - 100 for _t, sid, tick in rig.goal_writes() if sid == 1))
        self.assertGreater(rig.link.stats["sp_dropped_teleop"], 10)

    def test_after_teleop_the_engine_moves_the_arm_again(self):
        # The MODE TELEOP's pending id is forgotten once a STATE reflects it (verification of B14, round 2, N20):
        # after teleop_off and MODE SETPOINT the engine's setpoints reach the board again (Cloud-Inferenz's path).
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)
        self.assertTrue(rig.engine.teleop_off().ok)
        self.assertTrue(rig.engine.mode("setpoint").ok)
        rig.run_for(0.1)
        start = rig.follower_q()[0]
        rig.setpoint_q = moved(rig.follower_q(), 0, 0.2)
        rig.setpoint_hz = 30
        rig.run_for(2.0)
        self.assertAlmostEqual(rig.follower_q()[0] - start, 0.2, delta=0.01)
        self.assertEqual(rig.link.stats["sp_dropped_teleop"], 0)

    def test_never_while_the_board_still_says_teleop(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)

        def pulled(data):
            raise OSError("the leader's adapter was removed")

        rig.leader_port.write = pulled                     # LOST leader_lost; the board stays in TELEOP until its
        rig.run_until(lambda: rig.teleop_state()[0] == "lost", limit_s=1.0)   # stream watchdog latches
        self._engine_streams(rig)
        t = rig.now_s()
        rig.run_until(lambda: rig.latch_mask(), limit_s=2.0)
        latched = rig.now_s()
        self.assertEqual(self._far_frames(rig, t), [], "none while the board was in TELEOP")
        self.assertGreater(latched - t, 0.02)
