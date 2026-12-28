# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware kernel's fences from the round-1 firmware review (spec B, B08; review findings FW-1,
FW-2 (owner decision D1: R5 reworded), FW-3, FW-4, FW-5, FW-6 and FW-9), on the soft board against the
simulated V1, on the injected clock.

FW-9's thirteen mutants (K01, K02, M02, M05, M08, M09, M24, M29, M36, M47, K04, B03, B04) each changed a
rule no test looked at; every class below names the mutant it kills. The re-check added the eviction
order of the duplicate memory (FW-R2, mutant N02), the next silence after a heartbeat (FW-R3, M09 as
re-expressed), the session boundary of a queued command (FW-R4, M06c) and the decided once-a-second
retry of a refused idle torque-off (Q1). Each rig's trace replays in the sanitised runner when its test
ends (KernelCase).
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
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, NAME_OF_CODE  # noqa: E402
from test_native_kernel_scenarios import ALL, LATCH, TICK, KernelCase, first_state_with, tick_path  # noqa: E402

IDLE = spec.T_IDLE_TORQUE_OFF_US
SAMPLE = S.MONITOR_SAMPLE_US  # the link task samples every 50 ms and restarts after 200 ms without progress


def acks_since(r, since, cid):
    return [NAME_OF_CODE.get(f["result"], f["result"]) for _t, n, f, _s in r.sb.received()[since:]
            if n == "ACK" and f["cmd_id"] == cid]


