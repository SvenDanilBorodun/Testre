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

import os
import sys
import threading
import time
import unittest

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
from edubotics_armlink.transport import Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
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
        self.assertTrue(rig.engine.energise().ok, "the new client serves the engine")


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
