# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A child's control channel: JSON lines both ways over ONE inherited duplex pipe (spec C, C4-05; Appendix 4 B1.3).

The parent makes one pipe per child with ``pair()``: ``multiprocessing.Pipe(duplex=True)``, a connected socketpair
on POSIX and one named-pipe instance connected at once on Windows, exactly as spec B's arm link takes its IPC
(``edubotics_armlink.ipc``). It hands the child its end by inheritance (``spawn_child(…, inherit_handles=[end.number])``;
the number, which is no secret, goes into the child's ``argv`` as ``--control <n>``) and then closes its own copy
of that end with ``end.close()``, so the child's end is the only one left and the parent's death reaches the
child as the end of the stream. The child wraps its end with ``Channel.from_handle(n)``. Nothing here creates a
name, a listener or an authkey.

A message is ONE JSON object with an ``event`` key, UTF-8, ended by a newline: one JSON line, carried as one
message of the pipe, so the transport never splits or merges lines. ``send`` may be called from any thread
(serialised here: CPython's Windows ``PipeConnection`` refuses a second concurrent send). ``lines()`` yields each
received line until the other end is gone, and there is ONE reader: in the robot tier that is the runtime's
``ControlChannel`` (``edubotics_runtime.shutdown``), which treats the end of the stream like ``shutdown``.
"""

from __future__ import annotations

import json
import multiprocessing
from multiprocessing import connection as _mpc
import os
import socket
import stat
import sys
import threading

MAX_LINE_BYTES = 64 * 1024      # a control event is a few hundred bytes; a longer message ends the channel


class ChannelError(OSError):
    """The inherited number is not a usable end of a control channel."""


class ChildEnd:
    """The child's end in the parent, until the child holds it: ``number`` for ``spawn_child``, then ``close``."""

    def __init__(self, connection) -> None:
        self._connection = connection
        self.number = connection.fileno()

    def close(self) -> None:
        self._connection.close()


class Channel:
    """One end of a control channel."""

    def __init__(self, connection) -> None:
        self._connection = connection
        self._send_lock = threading.Lock()

    @classmethod
    def from_handle(cls, number: int) -> "Channel":
        """The end this process inherited as ``number`` (a file descriptor on POSIX, a handle on Windows)."""
        if sys.platform == "win32":
            import _winapi

            try:
                _winapi.PeekNamedPipe(number)          # fails on anything that is not a pipe
            except OSError as error:
                raise ChannelError(f"handle {number} is not a pipe: {error}") from error
            return cls(_mpc.PipeConnection(number))
        try:
            mode = os.fstat(number).st_mode
        except OSError as error:
            raise ChannelError(f"fd {number} is not open: {error}") from error
        if not stat.S_ISSOCK(mode):
            raise ChannelError(f"fd {number} is not a socket")
        probe = socket.socket(fileno=number)
        try:
            if probe.type != socket.SOCK_STREAM:
                raise ChannelError(f"fd {number} is not a stream socket")
            try:
                probe.getpeername()                    # a listening or unconnected socket has no peer
            except OSError as error:
                raise ChannelError(f"fd {number} is not connected: {error}") from error
        finally:
            probe.detach()
        return cls(_mpc.Connection(number))

    def send(self, event: str, **fields) -> None:
        """Send ``{"event": event, **fields}`` as one line; ``OSError`` when the other end is gone."""
        line = json.dumps({"event": event, **fields}, allow_nan=False) + "\n"        # ASCII: no text there is cannot be sent
        with self._send_lock:
            self._connection.send_bytes(line.encode("ascii"))

    def lines(self):
        """Every received line, as bytes, until the other end is gone (or sends a message over ``MAX_LINE_BYTES``)."""
        while True:
            try:
                yield self._connection.recv_bytes(MAX_LINE_BYTES)
            except (EOFError, OSError):
                return

    def receive(self, timeout_s: float):
        """The next event as a dict, or ``None`` when none arrived within ``timeout_s``; ``EOFError`` at the end (on
        Windows ``poll`` reports it as ``BrokenPipeError``: CPython's ``PipeConnection._poll`` peeks the pipe)."""
        try:
            ready = self._connection.poll(timeout_s)
        except BrokenPipeError:
            raise EOFError from None
        if not ready:
            return None
        return json.loads(self._connection.recv_bytes(MAX_LINE_BYTES))

    def close(self) -> None:
        self._connection.close()


def pair() -> tuple[Channel, ChildEnd]:
    """A new control channel: the parent's ``Channel`` and the child's end (see the module docstring)."""
    parent, child = multiprocessing.Pipe(duplex=True)
    return Channel(parent), ChildEnd(child)
