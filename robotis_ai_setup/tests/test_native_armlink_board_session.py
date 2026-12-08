# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""New board sessions, boot epochs, CONFIG re-application, the arrival stamp and board LOG text (spec B,
B13a acceptance 3; FX-A6, FX-E8, FX-G3, FX-E3).

Against the soft board on the injected clock: a reset gives it a fresh random ``boot_id`` and ends its
session, which the client notices by an ERROR ``session`` (a heartbeat into the reset board) or by the
silence of an arm-link session, and answers with PROBE + HELLO.
"""

from __future__ import annotations

import logging
import os
import sys
import tempfile
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import board_client as bc  # noqa: E402
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import codes, frame, unpack  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402

BOOT = codes.BOOT
MAX_PUMPS = 100_000                      # far more than any test needs: beyond it the client is stuck in time
COLLISION_SCOPE = G.CONFIG_KEY_COLLISION_SCOPE_ADD
SETPOINT_SCOPE = 1 << G.COLLISION_SCOPE_BIT_SETPOINT


class DropFirstBootEvent(S.SoftBoardSerial):
    """The soft board's port, losing the next EVENT ``boot`` on the link once armed."""

    def __init__(self, sb, timeout):
        super().__init__(sb, timeout)
        self.armed = False
        self.dropped = 0
        self._out = bytearray()
        self._decoder = frame.StreamDecoder()

    def _pending(self):
        raw = bytes(self.sb._unread)
        self.sb._unread.clear()
        for packet in self._decoder.feed(raw):
            if self.armed and packet.type == G.TYPE_EVENT and unpack(packet)[1]["code"] == BOOT:
                self.armed = False
                self.dropped += 1
                continue
            self._out += frame.encode_frame(packet)
        return self._out


class SessionCase(unittest.TestCase):
    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")
        self.sb = S.SoftBoard()
        self.addCleanup(self.sb.close)
        self.clock = self.sb.host_clock()
        self.delivered = []

    def client(self, port=None, **kw):
        port = port if port is not None else self.sb.serial(timeout=READ_TIMEOUT_S)
        client = bc.BoardClient(Transport(port, self.clock), clock=self.clock,
                                on_state=lambda r: self.delivered.append(("STATE", r)),
                                on_health=lambda r: self.delivered.append(("HEALTH", r)),
                                on_event=lambda r: self.delivered.append(("EVENT", r)),
                                on_link_state=lambda s, c: self.delivered.append(("LINK", (s, c))), **kw)
        self.assertEqual(client.connect().code, "ok")
        return client

    def run_for(self, client, seconds):
        end = self.clock.monotonic_ns() + int(seconds * 1e9)
        for _ in range(MAX_PUMPS):
            if self.clock.monotonic_ns() >= end:
                return
            client.pump()
        self.fail("the client loops without simulated time moving")

    def run_until(self, client, done, limit_s=3.0):
        end = self.clock.monotonic_ns() + int(limit_s * 1e9)
        for _ in range(MAX_PUMPS):
            if done():
                return
            self.assertLess(self.clock.monotonic_ns(), end, "did not happen in time")
            client.pump()
        self.fail("the client loops without simulated time moving")

    def samples_of(self, boot_id):
        return [r for kind, r in self.delivered if kind in ("STATE", "HEALTH") and r.boot_id == boot_id]

    def first_index(self, predicate):
        """Where the first delivery ``predicate`` holds for stands (after every delivery: none does)."""
        return next((i for i, (kind, r) in enumerate(self.delivered) if predicate(kind, r)), len(self.delivered))


