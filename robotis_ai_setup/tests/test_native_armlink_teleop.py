# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The teleop relay, the handover gate and the engine-liveness gate end to end (spec B, B14 acceptance 1–5,
10–12; main spec §8.3, §8.5; appendix protocol §5.5).

The world runs on one injected time line (``edubotics_devboard.teleop_rig``): the fake engine is the real
``ArmLinkClient`` without threads, the arm link is the real ``ArmLink`` core stepped on the same thread, the
follower is the soft board (the firmware core with the kernel) on the simulated V1, the leader a simulated
bus behind a ``FakeSerial``. A class whose name says ``RealProcess`` runs the arm link's real ``main`` as a child
process on a real pipe on the wall clock (``edubotics_devboard.armlink_child``); its bounds are loose (FX-E3:
± 200 ms, p99 only, never a max), the tight numbers are S11's and the benches'.
"""

from __future__ import annotations

import ast
import json
import math
import os
import random
import re
import sys
import tempfile
import threading
import time
import unittest
from multiprocessing import Pipe
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import arm_spec  # noqa: E402
import hostbuild  # noqa: E402
import reference_paths  # noqa: E402
from edubotics_armlink import __main__ as armlink_main  # noqa: E402
from edubotics_armlink import client as C  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402
from edubotics_armlink import leader_bus as lb  # noqa: E402
from edubotics_armlink import link as K  # noqa: E402
from edubotics_armlink import teleop  # noqa: E402
from edubotics_armlink.discovery import LeaderLink  # noqa: E402
from edubotics_armlink.transport import Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import frame, texts_de, unpack  # noqa: E402
from edubotics_devboard import children  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402

TELEOP = S.STATE["teleop"]
HOLD = S.STATE["hold"]
LATCH = S.LATCH
MODE_HOLD = ipc.encode_op_fields("mode", {"value": G.MODE_HOLD, "stops": 0})
POSE = TR.POSE                       # a pose well inside every window (radians, follower order)
TELEOP_PY = os.path.join(_REPO, "native", "armlink", "edubotics_armlink", "teleop.py")
HANG_GUARD_S = 30.0


class RigCase(unittest.TestCase):
    """A case on the soft board: the C compiler is required (review CI-20)."""

    def setUp(self):
        hostbuild.need_compiler(self)

    def rig(self, **kw):
        rig = TR.TeleopRig(**kw)
        self.addCleanup(rig.close)
        return rig


def moved(pose, joint, delta):
    out = list(pose)
    out[joint] += delta
    return out


def prepared_rig(case):
    """A rig with teleop PREPARED next to the leader: PREPARE, the sync glide, PREPARE again."""
    rig = case.rig()
    prep = rig.engine.teleop_prepare()
    case.assertTrue(prep.result.ok, prep)
    case.assertTrue(rig.sync_glide(prep.leader_action_q).ok)
    case.assertTrue(rig.engine.teleop_prepare().result.ok)
    return rig


def stops_sent(rig, since_s):
    """The frames after ``since_s`` that would stop or hold the board on the arm link's own initiative."""
    return [(t, n) for t, n in ((t, "STOP") for t, _f in rig.board_frames("STOP", since_s))] + \
        [(t, "MODE") for t, _f in rig.board_frames("MODE", since_s)] + \
        [(t, "TORQUE_OFF") for t, _f in rig.board_frames("TORQUE_OFF", since_s)]


# ── 1 ─────────────────────────────────────────────────────────────────────────
class NoAutoResume(RigCase):
    def test_teleop_stays_off_after_link_returns(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.3)
        rig.relay_paused = True                              # the relay stalls; heartbeats go on
        rig.run_for(1.2)
        self.assertTrue(rig.latch_mask() & LATCH["teleop_lost"], "the board's stream watchdog latched")
        self.assertEqual(rig.teleop_state(), ("lost", "teleop_lost"))
        writes = len(rig.goal_writes())
        rig.relay_paused = False                             # the relay returns, the leader moves on
        rig.set_leader_pose(moved(POSE, 0, 0.2))
        rig.run_for(1.0)
        self.assertEqual(rig.goal_writes()[writes:], [], "no automatic resume: the goals do not change")
        self.assertEqual(rig.teleop_state(), ("lost", "teleop_lost"))
        self.assertEqual(rig.board_frames("SETPOINT", since_s=rig.now_s() - 1.0), [])
        # Only the engine's activation brings it back: clear the latch, PREPARE, the sync TRAJ, TELEOP_ON.
        self.assertTrue(rig.engine.clear_latch({"teleop_lost"}).ok)
        self.assertTrue(rig.activate_teleop().ok)
        self.assertEqual(rig.teleop_state(), ("on", "ok"))
        before = len(rig.goal_writes())
        rig.set_leader_pose(moved(POSE, 0, 0.3))
        rig.run_for(0.5)
        self.assertGreater(len(rig.goal_writes()), before, "after the activation the relay drives the arm")


    def test_teleop_on_after_lost_needs_a_new_prepare(self):
        # The PREPARE before the LOST is spent: teleop_on without a new one is refused and nothing moves.
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.relay_paused = True
        rig.run_for(1.2)
        self.assertEqual(rig.teleop_state(), ("lost", "teleop_lost"))
        rig.relay_paused = False
        self.assertTrue(rig.engine.clear_latch({"teleop_lost"}).ok)
        rig.run_for(0.1)
        t = rig.now_s()
        result = rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code), (False, "teleop_prepare_stale"))
        rig.run_for(0.3)
        self.assertEqual(rig.teleop_state(), ("lost", "teleop_lost"))
        self.assertEqual(rig.board_frames("MODE", since_s=t), [], "no MODE TELEOP")
        self.assertEqual(rig.board_frames("SETPOINT", since_s=t), [])


class HandoverRace(RigCase):
    """A latch while ``teleop_on`` waits for its MODE answer (verification of B14, MAJOR-1): the board latched and
    holds; teleop is LOST with that latch's code and never ON without a new PREPARE, glide and ``teleop_on``."""

    def _prepared(self):
        return prepared_rig(self)

    def test_a_latch_during_the_mode_wait_ends_it_lost(self):
        for ack_delay_us in (80_000, 150_000):
            with self.subTest(ack_delay_ms=ack_delay_us / 1000):
                rig = self._prepared()
                rig.sb.answer_late("MODE", ack_delay_us)         # the board applies it at once, answers late
                # The stop key, pressed meanwhile (held past the board's debounce: latched before the ACK arrives).
                rig.after(0.005, lambda r=rig: setattr(r.sb, "io0_low", True))
                rig.after(0.095, lambda r=rig: setattr(r.sb, "io0_low", False))
                result = rig.engine.teleop_on()
                self.assertEqual((result.ok, result.code), (False, "stop_key"))
                rig.run_for(1.0)
                self.assertNotIn("on", [state for state, _code in rig.teleop_states], "never ON")
                self.assertEqual(rig.teleop_state(), ("lost", "stop_key"))
                self.assertEqual(rig.latch_mask(), LATCH["stop_key"])
                self.assertEqual(rig.link.stats["relay_setpoints"], 0, "the relay sent nothing")
                rig.run_for(2.0)
                self.assertEqual(rig.teleop_state(), ("lost", "stop_key"))
                self.assertEqual(rig.link.stats["relay_setpoints"], 0)
                self.assertEqual(rig.board_frames("SETPOINT"), [])

    def test_an_engine_stop_during_the_mode_wait_ends_it_off(self):
        rig = self._prepared()
        rig.sb.answer_late("MODE", 150_000)
        rig.after(0.020, lambda: rig.raw_request(9301, "teleop_off"))
        result = rig.engine.teleop_on()
        self.assertFalse(result.ok)
        rig.run_for(0.5)
        self.assertNotIn("on", [state for state, _code in rig.teleop_states])
        self.assertEqual(rig.teleop_state(), ("off", "ok"))
        self.assertEqual(rig.raw_reply(9301), ("ok", 0))
        self.assertEqual(rig.board_frames("SETPOINT"), [])


class TeleopOnFreshness(RigCase):
    def after(self, seconds, what):
        """``teleop_on`` while the PC does not get round to ``what`` for ``seconds``; its result and how long it took."""
        rig = prepared_rig(self)
        setattr(rig, what, True)
        rig.run_for(0.08)                                        # the newest reading is older than FRESH_S
        rig.after(seconds, lambda: setattr(rig, what, False))
        start = rig.now_s()
        return rig, rig.engine.teleop_on(), rig.now_s() - start

    def test_a_pc_that_is_slow_for_a_moment_is_waited_for(self):
        """Measured on a busy Mac: the newest STATE up to 112 ms old, the leader's reading up to 58. The student who pressed
        just then read „beschäftigt“, or that the leader does not answer any more."""
        for what in ("board_paused", "relay_paused"):
            with self.subTest(what):
                rig, result, took_s = self.after(0.1, what)
                self.assertTrue(result.ok, result)
                self.assertEqual(rig.teleop_state(), ("on", "ok"))
                self.assertLess(took_s, 0.3)

    def test_the_app_hears_no_before_it_stops_listening(self):
        """Else it would hear „beschäftigt“ and the arm would follow all the same."""
        for what, code in (("board_paused", "busy"), ("relay_paused", "leader_lost")):
            with self.subTest(what):
                rig, result, took_s = self.after(60.0, what)
                self.assertEqual((result.ok, result.code), (False, code))
                self.assertLess(took_s, teleop.FRESH_WITHIN_S + 0.05)
                self.assertEqual(rig.teleop_state(), ("prepared", "ok"))
        rig = prepared_rig(self)
        rig.board_paused = True
        rig.run_for(0.08)
        rig.after(0.1, lambda: setattr(rig, "board_paused", False))
        start, waits, client = rig.now_s(), [], rig.board
        with mock.patch.object(client, "wait", side_effect=lambda pending, seconds, wait=client.wait: (
                waits.append((rig.now_s() - start, seconds)), wait(pending, seconds))[1]):
            self.assertTrue(rig.engine.teleop_on().ok)
        self.assertGreater(waits[0][0], 0.05)
        for waited, left in waits:                               # for the MODE, and for the one behind the first setpoint
            self.assertLessEqual(waited + left, K.REQUEST_WAIT_S + 0.001)

    def waiting(self, meanwhile):
        """``teleop_on`` that waits for the leader; 50 ms later ``meanwhile(rig)``. Its answer, and when it was asked."""
        rig = prepared_rig(self)
        rig.relay_paused = True
        rig.run_for(0.08)
        rig.after(0.05, lambda: meanwhile(rig))
        asked_s = rig.now_s()
        return rig, rig.engine.teleop_on(), asked_s

    def test_a_stop_gets_through_while_a_start_waits(self):
        """On a thread of its own, as in the process: the wait holds nothing that a STOP needs."""
        rig = prepared_rig(self)
        rig.relay_paused = True
        rig.run_for(0.08)
        asked_s, sleep, stops, through = rig.now_s(), rig.link._sleep, [], []
        body = ipc.encode("I_REQUEST", {"req": 9500, "op": ipc.OPS["stop"], "op_payload": bytes([G.STOP_KIND_PATH_DECEL])})

        def waits(seconds):
            if not stops:
                stops.append(threading.Thread(target=rig.link.on_frame, args=(body, rig.now_ns()), daemon=True))
                stops[0].start()
                stops[0].join(HANG_GUARD_S / 3)
                through.append(not stops[0].is_alive())           # asserted below: the arm link answers for whatever is raised
            sleep(seconds)

        rig.link._sleep = waits
        result = rig.engine.teleop_on()
        self.assertEqual(through, [True], "the start did wait, and the STOP did not wait for it")
        self.assertEqual((result.ok, result.code), (False, "busy"))
        stopped = rig.board_frames("STOP", since_s=asked_s)
        self.assertEqual(len(stopped), 1)
        self.assertLess(stopped[0][0] - asked_s, 0.02)
        self.assertEqual(rig.board_frames("MODE", since_s=asked_s), [])

    def test_what_ends_the_teleoperation_while_a_start_waits_is_its_answer(self):
        """As in the wait for the board's MODE; the student read that the preparation was too old."""
        def cable(rig):
            rig.leader_port.write = mock.Mock(side_effect=OSError("the device was removed"))
            rig.relay_paused = False

        for code, meanwhile in (("stop_key", lambda rig: setattr(rig.sb, "io0_low", True)), ("leader_lost", cable),
                                ("link_lost", lambda rig: setattr(rig.port, "failed", True))):
            with self.subTest(code):
                rig, result, asked_s = self.waiting(meanwhile)
                self.assertEqual(rig.teleop_state(), ("lost", code))
                self.assertEqual((result.ok, result.code), (False, code))
                self.assertEqual(rig.board_frames("MODE", since_s=asked_s), [])

    def test_a_leader_that_goes_just_before_the_board_is_asked(self):
        """Judged with a leader, and there is none any more: the board must not wait for one."""
        rig = prepared_rig(self)
        rig.link.before_mode_teleop = lambda: rig.link._leader_lost(OSError("the device was removed"), rig.link.leader)
        asked_s, result = rig.now_s(), rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code), (False, "leader_lost"))
        self.assertEqual(rig.board_frames("MODE", since_s=asked_s), [])

    def test_a_stale_follower_state_is_busy(self):
        rig = prepared_rig(self)
        rig.board_paused = True                                  # the host reads nothing: the newest STATE ages
        rig.run_for(0.1)
        t = rig.now_s()
        result = rig.engine.teleop_on()
        rig.board_paused = False
        self.assertEqual((result.ok, result.code), (False, "busy"))
        rig.run_for(0.2)
        self.assertEqual(rig.teleop_state(), ("prepared", "ok"))
        self.assertEqual(rig.board_frames("MODE", since_s=t), [], "the board was not asked")

    def test_a_stale_leader_sample_is_leader_lost(self):
        rig = prepared_rig(self)
        rig.relay_paused = True                                  # no leader read for 100 ms
        rig.run_for(0.1)
        t = rig.now_s()
        result = rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code), (False, "leader_lost"))
        self.assertEqual(rig.teleop_state(), ("prepared", "ok"))
        self.assertEqual(rig.board_frames("MODE", since_s=t), [])


