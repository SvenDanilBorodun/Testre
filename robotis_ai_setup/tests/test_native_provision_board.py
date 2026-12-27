# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The provisioning tool's ``--transport board``: one servo swapped on an assembled kit, as typed at the bench (spec B, B11
acceptance 5 to 7). ``main`` runs whole, against the soft board behind a simulated USB port; ``openssl`` is a stub that
signs with the key the rig made in memory, and the path it is given leads to a file nobody can read.

What the passthrough lets through is ``test_native_passthrough.py``'s; the kit's page and its check are
``test_native_provision_kit.py``'s.
"""

from __future__ import annotations

import builtins
import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "armlink"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import discovery, transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto import codes  # noqa: E402
from edubotics_boardproto import passthrough_client as pc  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softflash as F  # noqa: E402
from edubotics_devboard.update_rig import UpdateRig  # noqa: E402
from edubotics_devboard.usb_world import World  # noqa: E402
from test_native_provision_leader import FOLLOWER, JIG_RAW, STS3215, TOOL, At, load_tool, on_sim, writes  # noqa: E402

PORT = "COM5"                    # the ESP32 socket (printed ESP32-USB)
CLOSING_DE = "Bitte die 12 V einmal aus- und wieder einschalten"
JIG_DE = "im Jig belassen"
JIG_LOOK = 6 * 2 + 5             # each servo's window, and where the five old ones stand


class Killed(BaseException):
    """The tool's process is gone: nothing of it runs any more."""


def jigged(swapped=(4,), commit_ms=200, model=None):
    """An arm in the jig whose servos ``swapped`` are new (with their id), the others as the tool left them."""
    bus = fs.SimBus(fs.SimClock(), eeprom_commit_ms=commit_ms)
    for index, sid in enumerate(FOLLOWER):
        bus.add_servo(fs.factory_servo(sid, model or fs.V1_MODELS[index], raw=JIG_RAW[index]) if sid in swapped else
                      fs.provisioned_servo(sid, index, present=2048))
    return bus


class OnThePacket(fs.Rule):
    """``does(sim)`` just before the servos hear the tool's ``n``-th packet (0: its first PING). ``heard()``: how many of the
    tool's packets came so far; a board asks its servos questions of its own (None: over the adapter all are the tool's)."""

    def __init__(self, n, does, heard=None):
        self.n, self.does, self.i, self.heard = n, does, 0, heard

    def on_packet(self, sim, pkt):
        self.i = self.i + 1 if self.heard is None else self.heard()
        if self.i > self.n and self.does is not None:
            does, self.does = self.does, None
            does(sim)
        return False


class Counts(fs.Rule):
    """How many packets the bus heard."""
    n = 0

    def on_packet(self, sim, pkt):
        self.n += 1
        return False


class Pc(World):
    def open_serial(self, port, baudrate=transport.LINK_BAUD, clock=None):
        return self.open(port, baudrate)


class Bench:
    """The bench PC, one kit on it, and the tool as a process with an ``openssl`` beside it."""

    def __init__(self, case, arm=None, **board):
        hostbuild.need_compiler(case)
        self.rig = UpdateRig(arm if arm is not None else jigged(), **board)
        case.addCleanup(self.rig.close)
        self.bus, self.sb = self.rig.bus, self.rig.sb
        self.world = Pc()
        self.world.add_board(PORT, self.sb)
        folder = tempfile.TemporaryDirectory()
        case.addCleanup(folder.cleanup)
        self.out = os.path.join(folder.name, "records")
        self.key = os.path.join(folder.name, "medium", "authority.pem")
        os.makedirs(os.path.dirname(self.key))
        with open(self.key, "w", encoding="ascii") as fh:
            fh.write("no key: nobody but openssl may look into this file\n")
        self.asked, self.signs, self.passphrase_s, self.opened = [], self.rig.authority, 1.0, []

    # ── openssl ────────────────────────────────────────────────────────────
    def openssl(self, argv, **kw):
        from cryptography.hazmat.primitives import hashes  # noqa: PLC0415
        from cryptography.hazmat.primitives.asymmetric import ec  # noqa: PLC0415

        self.asked.append(list(argv))
        with open(argv[-1], "rb") as fh:
            self.message = fh.read()
        self.world.clock.sleep(self.passphrase_s)
        words = f"Could not open {self.key}: bad decrypt" if self.signs is None else f"Enter pass phrase for {self.key}:"
        if not kw.get("capture_output") and kw.get("stderr") is None:
            print(words, file=sys.stderr)            # as the real one does, when nobody takes its words
        if self.signs is None:
            return subprocess.CompletedProcess(argv, 1, b"", words.encode())
        self.der = self.signs.sign(self.message, ec.ECDSA(hashes.SHA256()))
        return subprocess.CompletedProcess(argv, 0, self.der, words.encode())

    # ── the tool ───────────────────────────────────────────────────────────
    def run(self, *more, port=PORT, key=None, env=None, tool=None):
        """``main`` as typed: (exit code or the last sentence, everything on the screen)."""
        tool = tool or load_tool("_b11_board")
        said, opened = io.StringIO(), builtins.open

        def opens(file, *args, **kw):
            self.opened.append(str(file))
            return opened(file, *args, **kw)
        argv = ["--transport", "board", "--port", port, "--serial", "V1-0001", "--out", self.out,
                "--authority-key", key or self.key, *more]
        outside = {k: v for k, v in os.environ.items() if k not in ("CI", "GITHUB_ACTIONS", "SUPABASE_URL")}
        with mock.patch.dict(os.environ, {**outside, **(env or {})}, clear=True), \
                mock.patch.object(transport, "open_serial", self.world.open_serial), \
                mock.patch.object(subprocess, "run", self.openssl), \
                mock.patch.object(subprocess, "Popen", side_effect=AssertionError("another process")), \
                mock.patch.object(builtins, "open", opens), \
                contextlib.redirect_stdout(said), contextlib.redirect_stderr(said):
            try:
                code = tool.main(argv)
            except SystemExit as stopped:
                code = stopped.code
        return code, f"{said.getvalue()}{code if isinstance(code, str) else ''}"

    def at_packet(self, n, does):
        self.bus.add_rule(OnThePacket(n, does, lambda: len(self.packets())))

    def packets(self):
        """What the tool sent to the servos, in order."""
        return [bytes(f["pkt"]) for _t, name, f, _s in self.sb.host_frames if name == "PASSTHROUGH"]

    def record(self):
        path = os.path.join(self.out, "V1-0001.json")
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def discover(self):
        found = discovery.discover(ports=self.world.ports, opener=self.world.open, clock=self.world.clock)
        if found.follower is not None:
            found.follower.client.close()
        return found

    def wait(self, seconds):
        """The time passes, with nobody at the board."""
        self.world.clock.sleep(seconds)
        self.sb.advance(max(0, self.world.clock.now_us - self.sb.clock.now_us))


