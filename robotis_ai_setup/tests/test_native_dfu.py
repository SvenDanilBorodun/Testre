# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The signed update with rollback, frame by frame on the soft board (spec B, B10 acceptance 1; ``core/dfu.h``).

Every rig's trace replays in the sanitised runner when its test ends. ``Teeth`` plants a fault for every rule and names
the test that must go red. The arm link's side is ``test_native_dfu_client.py``, thousands of updates at random with
torn flash writes ``test_native_dfu_walk.py``, ESP-IDF's own bootloader ``hat_a/tools/qemu_update.py``.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
import struct
import sys
import unittest

_TESTS = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.abspath(os.path.join(_TESTS, "..", ".."))
for _p in (_TESTS, os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softflash as F  # noqa: E402
from edubotics_devboard.rig import HOME, NAME_OF_CODE  # noqa: E402
from edubotics_devboard.softboard import LATCH  # noqa: E402
from edubotics_devboard.update_rig import CHUNK, UpdateRig  # noqa: E402

OK = ("ok", 0)
POWER_ON, SOFTWARE, PANIC, INT_WDT, TASK_WDT, OTHER_WDT, DEEP_SLEEP, BROWN_OUT = 1, 3, 4, 5, 6, 7, 8, 9
ALL = 0x3F


class DfuCase(unittest.TestCase):
    CORE = hostbuild.CORE      # Teeth runs the same tests on a core with a planted fault

    def setUp(self):
        hostbuild.need_compiler(self)
        self._rigs = []

    def rig(self, *args, **kw):
        kw.setdefault("core", self.CORE)
        rig = UpdateRig(*args, **kw)
        self._rigs.append(rig)
        rig.replayed = self.CORE == hostbuild.CORE
        return rig

    def tearDown(self):
        for rig in self._rigs:
            if rig.replayed and rig.sb.one_library:
                rc, out, err = rig.replay()
                self.assertEqual(rc, 0, f"the sanitised replay of the trace differs: {out}{err}")
            rig.close()


def torqued_board(rig):
    """HOLD with heartbeats."""
    rig.heartbeat(50_000)
    return rig.do("ENERGISE")


def silent_arm(rig, silent):
    """The 12 V of the arm: the board lives on its USB cable."""
    for sid in range(1, 7):
        rig.bus.set_silent(sid, silent)


class NeverDowngrade(DfuCase):
    def test_lower_build_number_refused(self):
        rig = self.rig(build=7)
        for build in (6, 7, 0):
            with self.subTest(build=build):
                self.assertEqual(rig.begin(rig.signed(build), build), ("downgrade", 0))
                self.assertEqual(rig.state, "limp")
        self.assertEqual(rig.begin(rig.signed(8), 8), OK)

    def test_the_counter_outlives_the_image_it_came_from(self):
        """Build 5 was confirmed here; then somebody flashed build 2 over USB and left the record."""
        rig = self.rig(build=1)
        rig.update(5)
        rig.flash.slots[0][:] = rig.image(2)
        rig.flash.otadata = [None, None]
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 2)
        self.assertEqual(rig.begin(rig.signed(4), 4), ("downgrade", 0))
        self.assertEqual(rig.begin(rig.signed(6), 6), OK)

    def test_the_kits_older_files_flashed_over_usb_lock_nothing_out(self):
        """The counter outlives the image it came from: its own number is let in again, a lower one never."""
        rig = self.rig(build=5)
        rig.update(7)
        rig.flash.slots, rig.flash.otadata = [bytearray(rig.image(5)), bytearray()], [None, None]     # esptool, without erase_flash
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 5)
        self.assertEqual(rig.begin(rig.signed(6), 6), ("downgrade", 0))
        rig.update(7)
        self.assertEqual(rig.running, 7)
        self.assertEqual(rig.begin(rig.signed(7), 7), ("downgrade", 0), "and not over itself")

    def test_an_empty_counter_counts_as_the_running_number(self):
        """Every kit is flashed over USB: its counter is empty. And the counter is written after the confirm."""
        rig = self.rig(build=9)
        self.assertEqual(rig.flash.record, b"")
        self.assertEqual(rig.begin(rig.signed(3), 3), ("downgrade", 0))
        self.assertEqual(rig.install(rig.signed(10), 10), OK)
        rig.restart()
        rig.flash.broken.add("save")                                 # the power goes between the two writes
        self.assertEqual(rig.confirm(10), OK)
        rig.flash.broken.clear()
        rig.restart(POWER_ON)
        self.assertEqual(rig.running, 10)
        self.assertEqual(rig.begin(rig.signed(9), 9), ("downgrade", 0))
        self.assertEqual(struct.unpack_from("<I", rig.flash.record, 4)[0], 10, "the start finished the books")

    def test_dfu_from_provision_fault(self):
        """FX-C2: a board that refuses its own arm can still be mended by a newer image, once every servo is off."""
        def missing(torque):
            bus = fs.v1_arm(present=HOME, torque=torque, gravity=False)
            bus.set_silent(3, True)
            return bus

        def silent(torque):
            bus = fs.v1_arm(present=HOME, torque=torque, gravity=False)
            for sid in range(1, 7):
                bus.set_silent(sid, True)
            return bus

        for name, bus, state in (("provision_fault", missing(False), "provision_fault"),
                                 ("provision_fault, torqued", missing(True), "provision_fault"),
                                 ("bus_silent", silent(False), "bus_silent")):
            with self.subTest(arm=name):
                rig = self.rig(bus)
                self.assertEqual(rig.state, state)
                data = rig.signed(2)
                if "torqued" in name:
                    self.assertEqual(rig.begin(data, 2), ("dfu_state", 0))
                    self.assertEqual(rig.ask("TORQUE_OFF", mask=ALL, reserved=0)[0], "ok")
                self.assertEqual(rig.begin(data, 2), OK)
                self.assertEqual(rig.state, "update")
                self.assertEqual(rig.send_image(data), OK)
                self.assertEqual(rig.ask("DFU_END"), OK)
                self.assertEqual(rig.restart()["build_number"], 2)
                self.assertEqual(rig.confirm(2), OK, "the arm is as faulty as before: no reason to go back")

    def test_dfu_from_mixed_torque(self):
        bus = fs.v1_arm(present=HOME, gravity=False)
        bus.servo(2).poke_u16(40, 1)
        rig = self.rig(bus)
        self.assertEqual(rig.state, "mixed_torque")
        self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_state", 0))
        self.assertEqual(rig.ask("TORQUE_OFF", mask=ALL, reserved=0), OK)
        self.assertEqual(rig.begin(rig.signed(2), 2), OK)


class LostInTheProbe(fs.Rule):
    """The servo's answer to the probe's own question for its torque gets lost; the update asks again behind the probe."""

    def __init__(self, sid):
        super().__init__()
        self.sid, self.left, self.probed = sid, 1, False

    def on_packet(self, _sim, pkt):
        self.probed |= pkt.instr == fs.PING
        return False

    def on_reply(self, _sim, servo, pkt):
        if self.probed and self.left and servo.id == self.sid and pkt.reads_register(40):
            self.left = 0
            return "drop"
        return None


