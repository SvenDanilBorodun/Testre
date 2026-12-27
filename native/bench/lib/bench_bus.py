# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench's Feetech bus (spec B, B02): today's driver's ``FeetechBus`` with the bench's extra reads.

``BenchBus`` subclasses the driver bus module's ``FeetechBus`` (``bench_bus_type``; the module is loaded per
clock by ``driver_ast.load_bus``), so every packet it frames is the driver's own. It adds reads — a servo's
health block (registers 62..70 and 40), its feedback block (56..70 and 40), a register dump — and LEADER-LIMP's
one-servo enable (the driver's seed rule, then ``Torque_Enable`` 1). It writes nothing the driver would not: the
register-40 rule is the driver's {0, 1} (``assert_safe_torque_enable``, inherited; 2 and 128 refused, and there is
no damping method, owner R5), and a write into the EEPROM (registers 0..39) or ``Lock`` (55) is refused before
anything is framed unless the bus was opened for exactly those servo ids (``eeprom_ids``: bench B7's window on a
proven loose servo).

``open_bus`` opens a real port with the arm link's own open (``edubotics_armlink.transport.open_serial``:
exclusive, DTR and RTS deasserted before the open) at the bus's baud and the driver's timeouts; a test hands
a simulator's ``serial_factory`` instead.
"""

from __future__ import annotations

import functools
import os
import sys
from dataclasses import dataclass
from typing import NamedTuple

_NATIVE = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
for _p in (os.path.join(_NATIVE, "protocol"), os.path.join(_NATIVE, "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from . import driver_ast, keyboard, record, trial  # noqa: E402

ARM_IDS = (1, 2, 3, 4, 5, 6)
DRIVER_TIMEOUT_S = 0.02        # FeetechBus's default reply timeout (the driver's)
DRIVER_WRITE_TIMEOUT_S = 0.1   # the driver's serial write_timeout (FeetechBus.__init__)
HEALTH_ADDR, HEALTH_LEN = 62, 9  # Present_Voltage .. Present_Current (62..70)
FEEDBACK_ADDR, FEEDBACK_LEN = 56, 15  # Present_Position .. Present_Current (56..70)
DUMP_BLOCK = 16
LOOKS = 3


class BenchRefused(ValueError):
    """A write the bench refuses before anything reaches the wire."""


@dataclass(frozen=True)
class Health:
    """One servo's health block. ``ok`` False when a read got no valid reply (every value None then)."""
    sid: int
    ok: bool
    voltage_dv: int | None = None     # Present_Voltage, 0.1 V
    temperature_c: int | None = None  # Present_Temperature
    status: int | None = None         # the status register (65): the error flags
    moving: int | None = None         # register 66
    current_raw: int | None = None    # Present_Current (69), 6.5 mA per count, signed
    torque_enable: int | None = None  # register 40
    error_byte: int | None = None     # the reply's own error byte
    position_raw: int | None = None   # Present_Position (56), ticks; the feedback block only
    load_raw: int | None = None       # Present_Load (60), per mille of the PWM duty, signed; the feedback block only

    @property
    def current_ma(self):
        return None if self.current_raw is None else self.current_raw * 6.5


_TYPES = {}


