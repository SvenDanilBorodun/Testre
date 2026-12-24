# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A whole bench sitting played by a person who is not there (spec B, B17).

``Table`` is the table: one simulated V1, its board, SW1, the 12 V, two USB cables, two loose servos, a scale, a caliper. ``sit`` runs
``sitting.Runner`` on it; every program it starts is the real one, from its real command line, in this process, with only the
two ports, the clock and the keyboard replaced. ``answer`` is the person: he reads the prompt and does with the simulated things
what it says. A prompt he does not know ends the sitting (``Lost``), so a new question cannot slip by unanswered.

With ``wall=True`` the simulated time runs at this computer's pace: sitting 1 then takes a quarter of an hour, sitting 2 two hours and
a few minutes.
"""

from __future__ import annotations

import _thread
import builtins
import contextlib
import importlib
import time
import types
from unittest import mock

from native_bench_hat import S, SimClock, fs
from native_bench_rig import Gauge, NoBus, Rig

import b4_link_loss as b4
import sitting
from edubotics_boardproto import _generated as G
from edubotics_devboard.rig import HOME
from lib import bench_arm, bench_bus, driver_ast, hat_arm, hat_link, record

LAID_DOWN = (2060, 2510, 2420, 2010, 2050, 2300)
VERSIONS = {"diag": "b1-diag", "prod": "b1-host", **{f"bench-{a}": f"b1-bench-{a}" for a in ("50", "150", "0", "254", "254t")}}


class PacedClock(fs.SimClock):
    """Simulated time that waits until this computer's clock is there too."""

    def __init__(self):
        super().__init__()
        self.began = time.monotonic()

    def advance(self, dt_us):
        self.advance_to(self.now_us + max(0, int(dt_us)))

    def advance_to(self, t_us):
        if t_us > self.now_us:
            time.sleep(max(0.0, t_us / 1e6 - (time.monotonic() - self.began)))
            self.now_us = int(t_us)


class Lost(AssertionError):
    """He does not know what to do."""


