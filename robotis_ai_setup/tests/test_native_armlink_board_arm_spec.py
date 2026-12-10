# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link uses only a board built from this build's arm spec (owner decision D6; spec B, B08, B13a;
review AL-R2, decision O5).

The board sends ARM_SPEC right after every accepted HELLO_ACK of an arm-link session (after EVENT ``boot``
when that is sent). An arm-link session reaches ``ready`` only once that hash is this build's
(``arm_spec_gen.arm_spec_matches``). Two cases, told apart:

- a RECEIVED ARM_SPEC with another hash refuses the link ``schema_mismatch`` at once, also in a running
  session, with no second HELLO;
- a MISSING one (a STATE or HEALTH before it, or none within ``HELLO_REPLY_S``) is most likely a frame lost on
  the link, so the client PROBEs and HELLOs again, like for a missing HELLO_ACK; ``ARM_SPEC_MISSES`` misses
  in a row (counted from each connect) refuse it ``arm_spec_missing``, a code with a sentence of its own (not
  the support sentence, which would be false for a board of this very build).

A refused link forwards nothing and sends nothing more, so no motion is possible. An update-only session gets
none and needs none. Against the soft board on its own clock, the frames it sends rewritten on the way where
a case needs it (the reviewer's two repros among them: a reconnect inside a running link, and discovery); the
board really built from another ``arm_spec.py`` is ``test_native_kernel_arm_spec_hash.AnotherBuildIsRefused``.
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
from edubotics_armlink import discovery as D  # noqa: E402
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import codes, frame, pack, texts_de, unpack  # noqa: E402
from edubotics_devboard import armlink_rig as AR  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import usb_world as W  # noqa: E402

MAX_PUMPS = 100_000                      # far more than any test needs: beyond it the client is stuck in time
HOME = [2048, 2465, 2465, 2048, 2048, 2635]
OTHER_HASH = bytes(b ^ 0xFF for b in spec.ARM_SPEC_HASH)
SAMPLES = ("STATE", "HEALTH")
MOTION = ("MODE", "TRAJ", "SETPOINT", "HEARTBEAT", "CONFIG")


class RewrittenLink(S.SoftBoardSerial):
    """The soft board's port with every frame it sends passed through ``rule(name, fields, packet)``, which
    answers the packets to hand on (``None`` for the rule: unchanged); the names of the frames the host
    writes are recorded in ``written``."""

    def __init__(self, sb, timeout, rule=None):
        super().__init__(sb, timeout)
        self.rule = rule
        self.written = []
        self._out = bytearray()
        self._from_board = frame.StreamDecoder()
        self._from_host = frame.StreamDecoder()

    def write(self, data):
        for packet in self._from_host.feed(bytes(data)):
            self.written.append(unpack(packet)[0])
        return super().write(data)

    def _pending(self):
        raw = bytes(self.sb._unread)
        self.sb._unread.clear()
        for packet in self._from_board.feed(raw):
            name, fields = unpack(packet)
            for out in ([packet] if self.rule is None else self.rule(name, fields, packet)):
                self._out += frame.encode_frame(out)
        return self._out


def drop(*names):
    return lambda name, _fields, packet: [] if name in names else [packet]


def other_hash(name, _fields, packet):
    if name == "ARM_SPEC":
        return [pack("ARM_SPEC", {"arm_spec_hash": OTHER_HASH}, packet.seq)]
    return [packet]


class DropFirst:
    """Loses the first ``n`` ARM_SPEC frames on the link (``armed``: from now on)."""

    def __init__(self, n, armed=True):
        self.left = n
        self.armed = armed

    def __call__(self, name, _fields, packet):
        if self.armed and name == "ARM_SPEC" and self.left > 0:
            self.left -= 1
            return []
        return [packet]


class SampleFirst:
    """Holds an ARM_SPEC back until the next sample has been handed on: the sample overtakes it. ``times``:
    how many ARM_SPECs it does this to (``None``: every one)."""

    def __init__(self, times=None):
        self.held = None
        self.left = times

    def __call__(self, name, _fields, packet):
        if name == "ARM_SPEC" and self.held is None and self.left != 0:
            self.held = packet
            self.left = None if self.left is None else self.left - 1
            return []
        if name in SAMPLES and self.held is not None:
            held, self.held = self.held, None
            return [packet, held]
        return [packet]


class ArmSpecCase(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.sb = S.SoftBoard()
        self.addCleanup(self.sb.close)
        self.clock = self.sb.host_clock()
        self.delivered = []

    def client(self, rule=None):
        self.port = RewrittenLink(self.sb, READ_TIMEOUT_S, rule)
        return bc.BoardClient(Transport(self.port, self.clock), clock=self.clock,
                              on_state=lambda r: self.delivered.append(("STATE", r)),
                              on_health=lambda r: self.delivered.append(("HEALTH", r)),
                              on_event=lambda r: self.delivered.append(("EVENT", r)),
                              on_link_state=lambda s, c: self.delivered.append(("LINK", (s, c))))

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

    def forwarded(self):
        return [kind for kind, _r in self.delivered if kind != "LINK"]

    def hellos(self):
        return self.port.written.count("HELLO")

    def assert_refused_without_motion(self, client, result, code):
        """The connect ended ``code``: no session, nothing forwarded, and whatever is asked of the client
        afterwards never reaches the board."""
        self.assertEqual(result.code, code)
        self.assertIsNone(client.session)
        self.assertEqual(client.link_state, "lost")
        self.assertIn(("LINK", ("lost", code)), self.delivered)
        self.assertEqual(self.forwarded(), [], "a refused board's frames are never forwarded")
        written = len(self.port.written)
        mode = client.submit("MODE", {"mode": G.MODE_SETPOINT})
        traj = client.submit("TRAJ", {"flags": 0, "purpose": 0, "start_at_us": 0,
                                      "points": [{"t_us": 100_000, "tick": HOME}]})
        self.assertEqual((mode.result.code, traj.result.code), ("busy", "busy"))
        self.assertFalse(client.heartbeat())
        self.run_for(client, 1.0)
        self.assertEqual(self.port.written[written:], [], "nothing more is sent to a refused board")
        self.assertFalse(set(self.port.written) & set(MOTION), self.port.written)
        self.assertEqual(self.forwarded(), [])


class AReceivedHashDecides(ArmSpecCase):
    def test_this_builds_arm_spec_makes_the_session_ready(self):
        c = self.client()
        result = c.connect()
        self.assertEqual(result.code, "ok")
        self.assertEqual(c.link_state, "ok")
        self.assertEqual(self.hellos(), 1)
        self.assertEqual(c.stats()["arm_spec_missed"], 0)
        self.assertEqual(c.command("CONFIG", {"key": G.CONFIG_KEY_LINK_TIMEOUT_MS, "value": 1000}).code, "ok")
        self.run_for(c, 0.1)
        first = next((kind, r) for kind, r in self.delivered if kind != "LINK")
        self.assertEqual(first[0], "EVENT", "the boot event held during the check is delivered first")
        self.assertEqual(first[1].fields["code"], codes.BOOT)
        self.assertIn("STATE", self.forwarded())

    def test_another_arm_spec_is_refused_at_once_and_no_motion_is_possible(self):
        c = self.client(other_hash)
        self.assert_refused_without_motion(c, c.connect(), "schema_mismatch")
        self.assertEqual(self.hellos(), 1, "a received, different hash is never asked for again")
        self.assertEqual(c.stats()["arm_spec_missed"], 0)

    def test_a_different_hash_after_a_miss_is_refused_at_once(self):
        state = {"n": 0}

        def miss_then_other(name, fields, packet):
            if name != "ARM_SPEC":
                return [packet]
            state["n"] += 1
            return [] if state["n"] == 1 else other_hash(name, fields, packet)

        c = self.client(miss_then_other)
        self.assert_refused_without_motion(c, c.connect(), "schema_mismatch")
        self.assertEqual(self.hellos(), 2)

    def test_another_hash_during_a_ready_session_ends_it(self):
        armed = {"on": False}

        def late(name, _fields, packet):
            if armed["on"] and name == "STATE":
                armed["on"] = False
                return [packet, pack("ARM_SPEC", {"arm_spec_hash": OTHER_HASH}, packet.seq)]
            return [packet]

        c = self.client(late)
        self.assertEqual(c.connect().code, "ok")
        self.run_for(c, 0.05)
        armed["on"] = True
        self.run_until(c, lambda: c.link_state == "lost")
        self.assertEqual(self.delivered[-1], ("LINK", ("lost", "schema_mismatch")))
        self.assertEqual(c.submit("MODE", {"mode": G.MODE_SETPOINT}).result.code, "busy")

    def test_an_update_only_session_needs_none_and_ignores_one(self):
        self.assertEqual(self.client().connect(update_only=True).code, "ok")
        self.assertNotIn("ARM_SPEC", [n for _t, n, _f, _s in self.sb.received()], "the board sends none")
        injected = []

        def inject(name, _fields, packet):
            if name == "HELLO_ACK":
                injected.append(packet)
                return [packet, pack("ARM_SPEC", {"arm_spec_hash": OTHER_HASH}, packet.seq)]
            return [packet]

        c = self.client(inject)
        self.assertEqual(c.connect(update_only=True).code, "ok")
        self.assertTrue(injected)
        self.run_for(c, 0.2)
        self.assertEqual(c.link_state, "ok")


class AMissingOneIsAskedForAgain(ArmSpecCase):
    def test_a_lost_arm_spec_frame_costs_one_more_hello_and_nothing_else(self):
        c = self.client(DropFirst(1))
        self.assertEqual(c.connect().code, "ok")
        self.assertEqual(self.hellos(), 2)
        self.assertEqual(c.stats()["arm_spec_missed"], 1)
        self.assertNotIn(("LINK", ("lost", bc.ARM_SPEC_MISSING)), self.delivered)
        self.run_for(c, 0.1)
        first = next((kind, r) for kind, r in self.delivered if kind != "LINK")
        self.assertEqual((first[0], first[1].fields["code"]), ("EVENT", codes.BOOT),
                         "the board's boot event, held across the second HELLO, still comes first")
        self.assertNotEqual(first[1].fields["board_us"], 0)

    def test_a_sample_before_the_arm_spec_is_a_miss_not_a_refusal(self):
        c = self.client(SampleFirst(times=1))
        self.assertEqual(c.connect().code, "ok")
        self.assertEqual(self.hellos(), 2, "the overtaken HELLO is given up and asked again")
        self.assertEqual(c.stats()["arm_spec_missed"], 1)

    def test_two_misses_heal_the_third_refuses_with_its_own_code(self):
        c = self.client(DropFirst(bc.ARM_SPEC_MISSES - 1))
        self.assertEqual(c.connect().code, "ok")
        self.assertEqual(self.hellos(), bc.ARM_SPEC_MISSES)
        self.delivered.clear()
        c = self.client(DropFirst(bc.ARM_SPEC_MISSES))       # a second client on the same board
        self.assert_refused_without_motion(c, c.connect(), bc.ARM_SPEC_MISSING)
        self.assertEqual(self.hellos(), bc.ARM_SPEC_MISSES)
        self.assertEqual(c.stats()["arm_spec_missed"], bc.ARM_SPEC_MISSES)

    def test_a_board_that_never_sends_one_is_refused_arm_spec_missing(self):
        c = self.client(drop("ARM_SPEC"))
        self.assert_refused_without_motion(c, c.connect(), bc.ARM_SPEC_MISSING)
        self.assertEqual(self.hellos(), bc.ARM_SPEC_MISSES)

    def test_a_sample_first_every_time_is_refused_arm_spec_missing(self):
        c = self.client(SampleFirst())
        self.assert_refused_without_motion(c, c.connect(), bc.ARM_SPEC_MISSING)
        self.assertEqual(self.hellos(), bc.ARM_SPEC_MISSES)

    def test_none_and_nothing_else_is_refused_after_three_reply_times(self):
        c = self.client(drop("ARM_SPEC", *SAMPLES))
        t0 = self.clock.monotonic_ns()
        result = c.connect()
        waited = (self.clock.monotonic_ns() - t0) / 1e9
        self.assert_refused_without_motion(c, result, bc.ARM_SPEC_MISSING)
        self.assertGreaterEqual(waited, bc.ARM_SPEC_MISSES * bc.HELLO_REPLY_S)
        self.assertLess(waited, bc.CONNECT_TIMEOUT_S, "refused, not timed out as no_board")

    def test_a_new_connect_counts_the_misses_again(self):
        rule = DropFirst(1)
        c = self.client(rule)
        self.assertEqual(c.connect().code, "ok")              # one miss
        self.run_for(c, 0.1)
        rule.left = bc.ARM_SPEC_MISSES - 1                     # two more on the next connect: still heals
        mark = len(self.delivered)
        self.sb.reset()
        self.assertTrue(c.heartbeat())                         # the reset board answers ERROR session
        self.run_until(c, lambda: [d for d in self.delivered[mark:] if d[0] == "LINK"][-1:] in (
            [("LINK", ("ok", "ok"))], [("LINK", ("lost", bc.ARM_SPEC_MISSING))]))
        self.assertEqual(c.link_state, "ok")
        self.assertEqual(c.stats()["arm_spec_missed"], bc.ARM_SPEC_MISSES)

    def test_every_new_session_needs_it_again(self):
        rule = DropFirst(10 ** 6, armed=False)
        c = self.client(rule)
        self.assertEqual(c.connect().code, "ok")
        self.run_for(c, 0.1)
        rule.armed = True
        self.sb.reset()
        new = self.sb.boot_ids[-1]
        self.assertTrue(c.heartbeat())                 # the reset board answers ERROR session: HELLO again
        self.run_until(c, lambda: c.link_state == "lost")
        self.assertEqual(self.delivered[-1], ("LINK", ("lost", bc.ARM_SPEC_MISSING)))
        self.assertFalse([r for kind, r in self.delivered if kind in SAMPLES and r.boot_id == new])


class TheReviewersRepros(unittest.TestCase):
    """VERIFY-R1-armlink, AL-R2: ``exp/armspec_auto.py`` and ``exp/armspec_discover.py``."""

    def setUp(self):
        hostbuild.need_compiler(self)

    @staticmethod
    def lose_one_arm_spec(port, armed):
        """``port.read`` loses the first ARM_SPEC frame once ``armed['on']``; answers how many it lost."""
        orig, dec, lost = port.read, frame.StreamDecoder(), {"n": 0}

        def read(size=1):
            out = bytearray()
            for packet in dec.feed(orig(size)):
                if armed["on"] and unpack(packet)[0] == "ARM_SPEC" and lost["n"] == 0:
                    lost["n"] += 1
                    continue
                out += frame.encode_frame(packet)
            return bytes(out)

        port.read = read
        return lost

    def test_a_reconnect_inside_a_running_link_survives_a_lost_arm_spec(self):
        rig = AR.RailRig([0.0, 1.0, 1.0, 0.0, 0.0, 0.5])
        self.addCleanup(rig.close)
        links = []
        rig.client._on_link_state = lambda s, c: links.append((s, c))
        armed = {"on": False}
        lost = self.lose_one_arm_spec(rig.client._transport.port, armed)
        rig.run_for(0.5)
        armed["on"] = True
        rig.sb.reset(reason=1)
        rig.run_for(10.0)
        self.assertEqual(lost["n"], 1)
        self.assertEqual(links, [("connecting", "session"), ("ok", "ok")])
        self.assertEqual(rig.client._phase, "ready")
        self.assertEqual(rig.client.stats()["arm_spec_missed"], 1)

    def test_discovery_survives_a_lost_arm_spec(self):
        world = W.World()
        world.add_board("COM3", S.SoftBoard(fs.v1_arm()))
        world.add_adapter("COM4", fs.leader_arm(state="provisioned"))
        lost = []

        def opener(device, baud):
            transport = world.open(device, baud)
            if device == "COM3":
                lost.append(self.lose_one_arm_spec(transport.port, {"on": True}))
            return transport

        self.addCleanup(world.close)
        result = D.discover(ports=world.ports, opener=opener, clock=world.clock)
        self.assertEqual(sum(counter["n"] for counter in lost), 1)
        self.assertEqual((result.follower_code, result.leader_code), ("ok", "ok"))


class ItsOwnSentence(unittest.TestCase):
    def test_a_missing_arm_spec_is_not_told_as_a_firmware_mismatch(self):
        missing = texts_de.sentence(bc.ARM_SPEC_MISSING)
        self.assertNotEqual(missing, texts_de.sentence("schema_mismatch"))
        self.assertNotEqual(missing, texts_de.SUPPORT_DE)
        self.assertNotIn("Firmware", missing, "a board of this very build: the firmware is not the cause")
        self.assertNotIn(bc.ARM_SPEC_MISSING, texts_de.PENDING_CODES)
        self.assertEqual(codes.BY_NAME[bc.ARM_SPEC_MISSING].value, 74, "an arm-link refusal, numbered in bp_schema")
        self.assertEqual(texts_de.sentence(74), missing)


class TheCommandWindowFitsTheBoard(unittest.TestCase):
    def test_the_window_lies_inside_the_boards_duplicate_memory_beyond_a_full_queue(self):
        # A re-send is safe only while the board still remembers its id (FW-1): the memory keeps every
        # queued command and at least MEMORY - QUEUE answered ones, and CMD_WINDOW ids reach back no further.
        with open(os.path.join(_REPO, "native", "firmware", "core", "kernel.h"), encoding="utf-8") as fh:
            text = fh.read()
        queue = int(text.split("#define BP_KCMD_QUEUE ")[1].split()[0])
        memory = int(text.split("#define BP_KCMD_MEMORY ")[1].split()[0])
        self.assertEqual((queue, memory), (16, 32))
        self.assertLess(bc.CMD_WINDOW, memory - queue)
        self.assertLessEqual(bc.CMD_WINDOW, queue, "the window never fills the board's queue")


if __name__ == "__main__":
    unittest.main()
