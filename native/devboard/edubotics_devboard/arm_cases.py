# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The 12 enumerated arms of the torque choke point, shared by B02 and B08 (spec B, B06; FX-G2, FX-B6).

Each case is data: the six present ticks (servo ids 1–6), whether the arm is already energised
(and so the driver's belief), the driver's read-fail latch, and a script of what happens around the
``Torque_Enable = 1`` write — position reads that get no reply before it, the first ``n`` position
reads after it that get none, and readings that jump at it. ``expect`` is today's driver's verdict
(``set_torque(True)``) on it, checked by ``test_native_feetech_sim.py``.

Two ways to run a case, held equal by the same test (the driver's packets and verdict):

- ``ArmCase.reply_serial()`` — a pyserial-shaped port that answers from the script alone (no
  simulation): the fake-serial reply builder B02's bench comparison uses;
- ``ArmCase.load()`` — a ``feetech_sim.SimBus`` with the case's arm and a rule playing the script,
  for B08's kernel.

A "position read" is a READ or SYNC_READ of register 56. A servo that does not answer ends a
SYNC_READ (the next servo waits for its reply), in both.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import feetech_sim as fs

# The V1's HOME (0, 0.64, 0.64, 0, 0) with the claw open (0.90), as the driver's rad_to_tick puts it.
HOME_TICKS = (2048, 2465, 2465, 2048, 2048, 2635)
SERVO_IDS = (1, 2, 3, 4, 5, 6)
POSITION_REGISTER = 56


def _with(ticks, changes: dict) -> tuple:
    """``ticks`` with servo id → tick ``changes``."""
    return tuple(changes.get(sid, tick) for sid, tick in zip(SERVO_IDS, ticks))


@dataclass(frozen=True)
class ArmCase:
    number: int
    name: str
    summary: str
    present: tuple                         # the reading of servos 1–6 before the energise
    expect: str                            # the driver's verdict: "ok", "edge", "read" or "wrongway"
    torque_on: bool = False                # energised and holding (the driver believes it too)
    bus_fault: bool = False                # the driver's read-fail latch is up
    silent_before_enable: tuple = ()       # servo ids that do not answer a position read before it
    silent_after_enable: tuple = ()        # (servo id, n): no answer to the first n position reads after it
    present_after_enable: tuple = ()       # (servo id, tick): the joint reads tick from the write on
    read_stage: str = None                 # for "read": "seed" (before the enable) or "post" (after it)

    def driver_belief(self) -> dict:
        """The driver node's flags for this case (``DriverHarness.node(bus, **case.driver_belief())``)."""
        return {"torque_on": self.torque_on, "bus_fault": self.bus_fault}

    def load(self, clock=None, **bus_kw) -> "fs.SimBus":
        """The case on a simulated bus: a provisioned V1 at ``present`` playing the script."""
        bus = fs.v1_arm(state="provisioned", present=self.present, torque=self.torque_on, clock=clock, **bus_kw)
        bus.add_rule(_CaseScript(self))
        return bus

    def reply_serial(self, clock=None) -> "ScriptedArmSerial":
        """The case as a pyserial-shaped port answering from the script alone."""
        return ScriptedArmSerial(self, clock if clock is not None else fs.SimClock())


class _Script:
    """The case's script state: before/after the enable, and the post-enable silences left."""

    def __init__(self, case: ArmCase):
        self.case = case
        self.enabled = False
        self.silent_left = dict(case.silent_after_enable)

    def silent(self, sid: int) -> bool:
        """Does ``sid`` stay silent on this position read? (Counts a post-enable silence.)"""
        if not self.enabled:
            return sid in self.case.silent_before_enable
        if self.silent_left.get(sid, 0) > 0:
            self.silent_left[sid] -= 1
            return True
        return False


class _CaseScript(fs.Rule):
    def __init__(self, case: ArmCase):
        self.script = _Script(case)

    def on_applied(self, sim, servo, addr, data, pkt):
        if self.script.enabled or not (addr <= fs.REG_TORQUE_ENABLE < addr + len(data)):
            return
        if data[fs.REG_TORQUE_ENABLE - addr] != 1:
            return
        self.script.enabled = True
        for sid, tick in self.script.case.present_after_enable:
            sim.force_present(sid, tick)

    def on_reply(self, sim, servo, pkt):
        if pkt.reads_register(POSITION_REGISTER) and self.script.silent(servo.id):
            return "drop"
        return None


class ScriptedArmSerial:
    """A pyserial-shaped port answering a case from its script: every reply is there at once, a
    silent servo ends a SYNC_READ, and a read that gets nothing waits its ``timeout`` on ``clock``.
    It knows the case's positions and its own Torque_Enable bookkeeping; every other register reads 0."""

    def __init__(self, case: ArmCase, clock, timeout: float = 0.02):
        self.case = case
        self.clock = clock
        self.timeout = timeout
        self.port, self.baudrate, self.is_open = "script", 1_000_000, True
        self.packets = []
        self.write_log = []
        self._script = _Script(case)
        self._ticks = dict(zip(SERVO_IDS, case.present))
        self._torque = {sid: int(case.torque_on) for sid in SERVO_IDS}
        self._stream = fs.PacketStream()
        self._rx = bytearray()

    def serial_factory(self):
        def factory(port, baudrate, timeout_s):
            self.timeout = timeout_s
            return self
        return factory

    @property
    def in_waiting(self) -> int:
        return len(self._rx)

    def reset_input_buffer(self) -> None:
        self._rx.clear()

    def close(self) -> None:
        self.is_open = False

    def write(self, data) -> int:
        data = bytes(data)
        for pkt in self._stream.feed(data, self.clock.now_us):
            self.packets.append(pkt)
            self.write_log += fs.write_records(pkt)
            if pkt.ok:
                self._answer(pkt)
        return len(data)

    def read(self, size: int = 1) -> bytes:
        if size <= 0:
            return b""
        if len(self._rx) < size and self.timeout is not None:
            self.clock.advance(int(round(self.timeout * 1e6)))
        out = bytes(self._rx[:size])
        del self._rx[:size]
        return out

    def _status(self, sid: int, params: bytes = b"") -> None:
        self._rx += fs.build_status(sid, 0, params)

    def _reading(self, sid: int, addr: int, n: int) -> bytes:
        img = bytearray(80)
        tick = self._ticks[sid]
        img[56], img[57] = tick & 0xFF, (tick >> 8) & 0xFF
        img[40] = self._torque[sid]
        return bytes(img[addr:addr + n]).ljust(n, b"\0")

    def _answer(self, pkt) -> None:
        p = pkt.params
        if pkt.instr == fs.PING and pkt.id in self._ticks:
            self._status(pkt.id)
        elif pkt.instr in (fs.READ, fs.SYNC_READ) and len(p) >= 2:
            ids = [pkt.id] if pkt.instr == fs.READ else list(p[2:])
            for sid in ids:
                if sid not in self._ticks:
                    break
                if p[0] == POSITION_REGISTER and self._script.silent(sid):
                    break
                self._status(sid, self._reading(sid, p[0], p[1]))
        elif pkt.instr in (fs.WRITE, fs.SYNC_WRITE):
            for rec in fs.write_records(pkt):
                if rec.sid not in self._ticks or not (rec.addr <= fs.REG_TORQUE_ENABLE < rec.addr + len(rec.data)):
                    continue
                value = rec.data[fs.REG_TORQUE_ENABLE - rec.addr]
                self._torque[rec.sid] = value
                if value == 1 and not self._script.enabled:
                    self._script.enabled = True
                    self._ticks.update(dict(self.case.present_after_enable))
            if pkt.instr == fs.WRITE and pkt.id in self._ticks:
                self._status(pkt.id)


CASES = (
    ArmCase(1, "home", "all six at their HOME ticks", HOME_TICKS, "ok"),
    ArmCase(2, "edge_joint3_4060", "joint 3 at tick 4060, inside the refused band at the seam",
            _with(HOME_TICKS, {3: 4060}), "edge"),
    ArmCase(3, "pull_in_joint2_2047", "joint 2 at tick 2047, one below its window: a pull-in, not a refusal",
            _with(HOME_TICKS, {2: 2047}), "ok"),
    ArmCase(4, "seed_read_servo4_silent", "servo 4 gives no reply to the seed read",
            HOME_TICKS, "read", silent_before_enable=(4,), read_stage="seed"),
    ArmCase(5, "post_reads_servo2_silent", "servo 2 gives no reply to either post-energise read",
            HOME_TICKS, "read", silent_after_enable=((2, 2),), read_stage="post"),
    ArmCase(6, "wrongway_joint3_4090_to_5", "a torqued joint 3 at 4090 wraps to 5 at the enable: the wrong way",
            _with(HOME_TICKS, {3: 4090}), "wrongway", torque_on=True, present_after_enable=((3, 5),)),
    ArmCase(7, "edge_joint1_39", "joint 1 at tick 39, at the seam and far outside its window",
            _with(HOME_TICKS, {1: 39}), "edge"),
    ArmCase(8, "joint3_4055_allowed", "joint 3 at tick 4055, one below the refused band",
            _with(HOME_TICKS, {3: 4055}), "ok"),
    ArmCase(9, "pull_in_claw_1748", "the claw at tick 1748, 300 below its window: a pull-in",
            _with(HOME_TICKS, {6: 1748}), "ok"),
    ArmCase(10, "post_read_servo5_missing_once", "servo 5 misses the first post-energise read and answers the second",
            HOME_TICKS, "ok", silent_after_enable=((5, 1),)),
    ArmCase(11, "redundant_torqued_joint3_4060", "a redundant energise of a torqued arm, joint 3 at 4060, no bus "
            "fault: the transition gate is shut, so it is re-seeded, not refused",
            _with(HOME_TICKS, {3: 4060}), "ok", torque_on=True),
    ArmCase(12, "redundant_torqued_joint3_4060_bus_fault", "the same with the read-fail latch up: the latch "
            "widens the gate and the edge refuses", _with(HOME_TICKS, {3: 4060}), "edge", torque_on=True,
            bus_fault=True),
)

_BY_NAME = {case.name: case for case in CASES}


def by_name(name: str) -> ArmCase:
    return _BY_NAME[name]
