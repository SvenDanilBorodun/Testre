# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The soft board: the firmware core with the kernel, through ctypes, on a simulated servo bus (spec B,
B08; appendix protocol §9.3; dev/CI only, never shipped).

``libbpkernel`` (``native/firmware/host/hostbuild.py::build_kernel_lib``: the board core of
``native/firmware/core`` plus ``host/softboard_glue.c``, a plain ``-O1 -g`` build) runs here with a HAL
written in Python: the servo bus is a ``feetech_sim.SimBus`` (or a real plain adapter through pyserial,
``PySerialBus``), the host link is in-process. Everything runs on the bus's injected clock: the board's
own time restarts at 0 at every reset (``esp_timer``), a bus tick runs at every 10 ms slot of board
time (a tick that overran skips the slots it covered, as the ESP32's task notifications collapse), and
no test waits on the wall clock (FX-E3).

Injected (appendix protocol §9.3): the IO0 level (the BOOT key, R4), flash operations of
``flash_erase_ms`` per 4 KB sector that stall both cores (the bus ticks and the link task's monitor
samples stop meanwhile, FX-A3, FX-B5), a hung bus task (``hang``), a link task held up (``hold_link``), a
link with no room for a frame (``link_full``), and a reset with a chosen reason and a
fresh random ``boot_id``. The link task's bus-cycle monitor (``core/monitor.c``) is sampled every 50 ms
of board time when ``monitor=True``; a restart it orders is recorded in ``monitor_restarts`` (and done,
with ``monitor_resets=True``).

``flash=`` (a ``softflash.SoftFlash``) makes it a board that takes updates (B10): every start runs the image the flash's
bootloader picks, with that image's build number and keys, and a REBOOT is a real one. ``images`` says what an image does
that this core does not: ``{build: {"core": …, "defines": …}}`` runs it on another build of the core, ``{"crash": reason}``
ends every start of it with that reset reason, ``{"mute": True}`` neither hears nor speaks. The stalls of its flash
writes are ``flash_erase_ms`` a sector; ``verify_ms`` is each of the two checks of a whole image.

The host side: ``SoftBoard.host()`` is a test host (frames out with automatic ``cmd_id``s, every frame
the board sent decoded with its board time); ``SoftBoard.serial()`` a pyserial-shaped port on the same
clock (``read`` with a ``timeout`` runs the board until the bytes come); ``serve_socket`` serves the link
on ``socket://127.0.0.1:<port>`` (wall clock, dev use).

For a host program under test (the arm link's board client, B13a): ``host_frames`` lists every frame the
board received; ``answer_late(name, delay_us)`` delivers every ACK of the next command of that type
``delay_us`` late on the link, or never with ``None`` (the board applies and answers as always; only the
delivery is late, as a stalled link task or a lost frame would make it); ``inject_log`` puts a LOG frame of
any text on the link as the firmware could send it; ``host_clock()`` is the host's clock on the same time
line (``sleep`` runs the board meanwhile); ``ShiftedSoftBoardSerial`` shows the board as a firmware of
another protocol range. None of these is in the trace: they change what reaches the host, never the core.

Every scenario can record a trace (``trace=True``; ``save_trace``): each top-level call (a reset, link
bytes, a bus tick) and each HAL call with its inputs and outputs, one record per line —
``I <boot_id> <boot_count> <reset_reason> <attach> <the two kept words> <the RTC's tick> <0|1: takes updates> <slot size> <build>
<trial> <other_aborted> <the record>``, ``U <function> <in> <result> <out>`` (an update function of the HAL), ``R <hex>``, ``K``, ``N <t>``, ``S <hex>``,
``V <n> <deadline> <hex> <first>``, ``O <level>``, ``P <the RTC's counter>``, ``W <hex>``, ``F <hex>`` (no room on the link), ``H <0|1>``
(the link task held up), ``M`` and ``E <0|1>`` (a sample of the bus monitor and its verdict). ``native/firmware/host/trace_replay.c``,
built with the sanitizers, replays it and must produce the identical outputs (B08 acceptance 9).
"""

from __future__ import annotations

import ctypes
import os
import random
import socket
import sys
import threading
import weakref

from . import feetech_sim as fs

_HERE = os.path.dirname(os.path.abspath(__file__))
_NATIVE = os.path.abspath(os.path.join(_HERE, "..", ".."))
_HOST = os.path.join(_NATIVE, "firmware", "host")
_PROTOCOL = os.path.join(_NATIVE, "protocol")
for _p in (_HOST, _PROTOCOL):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import codes as _codes  # noqa: E402
from edubotics_boardproto import NAMES_STOPS, frame, pack, unpack  # noqa: E402

PROD, BENCH = 1, 2
TICK_US = 10_000
BOOT_US = 30_000                 # ROM and bootloader before app_main (the B03 harness's value)
MONITOR_SAMPLE_US = 50_000       # core/monitor.h BP_MONITOR_SAMPLE_US
SYSTEM_RESETS = (1, 9)           # esp_reset_reason_t power-on, brown-out: these reset the RTC's clock too
VIEW_WORDS = 18
STATE = {name: value for name, value in G.ENUMS["kernel_state"].items()}
STATE_NAMES = {value: name for name, value in STATE.items()}
LATCH = {name: 1 << bit for name, bit in G.BITS["latch"].items()}
CODES = {c.name: c.value for c in _codes.CODES}

_NOW = ctypes.CFUNCTYPE(ctypes.c_int64)
_WRITE = ctypes.CFUNCTYPE(None, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t)
_LINK = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t)
_RECV = ctypes.CFUNCTYPE(ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t, ctypes.c_int64,
                         ctypes.POINTER(ctypes.c_int64))
_IO0 = ctypes.CFUNCTYPE(ctypes.c_int)
_TICKS = ctypes.CFUNCTYPE(ctypes.c_uint64)
_OUT = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_uint8))
_SIGNED = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t, ctypes.POINTER(ctypes.c_uint8))
_DONE = ctypes.CFUNCTYPE(None)
RECORD_SIZE = 4 * (1 + 3 + 2 * 8 + 2 + 1 + 2 + 1)      # bp_hal.h bp_record_t, all 32-bit words


class _Update(ctypes.Structure):
    """softboard_glue.h ``bp_sb_update_t``."""
    _fields_ = [("save", _LINK), ("keep", _IO0), ("begin", _IO0), ("write", _LINK), ("digest", _OUT), ("finish", _IO0), ("abort", _DONE),
                ("wipe", _DONE), ("select", _IO0), ("confirm", _IO0), ("random", _WRITE), ("authority_signed", _SIGNED),
                ("slot_size", ctypes.c_uint32), ("build_number", ctypes.c_uint32), ("trial", ctypes.c_uint8),
                ("other_aborted", ctypes.c_uint8),
                ("record", ctypes.c_uint8 * RECORD_SIZE)]

_LIBS: dict = {}                 # a build → its copies that are loaded, each with the board that has it (``whose``)
_TAKES_ONE = threading.Lock()


def _nobody():
    return None


def load_library(variant=PROD, tracker=False, defines=(), core=hostbuild.CORE, board=None):
    """``libbpkernel`` for a variant (built once per process), of ``core/`` or a ``hostbuild.core_with`` copy. For a ``board`` a copy
    that no other has until this one is closed or gone. A chip has one board and one bus task, so the core keeps the servos' answers in
    ``static`` memory; two boards on two threads of a process shared it, and one took the other's arm for its own (2026-12-27)."""
    key = (variant, bool(tracker), tuple(defines), core)
    with _TAKES_ONE:
        copies = _LIBS.setdefault(key, [])
        there = next((lib for lib in copies if board is None or lib.whose() is board), None) or next(
            (lib for lib in copies if lib.whose() is None), None)
        if there is None:
            built = hostbuild.build_kernel_lib(variant, tracker, defines, core)
            there = _load(hostbuild.copy_of(built) if copies else built)
            copies.append(there)
        if board is not None:
            there.whose = weakref.ref(board)
        return there


def _load(path):
    lib = ctypes.CDLL(path)
    lib.whose = _nobody
    lib.bp_sb_new.restype = ctypes.c_void_p
    lib.bp_sb_free.argtypes = [ctypes.c_void_p]
    lib.bp_sb_init.argtypes = [ctypes.c_void_p, _NOW, _LINK, _WRITE, _RECV, _IO0, ctypes.c_uint32,
                               ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int, ctypes.POINTER(ctypes.c_uint32),
                               _TICKS, ctypes.c_uint32]
    lib.bp_sb_set_update.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Update)]
    lib.bp_sb_restart.argtypes = [ctypes.c_void_p]
    lib.bp_sb_chip.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.bp_sb_link_rx.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t]
    lib.bp_sb_bus_tick.argtypes = [ctypes.c_void_p]
    lib.bp_sb_link_hold.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.bp_sb_view.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int32)]
    for name in ("bp_sb_flash_request", "bp_sb_flash_poll", "bp_sb_flash_begin", "bp_sb_flash_end"):
        getattr(lib, name).argtypes = [ctypes.c_void_p]
    lib.bp_sb_monitor_new.restype = ctypes.c_void_p
    lib.bp_sb_monitor_free.argtypes = [ctypes.c_void_p]
    lib.bp_sb_monitor.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.bp_sb_monitor_sample.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_int64,
                                         ctypes.c_int64, ctypes.c_uint32]
    lib.bp_sb_exec_jump.argtypes = [ctypes.POINTER(ctypes.c_int32), ctypes.POINTER(ctypes.c_int64), ctypes.c_int,
                                    ctypes.POINTER(ctypes.c_int64), ctypes.c_int, ctypes.POINTER(ctypes.c_int32)]
    return lib


