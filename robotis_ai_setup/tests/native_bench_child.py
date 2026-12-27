# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""One bench program in a process of its own, on the simulated arm at this computer's pace, with its real keyboard (spec B, B17): what
``test_native_bench_keyboard.py`` and ``test_native_bench_ctrl_c.py`` start behind a real terminal.

    python native_bench_child.py <records folder> <image> <program.py> <its arguments …>

``image``: what the board runs, ``usb`` when SW1 gives the servos to this computer, ``pair`` for the leader's programs, ``leader`` for the leader alone, ``none`` for a
program at the desk. stderr hears of the servos, never of the program: ``<<POWER ON>>`` when the first of them holds, ``<<POWER OFF>>`` when the last lets go, ``<<MOVES>>``
when a joint under power moved, ``<<ASKED>>`` when a question waits, ``<<AT THE END: …>>`` which servos have torque when the program is over.

``MIDDLE`` in the environment stops the program in the middle of its work, where a person presses Ctrl+C: at the next read from its port once a joint ``moves`` or the
arm has ``power``; at the ``reads:N``-th read, or the ``answered:N``-th since he answered a question; at the ``opens:N``-th file. ``<<MIDDLE>>`` says that it stands there, ``<<CTRL-C THERE>>`` that the
Ctrl+C came there and nowhere else, ``<<CTRL-C AT A QUESTION>>`` the same of a question (``<<CLOSED AT A QUESTION>>``: the console was closed).
``ENDS`` breaks it off there in another way: ``cable`` (every read and write of the port fails from then on), ``plugged`` (the cable is in again
``BACK_S`` later: a port opened from then on works, ``<<THE CABLE IS IN AGAIN>>``; the one that was open stays dead, as on a computer. The board's programs lose it
where their first case begins, behind the first glide) or ``defect`` (an error nobody foresaw).