# ── FW-1: the duplicate memory never evicts a queued command ────────────────
class CommandMemory(KernelCase):
    def test_a_resend_after_a_burst_is_answered_never_reapplied(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[0] += 300
        points = [{"t_us": 0, "tick": list(HOME)}, {"t_us": 3_000_000, "tick": end}]
        # one burst in one tick: a TRAJ (a JUMP) and 16 CONFIG no-ops — more than the 16-deep queue
        since = len(r.sb.received())
        r.send("TRAJ", cmd_id=1001, flags=0, purpose=0, start_at_us=0, points=points)
        for i in range(16):
            r.send("CONFIG", cmd_id=2000 + i, key=2, reserved=0, value=1000)
        r.cycles(2)
        self.assertEqual(acks_since(r, since, 1001), ["ok"])
        self.assertEqual(acks_since(r, since, 2015), ["busy"], "the 17th waits for no slot: busy")
        r.run_us(1_500_000)
        before = r.last_state()["goal"][0]
        self.assertGreater(before, HOME[0] + 100, "the JUMP is half way")
        # the host lost 1001's ACK and re-sends the same cmd_id (appendix §3.4)
        since = len(r.sb.received())
        r.send("TRAJ", cmd_id=1001, flags=0, purpose=0, start_at_us=0, points=points)
        r.cycles(3)
        self.assertEqual(acks_since(r, since, 1001), ["ok"], "answered with its stored result")
        after = r.last_state()["goal"][0]
        self.assertGreaterEqual(after, before, "never re-applied: the arm is not sent back to the start")
        # a busy refusal took no slot: the same cmd_id sent again is a new command and is applied
        since = len(r.sb.received())
        r.send("CONFIG", cmd_id=2015, key=2, reserved=0, value=1000)
        r.cycles(2)
        self.assertEqual(acks_since(r, since, 2015), ["ok"])

    def test_the_oldest_answered_id_is_forgotten_first(self):
        """FW-R2: past 32 ids the oldest answered one makes room, never a recent one the client may
        still re-send (the reviewer's mutant evicting the newest re-applied a JUMP)."""
        r = self.energised(fs.v1_arm(present=HOME))
        r.do("CLEAR_LATCH", mask=0x7FF)
        for i in range(40):  # an ordinary lesson: 40 answered commands, more than the 32 slots
            r.send("CONFIG", cmd_id=100 + i, key=2, reserved=0, value=1000)
            r.cycles(1)
        end = list(HOME)
        end[0] += 300
        points = [{"t_us": 0, "tick": list(HOME)}, {"t_us": 3_000_000, "tick": end}]
        since = len(r.sb.received())
        r.send("TRAJ", cmd_id=500, flags=0, purpose=0, start_at_us=0, points=points)
        r.cycles(1)
        self.assertEqual(acks_since(r, since, 500), ["ok"])  # the host lost this ACK
        r.send("CONFIG", cmd_id=501, key=2, reserved=0, value=1000)  # the next command, inside the window
        r.cycles(1)
        r.run_us(1_500_000)
        before = r.last_state()["goal"][0]
        self.assertGreater(before, HOME[0] + 100, "the JUMP is half way")
        since = len(r.sb.received())
        r.send("TRAJ", cmd_id=500, flags=0, purpose=0, start_at_us=0, points=points)  # the client's re-send
        r.cycles(3)
        self.assertEqual(acks_since(r, since, 500), ["ok"], "answered from the memory")
        self.assertGreaterEqual(r.last_state()["goal"][0], before, "never re-applied: no jump back to the start")
        # the oldest ids are the ones forgotten: 100 is a new command again
        since = len(r.sb.received())
        r.send("CONFIG", cmd_id=100, key=2, reserved=0, value=1000)
        r.cycles(2)
        self.assertEqual(acks_since(r, since, 100), ["ok"])

    def test_the_memory_outlasts_a_full_queue(self):
        with open(os.path.join(_REPO, "native", "firmware", "core", "kernel.h"), encoding="utf-8") as fh:
            text = fh.read()
        queue = int(text.split("#define BP_KCMD_QUEUE ")[1].split()[0])
        memory = int(text.split("#define BP_KCMD_MEMORY ")[1].split()[0])
        self.assertGreaterEqual(memory, 32)
        self.assertGreater(memory, queue, "every queued command keeps its slot, with room for answered ones")


# ── FW-3: the boot probe's transactions feed the progress counter ──────────
class ProgressCounter(KernelCase):
    def longest_stall(self, setup):
        """The longest board time over which the core's progress counter did not move, sampled at every
        bus transaction and between ticks, for 3 s of a faulty bus."""
        bus = fs.v1_arm(present=HOME)
        setup(bus)
        holder = {}
        samples = []
        send = bus.send

        def counting_send(data, drop_stale=True):
            sb = holder.get("sb")
            if sb is not None:
                samples.append((sb.now_us, sb.view()["bus_progress"]))
            return send(data, drop_stale)

        bus.send = counting_send
        r = self.rig(bus, monitor=True)
        holder["sb"] = r.sb
        end = r.now + 3_000_000
        while r.now < end:
            r.cycles(1)
            samples.append((r.now, r.view()["bus_progress"]))
        longest, since, value = 0, samples[0][0], samples[0][1]
        for t, v in samples:
            if v != value:
                since, value = t, v
            longest = max(longest, t - since)
        return r, longest

    def test_twelve_volts_off(self):
        r, longest = self.longest_stall(lambda b: [b.set_silent(i, True) for i in range(1, 7)])
        self.assertEqual(r.state, "bus_silent")
        self.assertLess(longest, SAMPLE, "a re-probe of a silent bus moves the counter at every ping")
        self.assertEqual(r.sb.monitor_restarts, [])

    def test_a_faulty_probe(self):
        r, longest = self.longest_stall(lambda b: [b.drop_replies(i, count=10 ** 6, addr=8) for i in range(1, 7)])
        self.assertEqual(r.state, "provision_fault")
        self.assertLess(longest, SAMPLE, "every read of a failing probe is progress")
        self.assertEqual(r.sb.monitor_restarts, [])

    def test_one_counter_in_the_core(self):
        core = os.path.join(_REPO, "native", "firmware", "core")
        with open(os.path.join(core, "kernel.c"), encoding="utf-8") as fh:
            self.assertFalse("bus_progress++" in fh.read(), "the kernel keeps no partial copy")
        with open(os.path.join(core, "busio.c"), encoding="utf-8") as fh:
            self.assertTrue("bp_bus_count(hal)" in fh.read(), "busio counts every transaction")
        for name in sorted(os.listdir(core)):
            if name.endswith(".c") and name != "busio.c":
                with open(os.path.join(core, name), encoding="utf-8") as fh:
                    self.assertFalse("->bus_send(" in fh.read(), f"{name} sends past bp_bus_send (uncounted)")


# ── FW-4: register 7 is not read while its check is compiled out ───────────
class BootReads(KernelCase):
    def test_register_7_is_not_read_at_boot(self):
        bus = fs.v1_arm(present=HOME)
        bus.drop_replies(3, count=10 ** 6, addr=7)  # register 7 unreadable on servo 3 (B9's open question)
        r = self.rig(bus)
        r.cycles(2)
        ack = r.h.hello()
        self.assertEqual(ack["kernel_state"], S.STATE["limp"], "an unread register refuses nothing")
        self.assertEqual(ack["probe_code"], S.CODES["ok"])
        reads = [p for p in bus.packets if p.instr == fs.READ and p.params[:1] == bytes([7])]
        self.assertEqual(reads, [], "no READ of register 7 at boot")
        self.assertEqual(r.do("ENERGISE"), "ok")

    def test_a_failed_read_names_its_own_register(self):
        bus = fs.v1_arm(present=HOME)
        bus.drop_replies(3, count=10 ** 6, addr=8)
        r = self.rig(bus)
        r.cycles(2)
        ack = r.h.hello()
        self.assertEqual(ack["probe_code"], S.CODES["read_failed"])
        servo = ack["servos"][2]
        self.assertEqual((servo["fp_code"], servo["fp_register"]), (S.CODES["read_failed"], 8))
        bus2 = fs.v1_arm(present=HOME)
        bus2.drop_replies(3, count=10 ** 6, addr=7)
        r2 = self.rig(bus2, defines=("BP_TEST_CHECK_RETURN_DELAY",))
        r2.cycles(2)
        ack = r2.h.hello()
        servo = ack["servos"][2]
        self.assertEqual((servo["fp_code"], servo["fp_register"]), (S.CODES["read_failed"], 7),
                         "with the check compiled in, a failed read of 7 is reported against 7")


# ── FW-5: cmd_id 0 is refused ───────────────────────────────────────────────
class CommandIdZero(KernelCase):
    def test_no_command_with_id_0_is_acked_or_run(self):
        r = self.rig(fs.v1_arm(present=HOME))
        r.cycles(2)
        r.session()
        since = len(r.sb.received())
        r.sb.link_rx(_frame("ENERGISE", 0, r.view()["stops"]))
        r.cycles(2)
        received = r.sb.received()[since:]
        self.assertEqual([f for _t, n, f, _s in received if n == "ACK"], [], "never ACKed")
        errors = [f for _t, n, f, _s in received if n == "ERROR"]
        self.assertEqual([(e["code"], e["related_cmd_id"]) for e in errors], [(S.CODES["bad_length"], 0)])
        self.assertEqual(r.state, "limp", "never run")
        self.assertEqual(r.do("ENERGISE"), "ok", "a real cmd_id works")

    def test_the_codecs_refuse_it(self):
        from edubotics_boardproto import _generated as G  # noqa: PLC0415
        with self.assertRaises(G.EncodeError):
            G.encode("TRAJ", {"cmd_id": 0, "stops": 1, "flags": 0, "purpose": 0, "start_at_us": 0,
                              "points": [{"t_us": 0, "tick": list(HOME)}]})
        self.assertEqual(G.encode("ACK", {"cmd_id": 0, "result": 0, "detail": 0})[0], G.MESSAGE_BY_NAME["ACK"]["id"],
                         "an ACK or EVENT about no command still carries 0")


def _frame(name, cmd_id, stops, seq=0x7000):
    """A command frame the Python codec refuses to build (cmd_id 0): its payload written by hand."""
    import struct  # noqa: PLC0415
    from edubotics_boardproto import _generated as G  # noqa: PLC0415
    from edubotics_boardproto import Packet, frame  # noqa: PLC0415
    message = G.MESSAGE_BY_NAME[name]
    assert [f["name"] for f in message["fields"]] == ["cmd_id", "stops"]
    return frame.encode_frame(Packet(message["id"], struct.pack("<II", cmd_id, stops), seq))


# ── FW-6: a measured hold never writes a silent servo's stale reading ──────
class HoldMeasuredMissing(KernelCase):
    def test_a_silent_servo_keeps_its_commanded_goal(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[3] += 150                     # so slow that its silence does not end the motion (SILENT_GOAL_TICKS)
        self.assertEqual(r.traj(tick_path(HOME, end, 1_000_000)), "ok")
        r.run_us(300_000)
        r.bus.set_silent(4, True)
        r.run_us(500_000)
        st = r.last_state()
        self.assertTrue(st["missed_mask"] & 0x08)
        stale, commanded = st["pos"][3], st["goal"][3]
        mark = r.mark()
        self.assertEqual(r.do("STOP", kind=2, reserved=0), "ok")
        to_four = [g for _t, sid, g in r.goal_writes(mark) if sid == 4]
        self.assertTrue(to_four)
        self.assertNotIn(stale, to_four, "not the stale reading")
        self.assertEqual(to_four[0], commanded, "the commanded goal (HOLD_COMMANDED for that joint)")
        r.bus.set_silent(4, False)
        r.cycles(2)


# ── FW-2: the idle torque-off counts from the later of the last heartbeat and the last ENERGISE ──
class IdleFromTheLaterOfHeartbeatAndEnergise(KernelCase):
    """Owner decision D1 (R5 reworded): the idle torque-off fires 300 s after the LATER of the last
    HEARTBEAT and the last successful ENERGISE; there is no once-per-silence flag."""

    def test_an_energise_after_the_torque_off_without_heartbeats_is_torqued_off_again(self):
        r = self.energised(fs.v1_arm(present=HOME))
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last + IDLE + 3 * TICK)
        self.assertEqual(r.state, "limp")
        r.run_us(60_000_000)
        self.assertEqual(r.do("ENERGISE"), "ok", "an ENERGISE needs no heartbeat")
        energised = r.now
        mark = r.mark()
        r.run_until(energised + IDLE - 2 * TICK)
        self.assertEqual(r.torque_writes(mark), [], "300 s from that ENERGISE, not before")
        r.run_until(energised + IDLE + 3 * TICK)
        writes = r.torque_writes(mark)
        self.assertEqual(sorted(sid for _t, sid, v in writes if v == 0), [1, 2, 3, 4, 5, 6])
        self.assertLessEqual(abs(writes[0][0] - (energised + IDLE)), 2 * TICK + 3_000)
        self.assertEqual(r.state, "limp")
        self.assertEqual(r.view()["torque_mask"], 0)
        self.assertEqual(len(r.events("idle_torque_off")), 2)

    def test_an_energise_before_the_first_heartbeat_of_a_limp_silence_is_kept(self):
        r = self.rig(fs.v1_arm(present=HOME))
        r.cycles(2)
        r.h.hello()  # a session, no heartbeat: the silence began at boot, with the arm limp
        r.run_until(S.BOOT_US + IDLE + 60_000_000)
        self.assertEqual(r.state, "limp")
        self.assertEqual(r.events("idle_torque_off"), [], "nothing torqued: nothing fired")
        self.assertEqual(r.do("ENERGISE"), "ok")
        energised = r.now
        mark = r.mark()
        r.cycles(5)
        self.assertEqual(r.torque_writes(mark), [], "not dropped 10 ms later")
        self.assertEqual(r.state, "hold")
        self.assertEqual(r.view()["torque_mask"], ALL)
        r.run_until(energised + IDLE + 3 * TICK)
        self.assertEqual(r.state, "limp", "300 s after that ENERGISE")
        self.assertEqual(len(r.events("idle_torque_off")), 1)

    def test_a_servo_energised_behind_the_boards_back_after_the_torque_off_is_switched_off(self):
        bus = fs.v1_arm(present=HOME)
        r = self.energised(bus)
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last + IDLE + 3 * TICK)
        self.assertEqual(r.state, "limp")
        bus.servo(3).poke(fs.REG_TORQUE_ENABLE, 1)  # past 300 s since the reference: R5 holds at once
        mark = r.mark()
        r.cycles(10)  # the health round reads servo 3's Torque_Enable within six cycles
        self.assertIn((3, 0), [(sid, v) for _t, sid, v in r.torque_writes(mark)])
        self.assertEqual(bus.torque(3), 0)
        self.assertEqual(len(r.events("idle_torque_off")), 2)