class AfterAStandStill(RigCase):
    """The arm link's process gets no processor for a moment. When it goes on, the ports still hold what the arms answered
    before, with the poses of then. An age counts from the last moment a reading was certainly true, never from the moment
    it was fetched: else such a pose passes for new, and an arm begins to follow a leader that is somewhere else."""

    FAR = 0.8                                                    # rad: what the bound of 0.30 exists to refuse

    def stood(self, rig):
        self.assertEqual(rig.stood_still, 1, "the process did stand still")

    def refused(self, rig, code, since_s):
        result = rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code), (False, code))
        rig.run_for(0.2)
        self.assertEqual(rig.board_frames("MODE", since_s=since_s), [], "the board was not asked")
        self.assertEqual(rig.board_frames("SETPOINT", since_s=since_s), [])

    def test_a_reading_of_the_leader_from_before_starts_nothing(self):
        rig = prepared_rig(self)
        rig.run_for(0.1)
        rig.after(0.05, lambda: rig.set_leader_pose(moved(POSE, 0, self.FAR)))
        rig.stand_still_in_a_reading(0.6)
        self.assertTrue(rig.run_until(lambda: rig.stood_still, 0.1))
        newest, t = rig.leaders[-1], rig.now_s()
        self.assertGreater(newest.arrival_mono_ns - newest.request_mono_ns, 600_000_000, "it lay in the port")
        self.assertEqual(newest.ok_mask, 63)
        self.assertAlmostEqual(newest.action_rad[0], POSE[0], delta=0.01, msg="and is whole, with the pose of before")
        rig.board.pump()                                         # the board's reader is the first to go on
        self.refused(rig, "teleop_not_synced", t)

    def test_a_state_of_the_board_from_before_starts_nothing(self):
        """The follower was on a glide away from the leader, and the port kept the first of its STATEs only."""
        rig = prepared_rig(self)
        rig.port_holds = 4096                                    # what a Windows driver keeps unless it is asked for more
        away = [(0.8 * k / 10, moved(POSE, 0, -0.5 * k / 10)) for k in range(1, 11)]
        self.assertTrue(rig.engine.traj(list(spec.JOINT_NAMES), away, purpose="sync_glide").ok)
        rig.run_for(0.05)
        rig.stand_still(0.8)
        rig.port_holds = None
        t = rig.now_s()
        rig.link.relay_tick(rig.now_ns())                        # the relay is the first to go on, …
        rig.board.pump()                                         # … then the board's reader
        off = abs(rig.latest_state()["pos"][0] - TR.ticks_of(POSE)[0]) * spec.RAD_PER_TICK
        self.assertLess(off, 0.29, "what it found would do for a start")
        self.assertGreater(abs(rig.follower_q()[0] - POSE[0]), 0.35, "the arm has gone on")
        self.refused(rig, "teleop_not_synced", t)

    def test_what_was_judged_is_still_fresh_when_the_board_is_asked(self):
        rig = prepared_rig(self)
        rig.after(0.05, lambda: rig.set_leader_pose(moved(POSE, 0, self.FAR)))

        def between():
            if not rig.stood_still:
                rig.stand_still(0.6)

        rig.link.before_mode_teleop, t = between, rig.now_s()
        self.refused(rig, "teleop_not_synced", t)
        self.stood(rig)

    def test_a_prepare_says_how_old_its_readings_are(self):
        rig = prepared_rig(self)
        rig.stand_still_in_a_reading(0.6, nth=teleop.PREPARE_READS)
        with mock.patch.object(rig.link, "relay_tick"):          # else the relay asks one of the questions counted
            prep = rig.engine.teleop_prepare()
        self.stood(rig)
        self.assertTrue(prep.result.ok, prep)
        self.assertGreaterEqual(prep.leader_age_s, 0.6)

    def test_a_prepare_says_how_old_the_follower_is(self):
        for leader in (None, POSE):                              # without a leader it answers at once
            with self.subTest(leader=leader):
                rig = self.rig(leader_pose=leader)
                rig.board_paused = True
                rig.run_for(0.4)
                late, seen = rig.link._state, rig.now_ns()
                rig.link._on_board_state(rig.board, late._replace(arrival_mono_ns=seen))
                prep = rig.engine.teleop_prepare()
                since_s = (rig.now_ns() - seen) / 1e9
                self.assertGreaterEqual(prep.follower_age_s, since_s + 0.39, "it was taken before the pause")

    def test_the_leader_is_never_said_to_be_slower_than_it_is(self):
        """The app plans its glide from a leader that is held still; whether it is, this number says."""
        for nth in (1, 2, 3, 10, teleop.PREPARE_READS - 2, teleop.PREPARE_READS - 1, teleop.PREPARE_READS):
            with self.subTest(reading=nth):
                rig = self.rig()
                rig.leader_bus.add_rule(LeaderScript(TR.ticks_of(POSE), 1, 0.20, noise=(0,)))
                rig.stand_still_in_a_reading(0.3, nth=nth)
                prep = rig.engine.teleop_prepare()
                self.stood(rig)
                self.assertTrue(prep.result.ok, prep)
                self.assertGreaterEqual(prep.leader_speed_rad_s[1], 0.20 - 0.005)

    def test_a_prepare_is_as_old_as_its_first_question(self):
        rig = self.rig()
        rig.stand_still_in_a_reading(0.4)
        with mock.patch.object(teleop, "PREPARE_MAX_AGE_S", 0.5):
            self.assertTrue(rig.engine.teleop_prepare().result.ok)
            self.stood(rig)
            self.refused(rig, "teleop_prepare_stale", rig.now_s())

    def test_the_relay_says_no_higher_speed_than_the_leader_has(self):
        rig = self.rig(tracker=True)
        self.assertTrue(rig.activate_teleop().ok)
        rig.leader_bus.add_rule(LeaderScript(TR.ticks_of(POSE), 0, 0.5, noise=(0,)))
        rig.run_for(0.2)
        t = rig.now_s()
        rig.stand_still_in_a_reading(0.03)
        rig.run_for(0.2)
        self.stood(rig)
        said = [abs(f["v_ff"][0]) * spec.RAD_PER_TICK for _t, f in rig.board_frames("SETPOINT", since_s=t)]
        self.assertGreater(len(said), 10)
        self.assertLess(max(said), 0.6)