class States(DfuCase):
    def test_refused_while_moving_or_teleop(self):
        rig = self.rig()
        data = rig.signed(2)
        self.assertEqual(torqued_board(rig), "ok")
        refused = {}
        refused[rig.state] = rig.begin(data, 2)
        self.assertEqual((rig.state, rig.latch), ("hold", 0), "a refused update changed something at a held arm")
        end = [HOME[0] + 600, *HOME[1:]]
        self.assertEqual(rig.traj([(0, HOME), (2_000_000, end)]), "ok")
        rig.cycles(20)
        refused[rig.state] = rig.begin(data, 2)
        self.assertEqual(rig.do("STOP", kind=0, reserved=0), "ok")
        refused[rig.state] = rig.begin(data, 2)
        rig.run_us(1_500_000)
        for mode, name in ((1, "teleop"), (2, "setpoint")):
            self.assertEqual(rig.do("MODE", mode=mode, reserved=0), "ok")
            refused[rig.state] = rig.begin(data, 2)
            self.assertEqual(rig.do("MODE", mode=0, reserved=0), "ok")
        self.assertEqual(refused, dict.fromkeys(("hold", "moving", "stopping", "teleop", "setpoint"), ("dfu_state", 0)))
        self.assertEqual(rig.flash.log, [], "nothing was written")
        self.assertEqual([rig.bus.torque(sid) for sid in range(1, 7)], [1] * 6)

    def test_a_servo_switched_on_by_hand_holds_the_update_off(self):
        rig = self.rig()
        rig.bus.servo(4).poke_u16(40, 1)
        rig.cycles(8)                                                # the health round has asked every servo
        self.assertEqual((rig.state, rig.latch), ("mixed_torque", LATCH["restart_hold"]), "found, and taken over")
        self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_state", 0))
        self.assertEqual((rig.state, rig.bus.torque(4)), ("mixed_torque", 1), "nobody lets it go for that")

    def test_a_servo_switched_on_a_moment_ago_does_too(self):
        """Before the health round has come to it: the probe at DFU_BEGIN finds it."""
        rig = self.rig()
        for sid in range(1, 7):
            rig.bus.servo(sid).poke_u16(40, 1)
            self.assertEqual(rig.ask("DFU_BEGIN", cycles=1, size=6_000, sha256=bytes(32), build_number=2), ("dfu_state", 0), sid)
            self.assertNotEqual(rig.state, "update")
            rig.bus.servo(sid).poke_u16(40, 0)
            rig.restart(POWER_ON)

    def test_the_board_goes_by_what_the_servos_say(self):
        """Six servos switched on behind its back (another program, SW1 moved over): every servo is asked at DFU_BEGIN, also when the board has
        not found out yet. One that says nothing any more is unknown, not off: its bit is in the detail."""
        def on(rig, sids=range(1, 7)):
            for sid in sids:
                rig.bus.servo(sid).poke_u16(40, 1)

        def gone(rig, sids=range(1, 7)):
            for sid in sids:
                rig.bus.set_silent(sid, True)

        def mute(rig, sid, registers):
            for addr in registers:
                rig.bus.drop_replies(sid, count=10_000, addr=addr)
        for name, does, detail in (
                ("a moment ago", on, 0),
                ("and the health round has been round", lambda rig: (on(rig), rig.cycles(100)), 0),
                ("and SW1 was moved over again: nobody answers", lambda rig: (on(rig), gone(rig)), 0x3F),
                ("the same for a minute", lambda rig: (on(rig), gone(rig), rig.run_us(60_000_000)), 0x3F),
                ("the chain is broken behind servo 3", lambda rig: (on(rig, (4, 5, 6)), gone(rig, (4, 5, 6))), 0x38),
                ("servo 3 gives everything but its torque", lambda rig: (on(rig, (3,)), mute(rig, 3, (40,))), 0x04),
                ("servo 3 answers PING alone", lambda rig: (on(rig, (3,)), mute(rig, 3, range(87))), 0x04),
                ("limp, and the 12 V went off: the board cannot know", gone, 0x3F)):
            with self.subTest(arm=name):
                rig = self.rig()
                rig.heartbeat(50_000)
                does(rig)
                before = rig.state, rig.view()["torque_mask"], rig.latch
                self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_state", detail))
                self.assertEqual((rig.state, rig.view()["torque_mask"], rig.latch), before if detail else ("hold", ALL, LATCH["restart_hold"]),
                                 "a refusal changed something, or the board has not found the arm")
                self.assertEqual([rig.bus.torque(sid) for sid in range(1, 7)], [int(does is not gone and (sid in (4, 5, 6) if detail == 0x38 else
                                 sid == 3 if detail == 0x04 else True)) for sid in range(1, 7)], "nobody switched one")
                self.assertEqual(rig.flash.log, [], "nothing was written")

    def test_a_servo_the_last_probe_missed_is_still_unknown(self):
        """An arm with a fault is probed every second, and the newest probe may have seen nobody."""
        rig = self.rig()
        rig.bus.set_silent(4, True)
        rig.restart(POWER_ON)
        self.assertEqual(rig.state, "provision_fault")
        for sid in range(1, 7):
            rig.bus.servo(sid).poke_u16(40, 1)
            rig.bus.set_silent(sid, True)
        rig.silent_for(2.5)
        self.assertEqual(rig.state, "bus_silent")
        self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_state", 0x37), "servo 4 has never been there")

    def test_a_servo_that_has_just_been_switched_off_is_off(self):
        """… and whose answer to that got lost, twice: what counts is the answer of now, before the health round has read it anew. In every phase
        of the round, for it may come next."""
        stale = 0
        for sid in range(1, 7):
            rig = self.rig()
            self.assertEqual(torqued_board(rig), "ok")
            rig.bus.drop_replies(sid, count=2, addr=40)
            self.assertEqual(rig.do("TORQUE_OFF", mask=ALL, reserved=0), "ok")
            stale += rig.view()["torque_read_mask"] != 0
            lost = rig.bus.add_rule(LostInTheProbe(sid))
            self.assertEqual(rig.ask("DFU_BEGIN", cycles=1, size=6_000, sha256=bytes(32), build_number=2), OK, sid)
            self.assertEqual((rig.view()["torque_read_mask"], lost.left), (0, 0))
        self.assertGreaterEqual(stale, 4, "most of them were asked before the round had come to them")

    def test_a_servo_that_comes_with_the_update(self):
        """It was not there since the start, answers PING at the probe of DFU_BEGIN, and does not say whether it holds."""
        rig = self.rig()
        rig.bus.set_silent(3, True)
        rig.restart(POWER_ON)
        rig.bus.set_silent(3, False)
        rig.bus.servo(3).poke_u16(40, 1)
        rig.bus.drop_replies(3, count=10_000, addr=40)
        self.assertEqual(rig.ask("DFU_BEGIN", cycles=1, size=6_000, sha256=bytes(32), build_number=2), ("dfu_state", 0x04))

    def test_one_lost_reply_holds_no_update_off(self):
        for addr in (40, 9, 56):
            with self.subTest(register=addr):
                rig = self.rig()
                rig.bus.drop_replies(3, count=1, addr=addr)
                self.assertEqual(rig.begin(rig.signed(2), 2), OK)

    def test_a_board_that_has_met_no_servo_takes_its_update(self):
        """The HAT alone, an arm without its 12 V, or a firmware that cannot speak to its servos, whose cure is the update: nobody was there since
        the start, so nobody is unknown. And a servo that hinders is out of the way after a restart without it."""
        for name, silent in (("no arm", range(1, 7)), ("a servo that is broken", (4,))):
            with self.subTest(arm=name):
                rig = self.rig()
                rig.cycles(20)
                for sid in silent:
                    rig.bus.set_silent(sid, True)
                self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_state", sum(1 << sid - 1 for sid in silent)))
                rig.restart(POWER_ON)
                rig.update(2)
                self.assertEqual(rig.running, 2)

    def test_nothing_but_the_update_leaves_update(self):
        """TORQUE_OFF, the BOOT key, a servo switched on by hand, every other command: UPDATE stays UPDATE."""
        rig = self.rig()
        rig.heartbeat(50_000)
        data = rig.signed(2)
        self.assertEqual(rig.begin(data, 2), OK)
        self.assertEqual(rig.chunk(data, 0), OK)
        self.assertEqual(rig.ask("TORQUE_OFF", mask=ALL, reserved=0), OK)
        self.assertEqual(rig.state, "update")
        answers = {"ENERGISE": rig.do("ENERGISE"), "TRAJ": rig.traj([(0, HOME), (100_000, HOME)]),
                   "MODE": rig.do("MODE", mode=2, reserved=0), "HOLD": rig.do("MODE", mode=0, reserved=0),
                   "STOP": rig.do("STOP", kind=0, reserved=0)}
        self.assertEqual(set(answers.values()), {"bad_mode"}, answers)
        self.assertEqual(rig.begin(data, 2), ("dfu_state", 0))
        self.assertEqual(rig.ask("PROV_CHALLENGE"), ("bad_mode", 0))
        rig.sb.io0_low = True
        rig.cycles(10)
        self.assertEqual((rig.state, rig.latch), ("update", 0), "the BOOT key has nothing to stop here")
        rig.sb.io0_low = False
        rig.bus.servo(5).poke_u16(40, 1)
        rig.cycles(10)
        self.assertEqual(rig.state, "update")
        self.assertEqual(rig.send_image(data, 1), OK)
        self.assertEqual(rig.ask("DFU_END"), OK)
        self.assertEqual(rig.restart()["build_number"], 2)
        self.assertEqual(rig.state, "mixed_torque", "the new image finds the servo somebody switched on")
        self.assertTrue(rig.latch & 1 << 8, "RESTART_HOLD")

    def test_a_restart_only_while_nothing_moves(self):
        rig = self.rig()
        self.assertEqual(torqued_board(rig), "ok")
        end = [HOME[0] + 600, *HOME[1:]]
        self.assertEqual(rig.traj([(0, HOME), (1_000_000, end)]), "ok")
        self.assertEqual(rig.ask("REBOOT"), ("bad_mode", 0))
        rig.run_us(1_500_000)
        self.assertEqual(rig.state, "hold")
        rig.send("STOP", kind=1, reserved=0)                         # still under way: what it leads to is not known yet
        self.assertEqual(rig.ask("REBOOT"), ("busy", 0))
        rig.cycles(2)
        mark = rig.mark()
        rig.heartbeat(None)
        self.assertEqual(rig.ask("REBOOT"), OK)
        self.assertEqual([reason for _t, reason in rig.sb.resets], [SOFTWARE])
        self.assertEqual((rig.state, rig.writes(mark)), ("hold", []), "the arm holds through the restart")

    def test_a_board_in_the_middle_of_its_probe_answers_nothing_yet(self):
        """The link task answers only after the first probe, so BOOT_PROBING is never met by a command."""
        with open(os.path.join(_REPO, "native", "firmware", "hat_a", "main", "hal_link.c"), encoding="utf-8") as fh:
            self.assertIn("if (!bp_board_link_probed(board)) {", fh.read())


