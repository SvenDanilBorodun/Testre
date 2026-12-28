# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's supervision and the order of its threads (spec B, B14; main spec §8.3, §8.12 (e) O3, owner R6,
FX-E8, FX-E2; appendix protocol §5.5).

``Rediscovery``: a follower whose port failed (the cable pulled) is searched for every 2.0 s and, found again, gets
every CONFIG the engine tightened before its first sample is forwarded. ``Leader``: a leader whose port fails ends
teleop LOST ``leader_lost`` (event ``leader_lost``); one that appears later is attached (event ``leader_ok``); a
relay read with a leader servo missing sends nothing and the board's stream watchdog latches. ``ThreadOrder``: the
races of the process's threads, replayed on one thread — a STATE from before TELEOP's MODE never ends teleop, the
first cause of LOST wins, a PREPARE while ON is refused. ``Requests``: ``fw_info``, ``read_state_ring``, a traj whose
JUMP a newer motion command overtook (``ok``, ``detail`` 1: no code, no sentence).
"""

from __future__ import annotations

import gc
import logging
import os
import sys
import threading
import time
import unittest
import weakref
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import __main__ as armlink_main  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import client as C  # noqa: E402
from edubotics_armlink import clock  # noqa: E402
from edubotics_armlink import discovery as D  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402
from edubotics_armlink import link as K  # noqa: E402
from edubotics_armlink import teleop as T  # noqa: E402
from edubotics_armlink.transport import Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import codes, texts_de  # noqa: E402
from edubotics_devboard import armlink_child as AC  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402

POSE = TR.POSE
HANG_GUARD_S = 10.0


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


class Rediscovery(RigCase):
    def test_a_failed_follower_is_found_again_and_its_config_reapplied(self):
        found = []

        def rediscover(rig):
            if rig.now_s() < unplugged_at[0] + 3.0:          # the cable is back after 3 s
                found.append(("none", rig.now_s()))
                return None
            client, result = rig.new_port_client()
            found.append(("board", rig.now_s()))
            return D.FollowerLink("follower-sim-2", client, result.hello_ack)

        unplugged_at = [0.0]
        rig = self.rig(leader_pose=None, rediscover=rediscover)
        self.assertTrue(rig.engine.config_tighten("teleop_timeout_ms", 700).ok)
        old = rig.board
        rig.run_for(0.2)
        unplugged_at[0] = rig.now_s()
        rig.port.failed = True
        rig.run_until(lambda: rig.board is not old, limit_s=8.0)
        rig.run_for(0.3)
        tries = [t for _k, t in found]
        self.assertEqual([k for k, _t in found], ["none", "none", "board"])
        self.assertAlmostEqual(tries[1] - tries[0], 2.0, delta=0.01, msg="every 2.0 s")
        attached_s = found[-1][1]
        configs = [(t, f) for t, f in rig.board_frames("CONFIG", since_s=unplugged_at[0])]
        self.assertEqual([(f["key"], f["value"]) for _t, f in configs],
                         [(G.CONFIG_KEY_TELEOP_TIMEOUT_MS, 700)], "the engine's CONFIG, once, to the new client")
        first_sample_s = next(s.arrival_mono_ns / 1e9 for s in rig.followers if s.arrival_mono_ns / 1e9 > attached_s)
        self.assertGreater(first_sample_s, configs[0][0], "applied before its first sample is forwarded")
        links = [state for state in rig.link_states if state[0] == "lost"]
        self.assertTrue(links, "the engine heard the follower go")
        self.assertEqual(rig.link_states[-1][0], "ok", "and come back")
        self.assertEqual([state for state in rig.link_states if state[0] != "ok" and state[2] == "ok"], [],
                         "an arm that is not there has its reason: the student reads it on the card")
        self.assertTrue(rig.engine.energise().ok, "the new client serves the engine")


    def test_a_client_whose_board_was_unplugged_is_forgotten(self):
        """Else each pulled cable leaves one behind, 14 KB with all it knew (the long run, 2026-12-24)."""
        logging.disable(logging.CRITICAL)                # pytest keeps each record, and with its error the client's frame
        self.addCleanup(logging.disable, logging.NOTSET)
        rig = self.rig(leader_pose=None, rediscover=lambda rig: D.FollowerLink(
            "follower-sim", *(lambda client, result: (client, result.hello_ack))(*rig.new_port_client())))
        gone = []
        for _ in range(3):
            old = rig.board
            gone.append(weakref.ref(old))
            rig.port.failed = True
            rig.run_until(lambda: rig.board is not old, limit_s=8.0)
            rig.run_for(0.2)
            del old
        self.assertEqual([event.code for event in rig.events].count("boot"), 1, "the same board, told once")
        gc.collect()
        self.assertEqual([ref() for ref in gone], [None] * 3)

    def test_a_pc_without_an_arm_has_an_arm_link_all_the_same(self):
        """As it starts there: nothing found, the app says hello and hears why."""
        arm_links_end, apps_end = ipc.in_process_pair(blocking=False)
        core, states = K.ArmLink(arm_links_end), []
        self.addCleanup(core.close)
        core.attach_follower(None, None, "no_board")
        core.attach_leader(None)

        def both_go_on():
            app.pump_io()
            core.read_ipc()
            core.run_requests()
            core.flush_outbound()
        app = C.ArmLinkClient.from_connection(apps_end, threads=False, pump=both_go_on,
                                              on_link_state=lambda *state: states.append(state))
        self.assertTrue(app.connect().ok)
        both_go_on()
        app.pump_io()
        self.assertEqual(states, [("absent", "absent", "no_board")])
        self.assertEqual(app.energise().code, "no_board")

    def test_the_failed_port_is_let_go_before_the_search(self):
        """A port belongs to one opener at a time. One that failed and is still there (a write that got stuck, an error of
        its driver) would refuse the arm link's own search for as long as the arm link had it open."""
        open_at_the_search = []

        def rediscover(rig):
            open_at_the_search.append(rig.port.is_open)
            self.assertTrue(rig.board.failed, "it is the failed client's port, and the client says so still")
            return None

        rig = self.rig(leader_pose=None, rediscover=rediscover)
        rig.run_for(0.2)
        self.assertTrue(rig.port.is_open)
        rig.port.failed = True
        rig.run_for(4.5)
        self.assertEqual(open_at_the_search, [False] * 3)

    def test_a_port_that_will_not_close_does_not_keep_it_from_the_search(self):
        searched = []
        rig = self.rig(leader_pose=None, rediscover=lambda rig: searched.append(rig.now_s()))
        rig.run_for(0.2)
        rig.port.close = mock.Mock(side_effect=OSError("the device was removed"))
        rig.port.failed = True
        rig.run_for(4.5)
        self.assertEqual(len(searched), 3)
        self.assertTrue(rig.port.close.called)


