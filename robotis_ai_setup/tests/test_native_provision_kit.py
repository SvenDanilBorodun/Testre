# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The page by which a kit is set up, and its last check (spec B, B11: ``native/bench/KIT-ASSEMBLY.md``, ``vr_checks.py --kit``,
``flash_image.py --kit``). The page is not only read here, it is played: its steps are done in their order on a simulated HAT with its two
sockets, its switch and its 12 V, each command as it is printed. And every slip of the hand it warns of ends in a sentence that names it.
"""

from __future__ import annotations

import contextlib
import glob
import io
import itertools
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "bench"), os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
import reference_paths  # noqa: E402
from edubotics_armlink import discovery  # noqa: E402
from edubotics_armlink.transport import LINK_BAUD  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_devboard import driver_harness as dh  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import softflash as F  # noqa: E402
from edubotics_devboard.usb_world import World  # noqa: E402
from native_bench_rig import NoBus  # noqa: E402
from test_native_provision_leader import FOLLOWER, JIG_RAW, load_tool  # noqa: E402

import flash_image  # noqa: E402
import vr_checks  # noqa: E402
from lib import before, record  # noqa: E402

PAGE = os.path.join(_REPO, "native", "bench", "KIT-ASSEMBLY.md")
PROGRAM = os.path.basename(reference_paths.PROVISION_TOOL)
ESP32, SERVO = "COM5", "COM6"
STANDS = re.compile(r"^12 V: (on|off) · USB cable: (servo socket|ESP32 socket|both sockets|none) · SW1: (USB|ESP32)$", re.M)
SOCKETS = {"servo socket": {SERVO}, "ESP32 socket": {ESP32}, "both sockets": {ESP32, SERVO}, "none": set()}
KEYED = {"key_kind": "release", "key": "ab" * 32, "repro": "identical", "map_check": "pass", "key_check": "pass"}


class Taken(Exception):
    """The command line was understood, and the work would begin."""


def page():
    with open(PAGE, encoding="utf-8") as fh:
        return fh.read()


def steps():
    """[(heading, (12 V on, the sockets with a cable, SW1), [commands], text)] of the kit's own part."""
    kit = page().split("\n---\n")[0]
    out = []
    for part in re.split(r"^## ", kit, flags=re.M)[1:]:
        (stands,) = STANDS.findall(part)
        blocks = re.findall(r"^```\n(.*?)^```$", part, re.M | re.S)
        out.append((part.splitlines()[0], (stands[0] == "on", SOCKETS[stands[1]], stands[2]), [line for b in blocks for line in b.splitlines()], part))
    return out