def exec_jump(points, samples, variant=PROD):
    """The C executor's MOVING path alone: a JUMP of ``points`` [(t_us, six ticks)] applied at board time
    0, one cycle at each sample time; the goals as written (command clamp included), one list per sample."""
    lib = load_library(variant)
    n, m = len(points), len(samples)
    ticks = (ctypes.c_int32 * (6 * n))(*[x for _t, p in points for x in p])
    times = (ctypes.c_int64 * n)(*[t for t, _p in points])
    at = (ctypes.c_int64 * m)(*samples)
    out = (ctypes.c_int32 * (6 * m))()
    result = lib.bp_sb_exec_jump(ticks, times, n, at, m, out)
    if result != 0:
        raise ValueError(f"the JUMP was refused ({result})")
    return [list(out[6 * i:6 * i + 6]) for i in range(m)]


class PySerialBus:
    """The HAL's bus over a real plain adapter (pyserial, 1 Mbaud) on the wall clock: ``send`` writes
    and returns after the last bit, ``recv`` reads until n bytes or the deadline (board time)."""

    def __init__(self, port: str, baudrate: int = 1_000_000):
        import serial  # noqa: PLC0415 (dev use only; never imported by the tests)
        self.clock = fs.RealClock()
        self._serial = serial.Serial(port, baudrate=baudrate, timeout=0)

    def send(self, data: bytes, drop_stale: bool = True) -> int:
        if drop_stale:
            self._serial.reset_input_buffer()
        self._serial.write(bytes(data))
        self._serial.flush()
        return self.clock.now_us

    def recv(self, n: int, deadline_us):
        out = bytearray()
        first = None
        while len(out) < n and (deadline_us is None or self.clock.now_us < deadline_us):
            chunk = self._serial.read(n - len(out))
            if chunk:
                if first is None:
                    first = self.clock.now_us
                out += chunk
        return bytes(out), first


