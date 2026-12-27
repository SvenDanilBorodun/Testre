# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A whole bench sitting played by a person who is not there (spec B, B17).

``Table`` is the table: one simulated V1, its board, SW1, the 12 V, two USB cables, two loose servos, a scale, a caliper. ``sit`` runs
``sitting.Runner`` on it; every program it starts is the real one, from its real command line, in this process, with only the
two ports, the clock and the keyboard replaced. ``answer`` is the person: he reads the prompt and does with the simulated things
what it says. A prompt he does not know ends the sitting (``Lost``), so a new question cannot slip by unanswered. His fingers are on the
bench's real keyboard and somebody watches the arm meanwhile (``native_bench_watch.py``): what happens unsaid is in ``table.watch.wrong``.

With ``wall=True`` the simulated time runs at this computer's pace: sitting 1 then takes a quarter of an hour, sitting 2 two hours and
a few minutes.
"""

from __future__ import annotations

import _thread
import contextlib
import importlib
import json
import os
import random
import re
import sys
import time
import types
from unittest import mock

from native_bench_hat import SHOULDER, S, SimClock, fs, loads_of
from native_bench_rig import Gauge, NoBus, Rig
from native_bench_said import unlisted
from native_bench_watch import Hands, Watch

import native_bench_arms as arms

import b4_link_loss as b4
import b9_register_dump as b9
import p7_ota_power_cut as p7
import rg_h1_hold_home as rg
import sitting
from edubotics_boardproto import _generated as G
from edubotics_devboard import softflash as F
from edubotics_devboard.rig import HOME
from lib import bench_arm, bench_bus, driver_ast, hat_arm, hat_link, hat_update, keyboard, record

COMMIT = "00" * 19 + "01"                # what the soft board names (native/firmware/host/softboard_glue.c)
LAID_DOWN = (2060, 2510, 2420, 2010, 2050, 2300)
VERSIONS = {"diag": "b1-diag", "prod": "b1-host", **{f"bench-{a}": f"b1-bench-{a}" for a in ("50", "150", "0", "254", "254t")}, "p7": "b1-bench"}
GROUND = "cd" * 32                       # the update's own code and what it stands on, by the manifest of the image p7
FAILING = 900                            # the build of P7's first image that fails its self-test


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


# It hangs as low as a sound arm may: 2.4 times what the tower guard's design has, 2.6 is what the guard counts on.
LOW = {"sag": 2.4}


def its_arm(clock=None, shape=LOW):
    """The arm on the table, limp and lying, with the weight of a real one."""
    return arms.v1(shape, present=LAID_DOWN, clock=clock)


class Table(Rig):
    def __init__(self, case, *, grams=940, answers=None, core=None, slip=None, wall=False, hasty=False, terminal=False, shape=LOW):
        """``terminal``: the programs talk to this process's real stdin and stdout (``native_bench_child.py``). ``shape``: the arm's."""
        super().__init__(case, core=core, bus=its_arm(PacedClock() if wall else None, shape))
        self.grams, self.said, self.prompts = grams, [], []
        self.turned = {}                     # {joint: how far he turns it, when it is not 230 ticks}
        self.answers = answers or {}         # {words of a prompt: what he does instead (a string, an exception, a function)}
        self.reboots = True
        self.at = None                       # where SW1 stands: nobody has looked yet
        self.release, self.authority, self.settings = F.new_key(), F.new_key(), b""       # the settings outlive every flash_image.py
        self.flash("diag")
        self.loose, self.kept = None, {}     # the loose servo on the bus; the two of them
        self.plugged = True                  # is the arm's cable (or a loose servo's) in the HAT
        self.others = {}                     # the buses of the loose servos, and the empty one
        self.sits = False                    # a whole sitting: every plug, the switch and the bag are where his own hands put them last
        self.forgets = ()                    # words he types without doing what they say
        self.programs = []                   # [(argv, exit code)]
        self.switched_off = False
        self.gauge = None                    # what a joint runs into: the padded block, the force gauge
        self.slip = slip or (lambda argv: None)
        self.he_did_it = False               # the 12 V is off by his own hand
        self.hands, self.terminal = Hands(self, hasty), terminal
        self.watch = Watch(self)
        self.commit = COMMIT

    # ── the things ──────────────────────────────────────────────────────────
    def flash(self, name):
        """``flash_image.py``'s work: the image and what it calls itself."""
        self.image = name if isinstance(name, str) else {S.PROD: "prod"}.get(name, "diag")
        variant = {"diag": G.VARIANT_DIAG, "prod": S.PROD}.get(self.image, S.BENCH)
        if self.sb.flash is not None:
            self.settings = self.sb.flash.record
        extra = {}
        if self.image in ("prod", "p7"):                     # the two that are sent updates
            chip = F.CutFlash(self.firmware(1, variant), random.Random(1))
            chip.record = self.settings
            # the checks run beside the cycle on the chip; here they stop it, so P7's board does not take the time
            extra = {"flash": chip, "verify_ms": 600 if self.image == "prod" else 0, "flash_erase_ms": 90, "images": {FAILING + n: {"crash": 6} for n in range(p7.FAILING)}}
        elif variant == S.BENCH:
            extra = {"tracker": name.endswith("t"), "defines": (f"BP_BENCH_ACCELERATION={name[6:].rstrip('t')}",)}
        self.sb = self.case.board(self.bus, core=self.core, variant=variant, **extra)
        self.version = VERSIONS[self.image]
        if self.at == sitting.USB:
            self.sw1(True)

    def firmware(self, build, variant):
        return F.make_image(build, variant=variant, update_key=F.raw_public(self.release), authority_key=F.raw_public(self.authority), size=6_000)

    def updates(self):
        """What ``images.sh`` leaves beside the images: (prod's unsigned file, the folder of P7's updates)."""
        if not hasattr(self, "folder"):
            image = self.case.tmp()
            self.folder = os.path.join(image, "updates")
            os.mkdir(self.folder)
            with open(os.path.join(image, "BUILD-MANIFEST.json"), "w", encoding="utf-8") as fh:
                json.dump({"update_ground": GROUND, "app_sha256": "ab" * 32}, fh)
            for n in range(p7.COPIES + p7.FAILING):
                name, build = (f"b{n + 1:05d}.bin", n + 1) if n < p7.COPIES else (f"failing-{n}.bin", FAILING + n - p7.COPIES)
                with open(os.path.join(self.folder, name), "wb") as fh:
                    fh.write(F.sign(self.firmware(build, S.BENCH), self.release))
            with open(os.path.join(self.folder, "prod"), "wb") as fh:
                fh.write(self.firmware(1, S.PROD))
        return os.path.join(self.folder, "prod"), self.folder

    def servo_socket(self, _port=None, **kw):
        if self.cut:
            raise OSError("could not open port COM6")
        table = self

        class Socket(fs.FakeSerial):
            """What hangs on the plug now: he may change it while the port is open."""
            bus = property(lambda self: table.on_the_plug(), lambda self, _bus: None)
        return self.real["open_bus"]("sim", fb=driver_ast.load_bus(self.clock.time_module()),
                                     serial_factory=lambda port, baudrate, timeout_s: Socket(None, timeout=timeout_s, port=port, baudrate=baudrate), **kw)

    def on_the_plug(self):
        """The arm's bus, a loose servo's, or one with nobody on it."""
        if self.plugged and self.loose is None and isinstance(self.sb.bus, NoBus):
            return self.bus
        key = self.loose if self.plugged and self.has_power else None
        if id(key) not in self.others:
            self.others[id(key)] = fs.SimBus(self.clock)
            if key is not None:
                self.others[id(key)].add_servo(key)
        return self.others[id(key)]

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
        if not self.sits:
            self.loose = self.a_loose(serial.removeprefix("loose-")) if serial.startswith("loose-") else None
        program = importlib.import_module(argv[0][:-3])
        with self.patched():
            try:
                code = program.main(list(argv[1:]))
            except SystemExit as stop:
                self.said.append(str(stop))
                code = 2
        if not self.sits:                    # in a sitting it stands there until his hands take it away
            self.clear()
        if self.switched_off:                # the arm lies, the cause is gone; in a sitting the 12 V comes on again by its word
            if not self.sits:
                self.power(True)
            self.lie()
            self.switched_off = False
        self.watch.look(self.clock.now_us)
        self.programs.append((argv, code))
        return code

    @contextlib.contextmanager
    def patched(self):
        clock, time_module = SimClock(self.sb), self.clock.time_module()
        table = self

        class Clock:
            """The board may be another one after a flash: the clock is the servos'."""
            now = staticmethod(lambda: SimClock(table.sb).now())
            sleep = staticmethod(lambda seconds: SimClock(table.sb).sleep(seconds))

        self.real = {"open_bus": bench_bus.open_bus, "BenchArm": bench_arm.BenchArm, "HatArm": hat_arm.HatArm, "HatLink": hat_link.HatLink}
        out = sys.stdout if self.terminal else types.SimpleNamespace(write=self.hears, flush=lambda: None, isatty=lambda: False)
        with mock.patch.object(bench_bus, "open_bus", self.servo_socket), \
                mock.patch.object(bench_arm, "BenchArm", lambda bus, **kw: self.real["BenchArm"](bus, time_module=time_module, **kw)), \
                mock.patch.object(bench_arm, "protect", lambda arm: arm), \
                mock.patch.object(keyboard, "KEYBOARD", keyboard.KEYBOARD if self.terminal else self.hands), \
                mock.patch.object(hat_link, "open_port", self.board_socket), \
                mock.patch.object(hat_link, "HatLink", lambda ser, clock=clock.now: self.real["HatLink"](ser, clock=clock)), \
                mock.patch.object(hat_arm, "WallClock", Clock), \
                mock.patch.object(hat_arm, "HatArm", lambda opener, **kw: self.real["HatArm"](opener, **dict(kw, clock=Clock))), \
                mock.patch.object(b4, "kill_a_child", self.killed), \
                mock.patch.object(p7, "UPDATES", self.updates()[1] if self.image == "p7" else ""), \
                mock.patch.object(hat_update.fwimage, "changed", lambda _own, build: self.firmware(build, S.PROD)), \
                mock.patch.object(hat_update, "signature", self.signs), \
                contextlib.redirect_stdout(out):
            yield

    def signs(self, key, told):
        """openssl with the key on its medium."""
        assert key == "the provisioning key", key
        return F.sign_raw(self.authority, hat_update.challenge_message(told))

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
        """What a program writes; a stop rule makes him switch the 12 V off at once, once; and „NOW turn joint 3" makes him turn it."""
        self.said.append(text)
        self.watch.heard(text)
        now = re.search(r"NOW turn joint (\d)", text)
        if now:
            self.turns(int(now.group(1)), self.turned.get(int(now.group(1)), 230))
        if "NOW: pull the USB cable" in text:
            if not (self.cables - {"board"} or self.has_power):
                self.plan.append((self.clock.now_us + 250_000, lambda: setattr(self.sb.flash, "cut_in", 1)))
            self.plan.append((self.clock.now_us + 253_000, self.pulls))
        if "SWITCH THE 12 V OFF NOW" in text and not self.switched_off:
            self.switched_off = True
            self.power(False)
            _thread.interrupt_main()         # and Ctrl+C, as it says on the page; the line may come from the program's printer
        return len(text)

    has_power = True

    def power(self, on, ids=(1, 2, 3, 4, 5, 6)):
        self.he_did_it = True
        if ids == (1, 2, 3, 4, 5, 6):
            ids = [s.id for s in self.bus.servos]
            self.has_power = on
        super().power(on, ids)
        self.watch.look(self.clock.now_us)
        self.he_did_it = not on

    cables = frozenset()                 # the HAT's sockets with a cable in: each of them keeps the board alive, and so does the 12 V

    def pulls(self):
        """The cable in the ESP32 socket, a little after the screen says NOW: the port is gone. Without another supply the board is off, and the
        write under way stays half done."""
        self.cables -= {"board"}
        self.cut = True
        self.alive = bool(self.cables or self.has_power)
        self.sb.flash.dead = not self.alive

    def plugs_in_again(self):
        self.sb.flash.dead, self.sb.flash.cut_in, self.cut = False, None, False
        self.cables |= {"board"}
        if not self.alive:
            self.sb.reset(1)
        return ""

    def leaves_one_supply(self):
        self.power(False)
        self.cables = frozenset({"board"})
        self.sb.reset(1)
        return ""

    def usb(self, prompt):
        self.cut, self.cables = False, frozenset({"board", "servo"} if "Both USB cables" in prompt else {"board"})

    def swap(self, servo):
        self.he_did_it = True
        old = super().swap(servo)
        self.he_did_it = False
        return old

    def answer(self, prompt=""):
        self.watch.look(self.clock.now_us)      # what happened until now was said by the question before this one
        said = self.acts(prompt)
        self.watch.answered(prompt)
        return said

    def acts(self, prompt):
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

    def passes(self, us):
        """Time goes by while he reads: the board works on, when the servos are its."""
        (self.clock if isinstance(self.sb.bus, NoBus) else self.sb).advance(us)

    def lie(self):
        for sid, tick in zip(range(1, 7), LAID_DOWN):
            if not self.bus.torque(sid):
                self.bus.force_present(sid, tick)

    def reads(self, prompt):
        """What he does with a prompt; None: he does not know it."""
        table = (
            (" and Enter when that is so ", lambda: self.prepares(prompt)),
            ("on the scale", lambda: f"{self.grams}"), ("What else you weighed", lambda: "base 410 g"),
            ("Has the 12 V stayed on", lambda: "y" if self.has_power and self.plugged and not self.cut else "n"), ("servo answers", lambda: self.power(True) or ""),
            ("one USB cable is in, the one in the ESP32 socket", lambda: ""), ("Is it out? Wait 3 s", self.plugs_in_again),
            ("something else feeds it", self.leaves_one_supply),
            ("go starts it", lambda: "go"), ("The board needs the image", lambda: "flash"), ("next goes on with the next step", lambda: "next"),
            ("number 6 in the claw's place", lambda: self.the_spare(prompt)),
            ("by hand to about half", lambda: self.bus.force_present(6, 2560) or ""), ("(RL) angle", lambda: "45"), ("(LF) angle", lambda: "42,6"),
            ("by caliper", lambda: "50,4"), ("ONE loose servo alone", lambda: "servo"), ("move the arm by hand", lambda: ""),
            ("Did the arm knock", lambda: "n"), ("is that its hard stop", lambda: "y"),
            ("The meter's 12 V input current", lambda: "4,1"), ("rated current", lambda: "10"), ("temperature rise", lambda: "12"),
            ("wait 5 seconds, switch it on", self.off_and_on), ("Set the padded fixture", lambda: self.in_the_way(int(prompt.split("joint ")[1][0]), 130)),
            ("+180° stop", lambda: self.to_its_stop(prompt)), ("Turn the joint back", self.back_from_its_stop),
            ("The lever", lambda: "62"), ("The contact area", lambda: "100"), ("Claw: the arm stands at HOME", lambda: self.in_the_way(6, -120)),
            ("peak in newtons", self.pinched), ("type its level", lambda: "31,5"),
            ("Press Enter when it rests", lambda: self.lay_as_told(prompt)),
            ("Did the arm touch the tower kit", lambda: "n"), ("Move the slide switch SW1", lambda: self.hand(prompt)),
            ("Lay the ", lambda: self.lie() or ""),
            ("(y/n)", lambda: self.hand(prompt)), ("Which", lambda: self.hand(prompt)), ("Enter", lambda: self.hand(prompt)),
        )
        word = keyboard.WORD.search(prompt)
        for words, does in table:
            if words in prompt:
                return does() or (word.group(1) if word else "")
        return None

    def prepares(self, prompt):
        """What his hands do before a step (``lib/before.py``): the thing whose words these are, and nothing else."""
        word = keyboard.WORD.search(prompt).group(1)
        if self.stands() and (word != "off" or "first a hand under its forearm" not in prompt):
            raise Lost(f"his hands to the plugs beside an arm under power: {prompt}")
        if word in self.forgets:
            return word
        grams = re.fullmatch(r"(\d+)g", word)
        {"off": lambda: self.power(False), "12v": lambda: self.power(True) or self.lie(), "free": lambda: self.unplugs(),
         "usb": lambda: self.usb(prompt), "arm": lambda: self.plugs(None), "3215": lambda: self.plugs("STS3215"),
         "3250": lambda: self.plugs("STS3250"), "set-up": lambda: self.switch(sitting.USB), "esp32": lambda: self.switch(sitting.ESP32),
         "clear": self.clear, "empty": lambda: setattr(self.bus, "payload_g", 0.0)}.get(
             word, lambda: setattr(self.bus, "payload_g", float(grams.group(1))) if grams else None)()
        return word

    def clear(self):
        """What stood in the arm's way is away."""
        if self.gauge is not None:
            self.gauge.remove()
            self.gauge = None

    def a_loose(self, model):
        return self.kept.setdefault(f"loose-{model}", fs.factory_servo(1, fs.V1_MODELS[1 if model == "STS3250" else 0], raw=2000))

    def plugs(self, loose):
        if self.has_power:
            raise Lost("a servo cable moved under power")
        self.plugged, self.loose = True, loose and self.a_loose(loose)

    def unplugs(self):
        self.cut, self.plugged, self.loose = True, False, None

    def stands(self):
        return self.has_power and any(self.bus.torque(sid) for sid in range(1, 7))

    def switch(self, where):
        if self.stands():
            raise Lost("SW1 beside an arm under power")
        self.at = where
        self.sw1(where == sitting.USB)
        return ""

    def turns(self, joint, ticks=230):
        """He turns the joint he hears, the way it says, for a second and a half: what the reading does is the servo's own."""
        for k in range(1, 11):
            self.plan.append((self.clock.now_us + 600_000 + k * 150_000, lambda: self.bus.move_by(joint, ticks // 10)))

    def the_spare(self, prompt):
        """The loose STS3215 as the step before left it: with the number it was given."""
        self.wrong = self.kept.get("loose-STS3215") or self.wrong
        self.wrong.p = 2635.0
        return self.hand(prompt)

    def off_and_on(self):
        self.power(False)
        self.clock.advance(5_000_000)
        self.power(True)
        return ""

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
                "cpu": "t", "ram_gb": 8.0, "power": "mains", "gauge": "a gauge", "authority_key": "the provisioning key", "records_dir": records_dir, "versions": dict(VERSIONS), "hashes": {},
                "grounds": {"p7": GROUND}}

    def sit(self, number, records_dir):
        """The runner's exit code. He comes to a table where nothing is plugged in: it is his own hands that change that, by the runner's words."""
        self.sits = True
        self.power(False)
        self.unplugs()
        self.lie()
        self.runner = sitting.Runner(number, self.rig_words(records_dir), ask=self.hands.ask, say=self.said.append, start=self.start,
                                     board=lambda: {"fw_version": VERSIONS[self.image], "git_sha": bytes.fromhex(self.commit)})
        with mock.patch.object(sitting, "PROD_IMAGE", self.updates()[0]):
            code = self.runner.run()
        self.case.assertEqual(unlisted("\n".join(self.said)), [], "said of the arm, and in no program's list of sentences")
        return code


def seed(case, folder, *, third=False):
    """The records the later sittings' steps wait for, as a day before left them: only that they are there, not what they measured
    (``SEEDED``: the values that rest on them alone). ``third``: sitting 3's too."""
    args = case.args(records_dir=folder)
    record.write_record("B9", b9.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None, parameters={"servos": "arm"},
                        summary={"servos": {str(s.id): b9.named(s.reg[:87]) for s in its_arm().servos}}, proposed_bar={}, verdict="no_bar",
                        records_dir=folder)

    def write(gate, summary, verdict="pass", image=None, **parameters):
        record.write_record(gate, sitting.__file__, started_at="2026-12-23T00:00:00Z", rig=record.rig(args), firmware=None,
                            parameters=dict(parameters, **({} if image is None else {"image": VERSIONS[image], "git_sha": COMMIT})), summary=summary, proposed_bar={},
                            verdict=verdict, records_dir=folder)

    def done(gate, cases, image, **parameters):
        write(gate, {"cases": {c: {"failures": []} for c in cases}, "not_run": {}}, image=image, **parameters)
    write("C0", {"arm_g": 940.0})
    write("SHOULDER", SHOULDER, "no_bar")
    for gate in ("VR1", "VR3", "PULL-IN"):
        write(gate, {})
    write("B1", {}, image="diag")
    write("VR4", {"stopped_by": None}, "no_bar")
    done("HIL", sitting.LIMP_ITEMS, "prod")
    home = rg.HOLD_POSES["home"]
    write("RG-H1", {"held_s": 7200.0, "whole": loads_of(home)}, part="both", hold_s=7200.0, payload_g=0.0, pose={"name": "home", "arm_rad": list(home)})
    if third:
        done("HIL", sitting.FIRST_ITEMS + sitting.OTHER_ITEMS, "prod")
    return write


SEEDED = {"JOINT_SIGNS", "STS_ACCEPTED_MODELS", "SEED_SPEED_STEPS", "BOOT_POSITION_TOLERANCE_TICKS", "RESTART_S", "BP_BUS_REPLY_MARGIN_US",
          "BP_PROBE_TIMEOUT_US", "BUS_BAUD", "HOME_JOINTS_RAD", "HEALTH_WARN_TEMP_C"}

__all__ = ["Lost", "SEEDED", "Table", "VERSIONS", "seed"]