class Hat:
    """A kit on the table: a new HAT, six new servos, a computer. ``stands`` is what the hands do."""

    def __init__(self, case):
        hostbuild.need_compiler(case)
        self.case = case
        self.clock = fs.SimClock()
        self.arm = fs.SimBus(self.clock)                # screwed together: nothing hangs on it before step 2
        self.loose = [fs.SimBus(self.clock) for _sid in FOLLOWER]                # every new servo has the number 1
        for index, bus in enumerate(self.loose):
            bus.add_servo(fs.factory_servo(1, fs.V1_MODELS[index], raw=JIG_RAW[index]))
        self.sb, self.flashed = None, []
        self.power, self.cables, self.sw1, self.others = False, set(), "USB", {}
        folder = tempfile.TemporaryDirectory()
        case.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.images = os.path.join(self.folder, "images")
        self.records = os.path.join(self.folder, "records")
        self.boards = []
        case.addCleanup(lambda: [sb.close() for sb in self.boards])
        self.flash("shop")
        self.image()

    def flash(self, name):
        """What is on the chip; the shop's program answers nothing of ours."""
        self.on_the_chip = name
        variant = G.VARIANT_BENCH if name.startswith("bench") else G.VARIANT_PROD
        self.sb = S.SoftBoard(NoBus(self.arm), variant=variant, flash=F.SoftFlash(F.make_image(1, variant=variant)))
        self.boards.append(self.sb)
        self.wire()

    def image(self, **about):
        """``images/prod`` as ``images.sh`` leaves it, of the very build the simulated board runs."""
        ack = self.sb.host().hello()
        files = {"bootloader.bin": b"b", "partition_table.bin": b"p", "app.bin": b"a"}
        os.makedirs(os.path.join(self.images, "prod"), exist_ok=True)
        for name, data in files.items():
            with open(os.path.join(self.images, "prod", name), "wb") as fh:
                fh.write(data)
        with open(os.path.join(self.images, "prod", "flash_args"), "w", encoding="utf-8") as fh:
            fh.write("--flash_mode dio\n0x1000 bootloader.bin\n0x10000 partition_table.bin\n0x20000 app.bin\n")
        manifest = {"variant": "prod", "fw_version": ack["fw_version"], "commit": bytes(ack["git_sha"]).hex(), "build_number": ack["build_number"],
                    **dict(zip(flash_image.HASHES, (record.sha256_bytes(files[n]) for n in ("app.bin", "bootloader.bin", "partition_table.bin")))),
                    **KEYED, **about}
        with open(os.path.join(self.images, "prod", flash_image.MANIFEST), "w", encoding="utf-8") as fh:
            json.dump(manifest, fh)

    def stands(self, power, cables, sw1):
        if power != self.power:
            for bus in (self.arm, *self.loose):
                for servo in bus.servos:
                    bus.set_silent(servo.id, not power)
                if not power:
                    bus.brown_out()
        self.power, self.cables, self.sw1 = power, set(cables), sw1
        self.wire()
        self.sb.advance(1_500_000)                       # the board looks at its servos again every second

    def screws_together(self):
        for bus in self.loose:
            self.arm.add_servo(bus.servos[0])

    def wire(self):
        self.sb.bus = self.arm if self.sw1 == "ESP32" else NoBus(self.arm)

    def world(self, on_the_bus):
        world = World()
        if ESP32 in self.cables:
            if self.on_the_chip == "shop":
                world.add_silent(ESP32)
            else:
                world.add_board(ESP32, self.sb)
        if SERVO in self.cables:
            if self.sw1 == "USB":
                world.add_adapter(SERVO, on_the_bus)
            else:
                world.add_silent(SERVO)
        for name, bus in self.others.items():
            world.add_adapter(name, bus)
        return world

    # ── the computer ──────────────────────────────────────────────────────
    def types(self, line, on_the_bus=None):
        """One printed command, run: (exit code, what the screen says). ``on_the_bus``: the one loose servo that hangs there, not the arm."""
        python, program, *argv = shlex.split(line)
        self.case.assertEqual(python, "python")
        world = self.world(on_the_bus or self.arm)
        said = io.StringIO()
        run = {"tools": self.provisions, "native": self.bench}[program.split("/")[0]]
        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said), mock.patch.object(discovery, "list_usb_ports", world.ports), \
                mock.patch.object(discovery, "open_serial", lambda device, baud, _clock: world.open(device, baud)):
            try:
                code = run(os.path.basename(program), argv, world)
            except SystemExit as stopped:
                code = stopped.code
            except KeyError as gone:                       # the simulated computer has no such port
                self.case.fail(f"a traceback: no port {gone}")
        return code, said.getvalue() + (code if isinstance(code, str) else "")

    def provisions(self, program, argv, world):
        self.case.assertEqual(program, PROGRAM)
        tool = load_tool("_b11_page")
        clock = types.SimpleNamespace(monotonic=lambda: world.clock.now_us / 1e6, sleep=world.clock.sleep, strftime=lambda *a: "now", gmtime=lambda: None)
        fb = dh.load_bus(clock)
        opened = fb.FeetechBus

        def serial(port, baud, timeout):
            if port not in world.devices:
                raise OSError(f"could not open port '{port}'")
            wire = world.open(port, baud).port
            wire.timeout = timeout
            return wire
        fb.FeetechBus = lambda port, timeout_s: opened(port, timeout_s=timeout_s, serial_factory=serial)
        with mock.patch.object(tool, "fb", fb), mock.patch.dict(os.environ, {"SUPABASE_URL": ""}):
            return tool.main([*argv, *([] if argv[0] == "assign-id" else ["--out", os.path.join(self.folder, "arms")])])

    def bench(self, program, argv, world):
        if program == "flash_image.py":
            asks = {"runner": lambda command, **kw: self.esptool(command, world), "opener": lambda: world.open(argv[argv.index("--port") + 1], LINK_BAUD)}
            with mock.patch.dict(flash_image.flash.__kwdefaults__, asks), mock.patch.object(flash_image, "asked", self.asked):
                return flash_image.main([*argv, "--images", self.images])
        self.case.assertEqual(program, "vr_checks.py")
        with mock.patch.object(vr_checks, "discovery", types.SimpleNamespace(discover=lambda: discovery.discover(clock=world.clock))):
            return vr_checks.main([*argv, "--images", self.images, "--records-dir", self.records])

    def esptool(self, command, world):
        """The chip answers in its own socket and nowhere else, wherever SW1 stands."""
        port = command[command.index("--port") + 1]
        if port not in world.devices or port != ESP32:
            return subprocess.CompletedProcess(command, 2)
        self.flashed.append(command[command.index("--port") + 2:][-1] if "erase-flash" not in command else "erase")
        if "write-flash" in command:
            self.flash("prod")
        return subprocess.CompletedProcess(command, 0)

    def asked(self, opener, within_s=0):
        try:
            opener().close()
        except (KeyError, OSError):
            return None
        return None if self.on_the_chip == "shop" else dict(self.sb.host().hello(), on=())

    def record(self):
        folders = sorted(glob.glob(os.path.join(self.records, "KIT-ASSEMBLY-*")))
        for folder in folders:
            self.case.assertEqual(record.verify_record_folder(folder), [])
        return [record.read_record(folder) for folder in folders]