class BoardCase(unittest.TestCase):
    def bench(self, *args, **kw):
        return Bench(self, *args, **kw)

    def done(self, bench, got):
        code, said = got
        self.assertEqual(code, 0, said)
        self.assertEqual([sid for sid in FOLLOWER if bench.bus.torque(sid)], [])
        return said

    def stopped(self, bench, got, *words):
        """It ended in one German sentence, with no record."""
        code, said = got
        self.assertIsInstance(code, str, said)
        self.assertTrue(code.startswith("[FEHLER]"), code)
        self.assertNotIn("Traceback", said)
        self.assertNotIn(bench.key, said)
        for word in words:
            self.assertIn(word, code)
        self.assertIsNone(bench.record())
        return code


class BoardTransport(BoardCase):
    def test_provision_via_softboard_passthrough(self):
        """Acceptance 7: one factory servo in an assembled arm, an EEPROM that takes 200 ms; the same bytes as over the adapter."""
        bench = self.bench()
        self.assertEqual(bench.rig.state, "provision_fault")
        mark = len(bench.bus.write_log)
        said = self.done(bench, bench.run())
        self.assertEqual(said.rstrip().splitlines()[-1].count(CLOSING_DE), 1, said)

        adapter, tool = jigged(commit_ms=40), load_tool("_b11_adapter")
        with on_sim(tool, adapter) as bus, contextlib.redirect_stdout(io.StringIO()):
            record = tool.provision(bus, "V1-0001", (1,) * 6, tool.apply_arm_spec("v1"))
        first, rest = bench.packets()[:JIG_LOOK], bench.packets()[JIG_LOOK:]
        self.assertEqual({pkt[4] for pkt in first}, {fs.READ}, "one look at who was set up before: it writes nothing")
        self.assertEqual([p.hex() for p in rest], [p.raw.hex() for p in adapter.packets])
        self.assertEqual([(w.sid, w.addr, w.data.hex()) for w in bench.bus.write_log[mark:]], writes(adapter))
        self.assertEqual({w.sid for w in adapter.write_log if w.addr < 40}, {4}, "five servos had nothing to write but their Lock")
        kept = bench.record()
        for one in (kept, record):
            one.pop("provisioned_at")
        self.assertEqual(kept, record)

        self.assertEqual([f["host_kind"] for _t, n, f, _s in bench.sb.host_frames if n == "HELLO"][-1], G.HOST_KIND_PROVISIONING)
        self.assertEqual(max(f["timeout_ms"] for _t, n, f, _s in bench.sb.host_frames if n == "PASSTHROUGH"), 500)
        self.assertEqual([reason for _t, reason in bench.sb.resets], [3], "the board started again by itself")
        self.assertEqual(bench.world.open_now(), [], "and its port is free for the app")
        found = bench.discover()
        self.assertEqual((found.follower_code, found.follower.hello_ack["probe_code"]), ("ok", codes.PROBE_OK))
        self.assertEqual(bench.rig.sb.view()["state_name"], "limp")

    def test_the_new_servos_limit_holds_after_the_power_cycle_it_asks_for(self):
        """A servo copies its Max_Torque_Limit into RAM when its power comes: until then a new claw has the factory's 1000."""
        bench = self.bench(jigged((6,)))
        self.done(bench, bench.run())
        claw = bench.bus.servo(6)
        self.assertEqual((claw.peek(16, 2), claw.peek(48, 2)), (150, 1000))
        bench.bus.brown_out()
        self.assertEqual((claw.peek(16, 2), claw.peek(48, 2)), (150, 150))

    def test_a_numbered_servo_never_has_the_factorys_limit_in_the_arm(self):
        """``assign-id`` stores the limit with the number, and the servo is unplugged before it goes into the arm: so the new
        claw presses with its own 150 even when somebody starts the app before the 12 V were off."""
        for sid, limit in ((6, 150), (4, 800)):
            with self.subTest(joint=sid):
                new = self.numbered(fs.factory_servo(1, fs.V1_MODELS[sid - 1], raw=JIG_RAW[sid - 1]), sid)
                self.assertEqual((new.id, new.peek(16, 2)), (sid, limit))
                arm = jigged(())
                arm.servos[sid - 1] = new
                new.power_on()                               # in the arm, and the 12 V on
                bench = self.bench(arm)
                self.assertEqual(new.peek(48, 2), limit)
                self.done(bench, bench.run())
                self.assertEqual((new.peek(16, 2), new.peek(48, 2)), (limit, limit), "and the 12 V were not off since")

    def numbered(self, servo, new, rule=None):
        """``assign-id --from 1`` on the plain adapter, the servo alone on it."""
        adapter, tool = fs.SimBus(fs.SimClock()), load_tool("_b11_number")
        adapter.add_servo(servo)
        if rule is not None:
            adapter.add_rule(rule)
        with on_sim(tool, adapter) as bus, contextlib.redirect_stdout(io.StringIO()):
            tool.assign_id(bus, 1, new)
        self.assertEqual({w.sid for w in adapter.write_log if w.addr < 40}, {1}, "all of it before the number changes: a broken run begins again")
        return servo

    def test_no_number_without_its_limit(self):
        """Any one packet lost, garbled, or the supply gone before it: a sentence, or a servo that keeps both."""
        def build():
            return fs.factory_servo(1, fs.V1_MODELS[5], raw=2000)
        count = Counts()
        self.numbered(build(), 6, count)
        self.assertGreater(count.n, 30)
        ended = {"both": 0, "a sentence": 0}
        for kind in ("lost", "drop", "corrupt", "dip"):
            for n in range(count.n):
                servo = build()
                try:
                    self.numbered(servo, 6, At(n, kind))
                except SystemExit as stopped:
                    self.assertIn("[FEHLER]", str(stopped), (kind, n))
                    ended["a sentence"] += 1
                    continue
                servo.power_on()
                self.assertEqual((servo.id, servo.peek(16, 2), servo.peek(48, 2)), (6, 150, 150), (kind, n))
                ended["both"] += 1
        self.assertGreater(min(ended.values()), 10, ended)

    def test_an_end_that_nobody_confirms_costs_no_record(self):
        bench = self.bench()
        bench.sb.answer_late("PASSTHROUGH_END", None)
        said = self.done(bench, bench.run())
        self.assertIn("[WARNUNG] Die Steuerplatine hat das Ende nicht bestätigt", said)
        self.assertEqual(len(bench.record()["servos"]), 6)
        self.assertEqual(bench.world.open_now(), [])

    def test_a_dry_run_writes_nothing(self):
        bench = self.bench()
        code, said = bench.run("--dry-run")
        self.assertEqual(code, 0, said)
        self.assertEqual((bench.bus.write_log, bench.record()), ([], None))
        self.assertNotIn(CLOSING_DE, said)

    def test_the_passphrase_may_take_its_time_and_no_more_than_a_minute(self):
        """Nobody reads the board while openssl asks; a STATE comes a hundred times a second."""
        bench = self.bench()
        bench.passphrase_s = 50
        self.done(bench, bench.run())
        bench = self.bench()
        bench.passphrase_s = 61
        code = self.stopped(bench, bench.run(), "Minute")
        self.assertIn("noch einmal", code)
        self.assertEqual(bench.packets(), [])

    def test_the_jig_and_the_minute_are_said_before_the_question(self):
        bench = self.bench()
        asked = []
        real = bench.openssl
        bench.openssl = lambda argv, **kw: (asked.append(sys.stdout.getvalue()), real(argv, **kw))[1]
        self.done(bench, bench.run())
        self.assertIn("Jig", asked[0])
        self.assertIn("Minute", asked[0])