class ReplugDuringTheHandover(RigCase):
    """A MODE TELEOP on its way when the follower's cable is pulled (verification of B14, round 2; the verifier's
    probe G): the re-discovered client numbers its commands from 1, so no STATE of it would ever reflect the old id.
    ``attach_follower`` forgets the pending MODE TELEOP and the latch baseline itself, whatever the boot event's
    timing: afterwards the engine's setpoints in mode SETPOINT move the arm again."""

    def test_the_new_follower_takes_engine_setpoints(self):
        pulled = []

        def rediscover(rig):
            if not pulled or rig.now_s() < pulled[0] + 0.5:
                return None
            client, result = rig.new_port_client()
            # Its EVENT boot is delivered BEFORE the attach (discovery read it), so no boot event can reset anything
            # afterwards: the attach itself must.
            for _ in range(200):
                if client in rig.link._boot_of:              # noqa: SLF001
                    break
                client.pump()
            self.assertIn(client, rig.link._boot_of)          # noqa: SLF001
            return D.FollowerLink("follower-sim-2", client, result.hello_ack)

        rig = self.rig(rediscover=rediscover)
        for _ in range(400):                                # the old client's command ids run far ahead of the
            rig.engine.config_tighten("teleop_timeout_ms", 900)   # new client's, which start from 1
        prep = rig.engine.teleop_prepare()
        self.assertTrue(rig.sync_glide(prep.leader_action_q).ok)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        rig.sb.answer_late("MODE", None)                    # the MODE TELEOP's answer never comes on this cable
        old = rig.board
        own_wait = old.wait

        def wait(pending, timeout_s=None):
            if pending.name == "MODE" and not pulled:
                rig.sb.advance_to(rig.sb.now_us + 5_000)
                pulled.append(rig.now_s())
                rig.port.failed = True                       # the cable is pulled while the MODE is on its way
            return own_wait(pending, timeout_s)

        old.wait = wait
        self.assertFalse(rig.engine.teleop_on().ok)
        rig.run_until(lambda: rig.board is not old, limit_s=8.0)
        rig.run_for(0.3)
        self.assertEqual(rig.link._teleop_cmd_pending, 0)                # noqa: SLF001
        for latch in ("teleop_lost", "setpoint_lost", "link_lost", "restart_hold"):
            rig.engine.clear_latch({latch})
        self.assertTrue(rig.engine.mode("setpoint").ok)
        start = rig.follower_q()[0]
        rig.setpoint_q = moved(rig.follower_q(), 0, 0.2)
        rig.setpoint_hz = 30
        rig.run_for(2.0)
        self.assertAlmostEqual(rig.follower_q()[0] - start, 0.2, delta=0.01, msg="the engine moves the arm")


class RediscoveryThreaded(RigCase):
    def test_a_rediscovered_follower_reads_on_its_own_thread(self):
        # The process's own run(): its threads, the soft board on the paced wall clock. The first port is pulled; the
        # supervisor's re-discovery returns a client on a new port, which must read on a thread of its own.
        board = S.SoftBoard(fs.v1_arm(present=TR.ticks_of(POSE), clock=AC.PacedClock()))
        self.addCleanup(board.close)
        lock = threading.Lock()
        first_port = AC.WallPort(board, lock=lock)
        plugged = []

        def rediscover():
            if not plugged:
                return None
            client = core.board_client_factory(Transport(AC.WallPort(board, lock=lock)))
            result = client.connect()
            return D.FollowerLink("follower-2", client, result.hello_ack) if result.code == "ok" else None

        armlink_end, engine_end = ipc.in_process_pair(blocking=True)
        core = K.ArmLink(armlink_end, rediscover=rediscover)
        first = core.board_client_factory(Transport(first_port))
        self.assertEqual(first.connect().code, "ok")
        core.attach_follower("follower-1", first)
        codes = []
        runner = threading.Thread(target=lambda: codes.append(armlink_main.run(core, clock.SYSTEM)), daemon=True)
        runner.start()
        followers, links = [], []
        engine = C.ArmLinkClient(engine_end, on_follower=followers.append, on_link_state=lambda *a: links.append(a))
        self.addCleanup(engine.close)
        self.assertTrue(engine.connect(timeout_s=HANG_GUARD_S).ok)
        time.sleep(0.3)
        first_port.failed = True                          # the cable is pulled
        time.sleep(0.5)
        gone_at = time.monotonic_ns()
        plugged.append(True)                              # and plugged in again
        deadline = time.monotonic() + HANG_GUARD_S
        while not any(s.arrival_mono_ns > gone_at for s in followers) and time.monotonic() < deadline:
            time.sleep(0.02)
        later = [s for s in followers if s.arrival_mono_ns > gone_at]
        self.assertGreater(len(later), 0, "the new client's samples flow: its reader thread runs")
        self.assertIs(core.client.failed, False)
        self.assertIn("lost", [state[0] for state in links])
        self.assertTrue(engine.shutdown().ok)
        runner.join(HANG_GUARD_S)
        self.assertEqual(codes, [0])


