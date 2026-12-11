# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Framing of the board protocol and the arm-link IPC (appendix protocol §1, §3.8). Stdlib only.

Serial link: every frame on the wire is ``COBS(body) ‖ 0x00`` with
``body = header(fver u8, type u8, seq u16, len u16) ‖ payload ‖ crc32``, the CRC being
CRC-32/ISO-HDLC (``zlib.crc32``) over header and payload, little-endian. A sender writes
one extra ``0x00`` before its first frame after opening a port (:func:`encode_wire`).
COBS is the shortest form: a final full 254-byte block ends the encoding, and the
decoder refuses the one other spelling of the same data, so an accepted frame always
re-encodes to the bytes it arrived as.

IPC: ``header(fver u8, type u8, seq u16, len u32) ‖ payload ‖ crc32``, no COBS (the pipe
keeps message boundaries), at most ``IPC_MAX_PAYLOAD`` payload bytes.
"""

from __future__ import annotations

import struct
import zlib
from typing import NamedTuple, Optional

from ._generated import (
    BP_MAX_ENCODED,
    BP_MAX_PAYLOAD,
    CRC_SIZE,
    FRAME_OVERHEAD,
    FRAME_REJECT_COBS as REJECT_COBS,
    FRAME_REJECT_CRC as REJECT_CRC,
    FRAME_REJECT_FVER as REJECT_FVER,
    FRAME_REJECT_LENGTH as REJECT_LENGTH,
    FRAME_REJECT_OVERFLOW as REJECT_OVERFLOW,
    FRAME_REJECT_SHORT as REJECT_SHORT,
    FRAME_REJECT_TOO_LONG as REJECT_TOO_LONG,
    FVER,
    HEADER_SIZE,
    IPC_FVER,
    IPC_HEADER_SIZE,
    IPC_MAX_PAYLOAD,
)

__all__ = [
    "Packet", "FrameError", "StreamEvent", "StreamDecoder",
    "crc32", "cobs_encode", "cobs_decode",
    "encode_frame", "encode_wire", "decode_frame", "encode_ipc", "decode_ipc",
    "REJECT_COBS", "REJECT_SHORT", "REJECT_LENGTH", "REJECT_TOO_LONG", "REJECT_CRC", "REJECT_FVER",
    "REJECT_OVERFLOW", "FLUSH",
]

FLUSH = b"\x00"
_HEADER = struct.Struct("<BBHH")
_IPC_HEADER = struct.Struct("<BBHI")
_CRC = struct.Struct("<I")


class Packet(NamedTuple):
    """One frame's content: message type, payload bytes, per-direction sequence number."""
    type: int
    payload: bytes
    seq: int = 0


class FrameError(ValueError):
    """A frame the decoder drops; ``reason`` is one of the REJECT_* numbers."""

    def __init__(self, reason: int, text: str) -> None:
        super().__init__(text)
        self.reason = reason


def crc32(data: bytes, crc: int = 0) -> int:
    """CRC-32/ISO-HDLC; ``crc`` continues a previous value (``zlib.crc32`` semantics)."""
    return zlib.crc32(data, crc) & 0xFFFFFFFF


def cobs_encode(data: bytes) -> bytes:
    """COBS, shortest form (no empty block after a final full 254-byte block)."""
    out = bytearray()
    segments = bytes(data).split(b"\x00")
    last = len(segments) - 1
    for index, segment in enumerate(segments):
        pos = 0
        while len(segment) - pos >= 254:
            out.append(0xFF)
            out += segment[pos:pos + 254]
            pos += 254
        rest = segment[pos:]
        if index == last and not rest and pos > 0:
            break
        out.append(len(rest) + 1)
        out += rest
    return bytes(out)


def cobs_decode(enc: bytes) -> bytes:
    """Strict inverse of :func:`cobs_encode`; anything else raises :class:`FrameError`."""
    n = len(enc)
    if n == 0 or 0 in enc:
        raise FrameError(REJECT_COBS, "empty or contains a zero")
    out = bytearray()
    i = 0
    prev = 0
    while i < n:
        code = enc[i]
        i += 1
        k = code - 1
        if k > n - i:
            raise FrameError(REJECT_COBS, "a block runs past the end")
        out += enc[i:i + k]
        i += k
        if i < n:
            if code != 0xFF:
                out.append(0)
        elif code == 0x01 and prev == 0xFF:
            raise FrameError(REJECT_COBS, "an empty block after a final full block")
        prev = code
    return bytes(out)


def _body(packet: Packet) -> bytes:
    payload = bytes(packet.payload)
    if len(payload) > BP_MAX_PAYLOAD:
        raise ValueError(f"payload of {len(payload)} bytes exceeds BP_MAX_PAYLOAD {BP_MAX_PAYLOAD}")
    head = _HEADER.pack(FVER, packet.type, packet.seq, len(payload)) + payload
    return head + _CRC.pack(zlib.crc32(head) & 0xFFFFFFFF)


def encode_frame(packet: Packet) -> bytes:
    """``COBS(body) ‖ 0x00`` of one packet."""
    return cobs_encode(_body(packet)) + b"\x00"


def encode_wire(*packets: Packet) -> bytes:
    """What a sender writes after opening a port: the flush byte, then each frame."""
    return FLUSH + b"".join(encode_frame(p) for p in packets)


