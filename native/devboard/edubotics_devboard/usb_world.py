# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A PC's USB serial ports, simulated, on one clock (spec B, B13; dev/CI only, never shipped).

``World`` lists ports (``device``, ``vid``, ``pid``, as pyserial lists them) and opens them as B13a's
``Transport`` the way ``transport.open_serial`` does (DTR and RTS deasserted). Behind a port: a soft board
(the HAT's ESP32 socket), a plain adapter on a simulated Feetech bus (``feetech_sim.SimBus``), or nothing
that answers. Each device keeps its own simulated clock; it is brought up to the world's time whenever the
host touches its port, and a read that waits moves the world on with it, so several devices share one
time line without stepping each other's clocks.

What the tests need of real ports: a byte written at the wrong baud rate is lost and a reply read at the
wrong baud rate is garbage (here: nothing) — a board speaks at 2 000 000, a Feetech bus at 1 000 000;
an RTS pulse with DTR deasserted resets a board (its EN pin); a board can be ``stuck`` (deaf until that
pulse: a ROM download mode, a hung firmware) or still booting (``deaf_s`` after the port opened); a port
can be held by another program (``busy``: ``PortBusy`` at open) or plugged in later (``at_s``); one that is open
is refused to everybody, the program that has it open included, as Windows and pyserial's lock do; a cable can be pulled
in the middle of a talk (``pull``: every call on the open port raises from then on, until ``plug``). Every
write is logged with the baud rate it went out at; ``open_now`` names the ports the host holds open.
"""

from __future__ import annotations

import os
import sys
from typing import NamedTuple

from . import feetech_sim as fs
from . import softboard as S

_ARMLINK = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "armlink"))
if _ARMLINK not in sys.path:
    sys.path.insert(0, _ARMLINK)

from edubotics_armlink.transport import FEETECH_BAUD, LINK_BAUD, READ_TIMEOUT_S, PortBusy, Transport  # noqa: E402

CH343 = (0x1A86, 0x55D3)


class PortInfo(NamedTuple):
    device: str
    vid: int
    pid: int


class WorldClock:
    """The world's time in integer µs; ``sleep`` only moves it (the devices catch up when touched)."""

    def __init__(self):
        self.now_us = 0

    def monotonic_ns(self) -> int:
        return self.now_us * 1000

    def sleep(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("time does not run backwards")
        self.now_us += int(round(seconds * 1e6))

    def advance_to(self, t_us: int) -> None:
        self.now_us = max(self.now_us, int(t_us))


class _Device:
    def __init__(self, world, name, vid_pid, at_s, busy):
        self.world = world
        self.name = name
        self.vid, self.pid = vid_pid
        self.at_us = int(round(at_s * 1e6))
        self.busy = busy
        self.opened = 0
        self.writes_left = None         # until the cable goes; None: it stays


class _Port:
    """The pyserial-shaped surface the transport uses; ``_baud`` is the rate the device understands."""

    _baud = 0

    def __init__(self, device, baudrate):
        self.device = device
        self.world = device.world
        self.port = device.name
        self.baudrate = baudrate
        self.timeout = READ_TIMEOUT_S
        self.is_open = True
        self.dtr = False
        self._rts = False

    @property
    def rts(self):
        return self._rts

    @rts.setter
    def rts(self, value):
        was, self._rts = self._rts, bool(value)
        if was and not self._rts and not self.dtr:
            self._en_pulse()

    def _en_pulse(self):
        pass

    def _speaks(self) -> bool:
        return self.baudrate == self._baud

    def _plugged(self):
        if self.device.writes_left == 0:
            raise OSError("the device was removed")

    def write(self, data) -> int:
        self._plugged()
        if self.device.writes_left is not None:
            self.device.writes_left -= 1
        data = bytes(data)
        self.world.writes.append((self.device.name, self.baudrate, data))
        self._sync()
        if self._speaks():
            self._deliver(data)
        return len(data)

    def read(self, size: int = 1) -> bytes:
        self._plugged()
        self._sync()
        if not self._speaks():
            self._discard()
            self.world.clock.sleep(self.timeout)
            self._sync()
            return b""
        got = self._receive(size)
        self.world.clock.advance_to(self._device_now())
        return got

    def reset_input_buffer(self):
        self._sync()
        self._discard()

    def close(self):
        self.is_open = False


class _BoardPort(_Port):
    _baud = LINK_BAUD

    def __init__(self, device, baudrate):
        super().__init__(device, baudrate)
        self._serial = S.SoftBoardSerial(device.sb, self.timeout)

    @property
    def in_waiting(self):
        self._sync()
        return self._serial.in_waiting if self._speaks() else 0

    def _device_now(self):
        return self.device.sb.clock.now_us

    def _sync(self):
        lag = self.world.clock.now_us - self._device_now()
        if lag > 0:
            self.device.sb.advance(lag)

    def _deliver(self, data):
        if not self.device.deaf():
            self.device.sb.link_rx(data)

    def _receive(self, size):
        self._serial.timeout = self.timeout
        return self._serial.read(size)

    def _discard(self):
        self._serial.reset_input_buffer()

    def _en_pulse(self):
        self._sync()
        self.device.sb.reset()
        self.device.stuck = False
        self.device.pulses += 1


class _BusPort(_Port):
    _baud = FEETECH_BAUD

    def __init__(self, device, baudrate):
        super().__init__(device, baudrate)
        self._serial = fs.FakeSerial(device.bus, timeout=self.timeout, port=device.name, baudrate=FEETECH_BAUD)

    @property
    def in_waiting(self):
        self._sync()
        return self._serial.in_waiting if self._speaks() else 0

    def _device_now(self):
        return self.device.bus.clock.now_us

    def _sync(self):
        self.device.bus.clock.advance_to(max(self.world.clock.now_us, self._device_now()))

    def _deliver(self, data):
        self._serial.write(data)
        self.world.clock.advance_to(self._device_now())

    def _receive(self, size):
        self._serial.timeout = self.timeout
        return self._serial.read(size)

    def _discard(self):
        self._serial.reset_input_buffer()


class _SilentPort(_Port):
    _baud = -1                  # speaks no rate: nothing ever answers

    in_waiting = 0

    def _sync(self):
        pass

    def _discard(self):
        pass


class _Board(_Device):
    def __init__(self, world, name, sb, vid_pid, at_s, busy, stuck, deaf_s):
        super().__init__(world, name, vid_pid, at_s, busy)
        self.sb = sb
        self.stuck = stuck
        self.deaf_us = int(round(deaf_s * 1e6))
        self.open_us = None
        self.pulses = 0

    def deaf(self) -> bool:
        return self.stuck or self.world.clock.now_us < self.open_us + self.deaf_us

    def port(self, baudrate):
        self.open_us = self.world.clock.now_us
        return _BoardPort(self, baudrate)


class _Adapter(_Device):
    def __init__(self, world, name, bus, vid_pid, at_s, busy):
        super().__init__(world, name, vid_pid, at_s, busy)
        self.bus = bus

    def port(self, baudrate):
        return _BusPort(self, baudrate)


class _Silent(_Device):
    def port(self, baudrate):
        return _SilentPort(self, baudrate)


class World:
    """The PC: its ports, one clock, a log of every open and every write."""

    def __init__(self):
        self.clock = WorldClock()
        self.devices = {}
        self.opens = []                 # (device, baudrate) of every open
        self.writes = []                # (device, baudrate, bytes) of every write
        self._ports = []

    def add_board(self, name, sb=None, *, vid_pid=CH343, at_s=0.0, busy=False, stuck=False, deaf_s=0.0):
        """A HAT's ESP32 socket with soft board ``sb`` (default: a provisioned V1 on its bus)."""
        sb = sb if sb is not None else S.SoftBoard(fs.v1_arm())
        self.devices[name] = _Board(self, name, sb, vid_pid, at_s, busy, stuck, deaf_s)
        return sb

    def add_adapter(self, name, bus, *, vid_pid=CH343, at_s=0.0, busy=False):
        """A plain adapter (or the HAT's servo socket) on the simulated bus ``bus``."""
        self.devices[name] = _Adapter(self, name, bus, vid_pid, at_s, busy)
        return bus

    def add_silent(self, name, *, vid_pid=CH343, at_s=0.0):
        """A port nothing behind answers (the HAT's servo socket while SW1 is glued to the ESP32 side)."""
        self.devices[name] = _Silent(self, name, vid_pid, at_s, False)

    def ports(self) -> list:
        """The ports plugged in now, as pyserial lists them."""
        return [PortInfo(d.name, d.vid, d.pid) for d in self.devices.values() if d.at_us <= self.clock.now_us]

    def open(self, name, baudrate) -> Transport:
        device = self.devices[name]
        if device.at_us > self.clock.now_us:
            raise FileNotFoundError(name)
        if device.busy or name in self.open_now():
            raise PortBusy(f"{name} is opened by another program")
        if device.writes_left == 0:
            raise FileNotFoundError(name)
        device.opened += 1
        self.opens.append((name, baudrate))
        port = device.port(baudrate)
        self._ports.append(port)
        return Transport(port, self.clock)

    def pull(self, name, after_writes=0):
        """The cable of ``name`` goes after that many more writes."""
        self.devices[name].writes_left = after_writes

    def plug(self, name):
        self.devices[name].writes_left = None

    def open_now(self) -> list:
        """The names of the ports opened and not closed again, in order (one per open)."""
        return [p.device.name for p in self._ports if p.is_open]

    def close(self):
        for device in self.devices.values():
            if isinstance(device, _Board):
                device.sb.close()