class KitAssembly(unittest.TestCase):
    def test_runbook_names_every_step(self):
        """Acceptance 7, in the order in which it is done."""
        text = page()
        at = [text.index(words) for words in (
            "assign-id --port COM6", "into the jig", f"{PROGRAM} --arm v1 --port COM6", "The cable moves to the other socket",
            "flash_image.py prod --port COM5 --erase --kit", "BUILD-MANIFEST.json` names", "SW1 to `ESP32`, all the way", "--kit --arm-serial", "A drop of glue",
            "The same look again, after the glue")]
        self.assertEqual(at, sorted(at))
        for words in ("SIGNED-MANIFEST.json", "write-flash 0x20000 edubotics-hat_a-prod-b<n>.bin", "`Bus Servo`: the one next to the yellow plug",
                      "`ESP32-USB`: the outer one, farther from the yellow plug", "native/firmware/keys/",
                      "round jack", "green screws", "RS485", "Raspberry Pi", "--transport board"):
            self.assertIn(words, text)
        for heading, _stands, _commands, part in steps():
            with self.subTest(step=heading):
                self.assertEqual(len(STANDS.findall(part)), 1, "every step says which socket, where SW1 stands, and the 12 V")

    def test_the_sockets_have_the_words_of_the_sittings(self):
        for name in ("ESP32_SOCKET", "SERVO_SOCKET"):
            self.assertEqual(getattr(vr_checks, name), getattr(before, name, getattr(vr_checks, name)))
            self.assertIn("yellow plug", getattr(vr_checks, name), "the print alone leads astray: it stands between the two")

    def test_plugs_and_the_switch_move_without_the_12_volts(self):
        before = (False, set(), "USB")
        for heading, stands, _commands, part in steps():
            with self.subTest(step=heading):
                if stands[1:] != before[1:]:
                    self.assertFalse(before[0] and stands[0], "the 12 V stay on while a plug moves")
                before = stands

    def test_the_page_played(self):
        hat = Hat(self)
        said = {}
        for heading, stands, commands, _part in steps():
            hat.stands(*stands)
            if heading[0] == "2":
                hat.screws_together()
            for line in commands:
                with self.subTest(step=heading, command=line):
                    loose = hat.loose[int(line[-1]) - 1] if heading[0] == "1" else None          # the one that becomes this joint's
                    code, screen = hat.types(line, loose)
                    self.assertEqual(code, 0, screen)
                    self.assertNotIn("[WARNUNG]", screen, "the servos that the page names for these joints")
                    said[heading[0]] = said.get(heading[0], "") + screen
        self.assertEqual(list(said), ["1", "3", "4", "5", "7"])
        self.assertEqual(re.findall(r"\[OK\] Der Servo mit der ID 1 hat jetzt die ID (\d)\.", said["1"]), list("23456"))
        self.assertEqual([servo.id for servo in hat.arm.servos], list(FOLLOWER))
        self.assertIn("[OK] Provisionierung abgeschlossen", said["3"])
        self.assertIn(f"{flash_image.manifest('prod', hat.images)['fw_version']} runs on the board", said["4"])
        self.assertEqual(hat.flashed, ["erase", "@flash_args"])
        for step in "57":
            self.assertIn("V1-0002 is whole", said[step])
        first, last = hat.record()
        self.assertEqual((last["verdict_by_script"], last["rig"]["arm_serial"], last["firmware"]["variant"]), ("pass", "V1-0002", "prod"))
        self.assertEqual(last["firmware"]["build_number"], flash_image.manifest("prod", hat.images)["build_number"])
        self.assertEqual((last["summary"]["board_port"], last["summary"]["servo_socket"], last["summary"]["probe"]), (ESP32, "silent", "ok"))
        self.assertEqual([hat.arm.servo(sid).peek(48, 2) for sid in FOLLOWER], [800] * 5 + [150], "the 12 V were off after step 3")
        for sentence in re.findall(r"You should see `([^`]*)`", "".join(part for *_rest, part in steps())):
            words = sentence.strip("….").replace("b…-prod ", "")             # the simulated board's version ends otherwise
            self.assertTrue(any(words in text for text in said.values()), sentence)

    def test_the_swaps_commands_are_the_tools(self):
        """The second part, for the kit of later: what it prints is what the tool takes."""
        tool, lines = load_tool("_b11_swap"), re.findall(r"python tools/\S+ ([^`\n]*)", page().split("\n---\n")[1])
        self.assertEqual(len(lines), 2)
        for line in lines:
            argv = shlex.split(line, posix=False)
            with self.subTest(argv=argv), mock.patch.object(tool, "_refuse_the_key", side_effect=Taken), \
                    mock.patch.object(tool.fb, "FeetechBus", side_effect=Taken), self.assertRaises(Taken):
                tool.main(argv)
        self.assertIn("--transport board", lines[1])
        self.assertIn("joint 1 keeps the 1 it has: no command", page().split("\n---\n")[1], "the tool refuses --from 1 --to 1, and nobody has to find that out")


