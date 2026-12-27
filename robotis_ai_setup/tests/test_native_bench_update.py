# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench P7 and the checklist's items about updates and the provisioning gate, against the soft board (``native_bench_hat.py``):
each passes a sound board and fails one in which the thing it looks for is broken."""

from __future__ import annotations

import contextlib
import io
import json
import os
import random
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from native_bench_hat import BenchCase  # noqa: E402

import hil_checklist as hil  # noqa: E402
import p7_ota_power_cut as p7  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard import softflash as F  # noqa: E402
from edubotics_boardproto import frame, unpack  # noqa: E402
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import hat_arm, hat_update, records  # noqa: E402

PROD, BENCH = 1, 2
SOFTWARE, PANIC, TASK_WDT = 3, 4, 6


class Rig:
    """A board that takes updates, and what feeds it: each of its two USB sockets and its 12 V keeps it alive alone. The program speaks to it
    through the first. Servos have the 12 V alone; without it nobody answers on the bus."""

    def __init__(self, case, *, variant, core=None, erase_ms=0, images=None, rng=None, seed=1, build=1, feeds=None):
        self.feeds = set(feeds or (("usb",) if variant == BENCH else ("usb", "12v")))
        self.key, self.authority = F.new_key(), F.new_key()
        self.variant = variant
        self.flash = F.CutFlash(self.image(build), random.Random(seed))
        self.sb = case.board(fs.v1_arm(present=HOME) if "12v" in self.feeds else fs.SimBus(), core=core, variant=variant, flash=self.flash, flash_erase_ms=erase_ms,
                             images=images, rng=rng)
        self.off, self.pulled_us, self.hand, self.in_flash = False, None, random.Random(seed), 0

    def image(self, build, **kw):
        return F.make_image(build, variant=self.variant, update_key=F.raw_public(self.key), authority_key=F.raw_public(self.authority),
                            size=6_000, **kw)

    def signed(self, build):
        return F.sign(self.image(build), self.key)

    def port(self):
        rig = self

        class Port(S.SoftBoardSerial):
            def _check(self):
                if rig.pulled_us is not None and (rig.flash.dead or rig.sb.clock.now_us >= rig.pulled_us):
                    rig.in_flash += rig.flash.dead
                    rig.pulled_us, rig.off, rig.flash.dead = None, True, rig.feeds == {"usb"}
                if rig.off:
                    raise OSError("the device was removed")

            def write(self, data):
                self._check()
                rig.sb.advance(len(data) * 5)               # 2 Mbaud; without it a whole image fits between two cycles
                return super().write(data)

            def read(self, size=1):
                self._check()
                return super().read(size)
        if self.off:
            raise OSError("no such port")
        return Port(self.sb)

    # ── p7_ota_power_cut.Power ─────────────────────────────────────────────
    def cut(self, _what):
        """A hand needs up to half a second, and the program goes on meanwhile: what the flash does when the plug goes stays half done."""
        if self.feeds == {"usb"} and self.hand.random() < 0.7:
            self.flash.cut_in = self.hand.randrange(1, 4)
        self.pulled_us = self.sb.clock.now_us + self.hand.randrange(3_000, 500_000)

    def back(self):
        self.flash.dead, self.flash.cut_in, self.off, self.pulled_us = False, None, False, None
        if self.feeds == {"usb"}:
            self.sb.reset(1)

    obeys = True

    def alone(self):
        self.asked_for_one_supply = getattr(self, "asked_for_one_supply", 0) + 1
        if self.obeys:
            for sid in range(1, 7) if "12v" in self.feeds else ():
                self.sb.bus.set_silent(sid, True)
            self.feeds = {"usb"}
            self.sb.reset(1)


class P7(BenchCase):
    GROUND, APP = "ab" * 32, "cd" * 32

    def updates(self, rig, folder, *, copies, first=1, failing=()):
        with open(os.path.join(os.path.dirname(folder), "BUILD-MANIFEST.json"), "w", encoding="utf-8") as fh:
            json.dump({"update_ground": self.GROUND, "app_sha256": self.APP}, fh)
        for name, build in [*((f"b{n:05d}.bin", n) for n in range(first, first + copies)), *((f"failing-{n}.bin", n) for n in failing)]:
            with open(os.path.join(folder, name), "wb") as fh:
                fh.write(rig.signed(build))

    def run_p7(self, rig, cases, *, copies=60, first=1, failing=(900,), records_dir=None):
        with tempfile.TemporaryDirectory() as image:
            folder = os.path.join(image, "updates")
            os.mkdir(folder)
            self.updates(rig, folder, copies=copies, first=first, failing=failing)
            args = self.args(images=folder, cases=list(cases), seed=3, off=None, on=None)
            args.records_dir = records_dir or args.records_dir
            verdict, doc, self.told = self.bench(p7, rig.sb, args, port=rig.port, power=rig)
        self.assertNotEqual(verdict, "stopped", doc)
        self.assertEqual((doc["parameters"]["image"], doc["gate"], doc["parameters"]["update_ground"]), (p7.IMAGE, p7.GATE, self.GROUND))
        return verdict, doc["summary"]

    @staticmethod
    def cuts(summary):
        """Every cut of a run, those of ``trials-cut-off`` too."""
        return [c for case in summary["cases"].values() for c in (case["cuts"] if "cuts" in case else [case] if "moment" in case else [])]

    def test_fifty_cuts_and_what_the_board_must_refuse(self):
        rig = Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}}, erase_ms=90)
        verdict, summary = self.run_p7(rig, p7.CASES)
        self.assertEqual((summary["failures"], summary["not_run"], verdict), ([], {}, "pass"))
        # three: the first chunk erases both entries of the selection and the slot's first sector in one pass. The chip pauses between them
        # (hal_update.c, paused()), which the soft board does not
        self.assertTrue(270_000 <= summary["longest_flash_operation_us"] <= 290_000, summary["longest_flash_operation_us"])
        cuts, failing = self.cuts(summary), summary["cases"]["failing-image"]
        self.assertEqual((len(cuts), len(p7.CASES)), (50, 51))
        self.assertGreater(rig.in_flash, 15, "cuts that met the flash at work")
        self.assertEqual({c["moment"] for c in cuts}, {name for name, _w in p7.MOMENTS} | {p7.ON_TRIAL})
        self.assertGreater(len({c["runs"] for c in cuts}), 3, "some updates got through")
        self.assertEqual({c["reset"] for c in cuts}, {1})
        self.assertEqual({summary["cases"][case]["taken_after_them"] for case in ("trials-cut-off", "trials-restarted")}, {"ok"})
        self.assertEqual({k: summary["cases"]["refused-images"][k] for k in ("an older image", "a wrong signature")},
                         {"an older image": "downgrade", "a wrong signature": "dfu_signature"})
        self.assertEqual(failing["again"], "dfu_rejected")
        self.assertEqual([build for build, _state, _reset in failing["after"]], [failing["after"][0][0]] * 3)

    def test_another_supply_is_no_failure_of_the_board(self):
        """The second USB cable or the 12 V feeds it on: it answers again, and never was off. (The sitting asked for both until 2026-12-25.)"""
        for other, obeys in (("12v", False), ("servo usb", False), ("12v", True), ("servo usb", True)):
            with self.subTest(still_in=other, taken_out_when_asked=obeys):
                rig = Rig(self, variant=BENCH, erase_ms=90, feeds=("usb", other))
                rig.obeys = obeys
                verdict, summary = self.run_p7(rig, p7.CASES[:6])
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                seen_at_once = other == "12v"                       # its servos answer: no cut is wasted on it
                self.assertEqual(rig.asked_for_one_supply, (1 if obeys else 6) + (seen_at_once and not obeys))
                self.assertEqual(len(self.cuts(summary)), 0 if not obeys else 6 if seen_at_once else 5, summary["not_run"])
                if not (obeys and seen_at_once):
                    self.assertEqual(summary["not_run"]["cut-01"], p7.ALIVE)

    def test_it_goes_on_another_day_on_a_board_flashed_anew(self):
        """esptool writes the first image again; the settings remember the highest number the board ran and what it refused for good."""
        rig, records_dir = Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}, 901: {"crash": TASK_WDT}}, erase_ms=90), self.tmp()
        _verdict, first = self.run_p7(rig, [*p7.CASES[:8], "trials-cut-off", "failing-image"], failing=(900, 901), records_dir=records_dir)
        highest = max(c["runs"] for c in self.cuts(first))
        self.assertEqual((first["failures"], highest > 2), ([], True))
        rig.flash.slots[0], rig.flash.otadata = bytearray(rig.image(1)), [None, None]
        rig.sb.reset(1)
        _verdict, second = self.run_p7(rig, ["cut-09", "refused-images", "failing-image"], failing=(900, 901), records_dir=self.tmp())
        self.assertEqual(second["failures"], [])
        self.assertEqual((second["cases"]["cut-09"]["from"], second["cases"]["cut-09"]["to"] >= highest), (1, True))
        self.assertEqual(second["cases"]["failing-image"]["again"], "dfu_rejected", "the second failing image: the first is refused for good")

    def test_what_did_not_happen_is_no_pass(self):
        verdict, summary = self.run_p7(Rig(self, variant=BENCH), p7.CASES[:3])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertEqual(summary["not_run"]["failing-image"], "not asked for")
        for name, cases, copies, failing in (("copies", p7.CASES[:1], 1, ()), ("failing image", ["failing-image"], 3, ())):
            with self.subTest(none_left=name):
                verdict, summary = self.run_p7(Rig(self, variant=BENCH), cases, copies=copies, failing=failing)
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                self.assertIn("images.sh p7 makes new ones", summary["not_run"][cases[0]])

    def test_an_arm_whose_plug_slipped_is_not_done(self):
        """The board refuses the update, for it does not know whether the servos hold: no failure of the board."""
        rig = Rig(self, variant=BENCH, feeds=("usb", "12v"))
        for sid in range(1, 7):
            rig.sb.bus.set_silent(sid, True)
        verdict, summary = self.run_p7(rig, p7.CASES[:1])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("does not know that the arm is limp", summary["not_run"]["cut-01"])

    def test_it_never_begins_beside_an_arm_that_stands(self):
        """Another program left it so: the board's own mask says 0."""
        rig = Rig(self, variant=BENCH, feeds=("usb", "12v"))
        for sid in (2, 3):
            rig.sb.bus.servo(sid).poke(40, 1)
        args = self.args(images=self.tmp(), cases=["cut-01"], seed=1, off=None, on=None)
        verdict, why, _said = self.bench(p7, rig.sb, args, port=rig.port, power=rig)
        self.assertEqual(verdict, "stopped")
        self.assertIn("servo(s) 2, 3 say that their torque is on", why)

    def test_it_asks_for_the_plugs_only_where_one_is_pulled(self):
        rig = Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}})
        with tempfile.TemporaryDirectory() as image:
            folder = os.path.join(image, "updates")
            os.mkdir(folder)
            self.updates(rig, folder, copies=3, failing=(900,))
            args = self.args(images=folder, cases=["trials-restarted", "refused-images", "failing-image"], seed=1, off=None, on=None)
            _verdict, doc, said = self.bench(p7, rig.sb, args, port=rig.port)
        self.assertEqual((doc["summary"]["failures"], self.asked), ([], []))
        self.assertIn("your hands do nothing", " ".join(said))
        for cases, words in ((["cut-01"], "its power 1 time, "), (["cut-01", "trials-cut-off"], "its power 4 times, ")):
            self.assertIn(words, p7.announcement(self.args(cases=cases, off=None)).what)

    def test_the_folder_of_updates_must_be_there(self):
        rig = Rig(self, variant=BENCH)
        args = self.args(images=os.path.join(self.tmp(), "none"), cases=["cut-01"], seed=1, off=None, on=None)
        verdict, why, _said = self.bench(p7, rig.sb, args, port=rig.port, power=rig)
        self.assertEqual(verdict, "stopped")
        self.assertIn("images.sh p7", why)

    def test_the_record_says_which_update_it_was_or_nothing_begins(self):
        rig, image = Rig(self, variant=BENCH), self.tmp()
        folder = os.path.join(image, "updates")
        os.mkdir(folder)
        for name, about in (("another image's", {"update_ground": self.GROUND, "app_sha256": "0" * 64}), ("an older build's", {"app_sha256": self.APP}),
                            ("none", None)):
            with self.subTest(manifest=name):
                self.updates(rig, folder, copies=2)
                path = os.path.join(image, "BUILD-MANIFEST.json")
                if about is None:
                    os.remove(path)
                else:
                    with open(path, "w", encoding="utf-8") as fh:
                        json.dump(about, fh)
                verdict, why, _said = self.bench(p7, rig.sb, self.args(images=folder, cases=["cut-01"], seed=1, off=None, on=None, image_sha256=self.APP), port=rig.port,
                                                power=rig)
                self.assertEqual(verdict, "stopped")
                self.assertIn("flash p7 again" if name == "another image's" else "images.sh p7 makes the folder anew", why)

    def test_a_board_that_bans_nothing_fails(self):
        (core,) = self.broken_cores([[("dfu.c", "r->rejected[0] = r->struck;", "(void)r->rejected[0];")]], variant=S.BENCH)
        rig = Rig(self, variant=BENCH, core=core, images={900: {"crash": TASK_WDT}})
        verdict, summary = self.run_p7(rig, ["failing-image"])
        self.assertEqual(verdict, "fail")
        self.assertIn("not dfu_rejected", " ".join(summary["failures"]))

    def test_an_erase_that_takes_too_long_fails(self):
        verdict, summary = self.run_p7(Rig(self, variant=BENCH, erase_ms=2200), p7.CASES[:3])
        self.assertEqual(verdict, "fail")
        self.assertIn("sends it again after 2000", " ".join(summary["failures"]))

    def fails(self, rig, *said, cases=p7.CASES[:8], **kw):
        """P7 fails this board, and every text of ``said`` is among its reasons."""
        verdict, summary = self.run_p7(rig, cases, **kw)
        self.assertEqual(verdict, "fail", summary)
        for text in said:
            self.assertIn(text, " | ".join(summary["failures"]))
        return summary

    def restarting(self, every, reason, bytes_after=0):
        """A board that restarts itself while it writes the slot, every ``every`` chunks."""
        rig = Rig(self, variant=BENCH)
        write, receive, state = rig.flash.write, rig.sb.link_rx, {"writes": 0, "due": False}

        def counting(data):
            state["writes"] += 1
            state["due"] = state["writes"] % every == 0
            return write(data)

        def receiving(data):
            receive(data)
            if state["due"]:
                state["due"] = False
                rig.sb.reset(reason)
        rig.flash.write, rig.sb.link_rx = counting, receiving
        return rig

    def test_a_board_that_restarts_itself_in_a_transfer_fails(self):
        for every, reason, name in ((7, TASK_WDT, "the task watchdog"), (11, SOFTWARE, "its own program"), (9, PANIC, "a panic")):
            with self.subTest(restart=name):
                self.fails(self.restarting(every, reason), f": {name}")

    def test_a_chunk_that_is_never_answered_fails(self):
        rig, seen, decoder = Rig(self, variant=BENCH), [], frame.StreamDecoder()
        receive = rig.sb.link_rx

        def swallowing(data):
            for packet in decoder.feed(bytes(data)):
                if unpack(packet)[0] == "DFU_DATA":
                    seen.append(packet)
                    if len(seen) % 10 == 0:
                        return
            receive(data)
        rig.sb.link_rx = swallowing
        self.fails(rig, "no answer after byte", "the board had not restarted")

    def test_a_board_that_does_not_come_from_the_cut_fails(self):
        for reason, name in ((TASK_WDT, "the task watchdog"), (SOFTWARE, "its own program")):
            with self.subTest(came_from=name):
                rig = Rig(self, variant=BENCH)
                back = rig.back

                def crashes_first(rig=rig, back=back, reason=reason):
                    back()
                    rig.sb.advance(50_000)
                    rig.sb.reset(reason)
                rig.back = crashes_first
                self.fails(rig, f"it does not come from the cut: {name}")

    def test_an_image_nobody_sent_fails(self):
        rig = Rig(self, variant=BENCH)
        back = rig.back

        def another():
            rig.flash.slots[rig.flash.running] = bytearray(rig.signed(700))
            rig.flash.slots[1 - rig.flash.running] = bytearray(rig.signed(700))
            back()
        rig.back = another
        self.fails(rig, "build 700 runs, neither the old", copies=5, cases=p7.CASES[:1])

    def test_a_plug_pulled_too_early_is_no_failure_of_the_board(self):
        """By hand: before the program has said so. The port is gone, or the board is back and says that it was switched on."""
        for name, stays_out in (("it is still out", True), ("it is in again", False)):
            with self.subTest(plug=name):
                rig, early = Rig(self, variant=BENCH), []
                receive, decoder = rig.sb.link_rx, frame.StreamDecoder()

                def pulled(data, rig=rig, early=early, receive=receive, decoder=decoder, stays_out=stays_out):
                    if not early and any(unpack(p)[0] == "DFU_DATA" for p in decoder.feed(bytes(data))):
                        early.append(True)
                        rig.off = stays_out
                        rig.sb.reset(1)
                        return
                    receive(data)
                rig.sb.link_rx = pulled
                verdict, summary = self.run_p7(rig, p7.CASES[:4])
                self.assertEqual((verdict, summary["failures"], len(self.cuts(summary))), ("no_bar", [], 4), summary)

    def test_a_plug_pulled_where_nobody_pulls_one_is_not_done(self):
        """In the two cases without a cut, after the first chunks; the next case finds the board again."""
        for case in ("trials-restarted", "refused-images", "failing-image"):
            with self.subTest(case=case):
                rig, chunks = Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}}), []
                receive, decoder = rig.sb.link_rx, frame.StreamDecoder()

                def pulled(data, rig=rig, chunks=chunks, receive=receive, decoder=decoder):
                    before = len(chunks)
                    chunks.extend(p for p in decoder.feed(bytes(data)) if unpack(p)[0] == "DFU_DATA")
                    if before < 6 <= len(chunks):
                        rig.off = True
                        rig.sb.reset(1)
                    else:
                        receive(data)
                rig.sb.link_rx = pulled
                verdict, summary = self.run_p7(rig, [case, "cut-01"])
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                self.assertIn("nobody pulls one", summary["not_run"][case])
                self.assertEqual(summary["cases"]["cut-01"]["reset"], 1)

    def test_a_board_that_restarts_itself_where_nobody_pulls_a_plug_fails(self):
        for case in ("refused-images", "failing-image", "trials-cut-off", "trials-restarted"):
            with self.subTest(case=case):
                self.fails(self.restarting(5, TASK_WDT), "the board restarted itself", "the task watchdog", cases=[case])

    def test_a_board_that_takes_what_it_should_refuse_fails(self):
        for name, fault, want in (
                ("wrong signatures", ("if (!d->hal->finish(ctx)) return refused(d, BP_CODE_DFU_SIGNATURE);", "(void)d->hal->finish(ctx);"),
                 "a wrong signature"),
                ("older images", ("if (variant == BP_VARIANT && build <= d->board->info.build_number) return BP_CODE_DOWNGRADE;\n"
                                  "    return build >= d->record.highest[variant - 1u] ? BP_RESULT_OK : BP_CODE_DOWNGRADE;", "return BP_RESULT_OK;"),
                 "an older image")):
            with self.subTest(takes=name):
                (core,) = self.broken_cores([[("dfu.c", *fault)]], variant=S.BENCH)
                self.fails(Rig(self, variant=BENCH, core=core), want, cases=["refused-images"])

    def test_a_board_that_refuses_every_update_for_ever_fails(self):
        """The second look's N0: it says „one waits for its restart" after every restart. (P7 itself went round and round on such a board.)"""
        (core,) = self.broken_cores([[("dfu.c", "    if (bp_dfu_unsettled(d)) return BP_CODE_DFU_UNCONFIRMED;", "    return BP_CODE_DFU_UNCONFIRMED;")]], variant=S.BENCH)
        self.fails(Rig(self, variant=BENCH, core=core), "nothing is on trial, and the board refuses every update", cases=["cut-01"])

    def test_an_update_that_was_not_cut_after_all_is_settled_first(self):
        """Nobody pulled, so its image waits for its start. The next case is about another update, and no failure of the board."""
        rig, pulls = Rig(self, variant=BENCH), []
        rig.obeys, cut = False, rig.cut

        def forgets_the_first(what):
            pulls.append(what)
            if len(pulls) > 1:
                cut(what)
        rig.cut = forgets_the_first
        with mock.patch.object(p7, "MOMENTS", (("check", 1),)):
            verdict, summary = self.run_p7(rig, p7.CASES[:3])
        self.assertEqual((verdict, summary["failures"], summary["not_run"]["cut-01"]), ("no_bar", [], p7.ALIVE))
        self.assertEqual([c["from"] for c in self.cuts(summary)][:1], [2], "the image that waited runs, confirmed")
        self.assertEqual(len(self.cuts(summary)), 2)
        rig, pulls[:] = Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}}), []
        rig.obeys, rig.cut = False, pulls.append
        with mock.patch.object(p7, "MOMENTS", (("check", 1),)):
            verdict, summary = self.run_p7(rig, ["cut-01", "failing-image"])
        self.assertEqual((summary["failures"], summary["cases"]["failing-image"]["again"]), ([], "dfu_rejected"))

    def test_a_plug_that_bounces_is_no_failure_of_the_board(self):
        """In again, out and in: only the first start says that a trial was given up."""
        rig = Rig(self, variant=BENCH)
        back = rig.back

        def bounces():
            back()
            rig.sb.advance(700_000)
            rig.sb.reset(1)
        rig.back = bounces
        verdict, summary = self.run_p7(rig, [*p7.CASES[:4], "trials-cut-off"])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertEqual(summary["cases"]["trials-cut-off"]["taken_after_them"], "ok")

    def test_a_power_cut_that_speaks_against_an_image_fails(self):
        """The spec's own fault: every rollback counts."""
        (core,) = self.broken_cores([[("dfu.c", "if (other_aborted && ended_itself(reset_reason)) strike(r);",
                                       "(void)ended_itself; (void)reset_reason; if (other_aborted) strike(r);")]], variant=S.BENCH)
        self.fails(Rig(self, variant=BENCH, core=core), "cut off 3 times on trial, was answered dfu_rejected", cases=["trials-cut-off"])

    def test_a_restart_that_speaks_against_an_image_fails(self):
        """The first round's F1: a REBOOT on trial counted, three of them and a good image was refused for good."""
        (core,) = self.broken_cores([[("dfu.c", "void bp_dfu_let_go(bp_dfu_t *d)\n{\n", "void bp_dfu_let_go(bp_dfu_t *d)\n{\n    if (d != NULL) return;\n")]], variant=S.BENCH)
        self.fails(Rig(self, variant=BENCH, core=core), "given up 3 times by a restart that was asked for, was answered dfu_rejected", cases=["trials-restarted"])

    def test_a_bootloader_without_rollback_and_a_confirm_that_only_says_so_fail(self):
        for name in ("no rollback", "no confirm"):
            with self.subTest(board=name):
                rig = Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}} if name == "no confirm" else {900: {}})
                if name == "no confirm":
                    rig.flash.confirm = lambda: True
                else:
                    select = rig.flash.select

                    def for_good(rig=rig, select=select):
                        done = select()
                        rig.flash.otadata = [None if e is None else (e[0], F.VALID if e[1] == F.NEW else e[1]) for e in rig.flash.otadata]
                        return done
                    rig.flash.select = for_good
                self.fails(rig, cases=["trials-cut-off", "trials-restarted", "failing-image"])

    def test_the_longest_flash_operation(self):
        """In the board's own clock, whatever the line does; neither a lost STATE nor a restart is one."""
        number = {name: value for value, name in hat_arm.STATE_NAME.items()}

        def states(*rows, kernel=("update",) * 3):
            """``rows`` (host s, cycle, board µs) after one that says nothing yet, each with the kernel's state."""
            at, cycle, us = rows[0]
            rows = [(at - 0.02, cycle - 2, us - 20_000), (at - 0.01, cycle - 1, us - 10_000), *rows]
            return [(at, "STATE", {"cycle": c, "board_us": us, "kernel_state": number[kernel[min(k, len(kernel) - 1)]]})
                    for k, (at, c, us) in enumerate(rows)]
        for name, heard, want in (
                ("an erase", states((1.0, 5, 50_000), (1.4, 6, 450_000), (1.41, 7, 460_000)), 400_000),
                ("two, the longer counts", states((1.0, 5, 50_000), (1.1, 6, 150_000), (1.4, 7, 450_000)), 300_000),
                ("the STATE before it left late", states((1.4, 5, 50_000), (1.4, 6, 450_000)), 400_000),
                ("STATEs were lost", states((1.0, 5, 50_000), (1.4, 45, 450_000)), None),
                ("the board began again", states((9.0, 100, 1_300_000), (15.0, 101, 2_000_000)), None),
                ("DFU_BEGIN probed the arm", states((1.0, 5, 50_000), (1.1, 6, 150_000), kernel=("limp", "limp", "update")), None),
                ("DFU_BEGIN after a cut in an update", [*states((1.0, 24, 530_000)), *states((9.0, 2, 180_000), (9.1, 3, 320_000))[2:]], None),
                ("a silent arm is probed again", states((1.0, 5, 50_000), (1.3, 6, 350_000), kernel=("bus_silent",)), None),
                ("the settings are written", states((1.0, 5, 50_000), (1.1, 6, 150_000), kernel=("limp",)), 100_000),
                ("every cycle on time", states((1.0, 5, 50_000), (1.01, 6, 60_000), (1.03, 7, 71_000)), None),
                ("nothing heard", [(1.0, "HEALTH", {})], None)):
            with self.subTest(run=name):
                self.assertEqual(hat_update.longest_flash_us(heard), want)

    def test_a_flash_nobody_saw_working_is_no_pass(self):
        verdict, summary = self.run_p7(Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}}), p7.CASES)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIsNone(summary["longest_flash_operation_us"])
        self.assertIn("no cycle of the board was late", " ".join(summary["not_run"].values()))

    def test_the_cable_in_the_wrong_socket_is_no_failure_of_the_board(self):
        """The HAT has two USB sockets side by side, and he plugs in 53 times. In the wrong one the board has current and its port is not there: said,
        and asked once more; if it stays so, the session ends and nothing is held against the board (the third look's F-A)."""
        for wrong, asked, cuts, left in ((1, 5, 4, []), (2, 2, 0, list(p7.CASES[:4])), (99, 2, 0, list(p7.CASES[:4]))):
            with self.subTest(times_in_the_wrong_one=wrong):
                rig, backs = Rig(self, variant=BENCH), []
                back = rig.back

                def beside_it(rig=rig, backs=backs, back=back, wrong=wrong):
                    backs.append(True)
                    back()
                    rig.off = len(backs) <= wrong
                rig.back = beside_it
                verdict, summary = self.run_p7(rig, p7.CASES[:4])
                self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
                self.assertEqual((len(backs), len(self.cuts(summary))), (asked, cuts))
                self.assertEqual([case for case in p7.CASES[:4] if case in summary["not_run"]], left)
                self.assertIn(hat_arm.AT_THE_HAT, " ".join(self.told))

    def test_a_board_that_stays_dark_fails(self):
        """Its port is there, for the USB chip needs no firmware; nobody behind it says a word."""
        rig = Rig(self, variant=BENCH)
        back = rig.back

        def dark():
            back()
            rig.sb.link_rx = lambda _data: None
        rig.back = dark
        verdict, summary = self.run_p7(rig, p7.CASES[:4])
        self.assertEqual((verdict, list(summary["cases"])), ("fail", ["cut-01"]))
        self.assertIn("DOES NOT ANSWER", summary["failures"][0])

    def test_a_port_that_opens_and_then_fails_is_no_cable_in_the_wrong_socket(self):
        rig, broken = Rig(self, variant=BENCH), []
        back, port = rig.back, rig.port

        def opens():
            ser = port()
            if broken:
                ser.read = mock.Mock(side_effect=OSError("read failed"))
            return ser
        rig.back, rig.port = (lambda: (back(), broken.append(True))), opens
        verdict, summary = self.run_p7(rig, p7.CASES[:4])
        self.assertEqual((verdict, list(summary["cases"])), ("fail", ["cut-01"]))
        self.assertIn("the port opens, and then it fails: read failed", summary["failures"][0])

    def test_a_plug_nobody_pulled_is_no_failure_of_the_board(self):
        rig = Rig(self, variant=BENCH)
        rig.cut = lambda what: None
        verdict, summary = self.run_p7(rig, p7.CASES[:2])
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("never lost its power", summary["not_run"]["cut-01"])

    def test_ctrl_c_keeps_what_was_done(self):
        rig, cut = Rig(self, variant=BENCH), 0

        def third_time_he_has_enough(what, pull=rig.cut):
            nonlocal cut
            cut += 1
            if cut == 3:
                raise KeyboardInterrupt
            pull(what)
        rig.cut = third_time_he_has_enough
        records_dir = self.tmp()
        with self.assertRaises(KeyboardInterrupt):
            self.run_p7(rig, p7.CASES[:5], records_dir=records_dir)
        (doc,) = records.load(records_dir)
        self.assertEqual((list(records.left([doc], p7.CASES[:5])), doc["verdict_by_script"]), (["cut-03", "cut-04", "cut-05"], "no_bar"))
        self.assertIn("ended in it", doc["summary"]["not_run"]["cut-03"])

    def test_it_never_runs_on_a_schools_image(self):
        rig = Rig(self, variant=PROD)
        args = self.args(images=self.tmp(), cases=["cut-01"], seed=1, off=None, on=None)
        self.assertEqual(self.bench(p7, rig.sb, args, port=rig.port, power=rig)[0], "stopped")

    def test_prepare_signs_the_copies_and_the_images_that_fail(self):
        rig, folder = Rig(self, variant=BENCH), self.tmp()
        image, failing, key = (os.path.join(folder, name) for name in ("image", "failing", "key.pem"))
        for path, data in ((image, rig.image(4)), (failing, rig.image(4))):
            with open(path, "wb") as fh:
                fh.write(data)
        from cryptography.hazmat.primitives import serialization as s  # noqa: PLC0415

        with open(key, "wb") as fh:                              # a throwaway key, for the host's openssl
            fh.write(rig.key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
        with mock.patch.object(p7.fwimage, "changed", lambda _data, build: rig.image(build)), mock.patch.object(p7, "COPIES", 3), \
                mock.patch.object(p7, "FAILING", 2), contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(p7.main(["--prepare", "--image", image, "--fail-image", failing, "--key", key, "--images", os.path.join(folder, "out")]), 0)
            with self.assertRaisesRegex(SystemExit, "openssl"):
                p7.prepare(image, failing, os.path.join(folder, "no key"), os.path.join(folder, "unsigned"))
        self.assertEqual(os.listdir(os.path.join(folder, "unsigned")), [], "a copy without its signature is no update")
        images = p7.Images(os.path.join(folder, "out"))
        self.assertEqual(([p7.image_build(c) for c in images.copies], [p7.image_build(c) for c in images.failing]), ([4, 5, 6], [7, 8]))
        for copy in images.copies + images.failing:
            self.assertTrue(F.verify_raw(F.raw_public(rig.key), copy[:-68], copy[-64:]))


class Items(BenchCase):
    def run_item(self, item, rig, **extra):
        args = self.args(items=[item], servo_port=None, image=None, authority_key=None)
        vars(args).update(extra)
        verdict, doc, _said = self.bench(hil, rig.sb, args, port=rig.port)
        self.assertNotEqual(verdict, "stopped", doc)
        return doc["summary"]

    def signature(self, core=None):
        rig, folder = Rig(self, variant=PROD, core=core), self.tmp()
        path = os.path.join(folder, "image")
        with open(path, "wb") as fh:
            fh.write(rig.image(1))
        with mock.patch.object(hat_update.fwimage, "changed", lambda _data, build: rig.image(build)):
            return self.run_item("dfu-signature", rig, image=path)

    def test_dfu_signature(self):
        summary = self.signature()
        self.assertEqual((summary["failures"], summary["not_run"].get("dfu-signature")), ([], None))
        self.assertEqual({summary["cases"]["dfu-signature"][k] for k in ("unsigned", "zeros for a signature", "a foreign key")}, {"dfu_signature"})
        (core,) = self.broken_cores([[("dfu.c", "if (!d->hal->finish(ctx)) return refused(d, BP_CODE_DFU_SIGNATURE);", "(void)d->hal->finish(ctx);")]])
        self.assertIn("not dfu_signature", " ".join(self.signature(core)["failures"]))
        (core,) = self.broken_cores([[("dfu.c", "    if (variant == BP_VARIANT && build <= d->board->info.build_number) return BP_CODE_DOWNGRADE;\n", "")]])
        self.assertIn("the same build again: answered", " ".join(self.signature(core)["failures"]))

    def test_dfu_signature_wants_the_image_the_board_runs(self):
        rig = Rig(self, variant=PROD)
        self.assertIn("--image", self.run_item("dfu-signature", rig)["not_run"]["dfu-signature"])

    def idle(self, core=None):
        rig = Rig(self, variant=PROD, core=core)
        with mock.patch.object(hat_update, "signature", lambda _key, told: F.sign_raw(
                rig.authority, bytes(told["nonce"]) + bytes(told["mac"]) + told["counter"].to_bytes(4, "little") + hat_update.PROVISION)):
            return self.run_item("passthrough-idle", rig, authority_key="on its medium")

    def test_passthrough_idle(self):
        summary = self.idle()
        self.assertEqual((summary["failures"], summary["not_run"].get("passthrough-idle")), ([], None))
        (core,) = self.broken_cores([[("passthrough.h", "#define BP_PASS_SILENCE_US 600000000", "#define BP_PASS_SILENCE_US 3000000")]])
        self.assertIn("without a word", " ".join(self.idle(core)["failures"]))
        for name, fault, want in (
                ("opens for any signature", ("if (!p->dfu->hal->authority_signed(b->hal->ctx, p->message, sizeof p->message, m->sig)) {",
                                             "(void)p->dfu->hal->authority_signed(b->hal->ctx, p->message, sizeof p->message, m->sig); if (0) {"),
                 "one wrong bit"),
                ("lets every register through", ("            if (writable(reg) && (reg != BP_REG_TORQUE_ENABLE || packet[k] == reg40[0])) continue;",
                                                "            (void)writable; (void)reg40; continue;"), "not passthrough_forbidden")):
            with self.subTest(gate=name):
                (core,) = self.broken_cores([[("passthrough.c", *fault)]])
                self.assertIn(want, " ".join(self.idle(core)["failures"]))

    def test_passthrough_idle_wants_the_key(self):
        self.assertIn("--authority-key", self.run_item("passthrough-idle", Rig(self, variant=PROD))["not_run"]["passthrough-idle"])

    def test_the_hosts_openssl_signs_the_challenge(self):
        key = F.new_key()
        from cryptography.hazmat.primitives import serialization as s  # noqa: PLC0415

        path = os.path.join(self.tmp(), "key.pem")
        with open(path, "wb") as fh:
            fh.write(key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
        told = {"nonce": bytes(range(32)), "mac": bytes(6), "counter": 7}
        raw = hat_update.signature(path, told)
        self.assertTrue(F.verify_raw(F.raw_public(key), bytes(range(32)) + bytes(6) + (7).to_bytes(4, "little") + hat_update.PROVISION, raw))
        with self.assertRaisesRegex(hat_arm.NotDone, "passphrase"):
            hat_update.signature(os.path.join(self.tmp(), "nothing"), told)
        with mock.patch.object(subprocess, "run", side_effect=FileNotFoundError(2, "No such file or directory", "openssl")), \
                self.assertRaisesRegex(hat_arm.NotDone, "PATH"):         # as on a Windows PC: neither a cable nor a port
            hat_update.signature(path, told)

    def test_prov_nonces(self):
        summary = self.run_item("prov-nonces", Rig(self, variant=PROD))
        self.assertEqual((summary["failures"], summary["not_run"].get("prov-nonces")), ([], None))
        self.assertEqual(summary["cases"]["prov-nonces"]["challenges"], 1000)
        with self.subTest(fault="a generator that is none"):
            dull = Rig(self, variant=PROD, rng=lambda n: bytes(n))
            self.assertIn("are ones", " ".join(self.run_item("prov-nonces", dull)["failures"]))
        with self.subTest(fault="a generator that begins again"):
            fair, given = random.Random(5), []
            (core,) = self.broken_cores([[("passthrough.c", "        p->message[NONCE - 4u + k] ^= p->message[COUNTER_AT + k];\n", "")]])

            def again(n):
                given.append(given[len(given) - 700] if len(given) >= 700 else fair.randbytes(n))
                return given[-1]
            self.assertIn("came again", " ".join(self.run_item("prov-nonces", Rig(self, variant=PROD, rng=again, core=core))["failures"]))
        with self.subTest(fault="a counter that is not kept"):
            rig = Rig(self, variant=PROD)
            rig.flash.save = lambda _record: True
            self.assertIn("counter did not go up", " ".join(self.run_item("prov-nonces", rig)["failures"]))


if __name__ == "__main__":
    unittest.main()
