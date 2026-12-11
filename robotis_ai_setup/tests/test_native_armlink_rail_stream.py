# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The rail's streaming: a message that loses a frame on its way never runs a path the producer did not send
(spec B, B13; review finding AL-1), and the rail reads the board's state as the driver reads its own.

The board takes an APPEND whenever it starts after the last queued point, so with several APPENDs on the way
at once a lost one let the next one join the queue: the board then drove one straight joint-space line across
the missing waypoints. ``LostOnTheWire``: on the soft board, a detour carried by one APPEND, that APPEND lost
once (the client's re-send arrives: the path is the driver's), lost for good (``busy``) and refused
(``time_order``): the arm stops ON the driver's path, through a STOP the rail sends, and the rail reports the
cause — never a straight cut. ``ServoDropsOut``: a servo that protects itself mid-motion (it overheats and
unloads, review finding AL-9): the board latches the torque loss and holds, the rail ends the message.
``OneFrameInFlight``: the same rules against a stand-in client that keeps the board client's motion epochs,
step by step — a message ends ``superseded``, quietly, when another MODE, STOP, TORQUE_OFF or JUMP takes the
board, and the STOP an aborted or superseded message owes is dropped only once a later command took the board
over: a STOP, TORQUE_OFF or MODE HOLD at once, a MODE or JUMP once the board answered it ``ok`` (review findings
AL-R1, AL-R6, AL-R8). ``WhatTheBoardSays``: the JUMP first, the torque of every servo, the pose of a complete reading,
a board restart (review finding AL-10).
"""

from __future__ import annotations

import math
import os
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import rail as R  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import codes, convert  # noqa: E402
from edubotics_devboard import armlink_rig  # noqa: E402

NAMES = list(convert.spec.JOINT_NAMES)
POSE = [0.0, 1.0, 1.0, 0.0, 0.0, 0.5]
CYCLE_US = 10_000
KERNEL = G.ENUMS["kernel_state"]
HOLD_COMMANDED = G.ENUMS["stop_kind"]["hold_commanded"]
LATCH_TORQUE_LOST = 1 << G.BITS["latch"]["servo_torque_lost"]


def detour():
    """300 points at 25 fps (12 s) while joint 2 sweeps on steadily: joint 1 leaves 0 rad only inside the
    third frame (points 120–179), up to 1.0 rad over 0.6 s, held, back down. A straight line across that frame
    keeps joint 1 at 0 rad while joint 2 sweeps on; a stopped arm holds both."""
    out = []
    for i in range(300):
        t = (i + 1) * 0.04
        if 120 <= i <= 179:
            j1 = min(1.0, (i - 120) / 15, (179 - i) / 15)
        else:
            j1 = 0.0
        sec = math.floor(t)
        out.append(([j1, 1.0 + 0.02 * t, 1.0, 0.0, 0.0, 0.5], sec, round((t - sec) * 1e9)))
    return out


def is_append(name, fields):
    return name == "TRAJ" and fields["flags"] & convert.TRAJ_APPEND


class LostOnTheWire(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.rig = armlink_rig.RailRig(POSE)
        self.addCleanup(self.rig.close)
        self.driver = armlink_rig.DriverRail(POSE)
        self.assertEqual(self.driver.receive(NAMES, detour()), "ok")
        self.appends = 0
        self.second = None       # the cmd_id of the message's second APPEND (the detour)

    def run_message(self, change):
        """Send the detour with ``change(fields, sends)`` deciding each transmission of the second APPEND
        (``sends`` counts them from 1): its fields, changed or not, or None to lose it. The JUMP's base."""
        sends = [0]

        def host_filter(name, fields):
            if is_append(name, fields):
                if self.second is None:
                    self.appends += 1
                    if self.appends == 2:
                        self.second = fields["cmd_id"]
                if fields["cmd_id"] == self.second:
                    sends[0] += 1
                    return change(fields, sends[0])
            return fields

        self.rig.port.host_filter = host_filter
        pending = self.rig.rail.submit(NAMES, armlink_rig.rail_message(detour()))
        self.assertTrue(self.rig.run_until(lambda: pending.done))
        self.assertEqual(pending.result.code, "ok")
        base = self.rig.base_of(pending)
        self.rig.run_until(lambda: self.rig.states[-1].fields["board_us"] >= base + 13_000_000, limit_s=60)
        return base

    def received(self, name):
        return [(t, f) for t, n, f, _s in self.rig.sb.host_frames if n == name]

    def assert_follows(self, base, until_us):
        writes = self.rig.goal_writes()
        checked = 0
        for received in self.rig.states:
            board_us = received.fields["board_us"]
            if base <= board_us < until_us:
                written = self.rig.goal_at(board_us + CYCLE_US // 2, writes)
                expected = self.driver.goal(board_us - base)
                self.assertLessEqual(max(abs(a - b) for a, b in zip(written, expected)), 1,
                                     f"tau {board_us - base} µs: board {written}, driver {expected}")
                checked += 1
        return checked

    def assert_stopped_on_the_path(self, base, cause):
        """Never a straight cut: the goals are the driver's up to some cycle and stay where they were from
        there on. The rail reported ``cause`` once and stopped the arm with one STOP HOLD_COMMANDED while the
        queued path still ran; no frame after the lost one ever reached the board."""
        writes = self.rig.goal_writes()
        cycles = [s.fields["board_us"] for s in self.rig.states if base <= s.fields["board_us"] < base + 13_000_000]
        leave = next((b for b in cycles if max(abs(a - e) for a, e in zip(
            self.rig.goal_at(b + CYCLE_US // 2, writes), self.driver.goal(b - base))) > 1), None)
        self.assertIsNotNone(leave, "the arm ran the whole path")
        self.assertGreater(self.assert_follows(base, leave), 10)
        held = self.rig.goal_at(leave - CYCLE_US // 2, writes)
        for t, sid, tick in writes:
            if t >= leave:
                self.assertEqual(tick, held[sid - 1], f"servo {sid} left the driver's path at board µs {leave} "
                                                      f"(tau {leave - base}) and moved on at tau {t - base}")
        self.assertEqual(self.rig.aborts, [cause])
        self.assertEqual(self.rig.rail.last_end, cause)
        stops = self.received("STOP")
        self.assertEqual(len(stops), 1, "one STOP")
        self.assertEqual(stops[0][1]["kind"], HOLD_COMMANDED)
        stop_us = next(s.fields["board_us"] for s in self.rig.states
                       if R.applied(stops[0][1]["cmd_id"], s.fields["last_cmd_id"]))
        self.assertLess(stop_us, base + 4_800_000, "the arm stops while the queued path still runs")
        self.assertLessEqual(stop_us, leave, "on the path until the STOP")
        at_stop = self.rig.goal_at(stop_us - CYCLE_US // 2, writes)
        self.assertEqual([(t, sid, tick) for t, sid, tick in writes if t >= stop_us and tick != at_stop[sid - 1]],
                         [], "held from the STOP on")
        trajs = [f for _t, f in self.received("TRAJ")]
        self.assertEqual([f["cmd_id"] for f in trajs if f["cmd_id"] != self.second],
                         [f["cmd_id"] for f in trajs[:2]], "nothing after the lost frame was sent")

    def test_a_frame_lost_once_is_sent_again_and_the_path_is_the_drivers(self):
        base = self.run_message(lambda fields, sends: None if sends == 1 else fields)
        self.assertGreaterEqual(self.assert_follows(base, base + 12_500_000), 1240)
        self.assertEqual(self.rig.aborts, [])
        self.assertIsNone(self.rig.rail.last_end)
        self.assertEqual(self.received("STOP"), [])

    def test_a_frame_lost_for_good_stops_the_arm_on_the_path(self):
        base = self.run_message(lambda fields, sends: None)
        self.assert_stopped_on_the_path(base, "busy")

    def test_a_refused_frame_stops_the_arm_on_the_path(self):
        def too_early(fields, _sends):
            points = [dict(p) for p in fields["points"]]
            points[0]["t_us"] = 0
            return dict(fields, points=points)

        base = self.run_message(too_early)
        self.assert_stopped_on_the_path(base, "time_order")


class ServoDropsOut(unittest.TestCase):
    def test_a_servo_that_overheats_mid_motion_stops_the_arm(self):
        hostbuild.need_compiler(self)
        rig = armlink_rig.RailRig(POSE)
        self.addCleanup(rig.close)
        # 15 s at 100 points/s: more than the board's queue, so the rail still has APPENDs to send
        message = []
        for i in range(1500):
            t = (i + 1) * 0.01
            sec = math.floor(t)
            message.append(([0.3 * math.sin(t), 1.0 + 0.2 * math.sin(t / 1.5), 1.0, 0.0, 0.0, 0.5], sec,
                            round((t - sec) * 1e9)))
        driver = armlink_rig.DriverRail(POSE)
        self.assertEqual(driver.receive(NAMES, message), "ok")
        pending = rig.rail.submit(NAMES, armlink_rig.rail_message(message))
        self.assertTrue(rig.run_until(lambda: pending.done))
        base = rig.base_of(pending)
        rig.run_until(lambda: rig.states[-1].fields["board_us"] >= base + 3_000_000)
        rig.bus.servo(2).temperature_c = 80          # above Max_Temperature 70: the shoulder unloads
        dropped = rig.states[-1].fields["board_us"]
        rig.run_until(lambda: rig.states[-1].fields["board_us"] >= base + 6_000_000)
        events = [f for _t, n, f, _s in rig.sb.received() if n == "EVENT"
                  and f["code"] == codes.BY_NAME["servo_torque_lost"].value]
        self.assertEqual([e["joint_mask"] for e in events], [0b10], "the shoulder's torque loss, once")
        latched = next(s.fields["board_us"] for s in rig.states if s.fields["latch_mask"] & LATCH_TORQUE_LOST)
        self.assertLessEqual(latched - dropped, 7 * CYCLE_US, "within one health round (a servo per cycle)")
        writes = rig.goal_writes()
        checked = 0
        for received in rig.states:
            board_us = received.fields["board_us"]
            if base <= board_us <= dropped:
                written = rig.goal_at(board_us + CYCLE_US // 2, writes)
                expected = driver.goal(board_us - base)
                self.assertLessEqual(max(abs(a - b) for a, b in zip(written, expected)), 1)
                checked += 1
        self.assertGreater(checked, 290)
        held = rig.goal_at(latched, writes)
        self.assertEqual([(t, sid, tick) for t, sid, tick in writes if t > latched and tick != held[sid - 1]], [],
                         "the arm holds")
        self.assertEqual(rig.aborts, ["torque_off"], "the rail ends the message")
        self.assertEqual([n for _t, n, _f, _s in rig.sb.host_frames if n == "STOP"], [], "nothing moves to stop")


# ── the same rules against a stand-in client ────────────────────────────────
class FakeClient:
    """Answers nothing by itself: a test sets each Pending's result. It keeps the board client's motion epochs as
    ``BoardClient`` does: a MODE, STOP, TORQUE_OFF or JUMP opens a new one (``bc.opens_motion_epoch``) and answers
    every TRAJ of an older one still unanswered ``superseded``; a command given an epoch that is no longer the
    current one is answered ``superseded`` and never sent (it is not in ``sent``). ``before_submit``, when set, runs
    once right before the next ``name`` is submitted (a test's stand-in for another thread)."""

    def __init__(self):
        self.sent = []
        self._next = 1
        self.epoch = 0
        self.before_submit = None

    @property
    def motion_epoch(self):
        return self.epoch

    def submit(self, name, fields=None, epoch=None):
        if self.before_submit is not None and self.before_submit[0] == name:
            hook, self.before_submit = self.before_submit[1], None
            hook()
        fields = dict(fields or {})
        pending = bc.Pending(name, fields, self._next)
        self._next += 1
        if epoch is not None and epoch != self.epoch:
            pending.epoch = epoch
            pending.result = bc.Result("superseded")
            return pending
        if bc.opens_motion_epoch(name, fields):
            self.epoch += 1
            for p in self.sent:
                if p.name == "TRAJ" and p.result is None and p.epoch < self.epoch:
                    p.result = bc.Result("superseded")
        pending.epoch = self.epoch
        self.sent.append(pending)
        return pending

    def motion_taken_over(self, epoch):
        later = [p for p in self.sent if p.epoch > epoch and bc.opens_motion_epoch(p.name, p.fields)]
        if any(bc.priority_kind(p.name, p.fields) or (p.result is not None and p.result.ok) for p in later):
            return True
        if any(p.result is None for p in later):
            return None
        return False

    def frames(self, name="TRAJ"):
        return [p for p in self.sent if p.name == name]


def answer(pending, code="ok"):
    pending.result = bc.Result(code)


def state(last_cmd_id, kernel="moving", queue_free=512, boot_id=1, pos=(2048,) * 6, missed_mask=0,
          torque_mask=R.TORQUE_MASK_ALL):
    fields = {"missed_mask": missed_mask, "pos": list(pos), "torque_mask": torque_mask, "flags": 0, "latch_mask": 0,
              "last_cmd_id": last_cmd_id, "queue_free": queue_free, "kernel_state": KERNEL[kernel]}
    return bc.Received("STATE", fields, 0, boot_id)


class OneFrameInFlight(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.rail = R.Rail(self.client)
        self.aborts = []
        self.rail.on_abort = self.aborts.append
        self.rail.on_state(state(0, kernel="hold"))
        self.message = armlink_rig.rail_message(detour())

    def start(self):
        """Submit the detour, answer its JUMP and let the first APPEND go out; that APPEND."""
        jump = self.rail.submit(NAMES, self.message)
        answer(jump)
        self.rail.on_state(state(jump.cmd_id, queue_free=512 - 60))
        frames = self.client.frames()
        self.assertEqual(len(frames), 2, "the JUMP and one APPEND")
        return frames[1]

    def test_the_next_append_waits_for_the_previous_ones_answer(self):
        first = self.start()
        for _ in range(3):
            self.rail.on_state(state(first.cmd_id - 1, queue_free=452))
        self.assertEqual(len(self.client.frames()), 2, "no second APPEND while the first is unanswered")
        answer(first)
        self.rail.on_state(state(first.cmd_id, queue_free=392))
        self.assertEqual(len(self.client.frames()), 3)

    def test_a_refused_append_while_moving_sends_one_stop_and_reports(self):
        first = self.start()
        answer(first, "time_order")
        self.rail.on_state(state(first.cmd_id))
        stops = self.client.frames("STOP")
        self.assertEqual([p.fields for p in stops], [{"kind": HOLD_COMMANDED}])
        self.assertEqual(self.aborts, ["time_order"])
        self.assertEqual(self.rail.stats["aborted"], 1)
        for _ in range(3):
            self.rail.on_state(state(first.cmd_id))
        self.assertEqual(len(self.client.frames("STOP")), 1, "not again while it is on its way")
        answer(stops[0])
        for _ in range(3):
            self.rail.on_state(state(stops[0].cmd_id))
        self.assertEqual(len(self.client.frames("STOP")), 1, "an answered STOP is not sent again")
        self.assertEqual(len(self.client.frames()), 2, "nothing more of the message")
        self.assertEqual(self.aborts, ["time_order"])

    def test_a_stop_answered_busy_is_sent_again_while_the_board_moves(self):
        first = self.start()
        answer(first, "busy")
        self.rail.on_state(state(first.cmd_id - 1))
        answer(self.client.frames("STOP")[0], "busy")
        self.rail.on_state(state(first.cmd_id - 1))
        self.assertEqual(len(self.client.frames("STOP")), 2)
        answer(self.client.frames("STOP")[1], "busy")
        self.rail.on_state(state(first.cmd_id - 1, kernel="hold"))
        self.rail.on_state(state(first.cmd_id - 1, kernel="hold"))
        self.assertEqual(len(self.client.frames("STOP")), 2, "nothing to stop once the board holds")
        self.assertEqual(self.aborts, ["busy"])

    def test_no_stop_unless_the_board_moves(self):
        # A board in TELEOP or SETPOINT refuses an APPEND bad_mode — and a STOP there would end that mode.
        for kernel in ("hold", "teleop", "setpoint", "limp"):
            with self.subTest(kernel):
                self.setUp()
                first = self.start()
                answer(first, "bad_mode")
                self.rail.on_state(state(first.cmd_id, kernel=kernel))
                self.assertEqual(self.client.frames("STOP"), [])
                self.assertEqual(self.aborts, ["bad_mode"])

    def test_a_new_message_takes_the_owed_stop_over_once_its_jump_is_answered_ok(self):
        # A new message's JUMP is a motion command like any other (AL-R8): the STOP the aborted message owes waits
        # for its answer, is dropped when the board takes it (its queue replaced), and is still sent when the
        # board refuses it and runs on.
        for code, stops in (("ok", 1), ("time_order", 2)):
            with self.subTest(jump=code):
                self.setUp()
                self.owe_a_stop()
                jump = self.rail.submit(NAMES, self.message)
                self.rail.on_state(state(jump.cmd_id - 1))
                self.assertEqual(len(self.client.frames("STOP")), 1, "nothing while the JUMP is unanswered")
                self.assertIs(self.client.sent[-1], jump)
                answer(jump, code)
                for _ in range(3):
                    self.rail.on_state(state(jump.cmd_id - 1))
                self.assertEqual(len(self.client.frames("STOP")), stops)

    def owe_a_stop(self):
        """Abort the detour with a busy APPEND and answer its STOP busy too: the rail owes it again."""
        first = self.start()
        answer(first, "busy")
        self.rail.on_state(state(first.cmd_id - 1))
        answer(self.client.frames("STOP")[0], "busy")
        return first

    def test_a_command_submitted_after_the_abort_cancels_the_stop_still_owed(self):
        # AL-R1: the board's queue ran out and the engine started TELEOP; the rail's newest STATE is one cycle
        # old and still says MOVING. A STOP sent now would land after the MODE and end the teleop at once. A STOP,
        # TORQUE_OFF or MODE HOLD stops the board itself; a MODE or JUMP takes it over once answered ok (AL-R8).
        for name, fields in (("MODE", {"mode": G.MODE_TELEOP}), ("MODE", {"mode": G.MODE_SETPOINT}),
                             ("MODE", {"mode": G.MODE_HOLD}), ("STOP", {"kind": HOLD_COMMANDED}), ("TORQUE_OFF", {}),
                             ("TRAJ", {"flags": 0})):
            with self.subTest(name=name, fields=fields):
                self.setUp()
                first = self.owe_a_stop()
                engine = self.client.submit(name, fields)
                for _ in range(3):
                    self.rail.on_state(state(first.cmd_id - 1))
                answer(engine)
                for _ in range(3):
                    self.rail.on_state(state(first.cmd_id - 1))
                after = self.client.sent[self.client.sent.index(engine) + 1:]
                self.assertEqual([p.name for p in after], [], "nothing of the rail after the engine's command")

    def test_a_mode_the_board_refuses_leaves_the_stop_owed(self):
        # AL-R8: the board, still running the aborted message, refuses the engine's MODE bad_mode; nobody else
        # stops it, so the rail still does.
        for name, fields in (("MODE", {"mode": G.MODE_TELEOP}), ("TRAJ", {"flags": 0})):
            with self.subTest(name=name):
                self.setUp()
                first = self.owe_a_stop()
                engine = self.client.submit(name, fields)
                self.rail.on_state(state(first.cmd_id - 1))
                self.assertEqual(self.client.sent[-1], engine, "nothing while its answer is outstanding")
                answer(engine, "bad_mode" if name == "MODE" else "busy")
                self.rail.on_state(state(first.cmd_id - 1))
                self.assertEqual([(p.name, p.fields) for p in self.client.sent[self.client.sent.index(engine) + 1:]],
                                 [("STOP", {"kind": HOLD_COMMANDED})])

    def test_a_message_another_command_supersedes_ends_quietly(self):
        # AL-R6: the engine's command takes the board while the rail streams. Its frame in flight is answered
        # superseded; nothing more of the message, no abort reported, and a STOP only if nobody took over.
        for name, fields, stop_owed in (("STOP", {"kind": HOLD_COMMANDED}, False), ("TORQUE_OFF", {}, False),
                                        ("MODE", {"mode": G.MODE_HOLD}, False), ("TRAJ", {"flags": 0}, False),
                                        ("MODE", {"mode": G.MODE_TELEOP}, True)):
            with self.subTest(name=name, fields=fields):
                self.setUp()
                first = self.start()
                engine = self.client.submit(name, fields)
                self.assertEqual(first.result.code, "superseded")
                answer(first, "ok")                # a late answer of the frame in flight: ignored
                answer(engine, "bad_mode" if stop_owed else "ok")
                for _ in range(3):
                    self.rail.on_state(state(first.cmd_id))
                self.assertEqual(self.aborts, [])
                self.assertEqual(self.rail.last_end, "superseded")
                self.assertEqual(self.rail.stats["superseded"], 1)
                after = [p.name for p in self.client.sent[self.client.sent.index(engine) + 1:]]
                self.assertEqual(after, ["STOP"] if stop_owed else [])

    def test_the_rails_stop_is_written_only_while_its_epoch_is_current(self):
        # The rail decides on a STOP and the engine's MODE opens a new epoch an instant before the STOP is handed
        # over: the client answers that STOP superseded and never writes it; the rail decides again — waits for
        # the MODE's answer, and stops the arm if the board refused it.
        first = self.owe_a_stop()
        engine = []
        self.client.before_submit = ("STOP", lambda: engine.append(self.client.submit("MODE", {"mode": G.MODE_TELEOP})))
        self.rail.on_state(state(first.cmd_id - 1))
        self.assertEqual(self.client.sent[-1], engine[0], "the STOP was never written")
        self.rail.on_state(state(first.cmd_id - 1))
        self.assertEqual(self.client.sent[-1], engine[0], "nothing while the MODE is unanswered")
        answer(engine[0], "bad_mode")
        self.rail.on_state(state(first.cmd_id - 1))
        self.assertEqual([p.name for p in self.client.sent[self.client.sent.index(engine[0]) + 1:]], ["STOP"])

    def test_a_command_submitted_before_the_abort_is_seen_owes_no_stop(self):
        # The same race one step earlier: the engine's MODE goes out after the lost frame but before the STATE
        # that lets the rail see the loss. The engine commands the board now; the rail owes it no STOP.
        first = self.start()
        answer(first, "busy")
        engine = self.client.submit("MODE", {"mode": G.MODE_TELEOP})
        for _ in range(3):
            self.rail.on_state(state(first.cmd_id - 1))
        self.assertEqual(self.aborts, ["busy"], "the abort is still reported")
        self.assertEqual([p.name for p in self.client.sent[self.client.sent.index(engine) + 1:]], [])

    def test_commands_before_the_message_leave_its_stop_owed(self):
        # Only a command after the frame that aborted counts: the engine's STOP and MODE before the message.
        for lost in ("append", "jump"):
            with self.subTest(lost):
                self.setUp()
                self.client.submit("STOP", {"kind": HOLD_COMMANDED})
                self.client.submit("MODE", {"mode": G.MODE_HOLD})
                if lost == "append":
                    first = self.start()
                    answer(first, "busy")
                else:
                    first = self.rail.submit(NAMES, self.message)
                    answer(first, "busy")
                self.rail.on_state(state(first.cmd_id - 1))
                self.assertEqual([p.fields for p in self.client.frames("STOP")[1:]], [{"kind": HOLD_COMMANDED}])

    def test_other_commands_leave_the_stop_owed(self):
        first = self.owe_a_stop()
        self.client.submit("CONFIG", {"key": 1, "value": 500})
        self.client.submit("ENERGISE", {})
        self.rail.on_state(state(first.cmd_id - 1))
        self.assertEqual(len(self.client.frames("STOP")), 2, "still owed: sent again")

    def test_a_jump_the_board_refuses_ends_the_message_without_a_stop(self):
        jump = self.rail.submit(NAMES, self.message)
        answer(jump, "link_stale")
        self.rail.on_state(state(jump.cmd_id))
        self.assertEqual(self.client.frames("STOP"), [])
        self.assertEqual(self.aborts, [], "its Pending answers the refusal")
        self.assertEqual(len(self.client.frames()), 1)
        self.assertEqual(self.rail.last_end, "link_stale")

    def test_a_jump_answered_busy_is_aborted(self):
        # Whether the board took it is unknown: the board may be running it, or the previous message.
        jump = self.rail.submit(NAMES, self.message)
        answer(jump, "busy")
        self.rail.on_state(state(jump.cmd_id - 1))
        self.assertEqual(len(self.client.frames("STOP")), 1)
        self.assertEqual(self.aborts, ["busy"])
        self.assertEqual(len(self.client.frames()), 1)


class WhatTheBoardSays(unittest.TestCase):
    def setUp(self):
        self.client = FakeClient()
        self.rail = R.Rail(self.client)
        self.aborts = []
        self.rail.on_abort = self.aborts.append

    def test_no_append_before_the_jump_is_acked_even_when_a_state_reflects_it(self):
        # The STATE that already counts the JUMP can arrive before its ACK; the ACK then refuses it.
        self.rail.on_state(state(0, kernel="hold"))
        jump = self.rail.submit(NAMES, armlink_rig.rail_message(detour()))
        self.rail.on_state(state(jump.cmd_id, kernel="hold", queue_free=512))
        self.assertEqual(len(self.client.frames()), 1, "nothing behind an unanswered JUMP")
        answer(jump, "torque_off")
        for _ in range(3):
            self.rail.on_state(state(jump.cmd_id, kernel="hold"))
        self.assertEqual(len(self.client.frames()), 1, "nothing behind a refused one")

    def test_torque_on_means_every_servo(self):
        for mask in (0, 0b111110, 0b011111, 0b000001):
            with self.subTest(mask=bin(mask)):
                rail = R.Rail(FakeClient())
                rail.on_state(state(0, kernel="hold", torque_mask=mask))
                self.assertEqual(rail.submit(NAMES, armlink_rig.rail_message(detour())).result.code, "torque_off")

    def test_an_incomplete_reading_does_not_move_the_pose_unnamed_joints_are_filled_from(self):
        full = [2100, 2700, 2600, 2000, 2048, 2300]
        partial = [2100, 3000, 2600, 2000, 2048, 2300]       # servo 2 was missed: its reading is not one
        self.rail.on_state(state(0, kernel="hold", pos=full))
        self.rail.on_state(state(0, kernel="hold", pos=partial, missed_mask=0b10))
        jump = self.rail.submit(["joint1"], [(0.5, [0.2])])
        expected = convert.waypoint_ticks(
            [0.2] + [convert.tick_to_rad(t, sign) for t, sign in zip(full[1:], convert.JOINT_SIGNS[1:])])
        self.assertEqual(jump.fields["points"][-1]["tick"], expected)

    def test_a_board_restart_ends_the_message_quietly(self):
        # The board's queue is gone and its own EVENT says why: nothing more is sent, nothing is reported.
        self.rail.on_state(state(0, kernel="hold"))
        jump = self.rail.submit(NAMES, armlink_rig.rail_message(detour()))
        answer(jump)
        self.rail.on_state(state(jump.cmd_id, queue_free=452))
        answer(self.client.frames()[1])
        self.rail.on_state(state(0, kernel="hold", queue_free=512, boot_id=2))
        for _ in range(3):
            self.rail.on_state(state(0, kernel="hold", queue_free=512, boot_id=2))
        self.assertEqual(len(self.client.frames()), 2)
        self.assertEqual((self.rail.last_end, self.aborts, self.client.frames("STOP")), ("boot", [], []))


if __name__ == "__main__":
    unittest.main()
