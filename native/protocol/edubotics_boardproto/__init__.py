# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The EduBotics board protocol, Python side (stdlib only; shipped in the app).

``frame`` is the hand-written framing (COBS, CRC-32, the stream decoder, the IPC body);
``_generated`` and ``codes`` are rendered from ``native/protocol/bp_schema.py``.

    packet = pack("HEARTBEAT", {"session_nonce": 7}, seq=3)
    wire = frame.encode_wire(packet)
    name, fields = unpack(packet)
"""

from __future__ import annotations

from . import codes, frame
from ._generated import (
    BP_PROTOCOL_VERSION,
    IPC_VERSION,
    SCHEMA_HASH,
    EncodeError,
    MessageError,
    decode,
    encode,
)
from .frame import Packet

__all__ = [
    "BP_PROTOCOL_VERSION", "IPC_VERSION", "SCHEMA_HASH", "EncodeError", "MessageError", "Packet",
    "codes", "decode", "encode", "frame", "pack", "unpack",
]


def pack(name: str, fields: dict | None = None, seq: int = 0) -> Packet:
    """A :class:`Packet` of message ``name`` (constants and ``reserved`` fields may be left out)."""
    type_id, payload = encode(name, fields)
    return Packet(type_id, payload, seq)


def unpack(packet: Packet, family: str = "board") -> tuple:
    """``(name, fields)`` of a received packet; raises :class:`MessageError` on a refused payload.

    A serial packet carries a board-family message: an IPC id there is an unknown type."""
    return decode(packet.type, packet.payload, family)