def bench_bus_type(fb):
    """The ``BenchBus`` class over the bus module ``fb`` (one class per loaded module)."""
    cls = _TYPES.get(id(fb))
    if cls is not None:
        return cls

    class BenchBus(fb.FeetechBus):
        def __init__(self, port, *, timeout_s=DRIVER_TIMEOUT_S, serial_factory=None, eeprom_ids=()):
            super().__init__(port, timeout_s=timeout_s, serial_factory=serial_factory)
            self.fb = fb
            self.eeprom_ids = frozenset(int(i) for i in eeprom_ids)

        # ── writes: the driver's, plus the EEPROM fence ─────────────────────
        def _refuse_eeprom(self, addr, length, ids):
            """The EEPROM (0..39) and ``Lock`` (55, which makes an EEPROM write persist) only for ``eeprom_ids``."""
            touches = length > 0 and (addr < fb.REG_TORQUE_ENABLE or addr <= fb.REG_LOCK < addr + length)
            if touches and not all(sid in self.eeprom_ids and sid != fb.BROADCAST_ID for sid in ids):
                raise BenchRefused(
                    f"refusing a write to register {addr} (EEPROM or Lock) of servo(s) {sorted(ids)}: the bench "
                    "writes the EEPROM only where its step says so (bench B7's window on a proven loose servo)")

        def write(self, servo_id, addr, data, await_status=True):
            self._refuse_eeprom(addr, len(data), (servo_id,))
            return super().write(servo_id, addr, data, await_status)

        def sync_write(self, addr, per_servo):
            if per_servo:
                lengths = {len(v) for v in per_servo.values()}
                self._refuse_eeprom(addr, max(lengths), tuple(per_servo))
            return super().sync_write(addr, per_servo)

        # ── the bench's reads ────────────────────────────────────────────────
        def health(self, sid) -> Health:
            """READ 62..70 and READ 40 of one servo (the board's health round robin, main spec D-B5)."""
            return self._block_and_torque(sid, HEALTH_ADDR, HEALTH_LEN)

        def feedback(self, sid) -> Health:
            """READ 56..70 and READ 40 of one servo: the driver's own read (56..61: position, speed, load) joined to the
            health block, no register the two do not read already, so one reading holds everything a hold watches."""
            return self._block_and_torque(sid, FEEDBACK_ADDR, FEEDBACK_LEN)

        def _block_and_torque(self, sid, addr, length):
            """READ ``addr`` .. 70 and READ 40 of one servo, decoded. A read that gets no valid reply, or meets a port
            error (pyserial's ``SerialException`` is an ``OSError``: the driver's write timeout on a wedged CDC-ACM
            endpoint, a port gone), is ``Health(sid, False)`` — a failed read, never an exception out of it."""
            try:
                error, data = self.read(sid, addr, length)
                _err40, torque = self.read(sid, fb.REG_TORQUE_ENABLE, 1)
            except (fb.FeetechBusError, OSError):
                return Health(sid, False)

            def u16(reg, sign_bit):
                return fb.decode_sign_magnitude(fb.from_le16(data[reg - addr], data[reg - addr + 1]), sign_bit)

            before = addr <= fb.REG_PRESENT_POSITION
            return Health(sid, True, voltage_dv=data[fb.REG_PRESENT_VOLTAGE - addr],
                          temperature_c=data[fb.REG_PRESENT_TEMPERATURE - addr], status=data[fb.REG_STATUS - addr],
                          moving=data[fb.REG_STATUS + 1 - addr], current_raw=u16(fb.REG_PRESENT_CURRENT, 15),
                          torque_enable=torque[0], error_byte=error,
                          position_raw=u16(fb.REG_PRESENT_POSITION, 15) if before else None,
                          load_raw=u16(fb.REG_PRESENT_LOAD, 10) if before else None)

        def dump(self, sid, start, count):
            """``count`` registers of one servo from ``start``: one READ, else blocks of ``DUMP_BLOCK``, else one
            register at a time; a register that gets no valid reply is ``None``."""
            out = self._read_or_none(sid, start, count)
            if out is not None:
                return out
            values = []
            for block in range(start, start + count, DUMP_BLOCK):
                n = min(DUMP_BLOCK, start + count - block)
                got = self._read_or_none(sid, block, n)
                if got is None:
                    got = []
                    for addr in range(block, block + n):
                        one = self._read_or_none(sid, addr, 1)
                        got.append(None if one is None else one[0])
                values += got
            return values

        def voltages(self, ids):
            """``{sid: Present_Voltage}`` (0.1 V) of every servo that answered one SYNC_READ of register 62."""
            return {sid: data[0] for sid, (_e, data) in self.sync_read(HEALTH_ADDR, 1, list(ids)).items()}

        def torques(self, ids):
            """``{sid: Torque_Enable}`` of every servo that answered one SYNC_READ of register 40."""
            return {sid: data[0] for sid, (_e, data) in self.sync_read(fb.REG_TORQUE_ENABLE, 1, list(ids)).items()}

        def seen(self, ids):
            """``Seen`` of ``ids``, asked up to ``LOOKS`` times while one does not answer: a program that was stopped in the middle of a read finds
            the rest of that reply on the line first. A port that fails: nobody answers."""
            for _look in range(LOOKS):
                try:
                    found = self.torques(ids)
                except OSError:
                    found = {}
                if len(found) == len(ids):
                    break
            return Seen(tuple(sid for sid in ids if found.get(sid, 0) != 0), tuple(sid for sid in ids if sid not in found))

        ends = None                  # the last look at the servos, while the port is open (``open_servos``)

        def close(self):
            ends, self.ends = self.ends, None
            try:
                if ends is not None:
                    ends(self)
            finally:
                super().close()

        def _read_or_none(self, sid, addr, n):
            try:
                _error, data = self.read(sid, addr, n)
            except fb.FeetechBusError:
                return None
            return list(data)

        # ── LEADER-LIMP's one-servo enable (bench only; the product never writes the leader) ─────
        def seed_and_enable(self, sid, driver):
            """The driver's seed rule for one servo, then ``Torque_Enable`` 1: read Present_Position, refuse
            (nothing written) on a failed read or a tick inside the driver's edge band, write the driver's
            7-byte block at 41 (``WRITE_ACCELERATION``, Goal = Present, Goal_Time 0, ``SEED_SPEED_STEPS``),
            then 40 = 1. ``driver`` is ``driver_ast.load_driver``'s namespace. Returns the seeded tick."""
            try:
                _error, data = self.read(sid, fb.REG_PRESENT_POSITION, 2)
            except fb.FeetechBusError as exc:
                raise BenchRefused(f"servo {sid}: Present_Position unreadable, torque stays off") from exc
            tick = fb.decode_sign_magnitude(fb.from_le16(data[0], data[1]), 15)
            # The driver's edge rule judges one reading keyed by a follower id (the key only names it).
            if driver["edge_parked_joints"]({driver["SERVO_IDS"][0]: tick}):
                raise BenchRefused(f"servo {sid}: tick {tick} lies in the driver's edge band, torque stays off")
            clamped = max(0, min(fb.TICKS_PER_REV - 1, tick))
            block = (bytes([driver["WRITE_ACCELERATION"]]) + fb.le16(clamped) + fb.le16(0)
                     + fb.le16(driver["SEED_SPEED_STEPS"]))
            self.write(sid, fb.REG_ACCELERATION, block)
            self.write(sid, fb.REG_TORQUE_ENABLE, b"\x01")
            return clamped

        def torque_off_one(self, sid):
            """``Torque_Enable`` 0 on one servo, read back; True when it reads 0."""
            self.write(sid, fb.REG_TORQUE_ENABLE, b"\x00")
            try:
                _error, data = self.read(sid, fb.REG_TORQUE_ENABLE, 1)
            except fb.FeetechBusError:
                return False
            return data[0] == 0

    _TYPES[id(fb)] = BenchBus
    return BenchBus