class Transfer(DfuCase):
    def test_offset_acks_and_resume(self):
        rig = self.rig()
        data = rig.signed(2, size=600 * CHUNK)
        self.assertEqual(rig.begin(data, 2), OK)
        at = 0
        for drop in (1, 7, 13, 511):
            while at < drop:
                self.assertEqual(rig.chunk(data, at), OK)
                at += 1
            for wrong in (at + 1, at - 1, at + 40):
                self.assertEqual(rig.chunk(data, wrong), ("dfu_offset", at), "detail is where to go on, in chunks")
        self.assertEqual(rig.ask("DFU_END"), ("dfu_offset", 511), "END before the end")
        self.assertEqual(rig.send_image(data, at), OK)
        self.assertEqual(rig.ask("DFU_END"), OK)
        self.assertEqual(bytes(rig.flash.slots[1][:len(data)]), data)

    def test_a_whole_image_waits_for_nothing_more(self):
        """Its last chunk is short; whoever lost that chunk's answer hears that it is there."""
        rig = self.rig()
        data = rig.signed(2)
        self.assertNotEqual(len(data) % CHUNK, 0)
        self.assertEqual((rig.begin(data, 2), rig.send_image(data)), (("ok", 0), ("ok", 0)))
        chunks = -(-len(data) // CHUNK)
        self.assertEqual(rig.chunk(data, chunks - 1), ("dfu_offset", chunks))
        self.assertEqual(rig.ask("DFU_END"), ("ok", 0))

    def test_a_command_sent_twice_is_done_once(self):
        """The ACK was lost: the same cmd_id again gets the stored answer, and nothing is written twice."""
        rig = self.rig()
        data = rig.signed(2)
        for name, fields in (("DFU_BEGIN", {"size": len(data), "sha256": hashlib.sha256(data).digest(),
                                            "build_number": 2}),
                             *[("DFU_DATA", {"offset": o, "data": data[o:o + CHUNK]}) for o in range(0, len(data), CHUNK)],
                             ("DFU_END", {})):
            answers = [rig.ask(name, cmd_id=5000 + fields.get("offset", 0) + len(name), **fields) for _ in range(3)]
            self.assertEqual(answers, [OK] * 3, name)
        self.assertEqual(sum(size for name, _s, size in rig.flash.log if name == "write"), len(data))
        self.assertEqual([name for name, _s, _n in rig.flash.log].count("finish"), 1)

    def test_chunks_have_one_length(self):
        rig = self.rig()
        data = rig.signed(2)
        self.assertEqual(rig.begin(data, 2), OK)
        self.assertEqual(rig.ask("DFU_DATA", offset=0, data=data[:511]), ("bad_length", 0))
        self.assertEqual(rig.send_image(data[:len(data) // CHUNK * CHUNK]), OK)
        last = len(data) // CHUNK * CHUNK
        self.assertEqual(rig.ask("DFU_DATA", offset=last, data=data[last:] + b"x"), ("bad_length", 0), "endless data")
        self.assertEqual(rig.ask("DFU_DATA", offset=last, data=data[last:]), OK)
        self.assertEqual(rig.ask("DFU_DATA", offset=last, data=b"x")[0], "dfu_offset")
        self.assertEqual(rig.ask("DFU_END"), OK)

    def test_size_bounds(self):
        rig = self.rig()
        for size in (0, 303, F.SLOT_SIZE + 1, 0xFFFFFFFF):
            self.assertEqual(rig.begin(b"", 2, size=size), ("out_of_window", 0), size)
        self.assertEqual(rig.begin(b"", 2, size=F.SLOT_SIZE), OK)

    def test_a_whole_slot(self):
        """480 sectors: the largest image there is room for."""
        rig = self.rig(trace=False)
        rig.replayed = False
        data = rig.signed(2, size=F.SLOT_SIZE - F.SIGNATURE_BLOCK)
        self.assertEqual(len(data), F.SLOT_SIZE)
        self.assertEqual(rig.install(data, 2), OK)
        self.assertEqual(sum(s for name, s, _n in rig.flash.log if name == "write"), 480)
        self.assertTrue(all(s <= 1 for name, s, _n in rig.flash.log), "one sector a flash operation, never more")
        self.assertEqual(rig.restart()["build_number"], 2)

    def test_sha_mismatch_refused(self):
        rig = self.rig()
        data = rig.signed(2)
        self.assertEqual(rig.begin(data, 2, sha256=bytes(32)), OK)
        self.assertEqual(rig.send_image(data), OK)
        self.assertEqual(rig.ask("DFU_END"), ("dfu_sha_mismatch", 0))
        self.assertEqual(rig.begin(data, 2), OK, "a refusal ends the update: the next one may begin at once")
        rig.hello()
        rig.cycles(2)
        self.assertEqual(rig.state, "limp")
        self.assertEqual(len(rig.h.events("dfu_aborted")), 1, "the HELLO's; the refusal's own answer said why")
        self.assertFalse(rig.flash.facts()["other_selected"])
        self.assertEqual(rig.install(data, 2), OK)

    def test_the_flash_refuses(self):
        for operation in ("keep", "begin", "write", "select"):
            with self.subTest(operation=operation):
                rig = self.rig()
                rig.flash.broken.add(operation)
                self.assertEqual(rig.install(rig.signed(2), 2), ("dfu_flash", 0))
                asked = [entry[0] for entry in rig.flash.log]
                self.assertEqual("write" in asked, operation not in ("keep", "begin"), f"what was never begun is not written: {asked}")
                rig.cycles(2)
                self.assertEqual(rig.state, "limp")
                rig.flash.broken.clear()
                again = rig.begin(rig.signed(2), 2)
                self.assertEqual(again, ("dfu_unconfirmed", 0) if operation == "select" else OK,
                                 "a slot that may be selected is not written again before a restart")
                self.assertEqual(rig.restart(POWER_ON)["build_number"], 1)
                self.assertEqual(rig.install(rig.signed(2), 2), OK)


class Signature(DfuCase):
    """R2: only what the key in the running image signed is ever started. The sender always tells the right hash."""

    def refused(self, rig, data, build=2):
        got = rig.install(data, build)
        self.assertNotEqual(got[0], "ok")
        rig.cycles(2)
        self.assertEqual(rig.state, "limp")
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 1, "whatever is in the slot is not started")
        return got[0]

    def test_whatever_is_not_ours_is_refused(self):
        rig = self.rig()
        good = rig.signed(2)
        image = len(good) - F.SIGNATURE_BLOCK
        flip = bytearray(good)
        flip[image // 2] ^= 1
        whole = bytearray(good[:image])                              # one byte changed and the image made whole again
        whole[image // 2] ^= 1
        whole[-32:] = hashlib.sha256(whole[:-32]).digest()
        longer = bytearray(good)
        struct.pack_into("<I", longer, 4, image + 1)
        cases = {
            "unsigned": good[:image],
            "unsigned, with zeros for a signature": good[:image] + bytes(68),
            "a stranger's key": F.sign(rig.image(2), rig.stranger),
            "a stranger's key, and that key in the image": F.sign(rig.image(2, key=rig.stranger), rig.stranger),
            "one byte of the image": bytes(flip),
            "one byte of the image, whole again": bytes(whole) + good[image:],
            "one byte of r": good[:image + 10] + bytes([good[image + 10] ^ 1]) + good[image + 11:],
            "one byte of s": good[:-1] + bytes([good[-1] ^ 0x80]),
            "the block's version": good[:image] + b"\1" + good[image + 1:],
            "the length in the header": bytes(longer),
            "the signature of another build": good[:image] + rig.signed(3)[-68:],
            "cut short by one byte": good.rstrip(b"\xff")[:-1],        # erased flash reads 0xFF: such a byte at the end is not missing
            "cut short by the signature's half": good[:-32],
            "cut short in the image": good[:image // 2],
        }
        for name, data in cases.items():
            with self.subTest(file=name):
                self.assertEqual(self.refused(rig, data), "dfu_signature")
        self.assertEqual(rig.install(good, 2), OK)

    def test_a_last_byte_that_erased_flash_reads_is_not_missing(self):
        """One signature in 256 ends in 0xFF. Sent without that byte, the whole image lies in the slot all the same, signed by us."""
        rig = self.rig()
        good = next(data for data in iter(lambda: rig.signed(2), None) if data[-1] == 0xFF)
        self.assertEqual(rig.install(good[:-1], 2), OK)
        self.assertEqual(bytes(rig.flash.slots[1][:len(good)]), good)

    def test_an_old_signed_image_and_one_for_something_else(self):
        rig = self.rig(build=5)
        old = rig.signed(4)
        self.assertEqual(rig.begin(old, 4), ("downgrade", 0))
        self.assertEqual(rig.begin(old, 6), OK)                      # the sender lies about the number
        self.assertEqual(rig.chunk(old, 0), ("dfu_image", 3))
        rig.cycles(2)
        for name, kw, want in (("no EduBotics image", {"magic": b"\0\0\0\0"}, ("dfu_image", 1)),
                               ("another board's", {"board_kind": 2}, ("dfu_image", 2)),
                               ("no variant", {"variant": 9}, ("dfu_image", 4)),
                               ("the bench's variant", {"variant": 2}, ("wrong_variant", 0))):
            with self.subTest(image=name):
                data = rig.signed(6, **kw)
                self.assertEqual(rig.begin(data, 6), OK)
                self.assertEqual(rig.chunk(data, 0), want)
                rig.cycles(2)
                self.assertEqual(rig.state, "limp")
        self.assertEqual(rig.flash.log, [], "refused before anything was written")

    def test_a_signed_image_carries_the_next_key(self):
        """Rotation: image 2, signed with the old key, brings the new one; from then on only that one counts."""
        rig = self.rig()
        second = F.new_key()
        self.assertEqual(rig.install(F.sign(rig.image(2, key=second), rig.key), 2), OK)
        rig.restart()
        self.assertEqual(rig.confirm(2), OK)
        self.assertEqual(rig.install(rig.signed(3), 3), ("dfu_signature", 0))
        rig.cycles(2)
        self.assertEqual(rig.install(F.sign(rig.image(3, key=second), second), 3), OK)

    def test_nothing_is_written_into_a_selected_slot(self):
        """The hole the bootloader leaves: it checks no signature. After a good END the other slot is selected; a second
        update that wrote a whole unsigned image there and never ended would be started by the next power cut."""
        rig = self.rig()
        self.assertEqual(rig.install(rig.signed(2), 2), OK)
        unsigned = rig.image(3)
        for wait in (0, 40):                                         # in UPDATE, and after it was left
            rig.silent_for(wait)
            self.assertEqual(rig.begin(unsigned, 3), ("dfu_unconfirmed", 0))
        rig.hello()
        self.assertEqual(rig.begin(unsigned, 3), ("dfu_unconfirmed", 0))
        self.assertEqual(rig.chunk(unsigned, 0), ("dfu_state", 0))
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 2)
        rig.restart(POWER_ON)                                        # rolled back; its slot is free again
        self.assertEqual(rig.running, 1)
        self.assertEqual(rig.begin(unsigned, 3), OK)
        self.assertEqual(rig.send_image(unsigned), OK)
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 1, "whole and unsigned, and not started")

    def test_what_was_refused_is_gone(self):
        """A whole image without our signature is one misread selection away from its start: it does not stay in the slot."""
        rig = self.rig()
        for name, data, changed, want in (("a stranger's", F.sign(rig.image(2), rig.stranger), {}, "dfu_signature"),
                                          ("not what was announced", rig.signed(2), {"sha256": bytes(32)}, "dfu_sha_mismatch")):
            with self.subTest(image=name):
                self.assertEqual(rig.begin(data, 2, **changed), OK)
                self.assertEqual(rig.send_image(data), OK)
                self.assertTrue(F.whole(rig.flash.slots[1]))
                self.assertEqual(rig.ask("DFU_END")[0], want)
                self.assertFalse(F.whole(rig.flash.slots[1]))
                rig.cycles(2)
                self.assertEqual(rig.state, "limp")

    def test_a_selection_that_reads_now_one_thing_and_now_another(self):
        """The power went inside the write of a good update's selection and left a cell half programmed (the check's F16)."""
        taken = 0
        for seed in range(40):
            with self.subTest(seed=seed):
                rig = self.rig(trace=False)
                rig.replayed = False
                self.assertEqual(rig.install(rig.signed(2), 2), OK)
                flash = rig.flash
                flash.marginal, flash.chance = {1: flash.otadata[1]}, random.Random(seed)
                rig.sb.reset(POWER_ON)
                rig.hello()
                if rig.running == 2:
                    continue                                         # read right at once: the good image, on trial
                taken += 1
                unsigned = rig.image(3)
                self.assertEqual(rig.begin(unsigned, 3), OK)
                self.assertEqual(rig.send_image(unsigned), OK)
                if seed % 2:                                         # or the host is gone before
                    self.assertEqual(rig.ask("DFU_END"), ("dfu_signature", 0))
                for _ in range(6):
                    self.assertEqual(rig.restart(POWER_ON)["build_number"], 1, "an image nobody signed runs")
        self.assertGreater(taken, 10)

    def confirmed(self, build=2, **kw):
        """A board whose image came by an update, months ago."""
        rig = self.rig(**kw)
        for n in range(2, build + 1):
            rig.update(n)
        rig.restart(POWER_ON)
        return rig

    def test_no_start_leads_into_a_dead_end(self):
        """The bootloader runs another image than the selected one, for good: whatever went bad, the next update goes on, at the first start and at
        every later one. (Until 2026-12-25 it was refused for ever, for a start read „another image is selected" as „one waits for its restart".)"""
        def spot(rig, slot):
            rig.flash.slots[slot][500] ^= 0xFF

        def half_an_update(rig):
            self.assertEqual(rig.begin(rig.signed(9), 9), OK)
            self.assertEqual(rig.chunk(rig.signed(9), 0), OK)
        for name, build, happens, runs in (
                ("the confirmed image goes bad in slot 1", 2, lambda rig: spot(rig, 1), 1),
                ("the confirmed image goes bad in slot 0", 3, lambda rig: spot(rig, 0), 2),
                ("both entries are unreadable, and slot 0 holds half an image", 2,
                 lambda rig: (spot(rig, 0), rig.flash.otadata.__setitem__(slice(None), [(1, F.ABORTED), None])), 2),
                ("an update has begun, and an entry goes bad", 2, lambda rig: (half_an_update(rig), rig.flash.otadata.__setitem__(1, None)), 2),
                ("the image just selected does not load", 1, lambda rig: (self.assertEqual(rig.install(rig.signed(2), 2), OK), spot(rig, 1)), 1)):
            for starts in (1, 2, 5):
                with self.subTest(what=name, starts=starts):
                    rig = self.confirmed(build)
                    happens(rig)
                    for _ in range(starts):
                        self.assertEqual(rig.restart(POWER_ON)["build_number"], runs)
                    rig.update(10)
                    self.assertEqual((rig.running, rig.restart(POWER_ON)["build_number"]), (10, 10))

    def test_an_image_that_failed_does_not_come_back(self):
        """It lies in slot 0, the one the bootloader takes when it can read no selection: months later one entry goes bad, and a board that worked
        would start what crashes, for ever. So the start that finds it failed has both entries name the running image, once. The failed one stays: it
        is all there is should the running one go bad, and a plug that ended its trial says nothing against it."""
        for ends in ("a crash", "a switch"):
            for gone in (0, 1):
                with self.subTest(trial_ended_by=ends, entry_gone=gone):
                    rig = self.confirmed(2)
                    rig.sb.images[3] = {"crash": 4} if ends == "a crash" else {}
                    self.assertEqual(rig.install(rig.signed(3), 3), OK)
                    ack = rig.restart(POWER_ON)
                    if ends == "a switch":
                        self.assertEqual(rig.running, 3)
                        ack = rig.restart(POWER_ON)
                    self.assertEqual((rig.running, ack["ota_state"], bool(F.whole(rig.flash.slots[0]))), (2, 2, True))
                    self.assertEqual([((e[0] - 1) % 2, e[1]) for e in rig.flash.otadata], [(1, F.VALID)] * 2)
                    rig.flash.log.clear()
                    rig.restart(POWER_ON)
                    self.assertEqual([entry[0] for entry in rig.flash.log if entry[0] != "save"], [], "once, not at every start")
                    rig.flash.otadata[gone] = None
                    self.assertEqual(rig.restart(POWER_ON)["build_number"], 2)
                    rig.update(4)

    def test_one_thing_gone_bad_at_any_moment(self):
        """Every moment of a board's life, and in each of them one selection entry or one slot that can no longer be read: an image of ours runs, and
        the next update goes on. ``alone``: the moments in which the board has one image that can run, and it is that one that goes bad."""
        def half(rig):
            self.assertEqual(rig.begin(rig.signed(8), 8), OK)
            self.assertEqual([rig.chunk(rig.signed(8), k) for k in range(5)], [OK] * 5)

        def installed(rig, **image):
            rig.sb.images[8] = image
            self.assertEqual(rig.install(rig.signed(8), 8), OK)

        def on_trial(rig):
            installed(rig)
            self.assertEqual(rig.restart(POWER_ON)["build_number"], 8)

        def failed(rig):
            on_trial(rig)
            self.assertNotEqual(rig.restart(POWER_ON)["build_number"], 8)

        def crashed(rig):
            installed(rig, crash=PANIC)
            self.assertNotEqual(rig.restart(POWER_ON)["build_number"], 8)
        moments = {"at rest": lambda rig: None, "half an update": half, "installed": installed, "on trial": on_trial, "given up": failed, "crashed": crashed}
        ran, alone = {}, lambda build, moment, bad: bad == "the running image" and (moment in ("half an update", "crashed") or build == 1 and moment == "at rest")
        for build in (1, 2, 3):
            for moment, comes in moments.items():
                for bad in ("entry 0", "entry 1", "the running image", "the other image"):
                    with self.subTest(confirmed=build, moment=moment, bad=bad):
                        rig = self.confirmed(build, trace=False)
                        rig.replayed = False
                        comes(rig)
                        flash = rig.flash
                        slot = flash.running if bad == "the running image" else 1 - flash.running
                        if bad.startswith("entry"):
                            flash.otadata[int(bad[-1])] = None
                        elif len(flash.slots[slot]) > 500:
                            flash.slots[slot][500] ^= 0xFF
                        if alone(build, moment, bad):
                            with self.assertRaisesRegex(RuntimeError, "a brick|recursion"):
                                rig.restart(POWER_ON)
                            continue
                        for _ in range(2):
                            ack = rig.restart(POWER_ON)
                        runs = ack["build_number"]
                        self.assertIn(runs, (*range(1, build + 1), 8))
                        self.assertEqual(rig.flash.image[:len(rig.image(runs))], rig.image(runs))
                        if ack["ota_state"] == 1:
                            rig.cycles(120)
                            self.assertEqual(rig.confirm(runs), OK)
                        rig.update(20)
                        self.assertEqual(rig.restart(POWER_ON)["build_number"], 20)
                        ran[moment, bad] = ran.get((moment, bad), ()) + (runs,)
        self.assertEqual(len(ran), len(moments) * 4 - 2)

    def test_a_running_image_whose_entry_reads_new_takes_the_next_update(self):
        """The confirmed image is gone, and in the entry of the old one, which runs, a bit of „valid" (2) is lost: „new" (0). The bootloader never leaves
        that to a running image, and the core takes it for settled; so does ``keep``, or no update would go on ever again (the third look's F-B)."""
        rig = self.confirmed(2)
        rig.flash.slots[1][500] ^= 0xFF
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 1)
        rig.flash.otadata = [None if e is None else (e[0], F.NEW if (e[0] - 1) % 2 == 0 else e[1]) for e in rig.flash.otadata]
        self.assertEqual([e[1] for e in rig.flash.otadata if (e[0] - 1) % 2 == 0], [F.NEW])
        self.assertEqual(rig.restart(POWER_ON)["ota_state"], 0)
        rig.update(10)

    def test_a_start_writes_no_selection(self):
        """An image that did not load once, a supply that sagged while it was read, is tried again at the next start; the one that ran meanwhile has
        not put itself in its place."""
        rig = self.confirmed()
        rig.flash.slots[1][500] ^= 0xFF
        was, rig.flash.log[:] = list(rig.flash.otadata), []
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 1)
        rig.cycles(300)
        self.assertEqual(rig.confirm(1), OK, "what the arm link asks of any board; there is nothing to confirm")
        self.assertEqual((rig.flash.otadata, [entry[0] for entry in rig.flash.log if entry[0] != "save"]), (was, []))
        rig.flash.slots[1][500] ^= 0xFF
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 2)

    def test_from_the_first_byte_on_both_entries_name_the_running_image(self):
        """So nothing that goes bad in one of them leads a start to what is just being written, which is not even signed."""
        for build in (1, 2, 3):
            for before in ("as it is", "after an update that was given up", "after a fallback"):
                with self.subTest(running=build, before=before):
                    rig = self.confirmed(build)
                    if before == "after an update that was given up":
                        self.assertEqual(rig.begin(rig.signed(8), 8), OK)
                        self.assertEqual(rig.chunk(rig.signed(8), 0), OK)
                        rig.hello()
                    elif before == "after a fallback" and build > 1:
                        rig.flash.slots[rig.flash.running][500] ^= 0xFF
                        rig.restart(POWER_ON)
                    data, slot = rig.signed(9), rig.flash.running
                    self.assertEqual(rig.begin(data, 9), OK)
                    self.assertEqual(rig.chunk(data, 0), OK)
                    self.assertEqual([((e[0] - 1) % 2, e[1]) for e in rig.flash.otadata], [(slot, F.VALID)] * 2)
                    runs = rig.running
                    for gone in (0, 1):
                        kept, rig.flash.otadata[gone] = rig.flash.otadata[gone], None
                        self.assertEqual(rig.restart(POWER_ON)["build_number"], runs)
                        rig.flash.otadata[gone] = kept

    def test_an_image_on_trial_never_confirms_itself(self):
        """Neither by an update it is asked for, nor when its own entry cannot be read at the start: the kept record says that it is on trial."""
        for name, spoil in (("its entry says so", False), ("its entry is unreadable", True)):
            with self.subTest(trial=name):
                rig = self.rig()
                self.assertEqual(rig.install(rig.signed(2), 2), OK)
                boot = rig.flash.boot
                if spoil:
                    def spoiled(rig=rig, boot=boot):
                        slot = boot()
                        rig.flash.otadata = [None if e is not None and e[1] == F.PENDING else e for e in rig.flash.otadata]
                        rig.flash.boot = boot
                        return slot
                    rig.flash.boot = spoiled
                ack = rig.restart()
                self.assertEqual((ack["build_number"], ack["ota_state"]), (2, 1))
                self.assertEqual(rig.begin(rig.signed(3), 3), ("dfu_unconfirmed", 0))
                rig.cycles(120)
                self.assertEqual(rig.confirm(2), OK)
                self.assertEqual(rig.restart(POWER_ON)["build_number"], 2, "a confirm that only says so is none")
                rig.update(3)
                self.assertEqual(rig.running, 3)


class Valid(DfuCase):
    def test_marked_valid_only_after_confirm(self):
        rig = self.rig()
        self.assertEqual(rig.install(rig.signed(2), 2), OK)
        ack = rig.restart()
        self.assertEqual((ack["build_number"], ack["ota_state"]), (2, 1), "pending_verify")
        self.assertEqual(rig.ask("DFU_CONFIRM", build_number=2), ("dfu_state", 0), "before the self-test's 100 cycles")
        rig.sb.run_cycles(99 - rig.view()["cycle"])
        self.assertEqual(rig.ask("DFU_CONFIRM", cycles=0, build_number=2), ("dfu_state", 0))
        ack = rig.restart(POWER_ON)
        self.assertEqual((ack["build_number"], ack["ota_state"]), (1, 2), "nobody confirmed: the old image, rolled_back")
        self.assertEqual(rig.install(rig.signed(2), 2), OK)
        rig.restart()
        self.assertEqual(rig.confirm(2), OK)
        self.assertEqual(rig.hello()["ota_state"], 0)
        for reason in (POWER_ON, PANIC, TASK_WDT):
            self.assertEqual(rig.restart(reason)["build_number"], 2)

    def test_confirm_names_the_image_that_runs(self):
        rig = self.rig()
        self.assertEqual(rig.ask("DFU_CONFIRM", build_number=1), OK, "a confirmed one: nothing to do")
        self.assertEqual(rig.flash.log, [])
        self.assertEqual(rig.ask("DFU_CONFIRM", build_number=2), ("dfu_state", 0))
        rig.install(rig.signed(2), 2)
        rig.restart()
        self.assertEqual(rig.confirm(1), ("dfu_state", 0))
        self.assertEqual(rig.confirm(3), ("dfu_state", 0))
        self.assertEqual(rig.confirm(2), OK)

    def test_an_arm_that_answers_worse_is_not_confirmed(self):
        """The board compares the probe with the one before the update, whoever asks, and after any time."""
        rig = self.rig()
        self.assertEqual(rig.install(rig.signed(2), 2), OK)
        rig.bus.set_silent(3, True)
        self.assertEqual(NAME_OF_CODE[rig.restart()["probe_code"]], "missing")
        missing = {name: value for value, name in NAME_OF_CODE.items()}["missing"]
        self.assertEqual(rig.confirm(2), ("dfu_unconfirmed", missing))
        rig.bus.set_silent(3, False)                                 # the cable is back: re-probed every second
        rig.silent_for(1.5)
        self.assertEqual(rig.confirm(2), OK)

    def test_what_counts_is_the_arm_when_the_update_began(self):
        def fault(rig):
            rig.bus.servo(3).poke_u16(16, 0)                         # Max_Torque_Limit 0: a leader's servo
        nothing = lambda rig: None  # noqa: E731
        for name, at_start, since, after, want in (
                ("off since the board's start", lambda rig: silent_arm(rig, True), nothing, nothing, "ok"),
                ("off since the start, and switched on meanwhile", lambda rig: silent_arm(rig, True), nothing, lambda rig: silent_arm(rig, False), "ok"),
                ("one servo's plug out since the start", lambda rig: rig.bus.set_silent(4, True), nothing, nothing, "ok"),
                ("a fault that came after the start: a limp arm is not probed again while it is well", nothing, fault, nothing, "ok"),
                ("a fault that came with the update", nothing, nothing, fault, "dfu_unconfirmed"),
                ("well, and switched off meanwhile", nothing, nothing, lambda rig: silent_arm(rig, True), "dfu_unconfirmed")):
            with self.subTest(arm=name):
                rig = self.rig()
                at_start(rig)
                rig.restart(POWER_ON)
                rig.cycles(20)
                since(rig)
                self.assertEqual(rig.install(rig.signed(2), 2), OK)
                after(rig)
                rig.restart()
                self.assertEqual(rig.confirm(2)[0], want)

    def test_a_transfer_that_ends_goes_back_to_what_the_probe_found(self):
        rig = self.rig()
        servo = rig.bus.servo(3)
        limit = int.from_bytes(bytes(servo.reg[16:18]), "little")    # Max_Torque_Limit: 0 is a leader's servo
        servo.poke_u16(16, 0)
        rig.cycles(2)
        self.assertEqual(rig.state, "limp", "a limp arm is not probed again while it is well")
        self.assertEqual(rig.begin(rig.signed(2), 2), OK)
        rig.hello()
        rig.cycles(2)
        self.assertEqual(rig.state, "provision_fault")
        servo.poke_u16(16, limit)
        rig.silent_for(1.5)
        self.assertEqual(rig.state, "limp")

    def test_a_record_that_cannot_be_written_stops_no_update(self):
        """Then nothing can be banned and nothing compared; the update itself goes on."""
        for name, silent in (("a sound arm", False), ("an arm that answers worse", True)):
            with self.subTest(arm=name):
                rig = self.rig()
                rig.update(2)                                        # a record with a trial's marks in it, then the last write
                rig.flash.broken.add("save")
                self.assertEqual(rig.install(rig.signed(3), 3), OK)
                silent_arm(rig, silent)
                rig.restart()
                self.assertEqual(rig.confirm(3), OK)
                self.assertEqual(rig.restart(POWER_ON)["build_number"], 3)
                self.assertEqual(rig.begin(rig.signed(2), 2), ("downgrade", 0), "the running image's own number stands in")
        rig = self.rig()
        rig.flash.broken.add("save")
        for _ in range(4):
            self.assertEqual(rig.install(rig.signed(2), 2), OK)
            rig.restart()
            self.assertEqual(rig.restart(PANIC)["build_number"], 1)
        self.assertEqual(rig.ask("PROV_CHALLENGE")[0], "busy", "just started")
        rig.silent_for(2.1)
        self.assertEqual(rig.ask("PROV_CHALLENGE"), ("dfu_flash", 0), "a nonce whose number is not kept is never given out")

    def test_a_fault_from_before_may_stay(self):
        bus = fs.v1_arm(present=HOME, gravity=False)
        bus.set_silent(3, True)
        rig = self.rig(bus)
        self.assertEqual(rig.install(rig.signed(2), 2), OK)
        rig.restart()
        self.assertEqual(rig.confirm(2), OK)

    def test_not_in_a_motion(self):
        rig = self.rig()
        rig.install(rig.signed(2), 2)
        rig.restart()
        self.assertEqual(torqued_board(rig), "ok")
        end = [HOME[0] + 600, *HOME[1:]]
        rig.cycles(110)
        self.assertEqual(rig.traj([(0, HOME), (1_000_000, end)]), "ok")
        self.assertEqual(rig.ask("DFU_CONFIRM", build_number=2), ("busy", 0))
        rig.run_us(1_500_000)
        self.assertEqual(rig.ask("DFU_CONFIRM", build_number=2), OK, "and in a hold it may")

    def test_the_flash_refuses_the_confirm(self):
        rig = self.rig()
        rig.install(rig.signed(2), 2)
        rig.restart()
        rig.flash.broken.add("confirm")
        self.assertEqual(rig.confirm(2), ("dfu_flash", 0))
        rig.flash.broken.clear()
        self.assertEqual(rig.confirm(2), OK, "it is asked again")


class Rejected(DfuCase):
    """Only an image that ended its own trial three times is banned (notes §4, §6): each cause of the next start by itself."""

    def trial(self, rig, reason=None, build=2, end=None):
        """An installed image's trial and its end: a reset for ``reason``, or what ``end`` does. The old one runs again."""
        self.assertEqual(rig.install(rig.signed(build), build), OK)
        ack = rig.restart()
        self.assertEqual((ack["build_number"], ack["ota_state"]), (build, 1))
        ack = rig.restart(reason) if end is None else end()
        self.assertEqual((ack["build_number"], ack["ota_state"]), (1, 2))

    def banned(self, build=2, trials=3, **board):
        rig = self.rig(**board)
        for _ in range(trials):
            self.trial(rig, PANIC, build)
        return rig

    def test_three_trials_that_the_image_ended(self):
        for name, reasons in (("panic", (PANIC,) * 3), ("interrupt watchdog", (INT_WDT,) * 3), ("task watchdog", (TASK_WDT,) * 3),
                              ("another watchdog", (OTHER_WDT,) * 3), ("the bus monitor's restart", (SOFTWARE,) * 3),
                              ("each time another way", (PANIC, SOFTWARE, TASK_WDT))):
            with self.subTest(cause=name):
                rig = self.rig()
                for k, reason in enumerate(reasons):
                    self.assertEqual(rig.begin(rig.signed(2), 2), OK, f"after {k} trials")
                    rig.hello()                                      # this transfer is left; the trial takes one of its own
                    self.trial(rig, reason)
                self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_rejected", 0))
                rig.restart(POWER_ON)
                self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_rejected", 0), "for good")
                rig.update(3)
                self.assertEqual(rig.begin(rig.signed(2), 2)[0], "dfu_rejected")

    def test_a_restart_somebody_asked_for_says_nothing(self):
        """REBOOT under a trial: the arm link's when the arm answers worse, or an update-only session's, or a bench tool's."""
        for name, kind in (("the arm link", 1), ("the provisioning tool", 2), ("a bench tool", 3), ("an update-only session", 4)):
            with self.subTest(host=name):
                rig = self.rig()
                for _ in range(5):
                    self.trial(rig, end=lambda rig=rig, kind=kind: (rig.hello(kind), rig.restart())[1])
                    rig.hello(1)
                rig.restart(PANIC)                                   # nor does the old image's own crash afterwards
                rig.update(2)
                self.assertEqual(rig.running, 2)

    def test_a_restart_asked_for_in_every_state(self):
        """Whatever the arm does meanwhile, REBOOT is no evidence; also where flash may not be written otherwise."""
        def by_hand(rig):
            rig.bus.servo(3).poke(40, 1)
        for name, before, prepare, state in (
                ("limp", None, None, "limp"), ("the arm holds", None, torqued_board, "hold"),
                ("one servo switched on by hand", by_hand, None, "mixed_torque"),
                ("no servo answers", None, lambda rig: silent_arm(rig, True), "limp"),
                ("no servo answered at the start either", lambda rig: silent_arm(rig, True), None, "bus_silent")):
            with self.subTest(arm=name):
                rig = self.rig()
                for _ in range(4):
                    self.assertEqual(rig.install(rig.signed(2), 2), OK)
                    if before:
                        before(rig)
                    rig.restart()
                    if prepare:
                        prepare(rig)
                    rig.cycles(12)
                    self.assertEqual(rig.state, state)
                    self.assertEqual(rig.restart()["build_number"], 1)
                    silent_arm(rig, False)
                    rig.silent_for(1.5)
                    self.assertEqual(rig.ask("TORQUE_OFF", mask=0x3F)[0], "ok")
                    rig.cycles(12)
                rig.update(2)

    def test_a_pulled_plug_says_nothing(self):
        for name, reason in (("the plug, the RESET key, a port opened with DTR and RTS", POWER_ON),
                             ("a weak supply", BROWN_OUT), ("deep sleep", DEEP_SLEEP), ("unknown", 0)):
            with self.subTest(cause=name):
                rig = self.rig()
                for _again in range(12):                             # as often as somebody pulls it
                    self.trial(rig, reason)
                rig.update(2)
                self.assertEqual(rig.running, 2)

    def test_pulled_plugs_between_do_not_forget(self):
        rig = self.rig()
        for reason in (PANIC, POWER_ON, PANIC, POWER_ON, BROWN_OUT):
            self.trial(rig, reason)
        self.assertEqual(rig.begin(rig.signed(2), 2), OK)
        rig.hello()
        self.trial(rig, PANIC)
        self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_rejected", 0))

    def test_a_newer_build_begins_at_nothing(self):
        """And so does the older one after it: two trials long ago and one today are no three."""
        rig = self.banned(2, trials=2)
        self.trial(rig, POWER_ON, build=3)                           # installed, and the plug pulled: enough to forget build 2
        self.trial(rig, PANIC, build=2)
        self.assertEqual(rig.begin(rig.signed(2), 2), OK)
        rig.hello()
        self.trial(rig, PANIC, build=3)
        self.assertEqual(rig.begin(rig.signed(3), 3), OK)
        rig = self.banned(3, trials=2)
        self.trial(rig, PANIC, build=2)                              # nor do a newer one's trials count for an older one
        self.assertEqual(rig.begin(rig.signed(2), 2), OK)

    def test_an_image_that_dies_at_its_start(self):
        rig = self.rig(images={2: {"crash": PANIC}})
        for _ in range(3):
            self.assertEqual(rig.install(rig.signed(2), 2), OK)
            ack = rig.restart()
            self.assertEqual((ack["build_number"], ack["ota_state"]), (1, 2))
        self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_rejected", 0))

    def test_a_self_test_that_fails(self):
        """P7's image, built with ``--fail-self-test``: it restarts itself, the old one runs; after three times it is not taken."""
        rig = self.rig(variant=2, host_kind=3, images={2: {"defines": ("BP_BENCH_FAIL_SELF_TEST",)}})
        data = rig.signed(2, variant=2)
        for _ in range(3):
            self.assertEqual(rig.install(data, 2), OK)
            ack = rig.restart()
            self.assertEqual((ack["build_number"], ack["ota_state"]), (1, 2))
        self.assertEqual({reason for _t, reason in rig.sb.resets}, {SOFTWARE})
        self.assertEqual(rig.begin(data, 2), OK, "a bench's session tells the variant with chunk 0")
        self.assertEqual(rig.chunk(data, 0), ("dfu_rejected", 0))

    def test_the_verdict_is_given_once(self):
        """The old image's own crash, any time later, is not held against the image that was rolled back; also when the selection goes on saying
        „failed" at every start, for the flash does not take the write that ends that."""
        for reason in (POWER_ON, PANIC):
            for broken in ((), ("keep",)):
                with self.subTest(end=reason, broken=broken):
                    rig = self.rig()

                    def ends(rig=rig, broken=broken, reason=reason):
                        rig.flash.broken = set(broken)
                        return rig.restart(reason)
                    self.trial(rig, end=ends)
                    for _ in range(4):
                        rig.restart(PANIC)
                        rig.restart(TASK_WDT)
                    rig.flash.broken = set()
                    rig.update(2)

    def test_an_image_that_never_started_is_not_judged(self):
        """The old image itself dies between the record and the selection."""
        rig = self.rig()
        for _ in range(4):
            rig.flash.broken.add("select")
            self.assertEqual(rig.install(rig.signed(2), 2), ("dfu_flash", 0))
            rig.flash.broken.clear()
            self.assertEqual(rig.restart(PANIC)["build_number"], 1)
        rig.update(2)

    def test_the_record_holds_eight(self):
        rig = self.rig(trace=False)
        rig.replayed = False
        for build in range(2, 12):
            for _ in range(3):
                self.trial(rig, PANIC, build)
        for build in range(4, 12):
            self.assertEqual(rig.begin(rig.signed(build), build)[0], "dfu_rejected", build)
        self.assertEqual(rig.begin(rig.signed(3), 3), OK, "the oldest two made room: they would only be rolled back again")

    def test_a_record_of_another_length(self):
        """A later firmware adds to the record's end; what an older one reads or writes stays what it means."""
        rig = self.banned()
        rig.flash.record += b"\x55" * 40
        rig.restart(POWER_ON)
        self.assertEqual(rig.begin(rig.signed(2), 2), ("dfu_rejected", 0))
        rig.flash.record = rig.flash.record[:16]                     # and one that knows no rejected builds
        rig.restart(POWER_ON)
        self.assertEqual(rig.begin(rig.signed(2), 2), OK)


class Variant(DfuCase):
    def test_other_variant_refused_outside_bench(self):
        rig = self.rig(build=3)
        bench = rig.signed(9, variant=2)
        self.assertEqual(rig.begin(bench, 9), OK)
        self.assertEqual(rig.chunk(bench, 0), ("wrong_variant", 0))
        rig.hello(host_kind=3)
        self.assertEqual(rig.install(bench, 9), OK, "in a bench's session, and signed with this board's key")
        self.assertEqual(rig.restart()["variant"], 2)
        self.assertEqual(rig.confirm(9), OK)
        prod = rig.signed(4)
        self.assertEqual(rig.install(prod, 4), OK, "the bench's number 9 does not stand in the way of prod's 4")
        self.assertEqual(rig.restart()["variant"], 1)
        self.assertEqual(rig.confirm(4), OK)
        old = rig.signed(8, variant=2)
        self.assertEqual(rig.begin(old, 8), OK)
        self.assertEqual(rig.chunk(old, 0), ("downgrade", 0), "each variant has its own counter")


class Abort(DfuCase):
    def test_thirty_seconds_without_a_frame_and_new_hello_abort(self):
        rig = self.rig()
        rig.heartbeat(50_000)
        data = rig.signed(2)
        self.assertEqual(rig.begin(data, 2), OK)
        self.assertEqual(rig.chunk(data, 0), OK)
        rig.run_us(29_900_000)
        self.assertEqual(rig.state, "update")
        self.assertEqual(rig.chunk(data, 1), OK, "every frame begins the 30 s anew")
        rig.run_us(29_900_000)
        self.assertEqual(rig.state, "update")
        rig.run_us(200_000)
        self.assertEqual(rig.state, "limp")
        self.assertEqual(len(rig.h.events("dfu_aborted")), 1)
        self.assertEqual(rig.chunk(data, 2), ("dfu_state", 0))
        self.assertEqual(rig.begin(data, 2), OK, "and it begins from the start")
        self.assertEqual(rig.chunk(data, 2), ("dfu_offset", 0))
        self.assertEqual(rig.send_image(data), OK)
        rig.hello()
        rig.cycles(2)
        self.assertEqual(rig.state, "limp")
        self.assertEqual(len(rig.h.events("dfu_aborted")), 2)
        self.assertEqual(rig.ask("DFU_END"), ("dfu_state", 0))
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 1)

    def test_an_installed_image_waits_for_the_next_start(self):
        """The app dies between END and REBOOT: the board goes on with the old image and starts the new one next."""
        rig = self.rig()
        self.assertEqual(rig.install(rig.signed(2), 2), OK)
        rig.silent_for(31)
        self.assertEqual(rig.state, "limp")
        self.assertEqual(rig.h.events("dfu_aborted"), [], "nothing was aborted")
        self.assertEqual(rig.do("ENERGISE"), "ok", "the arm works meanwhile")
        self.assertEqual(rig.restart(POWER_ON)["build_number"], 2)
        self.assertEqual(rig.confirm(2), OK)

    def test_a_hello_right_after_begin(self):
        """BEGIN is still on its way to the bus task when the HELLO comes; and the next session's BEGIN right behind."""
        rig = self.rig()
        data = rig.signed(2)
        rig.send("DFU_BEGIN", size=len(data), sha256=bytes(32), build_number=2)
        rig.hello()
        first = rig.begin(data, 2)
        self.assertEqual(first, OK)
        self.assertEqual(rig.state, "update")
        self.assertEqual(rig.send_image(data), OK)
        self.assertEqual(rig.ask("DFU_END"), OK)

    def test_an_aborted_update_goes_back_to_the_state_before(self):
        bus = fs.v1_arm(present=HOME, gravity=False)
        bus.set_silent(3, True)
        rig = self.rig(bus)
        self.assertEqual(rig.begin(rig.signed(2), 2), OK)
        rig.hello()
        rig.cycles(2)
        self.assertEqual(rig.state, "provision_fault")
        bus.set_silent(3, False)
        rig.silent_for(1.5)
        self.assertEqual(rig.state, "limp", "and the board asks its arm again every second")


