# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What pyserial reads as a call's error on Windows, and what Windows had said (``test_windows_last_error.py``). A process of its own,
since the first false error leaves a request under way whose buffer is gone.

    python -c <product_path.CODE + serial_line.SETUP + runpy of this> <port> <baud> <what> <how> <busy> <seconds>

``what``: ``read``: nothing comes, so each has to wait. ``write``: more than the line takes at once, so each has to wait. ``gap``: no
port at all: a number is given to Windows and asked for again, in two calls as pyserial does. ``how``: ``bare``, as pyserial is;
``kept``, as the arm link opens it; ``both``: Windows' own word is kept and put back, pyserial's question is asked as it asks it, the two
are compared, and the run goes on with the right one: so it counts how often they differ and in what. ``busy``: how many other threads
want their turn all the time. One line „open“, then one of JSON: how many calls, and of the first error what pyserial made of it, the
request's own state (0x103: under way) and when it was seen."""

from __future__ import annotations

import ctypes
import json
import sys
import threading
import time

PENDING, MORE_THAN_A_PIPE_TAKES = 997, 65536 + 4096


def wants_its_turn() -> None:
    while True:
        sum(range(100))


def gap(seconds: float) -> dict:
    kernel32, calls, seen = ctypes.WinDLL("kernel32"), 0, {}
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        calls += 1
        kernel32.SetLastError(PENDING)
        if (said := kernel32.GetLastError()) != PENDING:
            seen[said] = seen.get(said, 0) + 1
    return {"calls": calls, "instead of 997": seen}


def both(seen: dict) -> None:
    """``seen``: ``"<call>: Windows said <a>, pyserial <b>"`` -> how often."""
    from serial import win32

    from edubotics_armlink import transport

    transport.keep_the_last_error()
    transport.keep_the_last_error = lambda: None
    bare, last = ctypes.WinDLL("kernel32"), {}

    def compared(name):
        kept = getattr(win32, name)

        def call(*rest):
            done = kept(*rest)
            last["call"], last["said"] = name, ctypes.get_last_error()
            bare.SetLastError(last["said"])                  # where the call itself leaves it
            return done
        setattr(win32, name, call)

    def asked():
        heard = bare.GetLastError()
        if heard != last["said"]:
            pair = f"{last['call']}: Windows said {last['said']}, pyserial {heard}"
            seen[pair] = seen.get(pair, 0) + 1
        return last["said"]
    for name in ("ReadFile", "WriteFile", "GetOverlappedResult", "ClearCommError", "CreateFile", "SetCommState"):
        compared(name)
    win32.GetLastError = asked


def on_a_port(name: str, baud: int, what: str, seconds: float) -> dict:
    from edubotics_armlink import transport

    port, calls = transport.open_serial(name, baud).port, 0
    port.write_timeout = 10.0                                # a write that is slow is not what is asked for here
    print("open", flush=True)
    until = time.monotonic() + seconds
    data = b"\0" * (32 if name.startswith("COM") else MORE_THAN_A_PIPE_TAKES)
    while time.monotonic() < until:
        calls += 1
        try:
            port.read(1) if what == "read" else port.write(data)
        except Exception as exc:  # noqa: BLE001 - whatever it is, it is what the arm link would get
            request = port._overlapped_read if what == "read" else port._overlapped_write
            return {"calls": calls, "error": repr(exc), "request": hex(request.Internal), "at": time.monotonic()}
    return {"calls": calls}


def main(name: str, baud: str, what: str, how: str, busy: str, seconds: str) -> None:
    seen = {}
    if how == "bare":
        from edubotics_armlink import transport

        transport.keep_the_last_error = lambda: None
    elif how == "both":
        both(seen)
    sys.setswitchinterval(0.0005)                            # the arm link's own
    for _ in range(int(busy)):
        threading.Thread(target=wants_its_turn, daemon=True).start()
    said = gap(float(seconds)) if what == "gap" else on_a_port(name, int(baud), what, float(seconds))
    print(json.dumps({**said, "differed": seen}), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