BENCH_FLAG_REFUSAL = ("This script drives real hardware. Run it at the bench, with a hand near the arm's 12 V "
                      "switch, and say so with --bench (native/bench/README.md). Nothing was opened.")


def add_port_arguments(parser):
    parser.add_argument("--port", required=True, help="the plain adapter's port (Windows: COMn)")
    parser.add_argument("--bench", action="store_true",
                        help="I am at the bench, a hand near the 12 V switch (required to touch hardware)")


def require_bench(args):
    """Refuses (exit status 1, the reason printed) before anything is opened unless the operator passed ``--bench``, and
    while the servos carry a trial value this run was not told about (``trial.check``)."""
    if not getattr(args, "bench", False):
        raise SystemExit(BENCH_FLAG_REFUSAL)
    trial.check(getattr(args, "trial", None), getattr(args, "records_dir", None))


class Seen(NamedTuple):
    """What the servos say of their torque in one moment: the ids that say anything but „off", and those that say nothing."""
    on: tuple
    silent: tuple

    @property
    def limp(self):
        return not self.on and not self.silent


LIMP = "Every servo says that its torque is off."
WAS_OFF = "When this program last looked, after it had let go, every servo said that its torque was off."
NOTHING = "This program switched nothing on."
MAYBE = "SOMETHING MAY STILL BE UNDER POWER, and this program could not ask any more. "
OF_THE_ARM, OF_A_SERVO = "A hand under the forearm, then the 12 V off.", "Switch its supply off before you touch it."
NOT_ANSWERING = ("No answer from servo(s) {}: if the arm's 12 V supply is still on, switch it off before touching "
                 "the arm.")