class TheSlips(unittest.TestCase):
    """25 December: a cable in the wrong socket was taken for a dead board."""

    COMMANDS = {heading[0]: commands[0] for heading, _stands, commands, _part in steps() if commands}

    def set_up(self, upto=7):
        """The kit after step ``upto``."""
        hat = Hat(self)
        for heading, stands, commands, _part in steps():
            if int(heading[0]) > upto:
                break
            hat.stands(*stands)
            if heading[0] == "2":
                hat.screws_together()
            for line in commands if heading[0] in "134" else ():
                self.assertEqual(hat.types(line, hat.loose[int(line[-1]) - 1] if heading[0] == "1" else None)[0], 0)
        return hat

    def types(self, hat, step, *words):
        code, said = hat.types(self.COMMANDS[step])
        self.assertNotEqual(code, 0, said)
        self.assertNotIn("Traceback", said)
        for word in words:
            self.assertIn(word, said)
        return said

    def test_step_1(self):
        hat = Hat(self)
        for name, stands in (("the other socket, by its number", (True, {ESP32, SERVO}, "ESP32")), ("no 12 V", (False, {SERVO}, "USB")), ("no cable", (True, set(), "USB"))):
            with self.subTest(slip=name):
                hat.stands(*stands)
                code, said = hat.types(self.COMMANDS["1"], hat.loose[1])
                self.assertTrue(str(code).startswith("[FEHLER]"), (code, said))
                self.assertIn("COM6" if not stands[1] else "Bus Servo“: die neben dem gelben Stecker", said)
        self.assertEqual(hat.loose[1].write_log, [])

    def test_a_wrong_servo_in_the_shoulder(self):
        """The two kinds look alike: an STS3215 was given the number 2."""
        hat = Hat(self)
        hat.loose[1], hat.loose[3] = hat.loose[3], hat.loose[1]
        for heading, stands, commands, _part in steps()[:3]:
            hat.stands(*stands)
            if heading[0] == "2":
                hat.screws_together()
            for line in commands:
                code, said = hat.types(line, hat.loose[int(line[-1]) - 1] if heading[0] == "1" else None)
                self.assertEqual(code, 0, said)
        self.assertIn("[WARNUNG] Servo 2 ist ein STS3215", said)
        self.assertIn("[WARNUNG] Servo 2 ist ein STS3215", page())
        for now, right in ((2, 4), (4, 2)):              # as the page says: each alone, from the number it has now
            alone = fs.SimBus(hat.clock)
            alone.add_servo(hat.loose[now - 1].servos[0])
            code, said = hat.types(f"python tools/{PROGRAM} assign-id --port COM6 --from {now} --to {right}", alone)
            self.assertEqual(code, 0, said)
        code, said = hat.types(self.COMMANDS["3"])
        self.assertEqual(code, 0, said)
        self.assertNotIn("[WARNUNG]", said)
        tool = load_tool("_b11_models")
        self.assertEqual(tool.DESIGN_MODELS, tuple(vr_checks.design_models(tool.fb).values()), "the bench's own check of the joints")

    def test_step_3(self):
        hat = self.set_up(2)
        for name, stands in (("the other socket, by its number", (True, {ESP32, SERVO}, "ESP32")), ("SW1 over already", (True, {SERVO}, "ESP32")),
                             ("no 12 V", (False, {SERVO}, "USB"))):
            with self.subTest(slip=name):
                hat.stands(*stands)
                self.types(hat, "3", "Servo 1", "12-V", "Bus Servo", "SW1")
        self.assertEqual(hat.arm.write_log, [])
        hat.stands(True, {SERVO}, "USB")
        self.assertEqual(hat.types(self.COMMANDS["3"])[0], 0)

    def test_step_4(self):
        hat = Hat(self)
        hat.stands(False, {SERVO}, "USB")
        self.types(hat, "4", "STOPPED", "ESP32")
        self.assertEqual(hat.on_the_chip, "shop")

    def test_step_5(self):
        """Every combination of the 12 V, the cables and SW1 but the right one."""
        hat = self.set_up(4)
        right = (True, frozenset({ESP32, SERVO}), "ESP32")
        seen = {}
        for power, cables, sw1 in itertools.product((True, False), (frozenset(), frozenset({SERVO}), frozenset({ESP32}), frozenset({ESP32, SERVO})), ("ESP32", "USB")):
            if (power, cables, sw1) == right:
                continue
            with self.subTest(power=power, cables=sorted(cables), sw1=sw1):
                hat.stands(power, cables, sw1)
                said = self.types(hat, "5", "NOT YET: ")
                seen[power, cables, sw1] = said
                if cables == {SERVO} and sw1 == "ESP32":
                    self.assertIn("printed ESP32-USB", said)
                    self.assertIn("no dead board", said)
                if ESP32 in cables and not power:
                    self.assertIn("12 V", said)
                if sw1 == "USB" and power and SERVO in cables:
                    self.assertIn("SW1 is still pushed to USB", said)
                if (power, cables, sw1) == (True, {ESP32}, "ESP32"):
                    self.assertIn("printed Bus Servo", said)
                if not cables:
                    self.assertIn("printed ESP32-USB", said)
        self.assertEqual(len(seen), 15)
        self.assertEqual(hat.record(), [], "nothing is recorded of a kit that is not whole")
        hat.stands(*right)
        self.assertEqual(hat.types(self.COMMANDS["5"])[0], 0)
        self.assertEqual(len(hat.record()), 1)

    def test_what_is_not_the_kit_he_thinks(self):
        """An arm that was never provisioned or lost a value, another firmware, a second arm, the app beside it."""
        right = (True, {ESP32, SERVO}, "ESP32")

        def value(hat):
            hat.arm.servo(6).poke(16, 1000, 2)
            hat.stands(*right)

        def second(hat):
            hat.others["COM9"] = fs.v1_arm(clock=hat.clock)

        def leader(hat):
            hat.others["COM9"] = fs.leader_arm(state="provisioned", present=(2048,) * 6, clock=hat.clock)

        def app(hat):
            real = hat.world

            def busy(bus):
                world = real(bus)
                world.devices[ESP32].busy = True
                return world
            hat.world = busy
        for name, does, words in (
                ("a value", value, ("max_torque", "servo 6, register 16: 1000 instead of 150", "Provision")),
                ("another build", lambda hat: hat.image(fw_version="b9-prod"), ("not b9-prod", "flash")),
                ("another commit", lambda hat: hat.image(commit="cd" * 20), ("cdcdcdcdcdcd", "flash")),
                ("a bench image", lambda hat: (hat.flash("bench-50"), hat.stands(*right)), ("image of the bench",)),
                ("a second arm", second, ("only this kit's",)), ("a leader", leader, ("only this kit's",)), ("the app", app, ("close the app",))):
            with self.subTest(case=name):
                hat = self.set_up(5)
                does(hat)
                self.types(hat, "5", "NOT YET: ", *words)
                self.assertEqual(hat.record(), [])

    def test_an_image_without_the_owners_keys_stays_off_a_kit(self):
        """And nothing is wrong with the board; the bench's own arm may run it."""
        for about, words in (({"key_kind": "scratch"}, ("PUBLIC", "native/KEYS.md", "without --kit")), ({"key_kind": "bench"}, ("PUBLIC",)),
                             ({"variant": "bench"}, ("bench image",)), ({"repro": "different"}, ("repro different",)),
                             ({"map_check": "not_checked"}, ("map_check not_checked",)), ({"key_check": "fail"}, ("key_check fail",)),
                             ({"commit": "ab" * 20 + "-dirty"}, ("changed files",))):
            with self.subTest(image=about):
                hat = Hat(self)
                hat.stands(False, {ESP32}, "USB")
                hat.image(**about)
                self.types(hat, "4", "STOPPED", "Nothing is wrong with the board", *words)
                self.assertEqual((hat.flashed, hat.on_the_chip), ([], "shop"))
                if "key_kind" in about:
                    code, said = hat.types(self.COMMANDS["4"].replace(" --kit", ""))
                    self.assertEqual((code, hat.flashed), (0, ["erase", "@flash_args"]), said)
                hat.stands(True, {ESP32, SERVO}, "ESP32")
                self.types(hat, "5", "NOT YET: ", "Nothing is wrong with the board", *words)

    def test_ctrl_c_and_the_bench_flag(self):
        with mock.patch.object(discovery, "discover", side_effect=KeyboardInterrupt), mock.patch.object(vr_checks.flash_image, "manifest", lambda *_a: dict(KEYED, variant="prod", commit="ab" * 20)), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(vr_checks.main(["--bench", "--kit", "--arm-serial", "V1-0002", "--records-dir", tempfile.gettempdir()]), 130)
        self.assertIn("Stopped by Ctrl+C. This program switched nothing on.", said.getvalue())
        with mock.patch.object(discovery, "discover", side_effect=AssertionError("looked")), self.assertRaises(SystemExit):
            vr_checks.main(["--kit", "--arm-serial", "V1-0002"])


