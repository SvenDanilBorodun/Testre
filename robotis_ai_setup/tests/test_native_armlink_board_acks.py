# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""ACK deadlines, re-sends and the session boundary of the board client (spec B, B13a acceptance 2; FX-A3,
FX-C14; appendix protocol §2, §3.4).

Against the soft board on the injected clock. ``SoftBoard.answer_late`` holds back every ACK of one
command (re-sends included) on the link — the board applies and answers it as always, only the answer
reaches the host late, or never. ``host_frames`` is the board's log of every frame it received.
"""

from __future__ import annotations

import os
import sys
import unittest
from fractions import Fraction

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402

MS = 1_000_000
READ_MS = READ_TIMEOUT_S * 1000          # a timer fires on the first read after its deadline
MAX_PUMPS = 100_000                      # far more than any test needs: beyond it the client is stuck in time
LINK_TIMEOUT = G.CONFIG_KEY_LINK_TIMEOUT_MS
HOME = [2048, 2465, 2465, 2048, 2048, 2635]


class AckCase(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.sb = S.SoftBoard()
        self.addCleanup(self.sb.close)
        self.clock = self.sb.host_clock()
        self.links = []
        self.client = bc.BoardClient(Transport(self.sb.serial(timeout=READ_TIMEOUT_S), self.clock),
                                     clock=self.clock, on_link_state=lambda s, c: self.links.append((s, c)))
        self.assertEqual(self.client.connect().code, "ok")
        self.beating = False                     # True: a heartbeat every 50 ms, as the engine relays them
        self.next_beat = 0
        self.run_until(lambda: self.client._stops)      # an order names the stops a STATE told of

    def step(self):
        if self.beating and self.clock.monotonic_ns() >= self.next_beat:
            self.client.heartbeat()
            self.next_beat = self.clock.monotonic_ns() + 50 * MS
        self.client.pump()

    def energise(self):
        self.beating = True
        p = self.client.submit("ENERGISE")
        self.wait(p)
        self.assertEqual(p.result.code, "ok")
        self.run_for(0.05)

    def now_ms(self):
        # exact (a Fraction): a float difference of two absolute times can land a hair under a bound
        return Fraction(self.clock.monotonic_ns(), MS)

    def wait(self, pending, limit_s=5.0):
        end = self.clock.monotonic_ns() + int(limit_s * 1e9)
        for _ in range(MAX_PUMPS):
            if pending.done:
                return self.now_ms()
            self.assertLess(self.clock.monotonic_ns(), end, "no answer at all")
            self.step()
        self.fail("the client loops without simulated time moving")

    def run_for(self, seconds):
        end = self.clock.monotonic_ns() + int(seconds * 1e9)
        self.run_until(lambda: self.clock.monotonic_ns() >= end, seconds + 1.0)

    def run_until(self, done, limit_s=5.0):
        end = self.clock.monotonic_ns() + int(limit_s * 1e9)
        for _ in range(MAX_PUMPS):
            if done():
                return
            self.assertLess(self.clock.monotonic_ns(), end, "did not happen in time")
            self.step()
        self.fail("the client loops without simulated time moving")

    def sent(self, name, cmd_id=None):
        """[(sim ms, fields)] of every ``name`` frame the board received (of ``cmd_id`` when given)."""
        return [(Fraction(s, 1000), f) for _t, n, f, s in self.sb.host_frames
                if n == name and (cmd_id is None or f.get("cmd_id") == cmd_id)]

    def board_acks(self, cmd_id):
        return [f for _t, n, f, _s in self.sb.received() if n == "ACK" and f["cmd_id"] == cmd_id]

    def assert_spaced(self, times, gap_ms):
        """Each wait is twice the last."""
        for a, b in zip(times, times[1:]):
            self.assertGreaterEqual(b - a, gap_ms)
            self.assertLess(b - a, gap_ms + READ_MS)
            gap_ms *= 2


class Deadlines(AckCase):
    def test_dfu_data_acked_after_900_ms_is_on_time(self):
        self.sb.answer_late("DFU_DATA", 900_000)
        t0 = self.now_ms()
        p = self.client.submit("DFU_DATA", {"offset": 0, "data": bytes(512)})
        t1 = self.wait(p)
        self.assertEqual(len(self.sent("DFU_DATA", p.cmd_id)), 1, "the 1 s class: no re-send before 1 s")
        # the board's own answer (this soft board has no update path yet: B10)
        self.assertEqual(p.result.code, "not_in_variant")
        self.assertGreaterEqual(t1 - t0, 900)
        self.assertLess(t1 - t0, 1000)
        self.assertEqual(self.client.link_state, "ok")

    def test_dfu_data_answered_after_its_deadline_is_re_sent_once_and_accepted_on_the_late_ack(self):
        deadline = G.ACK_RULES["DFU_DATA"]["deadline_ms"]
        self.sb.answer_late("DFU_DATA", (deadline + 100) * 1000)
        t0 = self.now_ms()
        p = self.client.submit("DFU_DATA", {"offset": 0, "data": bytes(512)})
        t1 = self.wait(p)
        times = [t for t, _f in self.sent("DFU_DATA", p.cmd_id)]
        self.assertEqual(len(times), 2, "the flash class re-sends once")
        self.assert_spaced(times, deadline)
        self.assertEqual(p.result.code, "not_in_variant")
        self.assertGreaterEqual(t1 - t0, deadline + 100)
        self.assertLess(t1 - t0, deadline + 200)

    def test_a_ram_command_is_waited_for_as_long_as_the_board_waits_for_us(self):
        """Up to T_LINK: the answer of 0.9 s later is the answer; after 1 s the board has stopped the arm by itself."""
        for late_ms, code in ((900, "torque_off"), (1_100, "busy")):
            with self.subTest(late_ms=late_ms):
                self.sb.answer_late("STOP", late_ms * 1000)
                t0 = self.now_ms()
                p = self.client.submit("STOP", {"kind": 1})
                self.wait(p)
                self.assertEqual(p.result.code, code)
                times = [t for t, _f in self.sent("STOP", p.cmd_id)]
                self.assertEqual(len(times), 4)
                self.assert_spaced(times, 100)
                self.assertLess(self.now_ms() - t0, 1000 + 2 * READ_MS)
                self.assertEqual(self.client.link_state, "ok" if code != "busy" else "connecting")


class LateAndLost(AckCase):
    def test_config_answered_150_ms_late_is_re_sent_once_and_accepted_on_the_late_ack(self):
        self.sb.answer_late("CONFIG", 150_000)
        t0 = self.now_ms()
        late = self.client.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 800})
        tighter = self.client.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 500})
        t1 = self.wait(late)
        self.assertEqual(late.result.code, "ok")
        self.assertEqual(tighter.result.code, "ok")
        self.assertGreaterEqual(t1 - t0, 150, "accepted on the late ACK")
        self.assertLess(t1 - t0, 200, "before a second re-send was due")
        times = [t for t, _f in self.sent("CONFIG", late.cmd_id)]
        self.assertEqual(len(times), 2, "re-sent once, with the same cmd_id")
        self.assert_spaced(times, 100)
        self.assertEqual(len(self.sent("CONFIG", tighter.cmd_id)), 1)
        self.assertEqual(self.client.stats()["resends"], 1)
        # The board re-ACKed the duplicate with the stored result: re-applied, 800 after 500 would have
        # been refused config_loosen.
        self.run_for(0.2)
        self.assertEqual([a["result"] for a in self.board_acks(late.cmd_id)], [0, 0])
        self.assertEqual(self.client.stats()["stale_acks"], 1, "the re-ACK after the answer is ignored")
        self.assertEqual(self.client.link_state, "ok")

    def test_config_never_answered_is_sent_four_times_then_busy(self):
        self.sb.answer_late("CONFIG", None)
        t0 = self.now_ms()
        p = self.client.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 800})
        t1 = self.wait(p)
        times = [t for t, _f in self.sent("CONFIG", p.cmd_id)]
        self.assertEqual(len(times), 4, "at 0, 100, 300 and 700 ms")
        self.assert_spaced(times, 100)
        self.assertEqual(p.result.code, "busy")
        self.assertGreaterEqual(t1 - t0, 1000)
        self.assertLess(t1 - t0, 1000 + 2 * READ_MS)
        # the link dropped to connecting, and the client said HELLO again
        self.assertIn(("connecting", "busy"), self.links)
        self.run_for(0.5)
        self.assertEqual(self.client.link_state, "ok")
        hellos = [t for t, _f in self.sent("HELLO")]
        self.assertEqual(len(hellos), 2)
        self.assertGreater(hellos[1], times[-1])

    def test_after_a_forced_re_hello_the_unacknowledged_traj_is_busy_and_never_sent_again(self):
        self.beating = True                      # a TRAJ goes out only after a heartbeat of its session
        self.run_for(0.06)
        self.sb.answer_late("CONFIG", None)
        self.sb.answer_late("TRAJ", None)
        config = self.client.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 800})
        self.run_for(0.05)
        traj = self.client.submit("TRAJ", {"flags": 0, "purpose": 0, "start_at_us": 0,
                                           "points": [{"t_us": 100_000, "tick": HOME}]})
        self.wait(config)
        self.assertEqual(config.result.code, "busy")
        self.assertTrue(traj.done, "the CONFIG's spent budget forced the re-HELLO before the TRAJ's own ran out")
        self.assertEqual(traj.result.code, "busy")
        self.run_for(1.0)
        hellos = [t for t, _f in self.sent("HELLO")]
        traj_sends = [t for t, _f in self.sent("TRAJ", traj.cmd_id)]
        self.assertGreaterEqual(len(traj_sends), 1)
        self.assertEqual([t for t in traj_sends if t > hellos[1]], [], "never sent in the new session")
        self.assertEqual([t for t, _f in self.sent("TRAJ") if t > hellos[1]], [])
        self.assertEqual(len(hellos), 2)
        self.assertEqual(self.client.link_state, "ok")


class InFlightWindow(AckCase):
    """Review FW-1: the board remembers the last 16 command ids (fewer than its queue plus one refusal on
    boards before the fix); a re-send is safe only while its id is still remembered."""

    def test_a_burst_never_outruns_the_boards_command_memory(self):
        self.energise()
        self.sb.answer_late("TRAJ", 150_000)        # its ACK comes late: re-sent at 100 ms
        start = list(HOME)
        end = list(HOME)
        end[0] += 300
        traj = self.client.submit("TRAJ", {"flags": 0, "purpose": 0, "start_at_us": 0,
                                           "points": [{"t_us": 0, "tick": start}, {"t_us": 1_000_000, "tick": end}]})
        burst = [self.client.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 1000}) for _ in range(16)]
        mark = len(self.sb.received())
        self.wait(traj)
        self.run_until(lambda: all(p.done for p in burst))
        self.run_for(0.3)
        self.assertEqual(traj.result.code, "ok")
        self.assertEqual([p.result.code for p in burst], ["ok"] * 16, "never refused busy by a full queue")
        sends = [t for t, _f in self.sent("TRAJ", traj.cmd_id)]
        self.assertEqual(len(sends), 2, "re-sent once")
        between = {f["cmd_id"] for t, f in self.sent("CONFIG") if sends[0] <= t <= sends[-1]}
        self.assertLessEqual(len(between), bc.CMD_WINDOW - 1)
        self.assertLess(bc.CMD_WINDOW, 16, "inside even the old board's 16-id memory")
        goals = [f["goal"][0] for _t, n, f, _s in self.sb.received()[mark:] if n == "STATE"]
        self.assertGreater(goals[-1], HOME[0] + 100)
        self.assertEqual(goals, sorted(goals), "the JUMP ran once: joint 1's goal never fell back")


    def test_commands_waiting_for_the_window_end_busy_with_the_session(self):
        self.sb.answer_late("CONFIG", None)        # the first is never answered: the window stays shut
        burst = [self.client.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 1000}) for _ in range(bc.CMD_WINDOW + 2)]
        self.wait(burst[0])
        self.assertEqual(burst[0].result.code, "busy")
        self.assertTrue(all(p.done for p in burst), "every command of the session is answered")
        waited = burst[bc.CMD_WINDOW:]
        self.assertEqual([p.result.code for p in waited], ["busy", "busy"])
        self.assertEqual([f for _t, f in self.sent("CONFIG") if f["cmd_id"] in {p.cmd_id for p in waited}], [],
                         "never sent: outside the window while the first waited")


class MotionWaitsForTheHeartbeat(AckCase):
    """Review AL-2: the board refuses TRAJ and MODE teleop/setpoint ``link_stale`` until a heartbeat of the
    session arrived, so the client holds them until it has sent one."""

    def traj(self, joint1=60):
        end = list(HOME)
        end[0] += joint1
        return self.client.submit("TRAJ", {"flags": 0, "purpose": 0, "start_at_us": 0,
                                           "points": [{"t_us": 200_000, "tick": end}]})

    def hello_times(self):
        return [t for t, _f in self.sent("HELLO")]

    def test_after_a_re_hello_a_traj_waits_for_the_sessions_first_heartbeat(self):
        self.energise()
        self.sb.answer_late("STOP", None)          # never answered: its spent budget forces a re-HELLO
        self.client.submit("STOP", {"kind": 1})
        self.run_until(lambda: self.client.stats()["sessions"] == 2 and self.client.link_state == "ok")
        self.beating = False
        traj = self.traj()                         # the rail's next frame, right after the new session
        self.run_for(0.03)
        new_hello = self.hello_times()[-1]
        self.assertEqual([t for t, _f in self.sent("TRAJ") if t > new_hello], [], "held, not sent")
        self.assertFalse(traj.done)
        self.client.heartbeat()
        self.assertEqual(len(self.sent("TRAJ", traj.cmd_id)), 1, "released with the heartbeat, not a read later")
        self.wait(traj)
        self.assertEqual(traj.result.code, "ok")
        beat = min(t for t, _f in self.sent("HEARTBEAT") if t > new_hello)
        self.assertGreaterEqual(self.sent("TRAJ", traj.cmd_id)[0][0], beat)

    def test_a_traj_with_no_heartbeat_at_all_is_answered_link_stale_and_never_sent(self):
        traj = self.traj()
        self.run_for(bc.MOTION_HOLD_S + 0.1)
        self.assertEqual(traj.result.code, "link_stale")
        self.assertEqual(self.sent("TRAJ"), [])

    def test_a_mode_setpoint_waits_too_and_mode_hold_does_not(self):
        hold = self.client.submit("MODE", {"mode": G.MODE_HOLD})
        setpoint = self.client.submit("MODE", {"mode": G.MODE_SETPOINT})
        self.run_for(0.03)
        self.assertTrue(hold.done)
        self.assertEqual([f["mode"] for _t, f in self.sent("MODE")], [G.MODE_HOLD])
        self.assertFalse(setpoint.done)

    def test_a_command_queued_behind_a_held_traj_ends_it_busy(self):
        # Review N5: nothing overtakes a held motion command, so the one behind it ends it instead of waiting.
        for name, fields in (("CONFIG", {"key": LINK_TIMEOUT, "value": 900}), ("ENERGISE", {})):
            with self.subTest(name=name):
                self.setUp()
                traj = self.traj()
                behind = self.client.submit(name, dict(fields))
                self.assertEqual(traj.result.code, "busy", "ended, never sent after the command behind it")
                self.assertEqual(len(self.sent(name, behind.cmd_id)), 1, "written at once, not after the hold")
                self.client.heartbeat()
                self.run_for(0.05)
                self.assertEqual(self.sent("TRAJ"), [])

    def test_a_stop_while_a_traj_waits_supersedes_the_traj(self):
        traj = self.traj()
        stop = self.client.submit("STOP", {"kind": 1})
        self.assertEqual(traj.result.code, "superseded", "never sent after the stop that followed it")
        self.wait(stop)
        self.client.heartbeat()
        self.run_for(0.05)
        self.assertEqual(self.sent("TRAJ"), [])
        self.assertEqual(len(self.sent("STOP", stop.cmd_id)), 1)

    def test_torque_off_never_waits_for_a_heartbeat(self):
        p = self.client.submit("TORQUE_OFF", {"mask": 0x3F})
        self.wait(p)
        self.assertEqual(len(self.sent("TORQUE_OFF", p.cmd_id)), 1)
        self.assertEqual(self.sent("HEARTBEAT"), [])


class CommandIds(AckCase):
    def test_ids_are_unique_and_never_zero(self):
        a = self.client.submit("STOP", {"kind": 1})
        b = self.client.submit("STOP", {"kind": 1})
        self.assertNotEqual(a.cmd_id, 0)
        self.assertEqual(b.cmd_id, a.cmd_id + 1)
        for p in (a, b):
            self.wait(p)
            self.assertEqual(p.result.code, "torque_off", "the board's own answer (the arm is limp)")

    def test_the_counter_wraps_past_zero(self):
        self.client._next_cmd_id = 0xFFFFFFFE
        ids = [self.client.submit("STOP", {"kind": 1}).cmd_id for _ in range(3)]
        self.assertEqual(ids, [0xFFFFFFFE, 0xFFFFFFFF, 1])

    def test_a_reply_frame_rides_on_its_command(self):
        self.run_for(0.1)
        p = self.client.submit("DIAG_STATE_RING", {"from_index": 0, "count": 3})
        self.wait(p)
        self.assertEqual(p.result.code, "ok")
        self.assertEqual(p.result.detail, len(p.result.replies))
        self.assertTrue(p.result.replies)
        self.assertTrue(all(name == "DIAG_STATE_RING_ITEM" for name, _f in p.result.replies))

    def test_no_session_answers_busy_at_once_and_sends_nothing(self):
        self.client.close()
        before = len(self.sb.host_frames)
        p = self.client.submit("STOP", {"kind": 1})
        self.assertEqual(p.result.code, "busy")
        self.assertEqual(len(self.sb.host_frames), before)


if __name__ == "__main__":
    unittest.main()