# ── FW-R4: a command never crosses a session (FX-C14) ──────────────────────
class SessionBoundary(KernelCase):
    """FW-R4 (the reviewer's mutant M06c): a command still queued when a new HELLO arrives belongs to the
    old session and is dropped, never applied in the new one."""

    def test_a_queued_energise_never_crosses_into_the_next_session(self):
        bus = fs.v1_arm(present=HOME)
        r = self.rig(bus)
        r.cycles(2)
        r.session(nonce=111)
        r.cycles(3)
        self.assertEqual(r.state, "limp")
        since = len(r.sb.received())
        mark = r.mark()
        cid = r.send("ENERGISE")  # session A's command, queued for the next bus cycle
        r.h.hello(nonce=222)       # session B's HELLO arrives before that cycle
        r.heartbeat(None)
        r.cycles(4)
        self.assertEqual(acks_since(r, since, cid), [], "neither applied nor answered in session B")
        self.assertEqual(r.torque_writes(mark), [])
        self.assertEqual([bus.torque(sid) for sid in range(1, 7)], [0] * 6)
        self.assertEqual(r.state, "limp")


# ── Q1 (R5 under D1): a refused idle torque-off is asked again once per second ──
RETRY = spec.T_IDLE_RETRY_US


class LostTorqueReads(fs.Rule):
    """Servo ``sid``'s replies to reads of register 40 are lost with probability ``p`` (seeded)."""

    def __init__(self, sid, p, seed=5):
        self.sid, self.p, self.rng = sid, p, random.Random(seed)

    def on_reply(self, sim, servo, pkt):
        if servo.id == self.sid and pkt.reads_register(40) and self.rng.random() < self.p:
            return "drop"
        return None


