# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""STOP, TORQUE_OFF and MODE HOLD never wait behind the command window (review AL-R5, decision 21).

A host read stall while the board is fine leaves up to ``CMD_WINDOW`` commands unanswered; the commands
submitted next wait in the client's queue. A priority command — STOP, TORQUE_OFF, MODE with ``mode = HOLD``
(how the engine stops TELEOP and SETPOINT) — is written at once instead, and every command queued before it
and not yet written is answered ``busy`` (superseded): the stop is the latest intent, and nothing submitted
before it may reach the board after it (a TORQUE_OFF never overtakes an earlier ENERGISE, a STOP is never
followed by an earlier TRAJ). At most one of each kind is in flight that way, so at most 8 + 3 = 11 commands
are unanswered, below the board's 16-command queue. Against the soft board (``answer_late`` keeps ACKs from
the host), and a property run against a scripted board on a frozen clock.
"""

from __future__ import annotations

import os
import random
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink import clock as C  # noqa: E402
from edubotics_boardproto import SCHEMA_HASH, arm_spec_gen, frame, pack, unpack  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from test_native_armlink_board_acks import HOME, LINK_TIMEOUT, AckCase  # noqa: E402

IN_FLIGHT_CAP = 11
TRAJ = {"flags": 0, "purpose": 0, "start_at_us": 0, "points": [{"t_us": 200_000, "tick": HOME}]}


class FullWindow(AckCase):
    """The window held shut by ``CMD_WINDOW`` CONFIGs whose ACKs never reach the host."""

    def fill_window(self):
        unanswered = []
        for _ in range(bc.CMD_WINDOW):
            self.sb.answer_late("CONFIG", None)
            unanswered.append(self.client.submit("CONFIG", {"key": LINK_TIMEOUT, "value": 1000}))
        for p in unanswered:
            self.assertEqual(len(self.sent("CONFIG", p.cmd_id)), 1)
        return unanswered

    def queued(self, name, fields=None):
        p = self.client.submit(name, fields)
        self.assertEqual(self.sent(name, p.cmd_id), [], "waits behind the full window")
        self.assertFalse(p.done)
        return p

    def in_flight(self, pendings):
        """Of ``pendings``: written to the board and not answered yet."""
        return [p for p in pendings if self.sent(p.name, p.cmd_id) and not p.done]

    def test_a_torque_off_is_written_at_once(self):
        self.fill_window()
        waiting = self.queued("CONFIG", {"key": LINK_TIMEOUT, "value": 900})
        off = self.client.submit("TORQUE_OFF", {"mask": 0x3F})
        self.assertEqual(len(self.sent("TORQUE_OFF", off.cmd_id)), 1, "written with the window full")
        self.assertEqual(waiting.result.code, "busy", "superseded")
        self.wait(off)
        self.assertEqual(off.result.code, "ok")
        self.assertEqual(self.sent("CONFIG", waiting.cmd_id), [], "never written")

    def test_an_energise_queued_before_a_torque_off_never_reaches_the_board(self):
        self.fill_window()
        energise = self.queued("ENERGISE")
        off = self.client.submit("TORQUE_OFF", {"mask": 0x3F})
        self.assertEqual(energise.result.code, "busy")
        self.wait(off)
        self.run_for(0.1)
        self.assertEqual(self.sent("ENERGISE"), [], "the arm is never torqued after the torque-off")
        self.assertEqual(self.sb.view()["torque_mask"], 0)

    def test_a_traj_queued_before_a_stop_is_superseded(self):
        self.client.heartbeat()                    # the TRAJ waits for the window, not for the heartbeat
        self.fill_window()
        traj = self.queued("TRAJ", dict(TRAJ))
        stop = self.client.submit("STOP", {"kind": 1})
        self.assertEqual(len(self.sent("STOP", stop.cmd_id)), 1)
        self.assertEqual(traj.result.code, "busy")
        self.wait(stop)
        self.client.heartbeat()
        self.run_for(0.1)
        self.assertEqual(self.sent("TRAJ"), [], "motion never resumes after the stop")

    def test_mode_hold_is_a_stop(self):
        self.client.heartbeat()
        self.fill_window()
        traj = self.queued("TRAJ", dict(TRAJ))
        hold = self.client.submit("MODE", {"mode": G.MODE_HOLD})
        self.assertEqual(len(self.sent("MODE", hold.cmd_id)), 1)
        self.assertEqual(traj.result.code, "busy")
        self.wait(hold)
        self.run_for(0.1)
        self.assertEqual(self.sent("TRAJ"), [])

    def test_a_mode_into_setpoint_is_no_stop(self):
        self.client.heartbeat()
        self.fill_window()
        setpoint = self.queued("MODE", {"mode": G.MODE_SETPOINT})
        self.assertFalse(setpoint.done)

    def test_at_most_eleven_commands_are_unanswered(self):
        mine = self.fill_window()
        for name, fields in (("TORQUE_OFF", {"mask": 0x3F}), ("STOP", {"kind": 1}), ("MODE", {"mode": G.MODE_HOLD})):
            self.sb.answer_late(name, None)
            p = self.client.submit(name, fields)
            self.assertEqual(len(self.sent(name, p.cmd_id)), 1, name)
            mine.append(p)
        self.assertEqual(len(self.in_flight(mine)), bc.CMD_WINDOW + 3)
        # one of each kind is already in flight: the next ones queue, each superseding the one before it
        second_stop = self.queued("STOP", {"kind": 1})
        second_off = self.queued("TORQUE_OFF", {"mask": 0x3F})
        self.assertEqual(second_stop.result.code, "busy")
        second_hold = self.queued("MODE", {"mode": G.MODE_HOLD})
        self.assertEqual(second_off.result.code, "busy")
        mine += [second_stop, second_off, second_hold]
        self.assertEqual(len(self.in_flight(mine)), IN_FLIGHT_CAP)
        self.assertLess(IN_FLIGHT_CAP, 16, "below the board's command queue (BP_KCMD_QUEUE)")


def _zeroed(fields):
    out = {}
    for f in fields:
        if f["kind"] == "scalar":
            out[f["name"]] = 0
        elif f["kind"] == "array":
            out[f["name"]] = [0] * f["count"]
        elif f["kind"] == "bytes":
            out[f["name"]] = bytes(f["count"])
        elif f["kind"] == "char":
            out[f["name"]] = f.get("const", "")
        elif f["kind"] == "group":
            out[f["name"]] = [_zeroed(f["fields"]) for _ in range(f["count"])]
    return out


def _wire(name, **fields):
    base = _zeroed(G.MESSAGE_BY_NAME[name]["fields"])
    base.update(fields)
    return frame.encode_frame(pack(name, base))


class ScriptedBoard:
    """A transport whose board answers PROBE and HELLO (HELLO_ACK, then this build's ARM_SPEC) at once and a
    command only when the test says so. ``on_command(name, cmd_id)`` runs for every command written."""

    def __init__(self, clock, on_command):
        self.clock = clock
        self.on_command = on_command
        self.decoder = frame.StreamDecoder()
        self.unread = bytearray()

    def write(self, data):
        for packet in self.decoder.feed(bytes(data)):
            name, fields = unpack(packet)
            if name == "PROBE":
                self.unread += _wire("PROBE_ACK", magic="EDBA", board_kind=1, proto_min=1, proto_max=1, variant=1)
            elif name == "HELLO":
                self.unread += _wire("HELLO_ACK", proto_accepted=fields["proto"], session_nonce=fields["session_nonce"],
                                     variant=1, boot_id=7, schema_hash=SCHEMA_HASH, n_servos=6)
                self.unread += _wire("ARM_SPEC", arm_spec_hash=arm_spec_gen.ARM_SPEC_HASH)
            elif "cmd_id" in fields:
                self.on_command(name, fields["cmd_id"])

    def set_baudrate(self, baudrate):
        pass

    def read_chunk(self):
        data, self.unread = bytes(self.unread), bytearray()
        return data, self.clock.monotonic_ns()

    def close(self):
        pass


class OrderAndBoundHoldForAnySequence(unittest.TestCase):
    """Random submissions and answers on a frozen clock: nothing is answered before it is written, nothing
    reaches the board after a command submitted later (first writes in id order), never more than 11
    unanswered, and a priority command is written at once unless one of its kind is in flight."""

    KINDS = (("CONFIG", {"key": LINK_TIMEOUT, "value": 1000}), ("ENERGISE", {}), ("TRAJ", TRAJ),
             ("MODE", {"mode": G.MODE_TELEOP}), ("STOP", {"kind": 1}), ("TORQUE_OFF", {"mask": 0x3F}),
             ("MODE", {"mode": G.MODE_HOLD}))

    def run_seed(self, seed):
        rng = random.Random(seed)
        clock = C.FakeClock(10 ** 9)
        pendings, written, problems = {}, [], []

        def on_command(name, cmd_id):
            if cmd_id in written:
                return                                  # a re-send (none on a frozen clock)
            if pendings.get(cmd_id) is not None and pendings[cmd_id].done:
                problems.append(f"{name} {cmd_id} written after it was answered")
            written.append(cmd_id)

        board = ScriptedBoard(clock, on_command)
        client = bc.BoardClient(board, clock=clock)
        self.assertEqual(client.connect().code, "ok")
        if rng.random() < 0.7:
            client.heartbeat()
        for _ in range(80):
            op = rng.random()
            if op < 0.55:
                name, fields = rng.choice(self.KINDS)
                p = client.submit(name, dict(fields))
                pendings[p.cmd_id] = p
                kind = bc.priority_kind(name, fields)
                lane_busy = kind is not None and any(
                    q.cmd_id in written and not q.done and q is not p and bc.priority_kind(q.name, q.fields) == kind
                    for q in pendings.values())
                if kind is not None and not lane_busy and p.cmd_id not in written:
                    problems.append(f"{name} {p.cmd_id} not written at once")
            elif op < 0.9:
                open_ids = [i for i in written if not pendings[i].done]
                if open_ids:
                    client.feed(_wire("ACK", cmd_id=rng.choice(open_ids)), clock.monotonic_ns())
            else:
                client.heartbeat()
            in_flight = [i for i in written if not pendings[i].done]
            if len(in_flight) > IN_FLIGHT_CAP:
                problems.append(f"{len(in_flight)} unanswered")
        if written != sorted(written):
            problems.append(f"first writes out of order: {written}")
        return problems

    def test_two_hundred_random_sequences(self):
        for seed in range(200):
            with self.subTest(seed=seed):
                self.assertEqual(self.run_seed(seed), [])


if __name__ == "__main__":
    unittest.main()