class Leader(RigCase):
    def test_a_lost_leader_ends_teleop_leader_lost(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)

        def pulled(data):
            raise OSError("the leader's adapter was removed")

        rig.leader_port.write = pulled
        rig.run_for(0.1)
        self.assertEqual(rig.teleop_state(), ("lost", "leader_lost"))
        self.assertIn("leader_lost", [e.code for e in rig.events])
        self.assertIsNone(rig.link.leader)
        prep = rig.engine.teleop_prepare()
        self.assertEqual(prep.code, "leader_absent", "no leader: PREPARE answers at once")

    def test_a_leader_that_does_not_lead_is_missed_too(self):
        """Its cable is out and in again between two lessons. Nobody read it, so the app went on showing a leader, the arm
        link kept the dead port, and the first start of the teleoperation said „nicht gefunden“ with the cable in."""
        rig = self.rig()
        first, sims = rig.leader_port, []

        def ports():
            return [mock.Mock(device="leader-sim", vid=0x1A86, pid=0x55D3)] if sims else []

        rig.link.set_leader_scan(D.LeaderScan(
            owned=lambda: {"follower-sim"}, ports=ports, clock=rig.clock,
            opener=lambda device, baud: Transport(sims[0].serial(timeout=0.01), rig.clock), leader=rig.link.leader))
        rig.run_for(5.0)
        self.assertEqual(rig.link_states[-1][1], "ok", "there, and asked now and then")
        first.write = mock.Mock(side_effect=OSError("the leader's adapter was removed"))
        rig.run_for(2.5)
        self.assertIsNone(rig.link.leader)
        self.assertFalse(first.is_open, "a dead port is let go")
        self.assertNotEqual(rig.link_states[-1][1], "ok", "the app knows")
        self.assertEqual([e.code for e in rig.events].count("leader_lost"), 1)
        sims.append(fs.leader_arm(state="provisioned", present=TR.ticks_of(POSE), clock=TR.BoardDrivenClock(rig.sb)))
        rig.run_for(2.5)
        self.assertTrue(rig.engine.teleop_prepare().result.ok, "at the first try")

    def test_a_leader_with_a_servo_that_does_not_answer_is_named_and_not_taken(self):
        """The scan found it in part and told nobody: the app said „kein Leader“ to a student who sees one in front of him."""
        rig = self.rig(leader_pose=None)
        sims = fs.leader_arm(state="provisioned", present=TR.ticks_of(POSE), clock=TR.BoardDrivenClock(rig.sb))
        sims.set_silent(13)
        there = [mock.Mock(device="leader-sim", vid=0x1A86, pid=0x55D3)]
        rig.link.set_leader_scan(D.LeaderScan(owned=lambda: {"follower-sim"}, ports=lambda: there, clock=rig.clock,
                                              opener=lambda device, baud: Transport(sims.serial(timeout=0.01), rig.clock)))
        rig.run_for(5.0)
        told = [e for e in rig.events if e.code == "leader_fingerprint"]
        self.assertEqual([e.sentence_de for e in told], [texts_de.sentence("leader_silent", sid=13)], "once, not at every scan")
        self.assertIsNone(rig.link.leader)
        self.assertNotEqual(rig.link_states[-1][1], "ok")
        sims.set_silent(13, False)
        rig.run_for(2.5)
        self.assertEqual(rig.link_states[-1][1], "ok", "the plug sits again")
        self.assertEqual(len([e for e in rig.events if e.code == "leader_fingerprint"]), 1)

    def test_it_is_missed_after_a_teleoperation_that_was_lost_too(self):
        """„Verloren“ lasts until somebody prepares again or switches off, all day if need be, and a cable that was pulled
        is what most often leads there. What the teleoperation was lost by stays said."""
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.link._lose("engine_silent")                              # noqa: SLF001 - any cause; its own tests are elsewhere
        rig.run_for(0.1)
        rig.leader_port.write = mock.Mock(side_effect=OSError("the leader's adapter was removed"))
        rig.run_for(2.5)
        self.assertIsNone(rig.link.leader)
        self.assertEqual(rig.teleop_state(), ("lost", "engine_silent"))

    def test_an_idle_leader_is_asked_for_its_port_and_nothing_else(self):
        for start in ("off", "lost"):
            with self.subTest(start):
                rig = self.rig()
                if start == "lost":
                    self.assertTrue(rig.activate_teleop().ok)
                    rig.link._lose("engine_silent")                  # noqa: SLF001
                    rig.run_for(0.1)
                before = len(rig.leader_packets())
                rig.run_for(10.0)
                asked = [(packet.instr, packet.id) for packet in rig.leader_packets()[before:]]
                self.assertEqual(asked, [(fs.PING, spec.LEADER_SERVO_IDS[0])] * 5, "one PING every two seconds")

    def test_two_who_meet_the_dead_port_lose_the_leader_once(self):
        """Two of the look, the relay and a PREPARE at the same moment. The slower one, whichever it is, must not throw away
        the leader found meanwhile."""
        for slower, call in (("the look", "ping"), ("a PREPARE", "ping"), ("the relay", "sync_read")):
            for found_again in (False, True):
                with self.subTest(slower, found_again=found_again):
                    rig = self.rig()
                    if slower == "the relay":
                        self.assertTrue(rig.engine.teleop_prepare().result.ok)
                    rig.run_for(0.1)
                    dead, new = rig.link.leader, D.LeaderLink("leader-sim-2", mock.Mock())

                    def while_it_waited(*_args):
                        rig.link._leader_lost(OSError("removed"), dead)          # noqa: SLF001 - the faster one
                        if found_again:
                            rig.link.attach_leader(new)
                        raise OSError("removed")

                    with mock.patch.object(dead.bus, call, while_it_waited):
                        if slower == "a PREPARE":
                            self.assertEqual(rig.engine.teleop_prepare().code, "leader_absent")
                        rig.run_until(lambda: rig.link.leader is not dead, limit_s=3.0)
                    self.assertIs(rig.link.leader, new if found_again else None)
                    self.assertEqual([e.code for e in rig.events].count("leader_lost"), 1)

    def test_a_leader_found_while_its_loss_is_being_told_is_there(self):
        """The scan is quick and the one who tells the loss is held up: the app hears „lost“ before „found“, and the arm
        link's own word stays true (the check's M1)."""
        rig = self.rig()
        rig.run_for(0.1)
        dead, new = rig.link.leader, D.LeaderLink("leader-sim-2", mock.Mock())
        scan = mock.Mock(poll=lambda: None, missing=())

        def closed():                                                # from here on a scan may find it
            rig.link.attach_leader(new)
            rig.link.outbound.put("I_EVENT", ipc.armlink_event("leader_ok", rig.now_ns()))
        scan.lost = closed
        rig.link.set_leader_scan(scan)
        rig.link._leader_lost(OSError("a write got stuck"), dead)     # noqa: SLF001
        rig.run_for(0.1)
        self.assertEqual([e.code for e in rig.events][-2:], ["leader_lost", "leader_ok"])
        self.assertEqual([state[1] for state in rig.link_states][-2:], ["lost", "ok"])
        rig.link._send_link_state()                                   # noqa: SLF001 - the next one, whatever brings it
        rig.run_for(0.1)
        self.assertEqual((rig.link_states[-1][1], rig.link.leader), ("ok", new))

    def test_a_leader_without_power_is_not_lost_by_that(self):
        rig = self.rig()
        for sid in spec.LEADER_SERVO_IDS:
            rig.leader_bus.set_silent(sid)
        rig.run_for(5.0)
        self.assertIsNotNone(rig.link.leader)
        self.assertEqual(rig.link_states[-1][1], "ok")

    def test_nobody_asks_beside_the_relay(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.1)
        before = len(rig.leader_bus.packets)
        rig.run_for(5.0)
        self.assertEqual({packet.instr for packet in rig.leader_bus.packets[before:]}, {fs.SYNC_READ})

    def test_a_leader_that_appears_is_attached_with_leader_ok(self):
        rig = self.rig(leader_pose=None)
        sim = fs.leader_arm(state="provisioned", present=TR.ticks_of(POSE), clock=TR.BoardDrivenClock(rig.sb))
        offered = []

        def ports():
            return [type("Port", (), {"device": "leader-sim", "vid": 0x1A86, "pid": 0x55D3})()] if offered else []

        scan = D.LeaderScan(owned=lambda: {"follower-sim"}, ports=ports,
                            opener=lambda device, baud: Transport(sim.serial(timeout=0.01), rig.clock),
                            clock=rig.clock)
        rig.link.set_leader_scan(scan)
        rig.run_for(2.5)
        self.assertIsNone(rig.link.leader)
        offered.append(True)                                # the leader's adapter is plugged in
        rig.run_for(2.5)
        self.assertIsNotNone(rig.link.leader)
        self.assertIn("leader_ok", [e.code for e in rig.events])
        self.assertEqual(rig.link_states[-1][1], "ok")
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        self.assertEqual(sim.write_log, [])

    def test_a_relay_read_with_a_servo_missing_sends_nothing(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.2)
        rig.leader_bus.set_silent(14, True)
        t = rig.now_s()
        rig.run_for(1.2)
        self.assertEqual(rig.board_frames("SETPOINT", since_s=t + 0.02), [], "never a guessed setpoint")
        partial = [s for s in rig.leaders if s.arrival_mono_ns / 1e9 > t]
        self.assertTrue(partial and all(s.ok_mask != 0x3F for s in partial), "the partial reads are recorded")
        self.assertTrue(all(s.action_rad[3] != s.action_rad[3] for s in partial), "missing joints NaN")
        self.assertTrue(rig.latch_mask() & S.LATCH["teleop_lost"], "the board's stream watchdog latched")
        self.assertEqual(rig.teleop_state(), ("lost", "teleop_lost"))


