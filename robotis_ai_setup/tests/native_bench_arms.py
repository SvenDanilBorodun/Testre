# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Arms the bench programs were not written on (spec B, B17): sound V1s in many shapes, and broken ones.

``ShapedServo`` is another servo than the simulator's (``feetech_sim.SimServo``), on purpose: a program that finds an arm's
planner, its loop, its dead zone or its stops must not find them only because it knows the model they come from. Its motor
follows the loop with a lag of its own; the gears hold back (static and sliding friction); gravity pulls joints 2 to 4 below
their goals by a share of the tower kit's design sag, and twice as far at half the position gain; the encoder flickers by a
tick; register 21 sets the gain, 26/27 the dead zone, 85 caps 41. The rest of the servo, its registers, its replies and its
protections, stays the simulator's, on its bus (``ShapedBus`` steps the servos and looks at the protections every 10 ms, which also
makes it several times faster).

``SHAPES`` are the sound ones. ``ImagePort`` lets the soft board, whose version is fixed, say which bench image it is.
"""

from __future__ import annotations

import math
import random
from unittest import mock

from native_bench_hat import BenchCase, S, SimClock, fs, hat_arm, hostbuild  # noqa: F401 - the tests take them from here
from edubotics_boardproto import _generated as G
from edubotics_boardproto import frame, pack, unpack
from lib import driver_ast, hat_bars, record, records
import b9_register_dump
import x2_inner_loop

DT = fs.SIM_TICK_US / 1e6
TICK = hat_arm.spec.RAD_PER_TICK
HOME = [hat_arm.convert.rad_to_tick(q, 1) for q in hat_arm.HOME]


class ShapedServo(fs.SimServo):
    """See the module's docstring. ``shape``: a dict over ``PLAIN``."""

    PLAIN = {"planner": "vc", "wn": 52.0, "damping": 118.0, "kappa": 0.15, "vm": 3064.0, "am": 39000.0, "motor_lag_s": 0.003,
             "stick": 900.0, "slide": 500.0, "sag": 1.0, "flicker": 0.08, "acceleration_share": 1.0,
             "stop": None}               # a reading (ticks) no force carries the joint past, upwards

    def __init__(self, sid, model, shape, seed):
        self.shape = dict(self.PLAIN, **shape)
        self.push = 0.0
        self.pull = 0.0                 # gravity's, ticks/s², set by the bus
        self.rng = random.Random(seed * 100 + sid)
        self.shown = (0, None)
        super().__init__(sid, model)

    def reading(self):
        x = self.p - self.offset()
        return x if self.multi_turn() else x % 4096.0

    def present(self):
        """The encoder: a tick more or less now and then, the same for everybody who asks within a millisecond."""
        flicker = self.shape["flicker"]
        now = self.now_ms
        if self.shown[0] != now:
            r = self.rng.random()
            self.shown = (now, 1 if r < flicker / 2 else -1 if r > 1 - flicker / 2 else 0)
        x = math.floor(self.reading() + 0.5) + (self.shown[1] or 0)
        return max(-32767, min(32767, x)) if self.multi_turn() else x % 4096

    now_ms = 0

    def at_rest(self):
        return not self.output() and self.pending_torque_at is None

    def limits(self):
        """(ticks/s², ticks/s) of the planner: register 41 under the cap of 85, register 46."""
        most = self.reg[85] or 254
        register = min(self.reg[41] or most, most)
        speed = self.reg[46] | self.reg[47] << 8
        return 100.0 * register * self.shape["acceleration_share"], float(speed) if speed else self.shape["vm"]

    def plan(self, goal):
        a, v = self.limits()
        d = goal - self.r
        if self.shape["planner"] == "none":
            way = max(-v * DT, min(v * DT, d))
            self.vr, self.r = way / DT, self.r + way
            return
        if self.shape["planner"] == "restart" and goal != self.last_goal:
            self.vr = 0.0
        self.last_goal = goal
        want = math.copysign(min(v, math.sqrt(2.0 * a * abs(d))), d)
        self.vr += max(-a * DT, min(a * DT, want - self.vr))
        after = self.r + self.vr * DT
        if (goal - after) * d <= 0 and abs(self.vr) <= 2 * a * DT:
            self.r, self.vr = float(goal), 0.0
        else:
            self.r = after

    last_goal = None

    def step(self, dt=DT):
        if not self.output():
            self.w = self.vr = self.push = 0.0
            self.r = self.reading()
            return False
        s = self.shape
        self.plan(self.target())
        gain = s["wn"] ** 2 * (self.reg[21] or 32) / 32.0
        e = self.r - self.reading()
        dead = max(self.reg[26], self.reg[27])
        e = 0.0 if abs(e) <= dead else e - math.copysign(dead, e)
        # what the motor has beside carrying the arm: „am" either way
        want = max(-s["am"] - self.pull, min(s["am"] - self.pull, gain * e + s["damping"] * (s["kappa"] * self.vr - self.w)))
        self.push += (want - self.push) * min(1.0, DT / s["motor_lag_s"])
        force = self.push + self.pull
        if abs(self.w) < 2.0 and abs(force) <= s["stick"]:
            self.w = 0.0
            return True
        force -= math.copysign(s["slide"], self.w if abs(self.w) >= 2.0 else force)
        before = self.w
        self.w = max(-s["vm"], min(s["vm"], self.w + force * DT))
        if before * self.w < 0:                 # it stops before it turns round: the friction does not push
            self.w = 0.0
        self.p += self.w * DT
        if s["stop"] is not None and self.reading() > s["stop"]:
            self.p -= self.reading() - s["stop"]
            self.w = 0.0
        return True


