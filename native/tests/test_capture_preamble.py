# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The proof both ends of a camera's connection give (spec C, C4-10; Appendix 4 B2; ``edubotics_proc/ingest_handshake.py``).
The attacks through the real ingest are ``test_capture_ingest.py``'s, the camera's side against a stranger
``test_capture_fidelity.py``'s."""

from __future__ import annotations

import contextlib
from pathlib import Path
import socket
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import capture_rig  # noqa: E402
from edubotics_proc import ingest_handshake  # noqa: E402  (capture_rig put native/engine on the path)

pytestmark = pytest.mark.depsfree
PREAMBLE = "kR3v-" + "p" * 38


def exchange(camera, ingest) -> tuple:
    """``camera(connection)`` and ``ingest(connection)`` on the two ends; what each raised, ``None`` for nothing."""
    ends = socket.socketpair()
    raised: list = [None, None]

    def run(number: int, side) -> None:
        try:
            side(ends[number])
        except OSError as error:
            raised[number] = error
            ends[number].close()
    threads = [threading.Thread(target=run, args=(number, side), daemon=True) for number, side in enumerate((camera, ingest))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
        assert not thread.is_alive()
    for end in ends:
        end.close()
    return tuple(raised)


def camera(preamble: str = PREAMBLE):
    return lambda connection: ingest_handshake.greet(connection, preamble)


def ingest(preamble: str = PREAMBLE):
    return lambda connection: capture_rig.admit(connection, preamble)


def test_two_that_know_the_same_preamble_agree():
    assert exchange(camera(), ingest()) == (None, None)


def test_nobody_agrees_with_one_that_knows_another():
    mine, theirs = exchange(camera(), ingest("another one"))
    assert isinstance(mine, ingest_handshake.NotOurs) and isinstance(theirs, OSError)


def test_the_preamble_is_never_on_the_wire_and_no_exchange_is_like_another():
    seen: list = []

    class Tapped:
        def __init__(self, connection) -> None:
            self._connection = connection

        def sendall(self, data) -> None:
            seen.append(bytes(data))
            self._connection.sendall(data)

        def __getattr__(self, name):
            return getattr(self._connection, name)
    for _ in range(2):
        assert exchange(lambda end: camera()(Tapped(end)), lambda end: ingest()(Tapped(end))) == (None, None)
    assert len(seen) == 6 and len(set(seen)) == 6
    assert not [data for data in seen if PREAMBLE.encode() in data or PREAMBLE.encode()[:8] in data]


def test_an_answer_that_was_heard_once_opens_nothing_later():
    """A stranger that saw one exchange plays it again, on either side."""
    said: dict = {"camera": [], "ingest": []}

    class Tapped:
        def __init__(self, connection, into: list) -> None:
            self._connection, self._into = connection, into

        def sendall(self, data) -> None:
            self._into.append(bytes(data))
            self._connection.sendall(data)

        def __getattr__(self, name):
            return getattr(self._connection, name)
    exchange(lambda end: camera()(Tapped(end, said["camera"])), lambda end: ingest()(Tapped(end, said["ingest"])))

    def replayed(lines: list):
        def play(end) -> None:
            for line in lines:
                end.sendall(line)
            end.recv(1000)
        return play
    assert isinstance(exchange(replayed(said["camera"]), ingest())[1], ingest_handshake.NotOurs)
    assert isinstance(exchange(camera(), replayed(said["ingest"]))[0], ingest_handshake.NotOurs)


def test_a_proof_sent_back_to_where_it_came_from_proves_nothing():
    """The two sides' proofs differ, or a stranger would let the ingest itself answer the camera's question."""
    def mirror(end) -> None:
        end.sendall(b"\1" * 32)
        end.sendall(ingest_handshake._read(end, 64)[32:])
        end.recv(9)
    assert isinstance(exchange(mirror, ingest())[1], ingest_handshake.NotOurs)


def test_one_byte_at_a_time_is_a_proof_as_well():
    """The listener takes what came, in whatever pieces, and nothing of what follows the proof."""
    admission, ours = ingest_handshake.Admission(PREAMBLE), b"\1" * 32
    answers = [admission.hears(ours[at:at + 1]) for at in range(32)]
    assert answers[:-1] == [b""] * 31 and len(answers[-1]) == 64 and admission.wants == 32
    proof = ingest_handshake._proof(PREAMBLE, b"camera", ours, answers[-1][:32])
    assert [admission.hears(proof[at:at + 1]) for at in range(32)] == [b""] * 32
    assert admission.is_admitted and admission.wants == 0


def test_a_listener_that_drips_is_given_up_as_well(monkeypatch):
    """The time is the proof's, not one byte's: a camera waited for as long as somebody kept sending."""
    monkeypatch.setattr(ingest_handshake, "WITHIN_S", 0.5)

    def drips(end) -> None:
        with contextlib.suppress(OSError):       # nobody listens any more
            for _ in range(30):
                end.sendall(b"\0")
                time.sleep(0.1)
    begun = time.monotonic()
    ours, theirs = socket.socketpair()
    dripping = threading.Thread(target=drips, args=(theirs,), daemon=True)
    dripping.start()
    with pytest.raises(OSError):
        ingest_handshake.greet(ours, PREAMBLE)
    assert time.monotonic() - begun < 1.5
    ours.close()
    dripping.join(10)
    theirs.close()


def test_one_that_says_nothing_is_given_up_and_the_connection_s_own_patience_stays(monkeypatch):
    monkeypatch.setattr(ingest_handshake, "WITHIN_S", 0.3)
    ours, _theirs = socket.socketpair()
    with ours, _theirs:
        ours.settimeout(7.0)
        begun = time.monotonic()
        with pytest.raises(ingest_handshake.NotOurs):
            ingest_handshake.greet(ours, PREAMBLE)
        assert 0.25 < time.monotonic() - begun < 5 and ours.gettimeout() == 7.0


def test_how_long_a_proof_takes(record_property):
    begun = time.perf_counter()
    for _ in range(50):
        assert exchange(camera(), ingest()) == (None, None)
    took = (time.perf_counter() - begun) / 50
    record_property("proof_ms", round(1000 * took, 3))
    assert 20 * took < ingest_handshake.WITHIN_S
