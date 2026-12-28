# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A rail message yields to any other motion command, on the soft board (spec B, B13; review findings AL-R6,
AL-R7, AL-R8, and AL-R1's leaks).

The board client opens a new motion epoch for every MODE, STOP, TORQUE_OFF and JUMP from any caller; a rail
frame of an older epoch is never written or sent again and its late answer is ignored, so the rail's message ends
``superseded``: no abort reported (no false ``traj_aborted`` after the student's own Stopp), and the STOP an
aborted or superseded message owes is dropped only once a later command took the board over (a STOP, TORQUE_OFF
or MODE HOLD at once; a MODE or JUMP when the board answered it ``ok``). Mid-stream, with each of the engine's
STOP (both kinds), TORQUE_OFF, MODE HOLD, a foreign JUMP and a MODE the board refuses: no rail frame reaches the
board after the engine's command, and the arm follows the engine. The arbitration lives in the client, so an
engine that holds ``submit`` from before the rail existed and a second rail on the same client are arbitrated
too.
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
from edubotics_boardproto import convert, frame, unpack  # noqa: E402
from edubotics_devboard import armlink_rig  # noqa: E402

NAMES = list(convert.spec.JOINT_NAMES)
POSE = [0.0, 1.0, 1.0, 0.0, 0.0, 0.5]
OTHER = [0.6, 1.3, 1.2, -0.3, 0.2, 0.4]
HOLD_COMMANDED = G.ENUMS["stop_kind"]["hold_commanded"]
PATH_DECEL = G.ENUMS["stop_kind"]["path_decel"]
ENGINE_STOPS = (("STOP HOLD_COMMANDED", "STOP", {"kind": HOLD_COMMANDED}),
                ("STOP PATH_DECEL", "STOP", {"kind": PATH_DECEL}),
                ("TORQUE_OFF", "TORQUE_OFF", {"mask": 0x3F}), ("MODE HOLD", "MODE", {"mode": G.MODE_HOLD}))


def long_message(n=3000):
    """A slow sweep of joints 1 and 2 over n points at 25 fps (120 s for 3000)."""
    out = []
    for i in range(n):
        t = (i + 1) * 0.04
        sec = math.floor(t)
        out.append(([0.2 * math.sin(t / 3), 1.0 + 0.1 * math.sin(t / 5), 1.0, 0.0, 0.0, 0.5], sec,
                    round((t - sec) * 1e9)))
    return out


def lose(port, name, armed):
    """``port.write`` loses every ``name`` frame while ``armed["on"]`` (``armed["once"]``: only the first);
    ``armed["lost"]`` counts them."""
    orig, decoder = port.write, frame.StreamDecoder()
    armed.setdefault("lost", 0)

    def write(data):
        out = bytearray()
        for packet in decoder.feed(bytes(data)):
            if armed["on"] and unpack(packet)[0] == name:
                armed["lost"] += 1
                armed["on"] = not armed.get("once", False)
                continue
            out += frame.encode_frame(packet)
        if out:
            orig(bytes(out))
        return len(data)

    port.write = write


class Streaming(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.rig = armlink_rig.RailRig(POSE)
        self.addCleanup(self.rig.close)

    def stream(self, seconds=1.5):
        """The long message, streamed for ``seconds`` of board time; its JUMP's Pending."""
        pending = self.rig.rail.submit(NAMES, armlink_rig.rail_message(long_message()))
        self.assertTrue(self.rig.run_until(lambda: pending.done))
        self.assertEqual(pending.result.code, "ok")
        base = self.rig.base_of(pending)
        self.rig.run_until(lambda: self.rig.states[-1].fields["board_us"] >= base + int(seconds * 1e6), limit_s=10)
        return pending

    def frames_after(self, mark, name="TRAJ"):
        return [f for _t, n, f, _s in self.rig.sb.host_frames[mark:] if n == name]

    def moving_until(self):
        """The board time of the newest STATE that says MOVING or STOPPING."""
        return max((s.fields["board_us"] for s in self.rig.states if s.fields["kernel_state"] in R._MOVING),
                   default=None)


class TheEngineTakesTheBoard(Streaming):
    def test_the_engines_stop_ends_the_message_quietly(self):
        for label, name, fields in ENGINE_STOPS:
            with self.subTest(label):
                self.setUp()
                self.stream()
                mark = len(self.rig.sb.host_frames)
                engine = self.rig.client.submit(name, dict(fields))
                self.assertTrue(self.rig.run_until(lambda: engine.done))
                self.assertEqual(engine.result.code, "ok")
                self.rig.run_for(3.0)
                after = [n for _t, n, _f, _s in self.rig.sb.host_frames[mark:] if n in ("TRAJ", "STOP")]
                self.assertEqual(after, [name] if name == "STOP" else [], "no rail frame and no rail STOP after it")
                self.assertEqual(self.rig.aborts, [], "nothing to report: the student's own Stopp")
                self.assertEqual(self.rig.rail.last_end, "superseded")

    def test_a_foreign_jump_ends_the_message_and_the_arm_holds_at_its_end(self):
        self.stream()
        here = self.rig.rail._measured
        glide = [(here, 0.0)] + [([a + (b - a) * k / 50 for a, b in zip(here, OTHER)], k * 0.02) for k in range(1, 51)]
        frames = convert.traj_frames(R.plan(glide))
        self.assertEqual(len(frames), 1)
        mark = len(self.rig.sb.host_frames)
        other = self.rig.client.submit("TRAJ", frames[0])
        self.assertTrue(self.rig.run_until(lambda: other.done))
        self.assertEqual(other.result.code, "ok")
        base = self.rig.base_of(other)
        self.rig.run_for(12.0)
        self.assertEqual([f["cmd_id"] for f in self.frames_after(mark)], [other.cmd_id], "nothing of the rail")
        end = [max(128, min(3967, v)) for v in R.plan(glide)[-1][1]]
        writes = self.rig.goal_writes()
        checked = 0
        for s in self.rig.states:
            board_us = s.fields["board_us"]
            if base + 1_100_000 <= board_us <= base + 11_000_000:
                self.assertEqual(self.rig.goal_at(board_us + 5000, writes), end, f"at {board_us - base} µs")
                checked += 1
        self.assertGreater(checked, 900)
        self.assertEqual((self.rig.aborts, self.rig.rail.last_end), ([], "superseded"))

    def test_a_late_answer_of_the_frame_in_flight_is_ignored(self):
        self.stream()
        self.rig.sb.answer_late("TRAJ", 60_000)
        self.assertTrue(self.rig.run_until(lambda: self.rig.sb._late_ids))
        late = next(iter(self.rig.sb._late_ids))
        mark = len(self.rig.sb.host_frames)
        stale = self.rig.client.stats()["stale_acks"]
        self.rig.client.submit("STOP", {"kind": HOLD_COMMANDED})
        self.rig.run_for(0.5)
        self.assertEqual(self.rig.client.stats()["stale_acks"], stale + 1, f"the late ok of {late}, ignored")
        self.assertEqual(self.frames_after(mark), [])
        self.assertEqual((self.rig.aborts, self.rig.rail.last_end), ([], "superseded"))

    def test_a_lost_jump_is_never_sent_after_the_engines_stop(self):
        # AL-R7, the TRAJ half: the rail's JUMP loses its first send; the engine stops 30 ms later.
        lose(self.rig.client._transport.port, "TRAJ", {"on": True, "once": True})
        message = [((i + 1) * 0.04, [0.6 * math.sin(math.pi * (i + 1) / 100), 1.0, 1.0, 0.0, 0.0, 0.5])
                   for i in range(100)]
        jump = self.rig.rail.submit(NAMES, message)
        self.rig.run_for(0.03)
        mark = len(self.rig.sb.host_frames)
        stop = self.rig.client.submit("STOP", {"kind": HOLD_COMMANDED})
        self.assertEqual(jump.result.code, "superseded")
        self.rig.run_for(5.0)
        self.assertEqual(stop.result.code, "ok")
        self.assertEqual(self.frames_after(mark), [], "the JUMP is never sent again behind the STOP")
        stopped_at = min(t for t, n, _f, _s in self.rig.sb.host_frames[mark:] if n == "STOP")
        moves = [tick for t, sid, tick in self.rig.goal_writes() if sid == 1 and t > stopped_at and tick != 2048]
        self.assertEqual(moves, [], "joint 1 stays where it stood")
        self.assertEqual((self.rig.aborts, self.rig.rail.last_end), ([], "superseded"))


class TheOwedStopWaitsForTheAnswer(Streaming):
    """AL-R8: frames are lost while the board runs the message; a STOP is owed. A MODE the board refuses takes
    nothing over, so the rail still stops the arm."""

    def lose_frames_from_now(self):
        armed = {"on": True}
        lose(self.rig.client._transport.port, "TRAJ", armed)
        self.assertTrue(self.rig.run_until(lambda: armed["lost"] > 0, limit_s=10))
        return self.rig.states[-1].fields["board_us"]

    def test_without_an_engine_command_the_rail_stops_the_arm(self):
        self.stream()
        lost_at = self.lose_frames_from_now()
        self.rig.run_for(3.0)
        self.assertEqual(len(self.frames_after(0, "STOP")), 1)
        self.assertLess(self.moving_until() - lost_at, 1_200_000, "on its way for as long as the frame is asked for again")

    def test_a_mode_the_board_refuses_leaves_the_stop_owed(self):
        self.stream()
        lost_at = self.lose_frames_from_now()
        mode = self.rig.client.submit("MODE", {"mode": G.MODE_TELEOP})
        self.rig.run_for(3.0)
        self.assertEqual(mode.result.code, "bad_mode", "the board still runs the message")
        self.assertEqual(len(self.frames_after(0, "STOP")), 1, "the rail stops it after all")
        self.assertLess(self.moving_until() - lost_at, 500_000, "not the queued rest")
        self.assertEqual(self.rig.aborts, [], "superseded by the engine's command, not aborted")


class OneArbiterForEveryCaller(Streaming):
    def test_the_client_keeps_its_own_submit(self):
        self.assertNotIn("submit", vars(self.rig.client), "no instance patch to hold a reference past")

    def test_an_engine_that_holds_submit_from_before_the_rail_is_arbitrated(self):
        engine_submit = bc.BoardClient.submit.__get__(self.rig.client)     # any reference, however it was taken
        self.stream()
        mark = len(self.rig.sb.host_frames)
        engine = engine_submit("STOP", {"kind": HOLD_COMMANDED})
        self.assertTrue(self.rig.run_until(lambda: engine.done))
        self.rig.run_for(2.0)
        self.assertEqual(self.frames_after(mark), [])
        self.assertEqual((self.rig.aborts, self.rig.rail.last_end), ([], "superseded"))

    def test_a_second_rail_supersedes_the_first(self):
        self.stream()
        second = R.Rail(self.rig.client)
        second.on_state(self.rig.states[-1])           # it learns the pose and the torque like the first
        mark = len(self.rig.sb.host_frames)
        here = self.rig.rail._measured
        short = [(0.02 * k, [a + (b - a) * k / 50 for a, b in zip(here, OTHER)]) for k in range(1, 51)]
        jump = second.submit(NAMES, short)
        self.assertTrue(self.rig.run_until(lambda: jump.done))
        self.assertEqual(jump.result.code, "ok")
        self.rig.run_for(2.0)
        self.assertEqual([f["cmd_id"] for f in self.frames_after(mark)], [jump.cmd_id], "nothing of the first rail")
        self.assertEqual((self.rig.aborts, self.rig.rail.last_end), ([], "superseded"))


if __name__ == "__main__":
    unittest.main()
