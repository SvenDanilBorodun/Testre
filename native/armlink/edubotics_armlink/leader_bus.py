# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The leader's Feetech bus, read-only (spec B, B13; appendix protocol §6.5; FX-E5).

The arm link never writes to a leader: a leader that is not structurally limp is refused, never repaired
(owner Q-B2, D-B20). So this bus can only ask — PING (0x01), READ (0x02) and SYNC_READ (0x82) — and
``_send`` is the one function in ``edubotics_armlink`` that writes to a leader port: its first statement
refuses every other instruction byte at run time, before a byte leaves (a WRITE as the literal 3 included,
not only by name), and its second an id outside 0–253 (the broadcast id 0xFE for SYNC_READ alone) or a
parameter byte 0xFF, so no request can carry a packet of its own inside it. The bus holds its port alone:
it shows only its reads and ``close``, and discovery hands out the bus, never the port (owner decision D2).
``test_native_armlink_fences.py`` holds all of it with the AST.

Framing is Feetech's (Dynamixel 1.0): ``FF FF id len instr params checksum``, the checksum
``~(id + len + instr + params) & 0xFF``; a servo answers ``FF FF id len error params checksum``. Each
request clears what is waiting on the port first and then reads replies until its deadline on the injected
clock (PING: 20 ms, appendix protocol §4.2). The transport is B13a's ``Transport`` at 1 000 000 baud.
"""

from __future__ import annotations

from typing import Optional

from . import clock as _clock

INSTR_PING = 0x01
INSTR_READ = 0x02
INSTR_SYNC_READ = 0x82
READ_ONLY_INSTRUCTIONS = frozenset({INSTR_PING, INSTR_READ, INSTR_SYNC_READ})
BROADCAST_ID = 0xFE
REPLY_TIMEOUT_S = 0.02            # per servo (appendix protocol §4.2)
_NS_PER_S = 1_000_000_000


class LeaderWriteRefused(PermissionError):
    """A request that is not a read, or one that could frame a packet of its own, reached the leader bus's send
    function: nothing was sent."""


def checksum(body: bytes) -> int:
    return (~sum(body)) & 0xFF


ANSWER_LATE_S = 0.1                      # one answer may come this much later than REPLY_TIMEOUT_S …
CHECK_PATIENCE_S = 0.5                  # … and all the answers of one check together


class Patience:
    """What a check may wait beyond ``REPLY_TIMEOUT_S`` for answers a busy PC hands over late: ``ANSWER_LATE_S`` for one, and
    ``left_ns`` for all of them together, which is what bounds the check. Measured on a Mac at a load of 45: 37 of 14 452
    answers came later than 20 ms, the latest after 41, several in a row, and none was lost."""

    def __init__(self):
        self.left_ns = int(CHECK_PATIENCE_S * _NS_PER_S)

    def for_one_ns(self) -> int:
        return max(0, min(self.left_ns, int(ANSWER_LATE_S * _NS_PER_S)))


class LeaderBus:
    """A plain adapter's Feetech bus, read-only, on B13a's transport (opened at 1 000 000 baud)."""

    def __init__(self, transport, *, clock=_clock.SYSTEM, timeout_s: float = REPLY_TIMEOUT_S):
        self._transport = transport
        self._clock = clock
        self._timeout_ns = int(timeout_s * _NS_PER_S)
        self._buf = bytearray()
        self._looked_last = False

    # ── the one send ───────────────────────────────────────────────────────
    def _send(self, instr: int, sid: int, params: bytes = b"") -> None:
        if instr not in READ_ONLY_INSTRUCTIONS:
            raise LeaderWriteRefused(f"instruction 0x{instr:02x} is not a read: the leader bus never writes")
        if (sid == BROADCAST_ID) != (instr == INSTR_SYNC_READ) or sid > BROADCAST_ID or 0xFF in params:
            raise LeaderWriteRefused(f"id {sid} or a 0xFF byte could frame a packet inside the request")
        body = bytes([sid, len(params) + 2, instr]) + bytes(params)
        port = self._transport.port
        if hasattr(port, "reset_input_buffer"):
            port.reset_input_buffer()
        self._buf.clear()
        self._looked_last = False                       # once for a question: a line that babbles has no end
        self._transport.write(b"\xff\xff" + body + bytes([checksum(body)]))

    # ── replies ────────────────────────────────────────────────────────────
    def _status(self, deadline_ns: int):
        """The next well-formed status packet ``(id, error, params)``, or None by the deadline, after one last look at what
        lies in the port by then: a program that stood still finds its answer there."""
        while True:
            packet = self._take_packet()
            if packet is not None:
                return packet
            if self._clock.monotonic_ns() >= deadline_ns:
                if self._looked_last or not self._transport.port.in_waiting:
                    return None
                self._looked_last = True
            data, _arrival = self._transport.read_chunk()
            self._buf += data

    def _take_packet(self):
        buf = self._buf
        while len(buf) >= 6:
            if buf[0] != 0xFF or buf[1] != 0xFF or buf[2] == 0xFF:
                del buf[0]
                continue
            length = buf[3]
            if length < 2:
                del buf[0]
                continue
            if len(buf) < length + 4:
                return None
            packet = bytes(buf[:length + 4])
            if checksum(packet[2:-1]) != packet[-1]:
                del buf[0]
                continue
            del buf[:length + 4]
            return packet[2], packet[4], packet[5:-1]
        return None

    def close(self) -> None:
        """Close the port (the bus is its only holder)."""
        self._transport.close()

    def _deadline(self, servos: int = 1) -> int:
        return self._clock.monotonic_ns() + self._timeout_ns * servos

    # ── the reads ──────────────────────────────────────────────────────────
    def _answer(self, sid: int, size: int, patience: Optional[Patience]) -> Optional[tuple]:
        """``(error byte, data)`` of servo ``sid``'s answer with ``size`` data bytes, or None by the deadline, which
        ``patience`` puts off. Any other packet answers an older question, come late, and is passed over."""
        due = self._deadline()
        until = due + (0 if patience is None else patience.for_one_ns())
        reply = None
        while reply is None and (packet := self._status(until)) is not None:
            if packet[0] == sid and len(packet[2]) == size:
                reply = packet[1], packet[2]
        if patience is not None:
            patience.left_ns -= max(0, self._clock.monotonic_ns() - due)
        return reply

    def ping(self, sid: int, patience: Optional[Patience] = None) -> bool:
        """Whether servo ``sid`` answers a PING (its answer alone carries no data)."""
        self._send(INSTR_PING, sid)
        return self._answer(sid, 0, patience) is not None

    def read(self, sid: int, addr: int, size: int, patience: Optional[Patience] = None) -> Optional[tuple]:
        """``(error byte, data)`` of a READ, or None when the servo does not answer it whole."""
        self._send(INSTR_READ, sid, bytes([addr, size]))
        return self._answer(sid, size, patience)

    def read_u16(self, sid: int, addr: int) -> Optional[int]:
        reply = self.read(sid, addr, 2)
        return None if reply is None else reply[1][0] | (reply[1][1] << 8)

    def sync_read(self, addr: int, size: int, ids) -> dict:
        """``{id: (error byte, data)}`` for every listed servo that answered a SYNC_READ (in list order; the
        first one missing ends the chain, as on the bus)."""
        ids = list(ids)
        self._send(INSTR_SYNC_READ, BROADCAST_ID, bytes([addr, size]) + bytes(ids))
        deadline = self._deadline(len(ids))
        out = {}
        for _ in ids:
            reply = self._status(deadline)
            if reply is None:
                break
            sid, error, data = reply
            if sid in ids and len(data) == size:
                out[sid] = (error, data)
        return out
