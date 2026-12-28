# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A serial line the operating system carries, with a simulated device at its far end (dev/CI only, never shipped).

``SoftBoardSerial`` and ``WallPort`` are objects inside the arm link's own process: they show its rules and nothing of
``transport.open_serial``, pyserial or the system. ``Line(device)`` is the other half: it has a ``port`` that any process
opens by name with the product's own opener, and ``pull``/``plug`` for the cable. ``device`` is pyserial-shaped, the
soft board's ``WallPort`` or a ``FeetechBus`` here.

* **Linux: a pseudo-terminal.** pyserial's POSIX port runs whole, the exclusive lock included.
* **Windows: a named pipe** (``protocol_pipe.py``). pyserial's own Windows port runs: its overlapped reads and writes on
  one handle from two threads, a line that ends inside a read. What a pipe has not is answered there.
* **macOS** (a workstation): a pseudo-terminal too, whose kernel refuses the one call for an unusual baud rate; ``SETUP``
  leaves that call out.

**What no line here shows**: the USB chip and its driver, so a real baud rate, DTR and RTS (no EN pulse), the driver's
timers, the error a pulled cable gives, a byte lost on the wire. That is bench work (S13, B1, B3).
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sys
import tempfile
import threading
import time
import traceback

# pyserial's POSIX port sends everything and looks at its write timeout afterwards: a process that stood still in between reads „Write
# timeout“, a port that failed, with every byte sent. Its Windows port, the product's, leaves the time to the driver, so nothing is lost here.
_NO_WRITE_LIMIT = "import serial.serialutil as u; u.SerialBase.write_timeout = property(lambda port: None, lambda port, limit: None)\n"
# What a process runs before it opens a line's ``port``.
SETUP = {
    "win32": "import serial; serial.protocol_handler_packages.append('edubotics_devboard')",
    "linux": _NO_WRITE_LIMIT,
    "darwin": _NO_WRITE_LIMIT + "import serial.serialposix as p; p.PlatformSpecific._set_special_baudrate = lambda self, baudrate: None",
}.get(sys.platform, "")
IDLE_S = 0.001                 # between two looks at a line on which nothing happens: a USB frame
AWAY_S = 0.1                   # the arm link waits 0.12 s for a leader's answer (``leader_bus.py``): a device away for so long is silent to it
KEEPS_S = 1.0                  # who stands still for less loses nothing, as with the pipe of Windows; after that nobody reads


class _Terminal:
    """The far end of a pseudo-terminal; ``port`` is a link that keeps its name when the cable comes back."""

    def __init__(self):
        self._folder = tempfile.mkdtemp(prefix="serial_line_")
        self.port = os.path.join(self._folder, "tty")
        self._ends = None
        self.plug()

    def plug(self):
        import pty

        self._ends = pty.openpty()          # the near end stays open here too: nobody there is no error then
        os.set_blocking(self._ends[0], False)
        os.symlink(os.ttyname(self._ends[1]), self.port)

    def pull(self):
        os.unlink(self.port)
        ends, self._ends = self._ends, None
        for end in ends:
            os.close(end)

    def read(self) -> bytes:
        try:
            return os.read(self._ends[0], 4096)
        except BlockingIOError:
            return b""

    def write(self, data: bytes) -> int:
        """How much of it found room: 1 KB on macOS, a tenth of a second of a board; on Linux more than a second."""
        took = 0
        with contextlib.suppress(BlockingIOError):
            while took < len(data):
                took += os.write(self._ends[0], data[took:])
        return took

    def close(self):
        if self._ends is not None:
            self.pull()
        shutil.rmtree(self._folder, True)


def none_broke(lines) -> None:
    """Each carried the lesson to its end. One that did not says why, and where."""
    broken = ["".join(traceback.format_exception(line.failed)) for line in lines if line.failed is not None]
    assert not broken, "\n".join(broken)


class Line:
    """``device`` at the far end of a line; ``port`` is what ``transport.open_serial`` takes. It is written to and read from on a
    thread each, as a line has two wires: a simulated board that makes up lost time answers nothing for a while, and what is sent
    to it meanwhile has to come at its moment (``WallPort``)."""

    def __init__(self, device):
        if sys.platform == "win32":
            from .protocol_pipe import FarEnd
            self._end = FarEnd()
        else:
            self._end = _Terminal()
        self.port = self._end.port
        self._device = device
        self._lock = threading.Lock()       # held for one look, and by whoever pulls or plugs
        self._plugged = True
        self.held = False                   # True: what is sent to the device waits on the way, and comes all at once
        self._running = True
        self.failed = None                  # what ended the far end's thread, if it was not ``close``
        self._kept, self._taken = b"", 0.0  # what found no room yet, and when something last did
        self._threads = [threading.Thread(target=self._run, args=(way,), name=f"serial-line-{name}", daemon=True)
                         for name, way in (("there", self._there), ("back", self._back))]
        for thread in self._threads:
            thread.start()

    def _run(self, way):
        try:
            while self._running and self.failed is None:
                since = time.monotonic()
                waited = way()
                if (away := time.monotonic() - since - waited) > AWAY_S:
                    print(f"{threading.current_thread().name}: the simulated {type(self._device).__name__} was away for {away:.3f} s",
                          file=sys.stderr, flush=True)
        except Exception as exc:  # noqa: BLE001 - a test asks for it
            self.failed = exc

    def _there(self):
        """This way once; how long it waited for the other one, which may wait for a reader."""
        since = time.monotonic()
        with self._lock:
            waited = time.monotonic() - since
            heard = self._end.read() if self._plugged and not self.held else b""
            if heard:
                self._device.write(heard)
        if not heard:
            time.sleep(IDLE_S)
        return waited

    def _back(self):
        """The other way once; how long it waited for a reader (``FarEnd.write``)."""
        self._kept += self._device.read(4096)   # a device goes on without a cable; what it says then is lost
        if not self._kept:
            return 0.0
        since = time.monotonic()
        with self._lock:
            took = self._end.write(self._kept) if self._plugged else len(self._kept)
        now = time.monotonic()
        self._kept = self._kept[took:]
        if took:
            self._taken = now
        elif now - self._taken > KEEPS_S:
            self._kept = b""                    # nobody reads: a serial line loses it
        return now - since

    def pull(self):
        """The cable is out: the port is gone, and whoever has it open finds out."""
        with self._lock:
            self._plugged = False
            self._end.pull()

    def plug(self):
        with self._lock:
            self._end.plug()
            self._plugged = True

    def close(self):
        self._running = False
        for thread in self._threads:
            thread.join(10)
        self._end.close()


class FeetechBus:
    """A simulated servo bus (``feetech_sim``, on a ``RealClock``) as a line's device: a request may arrive in pieces."""

    timeout = IDLE_S

    def __init__(self, bus):
        self._serial = bus.serial(timeout=0.0)
        self._heard = bytearray()
        self._bus = threading.Lock()        # one wire for both ways

    def write(self, data):
        self._heard += data
        while len(self._heard) >= 4:
            if self._heard[:2] != b"\xff\xff":
                del self._heard[0]
                continue
            size = self._heard[3] + 4
            if len(self._heard) < size:
                return
            with self._bus:
                self._serial.write(bytes(self._heard[:size]))
            del self._heard[:size]

    def read(self, size):
        with self._bus:
            said = self._serial.read(size)
        if not said:
            time.sleep(self.timeout)        # not with the wire in its hand: a question comes at once
        return said
