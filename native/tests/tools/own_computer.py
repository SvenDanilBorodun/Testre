# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No test asks anybody outside this computer: a pytest plugin, which the ``conftest.py`` of ``native/tests`` and of the server suite
register.

A test of the leader's asked the product's real cloud at each of its runs, with made-up tokens, and was green (2026-12-28): the call
was a child's, the robot tier's, and the test waited for something else.

**In the test's own process** an audit hook refuses each connection and each look-up of a name that leads out. This computer is what a
socket can be bound to. Pipes and unix sockets lead nowhere else, and a UDP socket that is only connected sends nothing: so a program
learns its own address.

**A child** inherits ``HTTPS_PROXY`` and ``HTTP_PROXY``: a port of this process that lets nobody through and writes down whom he
wanted. The product's own calls all go by the two, on Windows as well, where the station leaves a variable alone that somebody set.

Whoever was asked for turns the test red that ran just then, also where the product took the refusal for a school without a network.
The few that mean it say so at the line that does it (``on_purpose``, and ``way_out`` for a child), and ``test_own_computer.py`` names each.

**Not seen:** a child without the two variables, or with a socket of its own outwards; and on Windows an address in numbers that the
test's own asyncio connects to, for which Python has no audit event."""

from __future__ import annotations

import contextlib
import ipaddress
import os
import socket
import sys
import threading

import pytest

BY_NAME = ("socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyaddr")
BY_ADDRESS = ("socket.connect", "socket.sendto", "socket.sendmsg", "socket.getnameinfo")
STATION_SAYS = "a proxy variable is already set"             # that it leaves ours alone, at its start; a school PC's never does
asked: list = []                                 # by whom nobody has been told yet
_ours: dict = {}                                 # what a child is given instead of …
_before: dict = {}                               # … the way out that this process was given
_here = threading.local()


@contextlib.contextmanager
def on_purpose():
    """What this thread does in here may lead out. It opens no way for what asks by ``HTTPS_PROXY`` (urllib, httpx, requests): that needs
    a child with ``way_out()``."""
    _here.means_it = True
    try:
        yield
    finally:
        _here.means_it = False


def way_out() -> dict:
    """The environment of a child that may ask outside."""
    return {**{name: value for name, value in os.environ.items() if _ours.get(name) != value}, **_before}


def is_this_computer(host: str) -> bool:
    if host.lower() in ("", "localhost", socket.gethostname().lower()):
        return True
    try:
        version = ipaddress.ip_address(host).version
    except ValueError:
        return False                             # a name: to bind to it would look it up
    with socket.socket(socket.AF_INET6 if version == 6 else socket.AF_INET, socket.SOCK_DGRAM) as probe:
        try:
            probe.bind((host, 0))
        except OSError:
            return False
    return True


def _refuses(event: str, args: tuple) -> None:
    if event in BY_NAME:
        host, port = args[0], args[1] if len(args) > 1 else None
    elif event in BY_ADDRESS:
        address = args[-1]
        if not isinstance(address, tuple) or event == "socket.connect" and args[0].type == socket.SOCK_DGRAM:
            return
        host, port = address[:2]
    else:
        return
    host = host.decode("ascii", "replace") if isinstance(host, (bytes, bytearray)) else host
    if not isinstance(host, str) or getattr(_here, "means_it", False) or is_this_computer(host):
        return
    asked.append(f"{host}:{port} ({event}, in the test's own process)")
    raise ConnectionRefusedError(f"a test asks for {host}:{port}, outside this computer (own_computer.py)")


def _lets_nobody_through(listener: socket.socket) -> None:
    while True:
        there, _ = listener.accept()
        with contextlib.suppress(OSError), there:
            there.settimeout(5.0)
            if wanted := there.makefile("rb").readline().decode("latin-1").strip():      # „CONNECT host:443 HTTP/1.1“
                asked.append(f"{wanted} (by the proxy: a child, or a library here)")
                there.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")


def pytest_configure() -> None:
    for name in [name for name in os.environ if name.lower().endswith("_proxy")]:         # Python reads the small letters first
        _before[name] = os.environ.pop(name)
    listener = socket.create_server(("127.0.0.1", 0))
    threading.Thread(target=_lets_nobody_through, args=(listener,), daemon=True, name="own-computer").start()
    nobody = f"http://127.0.0.1:{listener.getsockname()[1]}"
    _ours.update(HTTPS_PROXY=nobody, HTTP_PROXY=nobody, NO_PROXY="127.0.0.1,localhost,::1")
    os.environ.update(_ours, POWERSHELL_TELEMETRY_OPTOUT="1")            # pwsh tells Microsoft that it has started
    sys.addaudithook(_refuses)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown():
    try:
        return (yield)
    finally:
        said, asked[:] = list(dict.fromkeys(asked)), []
        if said:
            pytest.fail("somebody outside this computer was asked for:\n  " + "\n  ".join(said), pytrace=False)