class Unconfirmed(DfuCase):
    def test_no_update_and_no_provisioning_under_a_trial(self):
        rig = self.rig()
        rig.install(rig.signed(2), 2)
        self.assertEqual(rig.restart()["ota_state"], 1)
        rig.cycles(210)
        self.assertEqual(rig.begin(rig.signed(3), 3), ("dfu_unconfirmed", 0))
        self.assertEqual(rig.ask("PROV_CHALLENGE"), ("dfu_unconfirmed", 0))
        self.assertEqual(rig.confirm(2), OK)
        self.assertEqual(rig.begin(rig.signed(3), 3), OK)

    def test_the_ways_out(self):
        """The arm answers worse, so the confirm is refused: a restart brings the old image, which takes the next one."""
        for name, reason in (("REBOOT", None), ("the power switch", POWER_ON)):
            with self.subTest(way=name):
                rig = self.rig()
                rig.install(rig.signed(2), 2)
                rig.restart()
                self.assertEqual(rig.restart(reason)["build_number"], 1)
                self.assertEqual(rig.install(rig.signed(3), 3), OK)


class IdleClock(DfuCase):
    def test_the_carried_age_does_no_harm(self):
        """The 300 s without a host go on across the restarts of an update (B09). It begins and ends limp, so there is
        nothing to let go of, however old the last heartbeat is; and an arm energised afterwards counts anew."""
        rig = self.rig()
        rig.heartbeat(50_000)
        self.assertEqual(rig.do("ENERGISE"), "ok")
        rig.heartbeat(None)
        self.assertEqual(rig.ask("TORQUE_OFF", mask=ALL, reserved=0), OK)
        rig.silent_for(280)
        mark = rig.mark()
        self.assertEqual(rig.install(rig.signed(2), 2), OK)
        rig.restart()
        rig.silent_for(60)                                           # 340 s after the last heartbeat
        self.assertEqual((rig.writes(mark), rig.latch, rig.h.events("idle_torque_off")), ([], 0, []))
        self.assertEqual(rig.confirm(2), OK)
        self.assertEqual(rig.do("ENERGISE"), "ok")
        rig.silent_for(290)
        self.assertEqual([rig.bus.torque(sid) for sid in range(1, 7)], [1] * 6)
        rig.silent_for(20)
        self.assertEqual([rig.bus.torque(sid) for sid in range(1, 7)], [0] * 6)


