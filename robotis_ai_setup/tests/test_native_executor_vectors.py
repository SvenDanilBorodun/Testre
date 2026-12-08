# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The waypoint executor and PATH_DECEL (spec B, B08 acceptance 7; FX-C4, FX-C10, main spec §12 P38).

A JUMP played by the C executor (its MOVING path, the command clamp included) equals today's driver —
``interpolate_trajectory`` in radians and ``rad_to_command_tick`` per write — at every 10 ms sample within
one tick, for 2 000 seeded trajectories with in-band waypoints. The kernel's integer families (``stop``:
every integer speed 0…2840 ticks/s, v = 0, 1 tick/cycle, a JUMP's step; ``read_fail``) equal the Python
reference exactly in the sanitised runner, also with ``-funsigned-char``; the mutants 11 and 17 of
appendix protocol §6.4 fail them. On the soft board an APPEND is relative to the queue's base: a
``start_at_us`` or a time not after the last point is refused ``time_order``, and a stream of messages
beyond the ring's 512 points plays without a gap or a jump.
"""

from __future__ import annotations

import json
import os
import random
import sys
import unittest

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
for _p in (os.path.join(_REPO, "native", "devboard"), os.path.join(_REPO, "native", "protocol"),
           os.path.join(_REPO, "native", "protocol", "vectors"), os.path.join(_REPO, "native", "firmware", "host")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import driver_ref  # noqa: E402
import reference_paths  # noqa: E402
import gen_kernel_vectors  # noqa: E402
import hostbuild  # noqa: E402
from edubotics_devboard import feetech_sim as fs  # noqa: E402
from edubotics_devboard import softboard as S  # noqa: E402
from edubotics_devboard.rig import HOME, Rig  # noqa: E402

VECTORS = os.path.join(_REPO, "native", "protocol", "vectors", "executor")
TICK = S.TICK_US


def load(family):
    with open(os.path.join(VECTORS, f"{family}.json"), encoding="utf-8") as fh:
        return json.load(fh)


class Base(unittest.TestCase):
    def setUp(self):
        if hostbuild.compiler() is None:
            self.skipTest("no C compiler")


def driver_interpolate():
    """Today's driver's ``interpolate_trajectory``, taken from its source by AST (read-only)."""
    import ast  # noqa: PLC0415
    path = reference_paths.abspath(reference_paths.PATHS["DRIVER_NODE"])
    with open(path, encoding="utf-8") as fh:
        source = fh.read()
    node = next(n for n in ast.parse(source).body
                if isinstance(n, ast.FunctionDef) and n.name == "interpolate_trajectory")
    ns = {}
    exec(compile(ast.Module([node], []), path, "exec"), ns)  # noqa: S102 (the oracle, unchanged)
    return ns["interpolate_trajectory"]


class JumpEqualsDriver(Base):
    def test_2000_trajectories_within_one_tick(self):
        ns = dict(driver_ref.load_driver())
        ns["interpolate_trajectory"] = driver_interpolate()
        limits, signs = ns["JOINT_LIMITS_RAD"], ns["JOINT_SIGNS"]
        rng = random.Random(0x7A30)
        worst, samples_total = 0, 0
        for _ in range(2000):
            n = rng.randint(2, 60)
            t, rows = 0, []
            for k in range(n):
                t += 0 if k == 0 else rng.randint(20_000, 100_000)
                rad = [rng.uniform(lo, hi) for lo, hi in limits]
                rows.append((t, rad))
            points = [(t_us, [ns["rad_to_tick"](q[j], signs[j]) for j in range(6)]) for t_us, q in rows]
            samples = list(range(0, rows[-1][0] + 3 * TICK, TICK))
            board = S.exec_jump(points, samples)
            driver_points = [(q, t_us / 1e6) for t_us, q in rows]
            for at, goal in zip(samples, board):
                q = ns["interpolate_trajectory"](driver_points, at / 1e6)
                want = [ns["rad_to_command_tick"](max(lo, min(hi, q[j])), signs[j])
                        for j, (lo, hi) in enumerate(limits)]
                diff = max(abs(a - b) for a, b in zip(goal, want))
                worst = max(worst, diff)
                samples_total += 1
        self.assertLessEqual(worst, 1, "the board's JUMP is within one tick of the driver at every 10 ms sample")
        self.assertGreater(samples_total, 50_000)


class KernelFamilies(Base):
    def run_family(self, family, tracker=False, flags=(), defines=()):
        b = hostbuild.build_kernel_vectors(tracker=tracker, extra_flags=flags, defines=defines)
        return hostbuild.run(b, family, os.path.join(VECTORS, f"{family}.json"))

    def test_stop_and_read_fail_equal_the_reference(self):
        for family in ("stop", "read_fail", "setpoint_validate"):
            d = load(family)
            for tracker in (False, True):
                for flags in ((), ("-funsigned-char",)):
                    with self.subTest(family=family, tracker=tracker, flags=flags):
                        out = self.run_family(family, tracker, flags)
                        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
                        self.assertIn(f"family={family} cases={d['count']} mismatches=0 hash={d['hash']}", out.stdout)

    def test_the_stop_family_covers_every_speed(self):
        rows = load("stop")["cases"]
        speeds = {r[4] - r[3] for r in rows if r[0] == r[3] and r[8] == 3 and r[7] == 1_000_000}
        self.assertTrue(set(range(0, 2841)) <= speeds, "every integer speed 0…2840 ticks/s")
        self.assertTrue(any(r[3] - r[0] == 2048 for r in rows), "a JUMP's step")
        self.assertTrue(any(r[10] == 0 and r[2] < 2 for r in rows), "the first cycle: HOLD at once")
        self.assertTrue(any(r[4] - r[3] == 100 and r[7] == 1_000_000 and r[10] > 0 for r in rows), "1 tick/cycle")

    def test_the_files_are_the_references_rendering(self):
        for rel, text in gen_kernel_vectors.render_all(fast=False).items():
            with self.subTest(file=rel):
                with open(os.path.join(_REPO, rel), encoding="utf-8") as fh:
                    self.assertEqual(fh.read(), text, "every fuzz hash recomputed from the references")

    def test_mutant_17_divides_by_zero(self):
        out = self.run_family("stop", defines=("BP_MUTANT=17",))
        self.assertNotEqual(out.returncode, 0, "PATH_DECEL without the first-cycle / v = 0 branch must fail")
        self.assertRegex(out.stdout + out.stderr, r"division by zero|mismatches=[1-9]|runtime error")

    def test_mutant_11_moves_the_read_fail_bound(self):
        out = self.run_family("read_fail", defines=("BP_MUTANT=11",))
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertRegex(out.stdout, r"mismatches=[1-9]")


class Append(Base):
    def setUp(self):
        super().setUp()
        self.r = Rig(fs.v1_arm(present=HOME))
        self.r.cycles(2)
        self.r.session()
        self.assertEqual(self.r.do("ENERGISE"), "ok")

    def tearDown(self):
        rc, out, err = self.r.replay()
        self.assertEqual(rc, 0, out + err)
        self.r.close()

    def test_relative_to_queue_base(self):
        r = self.r
        end = list(HOME)
        end[0] += 100
        self.assertEqual(r.traj([(0, list(HOME)), (2_000_000, end)]), "ok")
        r.run_us(300_000)
        self.assertEqual(r.traj([(2_200_000, end)], flags=2, start_at_us=r.now + 50_000), "time_order",
                         "an APPEND carries no start time")
        self.assertEqual(r.traj([(2_000_000, end)], flags=2), "time_order", "not after the last point")
        self.assertEqual(r.traj([(1_500_000, end)], flags=2), "time_order")
        self.assertEqual(r.traj([(2_000_001, end)], flags=2), "ok", "relative to the queue base, after its end")

    def test_more_than_512_points_stream_without_a_gap_or_a_jump(self):
        r = self.r
        step_us, per_message = 20_000, 60
        base_tick = HOME[1]

        def pt(i):
            q = list(HOME)
            q[1] = base_tick + i  # one tick per 20 ms point: a slow ramp, 50 ticks/s, from where it holds
            return (i * step_us, q)

        self.assertEqual(r.traj([pt(i) for i in range(per_message)]), "ok")
        sent = per_message
        since = len(r.states())
        while sent < 1100:
            msg = [pt(i) for i in range(sent, sent + per_message)]
            self.assertEqual(r.traj(msg, flags=2), "ok")
            sent += per_message
            r.run_us(per_message * step_us)  # paced at the path's own rate: about two messages ahead
        r.run_us(sent * step_us)
        states = r.states()[since:]
        moving = [st for st in states if st["kernel_state"] == S.STATE["moving"]]
        self.assertGreater(len(moving), 1000 * step_us // TICK - 100)
        path = [st["goal"][1] for st in states]
        self.assertTrue(all(0 <= b - a <= 1 for a, b in zip(path, path[1:])), "no gap and no jump")
        self.assertEqual(path[-1], base_tick + sent - 1)
        self.assertEqual(len(r.events("traj_done")), 1)


if __name__ == "__main__":
    unittest.main()
