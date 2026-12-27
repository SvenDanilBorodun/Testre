# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's end of the pre-connected pipe (spec B, B14 acceptance 3a; main spec §8.2; appendix protocol §3.8;
FX-E1, D-B21; §12 P41).

The station creates the channel (``multiprocessing.Pipe``: a socketpair on POSIX) and hands one end to the arm
link; there is no name, no listener and no authkey. A silent peer costs the arm link its handshake deadline and
nothing else: no valid ``I_HELLO`` within ``IPC_HELLO_WAIT_S`` (120 s), or a frame begun and not completed within
2.0 s, is exit 4. Logic tests run on the injected clock; a class whose name says ``RealProcess`` runs the arm link's
real ``main`` as a child process on a real end, on Windows too (the native proof), its bounds loose.
"""

from __future__ import annotations

import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from multiprocessing import Pipe
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import client as C  # noqa: E402
from edubotics_armlink import clock as _clock  # noqa: E402
from edubotics_armlink import ipc  # noqa: E402
from edubotics_armlink import link as L  # noqa: E402
from edubotics_devboard import children  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import teleop_rig as TR  # noqa: E402

HANG_GUARD_S = 30.0
_WINDOWS = sys.platform == "win32"


def child_env(tmp):
    return dict(os.environ, TMPDIR=tmp, TEMP=tmp, TMP=tmp)


def opened_fds(up) -> str:
    """Each descriptor open once the arm link was up that was not open before (or was something else), with what
    the child saw it to be: its /proc/self/fd target on Linux, else its kind."""
    before, after = up.get("fd_targets_before", {}), up.get("fd_targets_up", {})
    extra = [f"fd {n} -> {target}" for n, target in sorted(after.items(), key=lambda item: int(item[0]))
             if target is not None and before.get(n) != target]
    return "; ".join(extra) or "none named"


class Ipc(unittest.TestCase):
    def test_silent_peer_does_not_block(self):
        # A peer that holds the other end and never writes: exit 4 after 120 s of injected time.
        clock = _clock.FakeClock()
        armlink_end, engine_end = ipc.in_process_pair(blocking=False)
        core = L.ArmLink(armlink_end, clock=clock)
        exits = []
        for _ in range(int(ipc.IPC_HELLO_WAIT_S * 10) + 5):     # the supervisor's 100 ms beat, never blocking
            core.read_ipc()
            code = core.poll(clock.monotonic_ns())
            if code is not None:
                exits.append((code, clock.monotonic_ns()))
                break
            clock.advance(0.1)
        self.assertEqual(exits[0][0], 4)
        self.assertGreaterEqual(exits[0][1], int(ipc.IPC_HELLO_WAIT_S * 1e9))
        self.assertLessEqual(exits[0][1], int((ipc.IPC_HELLO_WAIT_S + 0.2) * 1e9))
        # A peer that sends half a frame and stops: exit 4 after 2.0 s, and meanwhile nothing blocks.
        clock = _clock.FakeClock()
        armlink_end, engine_end = ipc.in_process_pair(blocking=False)
        core = L.ArmLink(armlink_end, clock=clock)
        engine_end.begin_frame()                                  # the header arrived, the rest never does
        reader = ipc.FrameReader(armlink_end, clock, core.on_frame, core.frame_watch)
        self.assertFalse(reader.read_once(timeout_s=0.0), "the reader does not wait on a begun frame")
        begun = clock.monotonic_ns()
        code = None
        for _ in range(200):                                      # 10 s of injected time at most
            clock.advance(0.05)
            reader.read_once(timeout_s=0.0)
            code = core.poll(clock.monotonic_ns())
            if code is not None:
                break
        self.assertEqual(code, 4)
        waited = (clock.monotonic_ns() - begun) / 1e9
        self.assertGreaterEqual(waited, ipc.FRAME_COMPLETE_S)
        self.assertLess(waited, ipc.FRAME_COMPLETE_S + 0.1)

    def test_an_engine_that_is_gone_before_anybody_looks_is_the_end_and_no_fault(self):
        """On a real pipe, with and without a last frame in it. On Windows ``poll`` itself reports the closed end, as
        ``BrokenPipeError``; taken for a broken stream it would end the arm link with 4 instead of 0."""
        for last in (0, 1):
            with self.subTest(frames_before_the_end=last):
                ours, engines = Pipe()
                self.addCleanup(ours.close)
                got = []
                reader = ipc.FrameReader(ours, _clock.SYSTEM, lambda body, _at: got.append(body), ipc.FrameWatch())
                for _ in range(last):
                    engines.send_bytes(b"a frame")
                engines.close()
                for _ in range(last):
                    self.assertTrue(reader.read_once(1.0))
                with self.assertRaises(EOFError):
                    reader.read_once(1.0)
                self.assertEqual(got, [b"a frame"] * last)
        as_windows_says_it = mock.Mock(**{"poll.side_effect": BrokenPipeError(109, "The pipe has been ended")})
        with self.assertRaises(EOFError):
            ipc.FrameReader(as_windows_says_it, _clock.SYSTEM, None, ipc.FrameWatch()).read_once(1.0)
        for call in ("poll", "recv_bytes"):                          # any other error is a fault: exit 4, never a clean end
            foreign = mock.Mock(**{f"{call}.side_effect": OSError(5, "I/O error")})
            with self.subTest(call), self.assertRaises(OSError) as caught:
                ipc.FrameReader(foreign, _clock.SYSTEM, None, ipc.FrameWatch()).read_once(1.0)
            self.assertNotIsInstance(caught.exception, EOFError)

    def test_a_hello_of_another_version_is_answered_and_waited_past(self):
        clock = _clock.FakeClock()
        armlink_end, engine_end = ipc.in_process_pair(blocking=False)
        core = L.ArmLink(armlink_end, clock=clock)
        engine_end.send_bytes(ipc.encode("I_HELLO", {"ipc_version": ipc.IPC_VERSION + 1, "engine_pid": 1}))
        core.read_ipc()
        core.flush_outbound()
        name, fields = ipc.decode(engine_end.recv_bytes())
        self.assertEqual((name, fields["ipc_version"]), ("I_HELLO_ACK", ipc.IPC_VERSION))
        clock.advance(ipc.IPC_HELLO_WAIT_S)
        self.assertEqual(core.poll(clock.monotonic_ns()), 4, "a hello of another version is no valid hello")

    def test_second_client_refused(self):
        hostbuild.need_compiler(self)
        rig = TR.TeleopRig(leader_pose=None)
        self.addCleanup(rig.close)
        rig.engine_end.send_bytes(ipc.encode("I_HELLO", {"ipc_version": ipc.IPC_VERSION, "engine_pid": 2}))
        acks = []
        original = rig.engine._dispatch

        def watch(body):
            name, fields = ipc.decode(body)
            if name == "I_HELLO_ACK":
                acks.append(fields["ipc_version"])
            original(body)

        rig.engine._dispatch = watch                       # noqa: SLF001 - the test listens on the engine's end
        rig.run_for(0.2)
        self.assertEqual(acks, [ipc.REFUSED_VERSION], "the second I_HELLO is refused")
        self.assertEqual(rig.link.stats["hellos_refused"], 1)
        # The first session goes on unchanged: heartbeats reach the board, requests are answered.
        before = len(rig.board_frames("HEARTBEAT"))
        rig.run_for(0.5)
        self.assertGreater(len(rig.board_frames("HEARTBEAT")), before)
        self.assertTrue(rig.engine.energise().ok)

    def test_eof_when_the_engine_dies(self):
        hostbuild.need_compiler(self)
        rig = TR.TeleopRig()
        self.addCleanup(rig.close)
        self.assertTrue(rig.activate_teleop().ok)
        rig.run_for(0.3)
        rig.heartbeats = False
        rig.engine_end.close()                             # the engine's process died: its end is gone
        rig.engine_paused = True
        t0 = rig.now_s()
        codes = []
        for _ in range(1000):
            rig.link.read_ipc()
            rig.board.pump()
            now = rig.now_ns()
            if rig.link.tick.due(now):
                rig.link.relay_tick(now)
            code = rig.link.poll(rig.now_ns())
            if code is not None:
                codes.append(code)
                break
        self.assertEqual(codes, [0], "after a session the engine's EOF ends the arm link: exit 0")
        self.assertEqual(rig.link.teleop_state, "lost", "it stopped relaying")
        rig.set_leader_pose(TR.POSE[:1] + [TR.POSE[1] + 0.2] + TR.POSE[2:])
        sent_after = len(rig.board_frames("SETPOINT", since_s=rig.now_s()))
        while rig.now_s() < t0 + 1.5:                       # the board alone: it latches by mode
            rig.board.pump()
            rig.link.relay_tick(rig.now_ns())
        self.assertEqual(len(rig.board_frames("SETPOINT", since_s=t0 + 0.05)), sent_after)
        self.assertTrue(rig.latch_mask() & S.LATCH["teleop_lost"])


class Outbound(unittest.TestCase):
    """What the bounded queue never drops, and when the process may end (verification of B14, X32, MINOR-7)."""

    def test_states_events_and_replies_are_never_dropped(self):
        out = ipc.Outbound(10, _clock.FakeClock())
        kept = [("I_TELEOP_STATE", {"state": 3, "code": 0}),
                ("I_LINK_STATE", {"follower": 1, "leader": 0, "code": 0}),
                ("I_EVENT", ipc.armlink_event("leader_lost", 0)),
                ("I_REPLY", {"req": 7, "code": 0, "detail": 0, "op_payload": b""})]
        for name, fields in kept:
            out.put(name, fields)
        sample = {"request_mono_ns": 0, "arrival_mono_ns": 0, "seq": 0, "ok_mask": 63, "leader_tick": [0] * 6,
                  "action_q": [0.0] * 6, "status": [0] * 6}
        for _ in range(100):
            out.put("I_LEADER", sample)
        names = []
        while True:
            body = out.take(0)
            if body is None:
                break
            names.append(ipc.decode(body)[0])
        for name, _fields in kept:
            self.assertIn(name, names)
        self.assertEqual(names[:4], [name for name, _f in kept], "in order, the oldest kept")

    def test_shutdown_ends_only_after_its_reply_is_on_the_pipe(self):
        hostbuild.need_compiler(self)
        rig = TR.TeleopRig(leader_pose=None)
        self.addCleanup(rig.close)
        link = rig.link
        seen = []
        put = link.outbound.put

        def watching_put(name, fields):
            if name == "I_REPLY":
                seen.append(link.poll(rig.now_ns()))        # the process must not end before the reply is queued
            put(name, fields)

        link.outbound.put = watching_put
        rig.raw_request(9601, "shutdown")
        link.read_ipc()
        link.run_requests()
        self.assertEqual(seen, [None])
        body = link.outbound.take(0)                         # the sender holds the reply: not yet on the pipe
        self.assertEqual(ipc.decode(body)[0], "I_REPLY")
        self.assertIsNone(link.poll(rig.now_ns()), "a reply in flight keeps the process")
        link.send_body(body)
        link.outbound.sent()
        self.assertEqual(link.poll(rig.now_ns()), 0)


class IpcRealProcess(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)

    def child_at(self, end, *args, env=None):
        child = children.start_arm_link(end, "--no-leader", *args, env=env)
        self.addCleanup(child.kill)
        return child

    def folder(self):
        """A folder that goes after the children: on Windows nobody removes a library one of them has loaded."""
        return self.enterContext(tempfile.TemporaryDirectory())

    def test_nothing_to_connect_to(self):
        tmp = self.folder()
        temp = os.path.join(tmp, "temp")
        os.mkdir(temp)
        report = os.path.join(tmp, "report.jsonl")
        engine_end, child_end = Pipe()
        child = self.child_at(child_end, "--report", report, env=child_env(temp))
        child_end.close()
        read = threading.Event()
        client = C.ArmLinkClient.from_connection(engine_end, on_follower=lambda _sample: read.set())
        self.addCleanup(client.close)
        self.assertTrue(client.connect(timeout_s=HANG_GUARD_S).ok, child.said)
        self.assertTrue(read.wait(HANG_GUARD_S), child.said)          # an order names what a reading said
        energised = client.energise()
        self.assertTrue(energised.ok, energised)
        if _WINDOWS:
            self.nobody_else_gets_into_the_pipe()
        self.assertTrue(client.shutdown().ok)
        self.assertEqual(child.wait(HANG_GUARD_S), 0, child.said)
        with open(report, encoding="utf-8") as fh:
            up, end = (json.loads(line) for line in fh)
        self.assertEqual(up["created"] + end["created"], [], "no bind, no listen, no FIFO, no named pipe")
        self.assertTrue(up["fds_before"], "it holds the pipe's end at least")
        self.assertEqual(up["fds_up"], up["fds_before"],
                         "the arm link opened no file, socket or pipe; opened: " + opened_fds(up))
        self.assertEqual(end["temp_end"], up["temp_before"], "the temp directory is unchanged")
        self.assertEqual(sorted(os.listdir(temp)), up["temp_before"])

    def nobody_else_gets_into_the_pipe(self):
        """On Windows the station's pipe has a name while it lives; its one instance is taken."""
        import _winapi

        names = [name for name in os.listdir("\\\\.\\pipe\\") if name.startswith(f"pyc-{os.getpid()}-")]
        self.assertTrue(names, "the pipe this process made")
        for name in names:
            with self.subTest(name), self.assertRaises(OSError) as refused:
                _winapi.CloseHandle(_winapi.CreateFile("\\\\.\\pipe\\" + name, _winapi.GENERIC_READ | _winapi.GENERIC_WRITE,
                                                       0, 0, _winapi.OPEN_EXISTING, 0, 0))
            self.assertEqual(refused.exception.winerror, _winapi.ERROR_PIPE_BUSY)

    def test_eof_when_the_engine_dies(self):
        engine_end, child_end = Pipe()
        child = self.child_at(child_end)
        child_end.close()
        client = C.ArmLinkClient.from_connection(engine_end)
        self.assertTrue(client.connect(timeout_s=HANG_GUARD_S).ok, child.said)
        client.close()                                      # the engine dies: its end closes
        self.assertEqual(child.wait(HANG_GUARD_S), 0, child.said)

    def test_station_must_close_its_copies(self):
        engine_code = ("import time\nfrom edubotics_armlink import ipc\nc = ipc.connection_from_handle(int(sys.argv[1]))\n"
                       "c.send_bytes(ipc.encode('I_HELLO', {'ipc_version': ipc.IPC_VERSION, 'engine_pid': 3}))\n"
                       "time.sleep(60)")
        for close_copies in (False, True):
            with self.subTest(station_closes_its_copies=close_copies):
                report = os.path.join(self.folder(), "report.jsonl")
                armlink_end, engine_end = Pipe()
                armlink = self.child_at(armlink_end, "--report", report)
                engine = children.start_code(engine_code, engine_end.fileno(), ends=[engine_end])
                self.addCleanup(engine.kill)
                if close_copies:
                    armlink_end.close()
                    engine_end.close()
                deadline = time.monotonic() + HANG_GUARD_S
                while not (os.path.exists(report) and os.path.getsize(report)) and time.monotonic() < deadline:
                    time.sleep(0.02)                        # the arm link is up …
                time.sleep(0.3)                             # … and the engine's hello, sent at its start, arrived
                engine.kill()
                if close_copies:
                    self.assertEqual(armlink.wait(HANG_GUARD_S), 0, ["the survivor sees EOF", *armlink.said])
                else:
                    time.sleep(1.0)
                    self.assertIsNone(armlink.poll(), "a dead peer is never seen while the station holds both ends")
                    armlink.kill()
                    armlink_end.close()
                    engine_end.close()

    @unittest.skipIf(_WINDOWS, "a Windows pipe hands over whole messages, so a frame cannot stop in its middle: "
                                 "test_a_cut_off_frame_is_a_whole_message_on_windows")
    def test_a_half_frame_ends_it_with_exit_4(self):
        engine_end, child_end = socket.socketpair()
        child = self.child_at(child_end)
        child_end.close()
        self.addCleanup(engine_end.close)
        engine_end.sendall(b"\x00\x00\x00\x40\x01\x80")       # a length header and two bytes of its body
        started = time.monotonic()
        self.assertEqual(child.wait(HANG_GUARD_S), 4, child.said)
        waited = time.monotonic() - started
        self.assertGreater(waited, ipc.FRAME_COMPLETE_S - 0.2)
        self.assertLess(waited, ipc.FRAME_COMPLETE_S + 5.0, "process start included; the deadline is 2.0 s")

    @unittest.skipUnless(_WINDOWS, "a socket is a stream: test_a_half_frame_ends_it_with_exit_4")
    def test_a_cut_off_frame_is_a_whole_message_on_windows(self):
        engine_end, child_end = Pipe()
        child = self.child_at(child_end)
        child_end.close()
        engine_end.send_bytes(ipc.encode("I_HELLO", {"ipc_version": ipc.IPC_VERSION, "engine_pid": 1})[:2])
        time.sleep(ipc.FRAME_COMPLETE_S + 0.5)
        client = C.ArmLinkClient.from_connection(engine_end)
        self.addCleanup(client.close)
        self.assertTrue(client.connect(timeout_s=HANG_GUARD_S).ok, ["dropped as a bad frame, nobody waits", *child.said])
        self.assertTrue(client.shutdown().ok)
        self.assertEqual(child.wait(HANG_GUARD_S), 0, child.said)

    def test_exit_codes_for_arguments_and_handles(self):
        def ends_with(*args, ends=()):
            child = children.start_module("edubotics_armlink", *args, ends=ends)
            self.addCleanup(child.kill)
            return child.wait(HANG_GUARD_S)

        class Handle:
            """A file's own number for a child: on Windows the handle behind the C runtime's."""

            def __init__(self, fh):
                self.fh = fh

            def fileno(self):
                if not _WINDOWS:
                    return self.fh.fileno()
                import msvcrt
                return msvcrt.get_osfhandle(self.fh.fileno())

        self.assertEqual(ends_with("--follower", "auto"), 2, "no --ipc-handle: bad arguments")
        with tempfile.TemporaryFile() as fh:
            self.assertEqual(ends_with("--ipc-handle", Handle(fh).fileno(), ends=[Handle(fh)]), 3, "a file is no pipe end")
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        self.addCleanup(listener.close)
        self.assertEqual(ends_with("--ipc-handle", listener.fileno(), ends=[listener]), 3, "a listening socket is no pipe end")


if __name__ == "__main__":
    unittest.main()
