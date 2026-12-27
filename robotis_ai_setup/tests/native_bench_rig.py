# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The board, its keys, plugs and switch, and an operator with hands and eyes, for the tests of the checklist
(``test_native_bench_hil.py``) and of whole sittings (``native_bench_play.py``)."""

from __future__ import annotations

from native_bench_hat import ImagePort, S, fs, messages  # noqa: F401 - first: it puts the packages on the path

import hil_checklist as hil
from edubotics_boardproto import frame, pack, unpack
from edubotics_devboard.rig import HOME
from lib import bench_bus, driver_ast, hat_arm


class NoBus:
    """What the board has while SW1 stands in its other position: a line nobody answers on."""

    def __init__(self, bus):
        self.clock = bus.clock

    def send(self, _data, drop_stale=True):
        return 0

    def recv(self, _n, deadline_us):
        self.clock.advance_to(deadline_us)
        return b"", None


class Gauge:
    """A gauge fixed in the gap, in the simulator's 1 ms servo loop: the joint stops at ``contact`` (a tick) when it
    moves in ``direction``, and its output changes by ``per_tick`` per mille for each tick its goal leads past the
    contact (its position loop pressing on a hard stop), from what gravity had it hold, and by ``friction`` per mille
    against the close all the way (the joint's gears); the simulator caps the output at the servo's ``Torque_Limit``.
    With a ``spring`` (per mille a tick) the gauge and the parts behind it give: the joint goes past contact to where
    its loop (``per_tick``, on its goal's lead past contact) and the spring push alike, ``per_tick × lead / (per_tick +
    spring)``, and no further than its ``Torque_Limit`` presses the spring; its output is the spring's. Taken off
    with ``remove``."""

    def __init__(self, sim, sid, direction, contact, per_tick, friction=0.0, spring=None):
        self.servo, self.direction, self.contact, self.per_tick = sim.servo(sid), direction, contact, per_tick
        self.friction, self.spring = friction, spring
        self.most = 0.0                  # the hardest it was pressed: a gauge's peak hold
        self._real = self.servo.step
        self.servo.step = self._step

    def _step(self, dt=fs.SIM_TICK_US / 1e6):
        moved = self._real(dt)
        s, direction = self.servo, self.direction
        lead = direction * (s.target() - self.contact)
        give = 0.0 if self.spring is None else max(0.0, min(self.per_tick * lead / (self.per_tick + self.spring),
                                                            s.torque_limit() / self.spring))
        past = direction * (s.reading() - self.contact)
        if past > give:
            s.p -= direction * (past - give)
            if direction * s.w > 0:
                s.w = 0.0
        if self.spring is None:
            s.external = -direction * (self.friction + self.per_tick * max(0, lead))
        else:
            s.external = -direction * (self.friction + self.spring * max(0, direction * (s.reading() - self.contact)))
        self.most = max(self.most, min(abs(s.external), s.torque_limit()))
        return moved

    def remove(self):
        self.servo.step = self._real
        self.servo.external = 0.0


class Rig:
    """The board, its keys, its plugs, its switch and the operator's hands and eyes: a prompt sets hands to work
    ``after_us`` from then, and what the eyes say is what the simulated servos did, never what the board reports."""

    def __init__(self, case, core=None, bus=None):
        self.case, self.core = case, core
        self.bus = bus or fs.v1_arm(present=HOME)
        self.sb = case.board(self.bus, core=core)
        self.plan = []                 # [(clock µs, what the hand does)]
        self.rom = False               # the ROM's download mode: nobody answers
        self.cut = False               # the USB cable is out
        self.version = None            # what the image calls itself
        self.keep_down = True
        self.sleepy = False            # an operator who does nothing
        self.fragile, self.reset_at = False, 0
        self.refuses_unsigned = False
        self.wrong = fs.factory_servo(6, raw=2635)
        self.lazy_eyes = None          # what an operator says who does not look
        self.reboots = False           # a board without a flash restarts by REBOOT all the same
        self.turns_the_base_by = 340
        for sid, celsius in zip(range(1, 7), (31, 38, 41, 33, 30, 29)):
            self.bus.set_temperature(sid, celsius)

    @property
    def clock(self):
        return self.bus.clock

    def port(self):
        rig = self

        class Port(ImagePort):
            dtr = property(lambda self: rig.sb.io0_low, lambda self, low: setattr(rig.sb, "io0_low", bool(low)))
            rts = property(lambda self: False, lambda self, on: rig.reset() if on else None)

            def __init__(self):
                self.here()
                object.__setattr__(self, "timeout", 0.2)
                self.version, self.cut, self.decoder, self.out = rig.version, False, frame.StreamDecoder(), bytearray()
                self.sb, self.is_open, self.port, self.baudrate = rig.sb, True, "rig", 2_000_000

            def here(self):
                rig.work()
                if rig.cut:
                    raise OSError("the device was removed")

            def read(self, size=1):
                self.sb = rig.sb
                self.here()
                if rig.rom:
                    rig.clock.advance(int(self.timeout * 1e6))
                    return b""
                return super().read(size)

            def write(self, data):
                self.sb = rig.sb
                self.here()
                if rig.fragile and rig.clock.now_us - rig.reset_at < 200_000:
                    rig.rom = True     # the image crashes when it is spoken to while it starts
                rest = rig.reboot_ordered(bytes(data)) if rig.reboots and rig.sb.flash is None else data
                if rig.sb.flash is not None:
                    rig.sb.advance(len(data) * 5)       # the line's own pace, or a whole update would fit between two cycles of the board
                return len(data) if rig.rom or not rest else super().write(rest)

        return Port()

    def work(self):
        while self.plan and self.plan[0][0] <= self.clock.now_us:
            self.plan.pop(0)[1]()

    def reset(self):
        self.rom, self.reset_at = False, self.clock.now_us
        self.sb.io0_low = False
        self.sb.reset(1)

    def reboot_ordered(self, data):
        """REBOOT on a board without a flash, which starts nothing: its answer, then a software reset. What else is in the write goes on to it."""
        try:
            written = messages(data)
        except frame.FrameError:
            return data
        for name, raw in written:
            if name == "REBOOT":
                fields = unpack(frame.decode_frame(raw[:-1]))[1]
                self.sb._unread += frame.encode_frame(pack("ACK", {"cmd_id": fields["cmd_id"], "result": 0, "detail": 0}, 1))
                self.plan.append((self.clock.now_us + 50_000, lambda: self.sb.reset(3)))
        return b"".join(raw for name, raw in written if name != "REBOOT") if any(name == "REBOOT" for name, _raw in written) else data

    def flash(self, variant):
        self.rom = self.refuses_unsigned and variant != S.PROD
        self.sb = self.case.board(self.bus, core=self.core, variant=variant)

    def power(self, on, ids=(1, 2, 3, 4, 5, 6)):
        for sid in ids:
            if on:
                self.bus.servo(sid).power_on()
            self.bus.set_silent(sid, not on)

    def sw1(self, to_the_socket):
        self.sb.bus = NoBus(self.bus) if to_the_socket else self.bus

    def servo_bus(self):
        """The HAT's servo socket: it reaches the servos only while SW1 stands there."""
        bus = self.bus if isinstance(self.sb.bus, NoBus) else fs.SimBus(self.clock)
        return bench_bus.open_bus("sim", fb=driver_ast.load_bus(self.clock.time_module()),
                                  serial_factory=bus.serial_factory())

    def looks(self, prompt):
        """What the operator sees and feels, and the letter or number he types."""
        at = [self.bus.servo(sid).p for sid in range(1, 7)]
        if "Which joint moved" in prompt:
            moved = [k for k in range(6) if abs(at[k] - self.seen[k]) > 30]
            self.moved = moved[0] if len(moved) == 1 else None
            return "0" if self.moved is None else str(self.moved + 1)
        if "Which way" in prompt:
            if self.moved is None:
                return ""
            sign, way, other = hil.WAYS[self.moved]
            saw = way if (at[self.moved] - self.seen[self.moved]) * sign > 0 else other
            return "a" if f"a) {saw}" in prompt else "b" if f"b) {saw}" in prompt else ""
        soft = [self.bus.torque(sid) == 0 for sid in range(1, 7)]
        if "the claw by hand" in prompt:
            return "y" if soft == [False] * 5 + [True] else "n"
        return "y" if all(soft) else "n"

    def swap(self, servo):
        """Another servo at the end of the chain (id 6 when the arm's own or a prepared one)."""
        self.power(False)
        self.bus.servos[-1], old = servo, self.bus.servos[-1]
        self.power(True)
        self.reset()
        return old

    def hand(self, prompt):
        def later(us, act):
            self.plan.append((self.clock.now_us + us, act))
        if "The board noticed nothing" in prompt:
            return "n" if self.sleepy else "y"
        if "Which" in prompt or "(y/n)" in prompt:
            return self.looks(prompt) if self.lazy_eyes is None else next(says for words, says in self.lazy_eyes.items() if words in prompt)
        if self.sleepy:
            return ""
        if "ONE joint turns" in prompt:
            self.seen = [self.bus.servo(sid).p for sid in range(1, 7)]
        elif "SW1 on the HAT to the set-up position" in prompt:
            self.sw1(True)
        elif "SW1 back" in prompt:
            self.sw1(False)
        elif "Turn the limp arm on its base" in prompt:
            self.bus.move_by(1, self.turns_the_base_by)
        elif "tap the RESET key" in prompt:
            later(1_500_000, self.reset)
        elif "tap RESET, then let BOOT go" in prompt:
            self.rom = True
        elif "press the RESET key once" in prompt:
            self.power(False)
            self.clock.advance(100_000)
            self.power(True)
            self.reset()
        elif "Press the BOOT key" in prompt:
            later(1_500_000, lambda: setattr(self.sb, "io0_low", True))
            if not self.keep_down:
                later(1_700_000, lambda: setattr(self.sb, "io0_low", False))
        elif "Let the BOOT key go" in prompt:
            self.sb.io0_low = False
        elif "flash_image.py diag" in prompt:
            self.flash(hat_arm.G.VARIANT_DIAG)
        elif "flash_image.py prod" in prompt:
            self.flash(S.PROD)
        elif "in the claw's place" in prompt:
            self.own = self.swap(self.wrong)
        elif "own servo back" in prompt:
            self.swap(self.own)
        elif "pull the claw's cable" in prompt:
            later(800_000, lambda: self.power(False, (6,)))
        elif "pull its USB cable" in prompt:
            later(1_500_000, lambda: setattr(self, "cut", True))
        elif "Plug the cable back in" in prompt:
            if self.cut:
                self.cut = False
            else:
                self.power(True, (6,))
        elif "switch the 12 V off, wait 3 s" in prompt:
            self.power(False)
            self.sb.advance(3_000_000)
            self.power(True)
        return ""


__all__ = ["Gauge", "NoBus", "Rig"]