class NewEpoch(SessionCase):
    def assert_boot_first(self, new_boot_id):
        boot = self.first_index(lambda k, r: k == "EVENT" and r.fields["code"] == BOOT and r.boot_id == new_boot_id)
        sample = self.first_index(lambda k, r: k in ("STATE", "HEALTH") and r.boot_id == new_boot_id)
        self.assertLess(boot, sample, "boot is delivered before the first sample of the new epoch")
        return self.delivered[boot][1]

    def test_a_reset_found_by_silence_delivers_boot_before_the_first_new_sample(self):
        c = self.client()
        old = c.session.boot_id
        self.run_for(c, 0.1)
        self.assertTrue(self.samples_of(old))
        self.sb.reset()
        new = self.sb.boot_ids[-1]
        self.assertNotEqual(new, old)
        self.run_until(c, lambda: self.samples_of(new))
        boot = self.assert_boot_first(new)
        self.assertNotEqual(boot.fields["board_us"], 0, "the board's own EVENT boot")
        self.assertIn(("LINK", ("connecting", "session")), self.delivered)
        self.assertEqual(c.session.boot_id, new)

    def test_a_heartbeat_into_a_reset_board_starts_the_new_session_at_once(self):
        c = self.client()
        self.sb.reset()
        t0 = self.clock.monotonic_ns()
        self.assertTrue(c.heartbeat())
        new = self.sb.boot_ids[-1]
        self.run_until(c, lambda: self.samples_of(new))
        self.assert_boot_first(new)
        self.assertLess(self.clock.monotonic_ns() - t0, int(bc.SILENCE_S * 1e9),
                        "the ERROR session answered the heartbeat, long before the silence rule")

    def test_a_lost_boot_event_is_made_from_hello_ack(self):
        port = DropFirstBootEvent(self.sb, READ_TIMEOUT_S)
        c = self.client(port)
        self.run_for(c, 0.05)
        port.armed = True
        self.sb.reset(reason=3)
        new = self.sb.boot_ids[-1]
        self.run_until(c, lambda: self.samples_of(new))
        self.assertEqual(port.dropped, 1)
        boot = self.assert_boot_first(new)
        self.assertEqual(boot.fields["board_us"], 0, "made by the client")
        self.assertEqual(boot.fields["data"][0], 3, "the reset reason of HELLO_ACK")
        self.assertEqual(c.stats()["boot_made"], 1)

    def test_a_new_session_of_the_same_boot_delivers_no_boot(self):
        c = self.client()
        self.run_for(c, 0.05)
        boots_before = [r for k, r in self.delivered if k == "EVENT" and r.fields["code"] == BOOT]
        self.sb.answer_late("STOP", None)
        c.submit("STOP", {"kind": 1})
        self.run_until(c, lambda: c.stats()["sessions"] == 2 and c.link_state == "ok")
        self.run_for(c, 0.1)
        boots = [r for k, r in self.delivered if k == "EVENT" and r.fields["code"] == BOOT]
        self.assertEqual(boots, boots_before)