class Table(Rig):
    def __init__(self, case, *, grams=940, answers=None, core=None, slip=None, wall=False):
        super().__init__(case, core=core, bus=fs.v1_arm(present=LAID_DOWN, clock=PacedClock() if wall else None))
        self.grams, self.said, self.prompts = grams, [], []
        self.answers = answers or {}         # {words of a prompt: what he does instead (a string, an exception, a function)}
        self.reboots = True
        self.at = None                       # where SW1 stands: nobody has looked yet
        self.flash("diag")
        self.loose = None
        self.programs = []                   # [(argv, exit code)]
        self.switched_off = False
        self.gauge = None                    # what a joint runs into: the padded block, the force gauge
        self.slip = slip or (lambda argv: None)

    # ── the things ──────────────────────────────────────────────────────────
    def flash(self, name):
        """``flash_image.py``'s work: the image and what it calls itself."""
        variant = {"diag": G.VARIANT_DIAG, "prod": S.PROD, G.VARIANT_DIAG: G.VARIANT_DIAG, S.PROD: S.PROD}.get(name, S.BENCH)
        extra = {}
        if variant == S.BENCH:
            extra = {"tracker": name.endswith("t"), "defines": (f"BP_BENCH_ACCELERATION={name[6:].rstrip('t')}",)}
        self.image = name if isinstance(name, str) else {S.PROD: "prod"}.get(name, "diag")
        self.sb = self.case.board(self.bus, core=self.core, variant=variant, **extra)
        self.version = VERSIONS[self.image]
        if self.at == sitting.USB:
            self.sw1(True)

    def servo_socket(self, _port=None, **kw):
        if self.loose is not None:
            bus = fs.SimBus(self.clock)
            bus.add_servo(self.loose)
        else:
            bus = self.bus if isinstance(self.sb.bus, NoBus) else fs.SimBus(self.clock)
        return self.real["open_bus"]("sim", fb=driver_ast.load_bus(self.clock.time_module()), serial_factory=bus.serial_factory(), **kw)

    def board_socket(self, _port=None, deasserted=True, timeout=0.05):
        return self.port()

    # ── the programs ────────────────────────────────────────────────────────
    def start(self, argv):
        """What the runner's child process does, here."""
        self.slip(argv)
        if argv[0] == "flash_image.py":
            self.flash(argv[1])
            self.programs.append((argv, 0))
            return 0
        serial = argv[argv.index("--arm-serial") + 1]
        self.loose = None
        if serial.startswith("loose-"):
            self.loose = fs.factory_servo(1, fs.V1_MODELS[1 if serial.endswith("3250") else 0], raw=2000)
        program = importlib.import_module(argv[0][:-3])
        with self.at_the_keyboard(program), self.patched():
            try:
                code = program.main(list(argv[1:]))
            except SystemExit as stop:
                self.said.append(str(stop))
                code = 2
            except KeyboardInterrupt:
                code = 130
        if self.gauge is not None:
            self.gauge.remove()
            self.gauge = None
        if self.switched_off:                # the arm lies, the cause is gone: 12 V on again for the next step
            self.power(True)
            self.lie()
            self.switched_off = False
        self.programs.append((argv, code))
        return code

    @contextlib.contextmanager
    def at_the_keyboard(self, program):
        """Every function of the program that asks through ``input`` unless it is told otherwise asks him."""
        changed = [(f, f.__defaults__) for f in vars(program).values() if isinstance(f, types.FunctionType) and input in (f.__defaults__ or ())]
        for f, defaults in changed:
            f.__defaults__ = tuple(self.answer if d is input else d for d in defaults)
        try:
            yield
        finally:
            for f, defaults in changed:
                f.__defaults__ = defaults

    @contextlib.contextmanager
    def patched(self):
        clock, time_module = SimClock(self.sb), self.clock.time_module()
        table = self

        class Clock:
            """The board may be another one after a flash: the clock is the servos'."""
            now = staticmethod(lambda: SimClock(table.sb).now())
            sleep = staticmethod(lambda seconds: SimClock(table.sb).sleep(seconds))

        self.real = {"open_bus": bench_bus.open_bus, "BenchArm": bench_arm.BenchArm, "HatArm": hat_arm.HatArm, "HatLink": hat_link.HatLink}
        out = types.SimpleNamespace(write=self.hears, flush=lambda: None, isatty=lambda: False)
        with mock.patch.object(bench_bus, "open_bus", self.servo_socket), \
                mock.patch.object(bench_arm, "BenchArm", lambda bus, **kw: self.real["BenchArm"](bus, time_module=time_module, **kw)), \
                mock.patch.object(bench_arm, "protect", lambda arm: arm), \
                mock.patch.object(bench_arm, "OperatorLines", lambda: types.SimpleNamespace(ask=self.answer, drain=lambda: self.drains())), \
                mock.patch.object(hat_link, "open_port", self.board_socket), \
                mock.patch.object(hat_link, "HatLink", lambda ser, clock=clock.now: self.real["HatLink"](ser, clock=clock)), \
                mock.patch.object(hat_arm, "WallClock", Clock), \
                mock.patch.object(hat_arm, "HatArm", lambda opener, **kw: self.real["HatArm"](opener, **dict(kw, clock=Clock))), \
                mock.patch.object(builtins, "input", self.answer), mock.patch.object(b4, "kill_a_child", self.killed), \
                contextlib.redirect_stdout(out):
            yield

    @staticmethod
    def killed(arm, _args, motion):
        """B4's host of its own, killed: here the program itself falls silent and closes its port."""
        arm.start(b4.motion_points(motion, arm))
        arm.run(b4.AWAY_AT_S)
        beats, jitter = [arm.board_time(arm.last_heartbeat)], arm.jitter_us
        arm.disconnect()
        return beats, jitter

    # ── the person ──────────────────────────────────────────────────────────
    def hears(self, text):
        """What a program writes; a stop rule makes him switch the 12 V off at once, once."""
        self.said.append(text)
        if "SWITCH THE 12 V OFF NOW" in text and not self.switched_off:
            self.switched_off = True
            self.power(False)
            _thread.interrupt_main()         # and Ctrl+C, as it says on the page; the line may come from the program's printer
        return len(text)

    def answer(self, prompt=""):
        self.prompts.append(prompt)
        for words, does in reversed(self.answers.items()):          # the newest first
            if words in prompt:
                if isinstance(does, type) and issubclass(does, BaseException):
                    raise does()
                said = does(self, prompt) if callable(does) else does
                if said is not None:
                    return said
        said = self.reads(prompt)
        if said is None:
            raise Lost(prompt)
        return said

    @staticmethod
    def drains():
        """What he typed meanwhile, unasked: nothing."""
        return []

    def lie(self):
        for sid, tick in zip(range(1, 7), LAID_DOWN):
            if not self.bus.torque(sid):
                self.bus.force_present(sid, tick)

    def reads(self, prompt):
        """What he does with a prompt; None: he does not know it."""
        table = (
            ("on the scale", lambda: f"{self.grams}"), ("What else you weighed", lambda: "base 410 g"),
            ("Then SW1 to the set-up", lambda: self.switch(sitting.USB)), ("Then SW1 to the ESP32", lambda: self.switch(sitting.ESP32)),
            ("Enter starts it", lambda: ""), ("The board needs the image", lambda: ""), ("Enter goes on with the next step", lambda: ""),
            ("by hand to about half", lambda: self.bus.force_present(6, 2560) or ""), ("(RL) angle", lambda: "45"), ("(LF) angle", lambda: "42,6"),
            ("by caliper", lambda: "50,4"), ("ONE loose servo alone", lambda: ""),
            ("turn it by hand", lambda: self.turn(prompt)), ("move the limp arm by hand", lambda: ""),
            ("provisioned with Max_Torque_Limit 0", lambda: self.no_torque(prompt)),
            ("The meter's 12 V input current", lambda: "4,1"), ("rated current", lambda: "10"), ("temperature rise", lambda: "12"),
            ("wait 5 seconds, switch it on", self.off_and_on), ("Set the padded fixture", lambda: self.in_the_way(int(prompt.split("joint ")[1][0]), 130)),
            ("+180° stop", lambda: self.to_its_stop(prompt)), ("Turn the joint back", self.back_from_its_stop),
            ("The lever", lambda: "62"), ("The contact area", lambda: "100"), ("Claw: the arm stands at HOME", lambda: self.in_the_way(6, -120)),
            ("peak in newtons", self.pinched), ("sound meter", lambda: "31,5"),
            ("Press Enter when it rests", lambda: self.lay_as_told(prompt)),
            ("Did the arm touch the tower kit", lambda: "n"), ("torque goes off", lambda: ""), ("Lay the arm", lambda: self.lie() or ""),
            ("Press Enter to", lambda: self.hand(prompt)), ("press Enter", lambda: self.hand(prompt)), ("Enter", lambda: self.hand(prompt)),
            ("(y/n)", lambda: self.hand(prompt)), ("Which", lambda: self.hand(prompt)),
        )
        for words, does in table:
            if words in prompt:
                return does()
        return None

    def switch(self, where):
        if any(self.bus.torque(sid) for sid in range(1, 7)):
            raise Lost("SW1 beside an arm under power")
        self.at = where
        self.sw1(where == sitting.USB)
        return ""

    def turn(self, prompt):
        """The joint it names, the way it says: what the reading does is the servo's own."""
        joint = int(prompt.split("Joint ")[1][0])
        self.bus.move_by(joint, 230)
        return ""

    def off_and_on(self):
        self.power(False)
        self.clock.advance(5_000_000)
        self.power(True)
        return ""

    def no_torque(self, prompt):
        """The servo without torque from the table."""
        self.wrong = fs.provisioned_servo(6, 5, present=2635)
        self.wrong.reg[16] = self.wrong.reg[17] = self.wrong.eeprom[16] = self.wrong.eeprom[17] = 0
        return self.hand(prompt)

    def in_the_way(self, sid, ticks):
        """Something hard ``ticks`` from where the joint stands."""
        if self.gauge is not None:
            self.gauge.remove()
        self.gauge = Gauge(self.bus, sid, 1 if ticks > 0 else -1, int(self.bus.servo(sid).present()) + ticks, 25.0)
        return ""

    def pinched(self):
        """The gauge's peak: an eighth of a newton a per mille the servo pressed with."""
        press, self.gauge.most = self.gauge.most, 0.0
        return f"{0.125 * press:.1f}".replace(".", ",")

    def to_its_stop(self, prompt):
        sid = int(prompt.split("joint ")[1][0])
        for other, tick in zip((2, 3), HOME[1:3]):
            self.bus.move_by(other, (4080 if other == sid else tick) - self.bus.servo(other).present())
        return ""

    def back_from_its_stop(self):
        for sid, tick in zip((2, 3), HOME[1:3]):
            self.bus.move_by(sid, tick - self.bus.servo(sid).present())
        return ""

    def lay_as_told(self, prompt):
        if "claw" in prompt and "shut" in prompt:
            self.bus.force_present(6, 1990)
        return ""

    # ── a sitting ───────────────────────────────────────────────────────────
    def rig_words(self, records_dir):
        return {"arm_serial": "V1-TEST", "board_port": "COM5", "servo_port": "COM6", "supply": "12 V 10 A", "pc_model": "a laptop", "os_build": "t",
                "cpu": "t", "ram_gb": 8.0, "power": "mains", "gauge": "a gauge", "records_dir": records_dir, "versions": dict(VERSIONS), "hashes": {}}

    def sit(self, number, records_dir):
        """The runner's exit code."""
        self.runner = sitting.Runner(number, self.rig_words(records_dir), ask=self.answer, say=self.said.append, start=self.start,
                                     version=lambda: VERSIONS[self.image], flash=lambda image: self.start(["flash_image.py", image]))
        return self.runner.run()