class NoUpdatePath(unittest.TestCase):
    def test_a_build_without_one_says_so(self):
        """diag, and a board without the flash's functions."""
        from edubotics_devboard.rig import Rig
        hostbuild.need_compiler(self)
        rig = Rig()
        rig.cycles(2)
        rig.session()
        for name, fields in (("DFU_BEGIN", {"size": 4096, "sha256": bytes(32), "build_number": 2}), ("REBOOT", {}),
                             ("DFU_DATA", {"offset": 0, "data": b"x"}), ("DFU_END", {}), ("DFU_CONFIRM", {"build_number": 1}),
                             ("PROV_CHALLENGE", {}), ("PROV_UNLOCK", {"sig": bytes(64)}), ("PASSTHROUGH_END", {})):
            self.assertEqual(rig.do(name, **fields), "not_in_variant", name)
        rig.close()


class Constants(unittest.TestCase):
    def test_the_same_numbers_everywhere(self):
        """The core's, the simulated flash's and the image's own header."""
        with open(os.path.join(_REPO, "native", "firmware", "core", "dfu.h"), encoding="utf-8") as fh:
            dfu = dict(re.findall(r"#define (BP_DFU_\w+) (\d+)u?", fh.read()))
        self.assertEqual((int(dfu["BP_DFU_CHUNK"]), int(dfu["BP_DFU_DESC_OFFSET"])), (CHUNK, F.DESC_AT))
        with open(os.path.join(_REPO, "native", "firmware", "hat_a", "partitions.csv"), encoding="utf-8") as fh:
            self.assertEqual(set(re.findall(r"(?m)^ota_\d,.*(0x[0-9A-F]+),\s*$", fh.read())), {f"{F.SLOT_SIZE:#X}".replace("X", "x")})