class LostReadBack(fs.Rule):
    """Servo ``sid``'s replies to the board's next ``count`` SYNC_READs of register 40 (the idle torque-off's read-backs; the
    health round reads with READ) are lost."""

    def __init__(self, sid, count):
        self.sid, self.left = sid, count

    def on_reply(self, sim, servo, pkt):
        if servo.id == self.sid and pkt.instr == fs.SYNC_READ and pkt.reads_register(40) and self.left:
            self.left -= 1
            return "drop"
        return None


def firing_time(r, mark):
    """The board time of the idle torque-off's first write (all six servos)."""
    return min(t for t, _sid, v in r.torque_writes(mark) if v == 0)


class IdleRetryOncePerSecond(KernelCase):
    """The decided rule for a servo that still reads Torque_Enable 1 after the idle torque-off and its one
    repeat (§5.3): only that servo is asked again once per T_IDLE_RETRY_US while the R5 reference stands;
    the latch and EVENT idle_torque_off once, torque_off_failed only when the set of refusing servos
    changes (and is not empty); a HEARTBEAT or a successful ENERGISE ends the retries."""

    def test_a_transient_refusal_drops_within_a_second(self):
        bus = fs.v1_arm(present=HOME)
        r = self.energised(bus)
        bus.ignore_writes(3, 40, count=2)  # the torque-off write and its one repeat are lost
        last = r.next_hb - r.period
        r.heartbeat(None)
        mark = r.mark()
        r.run_until(last + IDLE + 3 * TICK)
        fired = firing_time(r, mark)
        self.assertEqual(bus.torque(3), 1, "both writes lost: still energised after the firing")
        r.run_until(fired + RETRY + 2 * TICK)
        self.assertEqual(bus.torque(3), 0, "asked again within a second: dropped")
        self.assertFalse(r.view()["torque_read_mask"] & 0x04)
        r.run_us(30_000_000)  # thirty more seconds: nothing more to do
        self.assertEqual([v for _t, sid, v in r.torque_writes(mark) if sid == 3], [0, 0, 0])
        self.assertEqual(len(r.events("idle_torque_off")), 1)
        self.assertEqual(len(r.events("torque_off_failed")), 1, "none when the refusing set becomes empty")

    def test_a_servo_that_ignores_the_torque_off_is_not_hammered(self):
        bus = fs.v1_arm(present=HOME)
        r = self.energised(bus)
        bus.ignore_writes(2, 40, count=10 ** 6)  # its 12 V stays on whatever we write
        last = r.next_hb - r.period
        r.heartbeat(None)
        mark = r.mark()
        r.run_until(last + IDLE + 3 * TICK)
        fired = firing_time(r, mark)
        r.run_until(fired + 60 * RETRY + 2 * TICK)
        writes = r.torque_writes(mark)
        to_two = [t for t, sid, _v in writes if sid == 2]
        for second in range(60):  # the write and its repeat at most once per second, never per cycle
            lo = fired + second * RETRY + RETRY // 2
            self.assertLessEqual(len([t for t in to_two if lo <= t < lo + RETRY]), 2, f"second {second}")
        self.assertGreaterEqual(len(to_two), 2 + 2 * 58, "asked again every second while nobody is there")
        self.assertLessEqual(len(to_two), 2 + 2 * 60)
        after = sorted({sid for t, sid, _v in writes if t > fired + TICK})
        self.assertEqual(after, [2], "only the refusing servo is asked again")
        self.assertEqual(len(r.events("idle_torque_off")), 1, "the event and the latch once")
        self.assertEqual(len(r.events("torque_off_failed")), 1, "the set never changed: one event")
        self.assertEqual(bus.torque(2), 1)

    def test_a_heartbeat_ends_the_retries(self):
        bus = fs.v1_arm(present=HOME)
        r = self.energised(bus)
        bus.ignore_writes(2, 40, count=10 ** 6)
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last + IDLE + 3 * RETRY)
        r.heartbeat(50_000)  # a host is back: it learns from the latch and the read mask
        mark = r.mark()
        r.run_us(10 * RETRY)
        self.assertEqual(r.torque_writes(mark), [])
        self.assertTrue(r.latch & LATCH["idle_torque_off"])
        self.assertTrue(r.view()["torque_read_mask"] & 0x02)

    def test_a_lost_read_back_is_not_a_drop(self):
        """FW-R5: servo 3 refuses every torque-off and many of its register-40 replies are lost. An unanswered
        read is unknown, not off: servo 3 stays in the refusing set and in the read mask until a read shows 0,
        so over the minute only servo 3 is written, at the retry's pace, with no second firing and no repeated
        torque_off_failed."""
        for p in (0.3, 0.9):
            with self.subTest(lost=p):
                bus = fs.v1_arm(present=HOME)
                r = self.energised(bus)
                bus.ignore_writes(3, 40, count=10 ** 6)
                bus.add_rule(LostTorqueReads(3, p))
                last = r.next_hb - r.period
                r.heartbeat(None)
                mark = r.mark()
                r.run_until(last + IDLE + 3 * TICK)
                fired = firing_time(r, mark)
                r.run_until(fired + 60 * RETRY + 2 * TICK)
                writes = r.torque_writes(mark)
                self.assertEqual(sorted({sid for t, sid, _v in writes if t > fired + TICK}), [3],
                                 "only the refusing servo is written after the firing")
                self.assertLessEqual(len([1 for t, sid, _v in writes if sid == 3]), 2 + 2 * 60)
                self.assertEqual(len(r.events("idle_torque_off")), 1, "no second firing")
                self.assertEqual(len(r.events("torque_off_failed")), 1, "the set never changed")
                self.assertTrue(r.view()["torque_read_mask"] & 0x04)
                self.assertEqual(bus.torque(3), 1)

    def test_an_unanswered_read_back_of_a_servo_that_did_drop_clears_on_the_next_read(self):
        # The write reached servo 3 but its read-back reply was lost. Once: it is asked again in the same cycle, and says so.
        # Twice: unknown until the next read of 0.
        for lost_times, failed in ((1, 0), (2, 1)):
            with self.subTest(lost_times=lost_times):
                bus = fs.v1_arm(present=HOME)
                r = self.energised(bus)
                lost = bus.add_rule(LostReadBack(3, lost_times))
                last = r.next_hb - r.period
                r.heartbeat(None)
                mark = r.mark()
                r.run_until(last + IDLE + 3 * TICK)
                fired = firing_time(r, mark)
                self.assertEqual((lost.left, bus.torque(3)), (0, 0), "the read-back was lost; the write itself arrived")
                r.run_until(fired + 3 * RETRY)
                self.assertFalse(r.view()["torque_read_mask"] & 0x04, "a later read showed 0")
                self.assertEqual(len(r.events("idle_torque_off")), 1)
                self.assertEqual(len(r.events("torque_off_failed")), failed, "unconfirmed at the firing: it may have been on")
                self.assertLessEqual(len([1 for t, sid, _v in r.torque_writes(mark) if sid != 3 and t > fired + TICK]), 0)

    def test_a_set_that_shrinks_but_stays_non_empty_is_reported_again(self):
        """FW-R6: servos 2 and 3 refuse; servo 2 later accepts — one more torque_off_failed, naming servo 3."""
        bus = fs.v1_arm(present=HOME)
        r = self.energised(bus)
        two = bus.ignore_writes(2, 40, count=10 ** 6)
        bus.ignore_writes(3, 40, count=10 ** 6)
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last + IDLE + 3 * RETRY)
        failed = [e["joint_mask"] for e in r.events("torque_off_failed")]
        self.assertEqual(failed, [0b000110])
        bus.rules.remove(two)                      # servo 2 accepts the next write
        r.run_us(3 * RETRY)
        failed = [e["joint_mask"] for e in r.events("torque_off_failed")]
        self.assertEqual(failed, [0b000110, 0b000100], "the set changed and is not empty")
        self.assertEqual((bus.torque(2), bus.torque(3)), (0, 1))
        r.run_us(10 * RETRY)
        self.assertEqual(len(r.events("torque_off_failed")), 2, "and then it does not change again")

    def test_after_a_heartbeat_the_next_silence_tries_the_refusing_servo_again(self):
        """FW-R3: the second silence, after heartbeats only (no ENERGISE), fires in full for the servo
        that refused in the first one: switched off at last heartbeat + 300 s, with its event."""
        bus = fs.v1_arm(present=HOME)
        r = self.energised(bus)
        rule = bus.ignore_writes(2, 40, count=10 ** 6)
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last + IDLE + 3 * RETRY)
        self.assertEqual(bus.torque(2), 1)
        r.heartbeat(50_000)  # heartbeats only, no ENERGISE
        r.run_us(5 * RETRY)
        bus.rules.remove(rule)  # the servo would accept the next write
        last = r.next_hb - r.period
        r.heartbeat(None)
        mark = r.mark()
        r.run_until(last + IDLE + 3 * TICK)
        to_two = [t for t, sid, v in r.torque_writes(mark) if sid == 2 and v == 0]
        self.assertTrue(to_two, "the second silence writes it again")
        self.assertLessEqual(abs(to_two[0] - (last + IDLE)), 2 * TICK + 3_000, "at the reference, not later")
        self.assertEqual(bus.torque(2), 0)
        self.assertEqual(len(r.events("idle_torque_off")), 2, "a full firing of its own")


