# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware kernel on the soft board against the simulated V1 (spec B, B08 acceptance 1–15).

Every scenario runs the board core with the kernel (``libbpkernel`` through ctypes) on a
``feetech_sim.SimBus``, on the injected clock: no test waits on the wall clock. Each scenario's board
records a trace, and every test ends by replaying it in the sanitised runner (``trace_replay``), which
must reproduce every output byte for byte with no sanitizer report (acceptance 9).
"""

from __future__ import annotations

import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import stop as ref_stop  # noqa: E402
from edubotics_boardproto.reference import watchdog as ref_watchdog  # noqa: E402
from edubotics_devboard import arm_cases  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, NAME_OF_CODE, Rig  # noqa: E402

TICK = S.TICK_US
LATCH = S.LATCH
ALL = 0x3F


def windows():
    """The EEPROM windows per joint (the arm spec)."""
    return [tuple(w) for w in spec.WINDOWS]


def code_name(value):
    return NAME_OF_CODE.get(value, value)


def tick_path(start, end, span_us):
    return [(0, list(start)), (span_us, list(end))]


class KernelCase(unittest.TestCase):
    """Every rig a test builds replays its trace in the sanitised runner when the test ends."""

    def setUp(self):
        hostbuild.need_compiler(self)
        self._rigs = []

    def rig(self, bus=None, **kw):
        r = Rig(bus, **kw)
        self._rigs.append(r)
        return r

    def tearDown(self):
        for r in self._rigs:
            if r.sb.trace is not None:
                rc, out, err = r.replay()
                self.assertEqual(rc, 0, f"the sanitised replay of the trace differs: {out}{err}")
                self.assertIn(" ok", out)
            r.close()

    def energised(self, bus=None, **kw):
        """A rig in HOLD: a session with heartbeats every 50 ms and a successful ENERGISE."""
        r = self.rig(bus, **kw)
        r.cycles(2)
        r.session()
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.state, "hold")
        return r


# ── 1 ─────────────────────────────────────────────────────────────────────
class BootIsReadOnly(KernelCase):
    def test_no_write_before_energise(self):
        for torqued in (True, False):
            with self.subTest(torqued=torqued):
                bus = fs.v1_arm(present=HOME, torque=torqued)
                writes_before = len(bus.write_log)
                r = self.rig(bus)
                r.cycles(2)
                r.send("PROBE")
                ack = r.h.hello()
                r.cycles(200)
                self.assertEqual(bus.write_log[writes_before:], [], "boot, PROBE, HELLO and 200 cycles write nothing")
                self.assertEqual(ack["torque_mask"], ALL if torqued else 0)
                st = r.last_state()
                self.assertIsNotNone(st, "the kernel publishes STATE every cycle")
                self.assertEqual(st["torque_mask"], ALL if torqued else 0)
                if torqued:
                    self.assertTrue(st["latch_mask"] & LATCH["restart_hold"], "a boot that adopted latches RESTART_HOLD")
                    self.assertEqual(len(r.events("restart_hold")), 1)
                    r.heartbeat(50_000)
                    self.assertEqual(r.traj(tick_path(HOME, HOME, 500_000)), "latched")
                    self.assertEqual(bus.write_log[writes_before:], [], "the refused TRAJ wrote nothing")
                else:
                    self.assertEqual(st["latch_mask"], 0, "a limp boot latches nothing")
                    self.assertEqual(r.events("restart_hold"), [])
                    r.heartbeat(50_000)
                    self.assertEqual(r.traj(tick_path(HOME, HOME, 500_000)), "torque_off")

    def test_no_boot_path_writes_before_a_host_speaks(self):
        """Every reason to start (power, software, panic, both watchdogs, brown-out), every arm it may find, the BOOT
        key up or down (a program that asserts DTR alone holds it down): three seconds, and not one register."""
        def silent(*ids):
            def arm():
                bus = fs.v1_arm(present=HOME, torque=True)
                for sid in ids:
                    bus.set_silent(sid)
                return bus
            return arm

        def partly():
            bus = fs.v1_arm(present=HOME, torque=True)
            bus.servo(4).poke(40, 0)
            return bus

        arms = {"limp": lambda: fs.v1_arm(present=HOME), "torqued": lambda: fs.v1_arm(present=HOME, torque=True),
                "partly torqued": partly, "one silent servo": silent(3), "no servo": silent(1, 2, 3, 4, 5, 6),
                "straight from the shop": lambda: fs.v1_arm(state="factory"), "the leader": fs.leader_arm,
                "at the edge": lambda: fs.v1_arm(present=(2048, 4080, 2465, 2048, 2048, 2635))}
        for reason in (1, 3, 4, 5, 6, 9):
            for name, arm in arms.items():
                for key_down in (False, True):
                    with self.subTest(reset_reason=reason, arm=name, key_down=key_down):
                        bus = arm()
                        before = len(bus.write_log)
                        r = self.rig(bus, reset_reason=reason, trace=False)
                        r.sb.io0_low = key_down
                        r.run_us(3_000_000)
                        self.assertEqual(bus.write_log[before:], [])
                        self.assertEqual(r.h.hello()["reset_reason"], reason)


# ── 2 ─────────────────────────────────────────────────────────────────────
class Adopt(KernelCase):
    def test_reset_mid_trajectory_holds_and_guards_stay_silent(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[1] += 600
        end[2] += 400
        self.assertEqual(r.traj(tick_path(HOME, end, 3_000_000)), "ok")
        r.run_us(500_000)
        self.assertEqual(r.state, "moving")
        # a seed outside joint 1's window in its register 42 (written just before the reset)
        r.bus.servo(1).poke_u16(fs.REG_GOAL, 900)
        reg42 = [fs.from_sign_magnitude(r.bus.servo(sid).peek(fs.REG_GOAL, 2), 15) for sid in range(1, 7)]
        held = [min(max(g, lo), hi) for g, (lo, hi) in zip(reg42, windows())]
        self.assertEqual(held[0], windows()[0][0], "joint 1's seed is clamped into its window")
        r.heartbeat(None)
        r.sb.reset(reason=4)
        r.h = r.sb.host(nonce=0x5151)
        ack = r.h.hello()
        self.assertEqual(ack["torque_mask"], ALL)
        r.cycles(3)
        st = r.last_state()
        self.assertEqual(list(st["goal"]), held, "STATE shows the held goal: register 42 clamped into the window")
        self.assertTrue(st["latch_mask"] & LATCH["restart_hold"])
        r.heartbeat(50_000)
        self.assertEqual(r.traj(tick_path(held, held, 100_000)), "latched", "nothing moves before CLEAR_LATCH")
        mark = r.mark()
        self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["restart_hold"]), "ok")
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        r.cycles(1)
        first = [w for w in r.goal_writes(mark)]
        self.assertEqual(sorted({sid for _t, sid, _g in first}), [1, 2, 3, 4, 5, 6])
        per = {}
        for _t, sid, g in first:
            per.setdefault(sid, g)
        self.assertEqual([per[sid] for sid in range(1, 7)], held, "MODE SETPOINT writes exactly the held goal")
        latch_before = r.latch
        mark = r.mark()
        r.run_us(5_000_000)
        self.assertTrue(all(g == held[sid - 1] for _t, sid, g in r.goal_writes(mark)), "5 s: the held goal only")
        self.assertEqual(r.latch, latch_before, "no guard fires and no latch is set in 5 s")
        self.assertEqual(r.state, "setpoint")


# ── 3 ─────────────────────────────────────────────────────────────────────
def _board_case_packets(case):
    """ENERGISE on the soft board with the case's arm at the energise instant: (result, detail,
    the ENERGISE packets of that cycle)."""
    # no gravity: a torqued arm must read the case's ticks however many cycles run before the energise
    bus = fs.v1_arm(present=HOME, torque=case.torque_on, gravity=False)
    r = Rig(bus)
    r.cycles(2)
    r.session()
    r.cycles(2)
    # the case's arm: a limp joint turned by hand, a torqued one holding there (goal and planner)
    for sid, tick in zip(arm_cases.SERVO_IDS, case.present):
        if bus.present(sid) != tick:
            bus.place(sid, tick)
    r.cycles(3)
    assert tuple(bus.present(sid) for sid in arm_cases.SERVO_IDS) == case.present, "the case's arm"
    if case.bus_fault:
        bus.set_silent(1, True)
        for _ in range(200):  # the latch comes after ~1 s (100 cycles); a bounded wait fails, never hangs (FW-11)
            if r.latch & LATCH["bus_fault"]:
                break
            r.cycles(1)
        else:
            raise AssertionError("BUS_FAULT did not latch within 2 s of a silent servo")
        bus.set_silent(1, False)  # the next cycle's read is full: the latch is still up at its start
    bus.add_rule(case.load().rules.pop())  # the case's script (silences, the jump at the enable)
    before = len(bus.packets)
    since = len(r.sb.received())
    cid = r.send("ENERGISE")
    r.cycles(1)
    ack = r.ack(cid, since)
    packets = [p.raw for p in bus.packets[before:]]
    rc, out, err = r.replay()
    r.close()
    return ack, packets, (rc, out, err)


def _driver_case_packets(case):
    clock = fs.SimClock()
    h = dh.DriverHarness(clock)
    target = case.load(clock=clock)
    node = h.node(h.open_bus(target), **case.driver_belief())
    ok = node.set_torque(True)
    return ok, node._torque_refusal, [p.raw for p in target.packets]


def _is(raw, instr, addr, length):
    p = fs.HostPacket(0, raw, True)
    return p.instr == instr and p.params[:2] == bytes([addr, length])


class TorqueChokePoint(KernelCase):
    KIND_TO_CODE = {"edge": "edge", "wrongway": "wrongway"}

    def test_energise_bytes_equal_driver(self):
        for case in arm_cases.CASES:
            with self.subTest(case=case.name):
                ack, packets, (rc, out, err) = _board_case_packets(case)
                self.assertEqual(rc, 0, f"replay: {out}{err}")
                ok, refusal, driver_packets = _driver_case_packets(case)
                self.assertEqual(ok, case.expect == "ok")
                want = "ok" if ok else (self.KIND_TO_CODE.get(refusal[0]) or
                                        ("read" if case.read_stage == "seed" else "read_after_energise"))
                self.assertEqual(code_name(ack["result"]), want)
                # the ENERGISE packets begin at the seed read SYNC_READ(56, 2)
                start = next(i for i, raw in enumerate(packets) if _is(raw, fs.SYNC_READ, 56, 2))
                segment = packets[start:]
                for i, raw in enumerate(segment):
                    p = fs.HostPacket(0, raw, True)
                    if any(w.addr <= 40 < w.addr + len(w.data) for w in fs.write_records(p)):
                        self.assertTrue(i + 1 < len(segment) and _is(segment[i + 1], fs.SYNC_READ, 40, 1),
                                        "every Torque_Enable write is read back in the same cycle")
                without_readback = [raw for raw in segment if not _is(raw, fs.SYNC_READ, 40, 1)]
                self.assertEqual(without_readback, driver_packets,
                                 "the bus traffic of ENERGISE equals set_torque(True)'s, read-backs aside")


# ── 4 ─────────────────────────────────────────────────────────────────────
class NoGoalToLimp(KernelCase):
    def test_no_goal_write_to_a_limp_servo(self):
        r = self.energised(fs.v1_arm(present=HOME))
        mark = r.mark()
        self.assertEqual(r.do("TORQUE_OFF", mask=0x04, reserved=0), "ok")
        self.assertEqual(r.state, "mixed_torque")
        results = [
            r.traj(tick_path(HOME, HOME, 200_000)),
            r.do("MODE", mode=2, reserved=0),
            r.do("MODE", mode=1, reserved=0),
            r.do("STOP", kind=0, reserved=0),
            r.do("STOP", kind=2, reserved=0),
            r.do("CLEAR_LATCH", mask=0x7FF),
            r.do("CONFIG", key=2, reserved=0, value=800),
        ]
        r.setpoint(HOME)
        r.run_us(300_000)
        self.assertIn("torque_off", results)
        r.bus.force_present(3, 2500)  # the limp joint turned by hand
        seed_mark = r.mark()
        self.assertEqual(r.do("ENERGISE"), "ok")
        seed = [w for w in r.writes(seed_mark) if w.sid == 3 and w.addr <= 47 and w.addr + len(w.data) > 41]
        self.assertEqual(len(seed), 1, "ENERGISE's seed is the one goal block for id 3")
        self.assertEqual(seed[0].addr, 41)
        self.assertEqual(seed[0].data, bytes([spec.WRITE_ACCELERATION, 2500 & 0xFF, 2500 >> 8, 0, 0,
                                              spec.SEED_SPEED_STEPS & 0xFF, spec.SEED_SPEED_STEPS >> 8]),
                         "the seed: Goal = Present, Acceleration 50, Goal_Speed 200")
        # torque off again, more commands, then nothing for id 3
        self.assertEqual(r.do("TORQUE_OFF", mask=0x04, reserved=0), "ok")
        again = r.mark()
        r.traj(tick_path(HOME, HOME, 200_000))
        r.do("STOP", kind=1, reserved=0)
        r.run_us(500_000)
        blocks = [w for w in r.writes(mark) if w.sid == 3 and w.addr <= 47 and w.addr + len(w.data) > 41]
        self.assertEqual(blocks, seed, "no SYNC_WRITE block for id 3 reaches 41–47 except the seed")
        self.assertEqual([w for w in r.writes(again) if w.sid == 3 and w.addr <= 47 and w.addr + len(w.data) > 41],
                         [])


# ── 5 ─────────────────────────────────────────────────────────────────────
class LinkLoss(KernelCase):
    def test_stop_within_bound_and_no_motion_after(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[1] += 735  # 245 ticks/s over 3 s
        t0 = r.now
        self.assertEqual(r.traj(tick_path(HOME, end, 3_000_000)), "ok")
        r.run_until(t0 + 500_000)
        last_hb = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last_hb + 1_000_000 + 3 * TICK)
        lost = r.events("link_lost")
        self.assertEqual(len(lost), 1)
        self.assertGreaterEqual(lost[0]["board_us"], last_hb + 1_000_000)
        self.assertLessEqual(lost[0]["board_us"], last_hb + 1_000_000 + TICK + 2_000, "± one cycle")
        self.assertTrue(r.latch & LATCH["link_lost"])
        v = 735 * 1_000_000 // 3_000_000 + 1
        bound = ref_stop.t_stop(v, TICK) + 2 * TICK
        r.run_until(lost[0]["board_us"] + bound)
        done = r.events("stop_done")
        self.assertEqual(len(done), 1, "PATH_DECEL ends in HOLD")
        self.assertLessEqual(done[0]["board_us"] - lost[0]["board_us"], bound, "within the stop bound")
        self.assertEqual(r.state, "hold")
        mark = r.mark()
        r.run_us(5_000_000)
        r.heartbeat(50_000)
        r.run_us(5_000_000)
        self.assertEqual(r.goal_writes(mark), [], "no new goal in 5 s of silence and 5 s of heartbeats (P4)")


# ── 6 ─────────────────────────────────────────────────────────────────────
class ReadFailLatch(KernelCase):
    def test_timeline_matches_driver(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[0] += 500
        self.assertEqual(r.traj(tick_path(HOME, end, 4_000_000)), "ok")
        r.run_us(300_000)
        t0 = r.now
        state_mark = len(r.states())
        r.bus.set_silent(4, True)
        r.run_us(1_300_000)
        latched = r.events("bus_fault_latched")
        self.assertEqual(len(latched), 1)
        self.assertLessEqual(abs(latched[0]["board_us"] - (t0 + 1_000_000)), TICK + 2_000, "t0 + 1.0 s ± one cycle")
        states = r.states()[state_mark:]
        # the reference's timeline over the cycles the board ran
        times = [s["board_us"] for s in states]
        missed = [s["missed_mask"] for s in states]
        timeline = ref_watchdog.read_fail_timeline(times, missed)
        self.assertEqual(timeline[0][1], "latch")
        latch_state = next(s for s in states if s["latch_mask"] & LATCH["bus_fault"])
        self.assertEqual(latch_state["board_us"], times[timeline[0][0]], "the latch cycle is the reference's")
        self.assertEqual(r.state, "hold")
        st = r.last_state()
        self.assertEqual(st["queue_free"], spec.EXECUTOR_QUEUE_POINTS, "the queue is cleared")
        mark = r.mark()
        r.run_us(500_000)
        self.assertEqual(r.goal_writes(mark), [], "writes are silenced")
        r.bus.set_silent(4, False)
        r.run_us(50_000)
        frames = [(n, f) for _t, n, f, _s in r.sb.received() if n in ("STATE", "EVENT")]
        in_latch = [f for n, f in frames if n == "STATE" and f["latch_mask"] & LATCH["bus_fault"]]
        self.assertTrue(all(f["missed_mask"] & 0x08 for f in in_latch[:-1]), "every STATE under the latch")
        self.assertEqual(in_latch[-1]["missed_mask"], 0, "the full read's STATE still carries the latch")
        i_full = max(i for i, (n, f) in enumerate(frames) if n == "STATE" and f["latch_mask"] & LATCH["bus_fault"])
        ok_events = [i for i, (n, f) in enumerate(frames) if n == "EVENT" and f["code"] == S.CODES["bus_ok"]]
        self.assertEqual(len(ok_events), 1)
        self.assertGreater(ok_events[0], i_full, "bus_ok after the STATE of the full read")
        self.assertEqual(r.latch & LATCH["bus_fault"], 0, "cleared by the first full read")



def first_state_with(r, since, pred):
    for st in r.states()[since:]:
        if pred(st):
            return st
    return None


def stream(r, q, duration_us, period_us=33_333, v=(0,) * 6, span_us=0, record=None):
    """SETPOINT frames every period_us for duration_us (the board runs meanwhile)."""
    end = r.now + duration_us
    while r.now < end:
        if record is not None:
            record.append(r.now)
        r.setpoint(q, v, span_us)
        r.run_us(min(period_us, end - r.now))


# ── 8 ─────────────────────────────────────────────────────────────────────
class TeleopWatchdog(KernelCase):
    def test_latches_after_one_second_without_setpoint(self):
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.do("MODE", mode=1, reserved=0), "ok")
        sent = []
        stream(r, HOME, 1_000_000, record=sent)
        r.run_us(1_200_000)
        lost = r.events("teleop_lost")
        self.assertEqual(len(lost), 1)
        self.assertEqual(lost[0]["data"][0], 2, "cause: the relay stream")
        self.assertGreaterEqual(lost[0]["board_us"], sent[-1] + 1_000_000)
        self.assertLessEqual(lost[0]["board_us"], sent[-1] + 1_000_000 + TICK + 2_000)
        self.assertEqual(r.state, "hold")
        self.assertEqual(r.latch, LATCH["teleop_lost"])

    def test_heartbeats_do_not_feed_teleop(self):
        r = self.energised(fs.v1_arm(present=HOME))
        since = len(r.states())
        self.assertEqual(r.do("MODE", mode=1, reserved=0), "ok")
        entry = first_state_with(r, since, lambda st: st["kernel_state"] == S.STATE["teleop"])
        r.run_us(1_200_000)  # heartbeats every 50 ms, no setpoint
        lost = r.events("teleop_lost")
        self.assertEqual(len(lost), 1)
        self.assertEqual(lost[0]["data"][0], 2)
        self.assertLessEqual(abs(lost[0]["board_us"] - (entry["board_us"] + 1_000_000)), TICK + 2_000)
        self.assertEqual(r.state, "hold")


class Session(KernelCase):
    def test_new_hello_keeps_latches(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[0] += 300
        self.assertEqual(r.traj(tick_path(HOME, end, 2_000_000)), "ok")
        r.heartbeat(None)
        r.run_us(1_500_000)
        self.assertTrue(r.latch & LATCH["link_lost"])
        r.h.hello(nonce=0x7777)
        r.heartbeat(50_000)
        r.cycles(2)
        self.assertTrue(r.last_state()["latch_mask"] & LATCH["link_lost"], "a new session keeps every latch")
        self.assertEqual(r.traj(tick_path(end, end, 100_000)), "latched")
        self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["link_lost"]), "ok")
        self.assertEqual(r.latch, 0)

    def test_update_only_session_accepts_only_bootstrap_dfu_reboot(self):
        bus = fs.v1_arm(present=HOME)
        r = self.rig(bus)
        r.cycles(2)
        ack = r.h.hello(proto=1, host_kind=4)
        self.assertEqual(ack["refuse_code"], 0)
        r.h.heartbeat()
        mark = r.mark()
        refused = {
            "ENERGISE": r.do("ENERGISE"),
            "TORQUE_OFF": r.do("TORQUE_OFF", mask=ALL, reserved=0),
            "TRAJ": r.traj(tick_path(HOME, HOME, 100_000)),
            "MODE": r.do("MODE", mode=2, reserved=0),
            "STOP": r.do("STOP", kind=0, reserved=0),
            "CLEAR_LATCH": r.do("CLEAR_LATCH", mask=0x7FF),
            "CONFIG": r.do("CONFIG", key=2, reserved=0, value=500),
            "DIAG_ECHO": r.do("DIAG_ECHO", data=b"hi"),
        }
        self.assertEqual(set(refused.values()), {"update_only_session"}, refused)
        update = {
            "DFU_BEGIN": r.do("DFU_BEGIN", size=4096, sha256=bytes(32), build_number=2),
            "REBOOT": r.do("REBOOT"),
        }
        self.assertEqual(set(update.values()), {"not_in_variant"}, "the update path is B10's: no other refusal")
        r.send("PROBE")
        r.cycles(1)
        self.assertTrue(r.h.named("PROBE_ACK"), "the bootstrap answers")
        self.assertEqual(r.writes(mark), [], "an update-only session writes nothing")


class Commands(KernelCase):
    def test_duplicate_cmd_id_reacked_not_reapplied(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[0] += 400
        fields = {"cmd_id": 77, "flags": 0, "purpose": 0, "start_at_us": 0,
                  "points": [{"t_us": 0, "tick": list(HOME)}, {"t_us": 1_000_000, "tick": end}]}
        since = len(r.sb.received())
        r.h.send("TRAJ", fields)
        r.h.send("TRAJ", fields)  # a resend before the first is applied: one application, one ACK
        r.cycles(1)
        acks = [f for _t, n, f, _s in r.sb.received()[since:] if n == "ACK" and f["cmd_id"] == 77]
        self.assertEqual([a["result"] for a in acks], [0], "a duplicate still queued gets the one ACK")
        start = r.now
        r.run_us(300_000)
        since = len(r.sb.received())
        r.h.send("TRAJ", fields)  # a resend of an answered command
        r.cycles(1)
        acks = [f for _t, n, f, _s in r.sb.received()[since:] if n == "ACK" and f["cmd_id"] == 77]
        self.assertEqual([a["result"] for a in acks], [0], "re-ACKed with its result")
        r.run_us(200_000)
        goal = r.last_state()["goal"][0]
        expect = HOME[0] + round(400 * (r.last_state()["board_us"] - start) / 1_000_000)
        self.assertLessEqual(abs(goal - expect), 6, "the path was not restarted by the resend")
        # a refused command is re-ACKed with its refusal, not re-tried
        bad = {"cmd_id": 91, "mode": 1, "reserved": 0}
        r.h.send("MODE", bad)
        r.cycles(1)
        r.h.send("MODE", bad)
        r.cycles(1)
        self.assertEqual([f["result"] for f in r.h.named("ACK") if f["cmd_id"] == 91], [S.CODES["bad_mode"]] * 2)


class Config(KernelCase):
    def test_loosening_refused(self):
        r = self.energised(fs.v1_arm(present=HOME))
        for key in (2, 3):
            with self.subTest(key=key):
                self.assertEqual(r.do("CONFIG", key=key, reserved=0, value=500), "ok")
                self.assertEqual(r.do("CONFIG", key=key, reserved=0, value=800), "config_loosen")
                self.assertEqual(r.do("CONFIG", key=key, reserved=0, value=500), "ok", "an equal value is a no-op")
                self.assertEqual(r.do("CONFIG", key=key, reserved=0, value=199), "out_of_window")
                self.assertEqual(r.do("CONFIG", key=key, reserved=0, value=1001), "out_of_window")
        self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=1), "ok")
        self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=0), "ok", "scope bits are only added")
        self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=4), "out_of_window")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=50), "ok")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=80), "config_loosen")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=19), "out_of_window")
        self.assertEqual(r.do("CONFIG", key=9, reserved=0, value=1), "out_of_window")
        # the tightened link timeout is the one the watchdog uses
        end = list(HOME)
        end[0] += 500
        self.assertEqual(r.traj(tick_path(HOME, end, 3_000_000)), "ok")
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_us(800_000)
        lost = r.events("link_lost")
        self.assertEqual(len(lost), 1)
        self.assertLessEqual(abs(lost[0]["board_us"] - (last + 500_000)), TICK + 2_000)


# ── 10 ────────────────────────────────────────────────────────────────────
class LinkWatchdog(KernelCase):
    def test_only_heartbeats_feed_it(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[0] += 600
        t0 = r.now
        self.assertEqual(r.traj(tick_path(HOME, end, 3_000_000)), "ok")
        r.run_until(t0 + 500_000)
        last = r.next_hb - r.period
        r.heartbeat(None)
        results, k = [], 0
        while r.now < last + 1_700_000:
            k += 1
            results.append((r.now, r.traj([(3_000_000 + 200_000 * k, end)], flags=2)))
            r.run_us(200_000 - 2 * TICK)
        lost = r.events("link_lost")
        self.assertEqual(len(lost), 1)
        self.assertLessEqual(abs(lost[0]["board_us"] - (last + 1_000_000)), TICK + 2_000, "1.5 s ± one cycle")
        before = [res for t, res in results if t < lost[0]["board_us"] - TICK]
        after = [res for t, res in results if t > lost[0]["board_us"]]
        self.assertEqual(set(before), {"ok"}, "APPENDs before the stop are accepted")
        self.assertTrue(after and set(after) == {"latched"}, "every later APPEND is refused latched")


class SetpointMode(KernelCase):
    def test_heartbeats_alone_hold_setpoint_for_15_s(self):
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        q = list(HOME)
        for k in range(60):  # 2 s at 30 Hz, rest frames
            q = list(HOME)
            q[0] = HOME[0] + k
            r.setpoint(q)
            r.run_us(33_333)
        last = list(q)
        mark = r.mark()
        states = []
        r.run_us(15_000_000, on_tick=lambda: states.append(r.view()["state_name"]))
        self.assertEqual(set(states), {"setpoint"}, "mode SETPOINT throughout the gap")
        self.assertEqual(r.latch, 0)
        gap = r.goal_writes(mark)
        self.assertTrue(gap)
        self.assertTrue(all(g == last[sid - 1] for _t, sid, g in gap), "every goal = the last setpoint's")
        new = list(last)
        new[1] += 7
        mark = r.mark()
        r.setpoint(new)
        r.cycles(1)
        first = {sid: g for _t, sid, g in r.goal_writes(mark)}
        self.assertEqual([first[sid] for sid in range(1, 7)], new, "a new setpoint is the goal of the next cycle")

    def test_no_heartbeat_latches_even_while_setpoints_arrive(self):
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        stream(r, HOME, 500_000)
        last = r.next_hb - r.period
        r.heartbeat(None)
        stream(r, HOME, 1_670_000)
        lost = r.events("setpoint_lost")
        self.assertEqual(len(lost), 1)
        self.assertEqual(lost[0]["data"][0], 1, "cause: the heartbeat")
        self.assertLessEqual(abs(lost[0]["board_us"] - (last + 1_000_000)), TICK + 2_000)
        self.assertEqual(r.state, "hold")
        self.assertEqual(r.last_state()["mode"], 0)
        self.assertEqual(r.latch, LATCH["setpoint_lost"])
        refused = r.events("setpoint_refused")
        self.assertEqual(len(refused), 1, "rate-limited: one event in the 0.67 s after the latch")
        self.assertEqual(refused[0]["data"][0], 5, "rule 5: outside its mode")
        self.assertEqual(refused[0]["data"][2], S.CODES["latched"])
        self.assertEqual(refused[0]["data"][1], 1, "the first refusal is reported at once")
        stream(r, HOME, 500_000)
        refused = r.events("setpoint_refused")
        self.assertEqual(len(refused), 2, "the next one a second later")
        self.assertGreater(refused[1]["data"][1], 20, "it counts every frame refused meanwhile")
        self.assertGreaterEqual(refused[1]["board_us"] - refused[0]["board_us"], 1_000_000)


class ModeSwitch(KernelCase):
    def test_hold_and_reentry_change_no_goal(self):
        r = self.energised(fs.v1_arm(present=HOME))
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        q1 = list(HOME)
        q1[0] += 40
        stream(r, q1, 500_000)
        self.assertEqual(list(r.last_state()["goal"]), q1)
        mark = r.mark()
        self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
        self.assertEqual(list(r.last_state()["goal"]), q1, "MODE HOLD changes no goal")
        latches = []
        r.run_us(10_000_000, on_tick=lambda: latches.append(r.view()["latch"]))
        self.assertEqual(set(latches), {0}, "no latch at any time")
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok", "re-entry needs no CLEAR_LATCH")
        r.cycles(1)
        self.assertTrue(all(g == q1[sid - 1] for _t, sid, g in r.goal_writes(mark)), "the held goal, exactly")
        q2 = list(q1)
        q2[2] += 9
        mark = r.mark()
        r.setpoint(q2)
        r.cycles(1)
        first = {sid: g for _t, sid, g in r.goal_writes(mark)}
        self.assertEqual([first[sid] for sid in range(1, 7)], q2)
        self.assertEqual(r.latch, 0)


# ── 11 ────────────────────────────────────────────────────────────────────
class LinkStale(KernelCase):
    def test_link_stale_until_a_heartbeat_of_the_session(self):
        r = self.rig(fs.v1_arm(present=HOME))
        r.cycles(2)
        r.h.hello()
        self.assertEqual(r.do("ENERGISE"), "ok", "ENERGISE does not need the heartbeat")
        self.assertEqual(r.traj(tick_path(HOME, HOME, 100_000)), "link_stale")
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "link_stale")
        r.h.heartbeat()
        self.assertEqual(r.traj(tick_path(HOME, HOME, 100_000)), "ok")
        r.run_us(1_000_000)  # that heartbeat is now 1.0 s old
        self.assertEqual(r.traj(tick_path(HOME, HOME, 100_000)), "link_stale")
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "link_stale")

    def test_re_hello_does_not_move_the_watchdog_clock(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[0] += 500
        self.assertEqual(r.traj(tick_path(HOME, end, 3_000_000)), "ok")
        r.run_us(200_000)
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_us(300_000)
        r.h.hello(nonce=0x4242)  # a re-HELLO in MOVING, no heartbeat after it
        r.run_us(1_000_000)
        lost = r.events("link_lost")
        self.assertEqual(len(lost), 1)
        self.assertLessEqual(abs(lost[0]["board_us"] - (last + 1_000_000)), TICK + 2_000,
                             "the stop comes 1.0 s after the last HEARTBEAT, not after the HELLO")


# ── 12 ────────────────────────────────────────────────────────────────────
def press(r, cycles):
    r.sb.io0_low = True
    r.cycles(cycles)
    r.sb.io0_low = False


class StopKey(KernelCase):
    def test_debounce_latch_and_clear(self):
        r = self.energised(fs.v1_arm(present=HOME))
        press(r, 2)
        r.cycles(3)
        self.assertEqual(r.events("stop_key"), [], "two low readings do nothing")
        self.assertEqual(r.latch, 0)
        r.sb.io0_low = True
        r.cycles(10)
        self.assertEqual(len(r.events("stop_key")), 1, "once per press")
        self.assertEqual(r.latch, LATCH["stop_key"])
        self.assertEqual(r.state, "hold", "in HOLD the latch only")
        self.assertTrue(r.last_state()["flags"] & (1 << 5), "STATE flags bit 5: the key is down")
        self.assertEqual(r.traj(tick_path(HOME, HOME, 100_000)), "latched")
        self.assertEqual(r.do("MODE", mode=1, reserved=0), "latched")
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "latched")
        self.assertEqual(r.do("ENERGISE"), "ok", "ENERGISE stays allowed")
        self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["stop_key"]), "stop_key_held")
        r.sb.io0_low = False
        r.cycles(3)
        self.assertFalse(r.last_state()["flags"] & (1 << 5))
        self.assertEqual(r.do("CLEAR_LATCH", mask=LATCH["stop_key"]), "ok")
        self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
        press(r, 3)
        self.assertEqual(r.state, "limp", "in LIMP the latch only")
        self.assertEqual(r.latch, LATCH["stop_key"])
        self.assertEqual(len(r.events("stop_key")), 2)

    def test_moving_decelerates_then_holds(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[0] += 800
        self.assertEqual(r.traj(tick_path(HOME, end, 2_000_000)), "ok")
        r.run_us(500_000)
        press(r, 3)
        self.assertEqual(r.state, "stopping", "PATH_DECEL")
        r.run_us(500_000)
        self.assertEqual(r.state, "hold")
        self.assertEqual(len(r.events("stop_done")), 1)
        self.assertEqual(r.latch, LATCH["stop_key"])

    def test_modes_hold_at_the_commanded_goal(self):
        for mode, name in ((1, "teleop"), (2, "setpoint")):
            with self.subTest(mode=name):
                r = self.energised(fs.v1_arm(present=HOME))
                self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                q = list(HOME)
                q[0] += 30
                stream(r, q, 300_000)
                goal = list(r.last_state()["goal"])
                mark = r.mark()
                r.sb.io0_low = True
                for _ in range(3):
                    r.setpoint(q)
                    r.cycles(1)
                r.sb.io0_low = False
                st = r.last_state()
                self.assertEqual(st["mode"], 0)
                self.assertEqual(st["kernel_state"], S.STATE["hold"])
                self.assertEqual(st["latch_mask"], LATCH["stop_key"], "no TELEOP_LOST / SETPOINT_LOST on top")
                self.assertEqual(list(st["goal"]), goal, "HOLD_COMMANDED")
                stream(r, q, 200_000)
                self.assertTrue(all(g == goal[sid - 1] for _t, sid, g in r.goal_writes(mark)))


class LatchEndsMode(KernelCase):
    LATCHES = ("servo_torque_lost", "bus_fault", "stop_key", "collision")

    def _trigger(self, r, latch, q):
        if latch == "servo_torque_lost":
            r.bus.brown_out(ids=[2])
        elif latch == "bus_fault":
            r.bus.set_silent(4, True)
        elif latch == "collision":
            r.bus.set_external_load(2, 400.0)     # pressed on joint 2 (θ 300): the stop trips after its settle window
        else:
            r.sb.io0_low = True
        for _ in range(150):
            r.setpoint(q)
            r.cycles(1)
            if r.latch:
                break
        r.sb.io0_low = False

    def test_every_latch_ends_teleop_and_setpoint(self):
        for latch in self.LATCHES:
            for mode in (1, 2):
                with self.subTest(latch=latch, mode=mode):
                    # TELEOP is in the collision scope once the stop's model is fitted, SETPOINT only when added
                    r = self.energised(fs.v1_arm(present=HOME), defines=("BP_TEST_FITTED=1",) if latch == "collision" else ())
                    if latch == "collision" and mode == 2:
                        self.assertEqual(r.do("CONFIG", key=1, reserved=0, value=1), "ok")
                    self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
                    q = list(HOME)
                    q[0] += 25
                    stream(r, q, 300_000)
                    since = len(r.states())
                    self._trigger(r, latch, q)
                    st = first_state_with(r, since, lambda s: s["latch_mask"])
                    self.assertIsNotNone(st)
                    self.assertEqual(st["latch_mask"], LATCH[latch], "that latch and no second one")
                    self.assertEqual(st["mode"], 0, "mode HOLD in the same cycle")
                    self.assertIn(st["kernel_state"], (S.STATE["hold"], S.STATE["mixed_torque"]))
                    goal = list(st["goal"])
                    mark = r.mark()
                    refused_before = len(r.events("setpoint_refused"))
                    q2 = list(q)
                    q2[0] += 50
                    r.setpoint(q2)
                    r.cycles(2)
                    refused = r.events("setpoint_refused")[refused_before:]
                    self.assertEqual(len(refused), 1)
                    self.assertEqual(refused[0]["data"][2], S.CODES["latched"])
                    self.assertEqual(list(r.last_state()["goal"])[1:], goal[1:])
                    self.assertTrue(all(g == goal[sid - 1] for _t, sid, g in r.goal_writes(mark)),
                                    "the next SETPOINT changes no goal")
                    if latch == "bus_fault":
                        r.bus.set_silent(4, False)
                        r.cycles(2)


# ── 13 ────────────────────────────────────────────────────────────────────
IDLE = spec.T_IDLE_TORQUE_OFF_US


class IdleTorqueOff(KernelCase):
    def test_torque_off_300_s_after_the_last_heartbeat(self):
        r = self.energised(fs.v1_arm(present=HOME))
        last = r.next_hb - r.period
        r.heartbeat(None)
        mark = r.mark()
        r.run_until(last + IDLE - 2 * TICK)
        self.assertEqual(r.torque_writes(mark), [], "no torque change before 300 s")
        self.assertEqual(r.view()["torque_mask"], ALL)
        packets_before = len(r.bus.packets)
        r.run_until(last + IDLE + 2 * TICK)
        writes = r.torque_writes(mark)
        self.assertEqual(sorted(sid for _t, sid, _v in writes), [1, 2, 3, 4, 5, 6])
        self.assertTrue(all(v == 0 for _t, _sid, v in writes))
        self.assertLessEqual(abs(writes[0][0] - (last + IDLE)) - 3_000, TICK, "at t + 300 s ± one cycle")
        new = r.bus.packets[packets_before:]
        i = next(i for i, p in enumerate(new) if p.instr == fs.SYNC_WRITE and p.params[0] == 40)
        self.assertEqual(new[i].params[1:], bytes([1, 1, 0, 2, 0, 3, 0, 4, 0, 5, 0, 6, 0]), "the prebuilt payload")
        self.assertTrue(new[i + 1].instr == fs.SYNC_READ and new[i + 1].params[:2] == bytes([40, 1]), "read back")
        self.assertEqual(r.state, "limp")
        self.assertEqual(r.view()["torque_mask"], 0)
        self.assertEqual(r.latch, LATCH["idle_torque_off"])
        ev = r.events("idle_torque_off")
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0]["data"][0], ALL, "the mask before")
        self.assertEqual([r.bus.torque(sid) for sid in range(1, 7)], [0] * 6)
        r.heartbeat(50_000)
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.latch, 0, "the next successful ENERGISE clears it")

    def test_hello_does_not_restart_the_clock(self):
        r = self.energised(fs.v1_arm(present=HOME))
        last = r.next_hb - r.period
        r.heartbeat(None)
        r.run_until(last + 200_000_000)
        r.h.hello(nonce=0x9999)
        r.run_until(last + IDLE + 2 * TICK)
        ev = r.events("idle_torque_off")
        self.assertEqual(len(ev), 1)
        self.assertLessEqual(abs(ev[0]["board_us"] - (last + IDLE)), TICK + 3_000)

    def test_a_torqued_boot_without_a_host_torques_off_after_300_s(self):
        r = self.rig(fs.v1_arm(present=HOME, torque=True))
        self.assertEqual(r.state, "hold", "adopted")
        mark = r.mark()
        r.run_until(S.BOOT_US + IDLE - 2 * TICK)
        self.assertEqual(r.torque_writes(mark), [])
        r.run_until(S.BOOT_US + IDLE + 3 * TICK)
        writes = r.torque_writes(mark)
        self.assertEqual(sorted(sid for _t, sid, v in writes if v == 0), [1, 2, 3, 4, 5, 6])
        self.assertLessEqual(abs(writes[0][0] - (S.BOOT_US + IDLE)), TICK + 3_000, "boot + 300 s")
        self.assertEqual(r.state, "limp")
        self.assertEqual(r.latch, LATCH["restart_hold"] | LATCH["idle_torque_off"])
        self.assertEqual([r.bus.torque(sid) for sid in range(1, 7)], [0] * 6)
        ack = r.h.hello()  # a host that comes back learns it from the latch and the state
        self.assertEqual(ack["kernel_state"], S.STATE["limp"])

    def test_an_ignored_torque_off_gets_exactly_one_repeat(self):
        for ignored, failed in ((1, False), (2, True)):
            with self.subTest(ignored=ignored):
                r = self.energised(fs.v1_arm(present=HOME))
                r.bus.ignore_writes(2, 40, count=ignored)
                last = r.next_hb - r.period
                r.heartbeat(None)
                mark = r.mark()
                r.run_until(last + IDLE + 3 * TICK)
                to_two = [v for _t, sid, v in r.torque_writes(mark) if sid == 2]
                self.assertEqual(to_two, [0, 0], "the write and exactly one repeat")
                self.assertEqual(len(r.events("torque_off_failed")), int(failed))
                self.assertEqual(r.bus.torque(2), int(failed))


class IdleTorqueOffLong(KernelCase):
    def test_an_hour_of_heartbeats_never_torques_off(self):
        r = self.energised(fs.v1_arm(present=HOME), trace=False)
        mark = r.mark()
        end = r.now + 3_600_000_000
        while r.now < end:
            r.run_us(60_000_000)
            self.assertEqual(r.torque_writes(mark), [])
            self.assertEqual(r.view()["torque_mask"], ALL)
            r.bus.packets.clear()
            r.bus.write_log.clear()
            mark = 0
            r.sb.forget_frames()
        self.assertEqual(r.events("idle_torque_off"), [])
        self.assertEqual(r.latch, 0)


# ── 14 ────────────────────────────────────────────────────────────────────
class TorqueReadBack(KernelCase):
    def test_a_dropped_torque_off_is_repeated_once(self):
        for drops, result in ((1, "ok"), (2, "torque_off_failed")):
            with self.subTest(drops=drops):
                r = self.energised(fs.v1_arm(present=HOME))
                r.bus.drop_instructions(count=drops, instr=fs.SYNC_WRITE, addr=40)
                before = len(r.bus.packets)
                self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), result)
                kinds = [(p.instr, p.params[0]) for p in r.bus.packets[before:]
                         if p.instr in (fs.SYNC_WRITE, fs.SYNC_READ) and p.params[0] == 40]
                self.assertEqual(kinds, [(fs.SYNC_WRITE, 40), (fs.SYNC_READ, 40)] * 2, "write, read back, once more")
                if drops == 2:
                    self.assertEqual(r.last_ack["detail"], ALL, "the mask that still reads on")

    def test_a_servo_that_reads_zero_after_the_enable(self):
        r = self.rig(fs.v1_arm(present=HOME))
        r.cycles(2)
        r.session()
        r.bus.ignore_writes(5, 40, count=1)
        mark = r.mark()
        since = len(r.states())
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.last_ack["detail"], 0x10)
        st = first_state_with(r, since, lambda s: s["latch_mask"])
        self.assertEqual(st["latch_mask"], LATCH["servo_torque_lost"], "in the same cycle")
        self.assertEqual(st["torque_mask"], ALL & ~0x10)
        self.assertEqual(len(r.events("servo_torque_lost")), 1)
        r.run_us(1_000_000)
        enables = [(sid, v) for _t, sid, v in r.torque_writes(mark) if sid == 5]
        self.assertEqual(enables, [(5, 1)], "never a re-write")
        self.assertEqual(r.bus.torque(5), 0)


# ── 15 ────────────────────────────────────────────────────────────────────
class FlashRule(KernelCase):
    HOLD, MOVING, PASSTHROUGH, UPDATE = S.STATE["hold"], S.STATE["moving"], S.STATE["passthrough"], S.STATE["update"]

    def _monitor(self, samples):
        """[(bus_progress, flash_epoch, now_us, state)] → the indices at which it orders a restart."""
        lib = S.load_library()
        m = lib.bp_sb_monitor_new()
        try:
            return [i for i, (p, e, t, st) in enumerate(samples) if lib.bp_sb_monitor_sample(m, p, e, t, t, st)]
        finally:
            lib.bp_sb_monitor_free(m)

    def test_monitor_rule_cases(self):
        step = 50_000
        static = [(7, 0, i * step, self.HOLD) for i in range(8)]
        self.assertEqual(self._monitor(static)[:1], [4], "static progress for 200 ms: a restart")
        moving = [(i, 0, i * step, self.HOLD) for i in range(20)]
        self.assertEqual(self._monitor(moving), [], "progress moving: none")
        flashing = [(7, 1, i * step, self.HOLD) for i in range(20)]
        self.assertEqual(self._monitor(flashing), [], "an odd epoch (a flash operation): none")
        changed = [(7, 2 * (i // 3), i * step, self.HOLD) for i in range(20)]
        self.assertEqual(self._monitor(changed), [], "an epoch that moved: none")
        for state in (self.PASSTHROUGH, self.UPDATE):
            relaxed = [(7, 0, i * step, state) for i in range(20)]
            self.assertEqual(self._monitor(relaxed), [], "PASSTHROUGH and UPDATE are relaxed")
        after = [(7, 1, 0, self.HOLD), (7, 1, step, self.HOLD), (7, 2, 2 * step, self.HOLD)] + \
                [(7, 2, (3 + i) * step, self.HOLD) for i in range(6)]
        self.assertEqual(self._monitor(after)[:1], [6], "the 200 ms count restarts after a flash ends")

    def test_flash_operations_never_trip_the_monitor(self):
        r = self.energised(fs.v1_arm(present=HOME), flash_erase_ms=400, monitor=True)
        r.run_us(300_000)
        self.assertTrue(r.sb.flash_write(1), "an NVS commit in idle HOLD runs at once")
        r.run_us(300_000)
        self.assertEqual(r.sb.monitor_restarts, [])
        self.assertEqual(r.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
        self.assertTrue(r.sb.flash_write(64), "a 64-sector write (a DFU's) in LIMP")
        r.run_us(300_000)
        self.assertEqual(r.sb.monitor_restarts, [], "a 25.6 s flash stall does not trip the monitor")
        r.sb.hang(1_000_000)
        r.run_us(1_100_000)
        self.assertTrue(r.sb.monitor_restarts, "a hung bus task without a flash operation does")
        hang_start = r.sb.monitor_restarts[0]
        self.assertGreater(hang_start, 0)

    def test_a_hung_bus_task_trips_at_200_ms(self):
        r = self.energised(fs.v1_arm(present=HOME), monitor=True)
        r.run_us(200_000)
        start = r.now
        r.sb.hang(1_000_000)
        r.run_us(500_000)
        self.assertTrue(r.sb.monitor_restarts)
        delay = r.sb.monitor_restarts[0] - start
        self.assertGreaterEqual(delay, 200_000)
        self.assertLessEqual(delay, 200_000 + 2 * S.MONITOR_SAMPLE_US)

    def test_a_flash_write_in_motion_is_deferred(self):
        for mode in ("moving", "teleop", "setpoint"):
            with self.subTest(mode=mode):
                r = self.energised(fs.v1_arm(present=HOME), flash_erase_ms=400)
                end = list(HOME)
                end[0] += 200
                if mode == "moving":
                    self.assertEqual(r.traj(tick_path(HOME, end, 500_000)), "ok")
                else:
                    self.assertEqual(r.do("MODE", mode=1 if mode == "teleop" else 2, reserved=0), "ok")
                self.assertFalse(r.sb.flash_write(1), "deferred")
                if mode == "moving":
                    r.run_us(300_000)
                else:
                    stream(r, HOME, 300_000)
                self.assertEqual(r.sb.flash_log, [], "never executed there")
                if mode != "moving":
                    self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
                r.run_us(600_000)
                self.assertEqual(len(r.sb.flash_log), 1)
                self.assertEqual(r.sb.flash_log[0][1], S.STATE["hold"], "run once a state allows it")


# ── 9 ─────────────────────────────────────────────────────────────────────
class TraceReplay(KernelCase):
    def test_sanitised_replay_identical(self):
        r = self.energised(fs.v1_arm(present=HOME))
        end = list(HOME)
        end[1] += 200
        self.assertEqual(r.traj(tick_path(HOME, end, 400_000)), "ok")
        r.run_us(600_000)
        rc, out, err = r.replay()
        self.assertEqual(rc, 0, out + err)
        # the replay has teeth: a changed recorded output or input is found
        lines = list(r.sb.trace)
        def flip_reply(line):
            parts = line.split(" ")
            data = bytearray.fromhex(parts[3])
            data[5] ^= 0x01  # a reply byte: the position the core decodes (or a checksum that fails)
            parts[3] = data.hex()
            return " ".join(parts)

        for kind, change in (("S", lambda line: line[:-2] + ("00" if line[-2:] != "00" else "01")),
                             ("W", lambda line: line[:-2] + ("00" if line[-2:] != "00" else "01")),
                             ("V", flip_reply)):
            with self.subTest(changed=kind):
                if kind == "V":
                    i = next(j for j in range(len(lines) // 2, len(lines))
                             if lines[j].startswith("V ") and lines[j].split(" ")[3] != "-"
                             and len(lines[j].split(" ")[3]) >= 12)
                else:
                    i = max(j for j, line in enumerate(lines) if line.startswith(kind + " "))
                r.sb.trace = lines[:i] + [change(lines[i])] + lines[i + 1:]
                rc, out, err = r.replay()
                self.assertNotEqual(rc, 0, f"a changed {kind} record must fail the replay")
        r.sb.trace = lines



class Health(KernelCase):
    """HEALTH every 10th cycle, the status-bit events and health_warn (main spec §8.4), rate-limited."""

    def test_health_messages_and_rate_limited_events(self):
        r = self.energised(fs.v1_arm(present=HOME))
        before = len(r.h.named("HEALTH"))
        r.run_us(1_000_000)
        self.assertIn(len(r.h.named("HEALTH")) - before, (9, 10, 11), "one HEALTH every 10th cycle")
        r.bus.force_status_bits(3, 0x20)
        r.run_us(1_000_000)
        bits = r.events("status_bits")
        self.assertEqual(len(bits), 1, "once, then not again within 5 s")
        self.assertEqual((bits[0]["joint_mask"], bits[0]["data"][0]), (0x04, 0x20))
        r.run_us(4_500_000)
        self.assertEqual(len(r.events("status_bits")), 2, "again after 5 s")
        r.bus.servo(2).temperature_c = spec.HEALTH_WARN_TEMP_C + 5
        r.run_us(200_000)
        warn = [e for e in r.events("health_warn") if e["data"][0] == 1]
        self.assertEqual(len(warn), 1)
        self.assertEqual((warn[0]["joint_mask"], warn[0]["data"][1]), (0x02, spec.HEALTH_WARN_TEMP_C + 5))
        r.run_us(3_000_000)
        self.assertEqual(len([e for e in r.events("health_warn") if e["data"][0] == 1]), 1, "rate-limited")
        self.assertEqual(r.latch, 0, "warnings only: no latch")
        self.assertEqual(r.state, "hold")


class SoftBoardTransports(unittest.TestCase):
    """The soft board's two host transports (appendix protocol §9.3): a pyserial-shaped port on the
    injected clock, and socket://127.0.0.1:<port> on the wall clock (dev use)."""

    def setUp(self):
        hostbuild.need_compiler(self)

    @staticmethod
    def hello_bytes(nonce):
        from edubotics_boardproto import frame, pack  # noqa: PLC0415
        return b"\x00" + frame.encode_frame(pack("HELLO", {"proto": 1, "host_kind": 1, "session_nonce": nonce}, 0))

    def test_serial_port_on_the_injected_clock(self):
        from edubotics_boardproto import frame, unpack  # noqa: PLC0415
        sb = S.SoftBoard()
        try:
            port = sb.serial(timeout=0.2)
            before = sb.now_us
            port.write(self.hello_bytes(7))
            decoder, names = frame.StreamDecoder(), []
            while not names:
                byte = port.read(1)
                self.assertEqual(len(byte), 1, "the answer comes within the port's timeout")
                names += [unpack(p)[0] for p in decoder.feed(byte)]
            self.assertEqual(names, ["HELLO_ACK"])
            self.assertLess(sb.now_us - before, 200_000, "read ran the board only as long as it took")
        finally:
            sb.close()

    def test_socket_url_on_the_wall_clock(self):
        import socket  # noqa: PLC0415
        import time  # noqa: PLC0415
        from edubotics_boardproto import frame, unpack  # noqa: PLC0415
        sb = S.SoftBoard(fs.v1_arm(clock=fs.RealClock()))
        port = sb.serve_socket()
        with socket.create_connection(("127.0.0.1", port), timeout=2) as conn:
            conn.sendall(self.hello_bytes(9))
            decoder, names, deadline = frame.StreamDecoder(), [], time.monotonic() + 3
            while "HELLO_ACK" not in names and time.monotonic() < deadline:
                names += [unpack(p)[0] for p in decoder.feed(conn.recv(4096))]
        self.assertIn("HELLO_ACK", names)

    def test_two_boards_of_one_process_read_their_own_servos(self):
        """The core keeps the servos' answers in ``static`` memory, as the one bus task of a chip may. Two boards on two threads shared it:
        18 of 6258 readings were the other arm's, and a way home set out from where the other arm lay."""
        import threading  # noqa: PLC0415
        places = {name: [2048 + away] * 6 for name, away in (("one", -300), ("other", 300))}
        boards = {name: S.SoftBoard(fs.v1_arm(present=ticks)) for name, ticks in places.items()}
        wrong, both = [], threading.Barrier(2)

        def runs(name):
            boards[name].advance(200_000)
            both.wait(10)
            for _ in range(3000):
                boards[name].advance(10_000)
                stands = boards[name].view()["goal"]                 # a limp arm's goal is its reading
                if any(abs(a - b) > 20 for a, b in zip(stands, places[name])):
                    wrong.append((name, stands))
        threads = [threading.Thread(target=runs, args=(name,)) for name in boards]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
        self.assertEqual(wrong[:3], [])
        self.assertIsNot(boards["one"].lib, boards["other"].lib)
        held, copies = boards["one"].lib, sum(map(len, S._LIBS.values()))
        boards["one"].close()
        self.assertIsNone(held.whose(), "a closed board gives its copy back")
        third = S.SoftBoard(fs.v1_arm())                     # it takes this one or that of an earlier test's board, collected just now
        self.assertEqual(sum(map(len, S._LIBS.values())), copies, "no more copies than boards at a time")
        for board in (third, boards["other"]):
            board.close()


if __name__ == "__main__":
    unittest.main()
