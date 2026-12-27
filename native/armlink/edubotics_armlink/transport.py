# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The arm link's serial transport (spec B, B13a; appendix protocol §4.2).

``open_serial`` opens a port the one safe way: ``Serial()``, then DTR and RTS deasserted, then the port
name, then ``open()`` — so the HAT's auto-program circuit pulls neither EN nor IO0 while the port opens —
exclusive, at the baud rate of the step (2 000 000 for the board, 1 000 000 for a Feetech bus).
``socket://host:port`` URLs reach a soft board served on TCP (dev only). pyserial is imported there and
nowhere else, so everything else here runs where pyserial is absent (CI).

**A port that fails says so by an ``OSError``**, which is what everybody waits for who lets a pulled cable go. pyserial does
not keep to that: on Linux the flush of a pulled port and a new rate end in ``termios.error``, and a port that another thread has
closed has no number any more, a ``TypeError``, or on Windows nothing to wait on, an ``AttributeError``. So every call on a port is
made here, through ``_told``, and nowhere else.

**A port that did not fail may not say so either.** On Windows pyserial asks for a call's error in a second call, and when Python gives
another thread its turn between the two, the answer is another one: a request that is merely under way passes for a broken port,
and its buffer is let go while Windows still has it. So its questions go to a copy that ctypes takes right behind each call
(``keep_the_last_error``).

