# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The bench scripts of B03 — B1 bus timing, B3 port-open reset, S13c echo latency — against the
real firmware core (spec B, B03; appendix proofs §2).

The core runs on the host (``core_harness --serve``, simulated board time) behind a pyserial-like
object (``coreharness.FakeBoardSerial``), so each script's protocol client, its arithmetic and its
record are exercised before the owner's bench session; the bars themselves are judged there.
"""

from __future__ import annotations

import argparse
import contextlib
import gzip
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
_HOST = os.path.join(_REPO, "native", "firmware", "host")
for _p in (_BENCH, _HOST):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from native_bench_hat import the_record  # noqa: E402

import b1_bus_timing as b1  # noqa: E402
import b3_port_open_reset as b3  # noqa: E402
import coreharness as ch  # noqa: E402
import s13c_echo_latency as s13c  # noqa: E402
from lib import bench_bus, hat_link  # noqa: E402

DIAG = 3
RECORD_KEYS = {"schema", "record_id", "gate", "script", "script_sha256", "repo_commit", "started_at", "operator",
               "rig", "firmware", "parameters", "raw_files", "summary", "proposed_bar", "verdict_by_script", "notes"}


def _args(tmp, **extra):
    base = dict(port="fake", arm_serial="V1-TEST", supply="test", pc_model="test", os_build="test", cpu="test",
                ram_gb=0, power="unknown", image_sha256="", notes="", records_dir=tmp, standard_user="yes")
    base.update(extra)
    return argparse.Namespace(**base)


class _WithBoard(unittest.TestCase):
    def board(self, **kwargs):
        ch.hostbuild.need_compiler(self)
        fake = ch.FakeBoardSerial(DIAG, **kwargs)
        self.addCleanup(self._stop, fake)
        return fake

    def _stop(self, fake):
        returncode, stderr = fake.shutdown()
        self.assertNotIn("runtime error", stderr)
        self.assertNotIn("AddressSanitizer", stderr)

    def tmp(self):
        tmp = tempfile.mkdtemp(prefix="bench_records_")
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        return tmp

    def assert_record(self, folder, gate):
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            record = json.load(fh)
        self.assertEqual(set(record), RECORD_KEYS)
        self.assertEqual(record["gate"], gate)
        self.assertEqual(record["schema"], "edubotics-bench-record/1")
        self.assertTrue(record["record_id"].startswith(f"{gate}-"))
        for raw in record["raw_files"]:
            with open(os.path.join(folder, raw["path"]), "rb") as fh:
                data = fh.read()
            self.assertEqual(hashlib.sha256(data).hexdigest(), raw["sha256"])
            self.assertEqual(len(data), raw["bytes"])
            gzip.decompress(data).decode("utf-8")
        return record


class S13cAgainstTheCore(_WithBoard):
    def test_echo_round_trips_and_their_record(self):
        fake = self.board()
        link = hat_link.HatLink(fake)
        self.assertIsNotNone(link.probe())
        tmp = self.tmp()
        with contextlib.redirect_stdout(io.StringIO()):
            summary = s13c.run(link, _args(tmp, count=50, size=64, driver="usbser"), "2026-12-07T00:00:00Z")
        self.assertEqual(summary["round_trips"], 50)
        self.assertEqual(summary["lost"], 0)
        folder = the_record(tmp)
        record = self.assert_record(folder, "S13c")
        self.assertEqual(record["firmware"]["variant"], "diag")
        self.assertEqual(record["parameters"]["driver"], "usbser")

    def test_summary_and_bar(self):
        results = [(i, int((1 + i % 4) * 1e6)) for i in range(100)]  # 1..4 ms
        summary = s13c.summarise(results)
        self.assertEqual(summary["verdict"], "pass")
        self.assertEqual(summary["p99_ms"], 4.0)
        self.assertEqual(s13c.summarise(results + [(100, int(5e6))] * 2)["verdict"], "fail")
        self.assertEqual(s13c.summarise(results + [(100, None)])["verdict"], "fail")


class B1AgainstTheCore(_WithBoard):
    def test_every_shape_both_conditions_and_the_record(self):
        fake = self.board(scenario=["turn all 30"])
        link = hat_link.HatLink(fake)
        self.assertIsNotNone(link.probe())
        tmp = self.tmp()
        prompts = []
        # this board only answers commands: it sends no HEALTH, so nothing tells whether its servos hold
        off = mock.patch.object(hat_link, "seen", lambda _link: bench_bus.Seen((), ()))
        # A board without a clock runs as fast as the host lets it, and a busy host is late with 8 cycles too, by seconds: more of either would rightly fail against
        # the host's clock. What the program itself allows is held in ``test_the_bars``.
        with contextlib.redirect_stdout(io.StringIO()), off, mock.patch.object(b1, "LINK_S", 60.0):
            verdict = b1.run(link, _args(tmp, cycles=8, period_us=10_000, shapes=[1, 2, 3, 4, 5]),
                             "2026-12-07T00:00:00Z", ask=prompts.append)
        self.assertEqual(verdict, "pass")
        self.assertEqual(len(prompts), 1, "the operator is asked once, before the moved-by-hand run")
        folder = the_record(tmp)
        record = self.assert_record(folder, "B1")
        self.assertEqual(set(record["summary"]), {"limp", "moved_by_hand", "failures"})
        self.assertEqual(record["summary"]["limp"]["4"]["n"], 8)
        self.assertLess(record["summary"]["limp"]["4"]["p99_us"], 3000)
        with open(os.path.join(folder, "raw", "bus_timing.csv.gz"), "rb") as fh:
            lines = gzip.decompress(fh.read()).decode().splitlines()
        self.assertEqual(len(lines), 1 + 10)  # header, 5 shapes × 2 conditions

    def test_the_bars(self):
        def result(n=10000, p99=2000, missed=0, corrupt=0, took_s=None):
            return {"n": n, "p50_us": 1500, "p99_us": p99, "max_us": p99, "missed": missed, "corrupt": corrupt,
                    "hist": [0] * 32, "t_first_byte_median_us": [40] * 6,
                    "took_s": (n - 1) / 100 if took_s is None else took_s}
        good = {"limp": {4: result(), 5: result(p99=3900)}}
        self.assertEqual(b1.judge(good)[1], "pass")
        self.assertEqual(b1.judge({"limp": {4: result(p99=3001)}})[1], "fail")
        self.assertEqual(b1.judge({"limp": {5: result(p99=4001)}})[1], "fail")
        self.assertEqual(b1.judge({"limp": {1: result(missed=1)}})[1], "fail")
        self.assertEqual(b1.judge({"limp": {1: result(corrupt=5)}})[1], "pass")   # 5 / 60 000 < 1e-4
        self.assertEqual(b1.judge({"limp": {1: result(corrupt=6)}})[1], "fail")   # 6 / 60 000 = 1e-4
        self.assertEqual(b1.judge({"limp": {3: result(n=0)}})[1], "fail")
        self.assertEqual(b1.judge(good, 10000)[1], "pass")
        self.assertEqual(b1.judge({"limp": {4: result(n=100)}}, 10000)[0]["failures"], ["limp shape 4: 100 of 10000 cycles"])
        # the board's word against this computer's clock: 0.2 % and the link's 0.1 s
        self.assertEqual(b1.judge({"limp": {4: result(took_s=100.25)}})[1], "pass")
        for took_s in (100.5, 99.5, 50.0, 200.0):
            self.assertIn("its times mean nothing", b1.judge({"limp": {4: result(took_s=took_s)}})[0]["failures"][0])


    def test_ctrl_c_keeps_the_runs_that_were_finished(self):
        link = hat_link.HatLink(self.board())
        self.assertIsNotNone(link.probe())
        tmp = self.tmp()

        def stop(_prompt):
            raise KeyboardInterrupt
        with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt):
            b1.run(link, _args(tmp, cycles=8, period_us=10_000, shapes=[1, 4]), "2026-12-07T00:00:00Z", ask=stop)
        record = self.assert_record(the_record(tmp), "B1")
        self.assertEqual(record["verdict_by_script"], "no_bar")
        self.assertEqual(set(record["summary"]["limp"]), {"1", "4"})
        self.assertEqual(record["summary"]["not_run"].keys(), {"moved_by_hand shape 1", "moved_by_hand shape 4"})


class B3AgainstTheCore(_WithBoard):
    def opener(self, fake):
        def open_(deasserted):
            fake.dtr = not deasserted
            fake.rts = not deasserted
            fake.open()
            return fake
        return open_

    def test_resets_are_counted_by_boot_id_per_phase(self):
        # A board that restarts whenever the port opens with the lines asserted (pyserial's defaults).
        fake = self.board(on_open=lambda dtr, rts: "reset" if (dtr or rts) else None)
        tmp = self.tmp()
        with contextlib.redirect_stdout(io.StringIO()):
            verdict = b3.run(self.opener(fake), _args(tmp, cycles=6), "2026-12-07T00:00:00Z")
        self.assertEqual(verdict, "pass")
        folder = the_record(tmp)
        record = self.assert_record(folder, "B3")
        self.assertEqual(record["summary"]["deasserted"]["resets"], 0)
        self.assertEqual(record["summary"]["pyserial_defaults"]["resets"], 6)
        # uptime is only the second signal: a board that restarts at every open answers at nearly the
        # same uptime each time, which is why boot_id is the detector (FX-A6)
        self.assertLessEqual(record["summary"]["pyserial_defaults"]["uptime_back"], 6)

    def begun(self, fake, cycles=3, ask=None):
        """(the verdict or what ended it, the record, what he was asked) of a run; without ``ask`` he answers nothing."""
        asked, tmp = [], self.tmp()

        def nothing(prompt):
            asked.append(prompt)
            raise KeyboardInterrupt
        with contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()):
            try:
                end = b3.run(self.opener(fake), _args(tmp, cycles=cycles), "2026-12-07T00:00:00Z", ask=ask or nothing)
            except KeyboardInterrupt:
                end = "Ctrl+C"
        self.said = said.getvalue()
        return end, self.assert_record(the_record(tmp), "B3") if end != "Ctrl+C" else None, asked

    def test_a_board_in_its_download_mode_is_waked_before_the_first_cycle(self):
        """It did not answer the first look, nothing was asked, and 2 000 cycles ran beside an arm that may stand."""
        opens = []
        fake = self.board(on_open=lambda dtr, rts: opens.append(1) or ("download" if len(opens) == 1 else None))
        looked = []
        real = b3.hat_link.limp_first
        with mock.patch.object(b3.hat_link, "limp_first", lambda look, ask, hands: looked.append(len(opens)) or real(look, ask, hands=hands)):
            verdict, record, asked = self.begun(fake)
        self.assertEqual((looked, asked), ([1], []), "looked at the servos on the very first open")
        first = record["summary"]["deasserted"]
        self.assertEqual((verdict, first["cycles"], first["download_mode_entries"]), ("fail", 3, 1), "that the open had put it there still counts")
        self.assertEqual(self.said.count(b3.SLEPT), 1, "and he reads why")

    def test_a_board_that_says_nothing_at_all_is_looked_at_until_it_answers(self):
        """He mended the cable and typed the word, and 2 000 cycles later a healthy board had failed: nobody had looked again."""
        dead = [True]
        fake = self.board()
        real, looked = b3.hat_link.HatLink.probe, []
        limp = b3.hat_link.limp_first

        def ask_him(mended_after, *words):
            """The answers; the cable is in once he has given so many."""
            given = []

            def answers(prompt):
                given.append(prompt)
                dead[0] = len(given) < mended_after
                if len(given) > len(words):
                    raise KeyboardInterrupt
                return words[len(given) - 1]
            return given, answers
        with mock.patch.object(b3.hat_link.HatLink, "probe", lambda link, **kw: None if dead[0] else real(link, **kw)), \
                mock.patch.object(b3.hat_link, "limp_first", lambda look, ask, hands: looked.append(dead[0]) or limp(look, ask, hands=hands)):
            given, answers = ask_him(99, "", "yes", "again", "again")
            self.assertEqual(self.begun(fake, ask=answers)[0], "Ctrl+C", "as long as it says nothing nothing begins")
            self.assertEqual((len(given), looked), (5, []))
            self.assertTrue(given[0].startswith("The board does not answer, not after a restart either: NOBODY KNOWS WHETHER THE ARM STANDS."), given[0])
            dead[0] = True
            given, answers = ask_him(2, "again", "again")
            verdict, record, _asked = self.begun(fake, ask=answers)
        self.assertEqual((verdict, len(given), looked), ("pass", 2, [False]), "then it asks about the arm, and the run is a good one")
        self.assertEqual(record["summary"]["deasserted"]["never_answered"], 0)

    def test_the_cable_is_pulled_and_put_back_between_two_looks(self):
        """That ends the port that was open, and while it is out there is none to open. The program ended there, without a record."""
        fake, state = self.board(), {"in": False, "opened": 0, "alive": 0}
        real, open_ = b3.hat_link.HatLink.probe, self.opener(fake)

        def opener(deasserted):
            if not state["in"] and state["opened"]:
                raise OSError("could not open port")
            state["opened"] += 1
            state["alive"] = state["opened"]
            return open_(deasserted)

        def probe(link, **kw):
            if state["alive"] != state["opened"]:
                raise OSError("the device was removed")
            return real(link, **kw) if state["in"] else None
        asked = []

        def answers(prompt):
            asked.append(prompt)
            state["alive"] = 0                      # pulled: whatever was open is gone
            state["in"] = len(asked) == 2           # at the first look again it is not back in yet
            return "again"
        with mock.patch.object(b3.hat_link.HatLink, "probe", probe), mock.patch.object(self, "opener", lambda _fake: opener):
            verdict, record, _asked = self.begun(fake, ask=answers)
        self.assertEqual((verdict, len(asked)), ("pass", 2))
        self.assertIn("could not open port", self.said)
        self.assertEqual(record["summary"]["deasserted"]["never_answered"], 0)

    def test_ctrl_c_keeps_the_cycles_and_is_no_pass(self):
        fake, tmp, cycles = self.board(), self.tmp(), []
        real = b3.one_cycle

        def one_cycle(*args, **kw):
            cycles.append(1)
            if len(cycles) == 5:
                raise KeyboardInterrupt
            return real(*args, **kw)
        with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(b3, "one_cycle", one_cycle):
            try:
                b3.run(self.opener(fake), _args(tmp, cycles=20), "2026-12-07T00:00:00Z")
            except KeyboardInterrupt:
                pass
        record = self.assert_record(the_record(tmp), "B3")
        self.assertEqual((record["verdict_by_script"], record["summary"]["deasserted"]["cycles"]), ("no_bar", 5), "the first look and four more")

    def test_count_on_known_rows(self):
        def row(boot_id, uptime, pulse=False, answered=True):
            return {"answered": answered, "en_pulse": pulse, "boot_id": boot_id, "uptime_ms": uptime}
        rows = [row(1, 500), row(1, 900), row(2, 300), row(2, 700), row(3, 200, pulse=True),
                row(None, None, answered=False), row(3, 900), row(4, 950)]
        summary, last = b3.count(rows)
        self.assertEqual(summary, {"cycles": 8, "resets": 2, "uptime_back": 1, "download_mode_entries": 1,
                                   "never_answered": 1})
        self.assertEqual(last["boot_id"], 4)
        # the previous phase's last answer carries over: a first cycle that restarted is a reset too
        summary, _ = b3.count([row(5, 100)], last)
        self.assertEqual((summary["resets"], summary["uptime_back"]), (1, 1))

    def test_a_reset_with_the_lines_deasserted_fails_the_bar(self):
        fake = self.board(on_open=lambda dtr, rts: "reset")
        with contextlib.redirect_stdout(io.StringIO()):
            verdict = b3.run(self.opener(fake), _args(self.tmp(), cycles=3), "2026-12-07T00:00:00Z")
        self.assertEqual(verdict, "fail")

    def test_a_board_whose_boot_id_never_changes_cannot_pass(self):
        """The reset detector is the board's own word: a clock that went back contradicts it, and at the end one ordered
        reset must show in it."""
        fake = self.board(on_open=lambda dtr, rts: None)
        real = b3.one_cycle

        def one_boot_id(*args, **kw):
            return dict(real(*args, **kw), boot_id=7)
        with mock.patch.object(b3, "one_cycle", one_boot_id):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                verdict = b3.run(self.opener(fake), _args(self.tmp(), cycles=3), "2026-12-07T00:00:00Z")
        self.assertEqual(verdict, "fail")
        self.assertIn("an ordered reset did not change the boot_id", out.getvalue())
        rows = [{"answered": True, "en_pulse": False, "boot_id": 7, "uptime_ms": ms} for ms in (900, 950, 200)]
        self.assertFalse(b3.clean(b3.count(rows)[0]))

    def test_the_rom_download_mode_is_left_with_one_en_pulse_and_counted(self):
        fake = self.board(on_open=lambda dtr, rts: "download" if (dtr and not rts) else None)
        rows = []
        for dtr_only in (False, True, False):
            def open_(deasserted, dtr_only=dtr_only):
                fake.dtr = dtr_only
                fake.rts = False
                fake.open()
                return fake
            rows.append(b3.one_cycle(open_, True))
        summary, _ = b3.count(rows)
        self.assertEqual([r["en_pulse"] for r in rows], [False, True, False])
        self.assertTrue(all(r["answered"] for r in rows))
        self.assertEqual(summary["download_mode_entries"], 1)
        self.assertEqual(summary["resets"], 0)  # the pulse's own restart is not a reset the port caused
        self.assertEqual(fake.resets, 1)


class OpensLikeTheArmLink(unittest.TestCase):
    """``open_port`` is the arm link's own open (review CI-22): exclusive, DTR and RTS deasserted before the
    open; only B3's ``pyserial_defaults`` phase keeps pyserial's defaults, which it measures."""

    def fake_serial(self):
        events = []

        class Serial:
            def __init__(self):
                object.__setattr__(self, "opened", False)

            def __setattr__(self, key, value):
                events.append((key, value, self.opened))
                object.__setattr__(self, key, value)

            def open(self):
                events.append(("open", True, self.opened))
                object.__setattr__(self, "opened", True)

        module = types.ModuleType("serial")
        module.Serial = Serial
        return module, events

    def test_the_arm_links_way_is_exclusive_with_the_lines_low_before_the_open(self):
        module, events = self.fake_serial()
        with mock.patch.dict(sys.modules, {"serial": module}):
            ser = hat_link.open_port("COM7", timeout=0.05)
        before = {key: value for key, value, opened in events if not opened and key != "open"}
        self.assertEqual(before["dtr"], False)
        self.assertEqual(before["rts"], False)
        self.assertIs(before["exclusive"], True)
        self.assertEqual((before["port"], before["baudrate"]), ("COM7", 2_000_000))
        self.assertTrue(ser.opened)
        self.assertEqual(ser.timeout, 0.05)

    def test_pyserial_defaults_touch_no_line_before_the_open(self):
        module, events = self.fake_serial()
        with mock.patch.dict(sys.modules, {"serial": module}):
            ser = hat_link.open_port("COM7", deasserted=False)
        before = {key for key, _value, opened in events if not opened}
        self.assertFalse(before & {"dtr", "rts"})
        self.assertTrue(ser.opened)

    def test_the_en_pulse_is_the_transports(self):
        class Lines:
            def __init__(self):
                self.seen = []

            def __setattr__(self, key, value):
                if key in ("dtr", "rts"):
                    self.seen.append((key, value))
                object.__setattr__(self, key, value)

        lines = Lines()
        with mock.patch("edubotics_armlink.transport.EN_PULSE_S", 0.0):
            hat_link.en_pulse(lines)
        self.assertEqual(lines.seen, [("dtr", False), ("rts", True), ("rts", False)])


class Scripts(unittest.TestCase):
    def test_each_script_starts_without_pyserial_and_explains_itself(self):
        for name in ("b1_bus_timing.py", "b3_port_open_reset.py", "s13c_echo_latency.py"):
            with self.subTest(script=name):
                result = subprocess.run([sys.executable, os.path.join(_BENCH, name), "--help"], capture_output=True,
                                        text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("--port", result.stdout)

    def test_the_histogram_bin_is_the_firmwares(self):
        with open(os.path.join(_REPO, "native", "firmware", "core", "diag.h"), encoding="utf-8") as fh:
            self.assertIn(f"#define BP_DIAG_HIST_BIN_US {b1.HIST_BIN_US}u", fh.read())


if __name__ == "__main__":
    unittest.main()