class TheFirstSetpoint(RigCase):
    """The first setpoint after a start is held to the start's own bound (owner, 2026-12-24,
    ``D-20261224-first-step-of-a-teleop-start``): between the judgement and it lie the board's answer and a reading, and a
    program that stands still just then finds the leader somewhere else. Beyond the bound nothing is sent, the board is out of
    TELEOP again, and the start is answered as one that was not in step. An arm that follows already is not judged."""

    FAR = 0.8

    def elsewhere(self, rig, joint=0, by=FAR, still_s=0.6):
        """2 ms after the app asked the process stands still, and somebody turns a joint of the leader."""
        def stand():
            rig.after(0.05, lambda: rig.set_leader_pose(moved(POSE, joint, by)))
            rig.stand_still(still_s)
        rig.after(0.002, stand)

    def not_followed(self, rig, code, detail=None, answered_s=1.0):
        """The start is answered with ``code``, and the board and the arm are as before it."""
        goals, since, t = rig.goal_ticks(), len(rig.goal_writes()), rig.now_s()
        result = rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code), (False, code))
        if detail is not None:
            self.assertEqual(result.detail, detail)
        self.assertLess(rig.now_s() - t, answered_s)
        self.assertEqual([f["mode"] for _t, f in rig.board_frames("MODE", since_s=t)], [G.MODE_TELEOP, G.MODE_HOLD], "the board had been asked")
        self.assertEqual(rig.board_frames("SETPOINT", since_s=t), [])
        self.assertNotIn(("on", "ok"), rig.teleop_states, "the app never heard that the arm follows")
        self.assertEqual(rig.teleop_state(), ("prepared", "ok"))
        rig.run_for(1.5)                                        # longer than any watchdog of the board waits
        self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0), "no latch stands in the next start's way")
        self.assertEqual(rig.goal_ticks(), goals)
        self.assertTrue(all(abs(tick - goals[spec.SERVO_IDS.index(sid)]) <= 1 for _t, sid, tick in rig.goal_writes()[since:]), "the arm did not move")

    def test_a_leader_that_is_elsewhere_by_then_is_not_followed(self):
        for joint, by in ((0, self.FAR), (1, 0.35), (2, 0.35), (3, -0.35), (4, -0.35), (5, 0.35)):
            with self.subTest(joint=joint + 1):
                rig = prepared_rig(self)
                self.elsewhere(rig, joint, by)
                self.not_followed(rig, "teleop_not_synced", joint + 1)
                self.assertEqual(rig.stood_still, 1)

    def test_the_next_start_works_at_once(self):
        rig = prepared_rig(self)
        self.elsewhere(rig)
        self.assertEqual(rig.engine.teleop_on().code, "teleop_not_synced")
        self.assertTrue(rig.activate_teleop().ok, "PREPARE, the glide to where the leader is now, and the start")
        rig.run_for(0.3)
        self.assertEqual((rig.teleop_state(), rig.latch_mask()), (("on", "ok"), 0))
        self.assertAlmostEqual(rig.follower_q()[0], POSE[0] + self.FAR, delta=0.03)

    def test_every_start_is_one(self):
        """Also the second, after a teleoperation that ran."""
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.3)
        self.assertTrue(rig.engine.teleop_off().ok)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        self.elsewhere(rig)
        rig.teleop_states.clear()
        rig.teleop_states.append(("prepared", "ok"))
        self.not_followed(rig, "teleop_not_synced", 1)

    def test_a_pose_from_before_a_stand_still_is_no_first_setpoint(self):
        """The process stood still in the very reading the first setpoint would be made of: its pose is in step, and old."""
        rig = prepared_rig(self)
        rig.sb.answer_late("MODE", 30_000)                      # a reading of the leader falls into the wait
        rig.after(0.05, lambda: rig.set_leader_pose(moved(POSE, 0, self.FAR)))
        rig.after(0.002, lambda: rig.stand_still_in_a_reading(0.6))
        self.not_followed(rig, "teleop_not_synced", 1)
        self.assertEqual(rig.stood_still, 1)

    def test_a_leader_that_is_not_read_any_more(self):
        rig = prepared_rig(self)
        rig.sb.answer_late("MODE", 80_000)                      # the board enters TELEOP at once; what was judged grows old
        rig.after(0.002, lambda: setattr(rig, "relay_paused", True))
        self.not_followed(rig, "leader_lost")

    def test_a_board_that_is_not_heard_any_more(self):
        """What the leader is compared with has to be as new as the leader's reading."""
        rig = prepared_rig(self)
        rig.sb.answer_late("MODE", 80_000)
        deliver = rig.link._on_board_state
        rig.after(0.002, lambda: setattr(rig.link, "_on_board_state", lambda *_a: None))
        rig.after(0.8, lambda: setattr(rig.link, "_on_board_state", deliver))
        self.not_followed(rig, "busy")

    def test_a_stop_between_the_two_judgements_wins(self):
        rig = prepared_rig(self)
        rig.sb.answer_late("MODE", 80_000)
        rig.after(0.002, lambda: setattr(rig, "relay_paused", True))
        deliver = rig.link._on_board_state

        def stop():
            rig.raw_request(9502, "stop", bytes([G.STOP_KIND_PATH_DECEL]))
            rig.link._on_board_state = lambda *_a: None         # what the board makes of it is not heard yet
        rig.after(0.150, stop)
        rig.after(0.250, lambda: setattr(rig.link, "_on_board_state", deliver))
        t = rig.now_s()
        self.assertEqual(rig.engine.teleop_on().code, "busy")
        rig.relay_paused = False
        rig.run_for(0.3)
        self.assertEqual(rig.raw_reply(9502), ("ok", 0))
        self.assertEqual(len(rig.board_frames("STOP", since_s=t)), 1)
        self.assertEqual([f["mode"] for _t, f in rig.board_frames("MODE", since_s=t)], [G.MODE_TELEOP], "the STOP has ended it")
        self.assertEqual((rig.board_frames("SETPOINT", since_s=t), rig.teleop_state()), ([], ("off", "ok")))

    # ── the way to the board, which nobody sees stand still ─────────────────
    def held_behind_the_first(self, rig, seconds, by):
        """The way to the board stands still from the moment the first setpoint is written, and the leader is turned by ``by``."""
        write, port, seen = rig.port.write, rig.port, frame.StreamDecoder()

        def first(data):
            written = write(data)
            if port.held is None and any(unpack(packet)[0] == "SETPOINT" for packet in seen.feed(bytes(data))):
                port.write = write
                rig.hold_the_way(seconds)
                rig.after(0.01, lambda: rig.set_leader_pose(moved(POSE, 0, by)))
            return written
        port.write = first

    def farthest_setpoint(self, rig, since_s):
        there = TR.ticks_of(POSE)[0]
        return max([abs(f["tick"][0] - there) * spec.RAD_PER_TICK for _t, f in rig.board_frames("SETPOINT", since_s=since_s)], default=0.0)

    @staticmethod
    def given_up(rig):
        """A start whose MODE lies on a way that stands still for longer than its answer is waited for. A heartbeat lies there before it,
        so the board, which hears both at once, takes it for one of now."""
        rig.run_for(0.01)                      # not a heartbeat of the new session in its first moment: then a path is answered „bad_mode“
        rig.hold_the_way(1.2, apart_s=0.004)
        rig.run_for(0.06)
        return rig.engine.teleop_on().code

    def test_nothing_queues_up_behind_the_first_setpoint(self):
        """The board takes the newest of what comes in a cycle: what queued up while the way stood still would be its first."""
        for held_s, code in ((0.6, "teleop_not_synced"), (0.15, "teleop_not_synced")):
            with self.subTest(held_s=held_s):
                rig = prepared_rig(self)
                self.held_behind_the_first(rig, held_s, self.FAR)
                t = rig.now_s()
                answer = rig.engine.teleop_on()
                self.assertEqual((answer.ok, answer.code), (False, code))
                self.assertLess(rig.now_s() - t, 1.8)
                self.assertNotIn(("on", "ok"), rig.teleop_states)
                rig.run_for(2.0)
                self.assertLess(self.farthest_setpoint(rig, t), 0.05, "one setpoint, and it was in step")
                self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))
                self.assertAlmostEqual(rig.follower_q()[0], POSE[0], delta=0.05)
                self.assertTrue(rig.activate_teleop().ok, "and the next start works")

    def test_a_way_that_stood_still_for_a_moment_costs_no_start(self):
        for held_s in (0.15, 0.45, 0.9):
            for when in ("behind the first setpoint", "before the first question"):
                rig = prepared_rig(self)
                if when == "before the first question":
                    rig.hold_the_way(held_s, apart_s=0.004)
                else:
                    self.held_behind_the_first(rig, held_s, 0.05)
                with self.subTest(held_s=held_s, when=when):
                    self.assertTrue(rig.engine.teleop_on().ok)
                    rig.run_for(0.5)
                    self.assertEqual((rig.teleop_state(), rig.latch_mask()), (("on", "ok"), 0))

    def test_a_way_that_stands_still_behind_the_first_setpoint_for_longer_ends_the_start(self):
        """The board has heard no setpoint for its own second, and holds the arm by itself."""
        rig = prepared_rig(self)
        self.held_behind_the_first(rig, 1.2, self.FAR)
        t = rig.now_s()
        self.assertFalse(rig.engine.teleop_on().ok)
        self.assertLess(rig.now_s() - t, 1.8)
        rig.run_for(2.0)
        self.assertLess(self.farthest_setpoint(rig, t), 0.05)
        self.assertNotIn(("on", "ok"), rig.teleop_states)
        self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", LATCH["teleop_lost"]))
        self.assertAlmostEqual(rig.follower_q()[0], POSE[0], delta=0.05)

    def test_a_start_that_ends_busy_is_over(self):
        """The process stands still between a look and what it would send, in each of the three steps, and the leader is turned
        meanwhile. The look is thrown away; when the next STATE is not there at once either, the patience is over and the answer is
        „busy“ (seen on GitHub's Windows, 2026-12-25). It means the same as „not in step“: nothing far was sent, and nothing comes
        later."""
        for step in (1, 2, 3):
            with self.subTest(step=step):
                rig = prepared_rig(self)
                core, asked, deliver = rig.link, [], rig.link._on_board_state          # noqa: SLF001
                in_step = core._in_step                                                # noqa: SLF001

                def stands_still():
                    core._on_board_state = lambda *_state: None                        # noqa: SLF001 - the backlog comes first
                    rig.after(0.02, lambda: rig.set_leader_pose(moved(POSE, 0, self.FAR)))
                    rig.stand_still(0.42)
                    rig.after(0.05, lambda: setattr(core, "_on_board_state", deliver))

                def judged(gen, by_ns, act, between=None):
                    asked.append(1)
                    return in_step(gen, by_ns, act, stands_still if len(asked) == step else between)
                core._in_step = judged                                                 # noqa: SLF001
                goals, t = rig.goal_ticks(), rig.now_s()
                answer = rig.engine.teleop_on()
                self.assertEqual((answer.code, rig.stood_still), ("busy", 1))
                self.assertLess(rig.now_s() - t, 1.8)
                rig.run_for(2.0)
                self.assertEqual(len(rig.board_frames("SETPOINT", since_s=t)), 1 if step == 3 else 0)
                self.assertLess(self.farthest_setpoint(rig, t), 0.01)
                self.assertTrue(all(abs(a - b) <= 1 for a, b in zip(rig.goal_ticks(), goals)))
                self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))
                self.assertNotIn(("on", "ok"), rig.teleop_states)

    def test_a_start_that_is_later_than_the_app_waits_does_not_begin(self):
        """The app gives up after 2.0 s and tells the student no. A start that was held up for longer, before anything had gone to the
        board, went through all the same, since each look asks only how old its readings are: the arm followed behind a „beschäftigt“.
        Its time counts from when the app can have asked at the earliest: what it lay in the pipe while the process stood still
        counts, and what it waited behind another request."""
        for held_s, begins in ((1.0, True), (1.9, False), (2.6, False)):
            for how in ("the process stands still", "another request comes first"):
                with self.subTest(held_s=held_s, how=how):
                    rig = prepared_rig(self)
                    if how == "the process stands still":
                        rig.after(0.0, lambda: rig.stand_still(held_s))
                    else:
                        rig.link.op_fw_info = lambda _payload: rig.run_for(held_s) or link.Reply("busy")
                        rig.engine._queue.append(ipc.encode("I_REQUEST", {"req": 0xFFFF, "op": ipc.OPS["fw_info"], "op_payload": b""}))
                    t = rig.now_s()
                    answer = rig.engine.teleop_on()
                    rig.run_for(1.0)
                    self.assertEqual((answer.code == "ok", rig.sb.view()["state_name"]), (begins, "teleop" if begins else "hold"))
                    self.assertEqual(len(rig.board_frames("SETPOINT", since_s=t)) > 0, begins)
                    self.assertEqual(bool(rig.board_frames("MODE", since_s=t)), begins, "nor is the board asked, to be taken back")
                    self.assertEqual(rig.teleop_state(), ("on" if begins else "prepared", "ok"))

    def test_a_start_the_board_hears_of_too_late_is_taken_back(self):
        """The MODE itself waits on its way: the app hears „busy“, and seconds later the board would stand in TELEOP alone, latch,
        and refuse the next start."""
        for held_s in (1.15, 1.4, 1.7):
            with self.subTest(held_s=held_s):
                rig = prepared_rig(self)
                rig.hold_the_way(held_s, apart_s=0.004)          # a heartbeat, the MODE, and the new session's HELLO after it
                rig.run_for(0.06)
                self.assertEqual(rig.engine.teleop_on().code, "busy")
                t, alone = rig.now_s(), []
                for _ in range(1250):
                    rig.run_for(0.002)
                    alone.append(rig.sb.view()["state_name"] == "teleop")
                self.assertTrue(any(alone), "it did come late")
                self.assertLess(sum(alone) * 0.002, 0.1 + held_s * 20 * 0.004, "and the board stood in TELEOP for a moment only: what lay there comes in first")
                self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))
                self.assertEqual(rig.board_frames("SETPOINT", since_s=t), [])
                self.assertTrue(rig.activate_teleop().ok)

    def test_a_second_start_leaves_the_first_ones_late_one_to_be_taken_back(self):
        """It is refused before it asks the board for anything, and the MODE of the first is still on its way: the board stood in TELEOP
        alone, latched, and refused the start after it (43 of 1 010 random runs of the check's walk)."""
        for pause_s in (0.0, 0.04, 0.08):
            with self.subTest(pause_s=pause_s):
                rig = prepared_rig(self)
                self.assertEqual(self.given_up(rig), "busy")
                rig.run_for(pause_s)
                self.assertIsNotNone(rig.port.held, "the way still stands")
                self.assertFalse(rig.engine.teleop_on().ok)
                t, alone = rig.now_s(), []
                for _ in range(1000):
                    rig.run_for(0.002)
                    alone.append(rig.sb.view()["state_name"] == "teleop")
                modes = [f["mode"] for _t, f in rig.board_frames("MODE", since_s=t)]
                self.assertEqual((modes[0], modes[-1]), (G.MODE_TELEOP, G.MODE_HOLD), "the first start's came late, and was taken back")
                self.assertLess(sum(alone) * 0.002, 0.1 + 1.2 * 20 * 0.004)
                self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))
                self.assertTrue(rig.activate_teleop().ok)

    def test_a_path_that_meets_the_taking_back_is_run(self):
        """The arm link's own HOLD overtakes it on the way, and nobody stopped the arm: „ok“ with nothing done told the app that
        somebody had (1 of 40 moments in the check's scene)."""
        there, met = moved(POSE, 0, 0.2), []
        for late_ms in range(16):
            rig = prepared_rig(self)
            self.assertEqual(self.given_up(rig), "busy")
            while rig.port.held is not None:
                rig.run_for(0.001)
            rig.run_for(late_ms / 1000)
            back, events = rig.link._taking_back, len(rig.events)                      # noqa: SLF001
            answer = rig.engine.traj(list(spec.JOINT_NAMES), [(0.0, list(POSE)), (0.6, there)], purpose="sync_glide")
            met.append(rig.link._taking_back is not back)                              # noqa: SLF001
            rig.run_for(1.2)
            with self.subTest(late_ms=late_ms, met=met[-1]):
                self.assertEqual((answer.code, answer.detail), ("ok", 0))
                self.assertIn("traj_done", [event.code for event in rig.events[events:]])
                self.assertAlmostEqual(rig.follower_q()[0], there[0], delta=0.03)
        self.assertIn(True, met, "one of these moments is the one")

    def test_a_stop_wins_over_the_path_that_would_be_sent_again(self):
        """It comes between our own HOLD, which overtook the path, and the second sending: the path is over. Asked about a stop for the
        first sending alone, it ran on to its end, 0.20 rad after the student had stopped it (the check's Y1)."""
        for op, payload in (("stop", bytes([G.STOP_KIND_HOLD_COMMANDED])), ("torque_off", bytes([0x3F])), ("mode", MODE_HOLD), ("teleop_off", b"")):
            stopped = []
            for late_ms in range(16):
                rig = prepared_rig(self)
                self.assertEqual(self.given_up(rig), "busy")
                while rig.port.held is not None:
                    rig.run_for(0.001)
                rig.run_for(late_ms / 1000)
                wait = rig.board.wait

                def waited(pending, *given):
                    done = wait(pending, *given)
                    if pending.name == "TRAJ" and pending.done and pending.result.code == "superseded" and not stopped:
                        rig.raw_request(9800, op, payload)
                        rig.link.read_ipc()
                        stopped.append(len(rig.sb.host_frames))
                    return done
                rig.board.wait = waited
                answer = rig.engine.traj(list(spec.JOINT_NAMES), [(0.0, list(POSE)), (0.6, moved(POSE, 0, 0.2))], purpose="sync_glide")
                if stopped:
                    break
            with self.subTest(op=op, late_ms=late_ms):
                self.assertTrue(stopped, "the stop did fall in between")
                rig.run_for(1.2)
                self.assertEqual((answer.code, answer.detail), ("ok", 1), "not run, and no traj_done follows")
                self.assertNotIn("TRAJ", [frame[1] for frame in rig.sb.host_frames[stopped[0]:]])
                self.assertAlmostEqual(rig.follower_q()[0], POSE[0], delta=0.01)

    def test_a_path_that_runs_is_not_stopped_by_a_state_of_before(self):
        """The way to the board takes 9 to 13 ms and the program stands still right behind the path: a STATE from before our HOLD is
        handed over behind the HOLD's answer, still says TELEOP, and a second HOLD stopped the path, of which the app had heard „ok“
        (42 of 60, the check's Y2)."""
        there = moved(POSE, 0, 0.2)
        for way_ms, still_ms, lead_ms in ((9, 14, 0.1), (11, 17, 0.3), (13, 22, 0.1), (13, 14, 0.5)):
            rig = prepared_rig(self)
            self.assertEqual(self.given_up(rig), "busy")
            while rig.port.held is not None:
                rig.run_for(0.001)
            write, submit, holds, once = rig.port.write, rig.board.submit, [], []

            def slow(data, write=write, rig=rig):
                rig.after(way_ms / 1000, lambda: write(data))
                return len(data)

            def submitted(name, fields=None, **more):
                pending = submit(name, fields, **more)
                if name == "MODE" and fields["mode"] == G.MODE_HOLD:
                    holds.append(pending)
                if name == "TRAJ" and not once:
                    once.append(rig.after(lead_ms / 1000, lambda: rig.stand_still(still_ms / 1000)))
                return pending
            rig.port.write, rig.board.submit = slow, submitted
            while not holds:
                rig.run_for(0.001)
            events = len(rig.events)
            answer = rig.engine.traj(list(spec.JOINT_NAMES), [(0.0, list(POSE)), (0.6, there)], purpose="sync_glide")
            rig.run_for(1.5)
            with self.subTest(way_ms=way_ms, still_ms=still_ms, lead_ms=lead_ms, answer=answer.code):
                self.assertEqual((rig.stood_still, len(holds)), (1, 1), "it did stand still, and one HOLD is enough")
                self.assertIn("traj_done", [event.code for event in rig.events[events:]])
                self.assertAlmostEqual(rig.follower_q()[0], there[0], delta=0.03)

    def test_a_refusal_at_the_third_judgement_leaves_the_arm_within_the_bound(self):
        """By then the arm has the first setpoint, which was in step. It moves as far as that one lies from it, never farther, and
        the app does not hear that it follows (``D-20261224-first-step-of-a-teleop-start``)."""
        rig = prepared_rig(self)
        near, in_step, asked = moved(POSE, 0, 0.28), rig.link._in_step, []             # noqa: SLF001
        rig.set_leader_pose(near)
        rig.run_for(0.05)

        def judged(*given):
            asked.append(1)
            if len(asked) == 3:
                rig.set_leader_pose(moved(POSE, 0, 0.9))
                rig.run_for(0.03)
            return in_step(*given)
        rig.link._in_step = judged                                                     # noqa: SLF001
        t = rig.now_s()
        self.assertEqual(rig.engine.teleop_on().code, "teleop_not_synced")
        rig.run_for(1.0)
        self.assertEqual(len(rig.board_frames("SETPOINT", since_s=t)), 1)
        self.assertAlmostEqual(rig.follower_q()[0], near[0], delta=0.02)
        self.assertNotIn(("on", "ok"), rig.teleop_states)

    def test_a_stop_on_its_way_is_not_overtaken(self):
        """The start has given up, the board still says TELEOP, and the student's STOP is under way: a HOLD behind it would make it one
        that was overtaken."""
        rig = prepared_rig(self)
        rig.sb.answer_late("MODE", 80_000)
        rig.after(0.002, lambda: setattr(rig, "relay_paused", True))

        def stop():
            rig.hold_the_way(0.1)
            rig.raw_request(9504, "stop", bytes([G.STOP_KIND_PATH_DECEL]))
        rig.after(0.150, stop)
        t = rig.now_s()
        self.assertEqual(rig.engine.teleop_on().code, "busy")
        rig.relay_paused = False
        rig.run_for(1.5)
        self.assertEqual(rig.raw_reply(9504), ("ok", 0))
        self.assertEqual([f["mode"] for _t, f in rig.board_frames("MODE", since_s=t)], [G.MODE_TELEOP])
        self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))

    def test_whenever_a_stop_comes_nothing_of_the_start_comes_behind_it(self):
        """Each way the app stops an arm, at every moment of a start and a little beyond; the answers slow, so that the start waits in
        each of its steps. What the board hears after the stop may be the stop again, and no MODE TELEOP and no setpoint."""
        stops = (("stop", bytes([G.STOP_KIND_PATH_DECEL])), ("torque_off", bytes([0x3F])), ("mode", MODE_HOLD), ("teleop_off", b""))
        within = {op: 0 for op, _ in stops}
        for op, payload in stops:
            for at_ms in range(0, 96, 5):
                rig = prepared_rig(self)
                rig.sb.answer_late("MODE", 30_000)
                heard = []
                rig.after(at_ms / 1000, lambda: (rig.raw_request(9600, op, payload), heard.append(len(rig.sb.host_frames))))
                started = rig.engine.teleop_on()
                within[op] += bool(heard) and not started.ok
                rig.run_for(0.4)
                frames = rig.sb.host_frames[heard[0]:]
                behind = [name for _t, name, f, *_ in frames if name == "SETPOINT" or name == "MODE" and f["mode"] == G.MODE_TELEOP]
                with self.subTest(op=op, at_ms=at_ms, started=started.code):
                    self.assertEqual(behind, [])
                    self.assertNotEqual(rig.sb.view()["state_name"], "teleop")
        self.assertTrue(all(count >= 3 for count in within.values()), f"the stops did fall into the start: {within}")

    def test_a_stop_that_was_never_sent_leaves_no_teleop_behind(self):
        """The session is gone with the way, so the STOP is answered „busy“ and never written. The late start is taken back."""
        rig = prepared_rig(self)
        self.assertEqual(self.given_up(rig), "busy")
        rig.raw_request(9503, "stop", bytes([G.STOP_KIND_PATH_DECEL]))
        rig.run_for(2.5)
        self.assertEqual(rig.raw_reply(9503), ("busy", 0))
        self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))

    def test_a_board_that_never_was_in_teleop_is_told_nothing(self):
        """It refused the MODE, and a motion runs: a HOLD would stop it."""
        rig = prepared_rig(self)
        there = [(0.1 * k, moved(POSE, 0, 0.01 * k)) for k in range(1, 11)]
        self.assertTrue(rig.engine.traj(list(spec.JOINT_NAMES), there, purpose="program").ok)
        t = rig.now_s()
        self.assertEqual(rig.engine.teleop_on().code, "bad_mode")
        rig.run_for(1.5)
        self.assertNotIn(G.MODE_HOLD, [f["mode"] for _t, f in rig.board_frames("MODE", since_s=t)])
        self.assertAlmostEqual(rig.follower_q()[0], POSE[0] + 0.1, delta=0.02)

    def test_a_setpoint_that_was_not_sent_is_no_start(self):
        """Neither the first nor the one with which the relay takes over."""
        for refused in (0, 1):
            with self.subTest(refused=refused):
                rig = prepared_rig(self)
                real, calls = rig.board.setpoint, []

                def setpoint(fields):
                    calls.append(fields)
                    return False if len(calls) == refused + 1 else real(fields)
                with mock.patch.object(rig.board, "setpoint", side_effect=setpoint):
                    self.assertEqual(rig.engine.teleop_on().code, "busy")
                rig.run_for(1.5)
                self.assertEqual(len(calls), refused + 1)
                self.assertNotIn(("on", "ok"), rig.teleop_states)
                self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))

    def test_the_answer_comes_while_the_app_still_listens(self):
        """What is left of its time bounds the waiting for a fresh reading, too."""
        rig = prepared_rig(self)
        rig.sb.answer_late("MODE", 80_000)
        rig.after(0.002, lambda: setattr(rig, "relay_paused", True))
        t = rig.now_s()
        with mock.patch.object(K, "REQUEST_WAIT_S", 0.2):
            self.assertEqual(rig.engine.teleop_on().code, "leader_lost")
        self.assertLess(rig.now_s() - t, 0.23)

    def test_a_second_start_of_an_arm_that_follows_is_not_judged(self):
        """The leader is far ahead of it just then."""
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)
        rig.set_leader_pose(moved(POSE, 0, self.FAR))
        rig.run_for(0.02)
        self.assertGreater(abs(rig.follower_q()[0] - POSE[0] - self.FAR), 0.35, "it is on its way there")
        t = rig.now_s()
        self.assertTrue(rig.engine.teleop_on().ok)
        rig.run_for(1.5)
        self.assertEqual((rig.teleop_state(), rig.board_frames("MODE", since_s=t)), (("on", "ok"), []))
        self.assertAlmostEqual(rig.follower_q()[0], POSE[0] + self.FAR, delta=0.03)

    def test_the_first_slope_counts_from_the_question(self):
        """The first setpoint may be made of a reading some milliseconds old. Stamped with the moment it was sent, the next one's way
        would look as if it had taken less time than it did."""
        rig = self.rig(tracker=True)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        begun = rig.now_s()
        for k in range(1, 200):
            rig.after(k * 0.002, lambda k=k: rig.set_leader_pose(moved(POSE, 0, 0.4 * k * 0.002)))
        rig.after(0.006, lambda: setattr(rig, "relay_paused", True))
        rig.sb.answer_late("MODE", 30_000)
        rig.after(0.036, lambda: setattr(rig, "relay_paused", False))
        self.assertTrue(rig.engine.teleop_on().ok)
        rig.run_for(0.1)
        said = [abs(f["v_ff"][0]) * spec.RAD_PER_TICK for _t, f in rig.board_frames("SETPOINT", since_s=begun)]
        self.assertGreater(len(said), 5)
        self.assertEqual(said[0], 0.0)
        self.assertAlmostEqual(said[1], 0.4 / 2, delta=0.04, msg="the first half of the leader's speed")
        self.assertLess(max(said), 0.4 * 1.2)

    def test_what_is_sent_is_what_was_judged(self):
        """The relay reads on meanwhile: a newer reading, far away, comes between the judgement and the sending. The next judgement
        sees it."""
        rig = prepared_rig(self)
        bound, since, newer = rig.link._bound, rig.now_s(), []

        def judging():
            if not newer and rig.board_frames("MODE", since_s=since):
                newer.append(True)
                rig.set_leader_pose(moved(POSE, 0, self.FAR))
                rig.link.relay_tick(rig.now_ns())
            return bound()
        with mock.patch.object(rig.link, "_bound", side_effect=judging):
            self.assertEqual(rig.engine.teleop_on().code, "teleop_not_synced")
        self.assertEqual(newer, [True])
        rig.run_for(0.5)
        self.assertEqual(len(rig.board_frames("SETPOINT", since_s=since)), 1)
        self.assertLess(self.farthest_setpoint(rig, since), 0.01)
        self.assertEqual((rig.sb.view()["state_name"], rig.latch_mask()), ("hold", 0))

    def test_the_glide_right_after_it_finds_the_board_as_before(self):
        """Even when the word that takes the board out of TELEOP got lost once: the start answers when it has arrived."""
        rig = prepared_rig(self)
        self.elsewhere(rig)
        lost = []

        def on_the_way(name, fields):
            if name == "MODE" and fields["mode"] == G.MODE_HOLD and not lost:
                lost.append(name)
                return None
            return fields
        rig.port.host_filter = on_the_way
        self.assertEqual(rig.engine.teleop_on().code, "teleop_not_synced")
        self.assertEqual(lost, ["MODE"])
        there = [(0.1 * k, moved(POSE, 0, 0.02 * k)) for k in range(1, 6)]
        self.assertTrue(rig.engine.traj(list(spec.JOINT_NAMES), there, purpose="sync_glide").ok)
        rig.run_for(0.8)
        self.assertAlmostEqual(rig.follower_q()[0], POSE[0] + 0.1, delta=0.02)

    def test_an_arm_that_follows_is_not_judged(self):
        """A goal far from the last one is executed as it is (``SPEC-DECISIONS.md`` MD6)."""
        for since_s in (0.0, 0.02, 0.5):
            with self.subTest(followed_for_s=since_s):
                rig = self.rig()
                self.assertTrue(rig.activate_teleop().ok)
                rig.run_for(since_s)
                rig.after(0.05, lambda: rig.set_leader_pose(moved(POSE, 0, self.FAR)))
                rig.stand_still(0.6)
                rig.run_for(1.5)
                self.assertEqual((rig.teleop_state(), rig.latch_mask()), (("on", "ok"), 0))
                self.assertAlmostEqual(rig.follower_q()[0], POSE[0] + self.FAR, delta=0.03)

    def test_a_hand_that_leads_from_the_first_moment_is_followed(self):
        for speed in (0.5, 2.0, 4.0):
            with self.subTest(rad_s=speed):
                rig = prepared_rig(self)
                begun = rig.now_s()
                for k in range(1, 40):
                    rig.after(k * 0.005, lambda k=k: rig.set_leader_pose(moved(POSE, 0, speed * k * 0.005)))
                self.assertTrue(rig.engine.teleop_on().ok)
                rig.run_for(0.03)
                t, first = rig.board_frames("SETPOINT", since_s=begun)[0]
                self.assertLess(t - begun, 0.05)
                self.assertLess(abs(first["tick"][0] - TR.ticks_of(POSE)[0]) * spec.RAD_PER_TICK, 0.1)

    def test_the_answer_says_that_the_arm_follows(self):
        """„ok“ only with the first setpoint on its way."""
        rig = prepared_rig(self)
        t = rig.now_s()
        self.assertTrue(rig.engine.teleop_on().ok)
        self.assertGreaterEqual(rig.link.stats["relay_setpoints"], 1)
        rig.run_for(0.02)
        self.assertGreaterEqual(len(rig.board_frames("SETPOINT", since_s=t)), 1)