class SoftBoard:
    """One HAT (A) running the firmware core with the kernel on a simulated (or real) servo bus."""

    def __init__(self, bus=None, *, variant=PROD, tracker=False, attach=True, flash_erase_ms=0, trace=False,
                 monitor=False, monitor_resets=False, reset_reason=1, boot_id=None, defines=(), core=hostbuild.CORE,
                 chip=1, flash=None, images=None, verify_ms=0, rng=None):
        """``chip``: the last byte of its number (``mac``), which no other board has."""
        self.chip = chip
        self.bus = bus if bus is not None else fs.v1_arm()
        self.clock = self.bus.clock
        self.variant, self.tracker, self.attach = variant, bool(tracker), bool(attach)
        self.defines = tuple(defines)
        self.core = core
        self.flash, self.images, self.verify_ms = flash, dict(images or {}), verify_ms
        self.rng = rng if rng is not None else random.SystemRandom().randbytes
        self.mute = False
        self.one_library = True          # else the trace holds more than one build of the core: it cannot be replayed
        self.lib = load_library(variant, tracker, defines, core, self)
        self.flash_erase_ms = flash_erase_ms
        self.io0_low = False
        self.link_full = False           # the UART's buffer has no room for a frame
        self.monitor, self.monitor_resets = monitor, monitor_resets
        self.monitor_restarts = []       # board times the monitor ordered a restart
        # The chip's RTC: two words no reset clears (a power-on neither), and the counter of an oscillator near 150 kHz,
        # which starts at 0 with the power; ``rtc_off``: how much faster it runs than it was measured at the start.
        self.idle_keep = (ctypes.c_uint32 * 2)()
        self.rtc_hz, self.rtc_off = 150_000, 0.0
        self._rtc, self._rtc_at = 0.0, 0
        self.boot_count = 0
        self.boot_ids = []
        self.resets = []                 # (sim time, reason) of every reset after the first
        self.trace = [] if trace else None
        self.frames = []                 # every frame the board sent: (board µs, name, fields, sim µs)
        self.bad_link_frames = 0
        self._chunks = []                # (board µs, bytes) written, not yet decoded
        self._decoder = frame.StreamDecoder()
        self._unread = bytearray()       # bytes for the serial port's reader
        self.host_frames = []            # every frame the board received: (board µs, name, fields, sim µs)
        self._host_decoder = frame.StreamDecoder()
        self._late_next = {}             # message name -> delay (µs, None = never) for its next command
        self._late_ids = {}              # cmd_id -> delay of every ACK of that command
        self._held = []                  # (sim µs it reaches the host, bytes) of ACKs delivered late
        self._hung_until = None
        self._flash_pending = 0
        self._flash_sectors = 1
        self.flash_log = []              # (board µs, kernel state, sectors) of every flash write run
        self._sb = ctypes.c_void_p(self.lib.bp_sb_new())
        self._monitor = ctypes.c_void_p(self.lib.bp_sb_monitor_new())
        self._callbacks = (_NOW(self._hal_now), _LINK(self._hal_link_write), _WRITE(self._hal_bus_send),
                           _RECV(self._hal_bus_recv), _IO0(self._hal_io0))
        self._ticks = _TICKS(self._hal_rtc_ticks)
        self._update = None if flash is None else _Update(
            _LINK(self._up_save), _IO0(self._up_keep), _IO0(self._up_begin), _LINK(self._up_write), _OUT(self._up_digest),
            _IO0(self._up_finish), _DONE(self._up_abort), _DONE(self._up_wipe), _IO0(self._up_select), _IO0(self._up_confirm),
            _WRITE(self._up_random), _SIGNED(self._up_signed), 0 if flash is None else flash.slot_size)
        self._epoch = 0
        self._next_tick = 0
        self._next_sample = 0
        self.reset(reset_reason, boot_id=boot_id, first=True)

    # ── the HAL ────────────────────────────────────────────────────────────
    def _rec(self, *fields):
        if self.trace is not None:
            self.trace.append(" ".join(str(f) for f in fields))

    def _hal_now(self):
        t = self.clock.now_us - self._epoch
        self._rec("N", t)
        return t

    def rtc_ticks(self) -> int:
        """The RTC's counter now."""
        now = self.clock.now_us
        self._rtc += (now - self._rtc_at) * self.rtc_hz * (1.0 + self.rtc_off) / 1e6
        self._rtc_at = now
        return int(self._rtc)

    def _hal_rtc_ticks(self):
        ticks = self.rtc_ticks()
        self._rec("P", ticks)
        return ticks

    def _hal_link_write(self, data, n):
        raw = ctypes.string_at(data, n)
        if self.mute:
            return 1
        if self.link_full:
            self._rec("F", raw.hex())
            return 0
        self._rec("W", raw.hex())
        self._chunks.append((self.clock.now_us - self._epoch, raw, self.clock.now_us))
        delay = self._late_ack_delay(raw)
        if delay is False:
            self._unread += raw
        elif delay is not None:
            self._held.append((self.clock.now_us + delay, raw))
        return 1

    def _late_ack_delay(self, raw):
        """False: deliver now; else the delay (µs, None = never) of an ACK of a command answered late.
        The board writes every frame whole, one per call."""
        if not self._late_ids or len(raw) < 2:
            return False
        try:
            packet = frame.decode_frame(raw[:-1])
        except frame.FrameError:
            return False
        if packet.type != G.TYPE_ACK:
            return False
        _name, fields = unpack(packet)
        return self._late_ids.get(fields["cmd_id"], False)

    def _hal_bus_send(self, data, n):
        raw = ctypes.string_at(data, n)
        self._rec("S", raw.hex())
        self.bus.send(raw, drop_stale=True)

    def _hal_bus_recv(self, buf, n, deadline, first_ptr):
        got, first = self.bus.recv(n, deadline + self._epoch)
        if got:
            ctypes.memmove(buf, got, len(got))
        first_board = -1 if first is None else first - self._epoch
        if got and first_ptr:
            first_ptr[0] = first_board
        self._rec("V", n, deadline, got.hex() or "-", first_board)
        return len(got)

    def _hal_io0(self):
        level = 1 if self.io0_low else 0
        self._rec("O", level)
        return level

    # ── the update HAL (B10) ───────────────────────────────────────────────
    def _flashed(self, name, sent, does):
        """One flash operation of the link task: its epoch, the stall of both cores for the sectors it erased."""
        self.lib.bp_sb_flash_begin(self._sb)
        before = len(self.flash.log)
        ok = int(does())
        sectors = sum(entry[1] for entry in self.flash.log[before:])
        self.flash_log.append((self.now_us, name, sectors))
        self.clock.advance(int(sectors * self.flash_erase_ms * 1000))
        self._next_sample = max(self._next_sample, self.now_us)
        self.lib.bp_sb_flash_end(self._sb)
        self._rec("U", name, sent.hex() or "-", ok, "-")
        return ok

    def _up_save(self, data, n):
        raw = ctypes.string_at(data, n)
        return self._flashed("save", raw, lambda: self.flash.save(raw))

    def _up_keep(self):
        return self._flashed("keep", b"", self.flash.keep)

    def _up_begin(self):
        return self._flashed("begin", b"", self.flash.begin)

    def _up_write(self, data, n):
        raw = ctypes.string_at(data, n)
        return self._flashed("write", raw, lambda: self.flash.write(raw))

    def _up_digest(self, out):
        value = self.flash.digest()
        ctypes.memmove(out, value, 32)
        self._rec("U", "digest", "-", 1, value.hex())
        return 1

    def _up_finish(self):
        self.clock.advance(int(self.verify_ms * 1000))
        return self._flashed("finish", b"", self.flash.finish)

    def _up_abort(self):
        self.flash.abort()
        self._rec("U", "abort", "-", 1, "-")

    def _up_wipe(self):
        self._flashed("wipe", b"", self.flash.wipe)

    def _up_select(self):
        self.clock.advance(int(self.verify_ms * 1000))
        return self._flashed("select", b"", self.flash.select)

    def _up_confirm(self):
        return self._flashed("confirm", b"", self.flash.confirm)

    def _up_random(self, out, n):
        value = self.rng(n)
        ctypes.memmove(out, value, n)
        self._rec("U", "random", "-", 1, value.hex())

    def _up_signed(self, message, n, signature):
        sent = ctypes.string_at(message, n) + ctypes.string_at(signature, 64)
        ok = int(self.flash.authority_signed(sent[:n], sent[n:]))
        self._rec("U", "signed", sent.hex(), ok, "-")
        return ok

    def _start_image(self):
        """The image this start runs: the bootloader's choice, its library, what its start finds."""
        self.flash.boot()
        facts = self.flash.facts()
        what = self.images.get(facts["build_number"], {})
        self.mute = bool(what.get("mute"))
        lib = load_library(facts["variant"], self.tracker, what.get("defines", self.defines), what.get("core", self.core), self)
        if lib is not self.lib:
            self.one_library = False
            self.lib.bp_sb_free(self._sb)
            self.lib.bp_sb_monitor_free(self._monitor)
            self.lib.whose = _nobody
            self.lib, self.variant = lib, facts["variant"]
            self._sb = ctypes.c_void_p(lib.bp_sb_new())
            self._monitor = ctypes.c_void_p(lib.bp_sb_monitor_new())
        for name in ("build_number", "trial", "other_aborted"):
            setattr(self._update, name, int(facts[name]))
        record = self.flash.record[:RECORD_SIZE].ljust(RECORD_SIZE, b"\0")
        ctypes.memmove(self._update.record, record, RECORD_SIZE)
        self.lib.bp_sb_set_update(self._sb, ctypes.byref(self._update))
        return what.get("crash"), (1, self.flash.slot_size, *(int(facts[n]) for n in (
            "build_number", "trial", "other_aborted")), record.hex())

    def restart_if_ordered(self):
        """REBOOT, the passthrough's end, a failed self-test: the chip restarts itself."""
        while self.flash is not None and self.lib.bp_sb_restart(self._sb):
            self.reset(reason=3)

    # ── life cycle ─────────────────────────────────────────────────────────
    def reset(self, reason=1, boot_id=None, first=False):
        """A power-on or a reset: board time restarts, a fresh random boot_id, the first bus tick runs
        the read-only boot probe. The servos keep whatever they hold, and so do the two words of ``idle_keep``."""
        if not first:
            self.resets.append((self.clock.now_us, reason))
        self.rtc_ticks()
        if first or reason in SYSTEM_RESETS:
            self._rtc = 0.0
        self.clock.advance(BOOT_US)
        self._epoch = self.clock.now_us - BOOT_US
        self.boot_count += 1
        bid = boot_id if boot_id is not None else random.SystemRandom().randrange(1, 1 << 32)
        self.boot_ids.append(bid)
        tick_q19 = round((1 << 19) * 1e6 / self.rtc_hz)
        crash, update = (None, (0, 0, 0, 0, 0, "-")) if self.flash is None else self._start_image()
        self._rec("I", bid, self.boot_count, reason, int(self.attach), *self.idle_keep, tick_q19, *update)
        self.lib.bp_sb_init(self._sb, *self._callbacks, bid, self.boot_count, reason, int(self.attach), self.idle_keep,
                            self._ticks, tick_q19)
        self.lib.bp_sb_chip(self._sb, self.chip)
        self._next_tick = self.now_us
        self._next_sample = self.now_us + MONITOR_SAMPLE_US
        self.lib.bp_sb_monitor_free(self._monitor)
        self._monitor = ctypes.c_void_p(self.lib.bp_sb_monitor_new())
        if crash is not None:
            self.reset(reason=crash)
            return
        self.tick()
        self.restart_if_ordered()

    @property
    def now_us(self) -> int:
        """The board's own time (µs since its last reset)."""
        return self.clock.now_us - self._epoch

    def tick(self):
        """One bus tick at the next 10 ms slot (the clock moves there first)."""
        now = self.now_us
        if now > self._next_tick:  # an overrun: the slots it covered are skipped
            self._next_tick += -(-(now - self._next_tick) // TICK_US) * TICK_US
        self.clock.advance_to(self._next_tick + self._epoch)
        self._next_tick += TICK_US
        self._rec("K")
        self.lib.bp_sb_bus_tick(self._sb)
        if self._flash_pending and self.lib.bp_sb_flash_poll(self._sb):
            self._flash_pending -= 1
            self._run_flash(self._flash_sectors)
        self.restart_if_ordered()

    def advance_to(self, board_us: int):
        """Run the board until board time ``board_us``: every tick whose slot falls at or before it."""
        while True:
            hung = self._hung_until is not None and self._next_tick < self._hung_until
            nxt = self._hung_until if hung else self._next_tick
            release = self.next_release_us()
            if release is not None and release <= min(nxt, board_us):
                self._sample_until(release)
                self.clock.advance_to(release + self._epoch)
                self._release_held()
                continue
            if nxt > board_us:
                break
            self._sample_until(nxt)
            if hung:
                self.clock.advance_to(self._hung_until + self._epoch)
                self._next_tick = self._hung_until
                self._hung_until = None
                continue
            self.tick()
        self._sample_until(board_us)
        self.clock.advance_to(board_us + self._epoch)
        self._release_held()

    def next_release_us(self):
        """Board time at which the next late ACK reaches the host (None: none waits)."""
        return min(t for t, _raw in self._held) - self._epoch if self._held else None

    def _release_held(self):
        due = [(t, raw) for t, raw in self._held if t <= self.clock.now_us]
        if due:
            self._held = [(t, raw) for t, raw in self._held if t > self.clock.now_us]
            for _t, raw in sorted(due, key=lambda item: item[0]):
                self._unread += raw

    def advance(self, dt_us: int):
        self.advance_to(self.now_us + int(dt_us))

    def run_cycles(self, n: int):
        for _ in range(n):
            self.tick()

    def _sample_until(self, board_us):
        while self.monitor and self._next_sample <= board_us:
            t = self._next_sample
            self._next_sample += MONITOR_SAMPLE_US
            self.clock.advance_to(max(t, self.now_us) + self._epoch)
            self._rec("M")
            restart = self.lib.bp_sb_monitor(self._sb, self._monitor)  # what the HAT's link task calls
            self._rec("E", restart)
            if restart:
                self.monitor_restarts.append(t)
                if self.monitor_resets:
                    self.clock.advance_to(t + self._epoch)
                    self.reset(reason=3)  # ESP_RST_SW: the monitor's esp_restart
                    return

    # ── injections ─────────────────────────────────────────────────────────
    def hang(self, duration_us: int):
        """The bus task stops for ``duration_us`` (no tick); the link task's monitor keeps sampling."""
        self._hung_until = self.now_us + int(duration_us)

    def hold_link(self, held: bool = True):
        """The link task held up (or released): what the bus task makes stays on the board."""
        self._rec("H", int(held))
        self.lib.bp_sb_link_hold(self._sb, int(held))

    def flash_write(self, sectors: int = 1) -> bool:
        """A flash write of ``sectors`` 4 KB sectors from the link task, under the flash rule: run now
        (True) or deferred until a state allows it (False; run by the first tick that may)."""
        self._flash_sectors = sectors
        if self.lib.bp_sb_flash_request(self._sb):
            self._run_flash(sectors)
            return True
        self._flash_pending += 1
        return False

    def _run_flash(self, sectors):
        self.lib.bp_sb_flash_begin(self._sb)
        self.flash_log.append((self.now_us, self.view()["state"], sectors))
        # both cores stall: no tick and no monitor sample while the sectors are erased and written
        self.clock.advance(int(sectors * self.flash_erase_ms * 1000))
        self._next_sample = max(self._next_sample, self.now_us)
        self.lib.bp_sb_flash_end(self._sb)

    def view(self) -> dict:
        out = (ctypes.c_int32 * VIEW_WORDS)()
        self.lib.bp_sb_view(self._sb, out)
        v = list(out)
        return {"initialised": v[0], "state": v[1], "state_name": STATE_NAMES.get(v[1]), "mode": v[2],
                "torque_mask": v[3], "torque_read_mask": v[4], "latch": v[5], "key_down": v[6], "cycle": v[7],
                "bus_progress": v[8], "flash_epoch": v[9], "queued": v[10], "goal": v[11:17], "stops": v[17] & 0xFFFFFFFF}

    # ── the link ───────────────────────────────────────────────────────────
    def link_rx(self, data: bytes):
        """Host bytes reaching the board now."""
        data = bytes(data)
        if self.mute:
            return
        self._rec("R", data.hex())
        for packet in self._host_decoder.feed(data):
            try:
                name, fields = unpack(packet)
            except ValueError:
                name, fields = None, {"type": packet.type, "payload": packet.payload}
            self.host_frames.append((self.now_us, name, fields, self.clock.now_us))
            if name in self._late_next and "cmd_id" in fields:
                self._late_ids[fields["cmd_id"]] = self._late_next.pop(name)
        self.lib.bp_sb_link_rx(self._sb, data, len(data))
        self.restart_if_ordered()

    def answer_late(self, name: str, delay_us):
        """Every ACK of the next ``name`` command (by its cmd_id, re-sends included) reaches the host
        ``delay_us`` after the board wrote it; ``None``: never. The board applies the command as always."""
        self._late_next[name] = None if delay_us is None else int(delay_us)

    def inject_log(self, text: str, level: int = 1):
        """A LOG frame with ``text`` (latin-1, ≤ 200 bytes) on the link now, as the firmware could send it."""
        raw = frame.encode_frame(pack("LOG", {"level": level, "text": text}))
        self._chunks.append((self.now_us, raw, self.clock.now_us))
        self._unread += raw

    def host_clock(self):
        """The host's clock on the board's time line: ``monotonic_ns`` reads it, ``sleep`` runs the board."""
        return _HostClock(self)

    def received(self):
        """Every frame the board has sent, decoded: [(board µs, name, fields, sim µs)]."""
        for t, raw, sim in self._chunks:
            for packet in self._decoder.feed(raw):
                name, fields = unpack(packet)
                self.frames.append((t, name, fields, sim))
        self._chunks.clear()
        self.bad_link_frames = self._decoder.bad_frames
        return self.frames

    def forget_frames(self):
        """Drop every frame received so far (a long scenario's memory): ``received`` starts empty."""
        self.received()
        self.frames.clear()

    def host(self, nonce=0x1234):
        return Host(self, nonce)

    def serial(self, timeout=0.2):
        return SoftBoardSerial(self, timeout)

    def save_trace(self, path):
        with open(path, "w", encoding="ascii") as fh:
            fh.write("\n".join(self.trace) + "\n")

    def close(self):
        if self._sb:
            self.lib.bp_sb_free(self._sb)
            self.lib.bp_sb_monitor_free(self._monitor)
            self._sb = None
            self.lib.whose = _nobody

    # ── a dev server on socket://127.0.0.1:<port> (wall clock) ─────────────
    def serve_socket(self, port: int = 0):
        """Serve the board's link to one TCP client (pyserial's ``socket://`` URLs); the board runs on the
        bus's clock, which must be a ``RealClock`` here. Returns the port; the server runs in a thread."""
        server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server.bind(("127.0.0.1", port))
        server.listen(1)

        def run():
            conn, _ = server.accept()
            conn.settimeout(0.002)
            with conn:
                while True:
                    try:
                        data = conn.recv(4096)
                        if not data:
                            return
                        self.link_rx(data)
                    except socket.timeout:
                        pass
                    self.advance_to(self.now_us)
                    if self._unread:
                        conn.sendall(bytes(self._unread))
                        self._unread.clear()
                    if self.now_us >= self._next_tick:
                        self.tick()

        threading.Thread(target=run, daemon=True).start()
        return server.getsockname()[1]


class Host:
    """A test host on the soft board's link: HELLO, HEARTBEAT, commands with automatic ``cmd_id``s, and
    the decoded answers. It knows of every stop the moment it happens; a test that means a host which does not
    gives ``stops`` itself."""

    def __init__(self, sb: SoftBoard, nonce=0x1234):
        self.sb = sb
        self.nonce = nonce
        self._next_id = 1
        self._seq = 0
        self._flushed = False

    def send(self, name, fields=None):
        """One frame to the board now; a command without a ``cmd_id`` gets the next one (returned)."""
        fields = dict(fields or {})
        message = G.MESSAGE_BY_NAME[name]
        if any(f["name"] == "cmd_id" for f in message["fields"]) and "cmd_id" not in fields:
            fields["cmd_id"] = self._next_id
            self._next_id += 1
        if name in NAMES_STOPS:
            fields.setdefault("stops", self.sb.view()["stops"])
        packet = pack(name, fields, self._seq)
        self._seq = (self._seq + 1) & 0xFFFF
        wire = frame.encode_frame(packet)
        if not self._flushed:
            wire = b"\x00" + wire
            self._flushed = True
        self.sb.link_rx(wire)
        return fields.get("cmd_id")

    def hello(self, proto=1, host_kind=1, nonce=None):
        if nonce is not None:
            self.nonce = nonce
        self.send("HELLO", {"proto": proto, "host_kind": host_kind, "session_nonce": self.nonce})
        return self.last("HELLO_ACK")

    def heartbeat(self):
        self.send("HEARTBEAT", {"session_nonce": self.nonce})

    # answers
    def named(self, name):
        return [f for _t, n, f, _s in self.sb.received() if n == name]

    def timed(self, name):
        return [(t, f) for t, n, f, _s in self.sb.received() if n == name]

    def last(self, name):
        found = self.named(name)
        return found[-1] if found else None

    def ack(self, cmd_id):
        acks = [a for a in self.named("ACK") if a["cmd_id"] == cmd_id]
        return acks[-1] if acks else None

    def result(self, cmd_id):
        a = self.ack(cmd_id)
        return None if a is None else a["result"]

    def events(self, code=None):
        return [e for e in self.named("EVENT") if code is None or e["code"] == (CODES[code] if isinstance(code, str)
                                                                                 else code)]

    def states(self):
        return self.named("STATE")


class _HostClock:
    """The host's monotonic clock on the soft board's simulated time line (µs resolution)."""

    def __init__(self, sb: SoftBoard):
        self.sb = sb

    def monotonic_ns(self) -> int:
        return self.sb.clock.now_us * 1000

    def sleep(self, seconds: float):
        if seconds < 0:
            raise ValueError("sleep length must be non-negative")
        self.sb.advance(int(round(seconds * 1e6)))


class SoftBoardSerial:
    """The host end of the soft board's link, pyserial-shaped, on the soft board's clock: ``write``
    reaches the board at once, ``read`` returns what the board sent and, while too little has arrived
    and ``timeout`` allows, runs the board on (simulated time, no wall-clock wait)."""

    def __init__(self, sb: SoftBoard, timeout=0.2):
        self.sb = sb
        self.timeout = timeout
        self.is_open = True
        self.port = "softboard"
        self.baudrate = 2_000_000
        self.dtr = self._rts = False

    @property
    def rts(self):
        return self._rts

    @rts.setter
    def rts(self, value):
        """Released with DTR deasserted: the EN pulse, a power-on to the chip."""
        was, self._rts = self._rts, bool(value)
        if was and not self._rts and not self.dtr:
            self.sb.reset(1)

    def _pending(self) -> bytearray:
        """The bytes ready for the host."""
        return self.sb._unread

    @property
    def in_waiting(self):
        return len(self._pending())

    def write(self, data):
        self.sb.link_rx(bytes(data))
        return len(data)

    def flush(self):
        pass

    def read(self, size=1):
        if size <= 0:
            return b""
        deadline = None if self.timeout is None else self.sb.now_us + int(round(self.timeout * 1e6))
        while len(self._pending()) < size:
            if deadline is not None and self.sb.now_us >= deadline:
                break
            step = self.sb._next_tick if deadline is None else min(self.sb._next_tick, deadline)
            release = self.sb.next_release_us()
            if release is not None:
                step = min(step, release)
            self.sb.advance_to(max(step, self.sb.now_us + 1))
        pending = self._pending()
        out = bytes(pending[:size])
        del pending[:size]
        return out

    def reset_input_buffer(self):
        self._pending().clear()

    def close(self):
        self.is_open = False


class ShiftedSoftBoardSerial(SoftBoardSerial):
    """The soft board seen as a firmware ``shift`` protocol versions newer (negative: older): PROBE_ACK's
    range and HELLO_ACK's accepted version are renumbered up on the way to the host, HELLO's version down on
    the way to the board, so the kernel's own HELLO rule decides (spec B, B13a acceptance 1)."""

    def __init__(self, sb: SoftBoard, timeout=0.2, shift=1):
        super().__init__(sb, timeout)
        self.shift = int(shift)
        self._out = bytearray()
        self._from_host = frame.StreamDecoder()
        self._from_board = frame.StreamDecoder()

    def write(self, data):
        out = bytearray()
        for packet in self._from_host.feed(bytes(data)):
            if packet.type == G.TYPE_HELLO:
                _name, fields = unpack(packet)
                fields["proto"] = min(max(fields["proto"] - self.shift, 0), 0xFF)
                packet = pack("HELLO", fields, packet.seq)
            out += frame.encode_frame(packet)
        self.sb.link_rx(bytes(out))
        return len(data)

    def _pending(self) -> bytearray:
        raw = bytes(self.sb._unread)
        self.sb._unread.clear()
        for packet in self._from_board.feed(raw):
            if packet.type in (G.TYPE_PROBE_ACK, G.TYPE_HELLO_ACK):
                name, fields = unpack(packet)
                if name == "PROBE_ACK":
                    fields["proto_min"] += self.shift
                    fields["proto_max"] += self.shift
                elif fields["proto_accepted"]:
                    fields["proto_accepted"] += self.shift
                packet = pack(name, fields, packet.seq)
            self._out += frame.encode_frame(packet)
        return self._out
