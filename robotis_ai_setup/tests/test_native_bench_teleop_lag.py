# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The teleop-lag analyzer (spec B, B02 acceptance 4; B17 shares it) and the OMX recorder's files.

A synthetic teleop: five joints, each a seeded sum of slow sinusoids of at least 0.5 rad peak to peak, sampled
at a jittered ~100 Hz; the follower is the leader 37 ms later plus measurement noise, sampled at its own jittered
times. The recorder's table writer (``lib/ros_capture.py``, rclpy-free) writes the run folders exactly as it
does in the container, and the analyzer reads them back.
"""

from __future__ import annotations

import io
import json
import math
import os
import shutil
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout

_REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_BENCH = os.path.join(_REPO, "native", "bench")
if _BENCH not in sys.path:
    sys.path.insert(0, _BENCH)

try:
    import numpy as np
except ImportError:
    np = None

if np is not None:
    import teleop_lag  # noqa: E402
from lib import record, ros_capture  # noqa: E402


def need_numpy(test):
    """numpy is installed by CI's native-tests job; without it a workstation skips and GitHub Actions fails
    (the rule of hostbuild.need_compiler, review CI-20)."""
    if np is not None:
        return
    if os.environ.get("GITHUB_ACTIONS"):
        test.fail("numpy is missing: the teleop-lag analyzer is not checked")
    test.skipTest("numpy is not installed here")

LAG_S = 0.037
JOINTS = ("joint1", "joint2", "joint3", "joint4", "joint5")


def _signal(rng):
    parts = [(rng.uniform(0.15, 0.6), rng.uniform(0.1, 0.9), rng.uniform(0, 2 * math.pi)) for _ in range(3)]
    return lambda t: sum(a * np.sin(2 * math.pi * f * t + p) for a, f, p in parts)


def _times(rng, seconds, hz=100.0, jitter=0.002):
    t = np.arange(0.0, seconds, 1.0 / hz) + rng.uniform(-jitter, jitter, int(seconds * hz))
    return np.sort(t)


def synthetic_run(seed, seconds=60.0, lag_s=LAG_S, noise=0.002):
    rng = np.random.default_rng(seed)
    leader, follower = {}, {}
    for name in JOINTS:
        f = _signal(rng)
        t_l, t_f = _times(rng, seconds), _times(rng, seconds)
        leader[name] = (t_l, f(t_l) + rng.normal(0, noise, len(t_l)))
        follower[name] = (t_f, f(t_f - lag_s) + rng.normal(0, noise, len(t_f)))
    return leader, follower


def _msg(names, values, stamp_ns):
    return types.SimpleNamespace(name=list(names), position=list(values),
                                 header=types.SimpleNamespace(stamp=types.SimpleNamespace(
                                     sec=stamp_ns // 1_000_000_000, nanosec=stamp_ns % 1_000_000_000)))


def write_run_folder(folder, run, epoch_ns=1_700_000_000_000_000_000):
    """The run as the OMX recorder writes it: one JointState message per sample time."""
    os.makedirs(folder)
    for which, side in zip(("leader", "follower"), run):
        table = ros_capture.Table(os.path.join(folder, f"{which}.csv.gz"), ["t_arrival_ns", "stamp_ns"])
        t = side[JOINTS[0]][0]
        for i in range(len(t)):
            values = [float(np.interp(t[i], *side[n])) for n in JOINTS]
            stamp = epoch_ns + int(round(t[i] * 1e9))
            table.add_joint_state(_msg(JOINTS, values, stamp), stamp + 1_500_000)
        table.close()
    ros_capture.write_meta(folder, {"v": 1, "tool": "test"})


class KnownLag(unittest.TestCase):
    def setUp(self):
        need_numpy(self)

    def test_recovers_37ms(self):
        summary = teleop_lag.analyse([synthetic_run(7)])
        self.assertEqual(sorted(summary["joints"]), sorted(JOINTS))
        for name, joint in summary["joints"].items():
            with self.subTest(joint=name):
                self.assertAlmostEqual(joint["lag_ms"], 37.0, delta=1.0)
                self.assertAlmostEqual(joint["window_median_ms"], 37.0, delta=1.0)
                self.assertLess(abs(joint["window_p95_ms"] - 37.0), 3.0)
        self.assertAlmostEqual(summary["median_over_joints_ms"], 37.0, delta=1.0)
        self.assertGreater(summary["windows"], 40)

    def test_fractional_lags_and_three_runs(self):
        """The parabola refines the peak below the 1 ms grid: a fractional lag is found to a quarter of a ms
        (measured: within 0.1 ms), so a lag rounded to whole milliseconds or one off by a sample shows."""
        for lag_ms in (5.0, 18.4, 37.6, 120.3):
            with self.subTest(lag_ms=lag_ms):
                runs = [synthetic_run(seed, seconds=30.0, lag_s=lag_ms / 1000) for seed in (1, 2, 3)]
                summary = teleop_lag.analyse(runs)
                self.assertAlmostEqual(summary["median_over_joints_ms"], lag_ms, delta=0.25)
                for joint in summary["joints"].values():
                    self.assertEqual(len(joint["run_lags_ms"]), 3)
                    self.assertAlmostEqual(joint["lag_ms"], lag_ms, delta=0.25)

    def test_a_joint_that_barely_moved_is_left_out(self):
        leader, follower = synthetic_run(4, seconds=30.0)
        t, x = leader["joint5"]
        leader["joint5"] = (t, x * 0.1)
        summary = teleop_lag.analyse([(leader, follower)])
        self.assertFalse(summary["joints"]["joint5"]["judged"])
        self.assertIsNone(summary["joints"]["joint5"]["lag_ms"])
        self.assertAlmostEqual(summary["median_over_joints_ms"], 37.0, delta=1.0)


class FromTheRecordersFiles(unittest.TestCase):
    def setUp(self):
        need_numpy(self)

    def test_folders_to_a_valid_record(self):
        tmp = tempfile.mkdtemp(prefix="omx_lag_")
        self.addCleanup(shutil.rmtree, tmp, True)
        runs = []
        for k in (1, 2):
            folder = os.path.join(tmp, f"run{k}")
            write_run_folder(folder, synthetic_run(10 + k, seconds=25.0))
            runs.append(folder)
        records = os.path.join(tmp, "records")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(teleop_lag.main(runs + ["--records-dir", records, "--arm-serial", "OMX-T"]), 0)
        (record_id,) = os.listdir(records)
        folder = os.path.join(records, record_id)
        self.assertEqual(record.verify_record_folder(folder), [])
        with open(os.path.join(folder, "record.json"), encoding="utf-8") as fh:
            doc = json.load(fh)
        self.assertEqual(doc["gate"], "OMX-LAG")
        self.assertEqual(doc["verdict_by_script"], "no_bar")
        self.assertEqual(sorted(f["path"] for f in doc["raw_files"]),
                         sorted(f"raw/run{k}_{w}.csv.gz" for k in (1, 2) for w in ("leader", "follower")))
        self.assertAlmostEqual(doc["summary"]["median_over_joints_ms"], 37.0, delta=1.0)

    def test_the_table_maps_names_and_skips_a_different_set(self):
        tmp = tempfile.mkdtemp(prefix="table_")
        self.addCleanup(shutil.rmtree, tmp, True)
        path = os.path.join(tmp, "t.csv.gz")
        table = ros_capture.Table(path, ["t_arrival_ns", "stamp_ns"])
        table.add_joint_state(_msg(("a", "b"), (0.1, 0.2), 5), 7)
        table.add_joint_state(_msg(("b", "a"), (0.4, 0.3), 6), 8)       # another order: mapped
        table.add_joint_state(_msg(("a", "c"), (0.5, 0.6), 9), 10)      # another set: skipped
        table.close()
        with open(path, "rb") as fh:
            got = teleop_lag.load_table(fh.read(), "stamp")
        self.assertEqual(sorted(got), ["a", "b"])
        self.assertEqual(list(got["a"][1]), [0.1, 0.3])
        self.assertEqual(list(got["b"][1]), [0.2, 0.4])
        self.assertEqual((table.messages, table.skipped), (2, 1))


if __name__ == "__main__":
    unittest.main()