class ThreadOrder(RigCase):
    def test_a_state_from_before_the_mode_never_ends_teleop(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        on_cmd = rig.link._on_cmd_id                                  # noqa: SLF001
        stale = dict(rig.latest_state(), kernel_state=S.STATE["hold"], last_cmd_id=on_cmd - 1, latch_mask=0)
        # The request worker set ON while the board reader still delivers a STATE written before the MODE.
        rig.link._on_board_state(rig.board, bc.Received("STATE", stale, rig.now_ns(), rig.board.session.boot_id))
        self.assertEqual(rig.link.teleop_state, "on")
        later = dict(stale, last_cmd_id=on_cmd)
        rig.link._on_board_state(rig.board, bc.Received("STATE", later, rig.now_ns(), rig.board.session.boot_id))
        self.assertEqual((rig.link.teleop_state, rig.link.teleop_code), ("lost", "teleop_lost"),
                         "one that reflects the MODE and shows no TELEOP does")

    def test_the_app_s_last_word_is_the_one_that_is_so(self):
        """Whoever tells the app of a state is held up just before the word goes out, and another thread changes that state and tells
        it: the word that is out of date by then may not be the last one (2 of 13 092 with real threads, the check's W1)."""
        leader = D.LeaderLink("leader-sim-2", mock.Mock())

        def link_word(name, fields):
            return fields["leader"] if name == "I_LINK_STATE" else None

        def event(name, fields):
            return codes.BY_VALUE[fields["code"]].name if name == "I_EVENT" else None

        def teleop_word(name, fields):
            return T.STATE_NAME[fields["state"]] if name == "I_TELEOP_STATE" else None

        def lost(rig):
            rig.link._leader_lost(OSError("pulled"), leader)          # noqa: SLF001

        def found(rig):
            rig.link.set_leader_scan(mock.Mock(poll=lambda: leader, missing=()))
            rig.link.supervise(rig.now_ns())
        scenes = {
            "found, and pulled again at once": (found, lost, link_word, K.LINK_NUMBER["lost"]),
            "its events": (found, lost, event, "leader_lost"),
            "pulled, while the board's reader tells of the board": (
                lambda rig: (setattr(rig.link, "_leader", leader), setattr(rig.link, "_leader_state", "ok"),
                             rig.link._on_board_link(rig.board, "lost", "no_board")), lost, link_word, K.LINK_NUMBER["lost"]),    # noqa: SLF001
            "a teleoperation that ended, and is prepared again": (
                lambda rig: rig.link._set_teleop(T.LOST, "link_lost"),                       # noqa: SLF001
                lambda rig: rig.link._set_teleop(T.PREPARED, "ok"), teleop_word, "prepared")}    # noqa: SLF001
        for name, (first, then, word, last) in scenes.items():
            with self.subTest(name):
                rig = self.rig(leader_pose=None)
                rig.run_for(0.1)
                put, said, held, other = rig.link.outbound.put, [], [], threading.Thread(target=then, args=(rig,), daemon=True)

                def slow(kind, fields):
                    if word(kind, fields) is not None and not held:
                        held.append(kind)
                        other.start()
                        other.join(0.3)                                # as long as it needs, or it waits for the lock we hold
                    said.append(word(kind, fields))
                    put(kind, fields)
                with mock.patch.object(rig.link.outbound, "put", slow):
                    first(rig)
                    other.join(HANG_GUARD_S)
                self.assertFalse(other.is_alive())
                self.assertEqual([each for each in said if each is not None][-1], last, said)

    def test_the_newest_start_of_the_board_is_the_last_one_told(self):
        """The handshake has looked up the board's start, and the board starts again: its reader brings the new one and tells it. Told
        after that, the old one would be the last the app hears (the check's Y3)."""
        rig = self.rig(leader_pose=None)
        rig.run_for(0.1)
        core, client = rig.link, rig.board
        old = core._boot_of[client]                                   # noqa: SLF001
        new = old._replace(boot_id=old.boot_id + 1, fields={**old.fields, "board_us": 1})
        reader = threading.Thread(target=core._on_board_event, args=(client, new), daemon=True)        # noqa: SLF001
        put, told = core.outbound.put, []

        class Boots(dict):
            def get(self, key, default=None):
                found = super().get(key, default)
                if reader.ident is None:
                    reader.start()
                    reader.join(0.3)                                  # as long as it needs, or it waits for the lock we hold
                return found

        def noted(kind, fields):
            if kind == "I_EVENT" and fields["code"] == codes.BOOT:
                told.append(fields["board_us"])
            put(kind, fields)
        core._boot_of, core._sent_boot_id, core._session = Boots(core._boot_of), None, False             # noqa: SLF001
        with mock.patch.object(core.outbound, "put", noted):
            core._on_hello({"ipc_version": ipc.IPC_VERSION, "engine_pid": 1})                            # noqa: SLF001
            reader.join(HANG_GUARD_S)
        self.assertEqual(told[-1], 1, told)
        self.assertEqual(told.count(1), 1)

    def test_a_board_that_is_gone_has_no_start_to_tell(self):
        """The follower goes while its reader tells of its start."""
        rig = self.rig(leader_pose=None)
        rig.run_for(0.1)
        rig.link.attach_follower(None, None, "no_board")
        rig.link._send_boot()                                         # noqa: SLF001

    def test_a_state_of_before_our_hold_is_no_new_teleop(self):
        """A start that was given up came late and is taken back. What a STATE says counts once it knows our HOLD; a board that took the
        place of another counts its commands anew, so nothing of the old one's stands in the way."""
        rig = self.rig()
        core, client, seen = rig.link, rig.board, rig.latest_state()
        core._gave_up = True                                          # noqa: SLF001

        def says_teleop(last_cmd_id):
            state = dict(seen, kernel_state=S.STATE["teleop"], last_cmd_id=last_cmd_id, latch_mask=0)
            before = core._taking_back                                # noqa: SLF001
            core._on_board_state(client, bc.Received("STATE", state, rig.now_ns(), client.session.boot_id))       # noqa: SLF001
            return core._taking_back is not before                    # noqa: SLF001
        self.assertTrue(says_teleop(1), "the late one is taken back")
        hold = core._taking_back                                      # noqa: SLF001
        self.assertFalse(says_teleop(1), "it is under way")
        rig.run_for(0.1)
        self.assertTrue(hold.done and hold.result.ok)
        self.assertFalse(says_teleop(hold.cmd_id - 1), "from before it, and handed over behind its answer")
        self.assertTrue(says_teleop(hold.cmd_id), "another late one")
        rig.run_for(0.1)
        core.attach_follower("another", client)
        self.assertTrue(says_teleop(1), "a board of its own")

    def test_the_first_cause_of_lost_wins(self):
        # The supervisor (engine silence) and the board reader (a latch) end teleop at the same moment: the
        # supervisor is held inside the state change while the reader loses; one LOST, never a code that flips.
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        inside, release = threading.Event(), threading.Event()
        original = rig.link._set_teleop                               # noqa: SLF001

        def held(state, code="ok"):
            if code == "engine_silent":
                inside.set()
                release.wait(HANG_GUARD_S)
            original(state, code)

        rig.link._set_teleop = held                                   # noqa: SLF001
        supervisor = threading.Thread(target=rig.link._lose, args=("engine_silent",))  # noqa: SLF001
        reader = threading.Thread(target=rig.link._lose, args=("collision",))          # noqa: SLF001
        supervisor.start()
        self.assertTrue(inside.wait(HANG_GUARD_S))
        reader.start()
        reader.join(0.2)
        release.set()
        supervisor.join(HANG_GUARD_S)
        reader.join(HANG_GUARD_S)
        self.assertEqual((rig.link.teleop_state, rig.link.teleop_code), ("lost", "engine_silent"))
        rig.link.flush_outbound()
        rig.engine.pump_io()
        self.assertEqual([s for s in rig.teleop_states if s[0] == "lost"], [("lost", "engine_silent")])

    def test_a_prepare_while_on_is_refused(self):
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        packets = len(rig.leader_packets())
        prep = rig.engine.teleop_prepare()
        self.assertEqual(prep.code, "bad_mode")
        self.assertEqual(rig.teleop_state(), ("on", "ok"))
        reads = [p for p in rig.leader_packets()[packets:] if p.instr != fs.SYNC_READ]
        self.assertEqual(reads, [], "no fingerprint read while the relay streams")


class Requests(RigCase):
    def test_fw_info(self):
        rig = self.rig(leader_pose=None)
        info = rig.engine.firmware_info()
        self.assertTrue(info.result.ok)
        ack = rig.board.session.hello_ack
        self.assertEqual((info.build_number, info.boot_id, info.features, info.variant),
                         (ack["build_number"], ack["boot_id"], ack["features"], ack["variant"]))
        self.assertEqual(len(info.servos), 6)

    def test_read_state_ring(self):
        rig = self.rig(leader_pose=None)
        rig.run_for(2.0)
        ring = rig.engine.read_state_ring()
        self.assertGreater(len(ring), 150)
        stamps = [item["board_us"] for item in ring]
        self.assertEqual(stamps, sorted(stamps), "oldest first, in order")
        self.assertTrue(all(b - a == 10_000 for a, b in zip(stamps, stamps[1:])), "every cycle, none twice")

    def test_engine_setpoints_are_dropped_while_teleop_is_on(self):
        # In TELEOP the board takes every SETPOINT as a teleop frame: an engine row would fight the relay's.
        rig = self.rig()
        self.assertTrue(rig.activate_teleop().ok)
        rig.setpoint_q = moved(POSE, 0, 0.4)
        rig.setpoint_hz = 30
        t = rig.now_s()
        rig.run_for(0.5)
        rows = TR.ticks_of(moved(POSE, 0, 0.4))
        frames = [f for _t, f in rig.board_frames("SETPOINT", since_s=t)]
        self.assertTrue(frames and all(f["tick"][0] != rows[0] for f in frames),
                        "only the relay's frames reach the board")
        self.assertGreater(rig.link.stats["sp_dropped_teleop"], 10)

    def test_a_superseded_traj_is_ok_without_a_code(self):
        rig = self.rig(leader_pose=None)
        rig.sb.answer_late("TRAJ", None)                    # the JUMP's ACK never comes back
        rail = rig.link.rail
        original = rail.on_state

        def stop_once(received):                            # another producer's STOP while the JUMP is unanswered
            original(received)
            if rail.stats["messages"] and not stopped:
                stopped.append(rig.board.submit("STOP", {"kind": G.STOP_KIND_HOLD_COMMANDED}))

        stopped = []
        rail.on_state = stop_once
        result = rig.engine.traj(list(spec.JOINT_NAMES), [(0.5, moved(POSE, 0, 0.2))])
        self.assertEqual((result.ok, result.code, result.detail, result.sentence_de), (True, "ok", 1, ""))
        rig.run_for(0.05)                                   # the rail settles the message at its next STATE
        self.assertEqual(rail.last_end, "superseded")
        self.assertFalse([e for e in rig.events if e.code == "traj_aborted"], "no traj_aborted for it")


if __name__ == "__main__":
    unittest.main()


def knows(rig, op) -> bytes:
    """The payload of an engine that goes by its newest reading."""
    return ipc.encode_op_fields(op, {"stops": rig.followers[-1].stops})


class PriorityLane(RigCase):
    """The engine's STOP, TORQUE_OFF, MODE HOLD and ``teleop_off`` reach the board within one cycle of their receipt,
    whatever request the worker is answering (verification of B14, MAJOR-2; B13a's priority lane, spec C's C6-01b).
    The rig runs the process's other threads while a request waits (``teleop_rig``); the stop is sent from inside
    that wait. Every request is answered, matched by its id."""

    CYCLE_S = 0.010

    def _traj(self, rig, delta=1.0):
        target = moved(POSE, 0, delta)
        points = [(0.2 * k, [a + (b - a) * k / 20 for a, b in zip(POSE, target)]) for k in range(1, 21)]
        return ipc.encode_traj(list(spec.JOINT_NAMES), points, rig.followers[-1].stops)

    def _sent_at(self, rig, req, op, payload, delay_s):
        sent = []

        def send():
            sent.append(rig.now_s())
            rig.raw_request(req, op, payload)

        rig.after(delay_s, send)
        return sent

    def _answered(self, rig, *reqs):
        replies = {}

        def done():
            for req in reqs:
                if req not in replies:
                    reply = rig.raw_reply(req)
                    if reply is not None:
                        replies[req] = reply
            return len(replies) == len(reqs)

        self.assertTrue(rig.run_until(done, limit_s=3.0), "every request answered")
        return replies

    def test_a_stop_behind_a_waiting_traj_reaches_the_board_at_once(self):
        stop = ipc.encode_op_fields("stop", {"value": G.ENUMS["stop_kind"]["path_decel"]})
        for delay_us in (0, 50_000, 300_000, None):
            with self.subTest(traj_ack_delay_ms=None if delay_us is None else delay_us / 1000):
                rig = self.rig(leader_pose=None)
                rig.sb.answer_late("TRAJ", delay_us)
                t0 = rig.now_s()
                rig.raw_request(9001, "traj", self._traj(rig))
                sent = self._sent_at(rig, 9002, "stop", stop, 0.005)
                replies = self._answered(rig, 9001, 9002)
                stops = rig.board_frames("STOP", since_s=t0)
                self.assertEqual(len(stops), 1)
                self.assertLessEqual(stops[0][0] - sent[0], self.CYCLE_S, "at the board within one cycle")
                self.assertEqual(replies[9002][0], "ok")
                self.assertIn(replies[9001], (("ok", 0), ("ok", 1)))
                self.assertTrue(rig.run_until(lambda: rig.sb.view()["state_name"] == "hold", limit_s=3.0),
                                "the arm decelerates on its path and holds")

    def test_torque_off_behind_teleop_prepare(self):
        rig = self.rig()
        t0 = rig.now_s()
        rig.raw_request(9101, "teleop_prepare")
        sent = self._sent_at(rig, 9102, "torque_off", ipc.encode_op_fields("torque_off", {"value": 0x3F}), 0.030)
        replies = self._answered(rig, 9101, 9102)
        frames = rig.board_frames("TORQUE_OFF", since_s=t0)
        self.assertEqual(len(frames), 1)
        self.assertLessEqual(frames[0][0] - sent[0], self.CYCLE_S)
        self.assertEqual(replies[9102][0], "ok")
        self.assertEqual(replies[9101][0], "busy", "the PREPARE the TORQUE_OFF overtook did not take effect")
        self.assertNotIn("prepared", [state for state, _code in rig.teleop_states])
        self.assertEqual(rig.sb.view()["torque_mask"], 0)

    def test_mode_hold_behind_a_waiting_traj(self):
        rig = self.rig(leader_pose=None)
        rig.sb.answer_late("TRAJ", 300_000)
        t0 = rig.now_s()
        rig.raw_request(9401, "traj", self._traj(rig))
        sent = self._sent_at(rig, 9402, "mode", ipc.encode_op_fields("mode", {"value": G.MODE_HOLD, "stops": 0}), 0.005)
        replies = self._answered(rig, 9401, 9402)
        modes = rig.board_frames("MODE", since_s=t0)
        self.assertEqual(len(modes), 1)
        self.assertLessEqual(modes[0][0] - sent[0], self.CYCLE_S)
        self.assertEqual(replies[9402][0], "ok")

    def test_teleop_off_behind_the_mode_teleop_wait(self):
        # 20 ms in, the board's STATE already says TELEOP; 1 ms in, none does yet and only the MODE TELEOP on its way
        # tells that the board is entering TELEOP: teleop_off holds it in both.
        for delay_s in (0.001, 0.020):
            with self.subTest(teleop_off_after_ms=delay_s * 1000):
                rig = self.rig()
                prep = rig.engine.teleop_prepare()
                self.assertTrue(rig.sync_glide(prep.leader_action_q).ok)
                self.assertTrue(rig.engine.teleop_prepare().result.ok)
                rig.sb.answer_late("MODE", 300_000)
                t0 = rig.now_s()
                rig.raw_request(9501, "teleop_on", knows(rig, "teleop_on"))
                sent = self._sent_at(rig, 9502, "teleop_off", b"", delay_s)
                replies = self._answered(rig, 9501, 9502)
                self.assertEqual(replies[9502][0], "ok")
                self.assertNotEqual(replies[9501][0], "ok", "teleop never began")
                holds = [(t, f) for t, f in rig.board_frames("MODE", since_s=t0) if f["mode"] == G.MODE_HOLD]
                self.assertEqual(len(holds), 1)
                self.assertLessEqual(holds[0][0] - sent[0], self.CYCLE_S)
                rig.run_for(1.3)
                self.assertNotIn("on", [state for state, _code in rig.teleop_states])
                self.assertEqual(rig.teleop_state(), ("off", "ok"))
                self.assertEqual(rig.board_frames("SETPOINT", since_s=t0), [])
                self.assertEqual(rig.latch_mask(), 0, "held by the engine's teleop_off, no stream watchdog latch")


class Fence(RigCase):
    """A stop-class request fences every motion request the engine sent before it that has not reached the board: it
    is answered and never sent (B13a's priority lane, one step earlier; a traj ``ok`` with ``detail`` 1, the rest
    ``busy``)."""

    def test_a_traj_queued_before_a_stop_never_reaches_the_board(self):
        rig = self.rig(leader_pose=None)
        t0 = rig.now_s()
        rig.raw_request(9201, "traj", PriorityLane._traj(self, rig))
        rig.raw_request(9202, "stop", ipc.encode_op_fields("stop", {"value": G.ENUMS["stop_kind"]["path_decel"]}))
        replies = PriorityLane._answered(self, rig, 9201, 9202)
        rig.run_for(0.5)
        self.assertEqual(rig.board_frames("TRAJ", since_s=t0), [])
        self.assertEqual(replies[9201], ("ok", 1), "superseded: not executed, no traj_done follows")
        self.assertEqual(replies[9202][0], "ok")
        self.assertFalse([e for e in rig.events if e.code == "traj_done"])

    def test_the_worker_gets_a_request_only_when_nothing_lies_behind_it(self):
        """The process stood still, and whoever asked has given up meanwhile: his stop lies in the pipe behind the request. The worker is a
        thread of its own, and took the request up while the reader had not come to the stop yet."""
        stop = ipc.encode_op_fields("stop", {"value": G.ENUMS["stop_kind"]["path_decel"]})
        for op, frame, answer in (("traj", "TRAJ", ("ok", 1)), ("energise", "ENERGISE", ("busy", 0))):
            with self.subTest(op):
                rig = self.rig(leader_pose=None, energise=op == "traj")
                link, t0 = rig.link, rig.now_s()
                rig.raw_request(9231, op, PriorityLane._traj(self, rig) if op == "traj" else knows(rig, op))
                self.assertTrue(link.reader.read_once(0.0))
                self.assertIsNone(link.next_request(0.0), "nobody has looked whether something lies behind it")
                rig.raw_request(9232, "stop", stop)
                replies = PriorityLane._answered(self, rig, 9231, 9232)
                rig.run_for(0.3)
                self.assertEqual(rig.board_frames(frame, since_s=t0), [])
                self.assertEqual(replies[9231], answer)
                rig.raw_request(9233, op, PriorityLane._traj(self, rig) if op == "traj" else knows(rig, op))
                self.assertTrue(link.reader.read_once(0.0))
                self.assertFalse(link.reader.read_once(0.0))
                self.assertEqual(link.next_request(0.0)[0], 9233, "and at once when nothing does")

    def test_an_energise_queued_before_a_torque_off_never_lands_after_it(self):
        rig = self.rig(leader_pose=None, energise=False)
        t0 = rig.now_s()
        rig.raw_request(9211, "energise", knows(rig, "energise"))
        rig.raw_request(9212, "torque_off", ipc.encode_op_fields("torque_off", {"value": 0x3F}))
        replies = PriorityLane._answered(self, rig, 9211, 9212)
        rig.run_for(0.3)
        self.assertEqual(rig.board_frames("ENERGISE", since_s=t0), [])
        self.assertEqual(replies[9211][0], "busy")
        self.assertEqual(replies[9212][0], "ok")
        self.assertEqual(rig.sb.view()["torque_mask"], 0)

    def test_a_teleop_on_queued_before_teleop_off_never_begins(self):
        rig = self.rig()
        prep = rig.engine.teleop_prepare()
        self.assertTrue(rig.sync_glide(prep.leader_action_q).ok)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        t0 = rig.now_s()
        rig.raw_request(9221, "teleop_on", knows(rig, "teleop_on"))
        rig.raw_request(9222, "teleop_off")
        replies = PriorityLane._answered(self, rig, 9221, 9222)
        rig.run_for(0.3)
        self.assertEqual(replies[9221][0], "busy")
        self.assertEqual(rig.teleop_state(), ("off", "ok"))
        self.assertNotIn("on", [state for state, _code in rig.teleop_states])
        self.assertEqual([f for _t, f in rig.board_frames("MODE", since_s=t0) if f["mode"] == G.MODE_TELEOP], [])


class FenceAtTheModeSubmit(RigCase):
    """A stop that arrives after ``teleop_on``'s first checks and before its MODE TELEOP is submitted (verification of
    B14, round 2, N09): the second check, in the same lock hold as the submit, answers ``busy`` and sends nothing.
    ``ArmLink.before_mode_teleop`` is the dev/test hook that runs in exactly that gap."""

    def test_a_stop_in_the_gap_keeps_the_mode_off_the_board(self):
        rig = self.rig()
        prep = rig.engine.teleop_prepare()
        self.assertTrue(rig.sync_glide(prep.leader_action_q).ok)
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        stop = ipc.encode_op_fields("stop", {"value": G.ENUMS["stop_kind"]["hold_commanded"]})

        def stop_in_the_gap():
            rig.raw_request(9701, "stop", stop)
            rig.link.read_ipc()                              # the IPC reader takes it on receipt

        rig.link.before_mode_teleop = stop_in_the_gap
        t0 = rig.now_s()
        result = rig.engine.teleop_on()
        self.assertEqual((result.ok, result.code), (False, "busy"))
        rig.run_for(0.3)
        self.assertEqual([f for _t, f in rig.board_frames("MODE", since_s=t0) if f["mode"] == G.MODE_TELEOP], [])
        self.assertEqual(len(rig.board_frames("STOP", since_s=t0)), 1)
        self.assertEqual(rig.teleop_state(), ("off", "ok"))


class StopDeadline(RigCase):
    """A stop-class request the board never answers is answered ``busy`` at the arm link's deadline
    (``REQUEST_WAIT_S``), never later and never not at all (verification of B14, round 2, N15)."""

    def test_a_stop_never_answered_by_the_board(self):
        rig = self.rig(leader_pose=None)
        rig.sb.answer_late("STOP", None)
        t0 = rig.now_s()
        rig.raw_request(9801, "stop", ipc.encode_op_fields("stop", {"value": G.ENUMS["stop_kind"]["hold_commanded"]}))
        reply = []
        rig.run_until(lambda: reply.append(rig.raw_reply(9801)) or reply[-1] is not None, limit_s=3.0)
        self.assertEqual(reply[-1], ("busy", 0))
        self.assertLessEqual(rig.now_s() - t0, K.REQUEST_WAIT_S + 0.02, "inside the client's 2.0 s")

    def test_the_arm_links_own_deadline(self):
        # A board command whose answer never arrives at all (not even the board client's busy): the arm link's
        # deadline answers it.
        rig = self.rig(leader_pose=None)
        never = bc.Pending("STOP", {}, 0)
        rig.link._priority.append((9802, never, rig.now_ns() + int(K.REQUEST_WAIT_S * 1e9)))   # noqa: SLF001
        rig.run_for(K.REQUEST_WAIT_S - 0.05)
        self.assertIsNone(rig.raw_reply(9802), "not before the deadline")
        rig.run_for(0.07)
        self.assertEqual(rig.raw_reply(9802), ("busy", 0))