def seed(case, folder, *, third=False):
    """The records the later sittings' steps wait for, as a day before left them: only that they are there, not what they measured
    (``SEEDED``: the values that rest on them alone). ``third``: sitting 3's too."""
    args = case.args(records_dir=folder)
    case.dump(args, model=777)

    def write(gate, summary, verdict="pass", image=None, **parameters):
        record.write_record(gate, sitting.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None,
                            parameters=dict(parameters, **({} if image is None else {"image": VERSIONS[image]})), summary=summary, proposed_bar={},
                            verdict=verdict, records_dir=folder)

    def done(gate, cases, image, **parameters):
        write(gate, {"cases": {c: {"failures": []} for c in cases}, "not_run": {}}, image=image, **parameters)
    write("C0", {"arm_g": 940.0, "falls_and_payloads": True})
    for gate in ("VR1", "VR3", "PULL-IN", "B1"):
        write(gate, {})
    write("VR4", {"stopped_by": None}, "no_bar")
    done("HIL", sitting.LIMP_ITEMS, "prod")
    write("RG-H1", {"held_s": 7200.0, "whole": {}}, part="both", hold_s=7200.0, payload_g=0.0, pose={"name": "home", "arm_rad": [0.0]})
    if third:
        done("HIL", sitting.FIRST_ITEMS + sitting.OTHER_ITEMS, "prod")
    return write


SEEDED = {"JOINT_SIGNS", "STS_ACCEPTED_MODELS", "SEED_SPEED_STEPS", "BOOT_POSITION_TOLERANCE_TICKS", "RESTART_S", "BP_BUS_REPLY_MARGIN_US",
          "BP_PROBE_TIMEOUT_US", "BUS_BAUD", "HOME_JOINTS_RAD", "HEALTH_WARN_TEMP_C"}

__all__ = ["Lost", "SEEDED", "Table", "VERSIONS", "seed"]