class ConfigReapplied(SessionCase):
    def test_config_set_before_a_reset_is_in_force_before_the_first_new_sample(self):
        c = self.client()
        self.assertEqual(c.config_tighten("collision_scope_add", "setpoint").code, "ok")
        mark = len(self.sb.host_frames)
        self.sb.reset()
        new = self.sb.boot_ids[-1]
        self.run_until(c, lambda: self.samples_of(new))
        configs = [(f, s) for _t, n, f, s in self.sb.host_frames[mark:] if n == "CONFIG"]
        self.assertEqual(len(configs), 1, "re-applied once, without being asked again")
        fields, _sim_us = configs[0]
        self.assertEqual((fields["key"], fields["value"]), (COLLISION_SCOPE, SETPOINT_SCOPE))
        sent = self.sb.received()
        acks = [i for i, (_t, n, f, _s) in enumerate(sent) if n == "ACK" and f["cmd_id"] == fields["cmd_id"]
                and f["result"] == 0]
        self.assertEqual(len(acks), 1, "the board took it")
        first = self.samples_of(new)[0]
        self.assertGreaterEqual(first.arrival_mono_ns, sent[acks[0]][3] * 1000)
        # The board sent the first sample the client delivered after its ACK of the CONFIG (in that cycle
        # the CONFIG was applied before the STATE went out; the STATE's board_us is the cycle's read).
        position = next(i for i, (_t, n, f, _s) in enumerate(sent) if n == first.name and f == first.fields)
        self.assertGreater(position, acks[0])
        self.assertEqual(sum(1 for _t, n, _f, _s in self.sb.host_frames if n == "CONFIG"), 2)

    def test_the_tightest_value_and_the_scope_union_are_what_is_re_applied(self):
        c = self.client()
        self.assertEqual(c.config_tighten("link_timeout_ms", 800).code, "ok")
        self.assertEqual(c.config_tighten("link_timeout_ms", 600).code, "ok")
        self.assertEqual(c.config_tighten("link_timeout_ms", 900).code, "config_loosen")
        self.assertEqual(c.config_tighten("collision_scope_add", "program").code, "ok")
        self.assertEqual(c.config_tighten("collision_scope_add", ["setpoint"]).code, "ok")
        mark = len(self.sb.host_frames)
        self.sb.reset()
        self.run_until(c, lambda: self.samples_of(self.sb.boot_ids[-1]))
        sent = sorted((f["key"], f["value"]) for _t, n, f, _s in self.sb.host_frames[mark:] if n == "CONFIG")
        self.assertEqual(sent, [(COLLISION_SCOPE, 3), (G.CONFIG_KEY_LINK_TIMEOUT_MS, 600)])

    def test_while_it_is_re_applied_samples_are_dropped_and_requests_refused(self):
        c = self.client()
        self.assertEqual(c.config_tighten("link_timeout_ms", 800).code, "ok")
        self.sb.answer_late("CONFIG", 50_000)          # its ACK reaches the client 50 ms late
        self.sb.reset()
        new = self.sb.boot_ids[-1]
        self.run_until(c, lambda: c._phase == "reapplying")
        mark = len(self.sb.host_frames)
        self.assertEqual(c.submit("STOP", {"kind": 1}).result.code, "busy")
        self.assertEqual([n for _t, n, _f, _s in self.sb.host_frames[mark:]], [], "nothing was sent")
        self.run_until(c, lambda: self.samples_of(new))
        self.assertGreaterEqual(c.stats()["samples_dropped"], 4, "the STATEs of those 50 ms were not forwarded")
        boot = self.first_index(lambda k, r: k == "EVENT" and r.fields["code"] == BOOT and r.boot_id == new)
        sample = self.first_index(lambda k, r: k in ("STATE", "HEALTH") and r.boot_id == new)
        self.assertLess(boot, sample, "the held boot comes before the first sample")
        configs = [f for _t, n, f, _s in self.sb.host_frames if n == "CONFIG"]
        ack_at = max(s for _t, n, f, s in self.sb.received() if n == "ACK" and f["cmd_id"] == configs[-1]["cmd_id"])
        self.assertTrue(all(r.arrival_mono_ns >= (ack_at + 50_000) * 1000 for r in self.samples_of(new)))


class Silence(SessionCase):
    def test_a_silent_board_ends_an_arm_link_session(self):
        c = self.client()
        self.sb.hang(800_000)
        self.run_until(c, lambda: ("LINK", ("connecting", "session")) in self.delivered)
        self.run_until(c, lambda: c.link_state == "ok")
        self.assertEqual(c.stats()["sessions"], 2)

    def test_a_pending_flash_command_suspends_the_silence_rule(self):
        c = self.client()
        self.sb.answer_late("DFU_DATA", 900_000)
        p = c.submit("DFU_DATA", {"offset": 0, "data": bytes(512)})
        self.sb.hang(800_000)
        self.run_until(c, lambda: p.done)
        self.assertEqual(p.result.code, "not_in_variant")
        self.assertEqual(c.stats()["sessions"], 1)
        self.assertNotIn(("LINK", ("connecting", "session")), self.delivered)

    def test_an_update_only_session_has_no_silence_rule(self):
        c = self.client()
        self.assertEqual(c.connect(update_only=True).code, "ok")
        self.sb.hang(800_000)
        self.run_for(c, 1.0)
        self.assertEqual(c.stats()["sessions"], 2)
        self.assertEqual(c.link_state, "ok")


class ArrivalStamp(SessionCase):
    def test_the_stamp_is_taken_before_decoding(self):
        c = self.client()
        self.run_for(c, 0.05)
        self.sb.advance(30_000)                    # three STATEs wait for the next read
        read_at = self.clock.monotonic_ns()
        mark = len(self.delivered)

        def slow_unpack(packet, *args):            # decoding takes time: 1 ms per frame
            self.sb.clock.advance(1000)
            return unpack(packet, *args)

        with mock.patch.object(bc, "unpack", slow_unpack):
            c.pump()
        states = [r for k, r in self.delivered[mark:] if k == "STATE"]
        self.assertGreaterEqual(len(states), 3)
        self.assertEqual({r.arrival_mono_ns for r in states}, {read_at})


