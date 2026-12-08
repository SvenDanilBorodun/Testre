# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board client's version choice and session refusals (spec B, B13a acceptance 1; FX-A2, FX-A8).

Against the soft board (the firmware core with the kernel through ctypes) on the injected clock. The soft
board speaks protocol 1 only, so "app N" is the client's ``protocol`` argument: an app of protocol 2 meets
a firmware one version behind, an app of protocol 3 one two versions behind. A firmware one version AHEAD
is the soft board seen through ``ShiftedSoftBoardSerial``, which renumbers the protocol versions on the
wire and leaves the decision to the kernel's own HELLO rule.
"""

from __future__ import annotations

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
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport  # noqa: E402
from edubotics_boardproto import SCHEMA_HASH  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402

OTHER_HASH = bytes.fromhex("0011223344556677")


class SoftBoardCase(unittest.TestCase):
    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")
        self.sb = S.SoftBoard()
        self.addCleanup(self.sb.close)
        self.clock = self.sb.host_clock()

    def client(self, port=None, **kw):
        port = port if port is not None else self.sb.serial(timeout=READ_TIMEOUT_S)
        return bc.BoardClient(Transport(port, self.clock), clock=self.clock, **kw)

    def hellos(self):
        return [f for _t, n, f, _s in self.sb.host_frames if n == "HELLO"]


class Negotiation(SoftBoardCase):
    def test_app_n_with_firmware_n_minus_1_negotiates_n_minus_1(self):
        c = self.client(protocol=2, schema_hashes={1: SCHEMA_HASH, 2: OTHER_HASH})
        result = c.connect()
        self.assertEqual(result.code, "ok")
        self.assertEqual(c.session.proto, 1)
        self.assertEqual([h["proto"] for h in self.hellos()], [1])
        self.assertEqual(c.link_state, "ok")

    def test_app_and_firmware_on_the_same_version(self):
        c = self.client()
        self.assertEqual(c.connect().code, "ok")
        self.assertEqual(c.session.proto, bc.BP_PROTOCOL_VERSION)
        self.assertFalse(c.session.update_only)

    def test_firmware_n_plus_1_is_app_too_old(self):
        port = S.ShiftedSoftBoardSerial(self.sb, timeout=READ_TIMEOUT_S, shift=1)
        c = self.client(port, protocol=1)
        result = c.connect()
        self.assertEqual(result.code, "app_too_old")
        self.assertEqual((result.probe_ack["proto_min"], result.probe_ack["proto_max"]), (2, 2))
        self.assertIsNone(c.session)
        self.assertEqual(self.hellos(), [], "a HELLO that can only be refused is never sent")

    def test_an_update_only_session_reaches_a_firmware_one_version_ahead(self):
        port = S.ShiftedSoftBoardSerial(self.sb, timeout=READ_TIMEOUT_S, shift=1)
        c = self.client(port, protocol=1)
        self.assertEqual(c.connect(update_only=True).code, "ok")
        self.assertEqual(c.session.proto, 2)
        self.assertTrue(c.session.update_only)
        # the kernel's own rule accepted it: the board saw its own proto_max with host_kind 4
        self.assertEqual([(h["proto"], h["host_kind"]) for h in self.hellos()], [(1, 4)])


class UpdateOnly(SoftBoardCase):
    def test_firmware_two_behind_accepts_update_session(self):
        c = self.client(protocol=3, schema_hashes={2: OTHER_HASH, 3: OTHER_HASH})
        refused = c.connect()
        self.assertEqual(refused.code, "firmware_too_old")
        self.assertIsNone(c.session)
        self.assertEqual(self.hellos(), [])
        accepted = c.connect(update_only=True)
        self.assertEqual(accepted.code, "ok")
        self.assertTrue(c.session.update_only)
        self.assertEqual(c.session.proto, 1)
        self.assertEqual([(h["proto"], h["host_kind"]) for h in self.hellos()], [(1, 4)])
        # the bootstrap still works in it: a heartbeat is taken, and a command outside DFU is refused
        self.assertTrue(c.heartbeat())
        self.assertEqual(c.command("STOP", {"kind": 1}).code, "update_only_session")

    def test_an_update_only_session_skips_the_schema_check(self):
        c = self.client(schema_hashes={1: OTHER_HASH})
        self.assertEqual(c.connect().code, "schema_mismatch")
        self.assertEqual(c.connect(update_only=True).code, "ok")


class SchemaHash(SoftBoardCase):
    def test_a_differing_schema_hash_is_refused_without_a_session(self):
        c = self.client(schema_hashes={1: OTHER_HASH})
        result = c.connect()
        self.assertEqual(result.code, "schema_mismatch")
        self.assertIsNone(c.session)
        self.assertEqual(c.link_state, "lost")
        self.assertFalse(c.heartbeat(), "nothing is sent into a refused session")
        self.assertEqual(c.command("STOP", {"kind": 1}).code, "busy")
        sent = [n for _t, n, _f, _s in self.sb.host_frames]
        self.assertEqual(sent, ["PROBE", "HELLO"])

    def test_a_version_without_a_known_hash_is_refused(self):
        c = self.client(protocol=2, schema_hashes={2: OTHER_HASH})
        self.assertEqual(c.connect().code, "schema_mismatch")


class ChooseProtocol(unittest.TestCase):
    """The choice itself, over firmware ranges the soft board cannot have (it speaks one version)."""

    def test_the_highest_version_both_speak(self):
        self.assertEqual(bc.choose_protocol(2, 1, 2), (2, None))
        self.assertEqual(bc.choose_protocol(2, 1, 1), (1, None))
        self.assertEqual(bc.choose_protocol(3, 1, 5), (3, None))
        self.assertEqual(bc.choose_protocol(5, 4, 9), (5, None))

    def test_no_common_version(self):
        self.assertEqual(bc.choose_protocol(3, 1, 1), (None, "firmware_too_old"))
        self.assertEqual(bc.choose_protocol(1, 2, 2), (None, "app_too_old"))
        self.assertEqual(bc.choose_protocol(2, 3, 4), (None, "app_too_old"))

    def test_version_1_is_the_first(self):
        self.assertEqual(bc.choose_protocol(1, 1, 1), (1, None))
        self.assertEqual(bc.choose_protocol(1, 1, 3), (1, None))


if __name__ == "__main__":
    unittest.main()
