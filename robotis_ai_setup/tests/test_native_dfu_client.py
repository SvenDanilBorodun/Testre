# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The host's half of the board's update (spec B, B10 acceptance 1; ``edubotics_armlink/dfu.py``): the engine's
``firmware_update`` through the pipe and the arm link onto the soft board, whose erases take the datasheet's 400 ms where it
matters. The board's own half is ``test_native_dfu.py``.
"""

from __future__ import annotations

import hashlib
import multiprocessing
import os
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "protocol"), os.path.join(_REPO, "native", "devboard"),
           os.path.join(_REPO, "native", "firmware", "host"), os.path.join(_REPO, "native", "armlink")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_armlink import dfu, discovery, ipc  # noqa: E402
from edubotics_armlink.client import REQUEST_TIMEOUT_S, ArmLinkClient  # noqa: E402
from edubotics_armlink.discovery import FollowerLink  # noqa: E402
from edubotics_armlink.transport import READ_TIMEOUT_S, Transport  # noqa: E402
from edubotics_boardproto import _generated as G  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import softflash, usb_world  # noqa: E402
from edubotics_devboard.update_rig import LinkUpdateRig  # noqa: E402

TASK_WDT = 6
UPDATE_FRAMES = ("DFU_BEGIN", "DFU_END", "REBOOT", "DFU_CONFIRM")


def once(names):
    """Repeats of one name in a row as one."""
    return [n for k, n in enumerate(names) if k == 0 or names[k - 1] != n]


class Base(unittest.TestCase):
    def rig(self, **kw):
        rig = LinkUpdateRig(**kw)
        self.addCleanup(rig.close)
        return rig

    def assertUpdated(self, rig, result, build):
        self.assertEqual((result.ok, result.code), (True, "ok"), result)
        info = rig.engine.firmware_info()
        self.assertEqual((rig.running, info.build_number, info.ota_state), (build, build, G.OTA_STATE_VALID))
        rig.sb.reset()                                              # and it stays
        self.assertEqual(rig.running, build)


class Client(Base):
    def test_firmware_update_is_streamed(self):
        rig = self.rig()
        data = rig.signed(2)
        result = rig.update(data, 2)
        self.assertEqual([done for done, _all in rig.progress], [*range(4096, len(data), 4096), len(data)])
        self.assertEqual({everything for _done, everything in rig.progress}, {len(data)})
        self.assertEqual(once(rig.sent(*UPDATE_FRAMES)), ["DFU_BEGIN", "DFU_END", "REBOOT", "DFU_CONFIRM"])
        self.assertUpdated(rig, result, 2)

    def test_it_is_confirmed_only_after_the_new_build_answered_and_one_state_came(self):
        rig = self.rig()
        hear, reboot = rig.link._on_board_state, []                 # noqa: SLF001

        def states(client, received):
            if not reboot or rig.now_s() > reboot[0] + 1.5:         # the new image's STATEs come late
                hear(client, received)
        rig.link._on_board_state = states                           # noqa: SLF001

        def note(kind, fields):
            if kind == "REBOOT":
                reboot.append(rig.now_s())
            return fields
        rig.port.host_filter = note
        self.assertTrue(rig.update(rig.signed(2), 2).ok)
        hello = [at for at, _f in rig.board_frames("HELLO", reboot[0])][0]
        confirm = [at for at, _f in rig.board_frames("DFU_CONFIRM")][0]
        self.assertTrue(reboot[0] < hello < reboot[0] + 1.5 < confirm, (reboot, hello, confirm))
        self.assertEqual({f["build_number"] for _at, f in rig.board_frames("DFU_CONFIRM")}, {2})

    def test_a_build_that_runs_already_is_done_at_once(self):
        rig = self.rig()
        self.assertTrue(rig.update(rig.signed(2), 2).ok)
        before = len(rig.sb.host_frames)
        self.assertEqual(rig.update(rig.signed(2), 2).code, "ok")
        self.assertEqual([n for _t, n, _f, _s in rig.sb.host_frames[before:] if n.startswith("DFU") or n == "REBOOT"], [])

    def test_heartbeats_go_on_and_the_link_never_goes_silent(self):
        rig = self.rig(erase_ms=400)
        began = rig.now_s()
        self.assertTrue(rig.update(rig.signed(2, size=60_000), 2).ok)
        lost = [s for s in rig.link_states if s[0] in ("lost", "absent")]
        self.assertEqual(lost, [], "the engine heard of a lost arm")
        beats = [s for s, _f in rig.board_frames("HEARTBEAT", began)]
        self.assertLess(max(b - a for a, b in zip(beats, beats[1:])), 1.3, "three erases of 0.4 s with the first chunk, and none is longer")
        again = rig.now_s()                                          # and with a selection to erase before the first sector
        self.assertTrue(rig.update(rig.signed(3), 3).ok)
        self.assertEqual(rig.board.stats()["resends"], 0)
        self.assertEqual([s for s in rig.link_states if s[0] in ("lost", "absent")], [], again)

    def test_no_update_of_an_arm_that_holds_or_teleoperates(self):
        rig = self.rig(energise=True)
        got = rig.update(rig.signed(2), 2)
        self.assertEqual(got.code, "dfu_state")
        self.assertIn("weich", got.sentence_de)
        self.assertIn("12-V-Netzteil des Follower-Arms bleibt dabei eingeschaltet", got.sentence_de)
        self.assertEqual(len(rig.sent("DFU_BEGIN")), 3, "the arm may be put down meanwhile; more than three tries it is not")
        self.assertTrue(rig.engine.teleop_prepare().result.ok)
        before = len(rig.sent("DFU_BEGIN"))
        self.assertEqual(rig.update(rig.signed(2), 2).code, "bad_mode")
        self.assertEqual(len(rig.sent("DFU_BEGIN")), before, "not even asked while teleop is prepared")

    def test_what_the_board_refuses_the_engine_hears_once(self):
        rig = self.rig(build=5)
        flipped = bytearray(rig.signed(6))
        flipped[9_000] ^= 1
        for name, data, build, want in (
                ("an older build", rig.signed(4), 4, "downgrade"), ("a changed image", bytes(flipped), 6, "dfu_signature"),
                ("no signature", rig.image(6), 6, "dfu_signature"), ("another board's", rig.signed(6, board_kind=2), 6, "dfu_image"),
                ("a build number that lies", rig.signed(7), 6, "dfu_image"), ("a bench image", rig.signed(6, variant=2), 6, "wrong_variant")):
            with self.subTest(image=name):
                before = len(rig.sent("DFU_BEGIN"))
                got = rig.update(data, build)
                self.assertEqual((got.code, len(rig.sent("DFU_BEGIN")) - before), (want, 1))
                self.assertTrue(got.sentence_de)
                self.assertEqual(rig.running, 5)
        self.assertUpdated(rig, rig.update(rig.signed(6), 6), 6)

    def test_a_hash_that_is_not_the_images(self):
        rig = self.rig()
        got = rig.engine.firmware_update(rig.signed(2), hashlib.sha256(b"x").digest(), 2)
        self.assertEqual((got.code, rig.running), ("dfu_sha_mismatch", 1))

    def test_requests_that_do_not_fit(self):
        rig = self.rig()
        for op, payload, want in (("fw_update_data", ipc.encode_fw_data(0, b"x"), "dfu_state"), ("fw_update_end", b"", "dfu_state"),
                                  ("fw_update_confirm", b"", "dfu_state"), ("fw_update_begin", b"short", "bad_length"),
                                  ("fw_update_data", bytes(4), "bad_length"), ("fw_update_data", bytes(4 + ipc.FW_PIECE + 1), "bad_length")):
            with self.subTest(op=op, size=len(payload)):
                self.assertEqual(rig.engine._request(op, payload)[0], want)          # noqa: SLF001
        data = rig.signed(2)
        self.assertEqual(rig.engine._request("fw_update_begin", ipc.encode_fw_begin(len(data), hashlib.sha256(data).digest(), 2))[0], "ok")
        self.assertEqual(rig.engine._request("fw_update_data", ipc.encode_fw_data(100, data[100:612]))[0], "bad_length")
        self.assertUpdated(rig, rig.update(data, 2), 2)


class Stop(Base):
    """The stop button in the middle of an update."""

    def test_a_stop_in_an_erase_reaches_the_board_and_the_update_goes_on(self):
        for op, payload in (("stop", ipc.encode_op_fields("stop", {"value": 0})),
                            ("torque_off", ipc.encode_op_fields("torque_off", {"value": 0x3F}))):
            with self.subTest(op=op):
                rig, answers = self.rig(erase_ms=400), []
                for k in range(12):
                    rig.after(1.0 + 0.37 * k, lambda k=k, rig=rig: rig.raw_request(9000 + k, op, payload))
                    rig.after(2.0 + 0.37 * k, lambda k=k, rig=rig: answers.append(rig.raw_reply(9000 + k)))
                result = rig.update(rig.signed(2, size=60_000), 2)
                rig.run_for(0.5)
                self.assertEqual(len(answers), 12)
                self.assertNotIn(None, answers, "a stop not answered within 1 s: the next chunk did not take it along")
                self.assertNotIn("busy", [code for code, _detail in answers], "a stop that never reached the board")
                self.assertEqual(len(rig.sent("STOP" if op == "stop" else "TORQUE_OFF")), 12)
                self.assertEqual(rig.sent("DFU_BEGIN"), ["DFU_BEGIN"], "the stop broke the update")
                self.assertUpdated(rig, result, 2)

    def test_a_stop_between_two_pieces_is_not_forgotten(self):
        rig = self.rig()
        data = rig.signed(2)
        self.assertEqual(rig.engine._request("fw_update_begin", ipc.encode_fw_begin(len(data), hashlib.sha256(data).digest(), 2))[0], "ok")  # noqa: SLF001
        self.assertNotEqual(rig.engine.torque_off().code, "busy")   # the engine sends no next piece


class Lost(Base):
    """What a link loses."""

    def test_lost_chunks_and_lost_acks(self):
        for name in ("chunks", "acks"):                             # an ACK later than its deadline: the chunk is sent twice
            with self.subTest(lost=name):
                rig = self.rig()
                seen = []

                def lose(kind, fields, seen=seen, rig=rig, chunk=name == "chunks"):
                    if kind == "DFU_DATA":
                        seen.append(fields["offset"])
                        if len(seen) % 7 == 3 and chunk:
                            return None
                        if len(seen) % 7 == 3:
                            rig.sb.answer_late("DFU_DATA", 1_200 * G.ACK_RULES["DFU_DATA"]["deadline_ms"])
                    return fields
                rig.port.host_filter = lose
                self.assertUpdated(rig, rig.update(rig.signed(2), 2), 2)
                self.assertEqual(rig.sent("DFU_BEGIN"), ["DFU_BEGIN"])
                self.assertGreater(rig.board.stats()["resends"], 1)

    def test_a_link_that_breaks_begins_the_transfer_again(self):
        rig = self.rig()
        broken = {"at": None}

        def cut(kind, fields):
            if kind == "DFU_DATA" and fields["offset"] == 9 * 512 and broken["at"] is None:
                broken["at"] = rig.now_s()
            return None if broken["at"] is not None and rig.now_s() < broken["at"] + 3.0 else fields
        rig.port.host_filter = cut
        result = rig.update(rig.signed(2), 2)
        self.assertGreaterEqual(len(rig.sent("DFU_BEGIN")), 2)
        self.assertUpdated(rig, result, 2)

    def test_a_transfer_the_engine_left_does_not_block_the_next(self):
        rig = self.rig()
        data = rig.signed(2)
        self.assertEqual(rig.engine._request("fw_update_begin", ipc.encode_fw_begin(len(data), hashlib.sha256(data).digest(), 2))[0], "ok")  # noqa: SLF001
        self.assertEqual(rig.engine._request("fw_update_data", ipc.encode_fw_data(0, data[:4096]))[0], "ok")    # noqa: SLF001
        rig.run_for(1.0)
        began = rig.now_s()
        self.assertUpdated(rig, rig.update(data, 2), 2)
        self.assertLess(rig.now_s() - began, 10.0, "waited for the board's own 30 s")

    def test_a_link_that_stays_broken_ends_with_a_reason(self):
        rig = self.rig()
        rig.port.host_filter = lambda kind, fields: None if kind == "DFU_DATA" else fields
        began = rig.now_s()
        got = rig.update(rig.signed(2), 2)
        self.assertFalse(got.ok)
        self.assertLess(rig.now_s() - began, 3 * dfu.STEP_TIMEOUT_S)
        self.assertEqual(rig.running, 1)

    def test_a_pulled_cable_ends_it_and_the_next_connect_confirms(self):
        """The cable is pulled while the new image starts; the arm is found again later, and confirmed by itself."""
        def back(rig):
            if rig.port.failed and rig.now_s() < pulled["until"]:
                return None
            client, result = rig.new_port_client()
            return FollowerLink("follower-sim", client, result.hello_ack) if result.code == "ok" else None
        pulled = {"until": 1e9}
        rig = self.rig(rediscover=back)

        def pull(kind, fields):
            if kind == "REBOOT":
                rig.after(0.02, lambda: setattr(rig.port, "failed", True))
            return fields
        rig.port.host_filter = pull
        got = rig.update(rig.signed(2), 2)
        self.assertFalse(got.ok)
        pulled["until"] = rig.now_s() + 3.0
        rig.run_for(12.0)
        info = rig.engine.firmware_info()
        self.assertEqual((info.build_number, info.ota_state), (2, G.OTA_STATE_VALID))


    def test_a_cable_pulled_at_the_confirm_is_said_at_once(self):
        """A port that is gone brings no answer, however long it is asked."""
        rig, pulled = self.rig(), []

        def pull(kind, fields):
            if kind == "DFU_CONFIRM" and not pulled:
                pulled.append(rig.now_s())
                rig.port.failed = True
            return fields
        rig.port.host_filter = pull
        got = rig.update(rig.signed(2), 2)
        self.assertEqual((got.code, len(pulled)), ("no_board", 1))
        self.assertLess(rig.now_s() - pulled[0], 3.0, "it was asked for ten seconds")

    def test_nothing_else_touches_the_port_while_an_update_runs(self):
        """The slow duties pulse a silent board's reset: in the new image's first start that would roll a good image back."""
        looked = []
        rig = self.rig(rediscover=lambda _rig: looked.append(rig.now_s()))
        rig.link._leader_scan = types.SimpleNamespace(poll=lambda: looked.append(rig.now_s()), missing=())     # noqa: SLF001
        rig.link._leader = None                                      # noqa: SLF001
        data = rig.signed(2)
        self.assertEqual(rig.engine._request("fw_update_begin", ipc.encode_fw_begin(len(data), hashlib.sha256(data).digest(), 2))[0], "ok")  # noqa: SLF001
        looked.clear()
        rig.port.failed = True
        rig.run_for(dfu.STEP_TIMEOUT_S - 5)
        self.assertEqual(looked, [])
        rig.run_for(15)
        self.assertGreater(len(looked), 2, "the engine left its update: the arm is looked for again")


class Unsettled(Base):
    """An earlier image nobody has decided on, and one that is no good."""

    def half_updated(self, rig, build, restart):
        """An update whose engine died: the image is on the board, and waits for the restart or runs on trial."""
        data = rig.signed(build)
        updater = dfu.Updater(rig.board, last_state=lambda: None, clock=rig.clock)
        self.assertTrue(updater.begin(len(data), hashlib.sha256(data).digest(), build).ok)
        self.assertTrue(updater.data(0, data).ok)
        self.assertTrue(updater.end().ok)
        if restart:
            self.assertTrue(updater.restart().ok)

    def test_an_image_on_trial_is_confirmed_at_the_next_connect(self):
        rig = self.rig()
        self.half_updated(rig, 2, restart=True)
        self.assertEqual(rig.engine.firmware_info().ota_state, G.OTA_STATE_PENDING_VERIFY)
        rig.run_for(4.0)
        info = rig.engine.firmware_info()
        self.assertEqual((info.build_number, info.ota_state), (2, G.OTA_STATE_VALID))
        asked = rig.sent("DFU_CONFIRM")
        rig.run_for(10.0)
        self.assertEqual(rig.sent("DFU_CONFIRM"), asked, "once confirmed, nobody asks again")
        rig.sb.reset()
        self.assertEqual(rig.running, 2)

    def test_an_image_on_trial_does_not_block_the_next_update(self):
        rig = self.rig()
        self.half_updated(rig, 2, restart=True)
        self.assertUpdated(rig, rig.update(rig.signed(3), 3), 3)

    def test_an_image_that_waits_for_its_restart_does_not_block_the_next_update(self):
        rig = self.rig()
        self.half_updated(rig, 2, restart=False)
        rig.run_for(31.0)
        self.assertEqual(rig.running, 1)
        self.assertUpdated(rig, rig.update(rig.signed(3), 3), 3)

    def test_an_image_that_crashes_leaves_the_old_one_and_is_refused_after_three_times(self):
        rig = self.rig(images={2: {"crash": TASK_WDT}})
        for _ in range(3):
            got = rig.update(rig.signed(2), 2)
            self.assertEqual((got.code, rig.running), ("dfu_aborted", 1))
            self.assertIn("bisherigen Firmware", got.sentence_de)
        got = rig.update(rig.signed(2), 2)
        self.assertEqual(got.code, "dfu_rejected")
        self.assertIn("App aktualisieren", got.sentence_de, "a way out")
        self.assertUpdated(rig, rig.update(rig.signed(3), 3), 3)

    def test_a_deaf_image_is_ended_by_the_pulse(self):
        """It answers nothing, and its port is well: nobody is sent to look for a cable that is in."""
        rig = self.rig(images={2: {"mute": True}})
        for _ in range(4):
            began = rig.now_s()
            got = rig.update(rig.signed(2), 2)
            self.assertEqual((got.code, rig.running), ("fw_silent", 1))
            self.assertNotIn("USB", got.sentence_de)
            self.assertLess(rig.now_s() - began, dfu.STEP_TIMEOUT_S)
        rig.run_for(0.5)
        self.assertEqual(rig.engine.firmware_info().build_number, 1, "the old firmware answers again, and nobody pulled a plug")
        self.assertUpdated(rig, rig.update(rig.signed(3), 3), 3)

    def test_an_image_that_does_not_read_its_arm_is_not_confirmed(self):
        """Its probe is good, and its cycle hears no servo (the check's F5)."""
        core = hostbuild.core_with([
            ("kernel.c", "bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, READ_LEN, k_ids, N, r);",
             "bp_bus_sync_read(k->hal, BP_REG_PRESENT_POSITION, READ_LEN, k_ids, 0, r); memset(r, 0, sizeof r); "
             "for (j = 0; j < N; j++) r[j].outcome = BP_BUS_REPLY_MISSING;"),
            ("kernel.c", "bp_bus_read(k->hal, k_ids[j], BP_REG_PRESENT_POSITION, 6, BP_BUS_REPLY_WINDOW_US(6), &one);",
             "one.outcome = BP_BUS_REPLY_MISSING;")])
        rig = self.rig(images={2: {"core": core}})
        self.assertEqual((rig.update(rig.signed(2), 2).code, rig.running), ("fw_arm_silent", 1))
        self.assertEqual(rig.sent("DFU_CONFIRM"), [], "nor asked for")
        self.half_updated(rig, 2, restart=True)                     # and the confirm at a later connect asks the same
        rig.run_for(6.0)
        self.assertEqual((rig.engine.firmware_info().ota_state, rig.sent("DFU_CONFIRM")), (G.OTA_STATE_PENDING_VERIFY, []))

    def test_a_bench_image_of_the_same_number_is_not_this_one(self):
        """After a lost connection the arm link asks what runs: a workshop's image with that number is no finished update."""
        for variant, state, build, want in ((G.VARIANT_PROD, G.OTA_STATE_VALID, 2, True), (G.VARIANT_PROD + 1, G.OTA_STATE_VALID, 2, False),
                                            (G.VARIANT_PROD, G.OTA_STATE_PENDING_VERIFY, 2, False), (G.VARIANT_PROD, G.OTA_STATE_VALID, 1, False)):
            with self.subTest(variant=variant, state=state, build=build):
                session = types.SimpleNamespace(hello_ack={"build_number": build, "variant": variant, "ota_state": state})
                updater = dfu.Updater(types.SimpleNamespace(session=session), last_state=lambda: None)
                self.assertIs(bool(updater._runs_confirmed(2)), want)  # noqa: SLF001

    def test_the_confirmer_leaves_a_board_it_cannot_judge(self):
        """An update-only session: this app does not know what that image's STATE means."""
        for update_only, want in ((False, 1), (True, 0)):
            with self.subTest(update_only=update_only):
                asked = []
                session = types.SimpleNamespace(update_only=update_only, hello_ack={"ota_state": G.OTA_STATE_PENDING_VERIFY, "build_number": 2})
                client = types.SimpleNamespace(session=session, submit=lambda name, fields, asked=asked: asked.append(name) or
                                               types.SimpleNamespace(done=False))
                clock = types.SimpleNamespace(monotonic_ns=lambda: 5)
                state = types.SimpleNamespace(arrival_mono_ns=9, fields={"missed_mask": 0, "flags": 0})
                dfu.Confirmer(clock).step(client, state)
                self.assertEqual(len(asked), want)


class Arm(Base):
    """What happens to the ARM in the minute of an update says nothing about the image: whatever it was, the same release goes
    on once everything is plugged in again (the check's F1)."""

    def after(self, rig, back):
        """Everything in again, and the same good release."""
        back()
        rig.run_for(3.0)
        self.assertUpdated(rig, rig.update(rig.signed(2), 2), 2)

    def arm(self, rig, out):
        for sid in range(1, 7):
            rig.sb.bus.set_silent(sid, sid in out)

    def test_a_supply_or_a_plug_that_goes_during_the_update(self):
        for name, at, out in (("12 V, in the transfer", "DFU_END", range(1, 7)), ("one plug, in the transfer", "DFU_END", (4,)),
                              ("12 V, at the restart", "REBOOT", range(1, 7)), ("one plug, at the restart", "REBOOT", (3,)),
                              ("12 V, at the confirm", "DFU_CONFIRM", range(1, 7))):
            with self.subTest(what=name):
                rig, gone = self.rig(), []

                def pull(kind, fields, rig=rig, gone=gone, at=at, out=out):
                    if kind == at and not gone:
                        gone.append(rig.now_s())
                        self.arm(rig, out)
                    return fields
                rig.port.host_filter = pull
                got = rig.update(rig.signed(2), 2)
                self.assertIn((got.code, rig.running), (("fw_arm_silent", 1), ("ok", 2)))
                if not got.ok:
                    self.assertIn("eingeschaltet lassen", got.sentence_de)
                    self.assertNotIn("wartet noch", got.sentence_de, "nothing waits any more")
                    self.after(rig, lambda rig=rig: self.arm(rig, ()))

    def test_an_arm_that_went_silent_waits_for_its_plug(self):
        """The board has met its servos and hears them no more: nobody knows whether they hold. The sentence says which and what to look at; with
        the plug in again the same release goes on, and also with the board started anew without them."""
        for name, out, names in (("12 V off since the morning", range(1, 7), "Servo(s) 1, 2, 3, 4, 5, 6 antworten"), ("one plug out", (2,), "Servo(s) 2 antworten")):
            for way_out in ("the plug in again", "off and on without it"):
                with self.subTest(what=name, then=way_out):
                    rig = self.rig()
                    self.arm(rig, out)
                    rig.run_for(3.0)
                    got = rig.update(rig.signed(2), 2)
                    self.assertEqual((got.ok, got.code), (False, "dfu_state"))
                    self.assertIn(names, got.sentence_de)
                    self.assertIn("12-V-Netzteil", got.sentence_de)
                    if way_out == "the plug in again":
                        self.arm(rig, ())
                    else:
                        rig.sb.reset(1)
                    rig.run_for(3.0)
                    self.assertUpdated(rig, rig.update(rig.signed(2), 2), 2)

    def test_an_arm_another_program_left_standing(self):
        """The six servos hold and the board's belief says limp: no update, and the arm keeps what it has."""
        rig = self.rig()
        for sid in range(1, 7):
            rig.sb.bus.servo(sid).poke(40, 1)
        got = rig.update(rig.signed(2), 2)
        self.assertEqual((got.ok, got.code), (False, "dfu_state"))
        self.assertIn("sein Drehmoment ausschalten", got.sentence_de)
        self.assertEqual(([rig.sb.bus.torque(sid) for sid in range(1, 7)], rig.running), ([1] * 6, 1))

    def test_one_lost_reply_is_no_worse_arm(self):
        for register in (3, 9, 16, 40, 56):
            with self.subTest(register=register):
                rig = self.rig()
                boot, planted = rig.flash.boot, []

                def lose(rig=rig, boot=boot, planted=planted, register=register):
                    slot = boot()
                    if rig.running == 2 and not planted:
                        planted.append(rig.sb.bus.drop_replies(3, 1, register))
                    return slot
                rig.flash.boot = lose
                self.assertUpdated(rig, rig.update(rig.signed(2), 2), 2)
                self.assertEqual(len(planted), 1)

    def test_a_plug_put_back_in_time_is_enough(self):
        rig = self.rig()

        def slip(kind, fields):
            if kind == "REBOOT":
                self.arm(rig, (5,))
                rig.after(6.0, lambda: self.arm(rig, ()))
            return fields
        rig.port.host_filter = slip
        self.assertUpdated(rig, rig.update(rig.signed(2), 2), 2)
        self.assertGreater(len(rig.sent("DFU_CONFIRM")), 5, "asked again meanwhile")

    def test_an_image_left_on_trial_beside_a_dead_arm(self):
        """``begin`` has to settle it: the confirm is refused until its time is over, the board restarted, the new one taken."""
        rig = self.rig()
        updater = dfu.Updater(rig.board, last_state=lambda: None, clock=rig.clock)
        data = rig.signed(2)
        self.assertTrue(updater.begin(len(data), hashlib.sha256(data).digest(), 2).ok)
        self.assertTrue(updater.data(0, data).ok)
        self.assertTrue(updater.end().ok)
        self.arm(rig, range(1, 7))
        self.assertTrue(updater.restart().ok)
        began = rig.now_s()
        self.assertUpdated(rig, rig.update(data, 2), 2)
        self.assertLess(rig.now_s() - began, dfu.STEP_TIMEOUT_S)


class Pieces(unittest.TestCase):
    """``Updater.data`` against a board that answers what it is told to: where the transfer goes on."""

    def sent(self, answers, pieces=1):
        """The offsets of the chunks sent for ``pieces`` sectors, and how it ended."""
        offsets, answers = [], iter(answers)

        def command(_name, fields):
            offsets.append(fields["offset"] // 512)
            code, detail = next(answers, ("ok", 0))
            return types.SimpleNamespace(code=code, detail=detail)
        updater = dfu.Updater(types.SimpleNamespace(command=command), last_state=lambda: None)
        updater.size = pieces * 4096
        for k in range(pieces):
            got = updater.data(k * 4096, bytes(4096))
            if not got.ok:
                break
        return offsets, got

    def test_it_goes_on_where_the_board_stands(self):
        ok = ("ok", 0)
        for name, answers, want in (
                ("all well", [], [0, 1, 2, 3, 4, 5, 6, 7]),
                ("the board is ahead: the ACK was lost", [ok, ok, ("dfu_offset", 3)], [0, 1, 2, 3, 4, 5, 6, 7]),
                ("two ahead", [ok, ok, ("dfu_offset", 4)], [0, 1, 2, 4, 5, 6, 7]),
                ("behind: a chunk was lost", [ok, ok, ok, ("dfu_offset", 1)], [0, 1, 2, 3, 1, 2, 3, 4, 5, 6, 7])):
            with self.subTest(board=name):
                self.assertEqual(self.sent(answers), (want, dfu.OK))

    def test_a_board_that_goes_in_circles_ends_it(self):
        offsets, got = self.sent([("ok", 0), ("dfu_offset", 0)] * 50)
        self.assertEqual(got.code, "dfu_offset")
        self.assertLess(len(offsets), 12)
        self.assertEqual(self.sent([("dfu_offset", 0)])[1].code, "dfu_offset", "the same chunk is not sent again and again")

    def test_a_board_behind_the_piece_at_hand_ends_it(self):
        offsets, got = self.sent([("ok", 0)] * 9 + [("dfu_offset", 2)], pieces=2)
        self.assertEqual((offsets[-1], got), (9, dfu.Result("dfu_offset", 2)))


class Timing(Base):
    def test_update_completes_with_400_ms_erases(self):
        """An image as long as today's: every ACK inside its own deadline, the whole inside the bound, the monitor quiet."""
        rig = self.rig(erase_ms=400, verify_ms=1000, monitor=True)
        data = rig.signed(2, size=327_600)
        began = rig.now_s()
        self.assertUpdated(rig, rig.update(data, 2), 2)
        took = rig.now_s() - began
        self.assertEqual(rig.board.stats()["resends"], 0)
        self.assertEqual(rig.sb.monitor_restarts, [])
        self.assertGreater(took, 80 * 0.4)
        self.assertLess(took, dfu.fw_update_timeout_s(len(data)) / 2, "twice the worst case is the bound")

    def test_the_arm_link_holds_itself_to_the_bound(self):
        """A board that answers each chunk just in time: never late for its ACK, and 10 minutes for an image that has 3."""
        rig = self.rig()
        data = rig.signed(2, size=327_600)
        slow = rig.port.host_filter

        def late(kind, fields):
            if kind == "DFU_DATA":
                rig.sb.answer_late("DFU_DATA", 900_000)
            return fields if slow is None else slow(kind, fields)
        rig.port.host_filter = late
        began, bound = rig.now_s(), dfu.fw_update_timeout_s(len(data))
        got = rig.update(data, 2)
        self.assertEqual((got.code, rig.running), ("dfu_aborted", 1))
        self.assertTrue(bound <= rig.now_s() - began < bound + 5, (rig.now_s() - began, bound))
        self.assertEqual(rig.sent("DFU_BEGIN"), ["DFU_BEGIN"], "given up, and not begun again")
        rig.port.host_filter = slow
        rig.run_for(0.2)
        self.assertTrue(rig.engine.energise().ok, "the board was left in its update")

    def test_no_step_outlasts_what_the_engine_waits(self):
        """The longest there are, on a board that takes a start's worst time (damaged settings to erase)."""
        self.assertGreater(dfu.STEP_TIMEOUT_S - dfu.STEP_S, 2 * G.ACK_RULES["DFU_END"]["deadline_ms"] / 1000)
        for name, kw, out in (("a deaf image", {"images": {2: {"mute": True}}}, ()), ("a dead arm", {}, range(1, 7))):
            with self.subTest(update=name):
                rig, steps = self.rig(**kw), []
                step = rig.link._update_step                         # noqa: SLF001

                def timed(do, ends, rig=rig, steps=steps, step=step):
                    began = rig.now_s()
                    reply = step(do, ends)
                    steps.append(rig.now_s() - began)
                    return reply
                rig.link._update_step = timed                        # noqa: SLF001

                def pull(kind, fields, rig=rig, out=out):
                    if kind == "REBOOT":
                        for sid in out:
                            rig.sb.bus.set_silent(sid, True)
                    return fields
                rig.port.host_filter = pull
                self.assertFalse(rig.update(rig.signed(2), 2).ok)
                self.assertLess(max(steps), dfu.STEP_S + 1)
                if out:
                    continue                                         # an arm that is off before the update is no worse after it
                steps.clear()
                with mock.patch.object(dfu, "STEP_S", 6.0):          # and it is the bound that holds, not the sum of the waits
                    self.assertFalse(rig.update(rig.signed(2), 2).ok)
                self.assertTrue(4 < max(steps) < 8, max(steps))

    def test_the_bound_grows_with_the_image(self):
        self.assertAlmostEqual(dfu.fw_update_timeout_s(327_668), 2 * (80 * 0.4 + 640 * dfu.CHUNK_S + dfu.FIXED_S))
        self.assertGreater(dfu.fw_update_timeout_s(0x1E0000), 480, "a full slot erases for 192 s alone: 120 s are not enough")


class TwoAhead(S.ShiftedSoftBoardSerial):
    """Build 1 speaks protocol 1, every later build protocol 3."""

    def __init__(self, rig):
        self.rig = rig
        super().__init__(rig.sb, READ_TIMEOUT_S, shift=0)

    @property
    def shift(self):
        return 0 if self.rig.running == 1 else 2

    @shift.setter
    def shift(self, value):
        """The base class sets it once."""


class Session(Base):
    def refused(self, **client):
        """A rig whose board this app cannot speak to, as discovery leaves it: no follower, the verdict its code."""
        rig = self.rig()
        opened = []

        def connect(update_only):
            made = rig.link.board_client_factory(Transport(TwoAhead(rig), rig.clock))
            for name, value in client.items():
                setattr(made, name, value)
            rig._hook_pump(made)                                    # noqa: SLF001
            return made, made.connect(update_only=update_only)

        def open_for_update():
            made, result = connect(True)
            opened.append(made)
            return FollowerLink("follower-sim", made, result.hello_ack) if result.code == "ok" else None
        made, result = connect(False)
        rig.link.attach_follower(None, None, result.code)
        rig.link._open_for_update = open_for_update                 # noqa: SLF001 - what __main__ passes
        return rig, result.code, opened

    def test_firmware_two_behind_is_updated(self):
        rig, code, opened = self.refused(_protocol=3, _hashes={2: b"x" * 8, 3: G.SCHEMA_HASH})
        self.assertEqual((code, rig.engine.energise().code), ("firmware_too_old", "firmware_too_old"))
        result = rig.update(rig.signed(2), 2)
        self.assertEqual((result.code, rig.running), ("ok", 2), result)
        self.assertEqual(len(opened), 1)
        rig.run_for(0.3)
        self.assertEqual(rig.engine.firmware_info().build_number, 2, "the board is the follower now")
        self.assertTrue(rig.engine.energise().ok)

    def test_a_board_that_comes_back_old_is_still_refused_and_can_be_tried_again(self):
        rig, _code, opened = self.refused(_protocol=3, _hashes={2: b"x" * 8, 3: G.SCHEMA_HASH})
        rig.sb.images[2] = {"crash": TASK_WDT}
        self.assertEqual((rig.update(rig.signed(2), 2).code, rig.running), ("dfu_aborted", 1))
        self.assertEqual(rig.engine.energise().code, "firmware_too_old")
        self.assertEqual(rig.update(rig.signed(3), 3).code, "ok")
        self.assertEqual((rig.running, len(opened)), (3, 2))

    def test_an_app_that_is_too_old_updates_nothing(self):
        rig = self.rig()
        rig.link.attach_follower(None, None, "app_too_old")
        rig.link._open_for_update = lambda: self.fail("a newer firmware is never replaced by an older app")  # noqa: SLF001
        self.assertEqual(rig.update(rig.signed(2), 2).code, "app_too_old")

    def test_the_search_for_the_board_leaves_the_leader_of_now_alone(self):
        """``__main__.open_for_update`` looks for a board that has another name by now: past the leader's port, also of a leader that was
        plugged in after the start or into another socket since. It asks the arm link, not a name kept at the start."""
        from edubotics_armlink import __main__ as armlink_main, link  # noqa: PLC0415
        made, looked = [], []

        class Core:
            leader = client = None
            board_client_factory = staticmethod(lambda *_a, **_kw: None)

            def __init__(self, _conn, **kw):
                self.open_for_update = kw["open_for_update"]
                made.append(self)

            def attach_follower(self, *_a):
                pass

            attach_leader = attach_follower

        def nothing(**kw):
            looked.append(kw["skip"])
            return types.SimpleNamespace(follower=None, leader=None, ports=())
        leader = types.SimpleNamespace(device="COM7")
        with mock.patch.object(link, "ArmLink", Core), mock.patch.object(armlink_main, "run", lambda *_a: 0), \
                mock.patch.object(ipc, "connection_from_handle", lambda _h: None), mock.patch.object(discovery, "discover", nothing):
            self.assertEqual(armlink_main.main(["--ipc-handle", "1"], discover=lambda _core: (None, leader, "no_board")), 0)
            (core,) = made
            for now, skip in ((None, ()), ("COM7", ("COM7",)), ("COM9", ("COM9",)), (None, ())):
                core.leader = None if now is None else types.SimpleNamespace(device=now)
                self.assertIsNone(core.open_for_update())
                self.assertEqual(tuple(looked[-1]), skip, now)

    def test_the_board_is_opened_on_the_port_discovery_refused(self):
        world = usb_world.World()
        self.addCleanup(world.close)
        world.add_board("COM5")
        world.add_board("COM7", busy=True)
        found = discovery.open_for_update("COM5", opener=world.open, clock=world.clock)
        self.assertTrue(found.client.session.update_only)
        self.assertEqual((found.device, found.hello_ack["proto_accepted"]), ("COM5", 1))
        found.client.close()
        self.assertEqual(world.open_now(), [])
        self.assertIsNone(discovery.open_for_update("COM7", opener=world.open, clock=world.clock), "a port another program holds")


@unittest.skipUnless(sys.platform != "win32", "the harness hands the pipe's end over by descriptor (POSIX)")
class RealProcess(unittest.TestCase):
    """The arm link as its own process, on a real pipe and the wall clock; the bounds are loose (FX-E3)."""

    def test_an_update_beside_heartbeats_and_a_stop(self):
        ours, child_end = multiprocessing.Pipe()
        key = softflash.new_key()
        path = os.pathsep.join(os.path.join(_REPO, "native", name) for name in ("devboard", "armlink", "protocol"))
        process = subprocess.Popen(
            [sys.executable, "-m", "edubotics_devboard.armlink_child", "--ipc-handle", str(child_end.fileno()), "--no-leader",
             "--update-key", softflash.raw_public(key).hex(), "--erase-ms", "400",
             "--verify-ms", "2500"],                                 # longer than a usual request waits
            pass_fds=(child_end.fileno(),), env=dict(os.environ, PYTHONPATH=path), stdout=subprocess.DEVNULL)
        self.addCleanup(process.wait, 30)
        self.addCleanup(process.kill)
        child_end.close()
        lost, answers, progress, size = [], [], [], 60_068
        engine = ArmLinkClient.from_connection(ours, on_link_state=lambda *a: a[0] in ("lost", "absent") and lost.append(a))
        self.addCleanup(engine.close)
        self.assertTrue(engine.connect(timeout_s=60.0).ok)
        done = threading.Event()

        def beat():
            while not done.wait(0.05):
                engine.heartbeat()

        def stop():
            while not done.wait(0.15):                              # most of them fall into an erase
                sent, asked = len(progress), time.monotonic()
                answers.append((sent * 4096 < size - 4096, engine.stop("hold").code, time.monotonic() - asked))
        threads = [threading.Thread(target=work, daemon=True) for work in (beat, stop)]
        for thread in threads:
            thread.start()
        try:
            data = softflash.sign(softflash.make_image(2, update_key=softflash.raw_public(key), size=60_000), key)
            result = engine.firmware_update(data, hashlib.sha256(data).digest(), 2, lambda at, _all: progress.append(at))
        finally:
            done.set()
            for thread in threads:
                thread.join(10.0)
        self.assertEqual(result.code, "ok", result)
        self.assertEqual((progress, progress[-1]), (sorted(progress), len(data)))
        info = engine.firmware_info()
        self.assertEqual((info.build_number, info.ota_state), (2, G.OTA_STATE_VALID))
        self.assertEqual(len(data), size)
        during = [code for transfer, code, _took in answers if transfer]
        self.assertGreater(len(during), 5)
        self.assertNotIn("busy", during, "a stop never reached the board; while it checks the image or restarts it may say so")
        self.assertNotIn("armlink_gone", [code for _transfer, code, _took in answers])
        self.assertEqual(engine.stats().get("requests_timed_out", 0), sum(took >= REQUEST_TIMEOUT_S for _t, _c, took in answers),
                         "a step of the update was given up after a usual request's time")
        self.assertEqual(lost, [], "a stop broke the session")
        self.assertTrue(engine.shutdown().ok)
        self.assertEqual(process.wait(30), 0)


if __name__ == "__main__":
    unittest.main()