class EngineEnds(RigCase):
    """The engine's MODE HOLD, STOP, TORQUE_OFF and ``teleop_off`` end PREPARED and ON as OFF (nothing lost): the
    relay stops, and from ON the board leaves TELEOP (verification of B14, X04–X06)."""

    CASES = (("mode hold", lambda e: e.mode("hold")), ("stop path", lambda e: e.stop("path")),
             ("stop hold", lambda e: e.stop("hold")), ("torque_off", lambda e: e.torque_off()),
             ("teleop_off", lambda e: e.teleop_off()))

    def test_each_ends_teleop_off(self):
        for label, call in self.CASES:
            for start in ("prepared", "on"):
                with self.subTest(label, start=start):
                    rig = self.rig()
                    if start == "on":
                        self.assertTrue(rig.activate_teleop().ok)
                    else:
                        self.assertTrue(rig.engine.teleop_prepare().result.ok)
                    rig.run_for(0.1)
                    self.assertTrue(call(rig.engine).ok)
                    rig.run_for(0.05)
                    self.assertEqual(rig.teleop_state(), ("off", "ok"))
                    self.assertNotEqual(rig.sb.view()["state_name"], "teleop")
                    t = rig.now_s()
                    reads = rig.leader_readings()
                    self.assertGreater(reads, 10, "the relay read it until now")
                    rig.set_leader_pose(moved(POSE, 0, 0.2))
                    rig.run_for(0.3)
                    self.assertEqual(rig.board_frames("SETPOINT", since_s=t), [], "the relay sends nothing")
                    self.assertEqual(rig.leader_readings(), reads, "nor reads the leader")
                    self.assertEqual(rig.latch_mask() & ~LATCH["teleop_lost"], 0)


class RelayAtTheSeam(RigCase):
    """A leader laid forward one tick past +π on joints 2 and 3 during TELEOP (leader design O4 §6.3): the relayed
    setpoint stays at the window end (the command clamp), never a step of the shoulder back towards 0, and the
    recorded action is π past one tick, never −π."""

    def test_one_tick_past_4095_never_sends_the_shoulder_back(self):
        follower = list(POSE)
        leader = list(POSE)
        for j in (1, 2):
            follower[j] = (3967 - 2048) * spec.RAD_PER_TICK                 # at the command clamp
            leader[j] = (4095 - 2048) * spec.RAD_PER_TICK                   # on the +π stop
        rig = self.rig(follower_pose=follower, leader_pose=leader)
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)
        ticks = TR.ticks_of(leader)
        ticks[1] = ticks[2] = 0                                             # one tick past 4095: the servo reads 0
        t = rig.now_s()
        rig.set_leader_ticks(ticks)
        rig.run_for(0.3)
        frames = [f for _t, f in rig.board_frames("SETPOINT", since_s=t)]
        self.assertGreater(len(frames), 20)
        self.assertEqual({(f["tick"][1], f["tick"][2]) for f in frames}, {(3967, 3967)},
                         "the shoulder and elbow stay at the window end")
        self.assertGreaterEqual(min(tick for _t, sid, tick in rig.goal_writes() if sid in (2, 3)), 3960)
        after = [s for s in rig.leaders if s.arrival_mono_ns / 1e9 > t + 0.02]
        self.assertTrue(all(abs(s.action_rad[1] - math.pi) < 0.01 for s in after), "the recorded action: π")
        self.assertEqual(rig.teleop_state(), ("on", "ok"))


NINE_DEG = round(9 / 360 * 4096)                       # 102 ticks: inside the owner's 10° margin (decision A)
ELEVEN_DEG = round(11 / 360 * 4096)                    # 125 ticks: beyond it
STEP = 40                                              # ticks per 20 ms walk step: 3 rad/s


def command_end(joint, high, sign=1):
    """The command tick the follower-window clamp holds at the window's high (or low) TICK end."""
    ends = sorted(TR.convert.rad_to_command_tick(q, sign) for q in TR.convert.JOINT_LIMITS_RAD[joint])
    return ends[1] if high else ends[0]


class LeaderGlitch(fs.Rule):
    """The next SYNC_READs read ``values`` in turn on leader joint ``joint`` (0-based), then ``back``, then the rule
    rests: a corrupt reading the bus accepted (the STS checksum is an 8-bit sum)."""

    def __init__(self, joint, values, back):
        self.joint, self.values, self.back = joint, list(values), back
        self.reads = 0

    def on_packet(self, sim, pkt):
        if pkt.instr != fs.SYNC_READ or self.reads > len(self.values):
            return False
        servo = sim.servo(spec.LEADER_SERVO_IDS[self.joint])
        servo.p = (self.values[self.reads] if self.reads < len(self.values) else self.back) % 4096
        servo.w = 0.0
        self.reads += 1
        return False


class LeaderSilence(fs.Rule):
    """The leader's servo ``sid`` gives no answer to its question number ``which`` (from 0; None: to none)."""

    def __init__(self, sid, which=None):
        self.sid, self.which, self.heard = sid, which, 0

    def on_reply(self, sim, servo, pkt):
        if servo.id != self.sid:
            return None
        self.heard += 1
        return "drop" if self.which is None or self.heard - 1 == self.which else None


class ASilentLeaderServo(RigCase):
    """PREPARE and a leader's servo that does not answer: asked once more, and what the student reads when it stays silent."""

    REGISTERS = 10                                      # a servo's questions before the readings: PING, 6 of _structure, 3 of _limp

    def test_one_lost_answer_refuses_nothing(self):
        for which in (0, 1, self.REGISTERS - 1, *range(self.REGISTERS, self.REGISTERS + teleop.PREPARE_READS)):
            with self.subTest(which=which):
                rig = self.rig()
                rule = rig.leader_bus.add_rule(LeaderSilence(14, which))
                start = rig.now_s()
                prep = rig.engine.teleop_prepare()
                self.assertEqual(prep.code, "ok", prep)
                self.assertGreater(rule.heard, self.REGISTERS + teleop.PREPARE_READS, "it was asked once more")
                self.assertLess(rig.now_s() - start, 0.5 * C.REQUEST_TIMEOUT_S)

    def test_the_readings_keep_their_distance_after_one_that_was_taken_again(self):
        """The leader's speed is judged by them: close together, one tick of noise is a leader that moves."""
        rig = self.rig()
        rig.leader_bus.add_rule(LeaderSilence(14, self.REGISTERS))
        before = len(rig.leader_packets())
        self.assertEqual(rig.engine.teleop_prepare().code, "ok")
        reads = [p.t_us for p in rig.leader_packets()[before:] if p.instr == fs.SYNC_READ][-teleop.PREPARE_READS:]
        self.assertGreaterEqual(min(b - a for a, b in zip(reads, reads[1:])), 9_000)

    def test_every_servo_may_lose_one_and_the_app_still_hears_in_time(self):
        rig = self.rig()
        for index, sid in enumerate(spec.LEADER_SERVO_IDS):
            rig.leader_bus.add_rule(LeaderSilence(sid, 2 + index % 3))
        start = rig.now_s()
        self.assertEqual(rig.engine.teleop_prepare().code, "ok")
        self.assertLess(rig.now_s() - start, 0.5 * C.REQUEST_TIMEOUT_S)

    def test_the_student_reads_about_the_cable_of_that_servo(self):
        cases = [("from the start", lambda rig: rig.leader_bus.set_silent(14)),
                 ("in the registers", lambda rig: [rig.leader_bus.add_rule(LeaderSilence(14, n)) for n in (4, 5)]),
                 ("in the readings", lambda rig: [rig.leader_bus.add_rule(LeaderSilence(14, n)) for n in (15, 16)]),
                 ("once here, once there", lambda rig: [rig.leader_bus.add_rule(LeaderSilence(14, n)) for n in (4, 17)])]
        for name, silence in cases:
            with self.subTest(name):
                rig = self.rig()
                silence(rig)
                result = rig.engine.teleop_prepare().result
                self.assertEqual((result.ok, result.code), (False, "leader_fingerprint"))
                self.assertEqual(result.sentence_de, texts_de.sentence("leader_silent", sid=14))
                self.assertIn("Servo 14", result.sentence_de)
                self.assertNotIn("EduBotics kontaktieren", result.sentence_de)
                self.assertEqual(rig.engine.teleop_on().code, "teleop_prepare_stale")

    def test_a_leader_without_power_is_no_servo_s_cable(self):
        rig = self.rig()
        for sid in spec.LEADER_SERVO_IDS:
            rig.leader_bus.set_silent(sid)
        self.assertEqual(rig.engine.teleop_prepare().result.sentence_de, texts_de.sentence("leader_lost"))

    def test_a_wrong_value_still_sends_to_edubotics(self):
        rig = self.rig()
        rig.leader_bus.servo(14).poke(33, 1, 1)                 # wheel mode
        result = rig.engine.teleop_prepare().result
        self.assertEqual(result.sentence_de, texts_de.sentence("leader_fingerprint", sid=14))
        self.assertIn("EduBotics kontaktieren", result.sentence_de)