# ── the planted faults ─────────────────────────────────────────────────────
# what is planted: (file, the text, what replaces it) → the test that must go red
FAULTS = {
    "the counter alone": ([('dfu.c', 'if (variant == BP_VARIANT && build <= d->board->info.build_number) return BP_CODE_DOWNGRADE;',
         '')], NeverDowngrade,
        "test_an_empty_counter_counts_as_the_running_number"),
    "the running number alone": ([('dfu.c', 'return build >= d->record.highest[variant - 1u] ? BP_RESULT_OK : BP_CODE_DOWNGRADE;',
         'return BP_RESULT_OK;')], NeverDowngrade,
        "test_the_counter_outlives_the_image_it_came_from"),
    "the last, short chunk is asked for again": ([("dfu.c", "(d->written + BP_DFU_CHUNK - 1u) / BP_DFU_CHUNK", "d->written / BP_DFU_CHUNK")],
                                                 Transfer, "test_a_whole_image_waits_for_nothing_more"),
    "an equal build passes": ([('dfu.c', 'build <= d->board->info.build_number)',
         'build < d->board->info.build_number)')], NeverDowngrade,
        "test_lower_build_number_refused"),
    "the books are not finished": ([("dfu.c", "        settle(r, variant, build); /* confirmed;", "        return 0; /* confirmed;")],
                                   NeverDowngrade, "test_an_empty_counter_counts_as_the_running_number"),
    "a held arm may be updated": ([("kernel.c", "k->state != S_PROVISION_FAULT && k->state != S_MIXED)\n        return BP_CODE_DFU_STATE;",
                                    "k->state != S_PROVISION_FAULT && k->state != S_MIXED && k->state != S_HOLD)\n        return BP_CODE_DFU_STATE;"),
                                   ("kernel.c", "    if (k->torque_mask & ALL) return BP_CODE_DFU_STATE;\n    refusal = arm_refusal(k, detail);\n"
                                    "    if (refusal != BP_RESULT_OK) return refusal;\n    probe_again(k, k->board_us);\n"
                                    "    refusal = arm_refusal(k, detail);\n", "    probe_again(k, k->board_us);\n    refusal = *detail = 0;\n    (void)arm_refusal;\n")],
                                  States, "test_refused_while_moving_or_teleop"),
    "by the last reading, not by one of now": ([("kernel.c", "UPDATE */\n    if (k->torque_mask & ALL) return", "UPDATE */\n    if ((k->torque_mask | k->torque_read_mask) & ALL) return")],
                                               States, "test_a_servo_that_has_just_been_switched_off_is_off"),
    "the last reading outlives the answer": ([("kernel.c", "    k->torque_read_mask = 0; /* they have just said so */\n", "")],
                                             States, "test_a_servo_that_has_just_been_switched_off_is_off"),
    "a refusal changes the belief": ([("kernel.c", "    refusal = arm_refusal(k, detail);\n    if (refusal != BP_RESULT_OK) return refusal;\n    probe_again(k, k->board_us);\n",
                                       "    probe_again(k, k->board_us);\n")], States, "test_the_board_goes_by_what_the_servos_say"),
    "who came after the start is not asked": ([("kernel.c", "    probe_again(k, k->board_us);\n    refusal = arm_refusal(k, detail);\n    if (refusal != BP_RESULT_OK) "
                                                "return refusal;\n    k->torque_read_mask", "    probe_again(k, k->board_us);\n    k->torque_read_mask")],
                                              States, "test_a_servo_that_comes_with_the_update"),
    "a servo that says nothing counts as off": ([("kernel.c", "    return silent ? BP_CODE_DFU_STATE : BP_RESULT_OK;\n", "    return BP_RESULT_OK;\n")],
                                                States, "test_the_board_goes_by_what_the_servos_say"),
    "the last probe's servos alone": ([("kernel.c", "k->board->met_ids & ALL", "k->board->probe.seen_ids & ALL")],
                                      States, "test_a_servo_the_last_probe_missed_is_still_unknown"),
    "a HAT without an arm takes none": ([("kernel.c", "k->board->met_ids & ALL", "ALL")], States, "test_a_board_that_has_met_no_servo_takes_its_update"),
    "only from LIMP": ([("kernel.c", "if (k->state != S_BUS_SILENT && k->state != S_LIMP && k->state != S_PROVISION_FAULT && k->state != S_MIXED)",
                         "if (k->state != S_LIMP)")], NeverDowngrade, "test_dfu_from_provision_fault"),
    "TORQUE_OFF leaves UPDATE": ([("kernel.c", "        k->state == S_UPDATE || k->state == S_PASSTHROUGH)\n        return;", "        0)\n        return;")],
                                 States, "test_nothing_but_the_update_leaves_update"),
    "a restart in a motion": ([("kernel.c", "if (state == S_BOOT_PROBING || moving_state(state) || mode_state(state)) return BP_CODE_BAD_MODE;", "(void)state;")],
                              States, "test_a_restart_only_while_nothing_moves"),
    "a restart with a command under way": ([("kernel.c", "    if (k->waiting != 0u) return BP_CODE_BUSY;\n", "")], States,
                                           "test_a_restart_only_while_nothing_moves"),
    "any offset is taken": ([("dfu.c", "    if (m->offset != d->written) {", "    if (0) {")], Transfer, "test_offset_acks_and_resume"),
    "the detail counts bytes": ([("dfu.c", "    if (m->offset != d->written) {\n        *detail = waits_for(d);",
                                  "    if (m->offset != d->written) {\n        *detail = (uint16_t)d->written;")], Transfer, "test_offset_acks_and_resume"),
    "a short chunk is taken": ([("dfu.c", "if (m->len != (left < BP_DFU_CHUNK ? left : BP_DFU_CHUNK)) return BP_CODE_BAD_LENGTH;", "(void)left;")],
                               Transfer, "test_chunks_have_one_length"),
    "END before the end": ([("dfu.c", "    if (d->written != d->size) {", "    if (0) {")], Transfer, "test_offset_acks_and_resume"),
    "no size bound": ([("dfu.c", " || m->size > d->hal->slot_size)", ")")], Transfer, "test_size_bounds"),
    "no smallest size": ([("dfu.c", "if (m->size < BP_DFU_DESC_OFFSET + BP_DFU_DESC_SIZE || ", "if (")], Transfer, "test_size_bounds"),
    "the hash is not compared": ([("dfu.c", " || memcmp(sha256, d->sha256, sizeof sha256) != 0)", ")")], Transfer, "test_sha_mismatch_refused"),
    "a refusal leaves the board in UPDATE": ([("dfu.c", "    stop(d, BP_DFU_LEAVE);\n    return code;", "    d->phase = BP_DFU_IDLE;\n    return code;")],
                                             Transfer, "test_sha_mismatch_refused"),
    "a failed write is taken for a good one": ([("dfu.c", "if (!d->hal->write(ctx, m->data, m->len)) return", "if (d->hal->write(ctx, m->data, m->len) < 0) return")],
                                               Transfer, "test_the_flash_refuses"),
    "a failed selection leaves the slot free": ([("dfu.c", "    d->selected = 1; /* whatever comes of it: a slot that may be selected is not written again before a restart */\n    if (!d->hal->select(ctx)) return fail(d, BP_CODE_DFU_FLASH);\n",
                                                 "    if (!d->hal->select(ctx)) return fail(d, BP_CODE_DFU_FLASH);\n    d->selected = 1;\n")],
                                                Transfer, "test_the_flash_refuses"),
    "a duplicate is written again": ([("kernel.c", "if (known->state == 2u) bp_board_link_ack(", "if (known->state == 2u && of_the_link_side(m->type)) break;\n        if (known->state == 2u) bp_board_link_ack(")],
                                     Transfer, "test_a_command_sent_twice_is_done_once"),
    "the signature is not asked": ([('dfu.c', '    if (!d->hal->finish(ctx)) return refused(d, BP_CODE_DFU_SIGNATURE);',
         '    (void)d->hal->finish(ctx);')], Signature,
        "test_whatever_is_not_ours_is_refused"),
    "any magic": ([("dfu.c", 'if (memcmp(desc, "EDBD", 4) != 0) {', "if (0) {")], Signature, "test_an_old_signed_image_and_one_for_something_else"),
    "any board": ([("dfu.c", "} else if (desc[9] != BP_BOARD_KIND_HAT_A) {", "} else if (0) {")], Signature,
                  "test_an_old_signed_image_and_one_for_something_else"),
    "the sender's build number is believed": ([("dfu.c", "} else if (le32(desc + 4) != d->build) {", "} else if (0 && le32(desc + 4) != d->build) {")], Signature,
                                              "test_an_old_signed_image_and_one_for_something_else"),
    "any variant number": ([("dfu.c", "} else if (variant < BP_VARIANT_PROD || variant > BP_VARIANT_DIAG) {", "} else if (0) {")], Signature,
                           "test_an_old_signed_image_and_one_for_something_else"),
    "an update into the selected slot": ([("dfu.c", "    if (bp_dfu_unsettled(d)) return BP_CODE_DFU_UNCONFIRMED;", "    if (d->pending) return BP_CODE_DFU_UNCONFIRMED;")],
                                         Signature, "test_nothing_is_written_into_a_selected_slot"),
    "the failed image comes back": ([("dfu.c", "    if (other_aborted && !pending) (void)hal->keep(ctx);\n", "")], Signature,
                                    "test_an_image_that_failed_does_not_come_back"),
    "an update begins without its own selection": ([("dfu.c", "        if (!d->hal->keep(ctx) || !d->hal->begin(ctx))", "        if (!d->hal->begin(ctx))")], Signature,
                                                    "test_from_the_first_byte_on_both_entries_name_the_running_image"),
    "an unreadable entry is none on trial": ([("dfu.c", "(trial == BP_DFU_UNREAD && same(", "(0 && same(")], Signature,
                                             "test_an_image_on_trial_never_confirms_itself"),
    "confirmed without the self-test": ([("dfu.c", "    if (!tested) return BP_CODE_DFU_STATE;", "    (void)tested;")], Valid,
                                        "test_marked_valid_only_after_confirm"),
    "the self-test is one cycle short": ([("dfu.h", "#define BP_DFU_TEST_CYCLES 100u", "#define BP_DFU_TEST_CYCLES 99u")], Valid,
                                         "test_marked_valid_only_after_confirm"),
    "any build number confirms": ([("dfu.c", "    if (build != d->board->info.build_number) return BP_CODE_DFU_STATE;", "")], Valid,
                                  "test_confirm_names_the_image_that_runs"),
    "a worse arm is confirmed": ([('dfu.c', 'd->record.trying_probe_ok && probe_code != BP_PROBE_OK) {',
         '0) {')], Valid,
        "test_an_arm_that_answers_worse_is_not_confirmed"),
    "a fault from before blocks the confirm": ([('dfu.c', 'd->record.trying_probe_ok && probe_code',
         'probe_code')], Valid,
        "test_a_fault_from_before_may_stay"),
    "flash in a motion": ([("dfu.c", "    if (!bp_board_flash_request(d->board)) return BP_CODE_BUSY;\n    if (!d->hal->confirm(ctx))",
                            "    if (!d->hal->confirm(ctx))")], Valid, "test_not_in_a_motion"),
    "HELLO_ACK stays pending": ([("dfu.c", "    d->board->info.ota_state = BP_OTA_STATE_VALID;\n", "")], Valid, "test_marked_valid_only_after_confirm"),
    "a power cut bans": ([('dfu.c', '    if (other_aborted && ended_itself(reset_reason)) strike(r);',
         '    (void)ended_itself; (void)reset_reason; if (other_aborted) strike(r);')], Rejected,
        "test_a_pulled_plug_says_nothing"),
    "nothing bans": ([('dfu.c', '    if (other_aborted && ended_itself(reset_reason)) strike(r);',
         '    (void)ended_itself; (void)strike; (void)other_aborted; (void)reset_reason;')], Rejected,
        "test_three_trials_that_the_image_ended"),
    "a restart is no evidence": ([('dfu.c', 'return reset_reason >= 3u &&',
         'return reset_reason >= 4u &&')], Rejected,
        "test_three_trials_that_the_image_ended"),
    "another watchdog is no evidence": ([('dfu.c', 'reset_reason <= 7u;',
         'reset_reason <= 6u;')], Rejected,
        "test_three_trials_that_the_image_ended"),
    "deep sleep is evidence": ([('dfu.c', 'reset_reason <= 7u;',
         'reset_reason <= 8u;')], Rejected,
        "test_a_pulled_plug_says_nothing"),
    "an image that never ran is judged": ([('dfu.c', '    if (other_aborted && ended_itself(reset_reason)) strike(r);',
         '    (void)other_aborted; if (ended_itself(reset_reason)) strike(r);')], Rejected,
        "test_an_image_that_never_started_is_not_judged"),
    "the record is not written first": ([('dfu.c', '    (void)d->hal->save(ctx, &d->record);\n    d->selected = 1;',
         '    d->selected = 1;')], Rejected,
        "test_three_trials_that_the_image_ended"),
    "the verdict is given twice": ([('dfu.c', '    if (other_aborted && ended_itself(reset_reason)) strike(r);\n    r->trying = k_nothing;',
         '    if (other_aborted && ended_itself(reset_reason)) strike(r);')], Rejected,
        "test_the_verdict_is_given_once"),
    "the failed self-test runs on": ([("dfu.c", "    return !pending || bp_dfu_self_check();", "    return 1;")], Rejected, "test_a_self_test_that_fails"),
    "only the newest is remembered": ([("dfu.c", "for (k = BP_RECORD_REJECTED - 1u; k > 0u; k--) r->rejected[k] = r->rejected[k - 1u];", "k = 0; (void)k;")],
                                      Rejected, "test_the_record_holds_eight"),
    "any variant outside a bench": ([("dfu.c", "} else if (variant != BP_VARIANT && !bench) {", "} else if (0 && bench) {")], Variant,
                                    "test_other_variant_refused_outside_bench"),
    "one counter for all variants": ([("dfu.c", "r->highest[variant - 1u] = build;", "r->highest[0] = r->highest[1] = r->highest[2] = build;")],
                                     Variant, "test_other_variant_refused_outside_bench"),
    "the bench's image is not checked again": ([("dfu.c", "        return build_refusal(d, variant, d->build);\n    }\n    return BP_CODE_DFU_IMAGE;",
                                                 "        return BP_RESULT_OK;\n    }\n    return BP_CODE_DFU_IMAGE;")], Variant, "test_other_variant_refused_outside_bench"),
    "no time limit": ([("dfu.c", "d->frame_us < BP_DFU_SILENCE_US) return;", "d->frame_us < INT64_MAX) return;")], Abort,
                      "test_thirty_seconds_without_a_frame_and_new_hello_abort"),
    "the 30 s are not begun anew": ([("dfu.c", "    if (d->phase != BP_DFU_RECEIVING) return BP_CODE_DFU_STATE;\n    heard(d);\n    if (m->offset",
                                      "    if (d->phase != BP_DFU_RECEIVING) return BP_CODE_DFU_STATE;\n    if (m->offset")], Abort,
                                    "test_thirty_seconds_without_a_frame_and_new_hello_abort"),
    "a HELLO does not end it": ([("kernel.c", "    bp_dfu_hello(&k->dfu);\n", "")], Abort, "test_thirty_seconds_without_a_frame_and_new_hello_abort"),
    "an abort says nothing": ([("kernel.c", "if (leave == BP_DFU_LEAVE_TELL) event(", "if (leave == 99u) event(")], Abort,
                              "test_thirty_seconds_without_a_frame_and_new_hello_abort"),
    "an installed image is reported as aborted": ([("dfu.c", "< BP_DFU_SILENCE_US) return;\n    stop(d, d->phase == BP_DFU_INSTALLED ? BP_DFU_LEAVE : BP_DFU_LEAVE_TELL);",
                                                    "< BP_DFU_SILENCE_US) return;\n    stop(d, BP_DFU_LEAVE_TELL);")], Abort, "test_an_installed_image_waits_for_the_next_start"),
    "always back to LIMP": ([("kernel.c", "    k->state = k->before_update;\n", "    k->state = S_LIMP;\n")], Abort,
                            "test_an_aborted_update_goes_back_to_the_state_before"),
    "an update under a trial": ([("dfu.c", "    if (bp_dfu_unsettled(d)) return BP_CODE_DFU_UNCONFIRMED;", "    if (d->selected) return BP_CODE_DFU_UNCONFIRMED;")],
                                Unconfirmed, "test_no_update_and_no_provisioning_under_a_trial"),
    "provisioning under a trial": ([("passthrough.c", "    if (bp_dfu_unsettled(p->dfu)) return BP_CODE_DFU_UNCONFIRMED;", "    if (0) return BP_CODE_DFU_UNCONFIRMED;")],
                                   Unconfirmed, "test_no_update_and_no_provisioning_under_a_trial"),
    "the counter's own number is locked out": ([('dfu.c', 'return build >= d->record.highest',
         'return build > d->record.highest')], NeverDowngrade,
        "test_the_kits_older_files_flashed_over_usb_lock_nothing_out"),
    "what is refused stays in the slot": ([('dfu.c', '    d->hal->wipe(d->board->hal->ctx);\n',
         '')], Signature,
        "test_what_was_refused_is_gone"),
    "a slot that could not be begun is written all the same": ([('dfu.c', '        if (!d->hal->keep(ctx) || !d->hal->begin(ctx)) return fail(d, BP_CODE_DFU_FLASH);',
         '        (void)(d->hal->keep(ctx) && d->hal->begin(ctx));')], Transfer,
        "test_the_flash_refuses"),
    "the marks of another trial are compared": ([('dfu.c', 'if (same(&d->record.trying, &running) && ',
         'if (running.variant != 99u && ')], Valid,
        "test_a_record_that_cannot_be_written_stops_no_update"),
    "no update without a record": ([('dfu.c', '    (void)d->hal->save(ctx, &d->record);\n    d->selected = 1;',
         '    if (!d->hal->save(ctx, &d->record)) return fail(d, BP_CODE_DFU_FLASH);\n    d->selected = 1;')], Valid,
        "test_a_record_that_cannot_be_written_stops_no_update"),
    "the arm of this morning": ([('kernel.c', '    probe_again(k, k->board_us);\n    refusal = arm_refusal(k, detail);\n',
         '    refusal = arm_refusal(k, detail);\n')], Valid,
        "test_what_counts_is_the_arm_when_the_update_began"),
    "a restart somebody asked for counts": ([('kernel.c', '    bp_dfu_let_go(&k->dfu);\n',
         '')], Rejected,
        "test_a_restart_somebody_asked_for_says_nothing"),
    "let go in memory only": ([('dfu.c', '    d->record.trying = k_nothing;\n    (void)d->hal->save(d->board->hal->ctx, &d->record);',
         '    d->record.trying = k_nothing;')], Rejected,
        "test_a_restart_somebody_asked_for_says_nothing"),
    "let go only where flash is written otherwise": ([('dfu.c', '    if (!d->pending) return;\n    d->record',
         '    if (!d->pending || !bp_board_flash_request(d->board)) return;\n    d->record')], Rejected,
        "test_a_restart_asked_for_in_every_state"),
    "the old image lets the waiting one go too": ([('dfu.c', '    if (!d->pending) return;\n',
         '')], Rejected,
        "test_three_trials_that_the_image_ended"),
    "one trial is enough": ([('dfu.c', 'if (++r->strikes < BP_DFU_TRIALS) return;',
         '++r->strikes;')], Rejected,
        "test_three_trials_that_the_image_ended"),
    "a fourth trial": ([('dfu.c', 'if (++r->strikes < BP_DFU_TRIALS) return;',
         'if (++r->strikes <= BP_DFU_TRIALS) return;')], Rejected,
        "test_three_trials_that_the_image_ended"),
    "any image's trials count": ([('dfu.c', '    if (!same(&r->struck, &r->trying)) {\n        r->struck = r->trying;\n        r->strikes = 0;\n    }',
         '    r->struck = r->trying;')], Rejected,
        "test_a_newer_build_begins_at_nothing"),
    "a newer build keeps the older one's count": ([('dfu.c', '        d->record.struck = k_nothing;\n        d->record.strikes = 0;\n    }\n    (void)',
         '    }\n    (void)')], Rejected,
        "test_a_newer_build_begins_at_nothing"),
    "a pulled plug forgets the count": ([('dfu.c', '    if (other_aborted && ended_itself(reset_reason)) strike(r);',
         '    if (other_aborted && ended_itself(reset_reason)) strike(r);\n    else r->strikes = 0;')], Rejected,
        "test_pulled_plugs_between_do_not_forget"),
}


class Teeth(unittest.TestCase):
    """Every rule of the update, taken out: the named test sees it."""

    def test_each_planted_fault_turns_its_test_red(self):
        hostbuild.need_compiler(self)
        order = list(FAULTS)
        random.Random(1).shuffle(order)
        for name in order:
            edits, case, method = FAULTS[name]
            if case is None:
                continue                                             # held by the walk (test_native_dfu_walk.py)
            with self.subTest(fault=name):
                core = hostbuild.core_with(edits)
                hostbuild.build_kernel_lib(1, core=core)             # one that does not compile is no fault that a test saw
                broken = type(case.__name__, (case,), {"CORE": core})
                result = unittest.TestResult()
                broken(method).run(result)
                self.assertTrue(result.failures or result.errors, f"{case.__name__}::{method} does not see it")
                self.assertEqual(result.testsRun, 1)


if __name__ == "__main__":
    unittest.main()