class ShapedBus(fs.SimBus):
    ticks = 0

    def _integrate(self, t_us):
        while self._t_phys + fs.SIM_TICK_US <= t_us:
            nxt = self._t_phys + fs.SIM_TICK_US
            if all(s.at_rest() for s in self.servos):
                self._t_phys = max(nxt, t_us // fs.SIM_TICK_US * fs.SIM_TICK_US)
                self._limp(self._t_phys)
                return
            self.ticks += 1
            if self.ticks % 10 == 0:
                self._pull()
                self._refresh_protection(nxt)
            for s in self.servos:
                s.now_ms = nxt
                if s.pending_torque_at is not None and s.pending_torque_at <= nxt:
                    s.reg[fs.REG_TORQUE_ENABLE] = 1
                    s._torque_changed()
                s.step()
            self._t_phys = nxt

    def _limp(self, now):
        for s in self.servos:
            s.now_ms = now

    def _pull(self):
        """Gravity on joints 2 to 4: as many ticks below the goal as the shape says, at the gain the arm ships with."""
        try:
            goal = [int(self.servo(sid).reading()) for sid in range(1, 7)]
        except KeyError:
            return
        for j, sag in enumerate(hat_bars.sag_signed(goal)):
            s = self.servo(j + 1)
            s.pull = -sag * s.shape["sag"] * s.shape["wn"] ** 2


HEAVY = {"wn": 38.0, "damping": 110.0, "am": 9800.0}
# Every one of them is an arm a school could have. „by": joints (1 to 6) that differ from the rest.
SHAPES = {
    "plans its goals": {},
    "plans nothing": {"planner": "none"},
    "slow": {"wn": 37.0, "damping": 84.0, "am": 15000.0, "by": {2: {"am": 9800.0}, 3: {"am": 9800.0}}},
    "heavy": {"by": {2: HEAVY, 3: HEAVY}},
    "heavy, plans nothing": {"planner": "none", "by": {2: HEAVY, 3: HEAVY}},
    "sagging, stiff gears": {"sag": 1.8, "stick": 2200.0, "slide": 1200.0, "registers": {26: 3, 27: 3}},
    "weak supply": {"vm": 2450.0, "am": 30000.0, "volts": 110},
}


def v1(shape="plans its goals", present=HOME, seed=1, **bus_kw):
    """A provisioned V1 of ``shape`` (a name of ``SHAPES`` or such a dict) lying limp at ``present`` (ticks)."""
    shape = dict(SHAPES[shape] if isinstance(shape, str) else shape)
    by, volts, registers = shape.pop("by", {}), shape.pop("volts", 120), shape.pop("registers", {})
    bus = ShapedBus(gravity=fs.v1_gravity, **bus_kw)
    for index, sid in enumerate(range(1, 7)):
        model = fs.provisioned_servo(sid, index, present=int(present[index]))
        servo = ShapedServo(sid, model.model, dict(shape, **by.get(sid, {})), seed)
        servo.reg[:], servo.eeprom[:] = model.reg, model.eeprom
        servo.p, servo.voltage_dv = float(present[index]), volts
        for address, value in ((85, 254), (84, 80), (86, 1), *registers.items()):
            servo.reg[address] = value
            if address < fs.EEPROM_END:
                servo.eeprom[address] = value
        servo.power_on()
        bus.add_servo(servo)
    return bus


def loops_of(shape):
    """What X2 finds of an arm of ``shape`` when it finds the truth, in the simulator's form."""
    shape = dict(SHAPES[shape] if isinstance(shape, str) else shape)
    by, out = shape.pop("by", {}), {}
    for sid in range(1, 7):
        s = dict(ShapedServo.PLAIN, **{**shape, **by.get(sid, {})})
        out[str(sid)] = {"wn": s["wn"], "zeta": s["damping"] / 2 / s["wn"], "kappa": s["kappa"], "vm_rad_s": s["vm"] * TICK, "am_rad_s2": s["am"] * TICK,
                         "db": 1.0}
    return out


def lying():
    """The pose a person lays the arm in before a lesson: forward, resting, every joint inside its window."""
    return [2060, 2510, 2420, 2010, 2050, 2300]


class ImagePort(S.SoftBoardSerial):
    """The board's port, its HELLO_ACK naming the image ``version``; the cable may be ``cut``."""

    def __init__(self, sb, version):
        super().__init__(sb)
        self.version, self.cut = version, False
        self.decoder, self.out = frame.StreamDecoder(), bytearray()

    def _pending(self):
        raw = bytes(self.sb._unread)
        self.sb._unread.clear()
        for packet in self.decoder.feed(raw):
            if packet.type == G.TYPE_HELLO_ACK:
                name, fields = unpack(packet)
                fields["fw_version"] = self.version
                packet = pack(name, fields, packet.seq)
            self.out += frame.encode_frame(packet)
        return self.out

    def write(self, data):
        if self.cut:
            raise OSError("the device was removed")
        return super().write(data)

    def read(self, size=1):
        if self.cut:
            raise OSError("the device was removed")
        return super().read(size)


def image(acceleration, tracker=False):
    return f"b1-bench-{acceleration}{'t' if tracker else ''}"


class ArmCase(BenchCase):
    """A bench program whole on a shaped arm behind a bench image."""

    def dump(self, args, **registers):
        """The arm's B9 record, as the sitting makes it before any motion gate."""
        found = dict({"model": 777, "return_delay": 0, "phase": 12, "p_coefficient": 32, "maximum_acceleration": 254}, **registers)
        return record.write_record("B9", b9_register_dump.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None,
                                   parameters={"servos": "arm"}, summary={"servos": {str(sid): dict(found) for sid in range(1, 7)}},
                                   proposed_bar={}, verdict="no_bar", records_dir=args.records_dir)

    def loops(self, args, shape):
        """The arm's X2 record (``test_native_bench_planner.py`` proves that X2 finds these loops)."""
        return record.write_record("X2", x2_inner_loop.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None,
                                   parameters={"trial": None}, summary={"simulator": loops_of(shape)}, proposed_bar={}, verdict="pass",
                                   records_dir=args.records_dir)

    def bench(self, program, sb, args, *, port=None, answer=lambda prompt: "", **kw):
        """As ``BenchCase.bench``, among other records: the newest of the program's own gate."""
        self.said, self.asked = [], []

        def ask(prompt):
            self.asked.append(prompt)
            return answer(prompt)

        arm = hat_arm.HatArm(port or (lambda: S.SoftBoardSerial(sb)), clock=SimClock(sb), say=self.said.append)
        self.arm = arm
        with arm:
            try:
                verdict = program.run(arm, args, "2026-12-23T00:00:00Z", ask=ask, **kw)
            except hat_arm.BenchStop as stop:
                return "stopped", str(stop), self.said
        with mock.patch("lib.trial.counts", lambda *_a: True):          # a trial's run too, which counts only once it is closed
            docs = [d for d in records.load(args.records_dir) if d["gate"] == program.GATE]
        self.assertTrue(docs, self.said[-5:])
        self.assertEqual(record.verify_record_folder(docs[-1]["folder"]), [])
        return verdict, docs[-1], self.said

    def bench_board(self, bus, acceleration=50, tracker=False, core=None):
        return self.board(bus, variant=S.BENCH, tracker=tracker, core=core, defines=(f"BP_BENCH_ACCELERATION={acceleration}",))

    def on_image(self, program, bus, acceleration=50, tracker=False, core=None, answer=lambda prompt: "", args=None, run=None, **extra):
        """``bench`` on the image of that acceleration: (verdict, the record or the sentence, what it said)."""
        sb = self.bench_board(bus, acceleration, tracker, core)
        args = args or self.args(**extra)
        self.port = None

        def port():
            self.port = ImagePort(sb, image(acceleration, tracker))
            return self.port
        return self.bench(program, sb, args, port=port, answer=answer, **(run or {}))


__all__ = ["ArmCase", "S", "loops_of", "BenchCase", "SHAPES", "HOME", "lying", "v1", "image", "ImagePort", "ShapedServo", "ShapedBus", "driver_ast",
           "hat_arm", "hostbuild", "SimClock"]
