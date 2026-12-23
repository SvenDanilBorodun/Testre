# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The tracker behind ``BP_TRACKER`` (spec B, B08 acceptance 17; owner MD6/MD8).

The tracker is compiled into every test build here and into no shipped variant (``BP_TRACKER`` stays
0 until X1's rule and the owner switch it on). Proven: the ``tracker`` vectors and C ↔ Python bit
equality (the vector runner, sanitised, also with ``-funsigned-char``); on the soft board the goals equal
the Python reference's cycle by cycle, a step reaches its target with bounded acceleration and no
overshoot (``TrackerSteps``), a ramp is followed without lag (``RampNoLag``), a stale row brakes without
swinging back (``BrakeNoReturn``), the closed-loop fuzz keeps the goal's second difference within
``A_s·h² + 2`` (``EdgeNoClamp``); the render-time ``isqrt32_ok`` assertion stops a limit table beyond
it; and each mutant M-T1 … M-T5 of appendix protocol §6.4 fails at least one vector.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hostbuild  # noqa: E402
import render  # noqa: E402
from edubotics_boardproto import arm_spec_gen as spec  # noqa: E402
from edubotics_boardproto.reference import generator as G  # noqa: E402
from edubotics_boardproto.reference import tracker as T  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, Rig  # noqa: E402

VECTORS = os.path.join(_REPO, "native", "protocol", "vectors", "executor")
TRACKER_FILE = os.path.join(VECTORS, "tracker.json")
MUTANTS = {101: "M-T1 the jerk clamp dropped", 102: "M-T2 Ac instead of Ae at the band edge",
           103: "M-T3 BRAKE at span without the grace", 104: "M-T4 BRAKE toward a frozen target",
           105: "M-T5 TELEOP brakes at 15 ms"}


def doc():
    with open(TRACKER_FILE, encoding="utf-8") as fh:
        return json.load(fh)


class Base(unittest.TestCase):
    def setUp(self):
        hostbuild.need_compiler(self)
        self.rigs = []

    def tearDown(self):
        for r in self.rigs:
            rc, out, err = r.replay()
            self.assertEqual(rc, 0, out + err)
            r.close()

    def board(self, mode):
        r = Rig(fs.v1_arm(present=HOME), tracker=True)
        self.rigs.append(r)
        r.cycles(2)
        r.session()
        self.assertEqual(r.do("ENERGISE"), "ok")
        self.assertEqual(r.do("MODE", mode=mode, reserved=0), "ok")
        self.held = list(r.last_state()["goal"])
        return r


class TrackerVectors(Base):
    def test_the_c_core_equals_the_reference_bit_for_bit(self):
        d = doc()
        for flags in ((), ("-funsigned-char",)):
            with self.subTest(flags=flags):
                b = hostbuild.build_kernel_vectors(tracker=True, extra_flags=flags)
                out = hostbuild.run(b, "tracker", TRACKER_FILE)
                self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                self.assertIn(f"family=tracker cases={d['count']} mismatches=0 hash={d['hash']}", out.stdout)
        self.assertTrue(T.isqrt32_ok(T.arm_config())[0])

    def test_each_mutant_fails_a_vector(self):
        for number, what in MUTANTS.items():
            with self.subTest(mutant=what):
                b = hostbuild.build_kernel_vectors(tracker=True, defines=(f"BP_MUTANT={number}",))
                out = hostbuild.run(b, "tracker", TRACKER_FILE)
                self.assertEqual(out.returncode, 1, f"{what} passed every tracker vector:\n{out.stdout}")
                self.assertRegex(out.stdout, r"mismatches=[1-9]")


def reference_goals(r, since, frames, mode, held):
    """The reference generator (tracker on) fed the board's own frames and cycle times."""
    g = G.Generator(tracker=True)
    g.enter(mode, held)
    out = []
    pending = sorted(frames, key=lambda f: f[3])
    for st in r.states()[since:]:
        while pending and pending[0][3] <= st["board_us"]:
            q, v, span, t = pending.pop(0)
            g.offer(q, v, span, t)
        out.append(g.cycle(st["board_us"]))
    return out


class TrackerSteps(Base):
    def test_a_step_reaches_its_target_like_the_reference(self):
        r = self.board(2)
        since = len(r.states())
        q = list(self.held)
        q[0] += 400
        q[1] -= 300
        frames = [(q, [0] * 6, 0, r.now)]
        r.setpoint(q)
        r.run_us(2_500_000)
        goals = [list(st["goal"]) for st in r.states()[since:]]
        self.assertEqual(goals, reference_goals(r, since, frames, G.SETPOINT, self.held),
                         "the board's goals are the reference's, cycle by cycle")
        self.assertEqual(goals[-1], q, "it arrives")
        for j, sign in ((0, 1), (1, -1)):
            path = [g[j] for g in goals]
            self.assertTrue(all((b - a) * sign >= 0 for a, b in zip(path, path[1:])), "monotone: no overshoot")
            cap = -(-spec.TRACKER_AQ[j] // spec.TRACKER_Q) + 2
            d2 = max(abs(c - 2 * b + a) for a, b, c in zip(path, path[1:], path[2:]))
            self.assertLessEqual(d2, cap, "bounded acceleration")


class RampNoLag(Base):
    def test_a_ramp_is_followed_without_lag(self):
        r = self.board(1)
        v = 600  # ticks/s on joint 1
        q0 = list(self.held)
        t0 = r.now
        frames, since = [], len(r.states())
        while r.now < t0 + 1_500_000:  # 900 ticks: the ramp stays inside joint 1's band
            q = list(q0)
            q[0] = q0[0] + v * (r.now - t0) // 1_000_000
            vf = [v, 0, 0, 0, 0, 0]
            frames.append((q, vf, 0, r.now))
            r.setpoint(q, vf, 0)
            r.run_us(20_000)  # a TELEOP relay streams within H_TELE (30 ms)
        states = r.states()[since:]
        lag = []
        for st in states:
            fr = max((f for f in frames if f[3] <= st["board_us"]), key=lambda f: f[3], default=None)
            if fr is None or st["board_us"] < t0 + 700_000:
                continue
            target = G.div_rha(fr[0][0] * 1_000_000 + v * (st["board_us"] - fr[3]), 1_000_000)
            lag.append(abs(st["goal"][0] - target))
        self.assertTrue(lag)
        self.assertLessEqual(max(lag), 2, "the goal follows q + v_ff·age within 2 ticks")


class BrakeNoReturn(Base):
    def test_family_brake_block_has_no_swing_back(self):
        d = doc()
        cases, _digest, swing = d["brake"][0]
        self.assertGreater(cases, 100)
        self.assertEqual(swing, 0, "from every v ≤ V: swing-back 0")

    def test_a_stale_row_brakes_in_place(self):
        r = self.board(2)
        q = list(self.held)
        v = [1500, 0, 0, 0, 0, 0]
        for _ in range(20):  # a fast row stream, then nothing
            q = list(q)
            q[0] += 50
            r.setpoint(q, v, 33_333)
            r.run_us(33_333)
        since = len(r.states())
        r.run_us(1_000_000)
        path = [st["goal"][0] for st in r.states()[since:]]
        self.assertTrue(all(b >= a for a, b in zip(path, path[1:])), "no swing-back")
        self.assertEqual(path[-1], path[-2], "it comes to rest")
        self.assertLessEqual(path[-1], spec.SETPOINT_WINDOWS[0][1])


class EdgeNoClamp(Base):
    def test_closed_loop_second_difference_within_the_stop_limit(self):
        check = doc()["closed_loop_check"]
        b = hostbuild.build_kernel_vectors(tracker=True)
        out = hostbuild.run(b, "closed_loop", str(check["seed"]), str(check["sequences"]), str(check["frames"]))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("violations=0", out.stdout)
        d2 = int(out.stdout.split("max_d2=")[1].split()[0])
        self.assertLessEqual(d2 * spec.TRACKER_Q, spec.TRACKER_STOP_AQ + 2 * spec.TRACKER_Q, "≤ A_s·h² + 2")


class Isqrt32Ok(unittest.TestCase):
    def test_render_refuses_a_limit_table_beyond_it(self):
        a = render.load_arm_spec()
        render.validate_arm_spec(a)  # today's table passes
        ok, worst = render.tracker_isqrt32_ok(a)
        self.assertTrue(ok)
        self.assertLess(worst, 1 << 31)
        a.TRACKER_AQ = tuple(x * 8 for x in a.TRACKER_AQ)
        self.assertFalse(render.tracker_isqrt32_ok(a)[0])
        with self.assertRaisesRegex(ValueError, "isqrt32"):
            render.validate_arm_spec(a)


class NeverShipped(unittest.TestCase):
    # The one place that can switch it on: build.sh --variant bench --tracker (the motion gates X4, X5, X8).
    ON_REQUEST = '*(["-DBP_TRACKER=1"] if tracker else [])'

    def test_the_core_of_a_prod_or_diag_image_does_not_compile_with_it(self):
        hostbuild.need_compiler(self)
        for variant, tracker, builds in ((1, 1, False), (3, 1, False), (2, 1, True), (1, 0, True), (3, 0, True)):
            with self.subTest(variant=variant, tracker=tracker):  # as for the board: no BP_HOST_BUILD
                result = subprocess.run([hostbuild.compiler(), "-std=c11", "-fsyntax-only", f"-DBP_VARIANT={variant}",
                                         f"-DBP_TRACKER={tracker}", "-I", hostbuild.CORE,
                                         os.path.join(hostbuild.CORE, "kernel.c")], capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, builds, result.stderr)
                if not builds:
                    self.assertIn("for the bench image alone", result.stderr)

    def test_no_shipped_build_switches_the_tracker_on(self):
        hat = os.path.join(_REPO, "native", "firmware", "hat_a")
        for root, _dirs, files in os.walk(hat):
            for name in files:
                if name.endswith((".c", ".h", ".txt", ".cmake", ".defaults", ".sh", ".py", ".csv")):
                    with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                    if name == "fwbuild.py":
                        self.assertEqual(text.count(self.ON_REQUEST), 1)
                        text = text.replace(self.ON_REQUEST, "")
                    self.assertNotRegex(text, r"BP_TRACKER\s*=\s*1|define\s+BP_TRACKER\s+1",
                                        f"{name} switches the tracker on")
        with open(os.path.join(_REPO, "native", "firmware", "host", "hostbuild.py"), encoding="utf-8") as fh:
            self.assertIn("def build_kernel_lib(variant=1, tracker=False", fh.read(), "off unless a test asks")
        self.assertEqual(S.load_library.__defaults__[1], False)


if __name__ == "__main__":
    unittest.main()