class TheJig(BoardCase):
    """A swap stores all six zeros anew. The five servos that were set up before know theirs: whoever left the arm beside its jig
    is asked before the first write, and an Enter alone writes nothing."""

    def beside(self, *joints, swapped=(4,)):
        """The hands were at the arm a moment ago, under a board that is on: what it read before that is over."""
        bench = self.bench(jigged(swapped))
        for sid, ticks in joints:
            bench.bus.servo(sid).p += ticks
        return bench

    def answers(self, bench, answer):
        """The run with ``answer`` typed at the question: what it ends with, and the questions with what stood on the screen before."""
        asked = []

        def types(question):
            asked.append((sys.stdout.getvalue(), question))
            self.assertEqual(bench.bus.write_log, [], "asked after a write")
            if isinstance(answer, str):
                return answer
            raise answer
        with mock.patch.object(builtins, "input", types):
            return bench.run(), asked

    def test_it_is_asked_before_anything_is_written(self):
        for name, sid, ticks, degrees in (("joint 2 hangs out of the jig", 2, 455, 40), ("the claw is a little open", 6, 114, 10),
                                          ("joint 1 stands beyond its window", 1, -1500, 132), ("joint 3 lies at its other end", 3, 2040, 179)):
            for answer in ("", "ja", KeyboardInterrupt(), EOFError()):
                with self.subTest(arm=name, answer=answer):
                    bench = self.beside((sid, ticks))
                    before = [bytes(servo.eeprom) for servo in bench.bus.servos]
                    got, asked = self.answers(bench, answer)
                    self.stopped(bench, got, "Jig")
                    ((screen, question),) = asked
                    (said,) = [line for line in screen.splitlines() if line.startswith("[WARNUNG]")]
                    self.assertIn(f"Servo {sid} um {degrees}°", said)
                    self.assertEqual(said.count("Servo"), 1, "only the one that is beside its zero")
                    self.assertIn("weiter", question)
                    self.assertEqual(bench.bus.write_log, [])
                    self.assertEqual([bytes(servo.eeprom) for servo in bench.bus.servos], before)
                    self.assertEqual([reason for _t, reason in bench.sb.resets], [3], "the board is given back")

    def test_every_old_servo_is_looked_at_whichever_is_new(self):
        """Beside a servo that answers late the board misses another one: it is no witness here."""
        for new in FOLLOWER:
            old = [sid for sid in FOLLOWER if sid != new]
            with self.subTest(new=new):
                _got, asked = self.answers(self.beside(*((sid, 100) for sid in old), swapped=(new,)), "")
                self.assertIn(", ".join(f"Servo {sid} um 9°" for sid in old) + ".", asked[0][0])

    def test_the_play_of_a_jig_and_the_new_servo_ask_nothing(self):
        """The new one stands anywhere: it has no zero yet."""
        for swapped in ((1,), (2,), (4,), (6,)):
            with self.subTest(swapped=swapped):
                bench = self.beside(*((sid, 30 if sid % 2 else -30) for sid in FOLLOWER if sid not in swapped), swapped=swapped)
                got, asked = self.answers(bench, AssertionError("asked"))
                self.assertNotIn("[WARNUNG]", self.done(bench, got))
                self.assertEqual(asked, [])

    def test_a_joint_that_was_mounted_anew_goes_on_by_a_word(self):
        bench = self.beside((2, 455))
        got, asked = self.answers(bench, " Weiter ")
        self.done(bench, got)
        self.assertEqual((len(asked), bench.bus.present(2)), (1, 2048))

    def test_a_dry_run_asks_nothing(self):
        bench = self.beside((2, 455))
        with mock.patch.object(builtins, "input", side_effect=AssertionError("asked")):
            code, said = bench.run("--dry-run")
        self.assertEqual((code, bench.bus.write_log), (0, []), said)


