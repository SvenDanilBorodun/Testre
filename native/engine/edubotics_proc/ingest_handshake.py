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

It is the exchange ``multiprocessing.connection`` makes with its authkey (``deliver_challenge``, ``answer_challenge``)."""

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


def admit(connection: socket.socket, preamble: str) -> None:
    """The ingest's side. ``NotOurs``: whoever it is sends no pictures."""
    theirs, ours = _read(connection, _RANDOM), secrets.token_bytes(_RANDOM)
    connection.sendall(ours + _proof(preamble, b"ingest", theirs, ours))
    if not hmac.compare_digest(_read(connection, _PROOF), _proof(preamble, b"camera", theirs, ours)):
        raise NotOurs("a connection without this tier's preamble")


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
