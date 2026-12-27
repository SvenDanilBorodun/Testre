# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A Feetech STS servo bus, simulated byte by byte on an injected clock (spec B, B06; dev/CI only).

The oracle of the kernel tests (B08) and of the provisioning tests (B11), proven against today's
driver node and provisioning tool (``test_native_feetech_sim.py``). Stdlib only.

**The wire.** ``SimBus.send`` puts host bytes on the line at 1 Mbaud 8N1 (10 µs a byte) and returns
once the last one has left it; ``SimBus.recv`` returns the reply bytes that have arrived by a
deadline, advancing the clock to each byte's arrival — the shape of the firmware HAL's
``bus_send``/``bus_recv`` (``native/firmware/core/bp_hal.h``), so B08's soft board can sit on it.
``FakeSerial`` is the same bus behind a pyserial-shaped object (``read``, ``write``,
``reset_input_buffer``, ``in_waiting``, ``timeout``), for the bus module's ``FeetechBus``.
Instructions (Dynamixel 1.0 framing): PING, READ, WRITE, SYNC_READ, SYNC_WRITE. A servo answers
after its turnaround (``base_turnaround_us`` + 2 µs × ``Return_Delay``); a SYNC_READ is answered in
list order, each servo after the previous servo's reply has ended, so a servo that does not answer
ends the chain (the tail break ``FeetechBus.sync_read`` and the board's cycle rely on). Replies that
overlap on the line are AND-ed (open-drain contention: two servos with one id garble). A reply
byte that arrives while the host is sending is lost.

**The servo** (appendix protocol §9). Register file of the bus module's map; addresses 0–39 are
EEPROM, the rest RAM. An EEPROM write always changes the live register and persists across a
power cycle only when ``Lock`` (55) is 0 at the time — and then the status reply waits for the
commit (``eeprom_commit_ms``, FX-D1). A power cycle (``brown_out``) restores the EEPROM, sets
``Torque_Enable`` 0, ``Acceleration`` 0, ``Goal_Time``/``Goal_Speed`` 0, ``Lock`` 1, the goal to the
present position and copies ``Max_Torque_Limit`` into ``Torque_Limit``. ``Present_Position`` is the
physical angle minus ``Homing_Offset`` mod 4096 (Phase bit 4 set: not wrapped). The goal is clamped
into ``Min/Max_Position_Limit`` while register 42 reads back the raw value written (LeRobot #3585).
The position loop runs every 1 ms on the naive error ``target − present`` — not wrap-aware, so a
joint forced across the seam drives the long way round — with the research's planner (``vc``: the
``Goal_Speed``/``Acceleration`` trapezoid, 100 steps/s² per LSB, 0 = unlimited; ``none``: the register
shapes nothing) and its fitted inner loop (``INNER_LOOPS``; the heavy-joint variant on ids 2 and 3).
``Torque_Limit`` 0 means no output at all. ``Present_Load`` = gain × the driver geometry's
``limp_gravity_torques`` + an injected external torque, saturated at ``Torque_Limit``; ``Present_Current``
is ``CURRENT_PER_LOAD`` × |load| (ASSUMPTION). A goal write may energise a limp servo
(``goal_write_auto_torque``: off | out_of_window | always; LeRobot #3585's F3).

**Weight** (``hangs``, off unless asked for: without it a joint rests at its goal, as if nothing pulled at it). A position loop
without an integral holds a load only by standing beside its goal, in proportion to it. ``hangs`` is how many ticks that is for the
elbow in the Grundstellung; joints 2 to 4 hang by the same stiffness at every pose (ASSUMPTION: gears hold back a part of it,
which is not modelled; X2 measures the real arm).

**Protection** (``Unload_Condition``, factory 44 = bits 2, 3 and 5). From the vendor's memory table (its
wording; ASSUMPTION until B9 checks it on a servo): a set bit enables its protection — bit 5 overload,
bit 3 overcurrent, bit 2 overheat; ``Protection_Current`` (28, 6.5 mA per LSB) with ``Overcurrent
protection time`` (38, 10 ms per LSB, factory 200); ``Max_Temperature`` (13, °C); an output above
``Overload_Torque`` % of ``Max_Torque_Limit`` held for ``Protection_Time`` limits the output to
``Protective_Torque`` %; status bits 5, 3 and 2 name the three. ASSUMPTION, the table does not say it: a
current above ``Protection_Current`` held for its time, or a temperature above ``Max_Temperature``,
UNLOADS the servo — it switches its torque off by itself (``Torque_Enable`` reads 0) and keeps the cause
in its status (overheat also while it is hot) until it is energised again or power-cycled; energised while
still hot it unloads at once; when the overload and the overcurrent fall due at once the overload comes
first (its limited output ends the overcurrent). The overload holds until a torque-off or a power cycle.
``unload_protection=False`` keeps the overload alone (the simulator before review finding AL-9).

Every value the vendor does not document is marked ASSUMPTION where it is set; B9 (the register
dump), B1 (bus timing), B7 (F3), LEADER-LIMP and the motion gates X1/X2/X10 replace them.
"""

from __future__ import annotations

import bisect
import importlib.util
import math
import os
import sys
import time as _real_time
import types
from dataclasses import dataclass

_PROTOCOL = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "protocol"))
if _PROTOCOL not in sys.path:
    sys.path.insert(0, _PROTOCOL)

import reference_paths  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402

# ── the wire ────────────────────────────────────────────────────────────────
US_PER_BYTE = 10                 # 1 Mbaud, 8N1
BROADCAST_ID = 0xFE
PING, READ, WRITE, SYNC_READ, SYNC_WRITE = 0x01, 0x02, 0x03, 0x82, 0x83
# The servo's own processing time before a reply, on top of 2 µs × Return_Delay. ASSUMPTION: the
# value the B03 host harness uses; bench B1 measures it (D-B5: 20–100 µs).
DEFAULT_BASE_TURNAROUND_US = 20

# ── the register map ────────────────────────────────────────────────────────
EEPROM_END = 40                  # 0..39 EEPROM, 40.. RAM
REG_TORQUE_ENABLE = 40
REG_GOAL = 42
REG_LOCK = 55
REG_PRESENT = 56
READ_ONLY = frozenset(range(0, 5)) | frozenset(range(56, 71))
# (address, size, factory value) of every register the simulator gives a value (appendix protocol
# §9.1; one table for both models until B9 dumps each). Unlisted EEPROM registers read 0.
_FACTORY = (
    (5, 1, 1),        # ID: a servo ships as 1 (the builders give it the arm's id)
    (6, 1, 0),        # Baud_Rate: 0 = 1 Mbaud
    (7, 1, 250),      # Return_Delay: 2 µs per LSB, 500 µs
    (8, 1, 1),        # Response_Status_Level: acknowledge every instruction
    (9, 2, 0),        # Min_Position_Limit
    (11, 2, 4095),    # Max_Position_Limit
    (13, 1, 70),      # Max_Temperature
    (14, 1, 140),     # Max_Voltage (0.1 V) — ASSUMPTION (12 V servos)
    (15, 1, 40),      # Min_Voltage (0.1 V) — ASSUMPTION
    (16, 2, 1000),    # Max_Torque_Limit (never 0: a 0 would hide a missing leader write, C16)
    (18, 1, 0),       # Phase: bit 4 (multi-turn) clear; the other bits ASSUMPTION 0
    (19, 1, 44),      # Unload_Condition
    (20, 1, 47),      # LED_Alarm_Condition
    (21, 1, 32),      # P_Coefficient
    (22, 1, 32),      # D_Coefficient
    (23, 1, 0),       # I_Coefficient
    (26, 1, 1),       # CW_Dead_Zone — ASSUMPTION (the research's "factory 1"; B9 reads it)
    (27, 1, 1),       # CCW_Dead_Zone — ASSUMPTION (the same)
    (28, 2, 511),     # Protection_Current (vendor table; the tool's „~2 A (310)" is conflict F10)
    (30, 1, 1),       # Angular_Resolution
    (31, 2, 0),       # Homing_Offset
    (33, 1, 0),       # Operating_Mode: position
    # The overload trio as the vendor memory table words it (ASSUMPTION until B9: not checked on a
    # servo): the output after a trip and the trip threshold in % of Max_Torque_Limit, the time in 10 ms.
    (34, 1, 20),      # Protective_Torque
    (35, 1, 200),     # Protection_Time: 2 s (appendix §9.2)
    (36, 1, 80),      # Overload_Torque
    (38, 1, 200),     # Overcurrent protection time: 2 s (vendor table)
)
FACTORY_DEFAULTS = {addr: value for addr, _size, value in _FACTORY}
DEFAULT_FIRMWARE = (3, 10)       # ASSUMPTION (the B03 harness's value; B9 reads it)
# The V1's servo models by joint: STS3250 on the shoulder and the elbow (ids 2, 3), STS3215 elsewhere.
V1_MODELS = (spec.STS3215_MODEL_NUMBER, spec.STS3250_MODEL_NUMBER, spec.STS3250_MODEL_NUMBER,
             spec.STS3215_MODEL_NUMBER, spec.STS3215_MODEL_NUMBER, spec.STS3215_MODEL_NUMBER)

# ── the dynamics (appendix protocol §9.2; research RESEARCH.md §2.4, sim/servo.py) ─────────────
TICK_RAD = 2.0 * math.pi / 4096.0
SIM_TICK_US = 1000               # the servo's position loop runs every 1 ms
HANGS_EVERY_US = 20 * SIM_TICK_US           # how often the pull of the weight is worked out anew
ACC_STEPS_PER_LSB = 100.0        # Acceleration: 100 steps/s² per LSB, 0 = unlimited
PLANNERS = ("vc", "none")
# The inner loop th'' = wn²(r − th) + 2ζwn(κ r' − th'), |th'| ≤ vm, |th''| ≤ am, a dead zone db (ticks).
# "nominal" is what the research's comparison ran (the V1 at P 32); "so100" its SO-100 fit.
INNER_LOOPS = {
    "nominal": {"wn": 55.3, "zeta": 1.16, "kappa": 0.23, "vm_rad_s": 4.7, "am_rad_s2": 60.0, "db": 1.0},
    "so100": {"wn": 39.1, "zeta": 1.64, "kappa": 0.23, "vm_rad_s": 4.7, "am_rad_s2": 60.0, "db": 1.0},
}
# The heavy-joint variant (the critic's): ωn × 0.7, ζ / 0.7, motor acceleration 15 rad/s².
HEAVY_IDS = (2, 3)
HEAVY = {"wn_scale": 0.7, "zeta_scale": 1.0 / 0.7, "am_rad_s2": 15.0}
AUTO_TORQUE_MODES = ("off", "out_of_window", "always")
DEFAULT_AUTO_TORQUE = "out_of_window"   # until bench B7 measures F3
DEFAULT_EEPROM_COMMIT_MS = 40
# Present_Load per N·m of gravity torque, per-mille of full scale — ASSUMPTION (rated stall torque:
# STS3215 ≈ 2.94 N·m, STS3250 ≈ 4.9 N·m at 12 V); X2 replaces it.
LOAD_GAIN_PER_NM = {spec.STS3215_MODEL_NUMBER: 340.0, spec.STS3250_MODEL_NUMBER: 204.0}
CURRENT_PER_LOAD = 0.4           # Present_Current (6.5 mA) per per-mille of load — ASSUMPTION
OVERLOAD_BIT = 0x20             # Unload_Condition and status bit 5
CURRENT_BIT = 0x08              # bit 3
OVERHEAT_BIT = 0x04             # bit 2
VOLTAGE_BIT = 0x01


class SimDeadlock(RuntimeError):
    """A blocking read that could never return: nothing will ever arrive and there is no timeout."""


# ── clocks ──────────────────────────────────────────────────────────────────
class SimClock:
    """Deterministic simulated time in integer µs. Nothing advances it but the bus and the caller."""

    def __init__(self, start_us: int = 0):
        self.now_us = int(start_us)

    def monotonic(self) -> float:
        return self.now_us / 1e6

    def advance(self, dt_us: int) -> None:
        self.now_us += max(0, int(dt_us))

    def advance_to(self, t_us: int) -> None:
        if t_us > self.now_us:
            self.now_us = int(t_us)

    def time_module(self):
        """A stand-in for the ``time`` module on this clock: ``monotonic``/``perf_counter`` read it,
        ``sleep`` advances it; the calendar functions are the real ones."""
        clock = self
        mod = types.ModuleType("time")
        mod.monotonic = clock.monotonic
        mod.perf_counter = clock.monotonic

        def sleep(seconds):
            if seconds < 0:
                raise ValueError("sleep length must be non-negative")
            clock.advance(int(round(seconds * 1e6)))

        mod.sleep = sleep
        for name in ("time", "strftime", "gmtime", "localtime"):
            setattr(mod, name, getattr(_real_time, name))
        return mod


class RealClock:
    """The same interface on the wall clock: waiting for a time sleeps until it."""

    def __init__(self):
        self._t0 = _real_time.monotonic_ns()

    @property
    def now_us(self) -> int:
        return (_real_time.monotonic_ns() - self._t0) // 1000

    def monotonic(self) -> float:
        return _real_time.monotonic()

    def advance(self, dt_us: int) -> None:
        if dt_us > 0:
            _real_time.sleep(dt_us / 1e6)

    def advance_to(self, t_us: int) -> None:
        self.advance(t_us - self.now_us)

    def time_module(self):
        return _real_time


# ── packets ─────────────────────────────────────────────────────────────────
def checksum(body: bytes) -> int:
    return (~sum(body)) & 0xFF


def build_instruction(sid: int, instr: int, params: bytes = b"") -> bytes:
    body = bytes([sid, len(params) + 2, instr]) + bytes(params)
    return b"\xff\xff" + body + bytes([checksum(body)])


def build_status(sid: int, error: int, params: bytes = b"") -> bytes:
    return build_instruction(sid, error, params)


def sign_magnitude(value: int, sign_bit: int) -> int:
    magnitude = min(abs(int(value)), (1 << sign_bit) - 1)
    return ((1 << sign_bit) | magnitude) if value < 0 else magnitude


def from_sign_magnitude(raw: int, sign_bit: int) -> int:
    mask = 1 << sign_bit
    return -(raw & (mask - 1)) if raw & mask else raw


@dataclass(frozen=True)
class HostPacket:
    """One instruction packet the host put on the line; ``t_us`` = when its last byte left it."""
    t_us: int
    raw: bytes
    ok: bool                     # a valid checksum (a servo acts only on a valid packet)

    @property
    def id(self) -> int:
        return self.raw[2]

    @property
    def instr(self) -> int:
        return self.raw[4]

    @property
    def params(self) -> bytes:
        return self.raw[5:-1]

    def reads_register(self, addr: int) -> bool:
        """A READ or SYNC_READ whose data starts at ``addr``."""
        return self.instr in (READ, SYNC_READ) and len(self.params) >= 2 and self.params[0] == addr


@dataclass(frozen=True)
class WriteRecord:
    """One register write the host sent: a WRITE, or one servo's block of a SYNC_WRITE."""
    t_us: int
    instr: str                   # "WRITE" | "SYNC_WRITE"
    sid: int
    addr: int
    data: bytes


def write_records(pkt: HostPacket) -> list:
    """The register writes of one host packet (none for anything but a valid WRITE or SYNC_WRITE)."""
    p = pkt.params
    if not pkt.ok:
        return []
    if pkt.instr == WRITE and len(p) >= 2:
        return [WriteRecord(pkt.t_us, "WRITE", pkt.id, p[0], bytes(p[1:]))]
    if pkt.instr == SYNC_WRITE and len(p) >= 2:
        addr, dlen, out = p[0], p[1], []
        for k in range(2, len(p) - dlen, dlen + 1):
            out.append(WriteRecord(pkt.t_us, "SYNC_WRITE", p[k], addr, bytes(p[k + 1:k + 1 + dlen])))
        return out
    return []


class PacketStream:
    """Cuts a byte stream into instruction packets (the header hunt every servo does)."""

    def __init__(self):
        self._buf = bytearray()
        self._times = []

    def feed(self, data: bytes, t_start: int) -> list:
        out = []
        for k, byte in enumerate(data):
            self._buf.append(byte)
            self._times.append(t_start + (k + 1) * US_PER_BYTE)
            out += self._cut()
        return out

    def _drop(self, n):
        del self._buf[:n]
        del self._times[:n]

    def _cut(self) -> list:
        out = []
        while len(self._buf) >= 4:
            if self._buf[0] != 0xFF or self._buf[1] != 0xFF or self._buf[2] == 0xFF:
                self._drop(1)
                continue
            length = self._buf[3]
            if length < 2:
                self._drop(1)
                continue
            total = length + 4
            if len(self._buf) < total:
                break
            raw = bytes(self._buf[:total])
            t_end = self._times[total - 1]
            self._drop(total)
            out.append(HostPacket(t_end, raw, checksum(raw[2:-1]) == raw[-1]))
        return out


# ── fault rules ─────────────────────────────────────────────────────────────
class Rule:
    """A fault or a script on the bus; every hook is optional. ``SimBus.add_rule`` installs one."""

    def on_packet(self, sim, pkt) -> bool:
        """True: the packet is lost on the line (no servo hears it)."""
        return False

    def on_write(self, sim, servo, addr, data) -> bool:
        """True: the servo heard the write but does not apply it (a WRITE is still acknowledged)."""
        return False

    def on_applied(self, sim, servo, addr, data, pkt) -> None:
        """After ``servo`` applied ``data`` at ``addr``."""

    def on_reply(self, sim, servo, pkt):
        """None, ``"drop"`` (the servo sends nothing: a SYNC_READ chain ends) or ``"corrupt"``."""
        return None


class _Countdown(Rule):
    def __init__(self, count):
        self.left = count

    def _take(self) -> bool:
        if self.left is None:
            return True
        if self.left <= 0:
            return False
        self.left -= 1
        return True


class _DropReplies(_Countdown):
    def __init__(self, sid, count, addr, effect):
        super().__init__(count)
        self.sid, self.addr, self.effect = sid, addr, effect

    def on_reply(self, sim, servo, pkt):
        if servo.id != self.sid or (self.addr is not None and not pkt.reads_register(self.addr)):
            return None
        return self.effect if self._take() else None


class _DropInstructions(_Countdown):
    def __init__(self, count, instr, addr):
        super().__init__(count)
        self.instr, self.addr = instr, addr

    def on_packet(self, sim, pkt):
        if self.instr is not None and pkt.instr != self.instr:
            return False
        if self.addr is not None and (len(pkt.params) < 1 or pkt.params[0] != self.addr):
            return False
        return self._take()


class _IgnoreWrites(_Countdown):
    def __init__(self, sid, addr, count):
        super().__init__(count)
        self.sid, self.addr = sid, addr

    def on_write(self, sim, servo, addr, data):
        if servo.id != self.sid or not (addr <= self.addr < addr + len(data)):
            return False
        return self._take()


class _AfterWrite(Rule):
    def __init__(self, addr, value, action, once):
        self.addr, self.value, self.action, self.once = addr, value, action, once
        self._packets = set()
        self._done = False

    def on_applied(self, sim, servo, addr, data, pkt):
        if self._done or not (addr <= self.addr < addr + len(data)):
            return
        if self.value is not None and data[self.addr - addr] != self.value:
            return
        key = (pkt.t_us, pkt.raw)
        if key in self._packets:
            return
        self._packets.add(key)
        self._done = self.once
        self.action(sim)


# ── the servo ───────────────────────────────────────────────────────────────
def _put(reg: bytearray, addr: int, size: int, value: int) -> None:
    reg[addr] = value & 0xFF
    if size == 2:
        reg[addr + 1] = (value >> 8) & 0xFF


def _u16(reg, addr: int) -> int:
    return reg[addr] | (reg[addr + 1] << 8)


def _sign(x: float) -> int:
    return (x > 0) - (x < 0)


class SimServo:
    """One STS servo: its register file, its EEPROM, its physical angle and its position loop."""

    def __init__(self, sid: int, model: int, *, raw: float = 2048.0, firmware=DEFAULT_FIRMWARE):
        self.model = int(model)
        self.reg = bytearray(256)
        for addr, size, value in _FACTORY:
            _put(self.reg, addr, size, value)
        self.reg[0], self.reg[1] = firmware
        _put(self.reg, 3, 2, self.model)
        self.reg[5] = sid
        self.eeprom = bytearray(self.reg[:EEPROM_END])
        self.p = float(raw)            # the physical angle in raw encoder ticks (continuous, unbounded)
        self.w = 0.0                   # its velocity, ticks/s
        self.r = 0.0                   # the planner's reference (present frame)
        self.vr = 0.0
        self.hangs = False             # it is a servo of an arm that has weight
        self.creeps = 0.0              # … which creeps up to the edge of its dead band: this near it, it rests
        self.pull = 0.0                # how far beside its goal the loop rests under that, ticks
        self.settled = True            # … and that is what the pose asks for
        self.between = (-math.inf, math.inf)   # what stands in its way on either side, in raw ticks: an object in the claw, the table
        self.silent = False            # disconnected: hears and answers nothing
        self.busy_until = 0            # processing an earlier instruction (an EEPROM commit, a reply)
        self.external = 0.0            # injected external load, per-mille of full scale
        self.forced_bits = 0           # status bits forced by a test
        self.voltage_dv = 120
        self.temperature_c = 30
        self.over_since = None         # load above Overload_Torque since (µs)
        self.overloaded = False
        self.current_since = None      # current above Protection_Current since (µs)
        self.unloaded = 0              # the status bits of the protection that unloaded the servo
        self.pending_torque_at = None  # an F3 auto-torque, due at this tick
        self.load_gain = LOAD_GAIN_PER_NM.get(self.model, LOAD_GAIN_PER_NM[spec.STS3215_MODEL_NUMBER])
        self.planner = "vc"
        self.set_inner_loop(INNER_LOOPS["nominal"])
        self.power_on()

    # registers
    @property
    def id(self) -> int:
        return self.reg[5]

    def peek(self, addr: int, size: int = 1) -> int:
        """A register's raw value (no dynamics: see ``SimBus.read_register`` for a reading)."""
        return self.reg[addr] if size == 1 else _u16(self.reg, addr)

    def poke(self, addr: int, value: int, size: int = 1) -> None:
        """Set a register as if it had always been so (EEPROM: the stored value too). Test set-up."""
        _put(self.reg, addr, size, value)
        for a in range(addr, addr + size):
            if a < EEPROM_END:
                self.eeprom[a] = self.reg[a]
        if addr <= REG_TORQUE_ENABLE < addr + size:
            self._torque_changed()

    def poke_u16(self, addr: int, value: int) -> None:
        self.poke(addr, value, 2)

    def set_inner_loop(self, loop: dict, heavy: bool = False) -> None:
        wn, zeta, am = loop["wn"], loop["zeta"], loop["am_rad_s2"]
        if heavy:
            wn, zeta, am = wn * HEAVY["wn_scale"], zeta * HEAVY["zeta_scale"], HEAVY["am_rad_s2"]
        self.wn, self.zeta, self.kappa, self.db = wn, zeta, loop["kappa"], loop["db"]
        self.vm, self.am = loop["vm_rad_s"] / TICK_RAD, am / TICK_RAD

    def power_on(self) -> None:
        """A power cycle: EEPROM restored, RAM at its power-on values (appendix protocol §9.1)."""
        self.reg[:EEPROM_END] = self.eeprom
        for addr in range(EEPROM_END, 56):
            self.reg[addr] = 0
        self.reg[REG_LOCK] = 1
        _put(self.reg, REG_GOAL, 2, self.present_raw_register())
        _put(self.reg, 48, 2, _u16(self.reg, 16))       # Torque_Limit = Max_Torque_Limit
        self.w = 0.0
        self.vr = 0.0
        self.r = self.reading()
        self.busy_until = 0
        self.over_since = None
        self.overloaded = False
        self.current_since = None
        self.unloaded = 0
        self.pending_torque_at = None

    def unload(self, bit: int) -> None:
        """A protection switches the torque off by itself and keeps its status bit (see the module docstring)."""
        self.reg[REG_TORQUE_ENABLE] = 0
        self._torque_changed()
        self.unloaded |= bit

    def _torque_changed(self) -> None:
        self.r = self.reading()
        self.vr = 0.0
        self.w = 0.0
        self.settled = not self.hangs
        self.over_since = None
        self.overloaded = False
        self.current_since = None
        if self.reg[REG_TORQUE_ENABLE] == 1:
            self.unloaded = 0
        self.pending_torque_at = None

    # positions
    def offset(self) -> int:
        return from_sign_magnitude(_u16(self.reg, 31), 11)

    def multi_turn(self) -> bool:
        return bool(self.reg[18] & 0x10)

    def reading(self) -> float:
        """The present position, continuous, in the frame the loop and the host see."""
        x = self.p - self.offset()
        return x if self.multi_turn() else x % 4096.0

    def present(self) -> int:
        x = math.floor(self.reading() + 0.5)
        return max(-32767, min(32767, x)) if self.multi_turn() else x % 4096

    def present_raw_register(self) -> int:
        return sign_magnitude(self.present(), 15)

    def goal(self) -> int:
        return from_sign_magnitude(_u16(self.reg, REG_GOAL), 15)

    def window(self):
        return _u16(self.reg, 9), _u16(self.reg, 11)

    def target(self) -> int:
        lo, hi = self.window()
        g = self.goal()
        return max(lo, min(hi, g)) if lo <= hi else g

    def torque_limit(self) -> int:
        return _u16(self.reg, 48)

    def output(self) -> bool:
        """Does the position loop drive the motor? (Torque_Enable 1, a non-zero limit, position mode.)"""
        return self.reg[REG_TORQUE_ENABLE] == 1 and self.torque_limit() > 0 and self.reg[33] == 0

    def turnaround_us(self, base: int) -> int:
        return base + 2 * self.reg[7]

    def at_rest(self) -> bool:
        if self.pending_torque_at is not None:
            return False
        if not self.output():
            return True
        return (self.vr == 0.0 and self.w == 0.0 and self.r == self.target() and self.settled
                and abs(self.r + self.pull - self.reading()) <= self.db + self.creeps)

    # the position loop (research sim/servo.py, one servo, scalar)
    def step(self, dt: float = SIM_TICK_US / 1e6) -> bool:
        """One 1 ms tick. Returns whether anything moved."""
        if not self.output():
            self.w, self.vr = 0.0, 0.0
            self.r, self.pull = self.reading(), 0.0
            return False
        if self.at_rest():
            return False
        g = float(self.target())
        acc_reg = self.reg[41]
        speed = _u16(self.reg, 46)
        a_max = math.inf if acc_reg == 0 else ACC_STEPS_PER_LSB * acc_reg
        v_max = math.inf if speed == 0 else float(speed)
        r_prev = self.r
        if self.planner == "none" or a_max == math.inf:
            vmax = v_max if v_max != math.inf else self.vm
            step = max(-vmax * dt, min(vmax * dt, g - self.r))
            self.vr = step / dt
            self.r += step
        else:
            d = g - self.r
            vt = _sign(d) * min(v_max, math.sqrt(2.0 * a_max * abs(d)))
            self.vr += max(-a_max * dt, min(a_max * dt, vt - self.vr))
            r_new = self.r + self.vr * dt
            if _sign(g - r_new) != _sign(d) and abs(self.vr) <= a_max * dt * 2:
                self.r, self.vr = g, 0.0
            else:
                self.r = r_new
        rd = (self.r - r_prev) / dt
        e = self.r + self.pull - self.reading()          # naive: the wrapped reading, never the short way
        e = 0.0 if abs(e) <= self.db else e - _sign(e) * self.db
        acc = self.wn * self.wn * e + 2.0 * self.zeta * self.wn * (self.kappa * rd - self.w)
        acc = max(-self.am, min(self.am, acc))
        self.w = max(-self.vm, min(self.vm, self.w + acc * dt))
        self.p += self.w * dt
        if not self.between[0] <= self.p <= self.between[1]:
            self.p, self.w = min(max(self.p, self.between[0]), self.between[1]), 0.0
        if abs(e) <= self.creeps and rd == 0.0 and abs(self.w) < 1e-6:
            self.w = 0.0
        return True


# ── the bus ─────────────────────────────────────────────────────────────────
_GEOMETRY = None


def _geometry():
    """The driver's geometry module (read-only; standard library only)."""
    global _GEOMETRY
    if _GEOMETRY is None:
        path = reference_paths.abspath(reference_paths.DRIVER_GEOMETRY)
        loader_spec = importlib.util.spec_from_file_location("_devboard_ref_geometry", path)
        module = importlib.util.module_from_spec(loader_spec)
        loader_spec.loader.exec_module(module)
        _GEOMETRY = module
    return _GEOMETRY


def v1_gravity(joints_rad):
    """Gravity's torque on joints 2..4 of the V1 at ``joints_rad`` (N·m), the driver geometry's own."""
    return _geometry().limp_gravity_torques(joints_rad)


class SimBus:
    """The servo bus: the servos on it, the host's line, the reply bytes in flight, the logs."""

    def __init__(self, clock=None, *, planner: str = "vc", inner: str = "nominal", heavy: bool = False,
                 eeprom_commit_ms: float = DEFAULT_EEPROM_COMMIT_MS,
                 goal_write_auto_torque: str = DEFAULT_AUTO_TORQUE,
                 base_turnaround_us: int = DEFAULT_BASE_TURNAROUND_US,
                 gravity=None, hangs: float = 0.0, arm_ids=spec.SERVO_IDS, joint_signs=spec.JOINT_SIGNS,
                 unload_protection: bool = True):
        if planner not in PLANNERS:
            raise ValueError(f"planner {planner!r} is not one of {PLANNERS}")
        if goal_write_auto_torque not in AUTO_TORQUE_MODES:
            raise ValueError(f"goal_write_auto_torque {goal_write_auto_torque!r} is not one of {AUTO_TORQUE_MODES}")
        self.clock = clock if clock is not None else SimClock()
        self.planner, self.inner, self.heavy = planner, INNER_LOOPS[inner], heavy
        self.eeprom_commit_ms = eeprom_commit_ms
        self.goal_write_auto_torque = goal_write_auto_torque
        self.base_turnaround_us = base_turnaround_us
        self.unload_protection = unload_protection   # overcurrent and overheat unload (ASSUMPTION switch)
        self.gravity = gravity
        self._gives = hangs / abs(gravity(spec.HOME_JOINTS_RAD)[1]) if hangs else 0.0       # ticks for each N·m
        self.arm_ids = tuple(arm_ids)
        self.joint_signs = tuple(joint_signs)
        self.connected = True          # False = SW1 in its other position: the bus hears nothing
        self.servos = []
        self.rules = []
        self.packets = []              # every HostPacket, in order
        self.write_log = []            # every WriteRecord, in order
        self._rx = []                  # reply bytes in flight: (arrival µs, byte), by arrival
        self._stream = PacketStream()
        self._line_free = 0
        self._t_phys = (self.clock.now_us // SIM_TICK_US) * SIM_TICK_US
        self._gravity_cache = (None, None)

    # set-up
    def add_servo(self, servo: SimServo) -> SimServo:
        self._integrate(self.clock.now_us)
        servo.planner = self.planner
        servo.hangs = servo.hangs or self._gives > 0.0
        servo.settled = not servo.hangs
        servo.creeps = 0.001 if servo.hangs else 0.0
        servo.set_inner_loop(self.inner, heavy=self.heavy and servo.id in HEAVY_IDS)
        self.servos.append(servo)
        return servo

    def servo(self, sid: int) -> SimServo:
        for s in self.servos:
            if s.id == sid:
                return s
        raise KeyError(f"no servo with id {sid} on the bus")

    def add_rule(self, rule: Rule) -> Rule:
        self.rules.append(rule)
        return rule

    def serial(self, timeout: float = 0.02, port: str = "sim", baudrate: int = 1_000_000):
        return FakeSerial(self, timeout=timeout, port=port, baudrate=baudrate)

    def serial_factory(self):
        """A ``serial_factory`` for ``FeetechBus(port, baudrate, timeout_s, serial_factory=…)``."""
        return lambda port, baudrate, timeout_s: self.serial(timeout=timeout_s, port=port, baudrate=baudrate)

    # faults
    def set_silent(self, sid: int, silent: bool = True) -> None:
        """A servo whose cable is cut: it hears and answers nothing (its state stays)."""
        self._integrate(self.clock.now_us)
        self.servo(sid).silent = silent

    def brown_out(self, ids=None) -> None:
        """A power cycle of the listed servos (all by default): RAM reset, EEPROM restored."""
        self._integrate(self.clock.now_us)
        for s in self.servos:
            if ids is None or s.id in ids:
                s.power_on()

    def drop_replies(self, sid: int, count=1, addr=None) -> Rule:
        """The servo's next ``count`` replies (to reads at ``addr``, when given) are never sent."""
        return self.add_rule(_DropReplies(sid, count, addr, "drop"))

    def corrupt_replies(self, sid: int, count=1, addr=None) -> Rule:
        """The servo's next ``count`` replies carry a wrong checksum."""
        return self.add_rule(_DropReplies(sid, count, addr, "corrupt"))

    def drop_instructions(self, count=1, instr=None, addr=None) -> Rule:
        """The next ``count`` matching host packets are lost on the line."""
        return self.add_rule(_DropInstructions(count, instr, addr))

    def ignore_writes(self, sid: int, addr: int, count=1) -> Rule:
        """The servo does not apply its next ``count`` writes that reach ``addr``."""
        return self.add_rule(_IgnoreWrites(sid, addr, count))

    def on_write(self, addr: int, value, action, once: bool = True) -> Rule:
        """Run ``action(sim)`` when a servo has applied a write putting ``value`` (None: any) at ``addr``."""
        return self.add_rule(_AfterWrite(addr, value, action, once))

    def force_present(self, sid: int, tick: int) -> None:
        """Move the joint the SHORT way until it reads ``tick`` (crossing the seam if that is shorter)."""
        self._integrate(self.clock.now_us)
        s = self.servo(sid)
        d = ((int(tick) - s.present() + 2048) % 4096) - 2048
        s.p = math.floor(s.p + 0.5) + d
        s.w = 0.0

    def block(self, joint: int, lowest: float = -math.inf, highest: float = math.inf) -> None:
        """Something stands in the way of that joint of the arm (0 to 5): it gets no lower than ``lowest`` and no higher than
        ``highest`` (radians), whatever its goal is."""
        self._integrate(self.clock.now_us)
        servo, sign = self.servo(self.arm_ids[joint]), self.joint_signs[joint]
        servo.between = tuple(sorted(spec.CENTER_TICK + sign * rad / spec.RAD_PER_TICK + servo.offset() for rad in (lowest, highest)))
        servo.p = min(max(servo.p, servo.between[0]), servo.between[1])

    def place(self, sid: int, tick: int) -> None:
        """The joint standing at ``tick`` as if it had always been there (B08): moved there the short
        way and, when energised, holding there (its goal register and its planner at ``tick``)."""
        self.force_present(sid, tick)
        s = self.servo(sid)
        if s.reg[REG_TORQUE_ENABLE]:
            _put(s.reg, REG_GOAL, 2, s.present())
            s._torque_changed()

    def move_by(self, sid: int, ticks: float) -> None:
        """Turn the joint by hand by ``ticks``."""
        self._integrate(self.clock.now_us)
        s = self.servo(sid)
        s.p += ticks
        s.w = 0.0

    def set_external_load(self, sid: int, permille: float) -> None:
        self._integrate(self.clock.now_us)
        self.servo(sid).external = float(permille)
        self._refresh_protection(self.clock.now_us)

    def set_temperature(self, sid: int, celsius: int) -> None:
        self._integrate(self.clock.now_us)
        self.servo(sid).temperature_c = int(celsius)
        self._refresh_protection(self.clock.now_us)

    def force_status_bits(self, sid: int, bits: int) -> None:
        self.servo(sid).forced_bits = bits & 0xFF

    # readings (what the servo would report now)
    def present(self, sid: int) -> int:
        self._integrate(self.clock.now_us)
        return self.servo(sid).present()

    def torque(self, sid: int) -> int:
        self._integrate(self.clock.now_us)
        s = self.servo(sid)
        self._protect(s, self.clock.now_us)
        return s.reg[REG_TORQUE_ENABLE]

    def load(self, sid: int) -> int:
        self._integrate(self.clock.now_us)
        s = self.servo(sid)
        self._protect(s, self.clock.now_us)
        return self._load(s)

    def read_register(self, sid: int, addr: int, size: int = 1) -> int:
        self._integrate(self.clock.now_us)
        img = self._image(self.servo(sid), self.clock.now_us)
        return img[addr] if size == 1 else _u16(img, addr)

    # the line (the HAL's shape)
    def send(self, data: bytes, drop_stale: bool = True) -> int:
        """Put host bytes on the line; returns (and advances the clock to) when the last bit left it.
        ``drop_stale``: discard the reply bytes already waiting (the board HAL does, pyserial does not)."""
        data = bytes(data)
        t0 = max(self.clock.now_us, self._line_free)
        if drop_stale:
            self._rx = [e for e in self._rx if e[0] > t0]
        t_end = t0 + len(data) * US_PER_BYTE
        self._rx = [e for e in self._rx if not (t0 < e[0] <= t_end)]   # lost under our own bytes
        self._line_free = t_end
        self.clock.advance_to(t_end)
        for pkt in self._stream.feed(data, t0):
            self._host_packet(pkt)
        return t_end

    def recv(self, n: int, deadline_us):
        """Up to ``n`` reply bytes, returning as soon as ``n`` arrived or at ``deadline_us`` (None:
        never — a read that could not complete raises ``SimDeadlock``). Returns ``(bytes, first_us)``,
        ``first_us`` the time the first of them was received (None when none was)."""
        out = bytearray()
        first = None
        while len(out) < n and self._rx and (deadline_us is None or self._rx[0][0] <= deadline_us):
            t, byte = self._rx.pop(0)
            self.clock.advance_to(t)
            if first is None:
                first = max(t, self.clock.now_us)
            out.append(byte)
        if len(out) < n:
            if deadline_us is None:
                raise SimDeadlock(f"a read of {n} bytes without a timeout: only {len(out)} will ever arrive")
            self.clock.advance_to(deadline_us)
        return bytes(out), first

    def take_replies(self) -> bytes:
        """Every reply byte in flight, now: for a host that keeps its own time (the firmware under QEMU)."""
        out = bytes(byte for _t, byte in self._rx)
        self._rx = []
        return out

    def in_waiting(self) -> int:
        now = self.clock.now_us
        return sum(1 for t, _b in self._rx if t <= now)

    def drop_arrived(self) -> None:
        now = self.clock.now_us
        self._rx = [e for e in self._rx if e[0] > now]

    # the servos' side
    def _listening(self, sid: int) -> list:
        if not self.connected:
            return []
        return [s for s in self.servos
                if not s.silent and s.reg[6] == 0 and (sid == BROADCAST_ID or s.id == sid)]

    def _host_packet(self, pkt: HostPacket) -> None:
        self.packets.append(pkt)
        self.write_log += write_records(pkt)
        if not pkt.ok:
            return
        t = pkt.t_us
        self._integrate(t)
        if any(rule.on_packet(self, pkt) for rule in self.rules):
            return
        p = pkt.params
        if pkt.instr == PING:
            for s in self._listening(pkt.id):
                self._reply(s, pkt, b"", t, t)
        elif pkt.instr == READ and len(p) >= 2:
            for s in self._listening(pkt.id):
                if pkt.id != BROADCAST_ID:
                    self._reply(s, pkt, self._image(s, t)[p[0]:p[0] + p[1]].ljust(p[1], b"\0"), t, t)
        elif pkt.instr == WRITE and len(p) >= 2:
            for s in self._listening(pkt.id):
                # The level and the id when it arrived decide the acknowledgement (ASSUMPTION: a
                # write that changes either is answered — or not — as the servo was).
                acks, rid = s.reg[8] >= 1 and pkt.id != BROADCAST_ID, s.id
                proc = max(t, s.busy_until)
                if self._apply(s, p[0], bytes(p[1:]), t, pkt):
                    s.busy_until = proc + int(self.eeprom_commit_ms * 1000)
                if acks:
                    self._reply(s, pkt, b"", t, max(proc, s.busy_until), reply_id=rid)
        elif pkt.instr == SYNC_READ and len(p) >= 2:
            addr, n = p[0], p[1]
            prev_end = t
            for sid in p[2:]:
                ends = []
                for s in self._listening(sid):
                    end = self._reply(s, pkt, self._image(s, t)[addr:addr + n].ljust(n, b"\0"), t, prev_end)
                    if end is not None:
                        ends.append(end)
                if not ends:
                    break                      # nobody answered: the next servo waits for ever
                prev_end = max(ends)
        elif pkt.instr == SYNC_WRITE:
            for rec in write_records(pkt):
                for s in self._listening(rec.sid):
                    if self._apply(s, rec.addr, rec.data, t, pkt):
                        s.busy_until = max(t, s.busy_until) + int(self.eeprom_commit_ms * 1000)

    def _reply(self, s: SimServo, pkt: HostPacket, params: bytes, t: int, after: int, reply_id=None):
        """Schedule ``s``'s status reply, its turnaround counted from ``after``; returns its end (µs)
        or None when a rule suppressed it."""
        effect = None
        for rule in self.rules:
            effect = rule.on_reply(self, s, pkt) or effect
        if effect == "drop":
            return None
        raw = bytearray(build_status(s.id if reply_id is None else reply_id, self._status(s, t), params))
        if effect == "corrupt":
            raw[-1] ^= 0x5A
        start = max(after, s.busy_until) + s.turnaround_us(self.base_turnaround_us)
        self._schedule(start, bytes(raw))
        end = start + len(raw) * US_PER_BYTE
        s.busy_until = end
        return end

    def _schedule(self, start: int, data: bytes) -> None:
        times = [e[0] for e in self._rx]
        for k, byte in enumerate(data):
            t = start + (k + 1) * US_PER_BYTE
            i = bisect.bisect_left(times, t - US_PER_BYTE + 1)
            if i < len(times) and abs(times[i] - t) < US_PER_BYTE:
                self._rx[i] = (times[i], self._rx[i][1] & byte)     # two drivers on one line
                continue
            j = bisect.bisect_right(times, t)
            times.insert(j, t)
            self._rx.insert(j, (t, byte))

    def _apply(self, s: SimServo, addr: int, data: bytes, t: int, pkt: HostPacket) -> bool:
        """Apply one write to one servo; returns whether it started an EEPROM commit."""
        if any(rule.on_write(self, s, addr, data) for rule in self.rules):
            return False
        unlocked = s.reg[REG_LOCK] == 0
        committed = False
        for k, byte in enumerate(data):
            reg = addr + k
            if reg >= 256:
                break
            if reg in READ_ONLY:
                continue
            if reg == REG_TORQUE_ENABLE:
                self._torque_write(s, byte, t)
                continue
            s.reg[reg] = byte
            if reg < EEPROM_END and unlocked:
                s.eeprom[reg] = byte
                committed = True
        goal_written = addr <= REG_GOAL + 1 and REG_GOAL < addr + len(data)
        if goal_written and s.reg[REG_TORQUE_ENABLE] == 0 and s.pending_torque_at is None:
            lo, hi = s.window()
            outside = not (lo <= s.goal() <= hi)
            if self.goal_write_auto_torque == "always" or (
                    self.goal_write_auto_torque == "out_of_window" and outside):
                s.pending_torque_at = (t // SIM_TICK_US + 1) * SIM_TICK_US
        for rule in self.rules:
            rule.on_applied(self, s, addr, data, pkt)
        self._refresh_protection(t)
        return committed

    def _torque_write(self, s: SimServo, value: int, t: int) -> None:
        if value == 128:
            # Re-datum: the joint reads 2048 where it stands (vendor: „写128：任意当前位置较正为2048").
            off = math.floor(s.p + 0.5) - 2048
            off = ((off + 2048) % 4096) - 2048
            enc = sign_magnitude(max(-2047, min(2047, off)), 11)
            _put(s.reg, 31, 2, enc)
            if s.reg[REG_LOCK] == 0:
                s.eeprom[31], s.eeprom[32] = s.reg[31], s.reg[32]
            return
        was_on = s.reg[REG_TORQUE_ENABLE] == 1
        s.reg[REG_TORQUE_ENABLE] = value    # 2..127, 129..255: undocumented — no output (ASSUMPTION)
        if was_on != (value == 1):
            s._torque_changed()
        s.pending_torque_at = None

    def _status(self, s: SimServo, t: int) -> int:
        bits = s.forced_bits | s.unloaded
        if self._overload_bit(s, t):
            bits |= OVERLOAD_BIT
        if not (s.reg[15] <= s.voltage_dv <= s.reg[14]):
            bits |= VOLTAGE_BIT
        if s.temperature_c > s.reg[13]:
            bits |= OVERHEAT_BIT
        return bits

    def _image(self, s: SimServo, t: int) -> bytes:
        """The servo's register file as a READ at ``t`` sees it."""
        self._protect(s, t)
        img = bytearray(s.reg)
        _put(img, REG_PRESENT, 2, s.present_raw_register())
        _put(img, 58, 2, sign_magnitude(math.floor(s.w + 0.5), 15))
        load = self._load(s, t)
        _put(img, 60, 2, sign_magnitude(load, 10))
        img[62] = s.voltage_dv & 0xFF
        img[63] = s.temperature_c & 0xFF
        img[64] = 0
        img[65] = self._status(s, t)
        img[66] = 0 if s.at_rest() else 1
        _put(img, 69, 2, sign_magnitude(_current(load), 15))
        return bytes(img)

    # loads
    def _gravity_torque(self, s: SimServo) -> float:
        if self.gravity is None or s.id not in self.arm_ids[1:4]:
            return 0.0
        try:
            arm = [self.servo(sid) for sid in self.arm_ids[:5]]
        except KeyError:
            return 0.0
        key = tuple(a.present() for a in arm)
        if self._gravity_cache[0] != key:
            joints = [(tick - 2048) * TICK_RAD * sign for tick, sign in zip(key, self.joint_signs)]
            self._gravity_cache = (key, self.gravity(joints))
        torques = self._gravity_cache[1]
        if torques is None:
            return 0.0
        index = self.arm_ids.index(s.id)
        return torques[index - 1] * self.joint_signs[index]

    def _hang(self) -> None:
        """What the weight does to each joint that holds: it comes on within a tenth of a second, as an arm sinks and does not jump."""
        for s in self.servos:
            if s.output():
                missing = self._gives * self._gravity_torque(s) - s.pull
                s.settled = abs(missing) < 0.05
                if not s.settled:
                    s.pull += 0.2 * missing

    def _load(self, s: SimServo, t: int = None) -> int:
        """The output the servo gives (per-mille of full scale): the demand saturated at
        ``Torque_Limit``, and after an overload trip at ``Protective_Torque`` % of ``Max_Torque_Limit``."""
        if not s.output():
            return 0
        raw = s.load_gain * self._gravity_torque(s) + s.external
        cap = min(s.torque_limit(), 1000)
        if self._overload_bit(s, self.clock.now_us if t is None else t):
            cap = min(cap, s.reg[34] * s.peek(16, 2) // 100)
        return int(math.floor(max(-cap, min(cap, raw)) + 0.5))

    def _overload_bit(self, s: SimServo, t: int) -> bool:
        if not s.overloaded and s.over_since is not None and t - s.over_since >= s.reg[35] * 10_000:
            s.overloaded = True
        return s.overloaded

    def _refresh_protection(self, t: int) -> None:
        for s in self.servos:
            self._protect(s, t)

    def _protect(self, s: SimServo, t: int) -> None:
        """The servo's protection at ``t`` (see the module docstring): called whenever its load, its
        temperature or its torque may have changed, and before it is read — a servo at rest changes nothing
        between, so a trip found late is the trip at its time."""
        if self.unload_protection and s.current_since is not None:
            current_due = s.current_since + s.reg[38] * 10_000
            overload_due = None if s.overloaded or s.over_since is None else s.over_since + s.reg[35] * 10_000
            if current_due <= t and (overload_due is None or current_due < overload_due):
                s.unload(CURRENT_BIT)
                return
        if not s.overloaded:
            over = (bool(s.reg[19] & OVERLOAD_BIT) and s.output()
                    and abs(self._load(s, t)) > s.reg[36] * s.peek(16, 2) / 100)
            if over and s.over_since is None:
                s.over_since = t
            elif not over and s.over_since is not None:
                self._overload_bit(s, t)
                s.over_since = None
        if not self.unload_protection or not s.output():
            return
        if s.reg[19] & OVERHEAT_BIT and s.temperature_c > s.reg[13]:
            s.unload(OVERHEAT_BIT)
        elif not (s.reg[19] & CURRENT_BIT and _current(self._load(s, t)) > _u16(s.reg, 28)):
            s.current_since = None
        elif s.current_since is None:
            s.current_since = t

    # time
    def _integrate(self, t_us: int) -> None:
        """Run every servo's 1 ms loop up to ``t_us`` (skipping ahead while the whole bus rests)."""
        while True:
            nxt = self._t_phys + SIM_TICK_US
            if nxt > t_us:
                return
            if all(s.at_rest() for s in self.servos):
                self._t_phys = max(nxt, (t_us // SIM_TICK_US) * SIM_TICK_US)
                return
            moved = False
            if self._gives and nxt % HANGS_EVERY_US == 0:
                self._hang()
            for s in self.servos:
                if s.pending_torque_at is not None and s.pending_torque_at <= nxt:
                    s.reg[REG_TORQUE_ENABLE] = 1
                    s._torque_changed()
                    moved = True
                moved = s.step() or moved
            self._t_phys = nxt
            if moved:
                self._refresh_protection(nxt)


def _current(load: int) -> int:
    """``Present_Current`` (6.5 mA) of an output (per-mille of full scale)."""
    return math.floor(abs(load) * CURRENT_PER_LOAD + 0.5)


class FakeSerial:
    """The bus behind a pyserial-shaped port. ``write`` returns once the bytes have left the line (a
    real USB adapter returns earlier and adds about 1 ms each way, which is not modelled); ``read``
    blocks on the simulated clock like pyserial: until ``size`` bytes or ``timeout`` (None: for ever)."""

    _SPIN_LIMIT = 100_000

    def __init__(self, bus: SimBus, timeout=0.02, port: str = "sim", baudrate: int = 1_000_000):
        self.bus = bus
        self.timeout = timeout
        self.port = port
        self.baudrate = baudrate
        self.is_open = True
        self._spins = 0

    @property
    def in_waiting(self) -> int:
        return self.bus.in_waiting()

    def write(self, data) -> int:
        data = bytes(data)
        self.bus.send(data, drop_stale=False)
        return len(data)

    def read(self, size: int = 1) -> bytes:
        if size <= 0:
            return b""
        clock = self.bus.clock
        before = clock.now_us
        deadline = None if self.timeout is None else clock.now_us + int(round(self.timeout * 1e6))
        got, _first = self.bus.recv(size, deadline)
        if not got and clock.now_us == before:
            self._spins += 1
            if self._spins > self._SPIN_LIMIT:
                raise SimDeadlock("a non-blocking read spun without the simulated clock moving")
        else:
            self._spins = 0
        return got

    def reset_input_buffer(self) -> None:
        self.bus.drop_arrived()

    def close(self) -> None:
        self.is_open = False


class LateSerial(FakeSerial):
    """The bus behind a PC that hands answers over late. ``late(n)`` is how many seconds question ``n`` (counted from 0) waits
    for its answer longer than the servo took, or None: that answer is lost. The line keeps its order, so an answer behind a
    late one is late too; what has not been handed over yet survives ``reset_input_buffer``, as it does in a driver."""

    def __init__(self, bus: SimBus, late, timeout=0.01):
        super().__init__(bus, timeout=timeout)
        self.late, self.asked = late, []
        self._coming = []                       # (due µs, bytes)

    def _collect(self) -> None:
        wait, self.timeout = self.timeout, 0.0005
        got, self.timeout = super().read(4096), wait
        late = self.late(len(self.asked) - 1) if self.asked else 0.0
        if got and late is not None:
            due = self.bus.clock.now_us + int(round(late * 1e6))
            self._coming.append((max([due] + [d for d, _ in self._coming]), got))

    @property
    def in_waiting(self) -> int:
        self._collect()
        return sum(len(data) for due, data in self._coming if due <= self.bus.clock.now_us)

    def write(self, data) -> int:
        self._collect()
        self.asked.append(bytes(data))
        return super().write(data)

    def read(self, size: int = 1) -> bytes:
        deadline = self.bus.clock.now_us + int(round(self.timeout * 1e6))
        while True:
            self._collect()
            now = self.bus.clock.now_us
            got = b"".join(data for due, data in self._coming if due <= now)
            self._coming = [(due, data) for due, data in self._coming if due > now]
            if got or now >= deadline:
                return got

    def reset_input_buffer(self) -> None:
        self._collect()
        self._coming = [(due, data) for due, data in self._coming if due > self.bus.clock.now_us]


# ── builders ────────────────────────────────────────────────────────────────
def factory_servo(sid: int, model: int = None, *, raw: float = 2048.0, firmware=DEFAULT_FIRMWARE) -> SimServo:
    """A servo as it ships (appendix protocol §9.1), its id already set to ``sid``."""
    return SimServo(sid, V1_MODELS[0] if model is None else model, raw=raw, firmware=firmware)


def provisioned_servo(sid: int, index: int, *, present: int, model: int = None, leader: bool = False,
                      firmware=DEFAULT_FIRMWARE) -> SimServo:
    """A servo as the provisioning tool leaves it for joint ``index`` (Homing_Offset 0, reading
    ``present``): the designed window, the safety EEPROM, Return_Delay 0, Lock 1 (RAM)."""
    s = SimServo(sid, V1_MODELS[index] if model is None else model, raw=float(present), firmware=firmware)
    lo, hi = (spec.LEADER_WINDOWS if leader else spec.WINDOWS)[index]
    max_torque = spec.LEADER_MAX_TORQUE if leader else spec.MAX_TORQUE_EXPECTED[index]
    for addr, size, value in ((7, 1, spec.RETURN_DELAY), (8, 1, spec.RESPONSE_STATUS_LEVEL), (9, 2, lo),
                              (11, 2, hi), (16, 2, max_torque), (18, 1, 0), (28, 2, spec.PROTECTION_CURRENT),
                              (30, 1, spec.ANGULAR_RESOLUTION_SINGLE_TURN), (31, 2, 0), (33, 1, 0),
                              (36, 1, spec.OVERLOAD_TORQUE)):
        s.poke(addr, value, size)
    s.power_on()
    return s


def _hold(s: SimServo) -> None:
    """Energise a servo holding where it stands, as the driver's write loop leaves it."""
    tick = s.present()
    s.reg[41] = spec.WRITE_ACCELERATION
    _put(s.reg, REG_GOAL, 2, tick)
    _put(s.reg, 44, 2, 0)
    _put(s.reg, 46, 2, spec.GOAL_SPEED_CAP_STEPS)
    s.reg[REG_TORQUE_ENABLE] = 1
    s._torque_changed()


def v1_arm(*, state: str = "provisioned", present=None, raw=None, torque: bool = False, clock=None,
           gravity: bool = True, firmware=DEFAULT_FIRMWARE, **bus_kw) -> SimBus:
    """The V1 follower (ids 1–6) on a bus of its own.

    ``state`` "factory": every servo as it ships, at the raw ticks ``raw`` (default 2048 each);
    "provisioned": as the tool leaves it, reading ``present`` (default the centre, 2048).
    ``torque``: energised and holding (the driver's goal block written)."""
    bus = SimBus(clock, gravity=v1_gravity if gravity else None, **bus_kw)
    for index, sid in enumerate(spec.SERVO_IDS):
        if state == "factory":
            s = factory_servo(sid, V1_MODELS[index], raw=2048.0 if raw is None else raw[index], firmware=firmware)
        elif state == "provisioned":
            s = provisioned_servo(sid, index, present=2048 if present is None else present[index], firmware=firmware)
        else:
            raise ValueError(f"state {state!r}: 'factory' or 'provisioned'")
        if torque:
            _hold(s)
        bus.add_servo(s)
    return bus


def leader_arm(*, state: str = "factory", raw=None, present=None, clock=None, firmware=DEFAULT_FIRMWARE,
               **bus_kw) -> SimBus:
    """The O4 leader (ids 11–16, C001 = model 777 on every joint) on a bus of its own on its 6 V supply; no
    gravity load (it is never torqued)."""
    bus = SimBus(clock, arm_ids=spec.LEADER_SERVO_IDS, **bus_kw)
    model = spec.LEADER_ACCEPTED_MODELS[0]
    for index, sid in enumerate(spec.LEADER_SERVO_IDS):
        if state == "factory":
            s = factory_servo(sid, model, raw=2048.0 if raw is None else raw[index], firmware=firmware)
        elif state == "provisioned":
            s = provisioned_servo(sid, index, present=2048 if present is None else present[index], model=model,
                                  leader=True, firmware=firmware)
        else:
            raise ValueError(f"state {state!r}: 'factory' or 'provisioned'")
        s.voltage_dv = 60
        bus.add_servo(s)
    return bus


def extra_device(sid: int, model: int = None, raw: float = 2048.0) -> SimServo:
    """A device that should not be on the bus (a 7th servo, a leader servo on the follower bus)."""
    return factory_servo(sid, model, raw=raw)