class Refusals(BoardCase):
    """Nothing is written, nothing is let go, and the sentence says what to do."""

    def untouched(self, bench, before=()):
        self.assertEqual(bench.packets(), [])
        self.assertEqual(bench.bus.write_log[len(before):], [])
        self.assertEqual(bench.world.open_now(), [])

    def test_an_arm_under_power(self):
        """The board holds it; or a servo was switched on behind the board's back; or some of the six are on."""
        def held(bench):
            bench.rig.heartbeat(50_000)
            self.assertEqual(bench.rig.do("ENERGISE"), "ok")

        def behind_its_back(bench):
            bench.bus.servo(3).poke_u16(40, 1)
        for name, does, on in (("held", held, list(FOLLOWER)), ("behind its back", behind_its_back, [3])):
            with self.subTest(arm=name):
                bench = self.bench(jigged(()))
                does(bench)
                before = list(bench.bus.write_log)
                self.stopped(bench, bench.run(), "unter Strom", "12 V", "Jig")
                self.untouched(bench, before)
                self.assertEqual([sid for sid in FOLLOWER if bench.bus.torque(sid)], on, "it lets nothing fall")
        mixed = jigged(())
        mixed.servo(2).poke_u16(40, 1)
        bench = self.bench(mixed)
        self.assertEqual(bench.rig.state, "mixed_torque")
        self.stopped(bench, bench.run(), "unter Strom")
        self.untouched(bench)

    def test_the_12_volts_are_off(self):
        bench = self.bench()
        for sid in FOLLOWER:
            bench.bus.set_silent(sid)
        bench.wait(3)
        self.stopped(bench, bench.run(), "12 V", "Servokabel")
        self.untouched(bench)
        self.assertEqual(bench.asked, [], "nobody is asked for a passphrase in vain")
        bench = self.bench(jigged(()))               # they went off under a board that was content: it notices at the unlock
        for sid in FOLLOWER:
            bench.bus.set_silent(sid)
        self.stopped(bench, bench.run(), "12 V", "Servokabel", JIG_DE)
        self.untouched(bench)

    def test_the_wrong_socket(self):
        """The cable in the servo socket of a kit whose SW1 is glued: a port that answers nothing."""
        bench = self.bench()
        bench.world.add_silent("COM6")
        self.stopped(bench, bench.run(port="COM6"), "ESP32-USB“: die äußere", "Bus Servo“: die neben dem gelben Stecker")
        self.untouched(bench)

    def test_a_port_that_is_held_or_not_there(self):
        bench = self.bench()
        bench.world.devices[PORT].busy = True
        self.stopped(bench, bench.run(), PORT, "App")
        bench.world.devices[PORT].busy = False
        bench.world.pull(PORT)
        self.stopped(bench, bench.run(), PORT)
        self.untouched(bench)

    def test_two_servos_with_one_id(self):
        """The new servo of joint 4 still has the factory's id 1: joint 4 is silent."""
        arm = jigged()
        arm.servo(4).poke(5, 1)
        bench = self.bench(arm)
        self.stopped(bench, bench.run(), "Servo 4", "assign-id")
        self.assertEqual(bench.bus.write_log, [])

    def test_under_power_is_said_only_of_an_arm_that_is(self):
        """That sentence sends the person to the 12 V and the jig, and begins again: of a limp arm it is a circle without an end."""
        def twins(bench):
            bench.bus.servo(4).poke(5, 1)

        def silent(*ids):
            return lambda bench: [bench.bus.set_silent(sid) for sid in ids]

        def says_nothing_of_its_torque(bench):
            bench.bus.drop_replies(1, 1000, 40)

        def on(*ids):
            return lambda bench: [bench.bus.servo(sid).poke_u16(40, 1) for sid in ids]
        for what, does, powered in (("two servos with one id", twins, False), ("the 12 V", silent(*FOLLOWER), False), ("one cable", silent(3), False),
                                    ("a servo that says nothing of its torque", says_nothing_of_its_torque, False),
                                    ("one servo holds", on(2), True), ("the arm holds", on(*FOLLOWER), True)):
            for since_s in (0, 0.5, 3):
                with self.subTest(what=what, since_s=since_s):
                    bench = self.bench(jigged(()))
                    does(bench)
                    bench.wait(since_s)
                    said = str(bench.run()[0])
                    self.assertTrue(said.startswith("[FEHLER]"), said)
                    self.assertEqual("unter Strom" in said, powered, said)
                    self.assertEqual(bench.bus.write_log, [])

    def test_a_silent_first_servo_sends_nobody_to_the_other_socket(self):
        """On a finished kit SW1 is glued and the cable is in the right socket."""
        bench = self.bench()
        bench.bus.set_silent(1)
        bench.wait(2)
        code = self.stopped(bench, bench.run(), "Servo 1 antwortet nicht")
        self.assertNotIn("Buchse", code)
        self.assertNotIn("SW1", code)
        self.assertEqual(bench.bus.write_log, [])

    def test_a_servo_of_another_kind(self):
        arm = jigged()
        arm.servo(4).poke(3, 1234, 2)
        bench = self.bench(arm)
        self.stopped(bench, bench.run(), "Servo 4", "1234")
        self.assertEqual(bench.bus.write_log, [])

    def test_a_weaker_servo_in_the_shoulder_is_named(self):
        """Every STS model of ours is taken (it is recorded); one that does not belong into its joint is said."""
        bench = self.bench(jigged((2,), model=STS3215))
        said = self.done(bench, bench.run())
        self.assertIn("[WARNUNG] Servo 2 ist ein STS3215, dieses Gelenk hat sonst einen STS3250", said)
        self.assertEqual(said.count("[WARNUNG]"), 1)
        bench = self.bench()
        self.assertNotIn("[WARNUNG]", self.done(bench, bench.run()))
        self.assertEqual(load_tool("_b11_design").DESIGN_MODELS, fs.V1_MODELS)

    def test_what_the_board_says_no_to(self):
        """A firmware with another key; one of another arm spec."""
        bench = self.bench()
        bench.signs = bench.rig.stranger
        self.stopped(bench, bench.run(), "Schlüssel", "Firmware")
        self.untouched(bench)
        bench = self.bench()
        with mock.patch.object(spec, "arm_spec_matches", lambda _hash: False):
            self.stopped(bench, bench.run(), "Firmware", "aktualisieren")
        self.untouched(bench)

    def test_openssl_that_does_not_sign(self):
        """A wrong passphrase, or no openssl at all; its own words name the path, so they are not shown."""
        bench = self.bench()
        bench.signs = None
        self.stopped(bench, bench.run(), "openssl", "Passwort")
        self.untouched(bench)
        bench.openssl = mock.Mock(side_effect=FileNotFoundError(2, "No such file or directory", "openssl"))
        self.stopped(bench, bench.run(), "openssl", "PATH")
        self.untouched(bench)

    def test_a_key_of_another_kind(self):
        """An RSA or an Ed25519 key signs too, and the board has no use for it."""
        bench = self.bench()
        bench.openssl = lambda argv, **kw: subprocess.CompletedProcess(argv, 0, bytes(64), b"")
        self.stopped(bench, bench.run(), "Schlüssel", "P-256")
        self.untouched(bench)


