# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The kernel's revision-7 rules (spec B, B08 acceptance 18; main spec §12 P50).

``core/`` uses only fixed-width integers (``long`` is 4 bytes on the ESP32 and 8 on the host); a SETPOINT
outside mode TELEOP/SETPOINT is dropped with rule 5 and never becomes the newest frame; re-entering a mode
discards the old frame; CONFIG key 4 scales the tracker from the next MODE entry on and only tightens;
HELLO_ACK ``features`` carries ``BP_TRACKER``; and the kernel families' runner prints its hashes in the
form ``hat_a/tools/fwbuild.py`` parses and compares for ``build.sh --qemu-vectors``.
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, Rig  # noqa: E402

CORE = os.path.join(_REPO, "native", "firmware", "core")
VECTORS = os.path.join(_REPO, "native", "protocol", "vectors", "executor")
FWBUILD = os.path.join(_REPO, "native", "firmware", "hat_a", "tools", "fwbuild.py")
# The kernel's arithmetic: here size_t is not even an index (every quantity is a fixed-width integer).
ARITHMETIC = ("executor.c", "executor.h", "generator.c", "generator.h", "tracker.c", "tracker.h", "watchdog.c",
              "watchdog.h", "monitor.c", "monitor.h")


def code_tokens(path):
    """The identifiers of a C file outside comments, strings and character constants."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    text = re.sub(r'"(\\.|[^"\\])*"', '""', text)
    text = re.sub(r"'(\\.|[^'\\])*'", "''", text)
    return text


class CoreFixedWidthTypes(unittest.TestCase):
    def test_no_long_or_short_anywhere_in_core(self):
        files = sorted(f for f in os.listdir(CORE) if f.endswith((".c", ".h")))
        files += sorted(os.path.join("generated", f) for f in os.listdir(os.path.join(CORE, "generated"))
                        if f.endswith((".c", ".h")))
        self.assertGreater(len(files), 30)
        for name in files:
            with self.subTest(file=name):
                code = code_tokens(os.path.join(CORE, name))
                self.assertIsNone(re.search(r"\b(long|short)\b", code), "long, long long, short, unsigned long")

    def test_size_t_only_as_an_index(self):
        for name in ARITHMETIC:
            with self.subTest(file=name):
                self.assertNotIn("size_t", code_tokens(os.path.join(CORE, name)), "the arithmetic files")
        for name in sorted(f for f in os.listdir(CORE) if f.endswith(".c")):
            code = code_tokens(os.path.join(CORE, name))
            for m in re.finditer(r"\(size_t\)\s*\(?\s*([A-Za-z_][\w>.\-]*)", code):
                with self.subTest(file=name, cast=m.group(0)):
                    self.assertNotRegex(m.group(1), r"_us\b|tick|goal|pos", "a time or a tick is never a size_t")


class Base(unittest.TestCase):
    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")
        self.rigs = []

    def tearDown(self):
        for r in self.rigs:
            rc, out, err = r.replay()
            self.assertEqual(rc, 0, out + err)
            r.close()

    def rig(self, tracker=False):
        r = Rig(fs.v1_arm(present=HOME), tracker=tracker)
        self.rigs.append(r)
        r.cycles(2)
        r.session()
        return r


class FrameOutsideMode(Base):
    def test_a_setpoint_outside_its_mode_is_dropped(self):
        for state in ("limp", "hold", "moving"):
            with self.subTest(state=state):
                r = self.rig()
                if state != "limp":
                    self.assertEqual(r.do("ENERGISE"), "ok")
                if state == "moving":
                    end = list(HOME)
                    end[0] += 300
                    self.assertEqual(r.traj([(0, list(HOME)), (2_000_000, end)]), "ok")
                    r.run_us(200_000)
                self.assertEqual(r.state, state)
                q = list(HOME)
                q[2] += 120
                r.setpoint(q)
                r.cycles(2)
                ev = r.events("setpoint_refused")
                self.assertEqual(len(ev), 1)
                self.assertEqual(ev[0]["data"][0], 5, "rule 5")
                self.assertEqual(ev[0]["data"][2], S.CODES["bad_mode"])
                if state == "limp":
                    continue
                if state == "moving":
                    self.assertEqual(r.do("STOP", kind=1, reserved=0), "ok")
                held = list(r.last_state()["goal"])
                mark = r.mark()
                self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
                r.cycles(5)
                self.assertTrue(all(g == held[sid - 1] for _t, sid, g in r.goal_writes(mark)),
                                "the dropped frame is not the newest: the held goal")


class ReentryDiscardsFrame(Base):
    def test_reentry_never_resumes_the_old_row(self):
        r = self.rig()
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        q = list(HOME)
        r.setpoint(q, (0, 2000, 0, 0, 0, 0), 100_000)  # a row: +200 ticks over its span
        r.cycles(3)  # mid-row
        self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
        held = list(r.last_state()["goal"])
        self.assertLess(held[1], HOME[1] + 200)
        mark = r.mark()
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        r.cycles(20)
        writes = r.goal_writes(mark)
        self.assertTrue(writes)
        self.assertTrue(all(g == held[sid - 1] for _t, sid, g in writes), "the held goal, never the old row's end")


class TrackerScale(Base):
    def peak_speed(self, r, distance=900):
        """Ticks per cycle at the peak of a rest-frame step on joint 2 (SETPOINT)."""
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        q = list(r.last_state()["goal"])
        q[1] += distance
        since = len(r.states())
        r.setpoint(q)
        r.run_us(3_000_000)
        path = [st["goal"][1] for st in r.states()[since:]]
        self.assertEqual(path[-1], q[1])
        self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
        return max(b - a for a, b in zip(path, path[1:]))

    def test_config_4_halves_v_and_a_from_the_next_entry(self):
        r = self.rig(tracker=True)
        self.assertEqual(r.do("ENERGISE"), "ok")
        full = self.peak_speed(r)
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=50), "ok")
        q = list(r.last_state()["goal"])
        q[1] -= 900
        since = len(r.states())
        r.setpoint(q)
        r.run_us(3_000_000)
        inside = max(a - b for a, b in zip([st["goal"][1] for st in r.states()[since:]],
                                           [st["goal"][1] for st in r.states()[since + 1:]]))
        self.assertEqual(inside, full, "never in the middle of a mode")
        self.assertEqual(r.do("MODE", mode=0, reserved=0), "ok")
        half = self.peak_speed(r)
        vq = spec.TRACKER_VQ[1]
        self.assertLessEqual(abs(full - vq / spec.TRACKER_Q), 1, "V_j at 100 %")
        self.assertLessEqual(abs(half - (vq * 50 // 100) / spec.TRACKER_Q), 1, "V_j halved")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=60), "config_loosen")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=50), "ok", "equal: a no-op")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=19), "out_of_window")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=101), "out_of_window")
        # R1's compiled V_j is not scaled: a frame at V_j is accepted; the stop limits are not scaled: a
        # stale row brakes harder than the halved A_j could
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        q = list(r.last_state()["goal"])
        v = (0, spec.SETPOINT_V_TICKS_S[1], 0, 0, 0, 0)
        for _ in range(15):
            r.setpoint(q, v, 33_333)
            r.run_us(33_333)
            q = list(r.last_state()["goal"])
        self.assertEqual(r.events("setpoint_refused"), [], "V_j itself passes R1")
        since = len(r.states())
        r.run_us(500_000)
        path = [st["goal"][1] for st in r.states()[since:]]
        decel = max(-(c - 2 * b + a) for a, b, c in zip(path, path[1:], path[2:]))
        self.assertGreater(decel * spec.TRACKER_Q, spec.TRACKER_AQ[1] * 50 // 100 + spec.TRACKER_Q // 2,
                           "the brake uses the unscaled stop limit A_s")
        self.assertLessEqual(decel * spec.TRACKER_Q, spec.TRACKER_STOP_AQ + 2 * spec.TRACKER_Q)

    def test_without_the_tracker_the_key_changes_nothing(self):
        r = self.rig(tracker=False)
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.do("CONFIG", key=4, reserved=0, value=50), "ok")
        self.assertEqual(r.do("MODE", mode=2, reserved=0), "ok")
        q = list(HOME)
        q[1] += 300
        r.setpoint(q)
        r.cycles(1)
        self.assertEqual(list(r.last_state()["goal"]), q, "the goal is q at once: nothing to scale")


class HelloFeatures(Base):
    def test_features_bit0_is_the_builds_tracker(self):
        for tracker in (False, True):
            with self.subTest(tracker=tracker):
                r = Rig(fs.v1_arm(present=HOME), tracker=tracker)
                self.rigs.append(r)
                r.cycles(2)
                ack = r.h.hello()
                self.assertEqual(ack["features"], 1 if tracker else 0, "bit 0 = BP_TRACKER, every other bit 0")


def _fwbuild():
    loader = importlib.util.spec_from_file_location("_fwbuild_b08", FWBUILD)
    module = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(module)
    return module


class HostRunnerHashForm(Base):
    def test_fwbuild_parses_and_accepts_every_kernel_family(self):
        fw = _fwbuild()
        files = {}
        text = []
        for tracker, families in ((False, ("stop", "read_fail", "setpoint_validate", "generator")),
                                  (True, ("tracker",))):
            binary = hostbuild.build_kernel_vectors(tracker=tracker)
            for family in families:
                path = os.path.join(VECTORS, f"{family}.json")
                with open(path, encoding="utf-8") as fh:
                    files[family] = json.load(fh)
                out = hostbuild.run(binary, family, path)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                text.append(out.stdout)
        run = fw.parse_vector_run("".join(text))
        self.assertEqual(sorted(run["families"]), sorted(files))
        problems = [p for p in fw.compare_vector_runs(run, run, files) if not p.startswith("unit checks")]
        self.assertEqual(problems, [], "the form build.sh --qemu-vectors compares")
        self.assertEqual(sorted(os.path.splitext(f)[0] for f in os.listdir(VECTORS)), sorted(files),
                         "every kernel family file has a runner family")


if __name__ == "__main__":
    unittest.main()