STANDS = "THE ARM IS STILL ENERGISED: servo(s) {} have torque, and not from this program. Put a hand under the forearm and switch the arm's 12 V supply off."
ALREADY = "THE ARM IS UNDER POWER ALREADY: servo(s) {} have torque, from a program before this one. A motion would begin where it stands."
LOOSE_ON = "SERVO(S) {} STILL HAVE TORQUE. " + OF_A_SERVO
NOT_LIMP = ("Servo(s) {} HAVE TORQUE: the arm holds, a program before this one left it so. That is a question to you, and no result.\nA hand under the forearm: it falls. "
            "Then the 12 V off, lay it down, the 12 V on again. If it says so once more: Ctrl+C, the 12 V off, call the build session. Type again and Enter to look once more: ")


def named(ids):
    return ", ".join(str(sid) for sid in ids)


def capitals(sentence):
    print(sentence, file=sys.stderr, flush=True)


class Power:
    """What a program may say of the servos when it ends (``says_why``): only what they said in that moment. ``asked`` comes BEFORE the first
    write that may switch one on, so that a program that is stopped before it could look warns; ``off``: it read them all off after it had let
    go; ``look``: the last look, while the port is still open. A program that never looked says what it did, and nothing of the arm."""

    def __init__(self):
        self.start()

    def start(self, supply=OF_THE_ARM):
        self.on = self.told = self.was_off = self.limp = self.dark = False
        self.supply = supply

    def asked(self):
        self.on, self.told, self.was_off, self.limp = True, False, False, False

    def stands(self):
        """They had torque when the program began: it warns until a look says otherwise, also when that look is broken off."""
        self.asked()

    def off(self):
        self.on, self.told, self.was_off = False, False, True

    def without(self):
        """No servo answered when the program began, and none was to: the arm's 12 V is off all the while, or there is no arm."""
        self.dark = True

    def holds(self, sentence, say):
        """``say`` tells him what has torque, or may, and what to do."""
        say(sentence)
        self.on = self.told = True

    def look(self, seen, sentence, say):
        """``seen`` in the last moment (None: nobody could be asked); ``sentence`` when one has torque."""
        self.limp = False
        if seen is None:
            return
        if seen.on:
            self.holds(sentence, say)
        elif not seen.silent:
            self.on, self.told, self.limp = False, False, True
        elif not (self.was_off or self.dark):               # once they were let go, he may have pulled the 12 V as he was told
            self.holds(NOT_ANSWERING.format(list(seen.silent)), say)

    def words(self):
        return "" if self.told else LIMP if self.limp else MAYBE + self.supply if self.on else WAS_OFF if self.was_off else NOTHING


POWER = Power()


def says_why(main):
    """An operator reads a sentence, not a traceback, when he presses Ctrl+C or closes the window, wherever the program is; when the port does
    not open or goes away in the run (``PortBusy`` and pyserial's ``SerialException`` are ``OSError``s); and when the servos or the board do not
    answer. Every program's ``main`` goes through it (``test_native_bench_ctrl_c.py``). A program that ends beside a servo with torque, or
    one that may have it, has not ended well: its exit code is not 0."""
    @functools.wraps(main)
    def told(*args, **kwargs):
        POWER.start()
        try:
            code = main(*args, **kwargs)
            return code or int(POWER.on)
        except (KeyboardInterrupt, EOFError) as exc:
            sentence = f"\nStopped by {'Ctrl+C' if isinstance(exc, KeyboardInterrupt) else 'a closed console'}. {POWER.words()}".rstrip()
            for _pressed_again in range(3):
                try:
                    with record.signals_held([]):
                        print(sentence, flush=True)
                        POWER.told = True
                    break
                except KeyboardInterrupt:
                    pass
            return 130
        except OSError as exc:
            print(f"STOPPED: {exc}\nIs it the right port (Device Manager, Ports), is its cable in, and is no other program using it: the app, "
                  "another bench window?", flush=True)
        except Exception as exc:  # noqa: BLE001 - only the two that say „nobody answers"; anything else is a defect
            if type(exc).__name__ not in ("FeetechBusError", "NoAnswer"):
                raise
            print(f"STOPPED: {exc}\nIs the 12 V on, does SW1 stand where this program needs it, and is it the right port?", flush=True)
        finally:
            if POWER.on and not POWER.told:          # however it ended
                POWER.holds(MAYBE + POWER.supply, capitals)
        return 2
    return told


