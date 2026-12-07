# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Seeded random and mutated byte streams through the Python decoders (spec B, B01 acceptance 5).

The twin of ``bp_host robust``: the same SplitMix64 draws in the same order build the same
streams from the same frame pool (the board-family frames of ``codec_v0.json``, in file order),
so both decoders' results fold into the same CRC-32 digest when they agree frame by frame.
Every accepted frame must re-encode to the bytes it arrived as, and every decoded message to
its payload (an extensible message: to the payload's prefix it understood).
"""

from __future__ import annotations

import json
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_HERE, "..", "..", "protocol"))

from edubotics_boardproto import _generated as codec  # noqa: E402
from edubotics_boardproto import frame  # noqa: E402

MASK = 0xFFFFFFFFFFFFFFFF
EXTENSIBLE = {m["id"] for m in codec.MESSAGES if m["size"] == "E"}


class Rng:
    def __init__(self, seed):
        self.state = seed & MASK

    def next(self):
        self.state = (self.state + 0x9E3779B97F4A7C15) & MASK
        z = self.state
        z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
        return z ^ (z >> 31)

    def bytes(self, n):
        out = bytearray()
        while len(out) < n:
            out += self.next().to_bytes(8, "little")
        return out[:n]


def load_pool(vectors_path):
    with open(vectors_path, encoding="utf-8") as fh:
        cases = json.load(fh)["cases"]
    return [bytes.fromhex(c["frame"]) for c in cases if c["kind"] == "msg" and c["type"] < 0x80]


def _mutate(rng, s):
    n = len(s)
    if n == 0:
        s.append(rng.next() & 0xFF)
        return
    op = rng.next() % 6
    if op == 0:
        pos = rng.next() % n
        x = 1 + rng.next() % 255
        s[pos] ^= x
    elif op == 1:
        pos = rng.next() % n
        s[pos] = 0
    elif op == 2:
        pos = rng.next() % (n + 1)
        s.insert(pos, rng.next() & 0xFF)
    elif op == 3:
        pos = rng.next() % n
        del s[pos]
    elif op == 4:
        pos = rng.next() % (n + 1)
        del s[pos:]
    else:
        a = rng.next() % n
        length = 1 + rng.next() % min(16, n - a)
        chunk = s[a:a + length]
        pos = rng.next() % (n + 1)
        s[pos:pos] = chunk


def make_stream(rng, pool, types):
    mode = rng.next() % 8
    s = bytearray()
    if mode == 0:
        length = rng.next() % 96
        s += bytes(0 if b % 8 == 0 else b for b in rng.bytes(length))
    elif mode == 1:
        r = rng.next()
        v = 1 + (r >> 8) % 255
        s += bytes([v]) * (1090 + r % 40)
        if rng.next() % 2:
            s += pool[rng.next() % len(pool)]
    elif mode <= 4:
        if rng.next() % 2:
            s.append(0)
        for _ in range(1 + rng.next() % 3):
            s += pool[rng.next() % len(pool)]
        for _ in range((mode - 2) + rng.next() % 2):
            _mutate(rng, s)
    elif mode == 5:
        type_id, base = types[rng.next() % len(types)]
        r = rng.next() % 4
        if r == 0:
            length = base
        elif r == 1:
            length = base + rng.next() % 40
        elif r == 2:
            length = rng.next() % (base + 2)
        else:
            length = base + 16 * (rng.next() % 4)
        length = min(length, codec.BP_MAX_PAYLOAD)
        payload = rng.bytes(length)
        seq = rng.next() & 0xFFFF
        s += frame.encode_frame(frame.Packet(type_id, bytes(payload), seq))
        if rng.next() % 4 == 0:
            _mutate(rng, s)
    elif mode == 6:
        s += frame.cobs_encode(bytes(rng.bytes(rng.next() % 40))) + b"\x00"
    else:
        # A CRC-valid body with a random header: framing version, type and length field.
        length = 1025 + rng.next() % 8 if rng.next() % 16 == 0 else rng.next() % 30
        fver = rng.next() % 3
        type_id = rng.next() & 0xFF
        seq = rng.next() & 0xFFFF
        field = length + (1 if rng.next() % 8 == 0 else 0)
        body = bytes([fver, type_id]) + seq.to_bytes(2, "little") + field.to_bytes(2, "little") + rng.bytes(length)
        body += frame.crc32(body).to_bytes(4, "little")
        s += frame.cobs_encode(body) + b"\x00"
    return bytes(s)


def run(vectors_path, seed, count):
    """Feed ``count`` streams; return the stats dict (``digest`` equals ``bp_host robust``'s)."""
    pool = load_pool(vectors_path)
    types = [(m["id"], codec.min_size(m["id"])) for m in codec.MESSAGES if m["id"] < 0x80]
    rng = Rng(seed)
    digest = 0
    stats = {"frames": 0, "msgs_ok": 0, "overflows": 0, "violations": 0,
             "frame_rejects": [0] * 7, "msg_rejects": [0] * 3}
    crc = frame.crc32
    for _ in range(count):
        decoder = frame.StreamDecoder()
        for event in decoder.feed_events(make_stream(rng, pool, types)):
            if event.kind == "frame":
                packet = event.packet
                stats["frames"] += 1
                if frame.encode_frame(packet) != event.encoded + b"\x00":
                    stats["violations"] += 1
                payload = packet.payload
                rec = (b"F" + bytes([packet.type]) + packet.seq.to_bytes(2, "little")
                       + len(payload).to_bytes(2, "little") + payload)
                try:
                    name, fields = codec.decode(packet.type, payload, "board")
                except codec.MessageError as exc:
                    stats["msg_rejects"][exc.reason - 1] += 1
                    digest = crc(rec + bytes([exc.reason]), digest)
                    continue
                stats["msgs_ok"] += 1
                digest = crc(rec + b"\x00", digest)
                digest = crc(codec.flat(name, fields).encode("ascii"), digest)
                _, again = codec.encode(name, fields)
                if packet.type in EXTENSIBLE:
                    if payload[:len(again)] != again or len(again) < codec.min_size(packet.type):
                        stats["violations"] += 1
                elif again != payload:
                    stats["violations"] += 1
            elif event.kind == "overflow":
                stats["overflows"] += 1
                stats["frame_rejects"][event.reason - 1] += 1
                digest = crc(b"O", digest)
            else:
                stats["frame_rejects"][event.reason - 1] += 1
                digest = crc(b"R" + bytes([event.reason]), digest)
        digest = crc(b"E" + decoder.frames.to_bytes(4, "little") + decoder.bad_frames.to_bytes(4, "little")
                     + decoder.overflows.to_bytes(4, "little"), digest)
    stats["digest"] = f"{digest:08x}"
    return stats


if __name__ == "__main__":
    path = os.path.join(_HERE, "..", "..", "protocol", "vectors", "codec_v0.json")
    print(run(path, int(sys.argv[1], 0) if len(sys.argv) > 1 else 0xB01, int(sys.argv[2]) if len(sys.argv) > 2 else 1000))