def decode_frame(enc: bytes) -> Packet:
    """One frame between delimiters (COBS-encoded, no ``0x00``) → :class:`Packet`.

    Drop order (shared with the C decoder): COBS, short, length, too long, CRC, framing version."""
    body = cobs_decode(enc)
    n = len(body)
    if n < FRAME_OVERHEAD:
        raise FrameError(REJECT_SHORT, f"{n} bytes is shorter than header and CRC")
    fver, type_id, seq, length = _HEADER.unpack_from(body, 0)
    if length != n - FRAME_OVERHEAD:
        raise FrameError(REJECT_LENGTH, f"len {length} disagrees with {n - FRAME_OVERHEAD} payload bytes")
    if length > BP_MAX_PAYLOAD:
        raise FrameError(REJECT_TOO_LONG, f"len {length} exceeds BP_MAX_PAYLOAD")
    if _CRC.unpack_from(body, n - CRC_SIZE)[0] != zlib.crc32(body[:n - CRC_SIZE]) & 0xFFFFFFFF:
        raise FrameError(REJECT_CRC, "CRC mismatch")
    if fver != FVER:
        raise FrameError(REJECT_FVER, f"framing version {fver}")
    return Packet(type_id, body[HEADER_SIZE:n - CRC_SIZE], seq)


class StreamEvent(NamedTuple):
    """``kind`` "frame" (``packet``), "reject" (``reason``) or "overflow"; ``encoded`` = the bytes between delimiters."""
    kind: str
    packet: Optional[Packet] = None
    reason: Optional[int] = None
    encoded: bytes = b""


class StreamDecoder:
    """Bounded stream decoder: frames between ``0x00`` delimiters, at most ``BP_MAX_ENCODED`` bytes each.

    More bytes than the buffer holds before a delimiter → the frame is discarded up to the next
    delimiter and ``overflows`` counts it once; every dropped frame counts in ``bad_frames``
    (the board reports it as HEALTH ``rx_bad_frames``). Empty frames (consecutive delimiters,
    the flush byte) are skipped silently."""

    def __init__(self, max_encoded: int = BP_MAX_ENCODED) -> None:
        self._max = max_encoded
        self._buf = bytearray()
        self._overflow = False
        self.frames = 0
        self.bad_frames = 0
        self.overflows = 0

    def feed_events(self, data: bytes) -> list:
        events = []
        start = 0
        n = len(data)
        while start < n:
            z = data.find(0, start)
            end = n if z < 0 else z
            if not self._overflow and end > start:
                if len(self._buf) + (end - start) > self._max:
                    self._overflow = True
                    self._buf.clear()
                    self.overflows += 1
                    events.append(StreamEvent("overflow", reason=REJECT_OVERFLOW))
                else:
                    self._buf += data[start:end]
            if z < 0:
                break
            if self._overflow:
                self._overflow = False
            elif self._buf:
                enc = bytes(self._buf)
                self._buf.clear()
                try:
                    packet = decode_frame(enc)
                except FrameError as exc:
                    self.bad_frames += 1
                    events.append(StreamEvent("reject", reason=exc.reason, encoded=enc))
                else:
                    self.frames += 1
                    events.append(StreamEvent("frame", packet=packet, encoded=enc))
            start = z + 1
        return events

    def feed(self, data: bytes) -> list:
        """The packets of every frame ``data`` completes (drops are only counted)."""
        return [e.packet for e in self.feed_events(data) if e.kind == "frame"]


def encode_ipc(packet: Packet) -> bytes:
    """One IPC body: header ‖ payload ‖ crc32 (sent whole with ``send_bytes``)."""
    payload = bytes(packet.payload)
    if len(payload) > IPC_MAX_PAYLOAD:
        raise ValueError(f"payload of {len(payload)} bytes exceeds IPC_MAX_PAYLOAD {IPC_MAX_PAYLOAD}")
    head = _IPC_HEADER.pack(IPC_FVER, packet.type, packet.seq, len(payload)) + payload
    return head + _CRC.pack(zlib.crc32(head) & 0xFFFFFFFF)


def decode_ipc(body: bytes) -> Packet:
    """The inverse of :func:`encode_ipc`; drop order as for a serial frame."""
    n = len(body)
    overhead = IPC_HEADER_SIZE + CRC_SIZE
    if n < overhead:
        raise FrameError(REJECT_SHORT, f"{n} bytes is shorter than header and CRC")
    fver, type_id, seq, length = _IPC_HEADER.unpack_from(body, 0)
    if length != n - overhead:
        raise FrameError(REJECT_LENGTH, f"len {length} disagrees with {n - overhead} payload bytes")
    if length > IPC_MAX_PAYLOAD:
        raise FrameError(REJECT_TOO_LONG, f"len {length} exceeds IPC_MAX_PAYLOAD")
    if _CRC.unpack_from(body, n - CRC_SIZE)[0] != zlib.crc32(memoryview(body)[:n - CRC_SIZE]) & 0xFFFFFFFF:
        raise FrameError(REJECT_CRC, "CRC mismatch")
    if fver != IPC_FVER:
        raise FrameError(REJECT_FVER, f"framing version {fver}")
    return Packet(type_id, bytes(body[IPC_HEADER_SIZE:n - CRC_SIZE]), seq)