def exclusive_serial(port, baudrate, timeout_s):
    """The ``serial_factory`` of a real port: the arm link's own open (exclusive, DTR and RTS deasserted
    before ``open()``), then the driver's reply and write timeouts.

    Exclusive means two things (verifier finding P15-13). On Windows, where the bench runs, a COM port opens once:
    a second opener — another bench script, the native arm link — gets ``PortBusy`` before a byte is written. On
    Linux and macOS pyserial's ``exclusive`` is an advisory ``flock``, which keeps out only openers that take one
    too: the product's driver (``FeetechBus``) takes none, so on such a host stop the product first, or both master
    the bus."""
    from edubotics_armlink import transport  # noqa: PLC0415 - pyserial only where a real port opens

    ser = transport.open_serial(port, baudrate).port
    ser.timeout = timeout_s
    ser.write_timeout = DRIVER_WRITE_TIMEOUT_S
    return ser


NOBODY = ("No servo answers on {port}. That is a question to you, and no result:\n  Is the 12 V on? Is {cable} plugged in, and nothing else? {switch}"
          "Is it the right port?\nPut right what is not. If all of it is right: Ctrl+C, the 12 V off, call the build session. Type again and Enter to look once more: ")
HAT_CABLE, HAT_SWITCH = "the servo cable into the HAT's servo plug", "Does SW1 stand in the set-up position (only beside a limp arm)? "


def open_servos(port, ids, *, ask=keyboard.ask, cable=HAT_CABLE, switch=HAT_SWITCH, loose=False, hands=False, **kw):
    """The bus with somebody on it (one of ``ids``). Silence is asked about and never judged: a supply that is off, a cable that is out and an
    arm that is dead look the same from here. Ctrl+C ends the program, and nothing is recorded. ``loose``: servos that carry nothing (one
    of ``ids`` alone, or the leader's); ``hands``: his hands move the arm in this program, so it is asked about until every servo is off.
    Before the port closes the servos are looked at once more (``Power.look``)."""
    if loose:
        POWER.supply = OF_A_SERVO
    bus = open_bus(port, **kw)
    try:
        few = len(ids) <= len(ARM_IDS)       # the arm's six, or the leader's; else one loose servo is looked for
        if few:
            bus.ends = lambda open_bus: look_at_the_end(open_bus, tuple(ids), loose)
        while True:
            found = next((sid for sid in ids if bus.ping(sid)), None)
            if found is not None:
                break
            keyboard.go(ask, NOBODY.format(port=port, cable=cable, switch=switch))
        if not few:
            bus.ends = lambda open_bus: look_at_the_end(open_bus, (found,), loose)
        held = False
        while few and not loose and (seen := bus.seen(tuple(ids))).on:
            held = True
            POWER.stands()
            if not hands:
                print(ALREADY.format(named(seen.on)), flush=True)
                break
            keyboard.go(ask, NOT_LIMP.format(named(seen.on)))
        else:
            if held:
                POWER.start(POWER.supply)    # he has laid it down since
    except BaseException:
        bus.close()
        raise
    return bus


def look_at_the_end(bus, ids, loose):
    seen = bus.seen(ids)
    if loose:                                # one that is off its cable says nothing, and holds nothing
        seen = Seen(seen.on, ()) if len(seen.silent) < len(ids) else None
    POWER.look(seen, (LOOSE_ON if loose else STANDS).format(named(seen.on if seen else ())), capitals)


def open_bus(port, *, fb=None, serial_factory=None, timeout_s=DRIVER_TIMEOUT_S, eeprom_ids=()):
    """A ``BenchBus`` on ``port``: the driver's bus module (``fb``; by default on ``driver_ast.fine_time()``, the
    performance counter) over the arm link's exclusive open, or over ``serial_factory``."""
    fb = driver_ast.load_bus() if fb is None else fb
    return bench_bus_type(fb)(port, timeout_s=timeout_s,
                              serial_factory=exclusive_serial if serial_factory is None else serial_factory,
                              eeprom_ids=eeprom_ids)
