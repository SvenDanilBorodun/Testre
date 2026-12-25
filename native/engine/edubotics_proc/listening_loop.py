# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The event loop of a process that listens (spec C, C4-06, C4-07). The standard library only.

``new_event_loop`` is asyncio's own, but on Windows no error of ONE connection ends the listener. asyncio closes the
listening socket when an accept fails. In Python 3.13 a client's reset in the listen queue is enough for that (gh-93821,
merged 2026-11-04 into 3.16, 3.15 and 3.14): two bare connects of any account of the PC ended the station for good.
Every Python does it for each other error, a connection this PC itself aborted (by a filter of the school, say) included.

So this goes further than CPython's fix, on purpose, and does what libuv does (``uv__process_tcp_accept_req``): the
listener ends only where no socket can be made for the next connection or no accept can start, for only then would no
other one come. Whatever happens after the start costs that connection: it is reported, and the next accept waits a
little, longer each time, so that errors without end cannot spin. A client that left is nobody's error, reported and
waited for by nobody, also where Windows says so already at the start (``AcceptEx``: WSAECONNRESET).

Second, the socket of a connection that ends is closed at once. Python 3.13 leaves it open until the garbage collector
finds it, with a traceback in the log, in two places (both repaired in 3.14 and newer only):

- asyncio shuts a socket down before it closes it, and where that fails, because the other end has reset it, the close is
  skipped and the server never lets go of the connection (gh-160429, gh-163645). ``_Connection`` finishes the work, for the
  connections a process accepts and those it opens.
- a server that closes just as it has accepted a connection breaks off while it makes its transport (gh-109564): the
  client is held and hears nothing. ``_Loop`` closes that connection.

Neither for TLS, whose transports asyncio builds elsewhere: these processes speak plain HTTP on loopback.

The module therefore stays when the pinned Python has gh-93821. It goes with the first one whose own loop outlives every
error of one connection: ``test_listening_loop.py`` then fails and says so. ``ended`` is needed for longer: asyncio tells
nobody that it closed a listener.
"""

from __future__ import annotations

import asyncio
import sys

FIRST_PAUSE_S, LONGEST_PAUSE_S = 0.01, 0.05      # a page that waits behind 20 lost connections still gets in within 1 s
WATCH_S = 1.0

if sys.platform == "win32":
    import _overlapped
    from asyncio import proactor_events
    import errno
    import socket
    import struct

    class _KeepsListening(asyncio.IocpProactor):
        def accept(self, listener):
            return self._loop.create_task(self._next_connection(listener))

        async def _next_connection(self, listener) -> tuple:
            pause = FIRST_PAUSE_S
            while True:
                conn = self._get_accept_socket(listener.family)
                started = False
                try:
                    self._register_with_iocp(listener)
                    accepted = _overlapped.Overlapped(0)
                    accepted.AcceptEx(listener.fileno(), conn.fileno())
                    started = True
                    await self._register(accepted, listener, lambda transferred, key, ov: ov.getresult())
                    conn.setsockopt(socket.SOL_SOCKET, _overlapped.SO_UPDATE_ACCEPT_CONTEXT,
                                    struct.pack("@P", listener.fileno()))          # so that getpeername() works
                    conn.settimeout(listener.gettimeout())
                    return conn, conn.getpeername()
                except OSError as error:
                    conn.close()
                    if listener.fileno() == -1:                    # closed under its accept: asyncio ends it quietly
                        raise
                    if _client_left(error):
                        wait = 0.0
                    elif not started:
                        raise
                    else:
                        self._loop.call_exception_handler({
                            "message": "A connection was lost while it was accepted", "exception": error})
                        wait, pause = pause, min(2 * pause, LONGEST_PAUSE_S)
                except BaseException:                                              # the server is being closed
                    conn.close()
                    raise
                await asyncio.sleep(wait)

    def _client_left(error: OSError) -> bool:
        return (isinstance(error, (ConnectionResetError, ConnectionAbortedError))
                or error.winerror == _overlapped.ERROR_NETNAME_DELETED)

    class _Connection(proactor_events._ProactorSocketTransport):
        def _call_connection_lost(self, exc) -> None:
            try:
                super()._call_connection_lost(exc)
            except OSError as error:
                if self._called_connection_lost:                   # all is done: the error is the protocol's own
                    raise
                self._sock.close()                                 # ``shutdown`` failed, and what follows it was skipped
                self._sock = None
                server, self._server = self._server, None
                if server is not None:
                    server._detach(self)
                self._called_connection_lost = True
                gone = isinstance(error, ConnectionError) or error.errno == errno.ENOTCONN
                if not gone or error.__context__ is not None:      # the context: the protocol failed before it
                    raise

    class _Loop(asyncio.ProactorEventLoop):
        def _make_socket_transport(self, sock, protocol, waiter=None, extra=None, server=None):
            if server is not None and not server.is_serving():     # it closed while this connection was accepted
                sock.close()
                return None                                        # asyncio's accepting loop does not look at it
            return _Connection(self, sock, protocol, waiter, extra, server)

    def new_event_loop() -> asyncio.AbstractEventLoop:
        return _Loop(_KeepsListening())
else:
    new_event_loop = asyncio.new_event_loop


async def ended(listener) -> None:
    """Return once ``listener`` is closed, within ``WATCH_S``: from then on nobody reaches the process through it."""
    while listener.fileno() != -1:
        await asyncio.sleep(WATCH_S)