class InTheMiddle(BoardCase):
    """Whatever ends the tool between its first packet and its last: the arm is limp, the board comes back, and the same command
    typed again finishes."""

    def after(self, bench):
        """The app finds the board and no servo has torque; then the tool again."""
        self.assertEqual([sid for sid in FOLLOWER if bench.bus.torque(sid)], [])
        self.assertEqual(bench.world.open_now(), [])
        self.assertEqual(bench.discover().follower_code, "ok")
        self.assertNotEqual(bench.sb.view()["state_name"], "passthrough")
        self.done(bench, bench.run())
        self.assertEqual(bench.discover().follower.hello_ack["probe_code"], codes.PROBE_OK)

    def test_a_supply_that_goes_and_comes(self):
        """At any packet. It ends in a record the servos hold, or in a sentence."""
        reference = self.bench()
        self.done(reference, reference.run())
        want, whole = [bytes(s.eeprom) for s in reference.bus.servos], len(reference.packets())
        write = [n for n, pkt in enumerate(reference.packets()) if pkt[4] == fs.WRITE]
        self.assertGreater(len(write), 15)
        around = sorted({n + k for n in write for k in (0, 1)} | set(range(0, whole, 23)))
        ended = {"record": 0, "sentence": 0}
        for n in around:
            with self.subTest(packet=n):
                bench = self.bench()
                bench.at_packet(n, lambda sim: sim.brown_out())
                code, said = bench.run()
                if code == 0:
                    ended["record"] += 1
                    bench.bus.brown_out()
                    self.assertEqual([bytes(s.eeprom) for s in bench.bus.servos], want)
                    continue
                ended["sentence"] += 1
                self.stopped(bench, (code, said))
        self.assertGreater(min(ended.values()), 10, ended)

    def test_a_servo_that_falls_silent(self):
        for n in (0, 9, 40, 75, 110):
            with self.subTest(packet=n):
                bench = self.bench()
                bench.at_packet(n, lambda sim: sim.set_silent(4))
                self.stopped(bench, bench.run(), "antwortet nicht")
                self.assertEqual([reason for _t, reason in bench.sb.resets], [3], "the board was given back")
                bench.bus.set_silent(4, False)
                bench.wait(2)
                self.after(bench)
        bench = self.bench()                         # and nobody confirms the end either: it is still the servo that is named
        bench.sb.answer_late("PASSTHROUGH_END", None)
        bench.at_packet(40, lambda sim: sim.set_silent(4))
        code, said = bench.run()
        self.assertIn("Servo", self.stopped(bench, (code, said), "antwortet nicht"))
        self.assertIn("[WARNUNG]", said)

    def test_ctrl_c(self):
        for n in (0, 30, 60):
            with self.subTest(packet=n):
                bench = self.bench()

                def pressed(_sim):
                    raise KeyboardInterrupt
                self.at_a_write(bench, n, pressed)
                self.stopped(bench, bench.run(), "Abgebrochen", JIG_DE)
                self.assertEqual([reason for _t, reason in bench.sb.resets], [3])
                self.after(bench)

    def at_a_write(self, bench, n, does):
        """``does`` when the tool writes its ``n``-th packet to the port."""
        opened = bench.world.open_serial

        def open_serial(*args, **kw):
            link = opened(*args, **kw)
            write = link.port.write

            def writes_(data):
                if len(bench.packets()) == n and bench.sb.view()["state_name"] == "passthrough" and not bench.opened.count("over"):
                    bench.opened.append("over")
                    does(bench.bus)
                return write(data)
            link.port.write = writes_
            return link
        bench.world.open_serial = open_serial

    def test_the_tool_dies(self):
        """A closed window, a dead computer: nobody ends the passthrough. The board restarts after ten minutes without a word;
        who does not want to wait starts the tool again at once."""
        for n, wait in ((0, True), (45, True), (45, False)):
            with self.subTest(packet=n, waits=wait):
                bench = self.bench()

                def dies(_sim):
                    for port in bench.world._ports:
                        port.write = mock.Mock(side_effect=Killed)
                    raise Killed
                self.at_a_write(bench, n, dies)
                with self.assertRaises(Killed):
                    bench.run()
                for port in bench.world._ports:
                    port.is_open = False             # Windows closes what a dead process had
                del bench.world.open_serial
                self.assertEqual(bench.sb.view()["state_name"], "passthrough")
                self.assertEqual(bench.sb.resets, [])
                if wait:
                    bench.wait(599)
                    self.assertEqual(bench.sb.resets, [])
                    bench.wait(2)
                    self.assertEqual([reason for _t, reason in bench.sb.resets], [3])
                    self.after(bench)
                else:
                    self.done(bench, bench.run())

    def test_the_usb_cable_goes(self):
        """No servo is blamed for it, and once it is in again the next run may begin at once."""
        bench = self.bench()

        def out(_sim):
            bench.world.pull(PORT)
            for port in bench.world._ports:              # a driver may refuse the close of a device that is gone
                port.is_open, port.close = False, mock.Mock(side_effect=OSError("the handle is invalid"))
        self.at_a_write(bench, 40, out)
        code = self.stopped(bench, bench.run(), "Die Steuerplatine antwortet nicht mehr", "USB", JIG_DE)
        self.assertNotIn("Servo ", code)
        bench.world.plug(PORT)
        del bench.world.open_serial
        self.done(bench, bench.run())

    def test_a_board_that_restarts_under_the_tool(self):
        """Its EN key, or a plug that shook: the way to the servos is shut again, and no servo is blamed."""
        bench = self.bench()
        self.at_a_write(bench, 40, lambda _sim: bench.sb.reset(1))
        code = self.stopped(bench, bench.run(), "Steuerplatine", JIG_DE)
        self.assertNotIn("Servo ", code)
        bench.wait(3)
        self.after(bench)


