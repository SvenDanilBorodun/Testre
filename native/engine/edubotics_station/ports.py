# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The account's port (spec C, C4-07; Appendix 4 B2). The standard library only.

The page's browser storage lives under its origin, ``http://127.0.0.1:<P>``: another port is an empty app without the
login and the drafts. So an account keeps one port: ``stable_port`` derives it from the account's SID, the first start
that can bind it stores it in the account's ``settings.json``, and a stored port that is taken is never left without
the user's word (``PortTaken``: the host asks; ``new_port`` is the answer „Mit neuem Anschluss starten“).
"""

from __future__ import annotations

import functools
import hashlib
import os
from pathlib import Path
import socket
import struct
import sys
import time

from edubotics_proc import net
from edubotics_runtime.logger import Logger
from edubotics_station import settings

# IANA's register names no TCP service on 29169-29998, the longest unassigned run above 10239 (read 2026-12-22); it is
# below the dynamic ranges of Windows (49152) and Linux (32768). Two accounts of a PC share a port once in 768.
PORT_BASE = 29184
PORT_SPAN = 768
LAN_PORT = 29952         # one machine-wide port for the iPad zone (C7-03 binds it); outside the accounts' range
# A station that was killed leaves its connections closing, and Windows refuses an exclusive listener on their port
# until they are (Microsoft, "Using SO_REUSEADDR and SO_EXCLUSIVEADDRUSE"): how long its successor waits before it says
# that somebody else holds the port. The Windows leg measures the release (test_a_killed_station_...: back_s).
PORT_RELEASE_S = 3.0
RELEASE_POLL_S = 0.1
PORT_MOVED_DE = ("EduBotics benutzt ab jetzt den Anschluss {port}. Dabei gingen die Anmeldung und lokale Entwürfe in "
                 "diesem Fenster verloren.")
PORT_NOT_KEPT_DE = ("EduBotics benutzt jetzt den Anschluss {port}, konnte ihn aber nicht speichern: Der nächste Start "
                    "versucht wieder den alten Anschluss. Bitte prüfen, ob auf diesem PC noch Speicherplatz frei ist. Die "
                    "Anmeldung und lokale Entwürfe sind in diesem Fenster nicht verfügbar.")
_LOGGER = Logger("edubotics_station")


class PortTaken(OSError):
    """The account's port cannot be bound: another program or account holds it."""

    def __init__(self, port: int) -> None:
        super().__init__(f"127.0.0.1:{port} cannot be bound")
        self.port = port


def stable_port(account: str) -> int:
    return PORT_BASE + int.from_bytes(hashlib.sha256(account.encode("utf-8")).digest()[:2], "big") % PORT_SPAN


def open_listener(account: str, path: Path, new_port: bool = False):
    """The account's listening socket; ``path`` is its ``settings.json``. Nothing stored: upwards from its derived port,
    the first free one, stored. A stored port: exactly that one, waited for ``PORT_RELEASE_S`` (it blocks so long), else
    ``PortTaken`` - or, with ``new_port``, the next free one, stored. ``settings.Unreadable``: nobody knows which."""
    with settings.locked(path):
        content = settings.read(path)
        stored = _port_in(content)
        if stored is None or new_port:
            first = stable_port(account) if stored is None else stored + 1
            for step in range(PORT_SPAN):
                port = PORT_BASE + (first - PORT_BASE + step) % PORT_SPAN
                try:
                    listener = net.listen_exclusive(port=port)
                except OSError:
                    continue
                said = PORT_MOVED_DE
                try:
                    settings.store(path, {**content, "port": port})
                except OSError as error:              # a first start: the next one derives the same port again
                    _LOGGER.error(f"the port {port} could not be stored in settings.json ({type(error).__name__})")
                    said = PORT_NOT_KEPT_DE
                if new_port:
                    _LOGGER.warning("[WARNUNG] " + said.format(port=port))
                return listener
            raise PortTaken(first if stored is None else stored)
    end = time.monotonic() + PORT_RELEASE_S
    while True:
        try:
            return net.listen_exclusive(port=stored)
        except OSError:
            if time.monotonic() >= end:
                raise PortTaken(stored) from None
        time.sleep(RELEASE_POLL_S)