# ── FW-9: the thirteen mutants ──────────────────────────────────────────────
class RestartHoldSurvivesEnergise(KernelCase):
    """K02: ENERGISE never clears RESTART_HOLD (FX-C3b)."""

    def test_adopt_energise_traj_is_latched(self):
        r = self.rig(fs.v1_arm(present=HOME, torque=True))
        r.cycles(2)
        r.session()
        self.assertTrue(r.latch & LATCH["restart_hold"])
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertTrue(r.latch & LATCH["restart_hold"])
        self.assertEqual(r.traj(tick_path(HOME, HOME, 200_000)), "latched")


class ReProbeHeals(KernelCase):
    """K01: a fault at boot is probed again every second and heals by itself."""

    def test_edge_at_boot_heals_within_a_second(self):
        present = list(HOME)
        present[1] = 4060
        bus = fs.v1_arm(present=present)
        r = self.rig(bus)
        r.cycles(2)
        ack = r.session()
        self.assertEqual((ack["kernel_state"], ack["probe_code"]), (S.STATE["provision_fault"],
                                                                    S.CODES["edge_at_boot"]))
        bus.force_present(2, 3900)  # turned back by hand
        turned = r.now
        r.run_until(turned + spec.PROBE_RETRY_US + 30 * TICK)
        healed = first_state_with(r, 0, lambda s: s["kernel_state"] == S.STATE["limp"])
        self.assertIsNotNone(healed, "LIMP once the next probe passes")
        self.assertLessEqual(healed["board_us"] - turned, spec.PROBE_RETRY_US + 25 * TICK, "within 1 s (+ the probe)")
        self.assertEqual(r.do("ENERGISE"), "ok")