class AuthorityKey(BoardCase):
    """Acceptance 6; owner Q-B3: the key is a path that openssl is given, and nothing else."""

    def refused_before_the_port(self, bench, got, *words):
        self.stopped(bench, got, *words)
        self.assertEqual((bench.world.opens, bench.asked, bench.world.writes), ([], [], []))

    def test_no_ci_run_provisions(self):
        bench = self.bench()
        for env in ({"CI": "true"}, {"GITHUB_ACTIONS": "true"}, {"CI": "1", "GITHUB_ACTIONS": "true"}):
            with self.subTest(env=env):
                self.refused_before_the_port(bench, bench.run(env=env), "CI")

    def test_a_key_in_a_work_tree_is_refused(self):
        bench = self.bench()
        with tempfile.TemporaryDirectory() as folder:
            os.makedirs(os.path.join(folder, "clone", "sub"))
            os.mkdir(os.path.join(folder, "clone", ".git"))
            os.makedirs(os.path.join(folder, "worktree"))
            with open(os.path.join(folder, "worktree", ".git"), "w", encoding="ascii") as fh:
                fh.write("gitdir: elsewhere\n")
            inside = []
            for name in ("clone/sub/key.pem", "worktree/key.pem"):
                inside.append(os.path.join(folder, *name.split("/")))
                with open(inside[-1], "w", encoding="ascii") as fh:
                    fh.write("no key\n")
            links = [os.path.join(folder, name) for name in ("link.pem", "chain.pem", "medium")]
            os.symlink(inside[0], links[0])
            os.symlink(links[0], links[1])
            os.symlink(os.path.join(folder, "clone", "sub"), links[2])
            if os.path.exists(os.path.join(_REPO, ".git")):
                inside.append(TOOL)                      # a file of this checkout
            for path in (*inside, links[0], links[1], os.path.join(links[2], "key.pem")):
                with self.subTest(path=os.path.relpath(path, folder)):
                    got = bench.run(key=path)
                    self.refused_before_the_port(bench, got, "Git")
                    self.assertNotIn(path, got[1])
                    self.assertNotIn(path, bench.opened)

    def test_a_key_that_is_not_there(self):
        """The medium is not mounted; a folder; a link that leads round in a circle."""
        bench = self.bench()
        medium = os.path.dirname(bench.key)
        loop = os.path.join(medium, "loop.pem")
        os.symlink(loop, loop)
        for path in (os.path.join(medium, "other.pem"), medium, loop):
            with self.subTest(path=os.path.basename(path)):
                got = bench.run(key=path)
                self.refused_before_the_port(bench, got, "Medium")
                self.assertNotIn(path, got[1])

    def test_the_path_goes_to_one_openssl_and_nowhere_else(self):
        bench = self.bench()
        if os.name == "posix":
            os.chmod(bench.key, 0)                       # who opens it fails
        for signs in (bench.rig.authority, bench.rig.stranger, None):
            bench.signs, bench.asked = signs, []
            _code, said = bench.run()
            self.assertEqual(len(bench.asked), 1)
            self.assertEqual(bench.asked[0][:-1], ["openssl", "dgst", "-sha256", "-sign", bench.key])
            self.assertNotIn(bench.key, said)
            self.assertNotIn("authority.pem", said)
        self.assertNotIn(bench.key, bench.opened)
        self.assertNotIn("authority.pem", json.dumps(bench.record()))
        self.assertFalse(os.path.exists(bench.asked[0][-1]), "the challenge's file is gone")

    def test_what_is_signed_and_what_the_board_gets(self):
        bench = self.bench()
        self.done(bench, bench.run())
        (told,) = bench.rig.h.named("PROV_CHALLENGE_ACK")
        self.assertEqual(bench.message, pc.challenge_message(told))
        (unlock,) = [f for _t, name, f, _s in bench.sb.host_frames if name == "PROV_UNLOCK"]
        self.assertEqual(bytes(unlock["sig"]), pc.der_to_raw(bench.der))
        self.assertTrue(F.verify_raw(F.raw_public(bench.rig.authority), bench.message, bytes(unlock["sig"])))