class LeaderRange(RigCase):
    """The leader's range end to end (owner decision A, 2026-12-13): every whole leader reading is mapped on its own;
    up to 10° past a window end the relay follows it and the clamp holds the end, beyond 10° teleop ends LOST
    ``leader_out_of_range`` with the joint on an arm-link event and nothing is sent for that reading; CLEAR_LATCH,
    PREPARE and the sync glide bring it back. The verifier's probes against round 2's continuous map — a flick between
    the end stops during a stall, partial reads while turning, glitches, ±180° on joints 1 and 5 — each end exactly
    right or LOST, never with a sweep to the opposite end and never silently ON. (Both signs: ``RelayBothSigns`` and
    the leader module.)"""

    def _set(self, rig, joint, tick):
        """The leader at POSE but ``joint`` at ``tick`` (unwrapped)."""
        ticks = TR.ticks_of(POSE)
        ticks[joint] = tick % 4096                       # what a single-turn servo reads
        rig.set_leader_ticks(ticks)

    def _walk(self, rig, joint, start, stop):
        """The leader's ``joint`` moved by hand from ``start`` to ``stop`` (unwrapped ticks), STEP per 20 ms."""
        step = STEP if stop > start else -STEP
        for tick in list(range(start, stop, step)) + [stop]:
            self._set(rig, joint, tick)
            rig.run_for(0.02)

    def assertLostBeyond(self, rig, joint, since_s, sent_before):
        """Teleop ended LOST ``leader_out_of_range`` naming ``joint`` on an arm-link event, and the relay sent nothing
        since the reading (``sent_before``: its setpoint count then)."""
        self.assertEqual(rig.teleop_state(), ("lost", "leader_out_of_range"))
        events = [e for e in rig.events if e.code == "leader_out_of_range" and e.arrival_mono_ns / 1e9 >= since_s]
        self.assertEqual([(e.source, e.joint_mask) for e in events], [("armlink", 1 << joint)])
        self.assertIn(f"(Gelenk {joint + 1})", events[0].sentence_de)
        self.assertEqual(rig.link.stats["relay_setpoints"], sent_before, "nothing sent for the reading or after it")

    def _beyond(self, rig, joint, tick):
        """The leader's ``joint`` set to ``tick`` (beyond the margin): LOST, nothing sent, the goal never moved."""
        goal = rig.goal_ticks()[joint]
        t, sent = rig.now_s(), rig.link.stats["relay_setpoints"]
        self._set(rig, joint, tick)
        rig.run_for(0.2)
        self.assertLostBeyond(rig, joint, t, sent)
        self.assertEqual({f["tick"][joint] for _t, f in rig.board_frames("SETPOINT", since_s=t)} - {goal}, set())
        self.assertEqual(rig.goal_ticks()[joint], goal)

    def _recover(self, rig):
        """The engine's recovery: the board's stream watchdog latched teleop_lost; CLEAR_LATCH, PREPARE, the sync glide,
        teleop_on — and the relay drives the follower again."""
        self.assertTrue(rig.run_until(lambda: rig.followers[-1].latch_mask & LATCH["teleop_lost"], limit_s=1.5))
        self.assertTrue(rig.engine.clear_latch({"teleop_lost"}).ok)
        rig.set_leader_pose(POSE)
        self.assertTrue(rig.activate_teleop().ok)
        self.assertEqual(rig.teleop_state(), ("on", "ok"))
        t = rig.now_s()
        rig.set_leader_pose(moved(POSE, 0, 0.2))
        rig.run_for(0.3)
        self.assertEqual(rig.board_frames("SETPOINT", since_s=t)[-1][1]["tick"][0],
                         TR.convert.command_ticks(moved(POSE, 0, 0.2))[0], "the relay drives the follower again")

    def test_each_joint_followed_to_nine_degrees_lost_beyond_eleven(self):
        for joint, (lo, hi) in enumerate(spec.WINDOWS):
            with self.subTest(joint=joint + 1):
                rig = self.rig()
                self.assertTrue(rig.activate_teleop().ok)
                for tick, high in ((hi + NINE_DEG, True), (lo - NINE_DEG, False)):
                    t = rig.now_s()
                    self._set(rig, joint, tick)
                    rig.run_for(0.3)
                    self.assertEqual(rig.board_frames("SETPOINT", since_s=t)[-1][1]["tick"][joint],
                                     command_end(joint, high), "followed: the clamp holds the window end")
                    self.assertAlmostEqual(rig.leaders[-1].action_rad[joint], TR.convert.tick_to_rad(tick, 1),
                                           places=9, msg="the recorded action: the reading, unclamped")
                    self.assertEqual(rig.teleop_state(), ("on", "ok"))
                self._set(rig, joint, TR.ticks_of(POSE)[joint])
                rig.run_for(0.3)
                self._beyond(rig, joint, hi + ELEVEN_DEG)
                self._recover(rig)
                self._beyond(rig, joint, lo - ELEVEN_DEG)
                self._recover(rig)

    def test_prepared_ends_lost_too(self):
        rig = prepared_rig(self)
        t, mode = rig.now_s(), len(rig.board_frames("MODE"))
        self._set(rig, 5, spec.WINDOWS[5][1] + ELEVEN_DEG)       # the claw
        rig.run_for(0.2)
        self.assertLostBeyond(rig, 5, t, 0)
        self.assertEqual(len(rig.board_frames("MODE")), mode, "the board was never asked for TELEOP")
        self.assertEqual(rig.engine.teleop_on().code, "teleop_prepare_stale", "the PREPARE is spent")
        rig.set_leader_pose(POSE)
        self.assertTrue(rig.activate_teleop().ok, "PREPARE again: nothing on the board to clear")

    def test_prepare_refuses_a_reading_beyond_the_margin(self):
        lo, hi = spec.WINDOWS[3]
        base = TR.ticks_of(POSE)[3]
        cases = [("9° past the last reading", lo - NINE_DEG, None, "ok"),
                 ("11° past the last reading", hi + ELEVEN_DEG, None, "leader_out_of_range")]
        # Every one of PREPARE's readings is judged: one reading 11° past, at each position in turn (verification of
        # round 3: skipping the check at reading 1, 5 or 19 went unnoticed while only readings 10 and 20 were pinned).
        cases += [(f"reading {at + 1} of {teleop.PREPARE_READS} 11° past", None, [base] * at + [lo - ELEVEN_DEG],
                   "leader_out_of_range") for at in range(teleop.PREPARE_READS)]
        for label, tick, glitch, code in cases:
            with self.subTest(label):
                leader = list(POSE)
                if tick is not None:
                    leader[3] = TR.convert.tick_to_rad(tick, 1)
                rig = self.rig(leader_pose=leader)
                if glitch is not None:
                    rig.leader_bus.add_rule(LeaderGlitch(3, glitch, base))
                prep = rig.engine.teleop_prepare()
                self.assertEqual(prep.code, code)
                self.assertEqual(rig.teleop_state(), ("prepared" if code == "ok" else "off", "ok"))
                if code != "ok":
                    self.assertEqual(prep.result.detail, 4)
                    self.assertIn("(Gelenk 4)", prep.result.sentence_de)

    def test_a_second_prepare_beyond_the_margin_ends_the_first(self):
        # Spec C's flow is PREPARE → sync glide → PREPARE → teleop_on, so the second PREPARE runs while PREPARED. One of
        # its readings 11° past the window ends that PREPARED LOST, as the relay would (the verifier's probe (c), round
        # 3): the PREPARE is refused naming the joint, the arm-link event names it too, and teleop_on finds no PREPARE.
        rig = prepared_rig(self)
        lo, _hi = spec.WINDOWS[3]
        base = TR.ticks_of(POSE)[3]
        t, mode = rig.now_s(), len(rig.board_frames("MODE"))
        rig.leader_bus.add_rule(LeaderGlitch(3, [base] * 9 + [lo - ELEVEN_DEG], base))
        prep = rig.engine.teleop_prepare()
        self.assertEqual((prep.code, prep.result.detail), ("leader_out_of_range", 4))
        self.assertLostBeyond(rig, 3, t, 0)
        self.assertEqual(rig.engine.teleop_on().code, "teleop_prepare_stale", "the first PREPARE is spent")
        self.assertEqual(len(rig.board_frames("MODE")), mode, "the board was never asked for TELEOP")
        rig.set_leader_pose(POSE)
        self.assertTrue(rig.activate_teleop().ok, "PREPARE again: nothing on the board to clear")

    def test_a_partial_reading_is_never_judged(self):
        # A reading with a servo missing sends nothing and changes nothing (the board's stream watchdog decides), even
        # when a joint it DID read lies beyond the margin. The claw's servo is the last in the SYNC_READ chain, so with
        # it silent joints 1–5 are present.
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)
        t, sent = rig.now_s(), rig.link.stats["relay_setpoints"]
        rig.leader_bus.set_silent(spec.LEADER_SERVO_IDS[5], True)
        self._set(rig, 0, spec.WINDOWS[0][1] + ELEVEN_DEG)
        rig.run_for(0.3)
        partial = [s for s in rig.leaders if s.arrival_mono_ns / 1e9 > t + 0.02]
        self.assertTrue(partial)
        self.assertEqual({s.ok_mask for s in partial}, {0x1F}, "joints 1–5 present, the claw missing")
        self.assertEqual(rig.teleop_state(), ("on", "ok"))
        self.assertEqual([e for e in rig.events if e.code == "leader_out_of_range"], [])
        self.assertEqual(rig.link.stats["relay_setpoints"], sent, "nothing sent for a partial reading")
        rig.leader_bus.set_silent(spec.LEADER_SERVO_IDS[5], False)
        self._set(rig, 0, TR.ticks_of(POSE)[0] + 300)
        rig.run_for(0.3)
        self.assertEqual(rig.goal_ticks()[0], TR.ticks_of(POSE)[0] + 300, "the next whole reading is followed")
        self.assertEqual(rig.teleop_state(), ("on", "ok"))

    def test_a_flick_between_the_end_stops_during_a_stall(self):
        # The O4 leader's end stops (window + 3°: joints 1/5 ±93°, joint 4 ±113°) span more than half a turn. A
        # stop-to-stop flick during a relay stall (shorter than the board's 1 s stream watchdog) is taken as it reads:
        # the goal lands exactly where the leader is, never at the opposite end, and follows it on.
        deg = 4096 / 360
        for joint, start_deg, stop_deg, stall in ((0, -92, 92, 0.40), (3, -112, 80, 0.50), (4, 92, -92, 0.40)):
            with self.subTest(joint=joint + 1):
                rig = self.rig()
                self.assertTrue(rig.activate_teleop().ok)
                lo, hi = spec.WINDOWS[joint]
                centre = (lo + hi) // 2
                start, stop = centre + round(start_deg * deg), centre + round(stop_deg * deg)
                self._walk(rig, joint, TR.ticks_of(POSE)[joint], start)
                rig.relay_paused = True
                rig.run_for(stall / 2)
                self._set(rig, joint, stop)
                rig.run_for(stall / 2)
                rig.relay_paused = False
                rig.run_for(0.3)
                expected = TR.convert.command_ticks([TR.convert.tick_to_rad(stop, 1)] * 6)[joint]
                self.assertEqual(rig.goal_ticks()[joint], expected)
                self._walk(rig, joint, stop, centre)
                rig.run_for(0.5)
                self.assertEqual(rig.goal_ticks()[joint], centre)
                self.assertAlmostEqual(rig.leaders[-1].action_rad[joint], TR.convert.tick_to_rad(centre, 1), places=9)
                self.assertEqual((rig.teleop_state(), rig.latch_mask()), (("on", "ok"), 0))

    def test_glitches_end_it_a_jump_within_range_does_not(self):
        pose = TR.ticks_of(POSE)
        for label, glitches in (("one reading half a turn off", [pose[0] - 2048]),
                                ("two big glitches", [pose[0] + 1500, pose[0] + 3000])):
            with self.subTest(label):
                rig = self.rig()
                self.assertTrue(rig.activate_teleop().ok)
                rig.run_for(0.2)
                goal, t, sent = rig.goal_ticks()[0], rig.now_s(), rig.link.stats["relay_setpoints"]
                rig.leader_bus.add_rule(LeaderGlitch(0, glitches, pose[0]))
                rig.run_for(0.1)
                self.assertLostBeyond(rig, 0, t, sent)
                rig.run_for(1.0)
                self.assertEqual(rig.goal_ticks()[0], goal, "the follower never left the pose")
                self.assertEqual(rig.teleop_state(), ("lost", "leader_out_of_range"))
        # The control: a reading 2047 ticks from the last one that lies inside the window is followed — the rule
        # judges where a reading lies, never how far it jumped.
        at = 900                                                  # joint 4 near the low end of 796–3300
        start = list(POSE)
        start[3] = TR.convert.tick_to_rad(at, 1)
        rig = self.rig(follower_pose=start, leader_pose=start)
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)
        t = rig.now_s()
        rig.leader_bus.add_rule(LeaderGlitch(3, [at + 2047], at))
        rig.run_for(0.3)
        self.assertIn(at + 2047, {f["tick"][3] for _t, f in rig.board_frames("SETPOINT", since_s=t)})
        self.assertEqual(rig.board_frames("SETPOINT")[-1][1]["tick"][3], at, "and back")
        self.assertEqual((rig.teleop_state(), rig.latch_mask()), (("on", "ok"), 0))

    def test_partial_reads_while_turning_end_it(self):
        # One leader servo silent (servo 14, a flaky cable) while the hand turns joint 5 by 190°: the partial readings
        # send nothing; the first whole one lies far beyond the window and ends teleop LOST — or the board's 1 s stream
        # watchdog has ended it already. Never a sweep: the goal never moved.
        for gap, code in ((0.6, "leader_out_of_range"), (0.9, "leader_out_of_range"), (1.2, "teleop_lost")):
            with self.subTest(gap_s=gap):
                rig = self.rig()
                self.assertTrue(rig.activate_teleop().ok)
                rig.run_for(0.2)
                pose = TR.ticks_of(POSE)
                goal, t = rig.goal_ticks()[4], rig.now_s()
                rig.leader_bus.set_silent(spec.LEADER_SERVO_IDS[3], True)
                rig.run_for(gap / 2)
                self._set(rig, 4, pose[4] + round(190 / 360 * 4096))
                sent = rig.link.stats["relay_setpoints"]
                rig.run_for(gap / 2)
                rig.leader_bus.set_silent(spec.LEADER_SERVO_IDS[3], False)
                rig.run_for(0.4)
                self.assertEqual(rig.teleop_state(), ("lost", code))
                self.assertEqual(rig.link.stats["relay_setpoints"], sent, "nothing sent since the turn")
                self.assertEqual({f["tick"][4] for _t, f in rig.board_frames("SETPOINT", since_s=t)} - {goal}, set())
                self.assertEqual(rig.goal_ticks()[4], goal)

    def test_turned_past_half_a_turn_ends_at_the_margin(self):
        # Joints 1 and 5 turned on towards ±180° and on to 225°, then a run of partial reads (the verifier's
        # probe_flip_j1_j5 and probe_partial_past_half): teleop ends at the first reading 10° past the window, the goal
        # held at the window end it followed to — never the other end, nothing sent afterwards.
        for joint in (0, 4):
            with self.subTest(joint=joint + 1):
                rig = self.rig()
                self.assertTrue(rig.activate_teleop().ok)
                start = TR.ticks_of(POSE)[joint]
                hi = spec.WINDOWS[joint][1]
                for tick in range(start, start + 2561, STEP * 2):              # to 225° from the pose
                    sent = rig.link.stats["relay_setpoints"]
                    self._set(rig, joint, tick)
                    rig.run_for(0.02)
                    if rig.teleop_state()[0] == "lost":
                        break
                self.assertLostBeyond(rig, joint, 0.0, sent)
                self.assertGreater(tick, hi + teleop.LEADER_RANGE_MARGIN_TICKS)
                self.assertLessEqual(tick, hi + teleop.LEADER_RANGE_MARGIN_TICKS + STEP * 2)
                self.assertEqual(rig.goal_ticks()[joint], command_end(joint, True), "held at the window end")
                t, sent = rig.now_s(), rig.link.stats["relay_setpoints"]
                rig.leader_bus.set_silent(spec.LEADER_SERVO_IDS[3], True)
                rig.run_for(0.3)
                rig.leader_bus.set_silent(spec.LEADER_SERVO_IDS[3], False)
                self._set(rig, joint, start + 2560)
                rig.run_for(0.5)
                self.assertEqual(rig.link.stats["relay_setpoints"], sent)
                self.assertEqual(rig.board_frames("SETPOINT", since_s=t), [])
                self.assertEqual(rig.goal_ticks()[joint], command_end(joint, True))


