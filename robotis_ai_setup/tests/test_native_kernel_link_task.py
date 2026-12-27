# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A host that misbehaves never reaches the arm (spec B, B09): it freezes, stops reading, floods, sends
garbage, opens twice, asks for the state ring in the middle of a motion. On the soft board, whose one thread
plays the two tasks in turn (the same core on two threads is ``test_native_kernel_two_tasks.py``); every
rig's trace replays in the sanitised runner when its test ends (``KernelCase``).
"""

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
from edubotics_boardproto import frame, pack  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, NAME_OF_CODE  # noqa: E402
from test_native_kernel_scenarios import LATCH, TICK, KernelCase, tick_path  # noqa: E402

COMMANDS_UNDER_WAY = 16   # kernel.h BP_KCMD_QUEUE
REQUESTS_UNDER_WAY = 4    # board.h BP_REQ_SLOTS
ANSWER_ROOM = 20          # board.h BP_OUT_ANSWERS
OUT_SLOTS = 64            # board.h BP_OUT_SLOTS
EVENT_ROOM = 12           # board.h BP_OUT_EVENTS


def wire(r):
    """[(seq, type)] of every frame the board put on the link."""
    out = []
    for line in r.sb.trace:
        if line.startswith("W ") and line != "W 00":
            packet = frame.decode_frame(bytes.fromhex(line[2:])[:-1])
            out.append((packet.seq, packet.type))
    return out


def gaps(frames):
    return sum(((b - a) & 0xFFFF) - 1 for (a, _x), (b, _y) in zip(frames, frames[1:]))


def end_of(joint, ticks):
    end = list(HOME)
    end[joint] += ticks
    return end


class Constants(unittest.TestCase):
    def test_this_files_numbers_are_the_cores(self):
        core = os.path.join(_REPO, "native", "firmware", "core")
        text = ""
        for name in ("board.h", "kernel.h"):
            with open(os.path.join(core, name), encoding="utf-8") as fh:
                text += fh.read()
        for line in (f"#define BP_KCMD_QUEUE {COMMANDS_UNDER_WAY} ", f"#define BP_REQ_SLOTS {REQUESTS_UNDER_WAY}u ",
                     "#define BP_OUT_ANSWERS (16u + BP_REQ_SLOTS)\n", f"#define BP_OUT_SLOTS {OUT_SLOTS}u\n",
                     f"#define BP_OUT_EVENTS {EVENT_ROOM}u\n"):
            self.assertIn(line, text)
        self.assertEqual(ANSWER_ROOM, COMMANDS_UNDER_WAY + REQUESTS_UNDER_WAY)


class NobodyReads(KernelCase):
    """The host link has no room, or the link task is held up: the bus task drops, never waits, and what must
    not be lost is not."""

    def goals(self, disturb, release):
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        mark = r.mark()
        self.assertEqual(r.traj(tick_path(HOME, end_of(0, 600), 2_000_000)), "ok")
        start = r.now
        r.run_until(start + 200_000)
        disturb(r)
        r.run_until(start + 1_700_000)
        release(r)
        r.run_until(start + 2_300_000)
        return r, [(t - start, sid, goal) for t, sid, goal in r.goal_writes(mark)]

    def test_the_arm_gets_the_same_goals_at_the_same_times(self):
        _r, calm = self.goals(lambda r: None, lambda r: None)
        for name, disturb, release in (
                ("no room", lambda r: setattr(r.sb, "link_full", True), lambda r: setattr(r.sb, "link_full", False)),
                ("held up", lambda r: r.sb.hold_link(True), lambda r: r.sb.hold_link(False))):
            with self.subTest(link=name):
                r, goals = self.goals(disturb, release)
                self.assertEqual(goals, calm)
                self.assertEqual(r.events("traj_done") and r.latch, 0)

    def test_answers_and_events_survive_a_link_without_room_and_the_gap_tells_the_rest(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.run_us(100_000)
        r.sb.link_full = True
        since = len(r.sb.received())
        ids = [r.send("CONFIG", key=2, reserved=0, value=1000) for _ in range(COMMANDS_UNDER_WAY - 1)]
        ids.append(r.send("STOP", kind=0, reserved=0))  # in HOLD: its own event, stop_done
        cycle = r.view()["cycle"]
        r.run_us(1_500_000)
        self.assertEqual(r.sb.received()[since:], [], "nothing went out")
        ran = r.view()["cycle"] - cycle
        self.assertGreaterEqual(ran, 149, "and the bus task went on")
        r.sb.link_full = False
        r.cycles(2)
        got = r.sb.received()[since:]
        self.assertEqual([f["cmd_id"] for _t, n, f, _s in got if n == "ACK"], ids, "every answer, in order")
        self.assertEqual([f["result"] for _t, n, f, _s in got if n == "ACK"], [0] * len(ids))
        self.assertEqual(len(r.events("stop_done")), 1, "the event too")
        states = [f["cycle"] for _t, n, f, _s in got if n == "STATE"]
        self.assertLess(len(states), 40, "STATE was dropped, the oldest kept")
        lost = gaps(wire(r))
        self.assertAlmostEqual(lost, ran + ran // 10 - len(states), delta=4, msg="as many as STATE and HEALTH lost")
        r.run_us(200_000)
        self.assertEqual(gaps(wire(r)), lost, "and none afterwards")

    def test_a_setpoint_and_a_heartbeat_still_count_while_nothing_goes_out(self):
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        r.sb.link_full = True
        for k in range(100):  # 2 s of a host that writes and never reads
            r.setpoint(end_of(0, k))
            r.run_us(20_000)
        self.assertEqual((r.state, r.latch), ("setpoint", 0))
        self.assertEqual(r.view()["goal"][0], HOME[0] + 99)


class Garbage(KernelCase):
    def test_no_garbage_moves_the_arm_or_ends_the_session(self):
        r = self.energised(fs.v1_arm(present=HOME))
        mark = r.mark()
        rng = random.Random(9)
        good = frame.encode_frame(pack("TRAJ", {"cmd_id": 9000, "stops": r.view()["stops"], "flags": 0, "purpose": 0, "start_at_us": 0,
                                                "points": [{"t_us": 0, "tick": list(HOME)}, {"t_us": 500_000, "tick": end_of(0, 300)}]}, 5))
        for _ in range(400):
            kind = rng.randrange(5)
            if kind == 0:                                              # noise
                data = bytes(rng.randrange(256) for _ in range(rng.randrange(1, 300)))
            elif kind == 1:                                            # a frame cut short, then a delimiter
                data = good[:rng.randrange(1, len(good) - 1)] + b"\x00"
            elif kind == 2:                                            # one byte changed: the CRC refuses it
                at = rng.randrange(len(good) - 1)
                data = good[:at] + bytes([good[at] ^ rng.randrange(1, 256)]) + good[at + 1:]
            elif kind == 3:                                            # longer than any frame
                data = bytes([0x55]) * 1500 + b"\x00"
            else:                                                      # well framed, no command of ours
                data = frame.encode_frame(frame.Packet(rng.choice([0x06, 0x3F, 0x41, 0x7F, 0x90]), b"\x01\x02\x03", 1))
            r.sb.link_rx(data)
            r.run_us(5_000)
        r.sb.link_rx(b"\x00")
        self.assertEqual((r.state, r.latch), ("hold", 0))
        self.assertEqual(r.goal_writes(mark), [], "no goal was written")
        self.assertEqual({NAME_OF_CODE[e["code"]] for e in r.h.named("ERROR")}, {"unknown_type"})
        self.assertGreater(sum(h["rx_bad_frames"] for h in r.h.named("HEALTH")), 200, "HEALTH counts them")
        self.assertEqual(r.traj(tick_path(HOME, end_of(0, 50), 200_000)), "ok", "and the next command works")

    def test_a_flood_of_commands_is_refused_busy_and_the_answers_keep_their_room(self):
        r = self.energised(fs.v1_arm(present=HOME))
        since = len(r.sb.received())
        ids = [r.send("CONFIG", key=2, reserved=0, value=1000) for _ in range(200)]
        rings = [r.send("DIAG_STATE_RING", from_index=0, count=10) for _ in range(20)]
        r.cycles(REQUESTS_UNDER_WAY + 2)  # one download a tick
        results = {}
        for _t, n, f, _s in r.sb.received()[since:]:
            if n == "ACK":
                self.assertNotIn(f["cmd_id"], results, "one answer each")
                results[f["cmd_id"]] = NAME_OF_CODE[f["result"]]
        self.assertEqual([results.get(i) for i in ids], ["ok"] * COMMANDS_UNDER_WAY + ["busy"] * (200 - COMMANDS_UNDER_WAY))
        self.assertEqual([results.get(i) for i in rings], ["ok"] * REQUESTS_UNDER_WAY + ["busy"] * (20 - REQUESTS_UNDER_WAY))
        self.assertEqual(r.do("CONFIG", key=2, reserved=0, value=1000), "ok", "the room is back")


    def test_a_flood_that_never_ends_does_not_keep_a_cycle_from_ending(self):
        """The link task fills the ring while the bus task empties it: a cycle takes as many commands as can be under
        way, and no more, or a host that never stops sending would end STATE, the BOOT key and the watchdogs."""
        r = self.energised(fs.v1_arm(present=HOME), trace=False)
        send, sent = r.bus.send, []
        began = r.sb.clock.now_us

        def flooded(data, drop_stale=True):
            now = r.sb.clock.now_us
            if now - began < 1_000_000 and (not sent or now - sent[-1] >= 600):
                sent.append(now)
                r.send("TORQUE_OFF", mask=0x3F, reserved=0)
            return send(data, drop_stale)

        r.bus.send = flooded
        cycle = r.view()["cycle"]
        r.cycles(1)
        self.assertLess(r.sb.clock.now_us - began, 40_000, "sixteen TORQUE_OFFs, 0.9 ms of the bus each, and its reads")
        self.assertLessEqual(len(sent), COMMANDS_UNDER_WAY + 12)
        r.run_us(1_500_000)
        self.assertGreater(r.view()["cycle"] - cycle, 50, "the cycles go on under the flood")
        self.assertEqual(r.do("TORQUE_OFF", mask=0x3F, reserved=0), "ok", "and the next host is served")

    def test_a_command_that_comes_while_another_is_applied_is_still_this_cycles(self):
        """TORQUE_OFF waits for nobody: one that arrives while the bus task applies an ENERGISE is applied right after."""
        r = self.energised(fs.v1_arm(present=HOME), trace=False)
        send, late = r.bus.send, []

        def with_a_torque_off(data, drop_stale=True):
            if not late and data[4] == fs.SYNC_WRITE and data[5] == 41:    # the ENERGISE's seed
                late.append(r.send("TORQUE_OFF", mask=0x3F, reserved=0))
            return send(data, drop_stale)

        r.bus.send = with_a_torque_off
        cycle = r.view()["cycle"]
        r.send("ENERGISE")
        r.cycles(1)
        self.assertEqual((len(late), r.view()["cycle"] - cycle, r.view()["torque_mask"]), (1, 1, 0))


class TwoHosts(KernelCase):
    def test_a_second_host_takes_the_session_and_the_first_ones_heartbeats_no_longer_count(self):
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.traj(tick_path(HOME, end_of(0, 900), 6_000_000)), "ok")
        r.run_us(500_000)
        queued = r.send("STOP", kind=0, reserved=0)  # the first host's last command, not yet applied
        second = r.sb.host(nonce=0x2222)
        ack = second.hello()
        self.assertEqual(ack["kernel_state"], S.STATE["moving"], "a HELLO changes nothing about the motion")
        last = r.now
        since = len(r.sb.received())
        r.run_us(500_000)  # the first host beats on with its old nonce
        self.assertEqual(r.state, "moving", "its queued STOP was dropped, FX-C14")
        self.assertEqual([1 for _t, n, f, _s in r.sb.received()[since:] if n == "ACK" and f["cmd_id"] == queued], [])
        self.assertTrue([f for f in r.h.named("ERROR") if NAME_OF_CODE[f["code"]] == "session"])
        r.run_until(last + 1_000_000 + 2 * TICK)
        lost = r.events("link_lost")
        self.assertEqual(len(lost), 1, "no heartbeat of the open session: the arm stops 1.0 s after the last one")
        self.assertLessEqual(lost[0]["board_us"], last + 1_000_000 + 2 * TICK)

    def test_a_motion_needs_a_heartbeat_of_its_own_session(self):
        points = [{"t_us": 0, "tick": list(HOME)}, {"t_us": 500_000, "tick": end_of(0, 100)}]
        for burst in (False, True):
            with self.subTest(one_burst=burst):  # the old session's last heartbeat taken before the HELLO, or with it
                r = self.energised(fs.v1_arm(present=HOME))
                r.run_us(200_000)
                r.heartbeat(None)
                if burst:
                    r.h.heartbeat()
                r.h.hello(nonce=0x5555)
                since = len(r.sb.received())
                cid = r.send("TRAJ", flags=0, purpose=0, start_at_us=0, points=points)
                r.cycles(2)
                self.assertEqual(NAME_OF_CODE[r.ack(cid, since)["result"]], "link_stale")
                r.h.heartbeat()
                self.assertEqual(r.traj(tick_path(HOME, end_of(0, 100), 500_000)), "ok")

    def test_an_answer_that_waited_for_room_never_reaches_the_next_session(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.sb.link_full = True
        old = r.send("CONFIG", key=2, reserved=0, value=1000)  # applied and answered, the answer waits on the board
        r.cycles(2)
        since = len(r.sb.received())
        r.h.hello(nonce=0x3333)  # a new session; its HELLO_ACK finds no room either, so the host asks again
        r.sb.link_full = False
        r.cycles(2)
        self.assertIsNotNone(r.h.hello(nonce=0x3334))
        r.cycles(2)
        self.assertEqual([n for _t, n, f, _s in r.sb.received()[since:] if n == "ACK" and f["cmd_id"] == old], [],
                         "the new session counts its ids from the start: an old ACK would answer another command")


    def test_an_old_sessions_answer_never_answers_the_new_sessions_command(self):
        """Both hosts count their commands from the start: the first one's command 7 is dropped while the second one's
        command 7 is under way, and the second one, whose answer got lost, asks for it again."""
        r = self.energised(fs.v1_arm(present=HOME))
        r.heartbeat(None)
        r.h.send("CONFIG", dict(cmd_id=7, key=2, reserved=0, value=1000))
        r.h.hello(nonce=0x6666)
        since = len(r.sb.received())
        path = dict(cmd_id=7, flags=0, purpose=0, start_at_us=0, points=[{"t_us": 0, "tick": list(HOME)}])
        r.h.send("TRAJ", path)
        r.cycles(2)
        r.h.send("TRAJ", path)
        r.cycles(1)
        self.assertEqual([NAME_OF_CODE[f["result"]] for _t, n, f, _s in r.sb.received()[since:] if n == "ACK"],
                         ["link_stale"] * 2)

    def test_a_refused_hello_ends_what_the_session_before_had_under_way(self):
        r = self.energised(fs.v1_arm(present=HOME))
        mark = r.mark()
        r.send("TRAJ", flags=0, purpose=0, start_at_us=0,
               points=[{"t_us": 0, "tick": list(HOME)}, {"t_us": 500_000, "tick": end_of(0, 200)}])
        self.assertEqual(r.h.hello(proto=99, nonce=0x7777)["proto_accepted"], 0)
        r.cycles(20)
        self.assertEqual((r.state, r.goal_writes(mark)), ("hold", []))


class TheWire(KernelCase):
    def test_a_frame_of_the_link_tasks_own_that_found_no_room_leaves_a_gap_too(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.run_us(100_000)
        self.assertEqual(gaps(wire(r)), 0)
        r.sb.link_full = True
        for _ in range(3):
            r.sb.link_rx(frame.encode_frame(pack("PROBE", {}, 1)))   # answered at once, by the link task itself
        r.sb.link_full = False
        r.run_us(100_000)
        self.assertEqual(gaps(wire(r)), 3)

    def test_every_goal_a_state_reports_went_to_the_servos_in_its_cycle(self):
        """STATE says what was written: a cycle whose write is left out would show nowhere, the servos only lag a little."""
        r = self.energised(fs.v1_arm(present=HOME))
        since, mark = len(r.sb.received()), r.mark()
        self.assertEqual(r.do("TRAJ", flags=0, purpose=0, start_at_us=0,
                              points=[{"t_us": 0, "tick": list(HOME)}, {"t_us": 600_000, "tick": end_of(0, 400)}]), "ok")
        r.run_us(300_000)
        r.send("STOP", kind=0, reserved=0)
        r.run_us(200_000)
        going = (S.STATE["moving"], S.STATE["stopping"])
        said = [tuple(f["goal"]) for _t, n, f, _s in r.sb.received()[since:] if n == "STATE" and f["kernel_state"] in going]
        blocks = r.goal_writes(mark)
        wrote = [tuple(g for _t, _sid, g in blocks[k:k + 6]) for k in range(0, len(blocks), 6)]
        self.assertGreater(len(set(said)), 25)
        self.assertEqual(wrote[:len(said)], said)
        self.assertEqual(r.state, "hold")

    def test_what_a_goal_block_carries_and_what_a_state_reads(self):
        """Every servo gets the speed cap with every goal, the clamp holds on the wire and not only in STATE, and a
        reported position is the servo's own: no bench program could tell these from the board's word."""
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        mark = r.mark()
        folded = list(HOME)
        folded[2] = 4095
        self.assertEqual(r.traj(tick_path(HOME, folded, 1_200_000)), "ok")
        r.run_us(2_500_000)
        blocks = [w for w in r.bus.write_log[mark:] if w.addr == 41]
        self.assertGreater(len(blocks), 600)
        for w in blocks:
            self.assertEqual((w.data[0], w.data[3:]),
                             (spec.ACCELERATION_MOVING, bytes(2) + spec.GOAL_SPEED_CAP_STEPS.to_bytes(2, "little")))
        self.assertEqual(r.goal_writes(mark)[-4][1:], (3, 4095 - spec.GOAL_EDGE_MARGIN_TICKS))
        self.assertEqual(r.last_state()["pos"], [r.bus.servo(sid).present() for sid in range(1, 7)])

    def test_state_is_stamped_when_the_servos_have_been_read(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.run_us(200_000)
        reads = [p for p in r.bus.packets if p.instr == fs.SYNC_READ and p.reads_register(56)]
        state = r.last_state()
        asked = max(p.t_us for p in reads if p.t_us <= r.sb.clock.now_us) - (r.sb.clock.now_us - r.now)
        self.assertGreaterEqual(state["board_us"] - asked, 6 * 120, "six replies of 12 bytes at 1 Mbaud lie in between")
        self.assertLess(state["board_us"] - asked, 3_000)


class ModeAndFlash(KernelCase):
    def test_entering_a_mode_moves_nothing_a_joint_near_the_edge_included(self):
        """A joint held at 4000 stands beyond the clamp of the goals (3967) and inside the servo's window: a mode writes
        the held goal, not the clamped one, until its first row."""
        for mode in (1, 2):
            with self.subTest(mode=mode):
                r = self.energised(fs.v1_arm(present=(2048, 2465, 4000, 2048, 2048, 2635), gravity=False))
                mark = r.mark()
                self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                r.cycles(5)
                elbow = {goal for _t, sid, goal in r.goal_writes(mark) if sid == 3}
                self.assertEqual(elbow, {4000})

    def test_the_frame_right_after_the_ack_of_its_mode_is_taken(self):
        r = self.energised(fs.v1_arm(present=HOME))
        for mode in (1, 2):
            self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
            r.setpoint(end_of(0, 5 * mode))  # before the next bus tick
            r.cycles(1)
            self.assertEqual(r.view()["goal"][0], HOME[0] + 5 * mode)
            self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
            r.setpoint(end_of(0, 50))        # and one right after the ACK of MODE HOLD is not
            r.cycles(1)
            self.assertEqual(r.view()["goal"][0], HOME[0] + 5 * mode)
        self.assertEqual([e["data"][:2] for e in r.events("setpoint_refused")], [[5, 1]], "told at once")
        r.run_us(3_000_000)
        self.assertEqual([e["data"][:2] for e in r.events("setpoint_refused")], [[5, 1], [5, 1]],
                         "the second one a second later, and nothing more after it")

    def test_the_same_mode_again_says_that_the_frame_before_it_has_arrived(self):
        """The arm link's start of a teleoperation rests on it (``link.py::op_teleop_on``): ``ok``, the frame is carried out in that very
        cycle, and nothing else changes: the mode is not entered anew, and its stream clock goes on."""
        for mode in (1, 2):
            with self.subTest(mode=mode):
                r = self.energised(fs.v1_arm(present=HOME))
                self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                r.setpoint(end_of(0, 7))
                self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                self.assertEqual(r.view()["goal"][0], HOME[0] + 7)
                for _ in range(3):
                    self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                    r.cycles(2)
                self.assertEqual(r.view()["goal"][0], HOME[0] + 7, "the frame stays the newest")
                r.setpoint(end_of(0, 9))
                r.cycles(2)
                self.assertEqual((r.view()["goal"][0], r.events("setpoint_refused")), (HOME[0] + 9, []))
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.do("MODE", mode=1, reserved=0), "ok")
        r.setpoint(end_of(0, 7))
        for _ in range(11):
            r.run_us(100_000)
            r.do("MODE", mode=1, reserved=0)
        self.assertEqual((r.state, r.latch), ("hold", LATCH["teleop_lost"]), "a MODE is no setpoint: the arm that hears none stops")

    def test_a_frame_that_arrives_during_the_cycles_own_reads_is_this_cycles_goal(self):
        r = self.energised(fs.v1_arm(present=HOME), trace=False)  # a frame inside a tick is nothing a trace can hold
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        r.cycles(3)
        send, arrived = r.bus.send, []

        def with_a_frame(data, drop_stale=True):
            if not arrived:
                arrived.append(r.now)
                r.setpoint(end_of(0, 7))
            return send(data, drop_stale)

        r.bus.send = with_a_frame
        mark = r.mark()
        r.cycles(1)
        self.assertTrue(arrived)
        self.assertEqual([g for _t, sid, g in r.goal_writes(mark) if sid == 1], [HOME[0] + 7])

    def test_flash_waits_for_a_command_that_is_still_under_way(self):
        r = self.energised(fs.v1_arm(present=HOME), flash_erase_ms=400)
        r.send("TRAJ", flags=0, purpose=0, start_at_us=0,
               points=[{"t_us": 0, "tick": list(HOME)}, {"t_us": 500_000, "tick": end_of(0, 200)}])
        self.assertEqual(r.state, "hold", "the path is not applied yet")
        self.assertFalse(r.sb.flash_write(1), "yet the state it will bring counts")
        r.run_us(1_500_000)
        self.assertEqual([s for _t, s, _n in r.sb.flash_log], [S.STATE["hold"]])
        self.assertGreater(r.sb.flash_log[0][0], r.events("traj_done")[0]["board_us"])


class TheKey(KernelCase):
    def test_a_bouncing_contact_is_one_press_and_no_release(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.sb.io0_low = True
        r.cycles(5)
        for highs in (1, 2):                                # three high readings are a release, one or two are none
            r.sb.io0_low = False
            r.cycles(highs)
            r.sb.io0_low = True
            r.cycles(4)
            self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["stop_key"]), "stop_key_held")
        self.assertEqual(len(r.events("stop_key")), 1)
        r.sb.io0_low = False
        r.cycles(4)
        self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["stop_key"]), "ok")


class TheRing(KernelCase):
    def test_a_download_in_a_motion_costs_no_cycle_and_no_state(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.run_us(10_500_000)
        self.assertEqual(r.traj(tick_path(HOME, end_of(0, 600), 2_000_000)), "ok")
        since = len(r.sb.received())
        cid = r.send("DIAG_STATE_RING", from_index=0, count=1000)
        r.run_us(1_000_000)
        got = r.sb.received()[since:]
        items = [f for _t, n, f, _s in got if n == "DIAG_STATE_RING_ITEM"]
        self.assertGreater(len(items), 950, "the ring moves on while it is read: its oldest are lost, never torn")
        times = [i["board_us"] for i in items]
        self.assertTrue(all(9_000 < b - a < 11_500 for a, b in zip(times, times[1:]) if b - a < 100_000))
        self.assertEqual(sorted(times), times)
        states = [f["cycle"] for _t, n, f, _s in got if n == "STATE"]
        self.assertEqual(states, list(range(states[0], states[0] + len(states))), "every STATE in between")
        self.assertEqual(r.ack(cid, since)["detail"], len(items), "the ACK counts them")
        self.assertLess(max(h["max_cycle_us"] for h in r.h.named("HEALTH")), 10_000)
        chunk = r.send("DIAG_STATE_RING", from_index=times and items[-1]["index"], count=50)
        before = r.now
        while r.ack(chunk, since) is None and r.now < before + 200_000:
            r.cycles(1)
        self.assertLessEqual(r.now - before, 50_000, "the arm link's 50 come well inside its 100 ms")

    def test_a_download_ends_with_its_session(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.run_us(5_000_000)
        r.send("DIAG_STATE_RING", from_index=0, count=1000)
        r.cycles(3)
        since = len(r.sb.received())
        r.h.hello(nonce=0x4444)
        r.cycles(5)
        self.assertEqual([n for _t, n, _f, _s in r.sb.received()[since:] if n in ("DIAG_STATE_RING_ITEM", "ACK")], [])
        self.assertEqual(r.do("DIAG_STATE_RING", from_index=0, count=5), "ok")


class TheBusTimingRun(KernelCase):
    """DIAG_BUS_TIMING in the bench image: the bus is the kernel's unless the arm is limp and nothing waits."""

    def timing(self, r, **kw):
        return r.do("DIAG_BUS_TIMING", shape=1, reserved=0, cycles=20, period_us=10_000, **kw)

    def test_only_a_limp_arm_lends_its_bus(self):
        r = self.rig(fs.v1_arm(present=HOME), variant=S.BENCH)
        r.cycles(2)
        r.session()
        self.assertEqual(self.timing(r), "ok")
        self.assertEqual(self.timing(r), "busy", "one at a time")
        r.run_us(400_000)
        self.assertEqual(r.h.last("DIAG_RESULT")["n"], 20)
        r.send("ENERGISE")
        self.assertEqual(self.timing(r), "bad_mode", "an ENERGISE waits: the arm is about to be torqued")
        r.cycles(2)
        self.assertEqual((r.state, self.timing(r)), ("hold", "bad_mode"))

    def test_prod_answers_not_in_variant(self):
        r = self.rig(fs.v1_arm(present=HOME))
        r.cycles(2)
        r.session()
        self.assertEqual(self.timing(r), "not_in_variant")