``Transport`` wraps any pyserial-shaped port (a real one, or the soft board's in-process port in tests):
``read_chunk`` takes the arrival stamp the moment the read returns, before anything is decoded; the reader
thread loops it; ``en_pulse`` is the one EN reset of the discovery (RTS asserted 100 ms with DTR
deasserted); time comes from the injected clock.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import types

from . import clock as _clock

log = logging.getLogger("edubotics_armlink.transport")

LINK_BAUD = 2_000_000          # the board link (main spec D-B4)
FEETECH_BAUD = 1_000_000       # a Feetech servo bus
EN_PULSE_S = 0.1               # appendix protocol §4.2
READ_TIMEOUT_S = 0.01          # a read returns at the latest after this: the reader loop's tick
WRITE_TIMEOUT_S = 0.5          # a write a stuck driver never takes raises instead of hanging
JOIN_S = 1.0

# What pyserial says when another holder has the port. Windows (a COM port of its own, run 51599227116): CreateFile without
# sharing, „could not open port 'COM2': PermissionError(13, 'Access is denied.', None, 5)“. The words are in the PC's language, the
# number is not; and other numbers are a PermissionError to Python too, 22 and 31 among them: a port whose driver hangs is
# broken, not busy. POSIX: the exclusive flock.
def _is_busy(said: str) -> bool:
    return "exclusively lock" in said or "resource busy" in said or "PermissionError(13, " in said and said.endswith(", 5)")


try:
    from termios import error as _termios_error
except ImportError:                                 # Windows
    _termios_error = OSError


def _told(call, *args):
    """``call(*args)`` on a port, and its error as an ``OSError`` (see the module docstring)."""
    try:
        return call(*args)
    except OSError:
        raise
    except (_termios_error, TypeError, AttributeError) as exc:
        if not isinstance(exc, _termios_error):       # a port that was closed meanwhile, or a wrong call of ours: the log shows where
            log.warning("a port did not fail with an OSError", exc_info=True)
        raise OSError(f"the port failed: {exc}") from exc


def keep_the_last_error() -> None:
    """On Windows: the calls of pyserial's whose error it asks for go to a library that keeps one (``use_last_error``: ctypes copies
    it right behind the call, before Python asks for its turn), and its questions to that copy. CPython keeps ``errno`` there and
    not this one (3.13: ``ceval_gil.c::_Py_HandlePending``; a wait for the own turn leaves 0 or ``ERROR_TIMEOUT``)."""
    if sys.platform != "win32":
        return
    from serial import serialwin32, win32  # noqa: PLC0415 - Windows only

    if win32.GetLastError is ctypes.get_last_error:
        return
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    def kept(function):
        own = kernel32[function.__name__]
        own.restype, own.argtypes = function.restype, function.argtypes
        return own
    win32.CreateFile, win32.SetCommState = kept(win32.CreateFile), kept(win32.SetCommState)
    win32.ReadFile, win32.WriteFile = kept(win32.ReadFile), kept(win32.WriteFile)
    win32.GetOverlappedResult, win32.ClearCommError = kept(win32.GetOverlappedResult), kept(win32.ClearCommError)
    serialwin32.ctypes = types.SimpleNamespace(          # what it takes of ``ctypes``: ``test_windows_last_error.py`` counts them
        byref=ctypes.byref, create_string_buffer=ctypes.create_string_buffer,
        WinError=lambda: ctypes.WinError(ctypes.get_last_error()))
    win32.GetLastError = ctypes.get_last_error           # last: whoever finds it here finds all of it


class PortBusy(OSError):
    """The port is opened by another holder (discovery's ``port_busy``)."""


def open_serial(port: str, baudrate: int = LINK_BAUD, clock=_clock.SYSTEM) -> "Transport":
    """A ``Transport`` on the opened port ``port`` (a device name or a pyserial URL)."""
    import serial  # noqa: PLC0415 - a real port only; tests and CI have no pyserial

    keep_the_last_error()
    if "://" in port:
        ser = serial.serial_for_url(port, do_not_open=True)
    else:
        ser = serial.Serial()
    ser.dtr = False
    ser.rts = False
    if "://" not in port:
        ser.port = port
    ser.baudrate = baudrate
    ser.timeout = READ_TIMEOUT_S
    ser.write_timeout = WRITE_TIMEOUT_S
    ser.exclusive = True
    try:
        _told(ser.open)
    except OSError as exc:
        if _is_busy(str(exc)):
            raise PortBusy(f"{port} is opened by another program") from exc
        raise
    return Transport(ser, clock)


class Transport:
    """One open pyserial-shaped port, on the injected clock."""

    def __init__(self, port, clock=_clock.SYSTEM):
        self.port = port
        self.clock = clock
        self.asked_ns = clock.monotonic_ns()    # when the last ``read_chunk`` began: what had come by then has been read
        self._running = False
        self._thread = None

    def write(self, data: bytes) -> None:
        _told(self.port.write, bytes(data))

    def set_baudrate(self, baudrate: int) -> None:
        if self.port.baudrate != baudrate:
            _told(setattr, self.port, "baudrate", baudrate)

    def waiting(self) -> int:
        """How many bytes lie in the port."""
        return _told(getattr, self.port, "in_waiting")

    def drop_input(self) -> None:
        """What lies in the port is thrown away."""
        _told(self.port.reset_input_buffer)

    def read_chunk(self):
        """``(bytes, arrival_ns)``: what the port has (waits at most the port's timeout for the first byte);
        the stamp is taken right after the read returns, before anything is decoded."""
        self.asked_ns = self.clock.monotonic_ns()
        data = _told(self.port.read, max(1, self.waiting()))
        arrival_ns = self.clock.monotonic_ns()
        return data, arrival_ns

    def en_pulse(self) -> None:
        """RTS asserted 100 ms with DTR deasserted, then released: the ESP32 resets and boots normally."""
        _told(setattr, self.port, "dtr", False)
        _told(setattr, self.port, "rts", True)
        self.clock.sleep(EN_PULSE_S)
        _told(setattr, self.port, "rts", False)

    # ── the reader thread ──────────────────────────────────────────────────
    def start_reader(self, on_chunk, on_error) -> None:
        """``on_chunk(bytes, arrival_ns)`` after every read (empty bytes when the read timed out);
        ``on_error(exc)`` once when the port or the callback fails, and the thread ends."""
        self._running = True
        self._thread = threading.Thread(target=self._read_loop, args=(on_chunk, on_error),
                                        name="armlink-board-reader", daemon=True)
        self._thread.start()

    def _read_loop(self, on_chunk, on_error) -> None:
        while self._running:
            try:
                data, arrival_ns = self.read_chunk()
                on_chunk(data, arrival_ns)
            except Exception as exc:  # noqa: BLE001 - the port went away, or the client broke: either ends it
                if self._running:
                    self._running = False
                    on_error(exc)
                return

    def stop_reader(self) -> None:
        self._running = False
        thread, self._thread = self._thread, None
        if thread is not None and thread is not threading.current_thread():
            thread.join(JOIN_S)

    def close(self) -> None:
        self.stop_reader()
        _told(self.port.close)