class AbortDropsBelief(KernelCase):
    """M02: a wrong-way abort sets the torque belief off (G15), so the next ENERGISE is a transition."""

    def test_the_next_energise_is_judged_at_the_edge(self):
        from edubotics_devboard import arm_cases  # noqa: PLC0415
        case = arm_cases.by_name("wrongway_joint3_4090_to_5")
        bus = fs.v1_arm(present=HOME, torque=True, gravity=False)
        r = self.rig(bus)
        r.cycles(2)
        r.session()
        bus.place(3, 4090)
        r.cycles(3)
        bus.add_rule(case.load().rules.pop())
        since = len(r.states())
        self.assertEqual(r.do("ENERGISE"), "wrongway")
        self.assertEqual(r.states()[since]["torque_mask"], 0, "belief off in the abort's own cycle")
        self.assertEqual(bus.present(3), 5)
        self.assertEqual(r.do("ENERGISE"), "edge", "the joint left at the edge refuses the transition")


class IdleCountsReadMask(KernelCase):
    """M08: a servo energised behind the board's back counts for the idle torque-off (R5)."""

    def test_an_unexpected_torque_is_switched_off_after_300_s(self):
        bus = fs.v1_arm(present=HOME)
        r = self.rig(bus)
        r.cycles(2)
        self.assertEqual(r.state, "limp")
        bus.servo(3).poke(fs.REG_TORQUE_ENABLE, 1)  # energised by something else
        r.cycles(10)
        self.assertEqual((r.state, r.view()["torque_mask"]), ("mixed_torque", 0x04), "found, and taken over as at a start")
        self.assertEqual(bus.torque(3), 1, "nobody switches it off for that")
        mark = r.mark()
        r.run_until(S.BOOT_US + IDLE + 3 * TICK)
        self.assertIn((3, 0), [(sid, v) for _t, sid, v in r.torque_writes(mark)])
        self.assertEqual(bus.torque(3), 0)
        self.assertTrue(r.latch & LATCH["idle_torque_off"])