def _port_in(content: dict):
    """The port the settings name, or ``None``: none, or a number the station never stores."""
    port = content.get("port")
    return port if isinstance(port, int) and 1024 <= port < 49152 else None


@functools.cache
def user_sid() -> str:
    """The string SID of the Windows account this process runs as; elsewhere (development) the numeric user id."""
    if sys.platform != "win32":
        return str(os.getuid())
    return _account_of(os.getpid())


def account_name() -> str:
    """The name of that account, as its owner knows it."""
    if sys.platform != "win32":
        import pwd

        return pwd.getpwuid(os.getuid()).pw_name
    import ctypes
    from ctypes import wintypes

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.GetUserNameW.restype, advapi32.GetUserNameW.argtypes = wintypes.BOOL, (ctypes.c_void_p, ctypes.c_void_p)
    name, size = ctypes.create_unicode_buffer(257), wintypes.DWORD(257)                   # UNLEN + 1
    if not advapi32.GetUserNameW(name, ctypes.byref(size)):
        raise ctypes.WinError(ctypes.get_last_error())
    return name.value


def listener_account(port: int):
    """The account whose process listens on ``127.0.0.1:<port>`` now, as ``user_sid`` names one; ``None`` when nobody
    does or Windows does not say: another account's process shows its token to nobody. Elsewhere (development) the
    question is not asked: ``user_sid()``."""
    if sys.platform != "win32":
        return user_sid()
    import ctypes
    from ctypes import wintypes

    iphlpapi = ctypes.WinDLL("iphlpapi")
    size, table = wintypes.DWORD(4096), b""
    while True:                                        # as large as it says it needs, until the listeners fit
        buffer = ctypes.create_string_buffer(size.value)
        code = iphlpapi.GetExtendedTcpTable(buffer, ctypes.byref(size), False, socket.AF_INET, 3, 0)
        if code == 0:                                  # 3: TCP_TABLE_OWNER_PID_LISTENER
            table = buffer.raw
            break
        if code != 122:                                # ERROR_INSUFFICIENT_BUFFER
            raise ctypes.WinError(code)
    pid = _listening_pid(table, port)
    try:
        return None if pid is None else _account_of(pid)
    except OSError:
        return None


def _listening_pid(table: bytes, port: int):
    """The owning process of the ``127.0.0.1:<port>`` row of a ``MIB_TCPTABLE_OWNER_PID``: a count, then six DWORDs a
    row (state, local address and port, remote address and port, process), addresses and ports in network order."""
    (count,) = struct.unpack_from("<I", table)
    for start in range(4, 4 + 24 * count, 24):
        if table[start + 4:start + 10] == socket.inet_aton(net.LOOPBACK) + struct.pack(">H", port):
            return struct.unpack_from("<I", table, start + 20)[0]
    return None


def _account_of(pid: int) -> str:
    """The SID of the account the Windows process ``pid`` runs as; ``OSError`` where this one may not ask."""
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel32.CloseHandle.argtypes = kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    advapi32.OpenProcessToken.argtypes = (wintypes.HANDLE, wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE))
    advapi32.GetTokenInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD))
    advapi32.ConvertSidToStringSidW.argtypes = (ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p))

    def must(done):
        if not done:
            raise ctypes.WinError(ctypes.get_last_error())
        return done
    process = must(kernel32.OpenProcess(0x1000, False, pid))              # PROCESS_QUERY_LIMITED_INFORMATION
    token, text, size = wintypes.HANDLE(), ctypes.c_void_p(), wintypes.DWORD()
    try:
        must(advapi32.OpenProcessToken(process, 0x0008, ctypes.byref(token)))                     # TOKEN_QUERY
        user = ctypes.create_string_buffer(256)       # TOKEN_USER and its SID: at most 16 + 68 bytes
        must(advapi32.GetTokenInformation(token, 1, user, len(user), ctypes.byref(size)))         # TokenUser
        sid = ctypes.c_void_p.from_buffer(user)       # TOKEN_USER.User.Sid is its first member
        must(advapi32.ConvertSidToStringSidW(sid, ctypes.byref(text)))
        return ctypes.wstring_at(text)
    finally:
        kernel32.LocalFree(text)                      # NULL is no work for it
        for handle in (token, process):
            if handle:
                kernel32.CloseHandle(handle)