class TheMonitorsClock(KernelCase):
    """The clock is read before and after the counters (found by two_tasks.c: a sampler held up between them
    read a running bus as hung)."""

    def verdicts(self, samples):
        lib = S.load_library()
        monitor = lib.bp_sb_monitor_new()
        self.addCleanup(lib.bp_sb_monitor_free, monitor)
        return [lib.bp_sb_monitor_sample(monitor, progress, 0, before, after, S.STATE["hold"])
                for progress, before, after in samples]

    def test_a_sampler_held_up_never_takes_the_wait_for_a_quiet_bus(self):
        self.assertEqual(self.verdicts([(7, 0, 300_000), (7, 300_000, 300_010)]), [0, 0], "held up after its first look")
        self.assertEqual(self.verdicts([(7, 0, 10), (7, 50_000, 400_000)]), [0, 0], "held up after its second look")

    def test_a_flash_write_is_no_hang_and_the_same_silence_without_one_is(self):
        """The look right after a 400 ms erase, before the bus task has run again: both cores stood still."""
        for erased in (True, False):
            with self.subTest(erased=erased):
                r = self.energised(fs.v1_arm(present=HOME), trace=False)
                sb, lib = r.sb, r.sb.lib
                monitor = lib.bp_sb_monitor_new()
                self.addCleanup(lib.bp_sb_monitor_free, monitor)
                self.assertEqual(lib.bp_sb_monitor(sb._sb, monitor), 0)
                if erased:
                    lib.bp_sb_flash_begin(sb._sb)
                sb.clock.advance(400_000)
                if erased:
                    lib.bp_sb_flash_end(sb._sb)
                self.assertEqual(lib.bp_sb_monitor(sb._sb, monitor), 0 if erased else 1)

    def test_200_ms_between_two_looks_are_a_hang(self):
        self.assertEqual(self.verdicts([(7, 0, 10), (7, 200_009, 200_020), (7, 200_010, 200_020)]), [0, 0, 1])


if __name__ == "__main__":
    unittest.main()
