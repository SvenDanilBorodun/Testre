# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The event loop of a process that listens (spec C, C4-06, C4-07). The standard library only.

``new_event_loop`` is asyncio's own; on Windows with CPython's fix for gh-93821, which its 3.13 never gets (merged
2026-11-04 into 3.16, 3.15 and 3.14). Without it a client that resets its connection while it waits in the listen queue
fails the ``AcceptEx`` that takes it, and asyncio closes the LISTENING socket: two bare connects of any account of the PC
end the station for good. With it, as upstream made it, the socket of that accept is closed and the listener takes the
next connection; every other error of an accept stays what it was.

This module goes with the first pinned Python that has the fix: ``test_listening_loop.py`` then fails and says so.
"""

from __future__ import annotations

import asyncio
import sys

if sys.platform == "win32":
    import _overlapped
    import socket
    import struct

    class _KeepsListening(asyncio.IocpProactor):
        def accept(self, listener):
            return self._loop.create_task(self._next_connection(listener))

        async def _next_connection(self, listener) -> tuple:
            while True:
                conn = self._get_accept_socket(listener.family)
                try:
                    self._register_with_iocp(listener)
                    accepted = _overlapped.Overlapped(0)
                    accepted.AcceptEx(listener.fileno(), conn.fileno())
                    await self._register(accepted, listener, lambda transferred, key, ov: ov.getresult())
                    conn.setsockopt(socket.SOL_SOCKET, _overlapped.SO_UPDATE_ACCEPT_CONTEXT,
                                    struct.pack("@P", listener.fileno()))          # so that getpeername() works
                    conn.settimeout(listener.gettimeout())
                    return conn, conn.getpeername()
                except BaseException as error:
                    conn.close()
                    if not _left_the_queue(error):
                        raise
                await asyncio.sleep(0)

    def _left_the_queue(error: BaseException) -> bool:
        return (isinstance(error, (ConnectionResetError, ConnectionAbortedError))
                or getattr(error, "winerror", None) == _overlapped.ERROR_NETNAME_DELETED)

    def new_event_loop() -> asyncio.AbstractEventLoop:
        return asyncio.ProactorEventLoop(_KeepsListening())
else:
    new_event_loop = asyncio.new_event_loop
