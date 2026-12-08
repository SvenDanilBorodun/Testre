# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board client with its reader thread (spec B, B13a; review AL-4): every callback runs on the reader
thread, a call that would wait for the board is refused on it, and no caller ever waits for a callback.

The one real-thread class of this module (FX-E3): a scripted board behind the real ``Transport`` and its
reader thread. It asserts which thread ran what, and that nothing hangs; it asserts no time bound — every
wait below is a hang guard that only a defect reaches.
"""

from __future__ import annotations

import os
import queue
import sys
import threading
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink.transport import Transport  # noqa: E402
from edubotics_boardproto import SCHEMA_HASH, frame, pack, unpack  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen  # noqa: E402

HANG_GUARD_S = 10.0


def zeroed(fields):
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
            out[f["name"]] = [zeroed(f["fields"]) for _ in range(f["count"])]
    return out


def wire(name, **fields):
    base = zeroed(G.MESSAGE_BY_NAME[name]["fields"])
    base.update(fields)
    return frame.encode_frame(pack(name, base))


class ScriptedBoard:
    """A pyserial-shaped port with a board behind it: PROBE_ACK, HELLO_ACK followed by this build's ARM_SPEC
    (as the firmware sends it, owner decision D6), an ACK ``ok`` for every command, and a STATE whenever there
    is nothing else to read. ``fail_writes`` makes the next write raise."""

    def __init__(self):
        self.answers = queue.Queue()
        self.decoder = frame.StreamDecoder()
        self.session = False
        self.cycle = 0
        self.fail_writes = False
        self.timeout = 0.002
        self.baudrate = 2_000_000
        self.dtr = self.rts = False

    @property
    def in_waiting(self):
        return 0

    def write(self, data):
        if self.fail_writes:
            raise OSError("the device was removed")
        for packet in self.decoder.feed(bytes(data)):
            name, fields = unpack(packet)
            if name == "PROBE":
                self.answers.put(wire("PROBE_ACK", magic="EDBA", board_kind=1, proto_min=1, proto_max=1, variant=1))
            elif name == "HELLO":
                self.session = True
                self.answers.put(wire("HELLO_ACK", proto_accepted=fields["proto"], session_nonce=fields["session_nonce"],
                                      variant=1, boot_id=7, schema_hash=SCHEMA_HASH, n_servos=6))
                self.answers.put(wire("ARM_SPEC", arm_spec_hash=arm_spec_gen.ARM_SPEC_HASH))
            elif "cmd_id" in fields:
                self.answers.put(wire("ACK", cmd_id=fields["cmd_id"]))

    def read(self, size=1):
        try:
            return self.answers.get(timeout=self.timeout)
        except queue.Empty:
            if not self.session:
                return b""
            self.cycle += 1
            return wire("STATE", cycle=self.cycle)

    def close(self):
        pass


class CallbacksRealThread(unittest.TestCase):
    def setUp(self):
        self.board = ScriptedBoard()
        self.calls = []                       # (callback name, thread ident)
        self.on_state_hook = None
        self.lost = threading.Event()
        self.client = bc.BoardClient(Transport(self.board), on_state=self._on_state,
                                     on_link_state=self._on_link_state)
        self.client.start()
        self.addCleanup(self.close_or_fail)
        self.assertEqual(self.client.connect(timeout_s=HANG_GUARD_S).code, "ok")
        self.reader = self.client._transport._thread.ident

    def close_or_fail(self):
        self.on_state_hook = None
        self.assertTrue(self.in_thread(self.client.close), "close() ended (a deadlocked client never does)")

    def _on_state(self, received):
        self.calls.append(("state", threading.get_ident()))
        hook = self.on_state_hook
        if hook is not None:
            hook()

    def _on_link_state(self, state, code):
        self.calls.append(("link", threading.get_ident()))
        if state == "lost":
            self.lost.set()

    def in_thread(self, work):
        """Run ``work`` on a thread of its own; False when it did not end (a deadlock)."""
        done = threading.Event()

        def run():
            work()
            done.set()

        threading.Thread(target=run, daemon=True).start()
        return done.wait(HANG_GUARD_S)

    def test_every_callback_runs_on_the_reader_thread(self):
        def engine():
            for _ in range(300):
                self.client.submit("STOP", {"kind": 1})
                self.client.heartbeat()
            self.client.command("STOP", {"kind": 1})     # answered in order: nothing is in flight after it
            self.board.fail_writes = True
            self.client.submit("STOP", {"kind": 1})      # this thread writes, fails, and the link is lost

        self.assertTrue(self.in_thread(engine), "the engine's thread ended")
        self.assertTrue(self.lost.wait(HANG_GUARD_S), "the broken port was reported")
        threads = {ident for _name, ident in self.calls}
        self.assertEqual(threads, {self.reader}, "callbacks ran on another thread than the reader")
        self.assertIn(("link", self.reader), self.calls)

    def test_a_call_that_waits_for_the_board_is_refused_inside_a_callback(self):
        refused, came_back = [], threading.Event()

        def hook():
            self.on_state_hook = None
            for call in (lambda: self.client.command("STOP", {"kind": 1}),
                         lambda: self.client.config_tighten("link_timeout_ms", 800),
                         lambda: self.client.connect(),
                         self.client.pump):
                try:
                    call()
                except RuntimeError as exc:
                    refused.append(str(exc))
            self.client.submit("STOP", {"kind": 1})          # a call that does not wait is fine
            came_back.set()

        self.on_state_hook = hook
        self.assertTrue(came_back.wait(HANG_GUARD_S), "the callback came back (the reader is not stuck)")
        self.assertEqual(len(refused), 4)
        self.assertTrue(all("callback" in text for text in refused))
        self.assertEqual(self.client.command("STOP", {"kind": 1}).code, "ok", "the reader still reads")

    def test_a_caller_never_waits_for_a_running_callback(self):
        lock = threading.Lock()                  # e.g. the rail's lock: the callback takes it, so does the caller
        inside = threading.Event()

        def hook():
            self.on_state_hook = None
            inside.set()
            with lock:                           # waits for the engine's thread below
                pass

        def engine():
            with lock:
                self.on_state_hook = hook
                self.assertTrue(inside.wait(HANG_GUARD_S))   # the reader is inside a callback now
                self.client.submit("STOP", {"kind": 1})
                self.client.heartbeat()

        self.assertTrue(self.in_thread(engine), "submit and heartbeat never wait for the reader's callback")
        self.assertEqual(self.client.command("STOP", {"kind": 1}).code, "ok", "the reader still reads")


if __name__ == "__main__":
    unittest.main()
