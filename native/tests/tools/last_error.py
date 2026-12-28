# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What pyserial reads as a call's error on Windows, and what Windows had said (``test_windows_last_error.py``). A process of its own,
since the first false error leaves a request under way whose buffer is gone.

    python -c <product_path.CODE + serial_line.SETUP + runpy of this> <port> <baud> <what> <how> <busy> <seconds>

``what``: ``read``: nothing comes, so each has to wait. ``write``: more than the line takes at once, so each has to wait. ``now and
then``: a short write that ends at once, twenty times a second. ``gap``: no port at all: a number is given to Windows and asked for
again, in two calls as pyserial does. ``how``: ``bare``, as pyserial is; ``kept``, as the arm link opens it; ``deaf``: every question for an
error hears 0. ``bare`` and ``kept`` also with `` between``: behind each write another call sets Windows' reason, as another thread's does that
gets its turn just there. ``busy``: how many other threads want their turn all the time. One line „open“, then one of JSON: how many calls, and of
the first error what pyserial made of it and when it was seen."""

from __future__ import annotations

import ctypes
import json
import sys
import threading
import time

PENDING, TIMED_OUT, MORE_THAN_A_PIPE_TAKES = 997, 1460, 65536 + 4096
# This program's own, whatever the arm link has. Below 1 ms Windows does not wait at all: the threads beside ask for their turn without a pause,
# and one of them gets it between two calls often enough to be seen. At the arm link's 1 ms that did not happen once in 23 752 195 calls.
WITHOUT_A_PAUSE_S = 0.0005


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


def on_a_port(name: str, baud: int, what: str, seconds: float) -> dict:
    from edubotics_armlink import transport

    port, calls = transport.open_serial(name, baud).port, 0
    port.write_timeout = 1.0 if what == "now and then" else 10.0     # a write that is slow is not what is asked for here
    print("open", flush=True)
    until = time.monotonic() + seconds
    data = b"\0" * (32 if name.startswith("COM") or what == "now and then" else MORE_THAN_A_PIPE_TAKES)
    while time.monotonic() < until:
        calls += 1
        try:
            port.read(1) if what == "read" else port.write(data)
        except Exception as exc:  # noqa: BLE001 - whatever it is, it is what the arm link would get
            return {"calls": calls, "error": repr(exc), "at": time.monotonic()}
        if what == "now and then":
            time.sleep(0.05)
    return {"calls": calls}


def another_call_between() -> None:
    """What happens once in some ten thousand writes beside busy threads, behind every one: no waiting for bad luck."""
    from serial import win32

    kernel32, writes = ctypes.WinDLL("kernel32"), win32.WriteFile

    def write(*given):
        done = writes(*given)
        kernel32.SetLastError(TIMED_OUT)
        return done
    win32.WriteFile = write


def main(name: str, baud: str, what: str, how: str, busy: str, seconds: str) -> None:
    from edubotics_armlink import transport

    how, _, between = how.partition(" ")
    if between:
        if how == "kept":
            transport.keep_the_last_error()
        transport.keep_the_last_error = lambda: None         # the port is opened with what stands here
        another_call_between()
    elif how == "bare":
        transport.keep_the_last_error = lambda: None
    elif how == "deaf":
        from serial import win32

        transport.keep_the_last_error()
        win32.GetLastError = lambda: 0
        transport.keep_the_last_error = lambda: None
    sys.setswitchinterval(WITHOUT_A_PAUSE_S)
    for _ in range(int(busy)):
        threading.Thread(target=wants_its_turn, daemon=True).start()
    print(json.dumps(gap(float(seconds)) if what == "gap" else on_a_port(name, int(baud), what, float(seconds))), flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
