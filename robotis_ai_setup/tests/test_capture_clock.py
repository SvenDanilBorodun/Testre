# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.

"""The Windows capture clock (release 2.41.6, SPEC-2.41.6 WP-1).

A camera frame's wire ``capture_ns`` is ``capture_clock.capture_clock_ns()``: the
monotonic high-resolution counter (QPC on Windows, ``time.perf_counter_ns``) plus
ONE epoch offset taken at import. It is still about unix-epoch nanoseconds on the
wire, never steps back with the wall clock and is not quantised to its ~15.6 ms
tick. Deps-free: the clocks are patched, the recorder's real ``SourceHistory`` is
loaded by path from the server package.
"""

import ast
import importlib.util
import os
import time
import unittest
from unittest import mock

from gui.app import capture_clock, phone_camera

HERE = os.path.dirname(os.path.abspath(__file__))
RAS = os.path.dirname(HERE)
REPO = os.path.dirname(RAS)
APP = os.path.join(RAS, "gui", "app")
CAPTURE_TIMELINE = os.path.join(
    REPO, "physical_ai_tools", "physical_ai_server", "physical_ai_server",
    "communication", "capture_timeline.py")

FRAME_NS = 33_333_333            # one frame at 30 Hz, the patched counter's step
TICK_NS = 15_625_000             # the Windows wall clock's default tick
STEP_BACK_NS = 200_000_000       # an NTP correction of the wall clock


def _load_capture_timeline():
    spec = importlib.util.spec_from_file_location("_ct_for_capture_clock", CAPTURE_TIMELINE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Clocks:
    """A patched counter that advances one frame per call, and a wall clock that is
    quantised to the Windows tick and steps back 0.2 s from frame ``step_at`` on."""

    def __init__(self, step_at=150):
        self.frame = 0
        self.step_at = step_at
        self.true_ns = 1_000_000_000          # counter value of frame 0 (arbitrary origin)
        self.epoch0 = 1_764_000_000_000_000_000

    def perf_counter_ns(self):
        self.frame += 1
        self.true_ns += FRAME_NS
        return self.true_ns

    def time_ns(self):
        wall = self.epoch0 + self.true_ns - (STEP_BACK_NS if self.frame >= self.step_at else 0)
        return (wall // TICK_NS) * TICK_NS


def _calls(func_node, name):
    """Calls of ``name`` (bare, or as ``x.name``) inside ``func_node``, with their nodes."""
    out = []
    for node in ast.walk(func_node):
        if isinstance(node, ast.Call):
            f = node.func
            if (isinstance(f, ast.Name) and f.id == name) or (isinstance(f, ast.Attribute) and f.attr == name):
                out.append(node)
    return out


def _functions(tree):
    """{'Class.method' or 'func': FunctionDef} of a module."""
    out = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            for item in node.body:
                if isinstance(item, ast.FunctionDef):
                    out[f"{node.name}.{item.name}"] = item
        elif isinstance(node, ast.FunctionDef):
            out[node.name] = node
    return out


def _tree(path):
    with open(path, encoding="utf-8") as f:
        return ast.parse(f.read(), filename=path)


class TheModule(unittest.TestCase):

    def test_it_imports_only_time_and_takes_the_wall_clock_once(self):
        tree = _tree(capture_clock.__file__)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imported.add(node.module or "")
        self.assertEqual(imported, {"time"})
        wall_calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)
                      and isinstance(n.func, ast.Attribute) and n.func.attr == "time_ns"]
        self.assertEqual(len(wall_calls), 1)
        offset_assigns = [n for n in tree.body if isinstance(n, ast.Assign)
                          and any(getattr(t, "id", None) == "_EPOCH_OFFSET_NS" for t in n.targets)]
        self.assertEqual(len(offset_assigns), 1)
        self.assertIn(wall_calls[0], list(ast.walk(offset_assigns[0])))
        self.assertIs(type(capture_clock.capture_clock_ns()), int)

    def test_a_backward_wall_clock_step_never_moves_a_stamp_back(self):
        clocks = _Clocks(step_at=3)
        with mock.patch.object(capture_clock.time, "perf_counter_ns", clocks.perf_counter_ns), \
                mock.patch.object(capture_clock.time, "time_ns", clocks.time_ns):
            stamps = []
            counters = []
            for _ in range(300):
                stamps.append(capture_clock.capture_clock_ns())
                counters.append(clocks.true_ns)
        for a, b in zip(stamps, stamps[1:]):
            self.assertGreater(b, a)
        self.assertEqual([b - a for a, b in zip(stamps, stamps[1:])],
                         [b - a for a, b in zip(counters, counters[1:])])

    def test_the_stamp_is_unix_epoch_aligned(self):
        self.assertLess(abs(capture_clock.capture_clock_ns() - time.time_ns()), 50_000_000)