class LeaderBusClock:
    """The injected clock on a simulated leader bus's own time line."""

    def __init__(self, bus):
        self.bus = bus

    def monotonic_ns(self):
        return self.bus.clock.now_us * 1000

    def sleep(self, seconds):
        self.bus.clock.advance(int(round(seconds * 1e6)))


class Recorder:
    """The board client's place in the relay (``setpoint``, ``session``) and the outbound queue's (``put``)."""

    session = None                                          # no board session: the tracker is off

    def __init__(self):
        self.setpoints, self.out = [], []

    def setpoint(self, fields):
        self.setpoints.append(fields)
        return True

    def put(self, name, fields):
        self.out.append((name, fields))


def provisioned_windows(sign: int) -> tuple:
    """The follower's windows that provisioning writes with every joint at ``sign`` (``arm_spec``'s formula)."""
    return tuple(arm_spec.position_limit_window(lo, hi, sign) for lo, hi in arm_spec.JOINT_LIMITS_RAD)


class RelayBothSigns(unittest.TestCase):
    """The relay's judgement of a leader reading under both joint signs, with the follower windows provisioning writes
    for each (for −1 the radians mirrored, joints 2 and 3 then 0–2048): the arm link's real ``relay_tick`` reading a
    simulated leader bus, a recorder in the board client's and the outbound queue's place (the soft board is compiled
    for sign +1). Every joint, the claw included, both window ends."""

    def _relay(self, ticks):
        """A relay ON with the leader at ``ticks``: ``(arm link, recorder, read)``."""
        sim = fs.leader_arm(state="provisioned", present=[t % 4096 for t in ticks])
        clock = LeaderBusClock(sim)
        bus = lb.LeaderBus(Transport(sim.serial(timeout=0.01), clock), clock=clock)
        rec = Recorder()
        link = K.ArmLink(ipc.in_process_pair(blocking=False)[0], clock=clock)
        link.outbound = rec
        link.attach_leader(LeaderLink("leader-sim", bus))
        link._session, link._client = True, rec                # noqa: SLF001 - a session and a board stood in
        link._set_teleop(teleop.ON, "ok")                      # noqa: SLF001

        def read(tick_of_joint=None):
            if tick_of_joint is not None:
                joint, tick = tick_of_joint
                sim.force_present(spec.LEADER_SERVO_IDS[joint], tick % 4096)
            link._last_hb_ns = clock.monotonic_ns()            # noqa: SLF001 - the engine is alive
            link.relay_tick(clock.monotonic_ns())
        return link, rec, read

    def test_every_joint_both_signs(self):
        for sign in (1, -1):
            windows = provisioned_windows(sign)
            signs = (sign,) * len(spec.JOINT_SIGNS)
            with mock.patch.object(TR.convert, "JOINT_SIGNS", signs), mock.patch.object(spec, "WINDOWS", windows):
                centres = [(lo + hi) // 2 for lo, hi in windows]
                for joint, (lo, hi) in enumerate(windows):
                    with self.subTest(sign=sign, joint=joint + 1):
                        link, rec, read = self._relay(centres)
                        for tick in (lo, centres[joint], hi):                       # inside: the reading itself
                            read((joint, tick))
                            action = rec.out[-1][1]["action_q"]
                            self.assertEqual(action[joint], TR.convert.tick_to_rad(tick, sign))
                            self.assertEqual(rec.setpoints[-1]["tick"][joint], TR.convert.command_ticks(action)[joint])
                        for tick, high in ((hi + NINE_DEG, True), (lo - NINE_DEG, False)):   # followed, clamped
                            read((joint, tick))
                            self.assertEqual(rec.out[-1][1]["action_q"][joint], TR.convert.tick_to_rad(tick, sign))
                            self.assertEqual(rec.setpoints[-1]["tick"][joint], command_end(joint, high, sign))
                        self.assertEqual((link.teleop_state, link.teleop_code), (teleop.ON, "ok"))
                        for tick in (hi + ELEVEN_DEG, lo - ELEVEN_DEG):             # beyond: LOST, nothing sent
                            link, rec, read = self._relay(centres)
                            read()
                            sent = len(rec.setpoints)
                            read((joint, tick))
                            self.assertEqual((link.teleop_state, link.teleop_code),
                                             (teleop.LOST, "leader_out_of_range"))
                            self.assertEqual(len(rec.setpoints), sent)
                            names = [name for name, _f in rec.out]
                            self.assertEqual(names[-3:], ["I_TELEOP_STATE", "I_EVENT", "I_LEADER"])
                            self.assertEqual(rec.out[-2][1]["joint_mask"], 1 << joint)
                            read((joint, centres[joint]))
                            self.assertEqual(len(rec.setpoints), sent, "and nothing after it")


# ── 2, 10 ─────────────────────────────────────────────────────────────────────
class Proximity(RigCase):
    def _prepared(self, claw_offset, **kw):
        """Teleop PREPARED with the follower at POSE and the leader's claw ``claw_offset`` rad from it."""
        rig = self.rig(leader_pose=moved(POSE, 5, claw_offset), **kw)
        prep = rig.engine.teleop_prepare()
        self.assertTrue(prep.result.ok, prep)
        return rig

    def test_refused_beyond_030_rad(self):
        rig = self._prepared(0.35)
        result = rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code, result.detail), (False, "teleop_not_synced", 6))
        self.assertIn("nicht gleich", result.sentence_de)
        self.assertEqual(rig.teleop_state(), ("prepared", "ok"))
        self.assertEqual(rig.board_frames("SETPOINT"), [], "teleop never started")

    def _holds_something(self):
        """The leader has led the claw onto an object: its fingers stand 0.55 rad above where the leader's are."""
        closed = moved(POSE, 5, -0.55)
        rig = self.rig()
        rig.bus.block(5, lowest=POSE[5])
        self.assertTrue(rig.activate_teleop().ok)
        rig.set_leader_pose(closed)
        rig.run_for(1.0)
        self.assertEqual(rig.goal_ticks(), TR.ticks_of(closed))
        self.assertAlmostEqual(rig.follower_q()[5], POSE[5], delta=0.01)
        self.assertTrue(rig.engine.teleop_off().ok)
        rig.run_for(0.3)
        return rig, closed

    def test_something_in_the_claw_is_in_no_start_s_way(self):
        """What lies between the fingers holds them off their goal, and the goal is what squeezes it. A leader whose claw is where that
        goal is asks for nothing new, so nothing can jump; by the reading every start was refused."""
        rig, closed = self._holds_something()
        for _ in range(3):
            t = rig.now_s()
            self.assertTrue(rig.engine.teleop_prepare().result.ok)
            self.assertEqual(rig.engine.teleop_on().code, "ok")
            rig.run_for(0.3)
            self.assertEqual(rig.goal_ticks(), TR.ticks_of(closed), "it goes on squeezing")
            self.assertEqual({tick for s, sid, tick in rig.goal_writes() if sid == spec.SERVO_IDS[5] and s / 1e6 > t}, {TR.ticks_of(closed)[5]})
            self.assertTrue(rig.engine.teleop_off().ok)
            rig.run_for(0.3)

    def test_a_claw_that_is_told_something_else_is_out_of_step_where_it_stands(self):
        """The leader's claw is where the object holds the arm's: followed at once, the arm's would let go of it with a jump."""
        rig, _closed = self._holds_something()
        rig.set_leader_pose(POSE)
        rig.run_for(0.1)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        result = rig.engine.teleop_on()
        self.assertEqual((result.code, result.detail), ("teleop_not_synced", 6))

    def test_an_arm_joint_is_where_it_reads(self):
        """What holds one of the five off its goal is in the arm's way, and the arm would come down on it."""
        for joint in range(5):
            with self.subTest(joint=joint + 1):
                rig, there = self.rig(), moved(POSE, joint, -0.35)
                rig.bus.block(joint, lowest=POSE[joint])
                self.assertTrue(rig.sync_glide(there).ok)
                self.assertEqual(rig.goal_ticks(), TR.ticks_of(there))
                rig.set_leader_pose(there)
                rig.run_for(0.1)
                self.assertTrue(rig.engine.teleop_prepare().result.ok)
                result = rig.engine.teleop_on()
                self.assertEqual((result.code, result.detail), ("teleop_not_synced", joint + 1))

    def test_stale_prepare(self):
        rig = self._prepared(0.0)
        rig.run_for(10.5)
        result = rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code), (False, "teleop_prepare_stale"))
        self.assertTrue(result.sentence_de)

    def _on_at(self, claw_offset, **kw):
        rig = self._prepared(claw_offset, **kw)
        return rig.engine.teleop_on().code

    def test_bound_follows_register(self):
        for tracker in (False, True):
            with self.subTest(accel=50, tracker=tracker):
                self.assertEqual(self._on_at(0.29, tracker=tracker), "ok")
                self.assertEqual(self._on_at(0.31, tracker=tracker), "teleop_not_synced")
        with mock.patch.object(teleop, "ACCELERATION_TELEOP", 254):
            with self.subTest(accel=254, tracker=False):
                self.assertEqual(self._on_at(0.09), "ok")
                self.assertEqual(self._on_at(0.11), "teleop_not_synced")
            with self.subTest(accel=254, tracker=True):
                self.assertEqual(self._on_at(0.29, tracker=True), "ok")
        # PREPARE's leader_out_of_range reads the same bound: the leader's joint 4 beyond its window. At 50 the bound
        # (0.30 rad, 17°) is wider than the 10° margin of owner decision A (0.175 rad), which then decides.
        lo, _hi = TR.L.follower_window_rad(3)
        for accel, beyond, code in ((50, 0.15, "ok"), (50, 0.20, "leader_out_of_range"),
                                    (254, 0.09, "ok"), (254, 0.11, "leader_out_of_range")):
            with self.subTest(prepare=accel, beyond=beyond), mock.patch.object(teleop, "ACCELERATION_TELEOP", accel):
                leader = list(POSE)
                leader[3] = lo - beyond
                rig = self.rig(leader_pose=leader)
                prep = rig.engine.teleop_prepare()
                self.assertEqual(prep.code, code)
                if code != "ok":
                    self.assertEqual(prep.result.detail, 4)
                    self.assertIn("(Gelenk 4)", prep.result.sentence_de)

    def test_the_sentence_names_the_bound(self):
        # The sentence of teleop_not_synced names the bound in degrees: it must be today's (verification Q3; before
        # a TELEOP cell moves to Acc 254 without the tracker, the bound and so this sentence change).
        text = texts_de.sentence("teleop_not_synced")
        degrees = [int(n) for n in re.findall(r"(\d+)\s*°", text)]
        self.assertEqual(degrees, [round(math.degrees(teleop.current_bound_rad(False)))], text)

    def test_handover_bound_rad_is_total_and_strict(self):
        self.assertEqual(teleop.handover_bound_rad(50, False), 0.30)
        self.assertEqual(teleop.handover_bound_rad(50, True), 0.30)
        self.assertEqual(teleop.handover_bound_rad(254, True), 0.30)
        self.assertEqual(teleop.handover_bound_rad(254, False), 0.10)
        for accel in (100, 50.0, "50", None, 0, -50, True):
            with self.subTest(accel=accel):
                self.assertEqual(teleop.handover_bound_rad(accel, False), 0.10)
        for tracker in (1, None, "True", 1.0, 0):
            with self.subTest(tracker=tracker):
                self.assertEqual(teleop.handover_bound_rad(254, tracker), 0.10)

    def test_the_literals_live_in_the_one_rule(self):
        with open(TELEOP_PY, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        found = []
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for inner in ast.walk(node):
                    inner._owner = node.name
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and type(node.value) is float and node.value in (0.30, 0.10):
                found.append(getattr(node, "_owner", "<module>"))
        self.assertEqual(sorted(found), ["handover_bound_rad", "handover_bound_rad"])


class NoLeader(RigCase):
    def test_prepare_and_on_without_a_leader(self):
        rig = self.rig(leader_pose=None)
        self.assertIsNone(rig.leader_bus)
        prep = rig.engine.teleop_prepare()
        self.assertEqual((prep.code, prep.leader_ok, prep.leader_action_q, prep.leader_age_s,
                          prep.leader_speed_rad_s), ("leader_absent", False, None, None, None))
        self.assertIsNotNone(prep.follower_q)
        self.assertEqual(rig.teleop_state(), ("off", "ok"))
        self.assertEqual(rig.leaders, [], "no leader read")
        on = rig.engine.teleop_on()
        self.assertEqual(on.code, "leader_absent")
        self.assertIn("Leader-Arm", on.sentence_de)
        # energise (already done by the rig), traj and setpoint work.
        self.assertTrue(rig.engine.energise().ok)
        self.assertTrue(rig.sync_glide(moved(POSE, 0, 0.2)).ok)
        self.assertAlmostEqual(rig.follower_q()[0], POSE[0] + 0.2, delta=0.01)
        self.assertTrue(rig.engine.mode("setpoint").ok)
        rig.engine.setpoint(moved(POSE, 0, 0.25))
        rig.run_for(0.5)
        self.assertAlmostEqual(rig.follower_q()[0], POSE[0] + 0.25, delta=0.01)


class Latches(RigCase):
    LATCHES = ("servo_torque_lost", "bus_fault", "stop_key")

    def _trigger(self, rig, latch):
        if latch == "servo_torque_lost":
            rig.bus.brown_out(ids=[2])
        elif latch == "bus_fault":
            rig.bus.set_silent(4, True)
        else:
            rig.sb.io0_low = True
        rig.run_until(lambda: rig.latch_mask(), limit_s=2.0)
        rig.run_for(0.1)
        rig.sb.io0_low = False

    def test_every_latch_ends_teleop(self):
        for latch in self.LATCHES:
            with self.subTest(latch=latch):
                rig = self.rig()
                self.assertTrue(rig.activate_teleop().ok)
                rig.set_leader_pose(moved(POSE, 0, 0.1))
                rig.run_for(0.3)
                self._trigger(rig, latch)
                self.assertEqual(rig.latch_mask(), LATCH[latch], "that latch and no teleop_lost on top")
                self.assertEqual(rig.sb.view()["mode"], 0, "mode HOLD")
                self.assertEqual(rig.teleop_state(), ("lost", latch))
                goals = rig.goal_ticks()
                t = rig.now_s()
                rig.set_leader_pose(moved(POSE, 0, 0.3))
                rig.run_for(0.5)
                self.assertEqual(rig.board_frames("SETPOINT", since_s=t), [], "the relay sends nothing more")
                # A setpoint that still reached the board (a relay a cycle late) changes no goal either.
                rig.board.setpoint({"seq": 9, "tick": TR.ticks_of(moved(POSE, 0, 0.3)), "v_ff": [0] * 6,
                                    "span_us": 0})
                rig.run_for(0.1)
                self.assertEqual(rig.goal_ticks()[:1], goals[:1], "the relay's next setpoint changes no goal")
                if latch == "bus_fault":
                    rig.bus.set_silent(4, False)

    def test_a_latch_while_prepared_ends_it_lost(self):
        rig = self.rig()
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        rig.run_for(0.2)
        self._trigger(rig, "stop_key")
        self.assertEqual(rig.teleop_state(), ("lost", "stop_key"))
        reads = rig.leader_readings()
        self.assertGreater(reads, 10, "the relay read it until now")
        rig.run_for(0.3)
        self.assertEqual(rig.leader_readings(), reads, "the relay stopped reading the leader")
        self.assertTrue(rig.engine.clear_latch({"stop_key"}).ok)
        result = rig.engine.teleop_on()
        self.assertEqual(result.code, "teleop_prepare_stale", "the PREPARE is spent")

    def test_a_latch_cleared_and_set_again_while_prepared_ends_it(self):
        # The baseline is the latch bits at PREPARE less every bit cleared since: a bit set again is new.
        rig = self.rig()
        self._trigger(rig, "stop_key")                      # latched before the PREPARE
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        self.assertEqual(rig.teleop_state(), ("prepared", "ok"))
        self.assertTrue(rig.engine.clear_latch({"stop_key"}).ok)
        rig.run_until(lambda: not rig.latch_mask(), limit_s=1.0)
        rig.run_for(0.05)
        self.assertEqual(rig.teleop_state(), ("prepared", "ok"))
        self._trigger(rig, "stop_key")
        self.assertEqual(rig.teleop_state(), ("lost", "stop_key"))

    def test_a_board_restart_is_restart_hold(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)
        rig.sb.reset(reason=4)
        # The restart shows first as the link's silence (LOST link_lost at once: nothing relays any more); the next
        # session's new boot_id names the cause.
        rig.run_until(lambda: sum(e.code == "boot" for e in rig.events) == 2, limit_s=5.0)
        rig.run_for(0.1)
        boots = [e for e in rig.events if e.code == "boot"]
        self.assertEqual(len(boots), 2, "the first session's boot and the restart's")
        self.assertEqual(rig.teleop_state(), ("lost", "restart_hold"))
        self.assertEqual([s for s in rig.teleop_states if s[0] == "lost"],
                         [("lost", "link_lost"), ("lost", "restart_hold")])
        self.assertTrue(rig.latch_mask() & LATCH["restart_hold"], "the board adopted the held arm and latched")


# ── 3 ─────────────────────────────────────────────────────────────────────────
class EngineSilence(RigCase):
    def _last_board_heartbeat_s(self, rig):
        return rig.board_frames("HEARTBEAT")[-1][0]

    def _first_latch_s(self, rig, since_s):
        board_since = rig.board_time_of(int(since_s * 1e6))
        for _t, name, f, _sim in rig.sb.received():
            if name == "STATE" and f["latch_mask"] and f["board_us"] >= board_since:
                return (f["board_us"] - board_since) / 1e6 + since_s, f
        return None, None

    def test_hold_and_lost_after_one_second(self):
        for mode in ("teleop", "setpoint"):
            with self.subTest(mode=mode):
                rig = self.rig()
                if mode == "teleop":
                    self.assertTrue(rig.activate_teleop().ok)
                else:
                    self.assertTrue(rig.engine.mode("setpoint").ok)
                    rig.setpoint_q = moved(POSE, 0, 0.1)
                    rig.setpoint_hz = 30
                rig.run_for(0.5)
                rig.heartbeats = False
                rig.setpoint_hz = None
                rig.run_for(0.02)
                t0 = self._last_board_heartbeat_s(rig)
                rig.run_for(1.5)
                latched_s, state = self._first_latch_s(rig, t0)
                self.assertIsNotNone(latched_s)
                self.assertAlmostEqual(latched_s - t0, 1.0, delta=0.011, msg="one cycle of the injected clock")
                expected = LATCH["teleop_lost" if mode == "teleop" else "setpoint_lost"]
                self.assertEqual(state["latch_mask"], expected)
                self.assertEqual(stops_sent(rig, t0), [], "the arm link sends no STOP of its own")
                if mode == "teleop":
                    self.assertEqual(rig.teleop_state(), ("lost", "engine_silent"))
                goals = rig.goal_ticks()
                rig.run_for(0.5)
                self.assertEqual(rig.goal_ticks(), goals, "the goal stays")

    def test_a_prepared_teleop_ends_engine_silent_without_a_board_latch(self):
        # PREPARED has no board mode to latch: the arm link's own clock is the one that ends it, and the relay stops.
        rig = self.rig()
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        rig.run_for(0.3)
        rig.heartbeats = False
        rig.run_for(0.02)
        last_hb_ns = rig.link._last_hb_ns                              # noqa: SLF001 - its receipt stamp
        rig.run_until(lambda: rig.teleop_state()[0] == "lost", limit_s=2.0)
        lost_ns = rig.now_ns()
        self.assertEqual(rig.teleop_state(), ("lost", "engine_silent"))
        self.assertAlmostEqual((lost_ns - last_hb_ns) / 1e9, 1.0, delta=0.011)
        self.assertEqual(rig.latch_mask(), 0, "nothing for the board to latch in HOLD")
        reads = rig.leader_readings()
        self.assertGreater(reads, 10, "the relay read it until now")
        rig.run_for(0.5)
        self.assertEqual(rig.leader_readings(), reads, "the relay stopped reading")

    def test_setpoints_are_dropped_while_engine_silent(self):
        rig = self.rig()
        self.assertTrue(rig.engine.mode("setpoint").ok)
        rig.setpoint_q = moved(POSE, 0, 0.1)
        rig.setpoint_hz = 30
        rig.run_for(0.5)
        rig.heartbeats = False
        t0 = rig.now_s()
        rig.run_for(2.0)
        late = rig.board_frames("SETPOINT", since_s=t0 + 1.0)
        self.assertEqual(late, [], "no I_SETPOINT reaches the board after 1.0 s of silence")
        self.assertGreater(rig.link.stats["sp_dropped_silent"], 25)

    def test_moving_is_left_to_the_board(self):
        rig = self.rig()
        target = moved(POSE, 0, 0.8)
        points = [(0.5 * k, [a + (b - a) * k / 10 for a, b in zip(POSE, target)]) for k in range(1, 11)]
        self.assertTrue(rig.engine.traj(list(spec.JOINT_NAMES), points).ok)
        rig.run_for(0.5)
        rig.heartbeats = False
        rig.run_for(0.02)
        t0 = self._last_board_heartbeat_s(rig)
        rig.run_for(2.5)
        latched_s, state = self._first_latch_s(rig, t0)
        self.assertAlmostEqual(latched_s - t0, 1.0, delta=0.011)
        self.assertEqual(state["latch_mask"], LATCH["link_lost"])
        self.assertEqual(stops_sent(rig, t0), [])
        self.assertEqual(rig.sb.view()["state_name"], "hold", "decelerated on the path and holds")
        self.assertLess(rig.follower_q()[0], target[0] - 0.05, "it never ran out the path")


class Heartbeat(RigCase):
    def test_one_board_heartbeat_per_engine_heartbeat(self):
        for teleop_on in (False, True):
            with self.subTest(teleop_on=teleop_on):
                rig = self.rig()
                if teleop_on:
                    self.assertTrue(rig.activate_teleop().ok)   # the relay runs: it sends none either
                t0 = rig.now_s()
                sent_before = rig.engine.stats().get("hb_sent", 0)
                rig.run_for(2.0)
                sent = rig.engine.stats()["hb_sent"] - sent_before
                board = len(rig.board_frames("HEARTBEAT", since_s=t0))
                self.assertEqual(board, sent)
                self.assertAlmostEqual(board / 2.0, 20, delta=1)
                rig.heartbeats = False
                rig.run_for(0.01)
                t1 = rig.now_s()
                rig.run_for(2.0)
                self.assertEqual(rig.board_frames("HEARTBEAT", since_s=t1), [], "never one of its own")

    def test_gap_of_950ms_never_trips(self):
        for mode in ("teleop", "setpoint"):
            with self.subTest(mode=mode):
                rig = self.rig()
                if mode == "teleop":
                    self.assertTrue(rig.activate_teleop().ok)
                else:
                    self.assertTrue(rig.engine.mode("setpoint").ok)
                rig.run_for(0.3)
                rig.heartbeats = False
                last = rig.board_frames("HEARTBEAT")[-1][0]
                rig.run_until(lambda: rig.now_s() >= last + 0.948)   # 18 missed beats
                rig.heartbeats = True
                rig.run_for(1.0)
                beats = [t for t, _f in rig.board_frames("HEARTBEAT")]
                gap = max(b - a for a, b in zip(beats, beats[1:]))
                self.assertGreaterEqual(gap, 0.94)
                self.assertLessEqual(gap, 0.951)
                self.assertEqual(rig.latch_mask(), 0)
                self.assertEqual(rig.teleop_state(), ("on", "ok") if mode == "teleop" else ("off", "ok"))

    def test_setpoint_gap_of_15s_with_heartbeats(self):
        rig = self.rig()
        self.assertTrue(rig.engine.mode("setpoint").ok)
        rig.engine.setpoint(moved(POSE, 0, 0.1))
        rig.run_for(0.5)
        goals = rig.goal_ticks()
        writes = len(rig.goal_writes())
        rig.run_for(15.0)
        self.assertEqual(rig.latch_mask(), 0)
        self.assertEqual(rig.teleop_state(), ("off", "ok"))
        self.assertEqual(rig.goal_ticks(), goals)
        held = {(sid, goals[sid - 1]) for sid in spec.SERVO_IDS}
        written = {(sid, tick) for _t, sid, tick in rig.goal_writes()[writes:]}
        self.assertEqual(written, held, "the goal registers stay: SETPOINT re-writes the held goal, nothing else")


def spawn_child(*extra):
    """The arm link as a real child (the devboard harness) on one end of a real pipe: ``(child, engine end)``. The
    station's copy of the child's end is closed."""
    engine_end, child_end = Pipe(duplex=True)
    child = children.start_arm_link(child_end, *extra)
    child_end.close()
    return child, engine_end


class Beat(threading.Thread):
    """The engine's 20 Hz heartbeat on a timer thread of its own (main spec §8.5); ``last_ns`` its last send."""

    def __init__(self, client):
        super().__init__(daemon=True)
        self.client = client
        self.running = True
        self.last_ns = None

    def run(self):
        while self.running:
            if self.client.heartbeat(0.01):
                self.last_ns = time.monotonic_ns()
            time.sleep(0.05)


class EngineSilenceRealProcess(RigCase):
    def test_latch_within_loose_bound(self):
        child, end = spawn_child()
        self.addCleanup(child.kill)
        events = []
        client = C.ArmLinkClient.from_connection(end, on_event=events.append)
        self.addCleanup(client.close)
        self.assertTrue(client.connect(timeout_s=HANG_GUARD_S).ok)
        beat = Beat(client)
        beat.start()
        time.sleep(0.3)
        self.assertTrue(client.energise().ok)
        for mode in ("setpoint", "teleop"):
            with self.subTest(mode=mode):
                if mode == "setpoint":
                    self.assertTrue(client.mode("setpoint").ok)
                else:
                    self.assertTrue(client.clear_latch({"setpoint_lost"}).ok)
                    prep = client.teleop_prepare()
                    self.assertTrue(prep.result.ok, prep.result)
                    on = client.teleop_on()
                    self.assertTrue(on.ok, on)
                time.sleep(0.5)
                beat.running = False
                beat.join()
                time.sleep(1.6)
                code = "setpoint_lost" if mode == "setpoint" else "teleop_lost"
                latch = [e for e in events if e.code == code]
                self.assertEqual(len(latch), 1, [e.code for e in events])
                waited = (latch[0].arrival_mono_ns - beat.last_ns) / 1e9
                self.assertGreater(waited, 0.8)
                self.assertLess(waited, 1.2)
                if mode == "setpoint":
                    beat = Beat(client)
                    beat.start()
                    time.sleep(0.2)
        client.shutdown()
        self.assertEqual(child.wait(HANG_GUARD_S), 0, child.said)


# ── 4, 5 ──────────────────────────────────────────────────────────────────────
OFFSET = 105                         # leader tick 4095 + 105 = the follower's +3.30 rad (4200 − 2048 ticks)


class RecordedAction(RigCase):
    def test_action_is_mapped_leader_before_clamp(self):
        # A leader design whose joint 2 maps 105 ticks beyond its reading (an O4-style offset row): the leader at
        # its window's top (tick 4095) is +3.30 rad equivalent (offset 105 ticks), beyond the follower's limit
        # 3.1416 and its command clamp (tick 3967).
        rows = list(TR.L.mapping.MAPS["interim_identity"])
        rows[1] = (1, OFFSET)
        with mock.patch.dict(TR.L.mapping.MAPS, {"b14_offset": tuple(rows)}), \
                mock.patch.object(TR.L.mapping, "ACTIVE", "b14_offset"):
            leader = list(POSE)
            leader[1] = POSE[1] - OFFSET * spec.RAD_PER_TICK
            rig = self.rig(leader_pose=leader)
            self.assertTrue(rig.activate_teleop().ok)
            ticks = TR.ticks_of(leader)
            ticks[1] = 4095
            rig.set_leader_ticks(ticks)
            rig.run_for(0.5)
            action = rig.leaders[-1].action_rad[1]
            self.assertAlmostEqual(action, (4095 + OFFSET - 2048) * spec.RAD_PER_TICK, places=9)
            self.assertGreater(action, 3.30)
            self.assertEqual(rig.goal_ticks()[1], 4095 - spec.GOAL_EDGE_MARGIN_TICKS, "the written goal is clamped")
            frames = rig.board_frames("SETPOINT")
            self.assertEqual(frames[-1][1]["tick"][1], 4095 - spec.GOAL_EDGE_MARGIN_TICKS)

    def test_identity_map_at_the_window_top(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        ticks = TR.ticks_of(POSE)
        ticks[1] = 4095
        rig.set_leader_ticks(ticks)
        rig.run_for(1.0)
        self.assertAlmostEqual(rig.leaders[-1].action_rad[1], (4095 - 2048) * spec.RAD_PER_TICK, places=9)
        self.assertEqual(rig.goal_ticks()[1], 4095 - spec.GOAL_EDGE_MARGIN_TICKS)


class LeaderNeverWritten(RigCase):
    def test_leader_sim_write_log_empty(self):
        rig = self.rig()
        engine = rig.engine
        self.assertTrue(rig.activate_teleop().ok)
        for k in range(60):
            rig.set_leader_pose(moved(POSE, 0, 0.2 * math.sin(k / 5)))
            rig.run_for(1.0)
        # Every command the engine has, teleop's included.
        engine.teleop_off()
        engine.stop("hold")
        engine.mode("setpoint")
        engine.mode("hold")
        engine.config_tighten("teleop_timeout_ms", 900)
        engine.clear_latch({"teleop_lost"})
        engine.teleop_prepare()
        engine.firmware_info()
        engine.read_state_ring()
        engine.torque_off()
        engine.energise()
        self.assertEqual(rig.leader_bus.write_log, [], "the arm link never writes the leader")
        instructions = {p.instr for p in rig.leader_packets()}
        self.assertLessEqual(instructions, {fs.PING, fs.READ, fs.SYNC_READ})
        self.assertIn(fs.SYNC_READ, instructions)


# ── 11 ────────────────────────────────────────────────────────────────────────
class LeaderScript(fs.Rule):
    """Before every SYNC_READ: each leader servo at its scripted reading — joint ``joint`` moving at ``speed``
    rad/s from its start — plus a seeded uniform integer ``noise`` in ticks."""

    def __init__(self, base_ticks, joint, speed, seed=7, noise=(-1, 0, 1)):
        self.noise = noise
        self.base = list(base_ticks)
        self.joint = joint
        self.speed_ticks = speed / spec.RAD_PER_TICK
        self.rng = random.Random(seed)
        self.t0 = None

    def on_packet(self, sim, pkt):
        if pkt.instr != fs.SYNC_READ:
            return False
        if self.t0 is None:
            self.t0 = pkt.t_us
        dt = (pkt.t_us - self.t0) / 1e6
        for index, sid in enumerate(spec.LEADER_SERVO_IDS):
            base = self.base[index] + (self.speed_ticks * dt if index == self.joint else 0.0)
            servo = sim.servo(sid)
            servo.p = math.floor(base + 0.5) + self.rng.choice(self.noise)
            servo.w = 0.0
        return False


class Stillness(RigCase):
    def _speed(self, speed):
        rig = self.rig()
        rule = rig.leader_bus.add_rule(LeaderScript(TR.ticks_of(POSE), 1, speed))
        prep = rig.engine.teleop_prepare()
        self.assertTrue(prep.result.ok, prep.result)
        self.assertIsNotNone(rule.t0)
        return rig, prep.leader_speed_rad_s

    def test_prepare_reports_the_leader_speed(self):
        _rig, moving = self._speed(0.20)
        self.assertAlmostEqual(moving[1], 0.20, delta=0.02)
        for j in (0, 2, 3, 4, 5):
            self.assertLessEqual(moving[j], 0.02)
        rig, still = self._speed(0.0)
        self.assertTrue(all(v <= 0.02 for v in still), still)
        self.assertEqual(rig.leader_bus.write_log, [])
        self.assertLessEqual({p.instr for p in rig.leader_packets()}, {fs.PING, fs.READ, fs.SYNC_READ})
        nobody = self.rig(leader_pose=None)
        prep = nobody.engine.teleop_prepare()
        self.assertIsNone(prep.leader_speed_rad_s)

    def test_the_estimator(self):
        times = [(0.01 * k, 0.01 * k) for k in range(20)]
        readings = [[0.2 * t] + [0.0] * 5 for t, _ in times]
        self.assertAlmostEqual(teleop.leader_speed_rad_s(times, readings)[0], 0.2, places=12)
        noisy = [[(k % 3 - 1) * spec.RAD_PER_TICK] * 6 for k in range(20)]
        self.assertLessEqual(max(teleop.leader_speed_rad_s(times, noisy)), 0.018)

    def test_the_estimate_is_never_below_the_truth(self):
        """Wherever in its reading each pose was true, and however long each reading took."""
        rng = random.Random(11)
        for _ in range(500):
            now, times, poses = 0.0, [], []
            for _k in range(teleop.PREPARE_READS):
                took = rng.choice((0.0005, 0.002, 0.02, 0.6)) if rng.random() < 0.3 else 0.001
                times.append((now, now + took))
                poses.append([0.2 * rng.uniform(*times[-1])] * 6)
                now += took + 0.01
            self.assertGreaterEqual(teleop.leader_speed_rad_s(times, poses)[0], 0.2 - 1e-9)


# ── 12 ────────────────────────────────────────────────────────────────────────
def board_cycles(seconds, seed=3):
    """STATE arrival times (s) of a board at 100 Hz with ±3 ms jitter and its clock 1 % fast against the PC's."""
    rng = random.Random(seed)
    period = 0.010 / 1.01
    return [k * period + rng.uniform(-0.003, 0.003) for k in range(1, int(seconds / period))]


def relay_frames_per_cycle(tick, cycles):
    """Run a tick source against STATE arrivals: per board cycle (from one STATE to the next), the relay frames that
    arrive in its latest-wins inbox. The relay sends one frame per tick, ≈ 2 ms after it (a leader read)."""
    frames = []
    events = sorted([(t, "state") for t in cycles] + [(0.001 * k, "clock") for k in range(int(cycles[-1] * 1000))])
    for t, kind in events:
        if kind == "state":
            tick.on_state()
        if tick.due(int(round(t * 1e9))):
            frames.append(t + 0.002)
    counts = [0] * (len(cycles) - 1)
    j = 0
    for f in frames:
        while j < len(cycles) - 1 and f >= cycles[j + 1]:
            j += 1
        if j < len(counts) and cycles[j] <= f < cycles[j + 1]:
            counts[j] += 1
    return counts


class RelayTick(unittest.TestCase):
    def test_state_clocked_reads_once_per_state(self):
        cycles = board_cycles(10.0)
        state = relay_frames_per_cycle(teleop.StateTick(), cycles)
        self.assertEqual(set(state[1:]), {1}, "StateTick: one frame per board cycle, none doubled, none missed")
        timer = relay_frames_per_cycle(teleop.TimerTick(), cycles)
        doubled, missed = sum(1 for c in timer if c >= 2), sum(1 for c in timer if c == 0)
        print(f"\nRelayTick: TimerTick over {len(timer)} board cycles: {doubled} doubled, {missed} missed "
              f"(recorded, not failed)")
        self.assertEqual(len(timer), len(state))

    def test_timer_skips_overrun_slots(self):
        tick = teleop.TimerTick()
        self.assertTrue(tick.due(0))
        self.assertFalse(tick.due(5_000_000))
        self.assertTrue(tick.due(35_000_000))           # 25 ms late: one tick, the slots it covered skipped
        self.assertEqual(tick.skipped, 2)
        self.assertEqual(tick.next_ns, 40_000_000)       # still on the grid


class _RawEngine:
    """The engine side of a real pipe without ``ArmLinkClient``: requests by hand, a 20 Hz heartbeat thread, and a
    reader that can stop reading (the outbound sender of the arm link stays busy)."""

    def __init__(self, conn, child):
        self.conn = conn
        self.child = child
        self.lock = threading.Lock()
        self.reading = threading.Event()
        self.reading.set()
        self.running = True
        self.leaders = []
        self.replies = {}
        self.req = self.stops = 0
        threading.Thread(target=self._beat, daemon=True).start()
        threading.Thread(target=self._read, daemon=True).start()

    def send(self, name, fields):
        with self.lock:
            self.conn.send_bytes(ipc.encode(name, fields))

    def _beat(self):
        seq = 0
        while self.running:
            seq += 1
            try:
                self.send("I_HEARTBEAT", {"seq": seq, "sensor_age_ms": 10})
            except OSError:
                return
            time.sleep(0.05)

    def _read(self):
        while self.running:
            self.reading.wait()
            try:
                body = self.conn.recv_bytes()
            except (EOFError, OSError):
                return
            name, f = ipc.decode(body)
            if name == "I_LEADER":
                self.leaders.append(f)
            elif name == "I_FOLLOWER":
                self.stops = f["stops"]
            elif name == "I_REPLY":
                self.replies[f["req"]] = f

    def request(self, op, payload=b""):
        self.req += 1
        req = self.req
        try:
            self.send("I_REQUEST", {"req": req, "op": ipc.OPS[op], "op_payload": payload})
        except OSError as exc:
            raise AssertionError(f"{op}: the arm link is gone, exit code {self.child.poll()}: {self.child.said}") from exc
        deadline = time.monotonic() + HANG_GUARD_S
        while req not in self.replies and time.monotonic() < deadline:
            time.sleep(0.005)
        return self.replies.get(req) or {"code": f"{op} unanswered, exit code {self.child.poll()}: {self.child.said}"}


class RelayTimingRealProcess(RigCase):
    # Revision 10 asks 60 s per tick source; the whole test_native_armlink_* suite has ≤ 90 s on CI (acceptance 6),
    # so CI runs EDUBOTICS_RELAY_TIMING_S (default 6 s) and the 60 s run is this variable set to 60 (B14 notes).
    SECONDS = float(os.environ.get("EDUBOTICS_RELAY_TIMING_S", "6"))

    def _run(self, tick):
        child, end = spawn_child("--relay-tick", tick)
        self.addCleanup(child.kill)
        engine = _RawEngine(end, child)
        engine.send("I_HELLO", {"ipc_version": ipc.IPC_VERSION, "engine_pid": os.getpid()})
        end = time.monotonic() + HANG_GUARD_S
        while not engine.stops:                         # an order names what a reading told of
            self.assertLess(time.monotonic(), end, child.said)
            time.sleep(0.005)
        self.assertEqual(engine.request("energise", ipc.encode_op_fields("energise", {"stops": engine.stops}))["code"], 0)
        self.assertEqual(engine.request("teleop_prepare")["code"], 0)
        start = time.monotonic()
        while time.monotonic() - start < self.SECONDS:
            engine.reading.clear()                      # the engine does not read for 2 s: the sender stays busy
            time.sleep(min(2.0, max(0.0, self.SECONDS - (time.monotonic() - start))))
            engine.reading.set()
            time.sleep(0.2)
        self.assertEqual(engine.request("shutdown")["code"], 0, "the reply is read before the engine stops")
        engine.running = False
        stamps = [f["request_mono_ns"] for f in engine.leaders]
        periods = sorted((b - a) / 1e6 for a, b in zip(stamps, stamps[1:]) if b > a)
        p50 = periods[len(periods) // 2]
        p99 = periods[int(len(periods) * 0.99)]
        print(f"\nRelayTimingRealProcess[{tick}]: {len(periods)} periods over {self.SECONDS:.0f} s, "
              f"p50 {p50:.2f} ms, p99 {p99:.2f} ms (recorded; fails only beyond 50 ms)")
        self.assertLess(p99, 50.0)
        self.assertEqual(child.wait(HANG_GUARD_S), 0, child.said)

    def test_period_with_reader_and_sender_busy(self):
        for tick in ("timer", "state"):
            with self.subTest(tick=tick):
                self._run(tick)


class Process(unittest.TestCase):
    def test_switch_interval_first(self):
        with open(armlink_main.__file__, encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
        body = [s for s in main.body if not (isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant))]
        self.assertEqual(ast.unparse(body[0]), "sys.setswitchinterval(SWITCH_INTERVAL_S)")
        self.assertEqual(armlink_main.SWITCH_INTERVAL_S, 0.001)
        # Nothing in the package starts a thread when it is imported: the first thread comes after main's first line.
        for name in ("client", "link", "ipc", "teleop", "board_client", "rail", "discovery", "transport"):
            with self.subTest(module=name):
                path = os.path.join(_REPO, "native", "armlink", "edubotics_armlink", name + ".py")
                with open(path, encoding="utf-8") as fh:
                    module = ast.parse(fh.read())
                top = [n for n in module.body if not isinstance(n, (ast.FunctionDef, ast.ClassDef))]
                calls = [ast.unparse(c.func) for s in top for c in ast.walk(s) if isinstance(c, ast.Call)]
                self.assertFalse([c for c in calls if c.endswith(".start") or "Thread" in c], calls)

    def test_a_child_started_through_main_reports_it(self):
        hostbuild.need_compiler(self)
        report = os.path.join(self.enterContext(tempfile.TemporaryDirectory()), "report.jsonl")
        child, end = spawn_child("--no-leader", "--report", report)
        self.addCleanup(child.kill)
        client = C.ArmLinkClient.from_connection(end)
        self.assertTrue(client.connect(timeout_s=HANG_GUARD_S).ok, child.said)
        self.assertTrue(client.shutdown().ok)
        self.assertEqual(child.wait(HANG_GUARD_S), 0, child.said)
        with open(report, encoding="utf-8") as fh:
            up = json.loads(fh.readline())
        self.assertEqual(up["switch_interval"], 0.001)

    def test_nobody_asks_for_a_turn_that_windows_cannot_wait_for(self):
        """CPython on Windows waits for its lock ``(DWORD)(us / 1000)`` milliseconds (``Python/condvar.h``). Below one that is none, and each thread
        that wants the lock asks again without a pause and fills a processor. No other system shows it, so the value itself is held here, for
        every process of ours. ``last_error.py`` is none: it shows how a reason gets lost between two calls when another thread gets its
        turn there, and needs threads that ask without a pause for it."""
        asked = {}
        for root in ("native", reference_paths.SERVER_PACKAGE, os.path.join("robotis_ai_setup", "docker")):
            for folder, _, names in os.walk(os.path.join(_REPO, root)):
                for name in (each for each in names if each.endswith(".py")):
                    path = os.path.join(folder, name)
                    with open(path, encoding="utf-8") as fh:
                        text = fh.read()
                    if "setswitchinterval" not in text:
                        continue
                    tree = ast.parse(text)
                    known = {ast.unparse(n.targets[0]): n.value for n in tree.body if isinstance(n, ast.Assign)}
                    for call in (n for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func).endswith("setswitchinterval")):
                        value = known.get(ast.unparse(call.args[0]), call.args[0])
                        asked[os.path.relpath(path, _REPO).replace(os.sep, "/"), call.lineno] = ast.literal_eval(value)
        self.assertEqual({where for (where, _), s in asked.items() if s < 0.001}, {"native/tests/tools/last_error.py"},
                         "Windows makes nothing of it")


if __name__ == "__main__":
    unittest.main()
