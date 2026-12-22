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
import json
import os
from pathlib import Path
import socket
import struct
import sys
import time

from edubotics_proc import net
from edubotics_runtime.logger import Logger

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
_LOGGER = Logger("edubotics_station")


class PortTaken(OSError):
    """The account's port cannot be bound: another program or account holds it."""

    def __init__(self, port: int) -> None:
        super().__init__(f"127.0.0.1:{port} cannot be bound")
        self.port = port


def stable_port(account: str) -> int:
    return PORT_BASE + int.from_bytes(hashlib.sha256(account.encode("utf-8")).digest()[:2], "big") % PORT_SPAN


def open_listener(account: str, settings: Path, new_port: bool = False):
    """The account's listening socket. Nothing stored: upwards from its derived port, the first free one, stored. A
    stored port: exactly that one, waited for ``PORT_RELEASE_S`` (it blocks so long), else ``PortTaken`` - or, with
    ``new_port``, the next free one, stored."""
    stored = read_port(settings)
    if stored is not None and not new_port:
        end = time.monotonic() + PORT_RELEASE_S
        while True:
            try:
                return net.listen_exclusive(port=stored)
            except OSError:
                if time.monotonic() >= end:
                    raise PortTaken(stored) from None
            time.sleep(RELEASE_POLL_S)
    first = stable_port(account) if stored is None else stored + 1
    for step in range(PORT_SPAN):
        port = PORT_BASE + (first - PORT_BASE + step) % PORT_SPAN
        try:
            listener = net.listen_exclusive(port=port)
        except OSError:
            continue
        _store_port(settings, port)
        return listener
    raise PortTaken(first if stored is None else stored)


def _read(settings: Path) -> dict:
    try:
        content = json.loads(settings.read_bytes())
    except (OSError, ValueError):
        return {}
    return content if isinstance(content, dict) else {}


def read_port(settings: Path):
    """The stored port, or ``None``: no file, one that is no settings, or a number the station never stores."""
    port = _read(settings).get("port")
    return port if isinstance(port, int) and 1024 <= port < 49152 else None


def _store_port(settings: Path, port: int) -> None:
    """Replace the file with its other settings and ``port``. A failure is logged and the station serves: the next
    start derives the same port again."""
    new = settings.with_name(settings.name + ".new")
    try:
        settings.parent.mkdir(parents=True, exist_ok=True)
        new.write_text(json.dumps({"schema": 1, **_read(settings), "port": port}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(new, settings)
    except OSError as error:
        new.unlink(missing_ok=True)
        _LOGGER.error(f"the port {port} could not be stored in settings.json ({type(error).__name__})")


@functools.cache
def user_sid() -> str:
    """The string SID of the Windows account this process runs as; elsewhere (development) the numeric user id."""
    if sys.platform != "win32":
        return str(os.getuid())
    return _account_of(os.getpid())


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