class TheStampSites(unittest.TestCase):

    def test_every_capture_stamp_site_uses_the_capture_clock(self):
        expected = {
            "camera_bridge.py": {"_CaptureWorker.run": 1, "_SceneCaptureWorker.run": 1,
                                 "_SceneCaptureWorker._note": 1},
            "phone_camera.py": {"LatestFrameSlot.set": 1},
        }
        for fname, sites in expected.items():
            tree = _tree(os.path.join(APP, fname))
            for node in ast.walk(tree):
                if isinstance(node, ast.Attribute) and node.attr in ("time_ns", "perf_counter_ns"):
                    self.fail(f"{fname}:{node.lineno} reads time.{node.attr}; use capture_clock_ns")
            funcs = _functions(tree)
            found = {name: len(_calls(fn, "capture_clock_ns")) for name, fn in funcs.items()
                     if _calls(fn, "capture_clock_ns")}
            self.assertEqual(found, sites, fname)

    def test_the_stamp_is_taken_after_the_read_and_before_the_resize(self):
        fn = _functions(_tree(os.path.join(APP, "camera_bridge.py")))["_CaptureWorker.run"]
        reads = [c.lineno for c in _calls(fn, "read")]
        stamp = [c.lineno for c in _calls(fn, "capture_clock_ns")]
        resize = [c.lineno for c in _calls(fn, "crop_to_target_aspect") + _calls(fn, "resize")]
        self.assertEqual(len(stamp), 1)
        self.assertTrue(reads and resize)
        self.assertLess(max(reads), stamp[0])
        self.assertLess(stamp[0], min(resize))

    def test_the_native_capture_process_stamps_in_its_reader_alone(self):
        """Spec C, C4-10b (e). ``Reading`` stamps right after its read; the tower's reader is today's own. The other two
        ask how old a picture is, and what Media Foundation's clock says beside ours: neither is sent."""
        folder = os.path.join(REPO, "native", "capture", "edubotics_capture")
        found = {}
        for name in sorted(os.listdir(folder)):
            if name.endswith(".py"):
                tree = _tree(os.path.join(folder, name))
                for node in ast.walk(tree):
                    self.assertFalse(isinstance(node, ast.Attribute) and node.attr in ("time_ns", "perf_counter_ns"),
                                     f"{name} reads a clock of its own")
                found.update({(name, function): len(_calls(node, "capture_clock_ns"))
                              for function, node in _functions(tree).items() if _calls(node, "capture_clock_ns")})
        self.assertEqual(found, {("bridge.py", "Reading.__iter__"): 1, ("bridge.py", "Sender._jpeg"): 1,
                                 ("cameras.py", "Camera.read"): 1})
        reader = _functions(_tree(os.path.join(folder, "bridge.py")))["Reading.__iter__"]
        statements = [ast.unparse(node) for node in ast.walk(reader) if isinstance(node, ast.stmt)
                      and node.lineno == _calls(reader, "capture_clock_ns")[0].lineno]
        self.assertEqual(statements, ["capture_ns = capture_clock.capture_clock_ns()"])
        read, stamp = _calls(reader, "read")[0].lineno, _calls(reader, "capture_clock_ns")[0].lineno
        between = [node for node in ast.walk(reader) if isinstance(node, ast.Call) and read < node.lineno < stamp]
        self.assertEqual({ast.unparse(node.func) for node in between}, {"_LOGGER.warning", "type"}, "the read's own fault")

    def test_both_modules_import_the_clock_statically_and_relatively(self):
        for fname in ("camera_bridge.py", "phone_camera.py"):
            tree = _tree(os.path.join(APP, fname))
            rel = [n for n in tree.body if isinstance(n, ast.ImportFrom) and n.level == 1
                   and ((n.module is None and any(a.name == "capture_clock" for a in n.names))
                        or (n.module == "capture_clock"
                            and any(a.name == "capture_clock_ns" for a in n.names)))]
            self.assertEqual(len(rel), 1, fname)


class ThePhoneSlot(unittest.TestCase):

    def test_set_stores_the_capture_clock(self):
        with mock.patch.object(capture_clock, "capture_clock_ns", return_value=123_456_789):
            slot = phone_camera.LatestFrameSlot()
            slot.set(b"x")
        self.assertEqual(slot.get()[1], 123_456_789)

    def test_freshness_still_reads_the_monotonic_clock(self):
        slot = phone_camera.LatestFrameSlot()
        with mock.patch.object(phone_camera.time, "monotonic", return_value=100.0):
            slot.set(b"x")
        with mock.patch.object(phone_camera.time, "monotonic", return_value=101.5):
            self.assertTrue(slot.fresh_within(2.0))
            self.assertFalse(slot.fresh_within(1.0))


class TheRecorder(unittest.TestCase):
    """Cross-layer (critic minor 13): the stamps through the recorder's REAL ClockMap."""

    def _feed(self, stamp_fn, clocks, ct):
        hist = ct.SourceHistory(ct.CAMERA_HISTORY_LEN)
        ts = []
        for i in range(300):
            stamp_ns = stamp_fn()
            arrival_s = clocks.true_ns / 1e9 + 0.020     # true capture + 20 ms on the recorder's clock
            hist.append(arrival_s, stamp_ns / 1e9, i)
            ts.append(hist.snapshot()[-1][2])
        diffs = [b - a for a, b in zip(ts, ts[1:])]
        return max(abs(d - 1 / 30) for d in diffs), sum(1 for d in diffs if d <= 0)

    def test_the_stamp_reaches_the_recorder_without_a_step(self):
        ct = _load_capture_timeline()
        clocks = _Clocks(step_at=150)
        with mock.patch.object(capture_clock.time, "perf_counter_ns", clocks.perf_counter_ns), \
                mock.patch.object(capture_clock.time, "time_ns", clocks.time_ns):
            worst, stuck = self._feed(capture_clock.capture_clock_ns, clocks, ct)
        self.assertLess(worst, 0.001)
        self.assertEqual(stuck, 0)

        # Control: the same frames stamped from the (patched) wall clock fail both.
        clocks = _Clocks(step_at=150)

        def wall():
            clocks.perf_counter_ns()
            return clocks.time_ns()

        worst_wall, stuck_wall = self._feed(wall, clocks, ct)
        self.assertGreater(worst_wall, 0.001)
        self.assertGreater(stuck_wall, 0)


if __name__ == "__main__":
    unittest.main()
