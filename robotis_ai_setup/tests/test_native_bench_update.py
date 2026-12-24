# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Bench P7 and the checklist's items about updates and the provisioning gate, against the soft board (``native_bench_hat.py``):
each passes a sound board and fails one in which the thing it looks for is broken."""

from __future__ import annotations

import os
import random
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
from edubotics_devboard.rig import HOME  # noqa: E402
from lib import hat_arm, hat_update  # noqa: E402

PROD, BENCH = 1, 2
TASK_WDT = 6


class Rig:
    """A board that takes updates, and its two plugs."""

    def __init__(self, case, *, variant, core=None, erase_ms=0, images=None, rng=None, seed=1, build=1):
        self.key, self.authority = F.new_key(), F.new_key()
        self.variant = variant
        self.flash = F.CutFlash(self.image(build), random.Random(seed))
        self.sb = case.board(fs.v1_arm(present=HOME), core=core, variant=variant, flash=self.flash, flash_erase_ms=erase_ms,
                             images=images, rng=rng)
        self.off = False

    def image(self, build, **kw):
        return F.make_image(build, variant=self.variant, update_key=F.raw_public(self.key), authority_key=F.raw_public(self.authority),
                            size=6_000, **kw)

    def signed(self, build):
        return F.sign(self.image(build), self.key)

    def port(self):
        rig = self

        class Port(S.SoftBoardSerial):
            def _check(self):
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
        """The plug goes a little later than the prompt: whatever the flash does then stays half done."""
        self.flash.cut_in = 1
        self.sb.advance(3_000)
        self.off, self.flash.dead = True, True

    def back(self):
        self.flash.dead, self.flash.cut_in, self.off = False, None, False
        self.sb.reset(1)


class P7(BenchCase):
    def run_p7(self, rig, *, cuts=50, fail=None, copies=60, first=2):
        with tempfile.TemporaryDirectory() as folder:
            for build in range(first, first + copies):
                with open(os.path.join(folder, f"b{build:05d}.bin"), "wb") as fh:
                    fh.write(rig.signed(build))
            failing = os.path.join(folder, "failing")
            if fail:
                with open(failing, "wb") as fh:
                    fh.write(rig.signed(fail))
            args = self.args(images=folder, fail_image=failing if fail else None, cuts=cuts, seed=3, off=None, on=None)
            verdict, doc, _said = self.bench(p7, rig.sb, args, port=rig.port, power=rig)
        self.assertNotEqual(verdict, "stopped", doc)
        return verdict, doc["summary"]

    def test_fifty_cuts_and_the_failing_image(self):
        rig = Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}}, erase_ms=90)
        verdict, summary = self.run_p7(rig, fail=900)
        self.assertEqual((summary["failures"], verdict), ([], "pass"))
        # two: the first chunk erases the slot's selection and its first sector in one pass. The chip pauses between them
        # (hal_update.c, paused()), which the soft board does not
        self.assertTrue(180_000 <= summary["longest_flash_operation_us"] <= 200_000, summary["longest_flash_operation_us"])
        self.assertEqual(len(summary["cuts"]), 50)
        self.assertEqual({c["moment"] for c in summary["cuts"]}, {name for name, _w in p7.MOMENTS})
        self.assertGreater(len({c["runs"] for c in summary["cuts"]}), 3, "some updates got through")
        self.assertEqual(summary["failing_image"]["again"], "dfu_rejected")

    def test_what_did_not_happen_is_no_pass(self):
        rig = Rig(self, variant=BENCH)
        verdict, summary = self.run_p7(rig, cuts=5)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("failing image", summary["not_run"])

    def test_a_board_that_bans_nothing_fails(self):
        (core,) = self.broken_cores([[("dfu.c", "r->rejected[0] = r->trying;", "(void)r->rejected[0];")]], variant=S.BENCH)
        rig = Rig(self, variant=BENCH, core=core, images={900: {"crash": TASK_WDT}})
        verdict, summary = self.run_p7(rig, cuts=2, fail=900)
        self.assertEqual(verdict, "fail")
        self.assertIn("not dfu_rejected", " ".join(summary["failures"]))

    def test_an_erase_that_takes_too_long_fails(self):
        verdict, summary = self.run_p7(Rig(self, variant=BENCH, erase_ms=1200), cuts=3)
        self.assertEqual(verdict, "fail")
        self.assertIn("sends it again after 1000", " ".join(summary["failures"]))

    def test_the_longest_flash_operation(self):
        """In the board's own clock, whatever the line does; neither a lost STATE nor a restart is one."""
        def states(*rows):
            return [(at, "STATE", {"cycle": c, "board_us": us}) for at, c, us in rows]
        for name, heard, want in (
                ("an erase", states((1.0, 5, 50_000), (1.4, 6, 450_000), (1.41, 7, 460_000)), 400_000),
                ("two, the longer counts", states((1.0, 5, 50_000), (1.1, 6, 150_000), (1.4, 7, 450_000)), 300_000),
                ("the STATE before it left late", states((1.4, 5, 50_000), (1.4, 6, 450_000)), 400_000),
                ("STATEs were lost", states((1.0, 5, 50_000), (1.4, 45, 450_000)), None),
                ("the board began again", states((9.0, 100, 1_300_000), (15.0, 101, 2_000_000)), None),
                ("every cycle on time", states((1.0, 5, 50_000), (1.01, 6, 60_000), (1.03, 7, 71_000)), None),
                ("nothing heard", [(1.0, "HEALTH", {})], None)):
            with self.subTest(run=name):
                self.assertEqual(hat_update.longest_flash_us(heard), want)

    def test_a_flash_nobody_saw_working_is_no_pass(self):
        verdict, summary = self.run_p7(Rig(self, variant=BENCH, images={900: {"crash": TASK_WDT}}), fail=900)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertNotIn("longest_flash_operation_us", summary)
        self.assertIn("no cycle of the board was late", " ".join(summary["not_run"].values()))

    def test_a_board_that_stays_dark_fails(self):
        rig = Rig(self, variant=BENCH)
        rig.back = lambda: None
        verdict, summary = self.run_p7(rig, cuts=4)
        self.assertEqual((verdict, len(summary["cuts"])), ("fail", 1))
        self.assertIn("DOES NOT ANSWER", summary["failures"][0])

    def test_a_plug_nobody_pulled_is_no_failure_of_the_board(self):
        rig = Rig(self, variant=BENCH)
        rig.cut = lambda what: None
        verdict, summary = self.run_p7(rig, cuts=2)
        self.assertEqual((verdict, summary["failures"]), ("no_bar", []))
        self.assertIn("never lost its power", summary["not_run"]["cut 1"])

    def test_ctrl_c_keeps_what_was_done(self):
        rig, cut = Rig(self, variant=BENCH), 0

        def third_time_he_has_enough(what, pull=rig.cut):
            nonlocal cut
            cut += 1
            if cut == 3:
                raise KeyboardInterrupt
            pull(what)
        rig.cut = third_time_he_has_enough
        kept = []
        with mock.patch.object(p7.hat_link, "write_record", side_effect=lambda *a, **kw: kept.append(kw)), self.assertRaises(KeyboardInterrupt):
            self.run_p7(rig, cuts=5)
        ((summary, verdict),) = [(kw["summary"], kw["verdict"]) for kw in kept]
        self.assertEqual((len(summary["cuts"]), verdict), (2, "no_bar"))
        self.assertIn("ended the program", summary["not_run"]["cut 3"])

    def test_it_never_runs_on_a_schools_image(self):
        rig = Rig(self, variant=PROD)
        args = self.args(images=self.tmp(), fail_image=None, cuts=1, seed=1, off=None, on=None)
        self.assertEqual(self.bench(p7, rig.sb, args, port=rig.port, power=rig)[0], "stopped")

    def test_prepare_signs_newer_copies(self):
        rig, folder = Rig(self, variant=BENCH), self.tmp()
        image, key = os.path.join(folder, "image"), os.path.join(folder, "key.pem")
        with open(image, "wb") as fh:
            fh.write(rig.image(4))
        from cryptography.hazmat.primitives import serialization as s  # noqa: PLC0415

        with open(key, "wb") as fh:                              # a throwaway key, for the host's openssl
            fh.write(rig.key.private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()))
        with mock.patch.object(p7.fwimage, "changed", lambda _data, build: rig.image(build)):
            p7.prepare(image, key, os.path.join(folder, "out"), 3)
        copies = p7.load(os.path.join(folder, "out"))
        self.assertEqual([p7.image_build(c) for c in copies], [5, 6, 7])
        for copy in copies:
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
        (core,) = self.broken_cores([[("dfu.c", "if (!d->hal->finish(ctx)) return fail(d, BP_CODE_DFU_SIGNATURE);", "(void)d->hal->finish(ctx);")]])
        self.assertIn("not dfu_signature", " ".join(self.signature(core)["failures"]))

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
        with self.assertRaises(hat_arm.NotDone):
            hat_update.signature(os.path.join(self.tmp(), "nothing"), told)

    def test_prov_nonces(self):
        summary = self.run_item("prov-nonces", Rig(self, variant=PROD))
        self.assertEqual((summary["failures"], summary["not_run"].get("prov-nonces")), ([], None))
        self.assertEqual(summary["cases"]["prov-nonces"]["challenges"], 1000)
        with self.subTest(fault="a generator that is none"):
            dull = Rig(self, variant=PROD, rng=lambda n: bytes(n))
            self.assertIn("are ones", " ".join(self.run_item("prov-nonces", dull)["failures"]))
        with self.subTest(fault="a counter that is not kept"):
            rig = Rig(self, variant=PROD)
            rig.flash.save = lambda _record: True
            self.assertIn("counter did not go up", " ".join(self.run_item("prov-nonces", rig)["failures"]))


if __name__ == "__main__":
    unittest.main()