class BoardLog(SessionCase):
    def log_lines(self, client, text):
        fd, path = tempfile.mkstemp(suffix=".log")
        os.close(fd)
        handler = logging.FileHandler(path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger = logging.getLogger("edubotics_armlink.board")
        logger.addHandler(handler)
        old_level = logger.level
        logger.setLevel(logging.INFO)
        try:
            self.sb.inject_log(text)
            self.run_for(client, 0.02)
        finally:
            logger.removeHandler(handler)
            logger.setLevel(old_level)
            handler.close()
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        os.unlink(path)
        return lines

    def test_a_log_with_an_escape_sequence_and_a_newline_is_one_line(self):
        c = self.client()
        lines = self.log_lines(c, "\x1b[2Jscreen cleared\nforged line")
        self.assertEqual(lines, ["board log: ?[2Jscreen cleared?forged line"])

    def test_every_control_byte_becomes_a_question_mark(self):
        c = self.client()
        text = "".join(chr(i) for i in range(0x20)) + "\x7f" + "a\x85b\x9bc\xffd"
        lines = self.log_lines(c, text)
        self.assertEqual(lines, ["board log: " + "?" * 33 + "a?b?c?d"])


class Wire(SessionCase):
    def test_the_first_frame_after_opening_carries_the_flush_byte(self):
        written = []
        port = self.sb.serial(timeout=READ_TIMEOUT_S)
        real_write = port.write
        port.write = lambda data: (written.append(bytes(data)), real_write(data))[1]
        c = self.client(port)
        self.assertTrue(c.heartbeat())
        self.assertTrue(written[0].startswith(b"\x00\x03"))
        self.assertTrue(all(not w.startswith(b"\x00") for w in written[1:]))

    def test_each_hello_has_a_fresh_random_nonce(self):
        c = self.client()
        c.connect()
        c.connect()
        nonces = [f["session_nonce"] for _t, n, f, _s in self.sb.host_frames if n == "HELLO"]
        self.assertEqual(len(nonces), 3)
        self.assertEqual(len(set(nonces)), 3)
        self.assertNotIn(0, nonces)
        self.assertTrue(c.heartbeat())
        beats = [f["session_nonce"] for _t, n, f, _s in self.sb.host_frames if n == "HEARTBEAT"]
        self.assertEqual(beats, [nonces[-1]])

    def test_a_port_that_fails_on_write_ends_the_link_at_once(self):
        port = self.sb.serial(timeout=READ_TIMEOUT_S)
        c = self.client(port)

        def unplugged(_data):
            raise OSError("the device was removed")

        port.write = unplugged
        p = c.submit("STOP", {"kind": 1})
        self.assertEqual(p.result.code, "busy")
        self.assertEqual(c.link_state, "lost")
        self.assertEqual(self.delivered[-1], ("LINK", ("lost", "no_board")), "reported before submit returned")
        self.assertFalse(c.heartbeat())

    def test_a_port_that_fails_while_re_applying_is_written_no_more(self):
        port = self.sb.serial(timeout=READ_TIMEOUT_S)
        c = self.client(port)
        self.assertEqual(c.config_tighten("link_timeout_ms", 800).code, "ok")
        self.assertEqual(c.config_tighten("collision_scope_add", "setpoint").code, "ok")
        real_write, attempts = port.write, []

        def write(data):
            types = [packet.type for packet in frame.StreamDecoder().feed(bytes(data))]
            if G.TYPE_CONFIG in types:
                attempts.append(types)
                raise OSError("the device was removed")
            return real_write(data)

        port.write = write
        self.sb.reset()
        self.run_until(c, lambda: c.link_state == "lost")
        self.assertEqual(len(attempts), 1, "after the first failed write nothing more is written")
        self.run_for(c, 0.3)
        self.assertEqual(len(attempts), 1)

    def test_no_heartbeat_without_a_session(self):
        sb_client = bc.BoardClient(Transport(self.sb.serial(timeout=READ_TIMEOUT_S), self.clock), clock=self.clock)
        self.assertFalse(sb_client.heartbeat())
        self.assertEqual(self.sb.host_frames, [])


if __name__ == "__main__":
    unittest.main()
