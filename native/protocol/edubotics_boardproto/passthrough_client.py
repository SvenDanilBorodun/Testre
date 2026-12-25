# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The servo bus of an assembled arm, reached through its board (spec B, B10; appendix protocol §3.5).

``BoardPassthroughBus`` has the methods of today's ``FeetechBus`` that provisioning uses, so
``tools/feetech_provision.provision(bus, …)`` runs on it unchanged. It is for a servo swapped on a finished kit, in our
workshop: the arm link never uses it, and without the provisioning authority's signature the board opens nothing.

``client`` is a board client with a session (``command(name, fields)`` → ``code``, ``detail``, ``replies``; the arm link's
``BoardClient`` with ``host_kind`` provisioning). ``sign_challenge(message)`` answers the DER signature over those 64
bytes; no key ever comes near this module. ``bus_error`` is what a missing or bad reply raises: the tool passes its own
``FeetechBusError``, because it catches that one.
"""

from __future__ import annotations

import os
import sys

DOMAIN = b"EDUBOTICS-PROVISION-V1"
TIMEOUT_MS = 500                # the board's most (FX-D1): an EEPROM commit takes the tool's 200 ms and more
ATTEMPTS = 3                    # of a packet whose answer was lost between the board and this computer
BUSY_ATTEMPTS = 30              # the board's 2 s after a start or a wrong signature
BUSY_WAIT_S = 0.1
PING, READ, WRITE = 1, 2, 3


class PassthroughError(Exception):
    """The board refused or did not answer (``code``, ``detail``), or the servo did not answer (``code`` ``""``)."""

    def __init__(self, text: str, code: str = "", detail: int = 0):
        super().__init__(text)
        self.code = code
        self.detail = detail


def der_to_raw(der: bytes) -> bytes:
    """r‖s, by the one parser ``sign_release.sh`` uses."""
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "firmware", "hat_a")
    if folder not in sys.path:
        sys.path.append(folder)
    import sig_der_to_raw  # noqa: PLC0415 - a workshop tool of the repository, never in the app

    return sig_der_to_raw.der_to_raw(der)


def challenge_message(fields: dict) -> bytes:
    """What the signature of a PROV_CHALLENGE_ACK covers."""
    return bytes(fields["nonce"]) + bytes(fields["mac"]) + fields["counter"].to_bytes(4, "little") + DOMAIN


def packet(servo_id: int, instruction: int, params: bytes = b"") -> bytes:
    body = bytes([servo_id, len(params) + 2, instruction]) + params
    return b"\xff\xff" + body + bytes([~sum(body) & 0xFF])


class BoardPassthroughBus:
    """See the module docstring. ``unlock`` first; ``close`` restarts the board, which probes its arm again."""

    def __init__(self, client, sign_challenge, *, bus_error=PassthroughError, sleep=None):
        import time  # noqa: PLC0415

        self._client = client
        self._sign = sign_challenge
        self._bus_error = bus_error
        self._sleep = sleep or time.sleep
        self._open = False

    # ── the gate ───────────────────────────────────────────────────────────
    def _ask(self, name: str, fields=None):
        """A command of the gate; ``busy`` is asked again."""
        for _ in range(BUSY_ATTEMPTS):
            result = self._client.command(name, fields)
            if result.code != "busy":
                break
            self._sleep(BUSY_WAIT_S)
        if result.code != "ok":
            raise PassthroughError(f"the board refused {name}: {result.code} ({result.detail})", result.code, result.detail)
        return result

    def unlock(self) -> None:
        for _ in range(ATTEMPTS):
            told = dict(self._ask("PROV_CHALLENGE").replies).get("PROV_CHALLENGE_ACK")
            if told is not None:
                break
        else:
            raise PassthroughError("the board's challenge did not arrive")
        self._ask("PROV_UNLOCK", {"sig": der_to_raw(self._sign(challenge_message(told)))})
        self._open = True

    def close(self) -> None:
        """The way out is a restart of the board."""
        if self._open:
            self._open = False
            self._ask("PASSTHROUGH_END")

    # ── one packet ─────────────────────────────────────────────────────────
    def _exchange(self, pkt: bytes, replies: int):
        """The servo's status packet as it came (b"" when none was expected); raises when none came."""
        for _ in range(ATTEMPTS):
            result = self._client.command("PASSTHROUGH", {"timeout_ms": TIMEOUT_MS, "expected_replies": replies, "pkt": pkt})
            if result.code == "busy":
                continue
            if result.code != "ok":
                raise PassthroughError(f"the board refused a packet: {result.code} (register {result.detail})", result.code,
                                       result.detail)
            if not replies:
                return b""
            told = dict(result.replies).get("PASSTHROUGH_REPLY")
            if told is None:
                continue           # done, and its answer lost: every packet here may be sent twice (absolute values)
            if not told["n_replies"]:
                raise self._bus_error("timeout waiting for a status packet")
            return bytes(told["bytes"])
        raise PassthroughError("the board did not answer", "busy")        # no servo's silence

    def _status(self, servo_id: int, instruction: int, params: bytes = b""):
        """(error byte, parameters) of the servo's answer."""
        raw = self._exchange(packet(servo_id, instruction, params), 1)
        if len(raw) < 6 or raw[2] != servo_id or raw[3] != len(raw) - 4:
            raise self._bus_error(f"unexpected reply {raw.hex()} (want id={servo_id})")
        return raw[4], raw[5:-1]

    # ── FeetechBus's methods ───────────────────────────────────────────────
    def ping(self, servo_id: int, timeout_s=None) -> bool:
        try:
            self._status(servo_id, PING)
            return True
        except self._bus_error as exc:
            if getattr(exc, "code", ""):
                raise
            return False

    def read(self, servo_id: int, addr: int, length: int):
        error, params = self._status(servo_id, READ, bytes([addr, length]))
        if len(params) != length:
            raise self._bus_error(f"unexpected reply of {len(params)} bytes (want {length})")
        return error, params

    def read_u16(self, servo_id: int, addr: int) -> int:
        return int.from_bytes(self.read(servo_id, addr, 2)[1], "little")

    def write(self, servo_id: int, addr: int, data: bytes, await_status: bool = True) -> int:
        params = bytes([addr]) + bytes(data)
        if not await_status:
            self._exchange(packet(servo_id, WRITE, params), 0)
            return 0
        return self._status(servo_id, WRITE, params)[0]

    def sync_read(self, addr: int, length: int, ids) -> dict:
        """One READ per id (the board forwards no SYNC_READ): ``{id: (error, data)}`` of those that answered."""
        out = {}
        for servo_id in ids:
            try:
                out[servo_id] = self.read(servo_id, addr, length)
            except self._bus_error as exc:
                if getattr(exc, "code", ""):
                    raise
        return out