class Arguments(unittest.TestCase):
    """What does not go together is refused before anything is opened (acceptance 5)."""

    def test_refused(self):
        tool = load_tool("_b11_arguments")
        both = ["--transport", "board", "--authority-key", "key.pem"]
        for name, argv, word in (("a leader has no board", ["--role", "leader", *both], "Leader"),
                                 ("the board wants the key", ["--transport", "board"], "--authority-key"),
                                 ("the adapter wants none", ["--authority-key", "key.pem"], "--transport board"),
                                 ("no third way", ["--transport", "wifi"], "wifi")):
            with self.subTest(case=name):
                said = io.StringIO()
                with mock.patch.object(transport, "open_serial", side_effect=AssertionError("opened")), \
                        mock.patch.object(tool, "fb", mock.Mock(FeetechBus=mock.Mock(side_effect=AssertionError("opened")))), \
                        mock.patch.object(subprocess, "run", side_effect=AssertionError("asked")), \
                        contextlib.redirect_stderr(said), self.assertRaises(SystemExit) as ctx:
                    tool.main(["--port", PORT, "--serial", "V1-0001", *argv])
                self.assertEqual(ctx.exception.code, 2)
                self.assertIn(word, said.getvalue())


class TheAdapterSpeaksToo(unittest.TestCase):
    """The new kit's way (KIT-ASSEMBLY.md) ends in a sentence as well, and in the same bytes as ever
    (``test_native_provision_leader.py::TheFollowerIsUnchanged``)."""

    def run_main(self, sim, factory=None):
        tool = load_tool("_b11_kit")
        said = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp, on_sim(tool, sim):
            opened = tool.fb.FeetechBus
            tool.fb.FeetechBus = factory or (lambda port, timeout_s: opened(port, timeout_s=timeout_s, serial_factory=sim.serial_factory()))
            with contextlib.redirect_stdout(said), self.assertRaises(SystemExit) as ctx:
                tool.main(["--port", "COM6", "--serial", "V1-0002", "--out", tmp])
            self.assertEqual(os.listdir(tmp), [])
        return ctx.exception.code

    def test_the_wrong_socket_or_the_switch(self):
        """Nobody answers: that is no broken servo (25 December: a wrong socket was taken for a dead board)."""
        code = self.run_main(fs.SimBus(fs.SimClock()))
        for word in ("Servo 1", "12-V", "Bus Servo“: die neben dem gelben Stecker", "SW1", "USB"):
            self.assertIn(word, code)

    def test_the_command_sends_what_provision_sends_and_no_packet_more(self):
        """Also an arm that was set up before and hangs beside its jig: the packets over the adapter are fixed."""
        def hanging():
            sim = jigged(commit_ms=40)
            sim.servo(2).p += 455
            return sim
        whole, alone, tool = hanging(), hanging(), load_tool("_b11_whole")
        with tempfile.TemporaryDirectory() as tmp, on_sim(tool, whole), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(builtins, "input", side_effect=AssertionError("asked")):
            opened = tool.fb.FeetechBus
            tool.fb.FeetechBus = lambda port, timeout_s: opened(port, timeout_s=timeout_s, serial_factory=whole.serial_factory())
            self.assertEqual(tool.main(["--port", "COM6", "--serial", "V1-0002", "--out", tmp]), 0)
        with on_sim(tool, alone) as bus, contextlib.redirect_stdout(io.StringIO()):
            tool.provision(bus, "V1-0002", (1,) * 6, tool.apply_arm_spec("v1"))
        self.assertEqual([p.raw for p in whole.packets], [p.raw for p in alone.packets])

    def test_a_servo_that_falls_silent(self):
        sim = jigged(FOLLOWER, commit_ms=40)
        sim.add_rule(OnThePacket(60, lambda bus: bus.set_silent(2)))
        code = self.run_main(sim)
        self.assertTrue(code.startswith("[FEHLER]"), code)
        self.assertIn(JIG_DE, code)

    def test_a_cable_that_goes_in_the_middle(self):
        def gone(_bus):
            raise OSError("device reports readiness to read but returned no data")
        sim = jigged(FOLLOWER, commit_ms=40)
        sim.add_rule(OnThePacket(60, gone))
        code = self.run_main(sim)
        self.assertIn("COM6", code)
        self.assertIn(JIG_DE, code)

    def test_a_port_that_is_not_there(self):
        code = self.run_main(fs.SimBus(fs.SimClock()), mock.Mock(side_effect=OSError("could not open port 'COM6'")))
        self.assertIn("COM6", code)
        self.assertTrue(code.startswith("[FEHLER]"), code)

    def test_ctrl_c(self):
        sim = jigged(FOLLOWER, commit_ms=40)

        def pressed(_bus):
            raise KeyboardInterrupt
        sim.add_rule(OnThePacket(60, pressed))
        code = self.run_main(sim)
        self.assertIn("Abgebrochen", code)
        self.assertIn(JIG_DE, code)


if __name__ == "__main__":
    unittest.main()
