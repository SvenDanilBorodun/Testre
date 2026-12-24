# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""How a camera's connection begins (spec C, C4-10; Appendix 4 B2): each end proves to the other that it knows the preamble,
and the preamble never crosses the wire. The standard library only.

The station makes a preamble for each robot tier and hands it to the tier and to the capture process, to nobody else. The
port is one of 127.0.0.1, which every account of the PC can reach, and both ways are attacks. A stranger that connects would
put pictures into a lesson. And when a tier dies its port is free at once: a stranger that binds it in that moment would be
sent the pictures of the classroom, since a camera's connection that broke is made again without a pause. So the camera's side
says nothing but 32 random bytes until the listener has answered with a proof, and the listener believes nobody without one.

    camera -> ingest    32 random bytes
    ingest -> camera    32 random bytes, HMAC-SHA256(preamble, "ingest" + both)
    camera -> ingest    HMAC-SHA256(preamble, "camera" + both), and from here on pictures

It is the exchange ``multiprocessing.connection`` makes with its authkey (``deliver_challenge``, ``answer_challenge``).

The camera's side waits for one listener (``greet``). The listener has many to wait for, any account's program among them, so
its side is an ``Admission`` that is told what came and waits for nothing: one thread serves them all, and nobody's end hangs
on another thread waking up."""

from __future__ import annotations

import hmac
import secrets
import socket
import time

WITHIN_S = 5.0                   # both ends are on this PC: a proof took 1.1 ms on GitHub's Windows machine
_RANDOM, _PROOF = 32, 32


class NotOurs(OSError):
    """The other end does not know the preamble, or did not say so in time."""


def greet(connection: socket.socket, preamble: str) -> None:
    """The camera's side of a new connection. ``NotOurs``: nothing but random bytes went out."""
    ours = secrets.token_bytes(_RANDOM)
    connection.sendall(ours)
    said = _read(connection, _RANDOM + _PROOF)
    theirs, proof = said[:_RANDOM], said[_RANDOM:]
    if not hmac.compare_digest(proof, _proof(preamble, b"ingest", ours, theirs)):
        raise NotOurs("the listener does not know this tier's preamble")
    connection.sendall(_proof(preamble, b"camera", ours, theirs))


class Admission:
    """The ingest's side of one connection."""

    def __init__(self, preamble: str) -> None:
        self._preamble, self._ours, self._heard = preamble, secrets.token_bytes(_RANDOM), b""
        self.is_admitted = False

    @property
    def wants(self) -> int:
        """How many bytes belong to the proof still: what follows them is a picture."""
        return _RANDOM + _PROOF - len(self._heard)

    def hears(self, data: bytes) -> bytes:
        """What is to be answered, ``b""`` for nothing. ``NotOurs``: whoever it is sends no pictures."""
        begun = len(self._heard) >= _RANDOM
        self._heard += data
        theirs, proof = self._heard[:_RANDOM], self._heard[_RANDOM:]
        if len(proof) == _PROOF:
            if not hmac.compare_digest(proof, _proof(self._preamble, b"camera", theirs, self._ours)):
                raise NotOurs("a connection without this tier's preamble")
            self.is_admitted = True
        if begun or len(theirs) < _RANDOM:
            return b""
        return self._ours + _proof(self._preamble, b"ingest", theirs, self._ours)


def _proof(preamble: str, side: bytes, of_camera: bytes, of_ingest: bytes) -> bytes:
    return hmac.digest(preamble.encode("ascii"), side + of_camera + of_ingest, "sha256")


def _read(connection: socket.socket, length: int) -> bytes:
    """Exactly ``length`` bytes within ``WITHIN_S``, however slowly they are sent."""
    end, before, said = time.monotonic() + WITHIN_S, connection.gettimeout(), b""
    try:
        while len(said) < length:
            connection.settimeout(max(0.001, end - time.monotonic()))
            part = connection.recv(length - len(said))
            if not part:
                raise NotOurs("the other end closed the connection before it had proved anything")
            said += part
    except TimeoutError:
        raise NotOurs("the other end proved nothing in time") from None
    finally:
        connection.settimeout(before)
    return said