class ThePilotAfterIt(unittest.TestCase):
    def test_no_pilot_is_signed_that_a_kit_would_refuse(self):
        """A board takes only a higher number than the one it runs, so the kits' records count beside the releases."""
        from test_native_hat_a_signing import BENCH, _PilotTree, bench_record  # noqa: PLC0415

        for build, refused in ((6, False), (7, True), (8, True)):
            with self.subTest(kit=build):
                tree = _PilotTree(self)
                rig = bench_record.rig(types.SimpleNamespace(arm_serial="V1-0002", supply="t", pc_model="t", os_build="t", cpu="t", ram_gb=8, power="mains"))
                bench_record.write_record(
                    "KIT-ASSEMBLY", os.path.join(_REPO, BENCH, "vr_checks.py"), started_at="2027-01-05T00:00:00Z", rig=rig, parameters={}, summary={},
                    firmware={"variant": "prod", "build_number": build, "sha256": ""}, proposed_bar={}, verdict="pass", raw_tables={},
                    records_dir=os.path.join(tree.repo, "native", "bench", "records", "phase1"))
                done = tree.sign()
                self.assertEqual(done.returncode, 3 if refused else 0, done.stderr)
                self.assertEqual(f"a kit was set up with (b{build})" in done.stderr, refused, done.stderr)


if __name__ == "__main__":
    unittest.main()
