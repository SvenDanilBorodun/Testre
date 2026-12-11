# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board protocol's framing (spec B, B01; appendix protocol §1).

The golden PROBE frame is pinned byte for byte, and today's Feetech bus parser
must refuse it: a PROBE written to a port that turns out to be a plain servo
adapter can never reach a servo as an instruction (it carries no ``FF FF``).
CRC-32/ISO-HDLC and COBS are pinned on their edge cases, and the stream decoder
on every drop rule of §1.
"""

from __future__ import annotations

import importlib.util
import os
import sys
import unittest
import zlib

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_PROTOCOL = os.path.join(_REPO, "native", "protocol")
sys.path.insert(0, _PROTOCOL)

GOLDEN_PROBE_WIRE = bytes.fromhex("00 03 01 01 01 02 04 09 45 44 42 50 7d a4 df f2 00")


def _protocol():
    """Import the protocol package (a test failure, not an import error, when it is missing)."""
    if not os.path.isdir(os.path.join(_PROTOCOL, "edubotics_boardproto")):
        raise AssertionError("native/protocol/edubotics_boardproto does not exist")
    import edubotics_boardproto
    from edubotics_boardproto import frame
    return edubotics_boardproto, frame


def _load_driver_bus():
    """Today's Feetech bus module, by the one path module (B01 acceptance 8)."""
    import reference_paths
    path = reference_paths.abspath(reference_paths.DRIVER_BUS)
    spec = importlib.util.spec_from_file_location("_native_probe_feetech_bus", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _ExhaustingSerial:
    """Serves the given bytes one read at a time; records when they are all read."""

    def __init__(self, data: bytes) -> None:
        self._rx = data
        self.exhausted = False

    def read(self, n):
        out, self._rx = self._rx[:n], self._rx[n:]
        if not self._rx:
            self.exhausted = True
        return out

    def write(self, data):
        return len(data)

    def reset_input_buffer(self):
        pass

    def close(self):
        pass


class ProbeFrame(unittest.TestCase):
    def test_probe_is_not_a_feetech_packet(self):
        proto, frame = _protocol()
        probe = proto.pack("PROBE")
        wire = frame.encode_wire(probe)
        self.assertEqual(wire, GOLDEN_PROBE_WIRE, wire.hex(" "))
        self.assertNotIn(0xFF, wire)

        bus_module = _load_driver_bus()
        fake = _ExhaustingSerial(wire)
        bus = bus_module.FeetechBus("probe", serial_factory=lambda port, baud, timeout: fake)
        # The clock stands still until every PROBE byte has been offered to the
        # parser and only then passes the deadline: the refusal is the parser's
        # verdict on all 17 bytes, never a timeout before it read them.
        real_time = bus_module.time

        class _Clock:
            @staticmethod
            def monotonic():
                return 10.0 if fake.exhausted else 0.0

        bus_module.time = _Clock
        try:
            with self.assertRaises(bus_module.FeetechBusError) as ctx:
                bus._read_status(1.0)
        finally:
            bus_module.time = real_time
        self.assertTrue(fake.exhausted)
        self.assertIn("status header", str(ctx.exception))

    def test_probe_decodes_back(self):
        proto, frame = _protocol()
        decoder = frame.StreamDecoder()
        packets = decoder.feed(GOLDEN_PROBE_WIRE)
        self.assertEqual(len(packets), 1)
        self.assertEqual(proto.unpack(packets[0]), ("PROBE", {"magic": "EDBP"}))
        self.assertEqual(decoder.bad_frames, 0)


class Crc32(unittest.TestCase):
    def test_check_value(self):
        _, frame = _protocol()
        self.assertEqual(frame.crc32(b"123456789"), 0xCBF43926)

    def test_equals_zlib_on_edge_lengths(self):
        _, frame = _protocol()
        for data in (b"", b"\x00", b"\xff", bytes(range(1, 255)), bytes(255), bytes([7]) * 256):
            self.assertEqual(frame.crc32(data), zlib.crc32(data) & 0xFFFFFFFF)

    def test_update_chains_like_zlib(self):
        _, frame = _protocol()
        a, b = b"EDBP", b"\x00\x01\x02"
        self.assertEqual(frame.crc32(b, frame.crc32(a)), frame.crc32(a + b))


class Cobs(unittest.TestCase):
    CASES = [
        (b"", "01"),
        (b"\x00", "0101"),
        (b"\x00\x00", "010101"),
        (b"\x11", "0211"),
        (b"\x11\x00", "021101"),
        (b"\x11\x22\x00\x33", "0311220233"),
    ]

    def test_known_encodings(self):
        _, frame = _protocol()
        for data, enc in self.CASES:
            self.assertEqual(frame.cobs_encode(data).hex(), enc, data)
            self.assertEqual(frame.cobs_decode(bytes.fromhex(enc)), data)

    def test_runs_of_254_255_256_non_zero_bytes(self):
        _, frame = _protocol()
        for n in (253, 254, 255, 256, 508, 509, 1034):
            data = bytes((i % 255) + 1 for i in range(n))
            enc = frame.cobs_encode(data)
            self.assertNotIn(0, enc)
            self.assertEqual(frame.cobs_decode(enc), data)
            self.assertEqual(len(enc), n + -(-n // 254))   # one code byte per started 254-byte block
        # A run of exactly 254 ends with the FF block: no trailing empty block.
        self.assertEqual(frame.cobs_encode(b"\x01" * 254), b"\xff" + b"\x01" * 254)

    def test_all_zero_payloads(self):
        _, frame = _protocol()
        for n in (1, 2, 10, 254, 255, 600):
            enc = frame.cobs_encode(bytes(n))
            self.assertEqual(enc, b"\x01" * (n + 1))
            self.assertEqual(frame.cobs_decode(enc), bytes(n))

    def test_non_canonical_and_broken_encodings_are_refused(self):
        _, frame = _protocol()
        bad = [
            b"",                          # nothing encoded
            b"\x00",                      # a zero inside the frame
            b"\x03\x11",                  # a block that runs past the end
            b"\x02\x00",                  # a zero where a data byte belongs
            b"\xff" + b"\x01" * 254 + b"\x01",   # an empty block after a final FF block
        ]
        for enc in bad:
            with self.assertRaises(frame.FrameError, msg=enc.hex()):
                frame.cobs_decode(enc)


class StreamDecoderDropRules(unittest.TestCase):
    def _body(self, frame, fver=1, type_id=0x03, seq=5, payload=b"\x01\x02\x03\x04", length=None, crc=None):
        import struct
        n = len(payload) if length is None else length
        head = struct.pack("<BBHH", fver, type_id, seq, n) + payload
        c = zlib.crc32(head) & 0xFFFFFFFF if crc is None else crc
        return head + struct.pack("<I", c)

    def _feed(self, frame, body):
        decoder = frame.StreamDecoder()
        events = decoder.feed_events(frame.cobs_encode(body) + b"\x00")
        return decoder, events

    def test_a_good_frame_passes(self):
        _, frame = _protocol()
        decoder, events = self._feed(frame, self._body(frame))
        self.assertEqual([e.kind for e in events], ["frame"])
        self.assertEqual(events[0].packet, frame.Packet(0x03, b"\x01\x02\x03\x04", 5))

    def test_each_drop_rule_counts(self):
        _, frame = _protocol()
        cases = {
            frame.REJECT_SHORT: self._body(frame, payload=b"")[:9],
            frame.REJECT_LENGTH: self._body(frame, length=3),
            frame.REJECT_CRC: self._body(frame, crc=0),
            frame.REJECT_FVER: self._body(frame, fver=2),
            frame.REJECT_TOO_LONG: self._body(frame, payload=bytes(range(1, 256)) * 4 + b"\x01" * 5),   # 1025 B
        }
        for reason, body in cases.items():
            decoder, events = self._feed(frame, body)
            self.assertEqual([(e.kind, e.reason) for e in events], [("reject", reason)], reason)
            self.assertEqual(decoder.bad_frames, 1)
        decoder = frame.StreamDecoder()
        events = decoder.feed_events(b"\x03\x11\x00")
        self.assertEqual([(e.kind, e.reason) for e in events], [("reject", frame.REJECT_COBS)])

    def test_empty_frames_between_delimiters_are_silent(self):
        _, frame = _protocol()
        decoder = frame.StreamDecoder()
        self.assertEqual(decoder.feed_events(b"\x00\x00\x00"), [])
        self.assertEqual(decoder.bad_frames, 0)

    def test_overflow_discards_until_the_next_delimiter(self):
        _, frame = _protocol()
        decoder = frame.StreamDecoder()
        garbage = b"\x07" * (frame.BP_MAX_ENCODED + 1)
        good = frame.encode_frame(frame.Packet(0x03, b"\x01\x02\x03\x04", 9))
        events = decoder.feed_events(garbage[:600])
        events += decoder.feed_events(garbage[600:] + b"\x07\x07\x00" + good)
        self.assertEqual([e.kind for e in events], ["overflow", "frame"])
        self.assertEqual(decoder.overflows, 1)
        self.assertEqual(events[1].packet.seq, 9)

    def test_exactly_the_buffer_size_is_not_an_overflow(self):
        _, frame = _protocol()
        decoder = frame.StreamDecoder()
        events = decoder.feed_events(b"\x07" * frame.BP_MAX_ENCODED + b"\x00")
        self.assertEqual([(e.kind, e.reason) for e in events], [("reject", frame.REJECT_COBS)])
        self.assertEqual(decoder.overflows, 0)

    def test_split_feeding_equals_whole_feeding(self):
        _, frame = _protocol()
        stream = GOLDEN_PROBE_WIRE + frame.encode_frame(frame.Packet(0x03, b"\x00\x00\x00\x01", 2))
        whole = frame.StreamDecoder().feed(stream)
        split = frame.StreamDecoder()
        got = []
        for i in range(len(stream)):
            got += split.feed(stream[i:i + 1])
        self.assertEqual(got, whole)
        self.assertEqual(len(whole), 2)

    def test_serial_encoder_refuses_more_than_1024_bytes(self):
        _, frame = _protocol()
        frame.encode_frame(frame.Packet(0x07, bytes(1024)))
        with self.assertRaises(ValueError):
            frame.encode_frame(frame.Packet(0x07, bytes(1025)))


if __name__ == "__main__":
    unittest.main()