class SecondSilence(KernelCase):
    """M09: a HEARTBEAT re-arms the idle torque-off, so a second silence fires again."""

    def test_fire_heartbeat_energise_silence_fires_again(self):
        r = self.energised(fs.v1_arm(present=HOME))
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last + IDLE + 3 * TICK)
        self.assertEqual(r.state, "limp")
        r.heartbeat(50_000)
        self.assertEqual(r.do("ENERGISE"), "ok")
        last = r.next_hb - r.period
        r.heartbeat(None)
        mark = r.mark()
        r.run_until(last + IDLE + 3 * TICK)
        self.assertEqual(sorted(sid for _t, sid, v in r.torque_writes(mark) if v == 0), [1, 2, 3, 4, 5, 6])
        self.assertEqual(r.state, "limp")
        self.assertEqual(len(r.events("idle_torque_off")), 2)


class BusFaultSilencesWrites(KernelCase):
    """M36: under BUS_FAULT no goal block is written, a measured hold included."""

    def test_stop_hold_measured_under_the_latch_writes_nothing(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.bus.set_silent(4, True)
        r.run_us(1_100_000)
        self.assertTrue(r.latch & LATCH["bus_fault"])
        mark = r.mark()
        self.assertEqual(r.do("STOP", kind=2, reserved=0), "ok")
        r.cycles(3)
        self.assertEqual(r.goal_writes(mark), [])
        r.bus.set_silent(4, False)
        r.cycles(2)


class PartialAdoptLatches(KernelCase):
    """M29: RESTART_HOLD for any torqued servo, a partly torqued boot included."""

    def test_a_partly_torqued_boot_latches(self):
        bus = fs.v1_arm(present=HOME)
        for sid in (1, 2, 3):
            bus.servo(sid).poke(fs.REG_TORQUE_ENABLE, 1)
        r = self.rig(bus)
        r.cycles(2)
        ack = r.session()
        self.assertEqual(ack["torque_mask"], 0x07)
        self.assertEqual(r.state, "mixed_torque")
        self.assertTrue(r.latch & LATCH["restart_hold"])


class ReHelloNeedsHeartbeat(KernelCase):
    """M24: a re-HELLO starts a session without a HEARTBEAT, so motion is link_stale (FX-C5)."""

    def test_hello_heartbeat_rehello_traj_is_link_stale(self):
        r = self.energised(fs.v1_arm(present=HOME))
        r.heartbeat(None)
        r.h.hello(nonce=0x5A5A)
        self.assertEqual(r.traj(tick_path(HOME, HOME, 100_000)), "link_stale")


class SessionForgetsIds(KernelCase):
    """M05: command ids belong to their session; a reused id in a new session is a new command."""

    def test_a_reused_id_in_a_new_session_is_applied(self):
        r = self.energised(fs.v1_arm(present=HOME))
        since = len(r.sb.received())
        r.send("CONFIG", cmd_id=5, key=2, reserved=0, value=1000)
        r.cycles(2)
        self.assertEqual(acks_since(r, since, 5), ["ok"])
        r.h.hello(nonce=0x6B6B)
        r.heartbeat(50_000)
        end = list(HOME)
        end[0] += 200
        since = len(r.sb.received())
        r.send("TRAJ", cmd_id=5, flags=0, purpose=0, start_at_us=0,
               points=[{"t_us": 0, "tick": list(HOME)}, {"t_us": 500_000, "tick": end}])
        r.cycles(2)
        self.assertEqual(acks_since(r, since, 5), ["ok"])
        self.assertEqual(r.state, "moving", "applied, not swallowed as a duplicate")


class HoldMeasuredExempt(KernelCase):
    """K04: a measured hold writes the reading itself, outside the command band (no guard creates motion)."""

    def test_a_joint_resting_at_4000_is_held_at_4000(self):
        r = self.energised(fs.v1_arm(present=HOME, gravity=False))
        r.bus.place(2, 4000)
        r.cycles(3)
        self.assertEqual(r.last_state()["pos"][1], 4000)
        mark = r.mark()
        self.assertEqual(r.do("STOP", kind=2, reserved=0), "ok")
        self.assertIn((2, 4000), [(sid, g) for _t, sid, g in r.goal_writes(mark)])


class RefusedHello(KernelCase):
    """B03 and B04: a refused HELLO leaves no session; a HELLO with nonce 0 is refused."""

    def test_a_refused_hello_leaves_no_session(self):
        r = self.rig(fs.v1_arm(present=HOME))
        r.cycles(2)
        r.h.hello()
        since = len(r.sb.received())
        r.h.send("HELLO", {"proto": 1, "host_kind": 9, "session_nonce": 0x77})
        r.cycles(1)
        r.h.send("HEARTBEAT", {"session_nonce": 0x77})
        r.cycles(1)
        received = r.sb.received()[since:]
        acks = [f for _t, n, f, _s in received if n == "HELLO_ACK"]
        self.assertEqual(acks[-1]["refuse_code"], S.CODES["session"])
        errors = [f for _t, n, f, _s in received if n == "ERROR"]
        self.assertEqual([e["code"] for e in errors], [S.CODES["session"]], "the HEARTBEAT finds no session")

    def test_nonce_0_is_refused(self):
        r = self.rig(fs.v1_arm(present=HOME))
        r.cycles(2)
        ack = r.h.hello(nonce=0)
        self.assertEqual(ack["refuse_code"], S.CODES["session"])


class LinkLossWhileStopping(KernelCase):
    """M47: the link watchdog latches LINK_LOST in STOPPING as in MOVING (§5.5)."""

    def test_stop_then_heartbeat_loss_latches(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[1] = HOME[1] + 1500  # 1500 ticks/s: PATH_DECEL takes 0.3 s
        last = r.next_hb - r.period
        self.assertEqual(r.traj(tick_path(HOME, end, 1_000_000)), "ok")
        r.heartbeat(None)
        r.run_until(last + 800_000)
        self.assertEqual(r.do("STOP", kind=0, reserved=0), "ok")
        self.assertEqual(r.state, "stopping")
        r.run_until(last + 1_000_000 + 2 * TICK)
        lost = r.events("link_lost")
        self.assertEqual(len(lost), 1, "LINK_LOST while STOPPING")
        self.assertTrue(r.latch & LATCH["link_lost"])


if __name__ == "__main__":
    unittest.main()