``STANDS``: the arm stands under power when the program begins, as the one before left it: ``driver``, today's driver over the servo socket (the board never heard
of it, SW1 came back to it afterwards), or ``board``, the board itself (it was restarted since and has found them so).
"""

from __future__ import annotations

import builtins
import importlib
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_arms import ArmCase, fs  # noqa: E402
from native_bench_play import Table  # noqa: E402

import sitting  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from lib import bench_arm, bench_bus, hat_arm, keyboard  # noqa: E402


BACK_S = 2.5                        # the board has stopped the arm by then (it does so a second after the last word)


class Case(ArmCase):
    def runTest(self):
        pass


def told(what):
    print(f"<<{what}>>", file=sys.stderr, flush=True)


def stand(servos, bus=None):
    """Each holds where it is."""
    for s in servos:
        tick = int(s.reading()) & 0xFFFF
        s.reg[42], s.reg[43], s.reg[40] = tick & 255, tick >> 8, 1
        s._torque_changed()                                               # noqa: SLF001
    if bus is not None:
        bus.lies_at_m = None


class Middle:
    """Where the program stands still for a Ctrl+C."""

    def __init__(self, when):
        self.what, _colon, n = when.partition(":")
        self.after = self.left = int(n or 0)
        self.now = self.what in ("reads", "opens")       # it counts; the arm moves, or has power
        self.ends, self.cut_at = os.environ.get("ENDS", "ctrl-c"), None
        self.clock = time.monotonic                      # the arm's own, where the program lives by it
        self.by = "reads"                                # the driver takes an error in a read for a read that failed: there a defect comes at a step

    def passes(self, what, opened_at=0.0):
        """One read of the port (that was opened then), or one file opened."""
        if what == "reads":
            self.still_there(opened_at)
        if not self.now or not self.what or what != ("opens" if self.what == "opens" else self.by):
            return
        self.left -= 1
        if self.left <= 0:
            self.what = ""
            if self.ends in ("cable", "plugged"):
                self.cut_at = self.clock()
                told("THE CABLE IS OUT")
                raise OSError("the device was removed")
            if self.ends == "defect":
                told("A DEFECT")
                raise RuntimeError("planted: an error nobody foresaw")
            try:
                told("MIDDLE")
                time.sleep(60)
            except KeyboardInterrupt:
                told("CTRL-C THERE")
                raise
            told("NOBODY PRESSED CTRL+C")

    def answered(self):
        if self.what == "answered":
            self.now, self.left = True, self.after

    def still_there(self, opened_at):
        if self.cut_at is not None and opened_at <= self.cut_at:
            raise OSError("the device was removed")

    def port(self, opened):
        """``opened`` (a function that opens a port), each read of the port counted."""
        def opens(*args, **kw):
            if self.cut_at is not None:
                if self.ends == "cable" or self.clock() < self.cut_at + BACK_S:
                    raise OSError("could not open the port")
                told("THE CABLE IS IN AGAIN")
            port, opened_at = opened(*args, **kw), self.clock()
            read, write = port.read, port.write

            def reads(*size):
                self.passes("reads", opened_at)
                return read(*size)

            def writes(data):
                self.still_there(opened_at)
                return write(data)
            object.__setattr__(port, "read", reads)
            object.__setattr__(port, "write", writes)
            return port
        return opens


def main(argv):
    signal.signal(signal.SIGINT, signal.default_int_handler)             # a shell's background job ignores it
    records_dir, image, program, *own = argv
    if program == "b6_collision.py" and own[0] != "maps":                 # these two test a collision stop that knows the arm
        spec.COLLISION_FIT_RECORD = "B6-20270115-1"
    case, middle, stands = Case(), Middle(os.environ.get("MIDDLE", "")), os.environ.get("STANDS", "")
    typed, opened = keyboard.KEYBOARD._typed, builtins.open               # noqa: SLF001

    def waits(number, poll):
        try:
            told("ASKED")
            found = typed(number, poll)
            middle.answered()
            return found
        except KeyboardInterrupt:
            told("CTRL-C AT A QUESTION")
            raise
        except EOFError:
            told("CLOSED AT A QUESTION")
            raise
    keyboard.KEYBOARD._typed = waits                                      # noqa: SLF001

    def opens(*args, **kw):
        middle.passes("opens")
        return opened(*args, **kw)

    esptool = sitting.flash_image.flash.__kwdefaults__
    run = esptool["runner"]

    def waits_for_esptool(*args, **kw):
        try:
            return run(*args, **kw)
        except KeyboardInterrupt:
            told("CTRL-C THERE")
            raise
    esptool["runner"] = waits_for_esptool

    def runs(*more):
        builtins.open = opens
        return importlib.import_module(program[:-3].replace("/", ".")).main(*more)
    if image == "none":
        importlib.import_module(program[:-3].replace("/", "."))
        return runs([*own, "--records-dir", records_dir])
    if image == "leader":
        return the_leader_alone(program, own, records_dir, middle, stands)
    if image == "pair":
        return behind_a_leader(program, own, records_dir, middle, stands)
    table = Table(case, wall=True, terminal=True)
    middle.clock = lambda: table.clock.now_us / 1e6
    if image == "usb":
        table.at = sitting.USB
        table.sw1(True)
    elif stands == "board":
        stand(table.bus.servos, table.bus)
        table.flash(image)
    else:
        table.flash(image)
    if program in ("b7_goal_write_autotorque.py", "spare_number.py"):
        table.loose = fs.factory_servo(1, raw=2000)
        if stands:
            stand([table.loose])
    elif stands == "driver":
        if image != "usb":
            table.sb.advance(2_000_000)
            table.sw1(True)
            table.sb.advance(1_000_000)
        stand(table.bus.servos, table.bus)
        if image != "usb":
            table.sw1(False)
            table.sb.advance(300_000)
    if middle.ends == "defect" and middle.what == "moves" and image == "usb":
        middle.by, step = "steps", bench_arm.BenchArm.write_step
        bench_arm.BenchArm.write_step = lambda arm: (middle.passes("steps"), step(arm))
    look, was = table.watch.look, [False]
    in_a_case, cases = [False], hat_arm.run_cases

    def runs_cases(*args, **kw):
        in_a_case[0] = True
        return cases(*args, **kw)
    hat_arm.run_cases = runs_cases

    def looks(t_us):
        before = list(table.watch.rest or [])
        look(t_us)
        now = any(table.watch.torque)
        if now != was[0]:
            told("POWER ON" if now else "POWER OFF")
        elif now and before and any(abs(b - a) > 30 for a, b in zip(before, table.watch.rest)):
            told("MOVES")
            middle.now = middle.now or middle.what == "moves" and (middle.ends != "plugged" or image == "usb")
        middle.now = middle.now or now and (middle.what == "power" or middle.ends == "plugged" and in_a_case[0])
        was[0] = now
    table.watch.look = looks
    table.board_socket = middle.port(table.board_socket)
    servos, patched = table.servo_socket, table.patched

    def servo_socket(*args, **kw):
        bus = servos(*args, **kw)
        middle.port(lambda: bus._ser)()                                   # noqa: SLF001
        return bus
    table.servo_socket = servo_socket
    with patched():
        try:
            return runs([*own, *([] if program == "flash_image.py" else ["--records-dir", records_dir])])
        finally:
            on = [s.id for s in table.bus.servos if table.bus.torque(s.id)] + ([1] if table.loose and table.loose.reg[40] else [])
            told(f"AT THE END: {on}")


def the_leader_alone(program, own, records_dir, middle, stands):
    """LEADER-LIMP: the six servos of the leader on their own adapter."""
    sim = fs.leader_arm(state="provisioned", present=(2048, 2500, 2600, 2048, 2048, 2300))
    if stands:
        stand(sim.servos)
    real = bench_bus.open_bus

    def opens(_port, **kw):
        return real("sim", serial_factory=middle.port(sim.serial_factory()), **kw)
    bench_bus.open_bus = opens
    look = sim._integrate                                                 # noqa: SLF001

    def looks(t_us):
        look(t_us)
        middle.now = middle.now or middle.what == "power" and any(s.reg[40] == 1 for s in sim.servos)
    sim._integrate = looks                                                # noqa: SLF001
    try:
        return importlib.import_module(program[:-3]).main([*own, "--records-dir", records_dir])
    finally:
        told(f"AT THE END: {[s.id for s in sim.servos if sim.torque(s.id)]}")


def behind_a_leader(program, own, records_dir, middle, stands):
    """The leader's programs on the simulated pair, whose time is its own: it stands while a question waits."""
    from native_bench_pair import SimPair, resting  # noqa: PLC0415
    from lib import pair  # noqa: PLC0415
    module = importlib.import_module(program[:-3])

    def session(args, run, **_kw):
        sim, again = SimPair(resting), [False]
        servos = sim.rig.sb.bus.servos
        stood = [s.reading() for s in servos]
        if stands:
            stand(servos)
            sim.rig.run_for(0.3)

        def wait(seconds, until=None):
            end = sim.now() + seconds
            while sim.now() < end:
                if middle.ends != "plugged":
                    middle.passes("reads")
                elif middle.now and sim.out_us is None:
                    sim.unplug(BACK_S)
                    told("THE CABLE IS OUT")
                if sim.in_again and not again[0]:
                    again[0] = True
                    told("THE CABLE IS IN AGAIN")
                if any(s.reg[40] == 1 and abs(s.reading() - was) > 30 for s, was in zip(servos, stood)):
                    stood[:] = [s.reading() for s in servos]
                    told("MOVES")
                if until is not None and until():
                    return True
                sim.rig.run_for(max(sim.rig.quantum_s, min(0.05, end - sim.now())))
            return until is not None and until()
        with pair.Pair(sim.make, wait=wait, clock=sim) as link:
            real = link.energise

            def energise():
                real()
                told("POWER ON")
                middle.now = middle.what == "power"
            link.energise = energise
            link.connect()
            try:
                return run(link)
            finally:
                told(f"AT THE END: {[s.id for s in servos if s.reg[40] == 1]}")
    module.pair.session = session
    return module.main([*own, "--records-dir", records_dir])


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
